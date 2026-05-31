"""LLM-backed PM Agent runner."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from typing import Callable, Optional

from .config import ProviderConfig, resolve_provider
from .llm_client import LLMError, OpenAICompatibleClient
from .memory import MemoryStore
from .models import PMMeta
from .quality import clean_requirements_document


@dataclass(frozen=True)
class PMRunResult:
    status: str
    content: str
    message: str


class PMAgent:
    """Runs the PM prompt against an OpenAI-compatible model."""

    def __init__(
        self,
        store: MemoryStore,
        llm_client: Optional[OpenAICompatibleClient] = None,
        provider: Optional[ProviderConfig] = None,
    ):
        self.store = store
        self.llm_client = llm_client or OpenAICompatibleClient()
        self.provider = provider

    def run(
        self,
        meta: PMMeta,
        latest_input: str = "",
        on_token: Optional[Callable[[str], None]] = None,
    ) -> PMRunResult:
        provider = self.provider or resolve_provider()
        prompt = self.build_prompt(meta, latest_input)
        if on_token is not None:
            response = self.llm_client.complete_stream(
                provider=provider,
                system_prompt=self.load_system_prompt(meta),
                prompt=prompt,
                temperature=0.4,
                on_token=on_token,
            )
        else:
            response = self.llm_client.complete(
                provider=provider,
                system_prompt=self.load_system_prompt(meta),
                prompt=prompt,
                temperature=0.4,
            )
        content = response.content.strip() + "\n"
        if is_requirements_document(content):
            self.store.write_artifact("requirements", clean_requirements_document(content), meta)
            return PMRunResult(
                status="ready_for_approval",
                content=content,
                message="PM Agent 已产出 requirements.md，等待审批",
            )
        self.store.append_conversation("PM Agent", content, meta)
        return PMRunResult(
            status="clarifying",
            content=content,
            message="PM Agent 已继续追问，等待用户补充",
        )

    def load_system_prompt(self, meta: PMMeta) -> str:
        prompt = resources.files("pm_agent.prompts").joinpath("pm-agent.md").read_text(encoding="utf-8")
        return prompt.format(user_name=meta.user_name)

    def build_prompt(self, meta: PMMeta, latest_input: str) -> str:
        conversation = self.store.read_artifact("conversation", meta).strip() or "（暂无对话）"
        requirements = self.store.read_artifact("requirements", meta).strip() or "（暂无需求文档）"
        decisions = self.store.read_artifact("decisions", meta).strip() or "（暂无产品决策记录）"
        return (
            f"项目名：{meta.project_name}\n"
            f"用户：{meta.user_name}\n"
            f"当前状态：{meta.status}\n\n"
            f"# 最新用户输入\n{latest_input or '（无）'}\n\n"
            f"# 当前对话记录\n{conversation}\n\n"
            f"# 当前 requirements.md 草稿\n{requirements}\n\n"
            f"# 当前产品决策记录\n{decisions}\n\n"
            "请根据 system prompt 继续 PM 工作。\n"
            "事实优先级：最新用户输入 > 当前正式 requirements.md 草稿 > 产品决策记录 > 历史对话。\n"
            "历史对话中的 PM 追问如果已经被最新用户输入或 requirements.md 的“已确认决策/待用户确认：无”覆盖，"
            "不得继续当成未解决问题重复提问。\n"
            "如果当前状态是 approved 或 exported，除非用户明确要求“修改需求/变更需求/重新打开”，"
            "不要重新进入澄清，也不要提出新问题；应告知当前没有待澄清问题。\n"
            "如果信息仍不足，只输出下一轮给用户的问题或确认清单，每轮最多 3 个问题。\n"
            "如果用户已经表达“够了/可以了/开始吧/先这样”等收敛意图，或信息已经足够，"
            "请严格输出完整 requirements.md，必须包含 `# 需求文档` 和 `## 验收标准`。\n"
            "不要输出代码，不要调用开发智能体。"
        )


def is_requirements_document(content: str) -> bool:
    return "# 需求文档" in content and "## 验收标准" in content
