"""Independent product review checks for PM Agent requirements."""

from __future__ import annotations

from dataclasses import dataclass

from .issues import PMIssue
from .memory import now_iso
from .models import PMMeta


@dataclass(frozen=True)
class ReviewResult:
    passed: bool
    issues: list[PMIssue]
    report: str


def review_requirements(meta: PMMeta, requirements: str, product_spec: str = "") -> ReviewResult:
    issues: list[PMIssue] = []
    _check_acceptance_quality(requirements, issues)
    _check_scope_boundaries(requirements, issues)
    _check_feedback_and_exceptions(requirements, product_spec, issues)
    _check_handoff_risk(requirements, issues)
    passed = not any(issue.blocking for issue in issues)
    return ReviewResult(passed=passed, issues=issues, report=_build_report(meta, issues, passed))


def _check_acceptance_quality(requirements: str, issues: list[PMIssue]) -> None:
    acceptance = _section_after(requirements, "## 验收标准")
    checks = [line.strip() for line in acceptance.splitlines() if line.strip().startswith("- [ ]")]
    if len(checks) < 3:
        issues.append(
            _issue(
                "blocking",
                "REVIEW_TOO_FEW_ACCEPTANCE_CHECKS",
                "验收标准少于 3 条，开发完成后难以判断是否满足需求",
                "补充至少 3 条覆盖核心路径、异常路径和边界条件的验收项。",
                "requirements.md: 验收标准",
            )
        )
    weak_markers = ["正常", "合理", "良好", "完善", "友好", "简单", "等"]
    for check in checks:
        if any(marker in check for marker in weak_markers) and not any(marker in check for marker in ["提示", "显示", "返回", "生成", "保存", "导出", "阻断"]):
            issues.append(
                _issue(
                    "warning",
                    "REVIEW_VAGUE_ACCEPTANCE",
                    f"验收项可能不可验证：{check}",
                    "改成可观察行为，例如具体提示、输出、文件、状态变化或错误处理。",
                    "requirements.md: 验收标准",
                )
            )


def _check_scope_boundaries(requirements: str, issues: list[PMIssue]) -> None:
    do_section = _section_after(requirements, "### 做什么")
    dont_section = _section_after(requirements, "### 不做什么")
    if _bullet_count(do_section) < 1:
        issues.append(
            _issue("blocking", "REVIEW_EMPTY_IN_SCOPE", "`做什么` 为空或过少", "补充 MVP 必做范围。", "requirements.md: 做什么")
        )
    if _bullet_count(dont_section) < 1:
        issues.append(
            _issue(
                "blocking",
                "REVIEW_EMPTY_OUT_OF_SCOPE",
                "`不做什么` 为空或过少，开发 Agent 容易扩大范围",
                "明确至少 1 条不做范围。",
                "requirements.md: 不做什么",
            )
        )
    expansion_markers = ["全部", "所有", "任意", "全量", "各类", "各种"]
    if any(marker in do_section for marker in expansion_markers):
        issues.append(
            _issue(
                "warning",
                "REVIEW_SCOPE_EXPANSION_RISK",
                "`做什么` 中存在范围膨胀词",
                "把范围收敛到 MVP 可验收功能，或把扩展能力放入不做范围/后续版本。",
                "requirements.md: 做什么",
            )
        )


def _check_feedback_and_exceptions(requirements: str, product_spec: str, issues: list[PMIssue]) -> None:
    combined = f"{requirements}\n{product_spec}"
    feedback_terms = ["提示", "错误", "失败", "阻断", "为空", "超出", "无数据", "权限", "异常"]
    if not any(term in combined for term in feedback_terms):
        issues.append(
            _issue(
                "warning",
                "REVIEW_MISSING_FAILURE_FEEDBACK",
                "未看到明确失败反馈或异常场景",
                "补充无输入、无数据、超出范围、权限不足或处理失败时的产品反馈。",
                "requirements.md/product_spec.md",
            )
        )


def _check_handoff_risk(requirements: str, issues: list[PMIssue]) -> None:
    delegated = _section_after(requirements, "### 交给开发自行决定的技术细节")
    risky_terms = ["体验", "验收", "用户", "默认", "删除", "恢复", "上传", "隐私", "确认"]
    for line in delegated.splitlines():
        stripped = line.strip()
        if not stripped.startswith("-"):
            continue
        if any(term in stripped for term in risky_terms) and "产品约束" not in stripped and "必须" not in stripped:
            issues.append(
                _issue(
                    "blocking",
                    "REVIEW_PRODUCT_DECISION_IN_TECH_SECTION",
                    f"技术细节区可能混入产品决策：{stripped}",
                    "移到待用户确认或已确认决策，并写清产品约束。",
                    "requirements.md: 交给开发自行决定的技术细节",
                )
            )


def _build_report(meta: PMMeta, issues: list[PMIssue], passed: bool) -> str:
    lines = [
        f"# PM Review Report: {meta.project_name}",
        "",
        f"- reviewed_at: {now_iso()}",
        f"- conclusion: {'passed' if passed else 'needs_work'}",
        "",
    ]
    if not issues:
        lines.append("未发现阻断性产品审查问题。")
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
        source="review_report.md",
        target=target,
        issue_type="review",
    )


def _section_after(content: str, heading: str) -> str:
    index = content.find(heading)
    if index < 0:
        return ""
    tail = content[index + len(heading) :]
    next_index = tail.find("\n## ")
    if next_index >= 0:
        return tail[:next_index]
    return tail


def _bullet_count(content: str) -> int:
    return sum(1 for line in content.splitlines() if line.strip().startswith("-") and "待澄清" not in line)
