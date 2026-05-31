import tempfile
import unittest
from pathlib import Path

import yaml
from typer.testing import CliRunner

from pm_agent.config import ProviderConfig
from pm_agent.cli import app
from pm_agent.core import PMAgentCore
from pm_agent.template_loader import render_template


class FakeResponse:
    def __init__(self, content):
        self.content = content


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        content = self.responses.pop(0)
        return FakeResponse(content)


class CoreTest(unittest.TestCase):
    def test_template_renderer_tolerates_missing_optional_fields(self):
        content = render_template(
            "handoff_prompt.md",
            project_name="demo",
            target="codex",
            target_note="note",
            requirements="req",
            product_spec="spec",
            acceptance_protocol="acceptance",
            decisions="decisions",
            lint_report="lint",
        )

        self.assertIn("demo", content)
        self.assertNotIn("{project_plan}", content)

    def test_new_resume_export_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            result = core.new_task("demo", "做一个本地记账工具", user_name="cc", use_llm=False)
            self.assertEqual(result.meta.status, "clarifying")
            self.assertTrue((Path(tmp) / ".pmmemory" / "requirements.md").exists())

            result = core.resume("先这样，可以了", use_llm=False)
            self.assertEqual(result.meta.status, "ready_for_approval")

            exported = core.export("codex", force=True)
            self.assertEqual(exported.target, "codex")
            self.assertTrue((Path(tmp) / ".pmmemory" / "exports" / "codex.md").exists())
            self.assertTrue((Path(tmp) / "project_plan.md").exists())
            self.assertTrue((Path(tmp) / ".pmmemory" / "acceptance_protocol.md").exists())
            self.assertTrue((Path(tmp) / "requirements.md").exists())
            self.assertTrue((Path(tmp) / "product_spec.md").exists())
            self.assertTrue((Path(tmp) / "acceptance_protocol.md").exists())
            self.assertTrue((Path(tmp) / "handoff_prompt.md").exists())
            self.assertTrue((Path(tmp) / "handoff_codex.md").exists())
            self.assertEqual(exported.root_path, str(Path(tmp) / "handoff_codex.md"))
            self.assertEqual(exported.root_paths["target_handoff"], str(Path(tmp) / "handoff_codex.md"))
            self.assertIn("开发交接提示词：demo", exported.content)

    def test_assess_large_requirement_writes_project_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task(
                "platform",
                "做一个平台，包含管理员、用户、商家、客户、登录、权限、后台、支付、订单、审核、消息、统计、导入、导出、协作。",
                user_name="cc",
                use_llm=False,
            )

            assessment = core.assess()

            self.assertTrue(assessment.should_decompose)
            self.assertTrue((Path(tmp) / ".pmmemory" / "project_plan.md").exists())
            project_plan = (Path(tmp) / ".pmmemory" / "project_plan.md").read_text(encoding="utf-8")
            self.assertIn("项目拆解计划", project_plan)
            self.assertIn("必须先做", project_plan)

    def test_llm_clarifying_response_is_appended_to_conversation(self):
        client = FakeClient(["我先确认 2 个问题：\n1. 输入是什么？\n2. 输出保存到哪里？"])
        provider = ProviderConfig(api_key="sk-test", base_url="https://example.test/v1", model="mock")
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp, llm_client=client, provider=provider)
            result = core.new_task("demo", "做一个工具", user_name="cc")

            self.assertEqual(result.meta.status, "clarifying")
            self.assertIn("输入是什么", result.pm_output)
            conversation = (Path(tmp) / ".pmmemory" / "conversation.md").read_text(encoding="utf-8")
            self.assertIn("PM Agent", conversation)
            self.assertEqual(len(client.calls), 1)

    def test_llm_requirements_response_marks_ready_for_approval(self):
        content = """# 需求文档：demo

> 状态：待审批
> PM Agent 版本：v0.1
> 用户：cc
> 创建时间：2026-05-30T00:00:00+08:00

## 一句话目标
做一个本地记账工具

## 输入
- 数据来源：手动输入
- 格式：金额和备注
- 规模假设：个人使用

## 输出
- 产物形态：本地记录
- 交付位置：本地
- 成功标准：可新增和查看记录

## 范围

### 做什么
- 新增记账记录

### 不做什么
- 不做云同步

## 验收标准
- [ ] 可新增记录

## PM Agent 主动暴露的不确定点

| 不确定点 | PM 的假设 | 用户决定 |
|---|---|---|
| 存储方式 | 本地文件 | 已确认 |

## 对话历史摘要
- 用户需要本地记账工具
"""
        client = FakeClient([content])
        provider = ProviderConfig(api_key="sk-test", base_url="https://example.test/v1", model="mock")
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp, llm_client=client, provider=provider)
            result = core.new_task("demo", "做一个本地记账工具，可以了", user_name="cc")

            self.assertEqual(result.meta.status, "ready_for_approval")
            requirements = (Path(tmp) / ".pmmemory" / "requirements.md").read_text(encoding="utf-8")
            self.assertIn("# 需求文档：demo", requirements)
            self.assertTrue(requirements.startswith("# 需求文档：demo"))

    def test_lint_fix_cleans_conversation_before_requirements(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task("demo", "做一个工具", user_name="cc", use_llm=False)
            req_path = Path(tmp) / ".pmmemory" / "requirements.md"
            req_path.write_text("好的，先确认。\n\n# 需求文档：demo\n\n## 一句话目标\nx\n", encoding="utf-8")

            result = core.lint(fix=True)

            self.assertTrue(req_path.read_text(encoding="utf-8").startswith("# 需求文档：demo"))
            self.assertFalse(result.passed)
            self.assertTrue((Path(tmp) / ".pmmemory" / "lint_report.md").exists())

    def test_export_requires_approval_unless_forced(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task("demo", "做一个工具", user_name="cc", use_llm=False)
            core.resume("够了", use_llm=False)

            with self.assertRaises(ValueError):
                core.export("codex")

            forced = core.export("codex", force=True)
            self.assertTrue(Path(forced.path).exists())
            self.assertTrue(Path(forced.root_path).exists())
            self.assertTrue((Path(tmp) / "acceptance_protocol.md").exists())

            events = core.logs()
            self.assertTrue(any(event.action == "export" for event in events))

    def test_resume_after_export_does_not_reopen_without_explicit_change(self):
        client = FakeClient(["不应该被调用"])
        provider = ProviderConfig(api_key="sk-test", base_url="https://example.test/v1", model="mock")
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp, llm_client=client, provider=provider)
            core.new_task("demo", "做一个工具", user_name="cc", use_llm=False)
            core.resume("够了", use_llm=False)
            core.export("codex", force=True)

            result = core.resume("还有哪些问题需要澄清", use_llm=True)

            self.assertEqual(result.meta.status, "exported")
            self.assertIn("状态未变化", result.message)
            self.assertIn("当前没有阻塞性的待确认问题", result.pm_output)
            self.assertEqual(len(client.calls), 0)
            conversation = (Path(tmp) / ".pmmemory" / "conversation.md").read_text(encoding="utf-8")
            self.assertNotIn("还有哪些问题需要澄清", conversation)

    def test_approve_blocks_unresolved_decisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task("demo", "做一个工具", user_name="cc", use_llm=False)
            req_path = Path(tmp) / ".pmmemory" / "requirements.md"
            req_path.write_text(
                """# 需求文档：demo

## 一句话目标
做一个工具

## 输入
- 数据来源：用户输入

## 输出
- 产物形态：本地工具

## 范围

### 做什么
- 做核心功能

### 不做什么
- 不做云同步

## 验收标准
- [ ] 可完成核心功能

## PM Agent 主动暴露的不确定点
| 不确定点 | 选项与优缺点 | 用户决定 |
|---|---|---|
| 删除策略 | 硬删除/软删除 | 未明确 |

## 对话历史摘要
- 用户提出想法
""",
                encoding="utf-8",
            )
            core.store.update_status("ready_for_approval")

            result = core.approve()

            self.assertNotEqual(result.meta.status, "approved")
            self.assertIn("审批被拒绝", result.message)
            queue = yaml.safe_load((Path(tmp) / ".pmmemory" / "issues.yaml").read_text(encoding="utf-8"))
            self.assertGreater(queue["blocking_open_count"], 0)

    def test_lint_syncs_issue_queue_and_resolves_fixed_issues(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task("demo", "做一个工具", user_name="cc", use_llm=False)
            req_path = Path(tmp) / ".pmmemory" / "requirements.md"
            req_path.write_text(
                """# 需求文档：demo

## 一句话目标
做一个工具

## 输入
- 数据来源：用户输入

## 输出
- 产物形态：本地工具

## 范围

### 做什么
- 做核心功能

### 不做什么
- 不做云同步

## 验收标准
- [ ] 可完成核心功能

## 决策状态

### 已确认决策
- 本地单用户

### 待用户确认
- 删除策略未明确

## 对话历史摘要
- 用户提出想法
""",
                encoding="utf-8",
            )

            first = core.lint()
            first_queue = yaml.safe_load((Path(tmp) / ".pmmemory" / "issues.yaml").read_text(encoding="utf-8"))

            self.assertFalse(first.passed)
            self.assertGreater(first_queue["blocking_open_count"], 0)

            req_path.write_text(
                req_path.read_text(encoding="utf-8").replace("- 删除策略未明确", "- 无"),
                encoding="utf-8",
            )
            second = core.lint()
            second_queue = yaml.safe_load((Path(tmp) / ".pmmemory" / "issues.yaml").read_text(encoding="utf-8"))

            self.assertTrue(second.passed)
            self.assertEqual(second_queue["blocking_open_count"], 0)
            self.assertGreater(second_queue["resolved_count"], 0)

    def test_doctor_detects_stale_root_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task("demo", "做一个工具", user_name="cc", use_llm=False)
            core.resume("够了", use_llm=False)
            core.lint()
            core.export("codex", force=True)
            root_requirements = Path(tmp) / "requirements.md"
            root_requirements.write_text(root_requirements.read_text(encoding="utf-8") + "\n旧文件污染\n", encoding="utf-8")

            result = core.doctor()

            self.assertTrue(any(issue.code == "DOCTOR_ROOT_EXPORT_STALE" for issue in result.issues))
            self.assertTrue((Path(tmp) / ".pmmemory" / "doctor_report.md").exists())
            queue = yaml.safe_load((Path(tmp) / ".pmmemory" / "issues.yaml").read_text(encoding="utf-8"))
            self.assertTrue(any(item["source"] == "doctor_report.md" for item in queue["issues"]))

    def test_review_syncs_product_review_issues(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task("demo", "做一个工具", user_name="cc", use_llm=False)
            req_path = Path(tmp) / ".pmmemory" / "requirements.md"
            req_path.write_text(
                """# 需求文档：demo

## 一句话目标
做一个工具

## 输入
- 数据来源：用户输入

## 输出
- 产物形态：本地工具

## 范围

### 做什么
- 做核心功能

### 不做什么
- 不做云同步

## 验收标准
- [ ] 可完成核心功能

## 对话历史摘要
- 用户提出想法
""",
                encoding="utf-8",
            )

            result = core.review()

            self.assertFalse(result.passed)
            self.assertTrue(any(issue.code == "REVIEW_TOO_FEW_ACCEPTANCE_CHECKS" for issue in result.issues))
            self.assertTrue((Path(tmp) / ".pmmemory" / "review_report.md").exists())
            queue = yaml.safe_load((Path(tmp) / ".pmmemory" / "issues.yaml").read_text(encoding="utf-8"))
            self.assertGreater(queue["blocking_open_count"], 0)
            self.assertTrue(any(item["source"] == "review_report.md" for item in queue["issues"]))

    def test_lint_blocks_product_decision_delegated_to_developer(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task("demo", "做一个博客", user_name="cc", use_llm=False)
            req_path = Path(tmp) / ".pmmemory" / "requirements.md"
            req_path.write_text(
                """# 需求文档：demo

## 一句话目标
做一个博客

## 输入
- 数据来源：后台输入

## 输出
- 产物形态：本地网站

## 范围

### 做什么
- 展示文章列表

### 不做什么
- 不做登录

## 验收标准
- [ ] 能查看文章列表

## 决策状态

### 已确认决策
- 本地单用户

### 待用户确认
- 无

### 交给开发自行决定的技术细节
- 列表页分页方式（分页或滚动加载均可）

## 对话历史摘要
- 用户需要博客
""",
                encoding="utf-8",
            )

            lint = core.lint()

            self.assertFalse(lint.passed)
            self.assertTrue(any(issue.code == "PRODUCT_DECISION_DELEGATED" for issue in lint.issues))

    def test_lint_allows_confirmed_none_and_product_constraints(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task("demo", "做一个博客", user_name="cc", use_llm=False)
            req_path = Path(tmp) / ".pmmemory" / "requirements.md"
            req_path.write_text(
                """# 需求文档：demo

## 一句话目标
做一个博客

## 输入
- 数据来源：后台输入

## 输出
- 产物形态：本地网站

## 范围

### 做什么
- 展示文章列表

### 不做什么
- 不做登录

## 验收标准
- [ ] 能查看文章列表

## 决策状态

### 已确认决策
- 本地单用户

### 待用户确认
- 无

### 交给开发自行决定的技术细节
- 富文本编辑器具体选型：产品约束：必须支持图片、链接，并保证编辑与展示一致
- 主题切换实现方式：产品约束：必须支持无闪烁和偏好持久化

## PM Agent 主动暴露的不确定点
| 不确定点 | 选项与优缺点 | 用户决定 |
|---|---|---|
| 无 | 无 | 全部已确认 |

## 对话历史摘要
- 用户要求继续确认所有未明确决策
""",
                encoding="utf-8",
            )

            lint = core.lint()

            self.assertTrue(lint.passed, [issue.message for issue in lint.issues])

    def test_clean_requirements_truncates_embedded_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task("demo", "做一个工具", user_name="cc", use_llm=False)
            req_path = Path(tmp) / ".pmmemory" / "requirements.md"
            req_path.write_text(
                """# 需求文档：demo

## 一句话目标
做一个工具

## 输入
- 数据来源：用户输入

## 输出
- 产物形态：本地工具

## 范围

### 做什么
- 做核心功能

### 不做什么
- 不做云同步

## 验收标准
- [ ] 可完成核心功能

## 对话历史摘要
- 已确认

---

```markdown
# handoff_prompt.md

你是一个全栈开发工程师。
```
""",
                encoding="utf-8",
            )

            core.lint(fix=True)

            cleaned = req_path.read_text(encoding="utf-8")
            self.assertNotIn("handoff_prompt", cleaned)
            self.assertNotIn("全栈开发工程师", cleaned)

    def test_lint_allows_specific_sorting_implementation_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp)
            core.new_task("demo", "做一个工具", user_name="cc", use_llm=False)
            req_path = Path(tmp) / ".pmmemory" / "requirements.md"
            req_path.write_text(
                """# 需求文档：demo

## 一句话目标
做一个工具

## 输入
- 数据来源：用户输入

## 输出
- 产物形态：本地工具

## 范围

### 做什么
- 支持拖拽排序

### 不做什么
- 不做云同步

## 验收标准
- [ ] 可拖拽调整同级页面顺序

## 决策状态

### 已确认决策
- 侧边栏排序：同级页面支持自定义拖拽排序

### 待用户确认
- 无

### 交给开发自行决定的技术细节
- 具体拖拽排序实现方式（原生 HTML5 Drag and Drop / 第三方库）

## PM Agent 主动暴露的不确定点
| 不确定点 | 选项与优缺点 | 用户决定 |
|---|---|---|
| 无 | 无 | 已确认 |

## 对话历史摘要
- 已确认
""",
                encoding="utf-8",
            )

            lint = core.lint()

            self.assertTrue(lint.passed, [issue.message for issue in lint.issues])

    def test_polish_writes_product_spec_and_decisions(self):
        polish = """<!-- REQUIREMENTS_MD -->
# 需求文档：demo

## 一句话目标
做一个本地记账工具

## 输入
- 数据来源：用户手动输入
- 格式：金额、备注
- 规模假设：个人使用

## 输出
- 产物形态：本地工具
- 交付位置：本地
- 成功标准：可记录和查看账目

## 范围

### 做什么
- 新增账目

### 不做什么
- 不做云同步

## 验收标准
- [ ] 可新增账目

## PM Agent 主动暴露的不确定点

| 不确定点 | PM 的假设 | 用户决定 |
|---|---|---|
| 无 | 无 | 已确认 |

## 对话历史摘要
- 用户需要本地记账工具

<!-- PRODUCT_SPEC_MD -->
# 产品规格：demo

## 新增账目
- 入口：提供新增操作
- 成功反馈：保存后可在列表看到
- 失败反馈：金额为空时提示补充

<!-- DECISIONS_MD -->
# 产品决策记录：demo

## 已确认决策
| 编号 | 决策 | 原因 | 时间 |
|---|---|---|---|
| 0001 | 本地单用户 | 用户确认 |  |

## PM 默认假设
| 编号 | 假设 | 为什么需要假设 | 待用户确认 |
|---|---|---|---|

<!-- SUMMARY -->
- 已清洗需求
- 已补充产品规格
"""
        client = FakeClient([polish])
        provider = ProviderConfig(api_key="sk-test", base_url="https://example.test/v1", model="mock")
        with tempfile.TemporaryDirectory() as tmp:
            core = PMAgentCore(tmp, llm_client=client, provider=provider)
            core.new_task("demo", "做一个本地记账工具", user_name="cc", use_llm=False)

            result = core.polish()

            self.assertEqual(result.meta.status, "ready_for_approval")
            self.assertTrue((Path(tmp) / ".pmmemory" / "product_spec.md").exists())
            self.assertIn("已补充产品规格", result.pm_output)


class CLITest(unittest.TestCase):
    def test_cli_smoke_flow(self):
        runner = CliRunner()
        with tempfile.TemporaryDirectory() as tmp:
            result = runner.invoke(
                app,
                ["new", "--workspace", tmp, "--name", "demo", "--idea", "做一个本地记账工具", "--no-llm"],
            )
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("clarifying", result.output)

            result = runner.invoke(app, ["resume", "--workspace", tmp, "--input", "够了", "--no-llm"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("ready_for_approval", result.output)

            result = runner.invoke(app, ["status", "--workspace", tmp, "--json"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn('"project_name": "demo"', result.output)

            result = runner.invoke(app, ["assess", "--workspace", tmp])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertTrue((Path(tmp) / ".pmmemory" / "project_plan.md").exists())

            result = runner.invoke(app, ["lint", "--workspace", tmp])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertTrue((Path(tmp) / ".pmmemory" / "issues.yaml").exists())
            self.assertTrue((Path(tmp) / ".pmmemory" / "issues_report.md").exists())

            result = runner.invoke(app, ["issues", "--workspace", tmp])
            self.assertEqual(result.exit_code, 0, result.output)

            result = runner.invoke(app, ["export", "--workspace", tmp, "--target", "claude", "--force"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertTrue((Path(tmp) / ".pmmemory" / "exports" / "claude.md").exists())
            self.assertTrue((Path(tmp) / "project_plan.md").exists())
            self.assertTrue((Path(tmp) / "requirements.md").exists())
            self.assertTrue((Path(tmp) / "product_spec.md").exists())
            self.assertTrue((Path(tmp) / "acceptance_protocol.md").exists())
            self.assertTrue((Path(tmp) / "handoff_prompt.md").exists())
            self.assertTrue((Path(tmp) / "handoff_claude.md").exists())

            result = runner.invoke(app, ["doctor", "--workspace", tmp])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertTrue((Path(tmp) / ".pmmemory" / "doctor_report.md").exists())

            result = runner.invoke(app, ["review", "--workspace", tmp])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertTrue((Path(tmp) / ".pmmemory" / "review_report.md").exists())

            result = runner.invoke(app, ["logs", "--workspace", tmp])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("Activity Logs", result.output)


if __name__ == "__main__":
    unittest.main()
