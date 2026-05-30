"""Persistent `.pmmemory` storage."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict

import yaml

from .models import PMMeta
from .activity import ActivityLog


MEMORY_DIR_NAME = ".pmmemory"


class MemoryError(RuntimeError):
    """Raised when PM Agent memory cannot be read or written."""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class MemoryStore:
    """Read and write PM Agent task memory."""

    def __init__(self, workspace: str | Path):
        self.workspace = Path(workspace).resolve()
        self.memory_dir = self.workspace / MEMORY_DIR_NAME
        self.meta_path = self.memory_dir / "meta.yaml"

    def init_task(self, project_name: str, user_name: str) -> PMMeta:
        if self.meta_path.exists():
            raise MemoryError(f"任务记忆已存在: {self.meta_path}")
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        timestamp = now_iso()
        meta = PMMeta(
            project_name=project_name,
            status="clarifying",
            created_at=timestamp,
            updated_at=timestamp,
            user_name=user_name,
        )
        self.save_meta(meta)
        return meta

    def load_meta(self) -> PMMeta:
        if not self.meta_path.exists():
            raise MemoryError(f"未找到任务记忆: {self.meta_path}")
        raw = yaml.safe_load(self.meta_path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise MemoryError("meta.yaml 格式错误，必须是 mapping")
        try:
            return PMMeta.from_dict(raw)
        except ValueError as exc:
            raise MemoryError(str(exc)) from exc

    def save_meta(self, meta: PMMeta) -> None:
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        meta.updated_at = now_iso()
        content = yaml.safe_dump(meta.to_dict(), allow_unicode=True, sort_keys=False)
        self.meta_path.write_text(content, encoding="utf-8")

    def update_status(self, status: str) -> PMMeta:
        meta = self.load_meta()
        meta.status = status
        self.save_meta(meta)
        return meta

    def artifact_path(self, key: str, meta: PMMeta | None = None) -> Path:
        meta = meta or self.load_meta()
        rel = meta.artifacts.get(key)
        if not rel:
            raise MemoryError(f"未知产物 key: {key}")
        return self.resolve_workspace_path(rel)

    def read_artifact(self, key: str, meta: PMMeta | None = None) -> str:
        path = self.artifact_path(key, meta)
        if not path.exists():
            return ""
        return path.read_text(encoding="utf-8")

    def write_artifact(self, key: str, content: str, meta: PMMeta | None = None) -> Path:
        meta = meta or self.load_meta()
        path = self.artifact_path(key, meta)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        self.save_meta(meta)
        return path

    def append_conversation(self, role: str, content: str, meta: PMMeta | None = None) -> Path:
        existing = self.read_artifact("conversation", meta)
        next_content = existing.rstrip()
        if next_content:
            next_content += "\n\n"
        next_content += f"## {role}\n\n{content.strip()}\n"
        return self.write_artifact("conversation", next_content + "\n", meta)

    def artifact_status(self, meta: PMMeta | None = None) -> Dict[str, bool]:
        meta = meta or self.load_meta()
        return {key: self.artifact_path(key, meta).exists() for key in meta.artifacts}

    def activity_log(self, meta: PMMeta | None = None) -> ActivityLog:
        return ActivityLog(self.artifact_path("activity_log", meta))

    def log(self, action: str, message: str, meta: PMMeta | None = None) -> None:
        self.activity_log(meta).append(action, message)

    def resolve_workspace_path(self, path: str | Path) -> Path:
        target = (self.workspace / path).resolve()
        try:
            target.relative_to(self.workspace)
        except ValueError as exc:
            raise MemoryError(f"路径越界: {path}") from exc
        return target
