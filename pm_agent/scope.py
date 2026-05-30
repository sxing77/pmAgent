"""Local scope assessment and decomposition helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


ROLE_KEYWORDS = (
    "管理员",
    "用户",
    "访客",
    "会员",
    "商家",
    "客户",
    "运营",
    "审核",
    "作者",
    "编辑",
    "老师",
    "学生",
    "医生",
    "患者",
    "admin",
    "user",
    "member",
    "seller",
    "customer",
)

MODULE_KEYWORDS = {
    "登录": "账号与登录",
    "注册": "账号与登录",
    "权限": "权限与角色",
    "角色": "权限与角色",
    "后台": "后台管理",
    "管理端": "后台管理",
    "支付": "支付与交易",
    "订单": "订单与交易",
    "订阅": "订阅与套餐",
    "账单": "账单与财务",
    "审核": "审核与治理",
    "消息": "消息与通知",
    "通知": "消息与通知",
    "评论": "互动与内容",
    "搜索": "搜索与筛选",
    "统计": "数据统计",
    "报表": "数据统计",
    "导入": "导入导出",
    "导出": "导入导出",
    "协作": "多人协作",
    "分享": "分享与访问控制",
    "文件": "文件与资源",
    "图片": "文件与资源",
    "富文本": "编辑器与内容编辑",
    "模板": "模板系统",
    "工作流": "流程与状态流转",
}

RISK_KEYWORDS = {
    "支付": "涉及资金流，必须单独确认订单、退款、异常和验收口径。",
    "订单": "存在状态流转，必须确认取消、失败、超时、售后等边界。",
    "权限": "涉及角色边界，必须避免开发自行推断权限矩阵。",
    "审核": "涉及治理流程，必须确认通过、驳回、撤回和通知规则。",
    "协作": "涉及多人并发和冲突，必须拆出协作边界。",
    "消息": "涉及触达策略，必须确认触发条件、已读和失败处理。",
    "订阅": "涉及商业闭环，必须确认套餐、续费、到期和降级。",
    "发票": "涉及财务合规，不应混入 MVP。",
    "风控": "涉及复杂规则，不应一次性交给开发 Agent。",
}


@dataclass(frozen=True)
class ScopeAssessment:
    level: str
    score: int
    roles: list[str]
    modules: list[str]
    risks: list[str]
    recommendation: str

    @property
    def should_decompose(self) -> bool:
        return self.level in {"large", "enterprise"}

    def to_markdown(self, project_name: str) -> str:
        roles = _markdown_list(self.roles, "未识别出明确角色，仍需与用户确认目标用户。")
        modules = _markdown_list(self.modules, "未识别出明确模块，建议先确认 MVP 主流程。")
        risks = _markdown_list(self.risks, "未识别出高风险能力。")
        workflow = _workflow_for_level(self.level)
        return (
            f"# 项目拆解计划：{project_name}\n\n"
            "## 1. 规模评估\n"
            f"- 规模等级：`{self.level}`\n"
            f"- 复杂度分数：`{self.score}`\n"
            f"- 是否建议拆解：{'是' if self.should_decompose else '否'}\n"
            f"- 推荐策略：{self.recommendation}\n\n"
            "## 2. 已识别角色\n"
            f"{roles}\n\n"
            "## 3. 候选模块\n"
            f"{modules}\n\n"
            "## 4. 主要风险\n"
            f"{risks}\n\n"
            "## 5. 推荐推进顺序\n"
            f"{workflow}\n\n"
            "## 6. PM 工作约束\n"
            "- 大型需求不得一次性输出终极 PRD。\n"
            "- 必须先确认 MVP、模块边界、角色权限和跨模块数据流。\n"
            "- 每个模块应分别产出 `requirements.md`、`product_spec.md`、`acceptance_protocol.md`。\n"
            "- 只有模块级需求可验证后，才交给开发 Agent。\n"
        )


def assess_scope(project_name: str, *documents: str) -> ScopeAssessment:
    text = "\n".join(doc for doc in documents if doc).lower()
    roles = _find_roles(text)
    modules = _find_modules(text)
    risks = _find_risks(text)
    score = _score_scope(text=text, roles=roles, modules=modules, risks=risks)
    level = _level_from_score(score)
    recommendation = _recommendation_for_level(level)
    return ScopeAssessment(
        level=level,
        score=score,
        roles=roles,
        modules=modules,
        risks=risks,
        recommendation=recommendation,
    )


def _find_roles(text: str) -> list[str]:
    found = []
    for keyword in ROLE_KEYWORDS:
        if keyword.lower() in text and keyword not in found:
            found.append(keyword)
    return found


def _find_modules(text: str) -> list[str]:
    modules = []
    for keyword, module in MODULE_KEYWORDS.items():
        if keyword.lower() in text and module not in modules:
            modules.append(module)
    return modules


def _find_risks(text: str) -> list[str]:
    risks = []
    for keyword, risk in RISK_KEYWORDS.items():
        if keyword.lower() in text:
            risks.append(risk)
    return risks


def _score_scope(*, text: str, roles: list[str], modules: list[str], risks: list[str]) -> int:
    score = len(roles) * 2 + len(modules) * 3 + len(risks) * 4
    if len(text) > 2000:
        score += 4
    if len(text) > 5000:
        score += 6
    return score


def _level_from_score(score: int) -> str:
    if score >= 36:
        return "enterprise"
    if score >= 20:
        return "large"
    if score >= 10:
        return "medium"
    return "small"


def _recommendation_for_level(level: str) -> str:
    recommendations = {
        "small": "可以按单一需求闭环推进，但仍需完成 lint、polish、approve。",
        "medium": "建议先确认 MVP，再按模块补齐产品规格和验收协议。",
        "large": "必须先做模块拆解，按模块逐个生成开发交接包。",
        "enterprise": "必须先做产品蓝图和版本路线图，不应直接进入开发交接。",
    }
    return recommendations[level]


def _workflow_for_level(level: str) -> str:
    if level == "small":
        steps = ["澄清需求", "生成需求文档", "打磨产品规格", "审批并导出"]
    elif level == "medium":
        steps = ["确认 MVP", "拆出 2-4 个模块", "逐模块补规格", "统一导出交接包"]
    elif level == "large":
        steps = ["确认业务目标", "确认角色与权限", "拆模块地图", "选择 MVP 模块", "逐模块输出交接包"]
    else:
        steps = ["确认业务边界", "拆产品线或子系统", "确认版本路线图", "选择第一个可交付切片", "进入模块级 PM 流程"]
    return _markdown_list(steps, "")


def _markdown_list(items: Iterable[str], empty: str) -> str:
    values = [item for item in items if item]
    if not values:
        return f"- {empty}" if empty else ""
    return "\n".join(f"- {item}" for item in values)
