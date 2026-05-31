"""Export development handoff packages."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict

from .memory import MemoryStore
from .template_loader import render_template


SUPPORTED_TARGETS = {"generic", "gpt", "claude", "codex", "cursor"}


TARGET_NOTES = {
    "generic": "面向通用开发型 AI。",
    "gpt": "面向 GPT，要求先确认阻塞问题，再给出实现计划。",
    "claude": "面向 Claude，要求保持上下文结构清晰，避免擅自扩大范围。",
    "codex": "面向 Codex，要求直接在仓库中修改文件，并在完成后说明验证方式。",
    "cursor": "面向 Cursor，要求按文件粒度说明变更，并避免无关重构。",
}


@dataclass(frozen=True)
class ExportResult:
    target: str
    path: str
    root_path: str
    root_paths: Dict[str, str]
    content: str


def export_handoff(store: MemoryStore, target: str = "generic", force: bool = False) -> ExportResult:
    normalized = target.lower().strip() or "generic"
    if normalized not in SUPPORTED_TARGETS:
        supported = ", ".join(sorted(SUPPORTED_TARGETS))
        raise ValueError(f"不支持的 target: {target}。可选: {supported}")

    meta = store.load_meta()
    if meta.status not in {"approved", "exported"} and not force:
        raise ValueError("需求尚未审批。请先执行 approve，或使用 --force 强制导出。")

    requirements = store.read_artifact("requirements", meta).strip()
    project_plan = store.read_artifact("project_plan", meta).strip()
    product_spec = store.read_artifact("product_spec", meta).strip()
    if not product_spec:
        product_spec = _build_missing_product_spec(meta.project_name)
        store.write_artifact("product_spec", product_spec, meta)
    acceptance_protocol = store.read_artifact("acceptance_protocol", meta).strip()
    if not acceptance_protocol:
        acceptance_protocol = _build_acceptance_protocol(
            project_name=meta.project_name,
            requirements=requirements,
            product_spec=product_spec,
        )
        store.write_artifact("acceptance_protocol", acceptance_protocol, meta)
    decisions = store.read_artifact("decisions", meta).strip()
    lint_report = store.read_artifact("lint_report", meta).strip()

    content = render_template(
        "handoff_prompt.md",
        project_name=meta.project_name,
        target=normalized,
        target_note=TARGET_NOTES[normalized],
        project_plan=project_plan or "（暂无项目拆解计划）",
        requirements=requirements or "（暂无需求文档）",
        product_spec=product_spec or "（暂无产品规格）",
        acceptance_protocol=acceptance_protocol or "（暂无验收协议）",
        decisions=decisions or "（暂无产品决策记录）",
        lint_report=lint_report or "（暂无需求质量检查报告）",
    )
    store.write_artifact("handoff_prompt", content, meta)

    export_path = store.resolve_workspace_path(f".pmmemory/exports/{normalized}.md")
    export_path.parent.mkdir(parents=True, exist_ok=True)
    export_path.write_text(content, encoding="utf-8")

    root_paths = _write_root_handoff_files(
        store,
        target=normalized,
        project_plan=project_plan,
        requirements=requirements,
        product_spec=product_spec,
        acceptance_protocol=acceptance_protocol,
        handoff_prompt=content,
    )
    _verify_root_handoff_files(
        root_paths,
        {
            "project_plan": project_plan,
            "requirements": requirements,
            "product_spec": product_spec,
            "acceptance_protocol": acceptance_protocol,
            "handoff_prompt": content,
            "target_handoff": content,
        },
    )
    root_export_path = store.resolve_workspace_path(f"handoff_{normalized}.md")

    meta.status = "exported"
    store.save_meta(meta)
    store.log("export", f"导出 {normalized} handoff：{export_path}", meta)
    store.log("export_root_copy", f"根目录交接文件：{', '.join(root_paths.values())}", meta)
    return ExportResult(
        target=normalized,
        path=str(export_path),
        root_path=str(root_export_path),
        root_paths=root_paths,
        content=content,
    )


def _write_root_handoff_files(
    store: MemoryStore,
    *,
    target: str,
    project_plan: str,
    requirements: str,
    product_spec: str,
    acceptance_protocol: str,
    handoff_prompt: str,
) -> Dict[str, str]:
    root_files = {
        "project_plan": ("project_plan.md", project_plan),
        "requirements": ("requirements.md", requirements),
        "product_spec": ("product_spec.md", product_spec),
        "acceptance_protocol": ("acceptance_protocol.md", acceptance_protocol),
        "handoff_prompt": ("handoff_prompt.md", handoff_prompt),
        "target_handoff": (f"handoff_{target}.md", handoff_prompt),
    }
    written: Dict[str, str] = {}
    for key, (filename, body) in root_files.items():
        path = store.resolve_workspace_path(filename)
        path.write_text((body or "").rstrip() + "\n", encoding="utf-8")
        written[key] = str(path)
    return written


def _verify_root_handoff_files(paths: Dict[str, str], expected: Dict[str, str]) -> None:
    for key, path_text in paths.items():
        target = Path(path_text)
        if not target.exists():
            raise ValueError(f"导出失败，缺少根目录文件：{target}")
        actual = target.read_text(encoding="utf-8").strip()
        expected_text = (expected.get(key) or "").strip()
        if actual != expected_text:
            raise ValueError(f"导出失败，根目录文件不一致：{target}")


def _build_acceptance_protocol(project_name: str, requirements: str, product_spec: str) -> str:
    checklist_items = _extract_checklist_items(requirements)
    if not checklist_items:
        checklist_items = ["需求文档中的核心功能均可被人工验证"]

    rows = []
    for index, item in enumerate(checklist_items, start=1):
        rows.append(
            f"| AC-{index:03d} | P0 | {item} | 按需求文档执行端到端人工验证 | 截图、录屏或命令输出 | 待验证 |"
        )

    product_spec_note = "以 product_spec.md 中的产品行为、字段规则、反馈和异常场景为准。"
    if not product_spec.strip():
        product_spec_note = "当前 product_spec.md 为空，验收时必须回到 requirements.md 逐条核对。"

    return (
        f"# 验收协议：{project_name}\n\n"
        "## 1. 协议用途\n"
        "- 本文档定义开发完成后的验收口径，只描述如何判断是否满足需求，不替代测试执行。\n"
        "- 开发 Agent 需要按本协议自检，并在交付说明中提供对应证据。\n\n"
        "## 2. 验收依据\n"
        "- `requirements.md`：产品需求与范围边界。\n"
        f"- `product_spec.md`：{product_spec_note}\n"
        "- `handoff_prompt.md`：开发执行约束与交接说明。\n\n"
        "## 3. P0 验收项\n"
        "| 编号 | 优先级 | 验收项 | 验证方式 | 证据要求 | 结果 |\n"
        "|---|---|---|---|---|---|\n"
        + "\n".join(rows)
        + "\n\n"
        "## 4. 阻断规则\n"
        "- 任一 P0 验收项失败，不得声明开发完成。\n"
        "- 发现需求冲突、缺失关键决策或验收口径不可验证时，必须停止并返回问题，而不是自行扩大范围。\n"
        "- 不得把未确认的产品体验、功能范围、数据行为或验收标准交给开发自行决定。\n\n"
        "## 5. 验收报告模板\n"
        "| 验收项编号 | 结果 | 证据 | 备注 |\n"
        "|---|---|---|---|\n"
        "| AC-001 | 通过/失败 |  |  |\n"
    )


def _build_missing_product_spec(project_name: str) -> str:
    return (
        f"# 产品规格：{project_name}\n\n"
        "## 当前状态\n"
        "- 尚未生成独立产品规格文档。\n"
        "- 开发 Agent 必须以 `requirements.md` 中的需求、范围边界和验收标准为准。\n"
        "- 如果发现字段规则、异常场景、成功/失败反馈缺失，必须停止并返回问题，不得自行补产品决策。\n"
    )


def _extract_checklist_items(markdown: str) -> list[str]:
    items: list[str] = []
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("- [ ]"):
            item = stripped.removeprefix("- [ ]").strip()
        elif stripped.startswith("- [x]") or stripped.startswith("- [X]"):
            item = stripped[5:].strip()
        else:
            continue
        if item:
            items.append(item)
    return items
