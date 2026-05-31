"""Health checks for PM Agent workspaces."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .issues import PMIssue, load_issue_queue
from .memory import MemoryStore, now_iso
from .models import PMMeta


@dataclass(frozen=True)
class DoctorResult:
    healthy: bool
    issues: list[PMIssue]
    report: str


def run_doctor(store: MemoryStore, meta: PMMeta) -> DoctorResult:
    issues: list[PMIssue] = []
    _check_required_memory_files(store, meta, issues)
    _check_issue_queue(store, meta, issues)
    _check_stale_reports(store, meta, issues)
    _check_decisions_template(store, meta, issues)
    _check_export_consistency(store, meta, issues)
    healthy = not any(issue.blocking for issue in issues)
    return DoctorResult(healthy=healthy, issues=issues, report=_build_report(meta, issues, healthy))


def _check_required_memory_files(store: MemoryStore, meta: PMMeta, issues: list[PMIssue]) -> None:
    required = ["requirements", "decisions"]
    if meta.status in {"ready_for_approval", "approved", "exported"}:
        required.extend(["lint_report", "issue_queue"])
    if meta.status == "exported":
        required.extend(["product_spec", "acceptance_protocol", "handoff_prompt"])
    for key in required:
        path = store.artifact_path(key, meta)
        if not path.exists() or not path.read_text(encoding="utf-8").strip():
            issues.append(
                _issue(
                    "blocking",
                    "DOCTOR_MISSING_ARTIFACT",
                    f"缺少或为空：{path.name}",
                    "补齐产物，或重新执行 /polish、/lint、/export。",
                    target=path.name,
                )
            )


def _check_issue_queue(store: MemoryStore, meta: PMMeta, issues: list[PMIssue]) -> None:
    path = store.artifact_path("issue_queue", meta)
    if not path.exists():
        issues.append(
            _issue(
                "warning",
                "DOCTOR_MISSING_ISSUE_QUEUE",
                "issues.yaml 不存在",
                "执行 /lint 生成唯一问题队列。",
                target="issues.yaml",
            )
        )
        return
    queue = load_issue_queue(path)
    blocking_count = int(queue.get("blocking_open_count") or 0)
    if meta.status in {"approved", "exported"} and blocking_count > 0:
        issues.append(
            _issue(
                "blocking",
                "DOCTOR_EXPORTED_WITH_BLOCKING_ISSUES",
                f"当前状态为 {meta.status}，但仍有 {blocking_count} 个阻断问题",
                "先解决 blocking issues，再重新 /approve 和 /export。",
                target="issues.yaml",
            )
        )


def _check_stale_reports(store: MemoryStore, meta: PMMeta, issues: list[PMIssue]) -> None:
    requirements = store.artifact_path("requirements", meta)
    if not requirements.exists():
        return
    for key, suggestion in [
        ("lint_report", "执行 /lint 刷新 lint_report.md 和 issues.yaml。"),
        ("issue_queue", "执行 /lint 刷新 issues.yaml。"),
    ]:
        path = store.artifact_path(key, meta)
        if path.exists() and path.stat().st_mtime < requirements.stat().st_mtime:
            issues.append(
                _issue(
                    "warning",
                    "DOCTOR_STALE_REPORT",
                    f"{path.name} 早于 requirements.md，可能已过期",
                    suggestion,
                    target=path.name,
                )
            )


def _check_decisions_template(store: MemoryStore, meta: PMMeta, issues: list[PMIssue]) -> None:
    decisions = store.read_artifact("decisions", meta)
    markers = ["（待记录）", "| A001 |", "待用户确认 |\n|---|---|---|---|\n| A001"]
    if any(marker in decisions for marker in markers):
        issues.append(
            _issue(
                "warning",
                "DOCTOR_DECISIONS_TEMPLATE",
                "decisions.md 看起来仍是初始模板",
                "执行 /polish 或手动补充已确认产品决策。",
                target="decisions.md",
            )
        )


def _check_export_consistency(store: MemoryStore, meta: PMMeta, issues: list[PMIssue]) -> None:
    if meta.status != "exported":
        return
    exact_pairs = [
        ("project_plan", "project_plan.md"),
        ("requirements", "requirements.md"),
        ("product_spec", "product_spec.md"),
        ("acceptance_protocol", "acceptance_protocol.md"),
        ("handoff_prompt", "handoff_prompt.md"),
    ]
    for artifact_key, root_name in exact_pairs:
        source = store.artifact_path(artifact_key, meta)
        target = store.resolve_workspace_path(root_name)
        if not source.exists() or not target.exists():
            issues.append(
                _issue(
                    "blocking",
                    "DOCTOR_MISSING_ROOT_EXPORT",
                    f"导出状态下根目录缺少 {root_name}",
                    "重新执行 /export codex。",
                    target=root_name,
                )
            )
            continue
        if _normalized_text(source) != _normalized_text(target):
            issues.append(
                _issue(
                    "warning",
                    "DOCTOR_ROOT_EXPORT_STALE",
                    f"根目录 {root_name} 与 .pmmemory 中对应产物不一致",
                    "重新执行 /export codex。",
                    target=root_name,
                )
            )
    handoff = store.artifact_path("handoff_prompt", meta)
    if handoff.exists():
        target_handoffs = list(store.workspace.glob("handoff_*.md"))
        if not target_handoffs:
            issues.append(
                _issue(
                    "warning",
                    "DOCTOR_MISSING_TARGET_HANDOFF",
                    "未发现 handoff_{target}.md",
                    "重新执行 /export codex。",
                    target="handoff_{target}.md",
                )
            )
        for path in target_handoffs:
            if path.stat().st_mtime < handoff.stat().st_mtime:
                issues.append(
                    _issue(
                        "warning",
                        "DOCTOR_TARGET_HANDOFF_STALE",
                        f"{path.name} 早于 handoff_prompt.md，可能已过期",
                        "重新执行 /export codex。",
                        target=path.name,
                    )
                )


def _build_report(meta: PMMeta, issues: list[PMIssue], healthy: bool) -> str:
    lines = [
        f"# PM Doctor Report: {meta.project_name}",
        "",
        f"- checked_at: {now_iso()}",
        f"- status: {meta.status}",
        f"- conclusion: {'healthy' if healthy and not issues else ('attention' if healthy else 'unhealthy')}",
        "",
    ]
    if not issues:
        lines.append("未发现状态、问题队列或导出一致性异常。")
        return "\n".join(lines) + "\n"
    lines.extend(["| 级别 | 代码 | 目标 | 问题 | 建议 |", "|---|---|---|---|---|"])
    for issue in issues:
        lines.append(f"| {issue.severity} | {issue.code} | {issue.target} | {issue.title} | {issue.suggestion} |")
    return "\n".join(lines) + "\n"


def _issue(severity: str, code: str, title: str, suggestion: str, target: str) -> PMIssue:
    return PMIssue(
        severity=severity,
        code=code,
        title=title,
        question=title,
        suggestion=suggestion,
        source="doctor_report.md",
        target=target,
        issue_type="doctor",
    )


def _normalized_text(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()
