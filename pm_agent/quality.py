"""Requirement quality checks and cleanup helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List


REQUIRED_SECTIONS = [
    "# 需求文档",
    "## 一句话目标",
    "## 输入",
    "## 输出",
    "## 范围",
    "### 做什么",
    "### 不做什么",
    "## 验收标准",
    "## 对话历史摘要",
]

CONVERSATIONAL_MARKERS = ["好的，", "信息已足够", "确认清单", "待澄清问题", "我来澄清"]
AMBIGUOUS_WORDS = ["或者", "等", "之类", "简单", "尽量", "大概", "可能", "随便"]
TECHNICAL_MARKERS = [
    "API",
    "接口",
    "数据库表",
    "Prisma",
    "React",
    "Vue",
    "FastAPI",
    "Express",
    "端口",
    "base64",
    "SQL",
]
UNRESOLVED_MARKERS = ["未明确", "待确认", "待用户确认", "接受假设", "待用户填写", "你定", "随便"]
PRODUCT_DECISION_MARKERS = [
    "分页",
    "滚动加载",
    "全部展示",
    "排序",
    "每页",
    "图片",
    "链接",
    "撤销",
    "粘贴",
    "端口冲突",
    "自动打开",
    "访问地址",
    "无闪烁",
    "持久化",
    "二次确认",
    "恢复",
    "回收站",
]


@dataclass(frozen=True)
class LintIssue:
    severity: str
    code: str
    message: str
    suggestion: str = ""


@dataclass(frozen=True)
class LintResult:
    passed: bool
    issues: List[LintIssue]

    def to_markdown(self) -> str:
        lines = ["# 需求质量检查报告", ""]
        lines.append(f"总体结论：{'通过' if self.passed else '需要处理'}")
        lines.append("")
        if not self.issues:
            lines.append("未发现明显问题。")
            return "\n".join(lines) + "\n"
        lines.append("| 级别 | 代码 | 问题 | 建议 |")
        lines.append("|---|---|---|---|")
        for issue in self.issues:
            lines.append(f"| {issue.severity} | {issue.code} | {issue.message} | {issue.suggestion} |")
        return "\n".join(lines) + "\n"


def clean_requirements_document(content: str) -> str:
    """Keep only the formal requirements document body."""
    marker = "# 需求文档"
    index = content.find(marker)
    if index >= 0:
        content = content[index:]
    cleaned = _truncate_after_requirements(content)
    return cleaned.strip() + "\n"


def lint_requirements(content: str) -> LintResult:
    issues: List[LintIssue] = []
    stripped = content.strip()
    if not stripped:
        issues.append(LintIssue("error", "EMPTY", "requirements.md 为空", "先生成需求文档"))
        return LintResult(False, issues)

    if not stripped.startswith("# 需求文档"):
        issues.append(
            LintIssue(
                "error",
                "NOT_FORMAL_DOC",
                "requirements.md 没有以 `# 需求文档` 开头，可能混入了对话内容",
                "执行 /polish 或重新清洗需求文档",
            )
        )

    for section in REQUIRED_SECTIONS:
        if section not in stripped:
            issues.append(
                LintIssue("error", "MISSING_SECTION", f"缺少章节：{section}", "补齐固定需求文档结构")
            )

    for marker in CONVERSATIONAL_MARKERS:
        if marker in stripped:
            issues.append(
                LintIssue("warning", "CONVERSATION_MIXED", f"疑似混入对话语：{marker}", "只保留正式需求文档")
            )

    for word in AMBIGUOUS_WORDS:
        if word in stripped:
            issues.append(
                LintIssue("warning", "AMBIGUOUS_WORD", f"包含可能导致歧义的词：{word}", "明确为必须做、可选或不做")
            )

    unresolved_text = _content_without_history(stripped)
    for line in unresolved_text.splitlines():
        normalized_line = line.strip()
        if not normalized_line or _is_benign_unresolved_line(normalized_line):
            continue
        for marker in UNRESOLVED_MARKERS:
            if marker in normalized_line:
                issues.append(
                    LintIssue(
                        "error",
                        "UNRESOLVED_DECISION",
                        f"包含未确认决策标记：{marker}",
                        "继续与用户确认，给出选项、优缺点和推荐项；确认后再审批",
                    )
                )
                break

    uncertainty_section = _section_after(stripped, "## PM Agent 主动暴露的不确定点")
    for marker in TECHNICAL_MARKERS:
        if marker in uncertainty_section:
            issues.append(
                LintIssue(
                    "warning",
                    "TECH_IN_PRODUCT",
                    f"不确定点里疑似包含技术实现内容：{marker}",
                    "PM 只记录产品行为，把技术实现留给开发智能体",
                )
            )

    developer_section = _section_after(stripped, "### 交给开发自行决定的技术细节")
    for line in developer_section.splitlines():
        normalized_line = line.strip()
        if not normalized_line or _is_product_constraint_line(normalized_line) or _is_implementation_detail_line(normalized_line):
            continue
        for marker in PRODUCT_DECISION_MARKERS:
            if marker not in normalized_line:
                continue
            issues.append(
                LintIssue(
                    "error",
                    "PRODUCT_DECISION_DELEGATED",
                    f"疑似把影响产品体验/验收的决策交给开发：{marker}",
                    "改为向用户确认，给出选项、优缺点和推荐项；纯技术实现才交给开发",
                )
            )
            break

    acceptance = _section_after(stripped, "## 验收标准")
    if "[ ]" not in acceptance:
        issues.append(
            LintIssue("error", "NO_ACCEPTANCE_CHECKS", "验收标准缺少 checklist", "使用 `- [ ]` 写出可验证标准")
        )

    passed = not any(issue.severity == "error" for issue in issues)
    return LintResult(passed, issues)


def _section_after(content: str, heading: str) -> str:
    index = content.find(heading)
    if index < 0:
        return ""
    tail = content[index + len(heading) :]
    next_index = tail.find("\n## ")
    if next_index >= 0:
        return tail[:next_index]
    return tail


def _content_without_history(content: str) -> str:
    history_index = content.find("## 对话历史摘要")
    if history_index >= 0:
        return content[:history_index]
    return content


def _is_benign_unresolved_line(line: str) -> bool:
    benign_patterns = [
        "### 待用户确认",
        "- 无",
        "| 无 |",
        "全部已确认",
        "已确认",
    ]
    return any(pattern in line for pattern in benign_patterns)


def _is_product_constraint_line(line: str) -> bool:
    constraint_markers = ["产品约束", "必须", "需支持", "前提", "保证", "不得"]
    return any(marker in line for marker in constraint_markers)


def _is_implementation_detail_line(line: str) -> bool:
    implementation_markers = ["具体", "实现方式", "实现机制", "技术栈", "框架", "库", "ORM", "组件库"]
    return any(marker in line for marker in implementation_markers)


def _truncate_after_requirements(content: str) -> str:
    stop_markers = [
        "\n```",
        "\n---\n\n```markdown\n# handoff_prompt.md",
        "\n# handoff_prompt.md",
        "\n# 开发交接提示词",
        "\n你是一个全栈开发工程师",
        "\n两份文档已生成完毕",
    ]
    stop_positions = [content.find(marker) for marker in stop_markers if content.find(marker) > 0]
    if not stop_positions:
        return content
    return content[: min(stop_positions)]
