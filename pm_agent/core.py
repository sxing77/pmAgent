"""Reusable PM Agent core logic."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .config import ConfigError, ProviderConfig
from .exporter import ExportResult, export_handoff
from .llm_client import LLMError, OpenAICompatibleClient
from .memory import MemoryStore, now_iso
from .models import PMMeta
from .pm_agent import PMAgent
from .quality import LintResult, clean_requirements_document, lint_requirements
from .scope import ScopeAssessment, assess_scope
from .template_loader import render_template


CONVERGENCE_MARKERS = ("够了", "可以了", "开始吧", "先这样", "就这样")


@dataclass(frozen=True)
class TaskResult:
    meta: PMMeta
    message: str
    pm_output: str = ""


class PMAgentCore:
    """Core operations shared by CLI and future desktop UI."""

    def __init__(
        self,
        workspace: str | Path = ".",
        llm_client: Optional[OpenAICompatibleClient] = None,
        provider: Optional[ProviderConfig] = None,
    ):
        self.store = MemoryStore(workspace)
        self.llm_client = llm_client
        self.provider = provider

    def new_task(
        self,
        project_name: str,
        idea: str,
        user_name: str = "zhaoyu",
        use_llm: bool = True,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> TaskResult:
        meta = self.store.init_task(project_name=project_name, user_name=user_name)
        self.store.log("new", f"创建任务：{project_name}", meta)
        goal = _normalize_goal(idea, project_name)
        created_at = now_iso()
        self.store.write_artifact(
            "requirements",
            render_template(
                "requirements.md",
                project_name=project_name,
                user_name=user_name,
                created_at=created_at,
                one_sentence_goal=goal,
                conversation_summary=_conversation_summary(idea),
            ),
            meta,
        )
        self.store.write_artifact(
            "decisions",
            render_template(
                "decisions.md",
                project_name=project_name,
                created_at=created_at,
            ),
            meta,
        )
        self.store.write_artifact(
            "conversation",
            f"# 需求澄清对话：{project_name}\n\n",
            meta,
        )
        if idea.strip():
            self.store.append_conversation(user_name, idea, meta)
            self.store.log("conversation", "记录初始 idea", meta)
        if use_llm and idea.strip():
            return self._run_pm(meta, latest_input=idea, on_token=on_token)
        return TaskResult(meta=meta, message="任务已创建，进入需求澄清阶段")

    def resume(
        self,
        user_input: str,
        ready: bool = False,
        use_llm: bool = True,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> TaskResult:
        meta = self.store.load_meta()
        if not user_input.strip() and not ready:
            return TaskResult(meta=meta, message="没有新的输入，状态未变化")

        if user_input.strip():
            self.store.append_conversation(meta.user_name, user_input, meta)
            self.store.log("conversation", "追加用户澄清输入", meta)

        if use_llm:
            latest_input = user_input
            if ready:
                latest_input = (latest_input + "\n\n" if latest_input else "") + "用户手动标记：需求信息已足够，请输出完整 requirements.md。"
            return self._run_pm(meta, latest_input=latest_input, on_token=on_token)

        should_mark_ready = ready or _contains_convergence_marker(user_input)
        if should_mark_ready and meta.status == "clarifying":
            meta = self.store.update_status("ready_for_approval")
            self.store.log("status", "离线模式标记需求待审批", meta)
            return TaskResult(meta=meta, message="已标记为待审批，可检查 requirements.md 并执行 export")

        self.store.save_meta(meta)
        return TaskResult(meta=meta, message="已追加需求澄清输入")

    def status(self) -> tuple[PMMeta, dict[str, bool]]:
        meta = self.store.load_meta()
        return meta, self.store.artifact_status(meta)

    def export(self, target: str = "generic", force: bool = False) -> ExportResult:
        return export_handoff(self.store, target=target, force=force)

    def assess(self) -> ScopeAssessment:
        meta = self.store.load_meta()
        requirements = self.store.read_artifact("requirements", meta)
        conversation = self.store.read_artifact("conversation", meta)
        decisions = self.store.read_artifact("decisions", meta)
        assessment = assess_scope(meta.project_name, requirements, conversation, decisions)
        self.store.write_artifact("project_plan", assessment.to_markdown(meta.project_name), meta)
        self.store.log("assess", f"需求规模评估完成：{assessment.level}/{assessment.score}", meta)
        return assessment

    def lint(self, fix: bool = False) -> LintResult:
        meta = self.store.load_meta()
        requirements = self.store.read_artifact("requirements", meta)
        if fix:
            cleaned = clean_requirements_document(requirements)
            if cleaned != requirements:
                self.store.write_artifact("requirements", cleaned, meta)
                requirements = cleaned
        result = lint_requirements(requirements)
        self.store.write_artifact("lint_report", result.to_markdown(), meta)
        issue_summary = f"{len(result.issues)} 个问题，{'通过' if result.passed else '存在 error'}"
        self.store.log("lint", issue_summary, meta)
        return result

    def approve(self) -> TaskResult:
        meta = self.store.load_meta()
        if meta.status not in {"ready_for_approval", "approved"}:
            self.store.log("approve", f"审批被拒绝：当前状态 {meta.status}", meta)
            return TaskResult(meta=meta, message=f"当前状态是 {meta.status}，还不能审批。请先生成并打磨需求文档。")
        lint_result = self.lint(fix=True)
        blocking = [issue for issue in lint_result.issues if issue.severity == "error"]
        if blocking:
            detail = "；".join(issue.message for issue in blocking[:3])
            self.store.log("approve", f"审批被拒绝：仍有阻断问题：{detail}", meta)
            return TaskResult(
                meta=self.store.load_meta(),
                message=f"审批被拒绝：仍有未解决的需求问题。请继续确认或执行 /polish。{detail}",
            )
        meta = self.store.update_status("approved")
        self.store.log("approve", "需求已审批", meta)
        return TaskResult(meta=meta, message="需求已审批，可以导出开发交接提示词")

    def polish(self, use_llm: bool = True) -> TaskResult:
        meta = self.store.load_meta()
        requirements = clean_requirements_document(self.store.read_artifact("requirements", meta))
        self.store.write_artifact("requirements", requirements, meta)
        self.store.log("polish", "开始需求按摩：已先清洗 requirements.md", meta)
        lint_result = self.lint()
        if not use_llm:
            self.store.log("polish", "仅执行本地清洗和 lint，未调用 LLM", meta)
            return TaskResult(meta=self.store.load_meta(), message="已完成本地清洗和 lint")

        agent = RequirementPolisher(self.store, llm_client=self.llm_client, provider=self.provider)
        try:
            polish_result = agent.run(meta, lint_result=lint_result)
        except (ConfigError, LLMError) as exc:
            self.store.log("polish", f"LLM polish 未运行：{exc}", meta)
            return TaskResult(meta=self.store.load_meta(), message=f"已完成本地清洗，但 LLM polish 未运行：{exc}")
        if polish_result.requirements:
            self.store.write_artifact("requirements", clean_requirements_document(polish_result.requirements), meta)
        if polish_result.product_spec:
            self.store.write_artifact("product_spec", polish_result.product_spec.strip() + "\n", meta)
        if polish_result.decisions:
            self.store.write_artifact("decisions", polish_result.decisions.strip() + "\n", meta)
        meta = self.store.update_status("ready_for_approval")
        self.store.log("polish", "需求按摩完成：更新 requirements/product_spec/decisions", meta)
        return TaskResult(meta=meta, message="已完成需求按摩，requirements.md 和 product_spec.md 已更新", pm_output=polish_result.summary)

    def logs(self, limit: int = 50):
        meta = self.store.load_meta()
        return self.store.activity_log(meta).tail(limit=limit)

    def _run_pm(
        self,
        meta: PMMeta,
        latest_input: str,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> TaskResult:
        agent = PMAgent(self.store, llm_client=self.llm_client, provider=self.provider)
        try:
            self.store.log("llm", "开始调用 PM Agent", meta)
            run_result = agent.run(meta, latest_input=latest_input, on_token=on_token)
        except (ConfigError, LLMError) as exc:
            self.store.save_meta(meta)
            self.store.log("llm", f"PM LLM 未运行：{exc}", meta)
            return TaskResult(
                meta=meta,
                message=f"任务已记录，但 PM LLM 未运行：{exc}",
            )

        meta.status = run_result.status
        self.store.save_meta(meta)
        self.store.log("llm", f"PM Agent 完成：{run_result.message}", meta)
        return TaskResult(
            meta=meta,
            message=run_result.message,
            pm_output=run_result.content,
        )


def _contains_convergence_marker(text: str) -> bool:
    normalized = text.strip()
    return any(marker in normalized for marker in CONVERGENCE_MARKERS)


def _normalize_goal(idea: str, project_name: str) -> str:
    stripped = " ".join(idea.split())
    if stripped:
        return stripped
    return f"澄清并定义 {project_name} 的产品需求。"


def _conversation_summary(idea: str) -> str:
    if idea.strip():
        return f"- 用户初始想法：{idea.strip()}"
    return "- 尚未提供初始想法。"


@dataclass(frozen=True)
class PolishResult:
    requirements: str
    product_spec: str
    decisions: str
    summary: str


class RequirementPolisher:
    """LLM-backed requirement polishing without crossing into technical design."""

    def __init__(
        self,
        store: MemoryStore,
        llm_client: Optional[OpenAICompatibleClient] = None,
        provider: Optional[ProviderConfig] = None,
    ):
        self.store = store
        self.llm_client = llm_client or OpenAICompatibleClient(timeout=300.0)
        self.provider = provider

    def run(self, meta: PMMeta, lint_result: LintResult) -> PolishResult:
        from .config import resolve_provider

        provider = self.provider or resolve_provider()
        response = self.llm_client.complete(
            provider=provider,
            system_prompt=_polish_system_prompt(),
            prompt=self._build_prompt(meta, lint_result),
            temperature=0.2,
            max_tokens=4096,
        )
        return _parse_polish_response(response.content)

    def _build_prompt(self, meta: PMMeta, lint_result: LintResult) -> str:
        requirements = self.store.read_artifact("requirements", meta)
        conversation = self.store.read_artifact("conversation", meta)
        decisions = self.store.read_artifact("decisions", meta)
        return (
            f"项目名：{meta.project_name}\n"
            f"用户：{meta.user_name}\n\n"
            "# 当前 requirements.md\n"
            f"{requirements}\n\n"
            "# 当前 decisions.md\n"
            f"{decisions}\n\n"
            "# 对话记录\n"
            f"{conversation}\n\n"
            "# lint 报告\n"
            f"{lint_result.to_markdown()}\n\n"
            "请输出三个文档片段，并严格使用以下标记包裹：\n"
            "<!-- REQUIREMENTS_MD -->\n"
            "清洗后的正式需求文档，只能从 `# 需求文档` 开始。\n"
            "<!-- PRODUCT_SPEC_MD -->\n"
            "开发就绪产品规格，只写产品行为、字段规则、成功/失败反馈、异常场景，不写技术方案。\n"
            "<!-- DECISIONS_MD -->\n"
            "产品决策记录，区分已确认决策和 PM 默认假设。\n"
            "<!-- SUMMARY -->\n"
            "用 3 条以内说明本次打磨做了什么。"
            "\n\n决策分类要求：凡是影响用户体验、功能范围、数据行为、验收标准、交付使用的选择，"
            "都必须作为待用户确认的问题，给出 2-3 个选项、优缺点和推荐项；不要放进“交给开发自行决定”。"
            "只有纯实现路径（具体框架、库、语言、CSS 技术等）才能交给开发，但必须写清产品约束。"
        )


def _polish_system_prompt() -> str:
    return (
        "你是 PM Agent 的需求质量编辑器。你的职责是把已有需求打磨为开发就绪的产品需求，"
        "但不能做技术详细设计。\n"
        "你必须从反对者、审稿人和风险负责人角度审查需求，不附和、不糊弄，先找漏洞、反例、边界和隐藏代价。\n"
        "必须保留用户已确认的产品决策；遇到歧义不要擅自拍板。\n"
        "如果发现仍有需要用户拍板的产品问题，必须在 SUMMARY 中明确提示继续沟通，不要把它写成已确认需求。\n"
        "最终可审批文档不能出现“未明确/待确认/接受假设/待用户填写”。\n"
        "对需要用户选择的产品问题，要给出 2-3 个选项、各自优缺点、推荐项，供下一轮对话确认。\n"
        "不能把分页/滚动加载、富文本能力、图片处理体验、端口冲突体验、主题偏好持久化、删除恢复策略等影响体验或验收的事项交给开发自行决定。\n"
        "可以交给开发的只有纯实现路径，但必须保留产品约束。\n"
        "不要写代码、数据库表、API、技术栈、组件拆分、算法。\n"
        "可以补充产品层面的功能规格，例如入口、字段规则、成功反馈、失败反馈、异常场景、验收标准。\n"
        "输出必须使用用户消息要求的 HTML 注释标记。"
    )


def _parse_polish_response(content: str) -> PolishResult:
    return PolishResult(
        requirements=_extract_marked_section(content, "REQUIREMENTS_MD"),
        product_spec=_extract_marked_section(content, "PRODUCT_SPEC_MD"),
        decisions=_extract_marked_section(content, "DECISIONS_MD"),
        summary=_extract_marked_section(content, "SUMMARY") or "需求已打磨。",
    )


def _extract_marked_section(content: str, marker: str) -> str:
    start = f"<!-- {marker} -->"
    start_index = content.find(start)
    if start_index < 0:
        return ""
    body_start = start_index + len(start)
    next_index = content.find("<!-- ", body_start)
    if next_index < 0:
        return content[body_start:].strip()
    return content[body_start:next_index].strip()
