# PM Agent

PM Agent 是一个本地运行的产品经理智能体，用来把模糊想法澄清成可交给开发智能体执行的需求交接包。

它不写代码，也不替代开发 Agent。它负责在开发开始前完成需求澄清、反对者审查、范围边界确认、产品规格整理、验收协议生成和开发交接。

## 核心定位

```text
PM Agent = AI 开发前的需求编译器
```

你可以用自然语言描述想法，PM Agent 会把它逐步整理为：

- `project_plan.md`：项目规模评估与模块拆解计划
- `requirements.md`：产品需求文档
- `product_spec.md`：产品规格文档
- `acceptance_protocol.md`：验收协议
- `handoff_prompt.md`：通用开发交接提示词
- `handoff_{target}.md`：面向指定开发智能体的交接提示词，例如 `handoff_codex.md`

## 适合场景

- 个人工具、Web 应用、桌面工具、小型 SaaS 的需求澄清
- 把一个想法整理成开发 Agent 可以执行的交接包
- 在写代码前确认范围、边界、验收标准和不确定点
- 对中大型需求先做模块拆解，再逐模块生成需求与验收协议
- 给 Codex、Claude、GPT、Cursor 等开发型 AI 准备输入文档

## 不适合场景

- 让 PM Agent 直接写代码
- 让 PM Agent 做技术架构、数据库表、API 设计、组件拆分
- 一次性把大型平台需求压成一份终极 PRD
- 让 PM Agent 替用户做产品决策

大型需求不是不能用 PM Agent，而是必须先拆解。PM Agent 会通过 `/assess` 生成 `project_plan.md`，建议按模块逐步推进。

## 设计原则

PM Agent 默认采用“反对者审查”原则：

- 不默认附和用户
- 先从反对者、审稿人、风险负责人角度审视需求
- 主动暴露漏洞、边界、反例和隐藏成本
- 影响用户体验、功能范围、数据行为、验收标准或交付使用的决策，必须让用户确认
- 纯技术实现路径可以交给开发，但必须保留产品约束

## 安装

进入项目目录后安装：

```powershell
pip install -e .
```

安装后可以在任意工作目录运行：

```powershell
pm
```

也可以不安装，直接在项目目录中使用：

```powershell
python -m pm_agent chat
```

## LLM 配置

PM Agent 使用 OpenAI-compatible API。可以通过配置文件设置：

```powershell
python -m pm_agent config set `
  --api-key sk-xxxx `
  --base-url https://api.openai.com/v1 `
  --model gpt-4o-mini `
  --timeout 300
```

查看配置：

```powershell
python -m pm_agent config show
python -m pm_agent config path
```

也可以使用环境变量：

```powershell
$env:PM_AGENT_API_KEY="sk-xxxx"
$env:PM_AGENT_BASE_URL="https://api.openai.com/v1"
$env:PM_AGENT_MODEL="gpt-4o-mini"
$env:PM_AGENT_TIMEOUT="300"
```

如果遇到 `read operation timed out`，可以把 `--timeout` 或 `PM_AGENT_TIMEOUT` 调大，例如 `300` 或 `600`。

## 快速开始

在任意项目目录中运行：

```powershell
pm
```

第一次进入时，PM Agent 会询问项目名和初始想法。之后再次在同一目录运行 `pm`，会自动读取当前目录的 `.pmmemory/` 并继续对话。

推荐流程：

```text
pm
/assess
/lint
/issues
/doctor
/review
/polish
/approve
/export codex
```

导出后，当前目录会出现开发交接文件：

```text
project_plan.md
requirements.md
product_spec.md
acceptance_protocol.md
handoff_prompt.md
handoff_codex.md
```

开发 Agent 可以直接读取这些根目录文件，不需要进入 `.pmmemory/`。

## 交互命令

在 `pm` 交互模式中可使用：

| 命令 | 说明 |
|---|---|
| `/status` | 查看当前任务状态 |
| `/logs` | 查看最近活动日志 |
| `/assess` | 评估需求规模，生成 `project_plan.md` |
| `/lint` | 本地规则检查并清洗 `requirements.md` |
| `/issues` | 查看当前唯一问题队列 |
| `/doctor` | 检查状态、问题队列和导出文件一致性 |
| `/review` | 独立审查需求质量，并同步产品审查问题 |
| `/polish` | 使用 LLM 打磨需求，生成产品规格与决策记录 |
| `/approve` | 审批当前需求，确认可以交付开发 |
| `/ready` | 要求 PM Agent 收敛并输出完整需求文档 |
| `/export codex` | 导出给 Codex 的开发交接包 |
| `/export claude` | 导出给 Claude 的开发交接包 |
| `/exit` | 退出 |

## CLI 命令

也可以直接使用非交互命令：

```powershell
python -m pm_agent new --name "记账工具" --idea "我想做一个本地记账工具"
python -m pm_agent resume --input "先做本地单用户，可以了"
python -m pm_agent assess
python -m pm_agent lint --fix
python -m pm_agent issues
python -m pm_agent doctor
python -m pm_agent review
python -m pm_agent polish
python -m pm_agent approve
python -m pm_agent export --target codex
```

如果只想验证本地流程，不调用 LLM：

```powershell
python -m pm_agent new --name "记账工具" --idea "我想做一个本地记账工具" --no-llm
python -m pm_agent resume --input "先做本地单用户，可以了" --no-llm
python -m pm_agent polish --no-llm
```

如果需求尚未审批但需要临时导出：

```powershell
python -m pm_agent export --target codex --force
```

支持的导出目标：

- `generic`
- `gpt`
- `claude`
- `codex`
- `cursor`

## 产物说明

PM Agent 会在工作目录下创建 `.pmmemory/`：

```text
.pmmemory/
  meta.yaml
  project_plan.md
  requirements.md
  product_spec.md
  acceptance_protocol.md
  handoff_prompt.md
  decisions.md
  conversation.md
  lint_report.md
  issues.yaml
  issues_report.md
  doctor_report.md
  review_report.md
  activity.log
  exports/
    codex.md
```

其中：

- `meta.yaml`：任务元数据与产物路径
- `conversation.md`：需求澄清对话摘要
- `decisions.md`：已确认产品决策与待确认假设
- `lint_report.md`：需求质量检查报告
- `issues.yaml`：机器可读的问题状态源，`open_count` 和 `blocking_open_count` 以它为准
- `issues_report.md`：给人看的问题队列报告，由 `issues.yaml` 生成
- `doctor_report.md`：工作区健康检查报告，检查状态、队列、模板残留和导出一致性
- `review_report.md`：独立产品审查报告，检查验收质量、范围边界、异常反馈和交接风险
- `activity.log`：各环节活动日志
- `exports/{target}.md`：面向指定开发 Agent 的归档交接包

执行 `export` 后，PM Agent 还会把开发需要的核心文档复制到根目录，方便开发 Agent 直接读取。

## 大型需求处理

当需求涉及多角色、多模块、权限、支付、审核、协作、消息、后台管理或复杂状态流转时，不建议一次性生成完整需求文档。

推荐流程：

```text
产品目标
-> 角色与场景
-> 模块地图
-> MVP 切片
-> 模块级 requirements/product_spec/acceptance_protocol
-> 总交接包
```

`/assess` 会生成 `project_plan.md`，包含：

- 规模等级
- 复杂度分数
- 已识别角色
- 候选模块
- 主要风险
- 推荐推进顺序

## 审批规则

PM Agent 使用 `.pmmemory/issues.yaml` 作为唯一可信的问题状态源。`lint` 会把发现的问题同步到问题队列：

- 当前仍存在的问题标记为 `open`
- 已修复且不再出现的问题标记为 `resolved`
- `blocking_open_count > 0` 时，`approve` 会拒绝审批
- warning 会记录在队列中，但不阻断审批
- 用户问“还有哪些问题/不确定点”时，优先读取 `issues.yaml`

交付开发前，PM Agent 会尽量阻断以下问题：

- 仍存在 `未明确`、`待确认`、`待用户确认` 等未解决标记
- 把影响产品体验或验收的事项交给开发自行决定
- 需求文档混入开发交接提示词、SQL、API、技术设计等内容
- 验收标准不可验证

示例：分页方式、删除策略、富文本能力、端口冲突体验、主题偏好是否持久化，这些会影响用户体验或验收，应该由 PM 与用户确认。

示例：具体前端框架、具体后端语言、具体 CSS 实现方式、具体数据库访问库，这些属于纯实现路径，可以交给开发决定，但必须保留产品约束。

## 健康检查

`doctor` 用来检查 PM Agent 工作区是否处于一致状态：

- `meta.status` 是否和问题队列一致
- 已审批/已导出状态下是否仍有 blocking issues
- `.pmmemory` 关键产物是否缺失
- `decisions.md` 是否仍像初始模板
- `lint_report.md` / `issues.yaml` 是否早于 `requirements.md`
- 根目录交接文件是否和 `.pmmemory` 中的源文件一致

运行：

```powershell
python -m pm_agent doctor
```

doctor 发现的问题会写入：

```text
.pmmemory/doctor_report.md
.pmmemory/issues.yaml
```

## 开发与测试

运行测试：

```powershell
python -m unittest discover -s tests -v
```

当前项目依赖：

- Python `>=3.10`
- `typer`
- `rich`
- `pyyaml`
- `httpx`

## 当前状态

PM Agent 当前是 CLI 优先的本地工具。后续如果需要桌面 UI，可以复用 `pm_agent.core`，不需要重写业务逻辑。
