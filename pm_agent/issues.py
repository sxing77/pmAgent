"""Persistent issue queue for PM Agent requirement problems."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .memory import now_iso
from .quality import LintIssue


@dataclass(frozen=True)
class PMIssue:
    severity: str
    code: str
    title: str
    question: str
    suggestion: str = ""
    source: str = "lint"
    target: str = ""
    issue_type: str = "quality"

    @property
    def blocking(self) -> bool:
        return self.severity in {"error", "blocking"}


def from_lint_issue(issue: LintIssue) -> PMIssue:
    severity = "blocking" if issue.severity == "error" else "warning"
    return PMIssue(
        severity=severity,
        code=issue.code,
        title=issue.message,
        question=issue.message,
        suggestion=issue.suggestion,
        source="lint_report.md",
        target=_target_for_lint_code(issue.code),
        issue_type="lint",
    )


def sync_issue_queue(path: Path, issues: list[PMIssue], managed_sources: set[str] | None = None) -> dict[str, Any]:
    timestamp = now_iso()
    current_by_id = {_issue_id(issue): issue for issue in issues}
    existing = load_issue_queue(path)
    existing_items = existing.get("issues", [])
    if not isinstance(existing_items, list):
        existing_items = []

    merged: dict[str, dict[str, Any]] = {}
    for item in existing_items:
        if not isinstance(item, dict):
            continue
        key = str(item.get("id") or "")
        if key:
            merged[key] = dict(item)

    for key, issue in current_by_id.items():
        item = merged.get(key, {})
        if item.get("status") == "resolved":
            item["reopened_at"] = timestamp
        item.update(
            {
                "id": key,
                "status": "open",
                "severity": issue.severity,
                "blocking": issue.blocking,
                "type": issue.issue_type,
                "code": issue.code,
                "title": issue.title,
                "question": issue.question,
                "suggestion": issue.suggestion,
                "source": issue.source,
                "target": issue.target,
                "last_seen": timestamp,
                "seen_count": int(item.get("seen_count") or 0) + 1,
            }
        )
        item.setdefault("first_seen", timestamp)
        item.pop("resolved_at", None)
        merged[key] = item

    for key, item in list(merged.items()):
        if key in current_by_id:
            continue
        if managed_sources is not None and item.get("source") not in managed_sources:
            continue
        if item.get("status") == "open":
            item["status"] = "resolved"
            item["blocking"] = False
            item["resolved_at"] = timestamp
            merged[key] = item

    ordered = sorted(
        merged.values(),
        key=lambda item: (
            0 if item.get("status") == "open" else 1,
            0 if item.get("blocking") else 1,
            str(item.get("code") or ""),
            str(item.get("target") or ""),
        ),
    )
    queue = {
        "schema_version": 1,
        "updated_at": timestamp,
        "open_count": sum(1 for item in ordered if item.get("status") == "open"),
        "blocking_open_count": sum(1 for item in ordered if item.get("status") == "open" and item.get("blocking")),
        "resolved_count": sum(1 for item in ordered if item.get("status") == "resolved"),
        "issues": ordered,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(queue, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return queue


def load_issue_queue(path: Path) -> dict[str, Any]:
    if not path.exists():
        return _empty_queue()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        return _empty_queue()
    raw.setdefault("schema_version", 1)
    raw.setdefault("issues", [])
    raw.setdefault("open_count", 0)
    raw.setdefault("blocking_open_count", 0)
    raw.setdefault("resolved_count", 0)
    return raw


def issue_report_markdown(queue: dict[str, Any]) -> str:
    lines = [
        "# PM 问题队列报告",
        "",
        f"- open_count: {queue.get('open_count', 0)}",
        f"- blocking_open_count: {queue.get('blocking_open_count', 0)}",
        f"- resolved_count: {queue.get('resolved_count', 0)}",
        "",
    ]
    issues = queue.get("issues", [])
    if not issues:
        lines.append("当前没有记录的问题。")
        return "\n".join(lines) + "\n"
    lines.extend(["| 状态 | 阻断 | 级别 | 代码 | 目标 | 问题 | 建议 |", "|---|---|---|---|---|---|---|"])
    for issue in issues:
        lines.append(
            "| {status} | {blocking} | {severity} | {code} | {target} | {title} | {suggestion} |".format(
                status=issue.get("status", ""),
                blocking="是" if issue.get("blocking") else "否",
                severity=issue.get("severity", ""),
                code=issue.get("code", ""),
                target=issue.get("target", ""),
                title=issue.get("title", ""),
                suggestion=issue.get("suggestion", ""),
            )
        )
    return "\n".join(lines) + "\n"


def open_blocking_issues(queue: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item
        for item in queue.get("issues", [])
        if item.get("status") == "open" and item.get("blocking")
    ]


def _issue_id(issue: PMIssue) -> str:
    raw = "|".join([issue.code, issue.source, issue.target, issue.title])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _target_for_lint_code(code: str) -> str:
    mapping = {
        "EMPTY": "requirements.md",
        "NOT_FORMAL_DOC": "requirements.md",
        "MISSING_SECTION": "requirements.md",
        "CONVERSATION_MIXED": "requirements.md",
        "AMBIGUOUS_WORD": "requirements.md",
        "UNRESOLVED_DECISION": "requirements.md: 待用户确认",
        "TECH_IN_PRODUCT": "requirements.md: PM Agent 主动暴露的不确定点",
        "PRODUCT_DECISION_DELEGATED": "requirements.md: 交给开发自行决定的技术细节",
        "NO_ACCEPTANCE_CHECKS": "requirements.md: 验收标准",
    }
    return mapping.get(code, "requirements.md")


def _empty_queue() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "issues": [],
        "open_count": 0,
        "blocking_open_count": 0,
        "resolved_count": 0,
    }
