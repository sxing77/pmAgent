"""Data models for PM Agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict


SCHEMA_VERSION = 1


DEFAULT_ARTIFACTS = {
    "project_plan": ".pmmemory/project_plan.md",
    "requirements": ".pmmemory/requirements.md",
    "product_spec": ".pmmemory/product_spec.md",
    "acceptance_protocol": ".pmmemory/acceptance_protocol.md",
    "handoff_prompt": ".pmmemory/handoff_prompt.md",
    "decisions": ".pmmemory/decisions.md",
    "conversation": ".pmmemory/conversation.md",
    "lint_report": ".pmmemory/lint_report.md",
    "issue_queue": ".pmmemory/issues.yaml",
    "issue_report": ".pmmemory/issues_report.md",
    "doctor_report": ".pmmemory/doctor_report.md",
    "review_report": ".pmmemory/review_report.md",
    "activity_log": ".pmmemory/activity.log",
}


@dataclass
class PMMeta:
    """Structured representation of `.pmmemory/meta.yaml`."""

    project_name: str
    status: str
    created_at: str
    updated_at: str
    user_name: str
    schema_version: int = SCHEMA_VERSION
    artifacts: Dict[str, str] = field(
        default_factory=lambda: dict(DEFAULT_ARTIFACTS)
    )

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "PMMeta":
        required = ["project_name", "status", "created_at", "updated_at", "user_name"]
        missing = [key for key in required if key not in raw]
        if missing:
            raise ValueError(f"meta.yaml 缺少字段: {', '.join(missing)}")
        artifacts = dict(DEFAULT_ARTIFACTS)
        artifacts.update(dict(raw.get("artifacts") or {}))
        return cls(
            schema_version=int(raw.get("schema_version", SCHEMA_VERSION)),
            project_name=str(raw["project_name"]),
            status=str(raw["status"]),
            created_at=str(raw["created_at"]),
            updated_at=str(raw["updated_at"]),
            user_name=str(raw["user_name"]),
            artifacts=artifacts,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "project_name": self.project_name,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "user_name": self.user_name,
            "artifacts": self.artifacts,
        }
