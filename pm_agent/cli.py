"""Command line interface for PM Agent."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import typer
from rich import box
from rich.columns import Columns
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import config as config_module
from .config import ConfigError
from .core import PMAgentCore
from .memory import MemoryError, MemoryStore


app = typer.Typer(name="pm-agent", help="Turn fuzzy ideas into development handoff packages.")
config_app = typer.Typer(name="config", help="Manage OpenAI-compatible LLM config.")
app.add_typer(config_app, name="config")
console = Console()


@app.command("new")
def new_task(
    project_name: str = typer.Option("pm-agent-task", "--name", "-n", help="项目/任务名称"),
    idea: str = typer.Option("", "--idea", "-i", help="初始想法"),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
    user_name: str = typer.Option("zhaoyu", "--user", "-u", help="用户名称"),
    no_llm: bool = typer.Option(False, "--no-llm", help="只初始化本地记忆，不调用 LLM"),
) -> None:
    """Create `.pmmemory/` and seed the first requirements draft."""
    try:
        result = PMAgentCore(workspace).new_task(project_name, idea, user_name=user_name, use_llm=not no_llm)
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    console.print(f"[green]{result.message}[/green]")
    _print_pm_output(result.pm_output)
    _print_meta(result.meta)


@app.command("resume")
def resume_task(
    input_text: str = typer.Option("", "--input", "-i", help="补充给 PM Agent 的需求信息"),
    ready: bool = typer.Option(False, "--ready", help="手动标记需求已足够清楚，进入待审批"),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
    no_llm: bool = typer.Option(False, "--no-llm", help="只记录输入，不调用 LLM"),
) -> None:
    """Append clarification input and optionally mark requirements ready."""
    try:
        result = PMAgentCore(workspace).resume(input_text, ready=ready, use_llm=not no_llm)
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    console.print(f"[green]{result.message}[/green]")
    _print_pm_output(result.pm_output)
    _print_meta(result.meta)


@app.command("status")
def status(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
    as_json: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    """Show current task status."""
    try:
        meta, artifacts = PMAgentCore(workspace).status()
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    if as_json:
        sys.stdout.write(
            json.dumps(
                {
                    **meta.to_dict(),
                    "artifact_exists": artifacts,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
        return

    _print_status_dashboard(meta, artifacts)


@app.command("export")
def export(
    target: str = typer.Option("generic", "--target", "-t", help="导出目标: generic/gpt/claude/codex/cursor"),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
    print_output: bool = typer.Option(False, "--print", help="同时打印 handoff prompt 内容"),
    force: bool = typer.Option(False, "--force", help="未审批时强制导出"),
) -> None:
    """Export a development handoff prompt."""
    try:
        result = PMAgentCore(workspace).export(target=target, force=force)
    except (MemoryError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    _print_export_result(result)
    if print_output:
        console.print()
        console.print(result.content)


@app.command("lint")
def lint(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
    fix: bool = typer.Option(False, "--fix", help="先清洗 requirements.md 再检查"),
) -> None:
    """Run local requirement quality checks."""
    try:
        result = PMAgentCore(workspace).lint(fix=fix)
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    _print_lint_result(result)


@app.command("polish")
def polish(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
    no_llm: bool = typer.Option(False, "--no-llm", help="只做本地清洗和 lint，不调用 LLM"),
) -> None:
    """Polish requirements into development-ready product requirements."""
    try:
        result = PMAgentCore(workspace).polish(use_llm=not no_llm)
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    console.print(f"[green]{result.message}[/green]")
    _print_pm_output(result.pm_output)
    _print_meta(result.meta)


@app.command("assess")
def assess(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
) -> None:
    """Assess requirement size and write project_plan.md."""
    try:
        core = PMAgentCore(workspace)
        assessment = core.assess()
        meta, _ = core.status()
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    _print_assessment_result(assessment, core.store.artifact_path("project_plan", meta))


@app.command("approve")
def approve(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
) -> None:
    """Approve the current requirements for development handoff."""
    try:
        result = PMAgentCore(workspace).approve()
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    console.print(f"[green]{result.message}[/green]")
    _print_meta(result.meta)


@app.command("logs")
def logs(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
    limit: int = typer.Option(50, "--limit", "-n", help="显示最近多少条"),
) -> None:
    """Show recent PM Agent activity logs."""
    try:
        events = PMAgentCore(workspace).logs(limit=limit)
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    _print_logs(events)


@app.command("issues")
def issues(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
    include_resolved: bool = typer.Option(False, "--all", help="显示已解决问题"),
) -> None:
    """Show persistent PM issue queue."""
    try:
        queue = PMAgentCore(workspace).issues(include_resolved=include_resolved)
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    _print_issue_queue(queue)


@app.command("doctor")
def doctor(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
) -> None:
    """Check PM Agent workspace health."""
    try:
        result = PMAgentCore(workspace).doctor()
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    _print_doctor_result(result)


@app.command("review")
def review(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
) -> None:
    """Review product readiness and sync review issues."""
    try:
        result = PMAgentCore(workspace).review()
    except MemoryError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    _print_review_result(result)


@app.command("chat")
def chat(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="工作区目录"),
    project_name: str = typer.Option("", "--name", "-n", help="新任务项目名"),
    user_name: str = typer.Option("zhaoyu", "--user", "-u", help="用户名称"),
) -> None:
    """Enter an interactive PM Agent session."""
    run_chat(workspace=workspace, project_name=project_name, user_name=user_name)


@config_app.command("set")
def config_set(
    api_key: str = typer.Option("", "--api-key", help="API key"),
    base_url: str = typer.Option("", "--base-url", help="OpenAI-compatible base URL"),
    model: str = typer.Option("", "--model", help="Model name"),
    timeout: float = typer.Option(0.0, "--timeout", help="请求超时时间（秒），例如 300"),
) -> None:
    """Set LLM config in the PM Agent config file."""
    timeout_value = timeout if timeout > 0 else None
    if not any([api_key, base_url, model, timeout_value is not None]):
        console.print("[yellow]未提供任何配置项[/yellow]")
        raise typer.Exit(1)
    provider = config_module.set_config(api_key=api_key, base_url=base_url, model=model, timeout=timeout_value)
    console.print("[green]LLM 配置已保存[/green]")
    _print_provider(provider)


@config_app.command("show")
def config_show() -> None:
    """Show resolved LLM config."""
    try:
        provider = config_module.resolve_provider()
    except ConfigError as exc:
        console.print(f"[yellow]{exc}[/yellow]")
        provider = config_module.load_config()
    _print_provider(provider)


@config_app.command("path")
def config_path() -> None:
    """Show config file path."""
    console.print(str(config_module.CONFIG_FILE))


def _print_meta(meta) -> None:
    table = Table(title="PM Agent 任务状态", box=box.ROUNDED)
    table.add_column("字段", style="cyan")
    table.add_column("值", style="green")
    table.add_row("project_name", meta.project_name)
    table.add_row("status", meta.status)
    table.add_row("user_name", meta.user_name)
    table.add_row("created_at", meta.created_at)
    table.add_row("updated_at", meta.updated_at)
    console.print(table)


def _print_welcome_panel(meta=None) -> None:
    title = Text("PM Agent", style="bold cyan")
    subtitle = Text("AI 开发前的需求编译器", style="white")
    if meta:
        body = (
            f"[bold]项目[/bold]  {meta.project_name}\n"
            f"[bold]状态[/bold]  {_status_label(meta.status)}\n"
            f"[bold]建议[/bold]  {_next_step_text(meta.status)}"
        )
    else:
        body = (
            "[bold]目标[/bold]  把模糊想法澄清成开发交接包\n"
            "[bold]原则[/bold]  先审查风险，再整理需求\n"
            "[bold]输出[/bold]  requirements / spec / acceptance / handoff"
        )
    console.print(
        Panel(
            f"{title}\n{subtitle}\n\n{body}",
            title="[bold]Welcome[/bold]",
            border_style="cyan",
            box=box.ROUNDED,
            padding=(1, 2),
        )
    )


def _print_help_panel() -> None:
    command_table = Table.grid(padding=(0, 2))
    command_table.add_column(style="bold cyan", no_wrap=True)
    command_table.add_column(style="white")
    commands = [
        ("/status", "查看任务状态和产物进度"),
        ("/assess", "评估需求规模并生成 project_plan.md"),
        ("/lint", "检查并清洗 requirements.md"),
        ("/polish", "打磨需求，生成产品规格"),
        ("/review", "独立审查需求质量"),
        ("/issues", "查看唯一问题队列"),
        ("/doctor", "检查状态与导出一致性"),
        ("/approve", "审批需求，进入开发交接"),
        ("/export codex", "导出给开发 Agent 的交接包"),
        ("/reopen", "已审批后重新打开需求变更"),
        ("/logs", "查看最近活动日志"),
        ("/exit", "退出 PM Agent"),
    ]
    for command, description in commands:
        command_table.add_row(command, description)
    console.print(
        Panel(
            command_table,
            title="[bold]Command Center[/bold]",
            border_style="bright_blue",
            box=box.ROUNDED,
        )
    )


def _print_status_dashboard(meta, artifacts) -> None:
    _print_welcome_panel(meta)
    console.print(Columns([_build_stage_panel(meta.status), _build_artifact_panel(artifacts)], equal=True))
    _print_next_step(meta)


def _build_stage_panel(status: str) -> Panel:
    stages = [
        ("clarifying", "需求澄清"),
        ("ready_for_approval", "待审批"),
        ("approved", "已审批"),
        ("exported", "已导出"),
    ]
    table = Table.grid(padding=(0, 1))
    table.add_column(no_wrap=True)
    table.add_column()
    reached = True
    for stage_status, label in stages:
        marker = ">>" if status == stage_status else ("OK" if reached else "--")
        style = "bold cyan" if status == stage_status else ("green" if reached else "dim")
        table.add_row(f"[{style}]{marker}[/{style}]", f"[{style}]{label}[/{style}]")
        if status == stage_status:
            reached = False
    return Panel(table, title="当前流程", border_style="cyan", box=box.ROUNDED)


def _build_artifact_panel(artifacts) -> Panel:
    table = Table.grid(padding=(0, 1))
    table.add_column(no_wrap=True)
    table.add_column()
    display_names = {
        "project_plan": "project_plan.md",
        "requirements": "requirements.md",
        "product_spec": "product_spec.md",
        "acceptance_protocol": "acceptance_protocol.md",
        "handoff_prompt": "handoff_prompt.md",
        "decisions": "decisions.md",
        "lint_report": "lint_report.md",
        "issue_queue": "issues.yaml",
        "issue_report": "issues_report.md",
        "doctor_report": "doctor_report.md",
        "review_report": "review_report.md",
    }
    for key, filename in display_names.items():
        exists = artifacts.get(key, False)
        marker = "OK" if exists else "--"
        style = "green" if exists else "dim"
        table.add_row(f"[{style}]{marker}[/{style}]", f"[{style}]{filename}[/{style}]")
    return Panel(table, title="产物状态", border_style="green", box=box.ROUNDED)


def _print_export_result(result) -> None:
    table = Table.grid(padding=(0, 1))
    table.add_column(style="bold cyan", no_wrap=True)
    table.add_column(style="white")
    table.add_row("目标", result.target)
    table.add_row("归档", result.path)
    for key, path in result.root_paths.items():
        table.add_row(key, path)
    console.print(
        Panel(
            table,
            title="[bold green]Export Complete[/bold green]",
            subtitle="开发 Agent 可以直接读取根目录交接文件",
            border_style="green",
            box=box.ROUNDED,
        )
    )


def _print_assessment_result(assessment, path: Path) -> None:
    table = Table.grid(padding=(0, 1))
    table.add_column(style="bold cyan", no_wrap=True)
    table.add_column(style="white")
    table.add_row("规模等级", assessment.level)
    table.add_row("复杂度分数", str(assessment.score))
    table.add_row("是否拆解", "是" if assessment.should_decompose else "否")
    table.add_row("输出文件", str(path))
    message = "建议先拆模块，不要一次性交付完整大需求。" if assessment.should_decompose else "可以继续按当前需求闭环推进。"
    console.print(
        Panel(
            table,
            title="[bold cyan]Scope Assessment[/bold cyan]",
            subtitle=message,
            border_style="yellow" if assessment.should_decompose else "cyan",
            box=box.ROUNDED,
        )
    )


def _status_label(status: str) -> str:
    labels = {
        "clarifying": "需求澄清中",
        "ready_for_approval": "待审批",
        "approved": "已审批",
        "exported": "已导出",
    }
    return labels.get(status, status)


def _next_step_text(status: str) -> str:
    suggestions = {
        "clarifying": "继续补充需求，或输入 /ready 要求收敛。",
        "ready_for_approval": "建议执行 /lint -> /polish -> /approve。",
        "approved": "可以执行 /export codex 导出开发交接包。",
        "exported": "已导出，开发 Agent 可读取根目录交接文件。",
    }
    return suggestions.get(status, "查看状态并决定下一步。")


def _print_lint_result(result) -> None:
    if result.passed:
        console.print("[green]需求质量检查通过[/green]")
    else:
        console.print("[yellow]需求质量检查发现问题[/yellow]")
    if not result.issues:
        console.print("[dim]没有发现明显问题。[/dim]")
        return
    table = Table(title="Lint Issues")
    table.add_column("级别", style="cyan")
    table.add_column("代码", style="magenta")
    table.add_column("问题", style="white")
    table.add_column("建议", style="green")
    for issue in result.issues:
        table.add_row(issue.severity, issue.code, issue.message, issue.suggestion)
    console.print(table)


def _print_issue_queue(queue) -> None:
    items = queue.get("issues", [])
    title = (
        f"Issues: {queue.get('open_count', 0)} open / "
        f"{queue.get('blocking_open_count', 0)} blocking / "
        f"{queue.get('resolved_count', 0)} resolved"
    )
    if not items:
        console.print(Panel("[green]当前没有 open 问题。[/green]", title=title, border_style="green", box=box.ROUNDED))
        return
    table = Table(title=title, box=box.ROUNDED)
    table.add_column("状态", style="cyan")
    table.add_column("阻断", style="red")
    table.add_column("代码", style="magenta")
    table.add_column("目标", style="yellow")
    table.add_column("问题", style="white")
    table.add_column("建议", style="green")
    for item in items:
        table.add_row(
            str(item.get("status") or ""),
            "是" if item.get("blocking") else "否",
            str(item.get("code") or ""),
            str(item.get("target") or ""),
            str(item.get("title") or item.get("question") or ""),
            str(item.get("suggestion") or ""),
        )
    console.print(table)


def _print_doctor_result(result) -> None:
    if result.healthy and not result.issues:
        console.print("[green]PM Doctor: healthy[/green]")
    elif result.healthy:
        console.print("[yellow]PM Doctor: attention needed[/yellow]")
    else:
        console.print("[red]PM Doctor: unhealthy[/red]")
    if not result.issues:
        console.print("[dim]未发现状态、问题队列或导出一致性异常。[/dim]")
        return
    table = Table(title="Doctor Issues", box=box.ROUNDED)
    table.add_column("级别", style="cyan")
    table.add_column("代码", style="magenta")
    table.add_column("目标", style="yellow")
    table.add_column("问题", style="white")
    table.add_column("建议", style="green")
    for issue in result.issues:
        table.add_row(issue.severity, issue.code, issue.target, issue.title, issue.suggestion)
    console.print(table)


def _print_review_result(result) -> None:
    if result.passed and not result.issues:
        console.print("[green]PM Review: passed[/green]")
    elif result.passed:
        console.print("[yellow]PM Review: passed with warnings[/yellow]")
    else:
        console.print("[red]PM Review: needs work[/red]")
    if not result.issues:
        console.print("[dim]未发现阻断性产品审查问题。[/dim]")
        return
    table = Table(title="Review Issues", box=box.ROUNDED)
    table.add_column("级别", style="cyan")
    table.add_column("代码", style="magenta")
    table.add_column("目标", style="yellow")
    table.add_column("问题", style="white")
    table.add_column("建议", style="green")
    for issue in result.issues:
        table.add_row(issue.severity, issue.code, issue.target, issue.title, issue.suggestion)
    console.print(table)


def _print_next_step(meta) -> None:
    console.print(f"[dim]下一步建议：{_next_step_text(meta.status)}[/dim]")


def _print_logs(events) -> None:
    if not events:
        console.print("[dim]暂无日志。[/dim]")
        return
    table = Table(title="Activity Logs")
    table.add_column("时间", style="cyan")
    table.add_column("环节", style="magenta")
    table.add_column("说明", style="white")
    for event in events:
        table.add_row(event.timestamp, event.action, event.message)
    console.print(table)


def _print_pm_output(content: str) -> None:
    if not content.strip():
        return
    console.print()
    console.rule("[bold cyan]PM Agent")
    console.print(content.strip())
    console.rule()


def _print_provider(provider) -> None:
    table = Table(title="LLM 配置")
    table.add_column("字段", style="cyan")
    table.add_column("值", style="green")
    api_key = provider.api_key or ""
    masked = api_key[:6] + "..." + api_key[-4:] if len(api_key) > 12 else ("set" if api_key else "missing")
    table.add_row("api_key", masked)
    table.add_row("base_url", provider.base_url or "missing")
    table.add_row("model", provider.model or "missing")
    table.add_row("timeout", str(provider.timeout or "default"))
    console.print(table)


def run_chat(workspace: Path = Path("."), project_name: str = "", user_name: str = "zhaoyu") -> None:
    core = PMAgentCore(workspace)
    store = MemoryStore(workspace)

    _print_welcome_panel()
    _print_help_panel()

    if not store.meta_path.exists():
        name = project_name.strip() or typer.prompt("项目名", default=Path.cwd().name)
        idea = typer.prompt("你想做什么")
        console.print()
        console.print("[bold cyan]PM Agent[/bold cyan]")
        result = core.new_task(
            name,
            idea,
            user_name=user_name,
            use_llm=True,
            on_token=_stream_token,
        )
        console.print()
        _print_chat_result(result)
    else:
        try:
            meta, artifacts = core.status()
            _print_status_dashboard(meta, artifacts)
        except MemoryError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(1) from exc

    while True:
        try:
            user_input = typer.prompt("\n你")
        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]已退出 PM Agent。[/dim]")
            return

        command = user_input.strip()
        if not command:
            continue
        if command in {"/exit", "exit", "quit", "/quit"}:
            console.print("[dim]已退出 PM Agent。[/dim]")
            return
        if command in {"/help", "help", "?"}:
            _print_help_panel()
            continue
        if command == "/status":
            try:
                meta, artifacts = core.status()
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            _print_status_dashboard(meta, artifacts)
            continue
        if command.startswith("/logs"):
            parts = command.split()
            limit = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 30
            try:
                events = core.logs(limit=limit)
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            _print_logs(events)
            continue
        if command == "/lint":
            try:
                result = core.lint(fix=True)
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            _print_lint_result(result)
            continue
        if command == "/polish":
            console.print("[bold cyan]PM Agent[/bold cyan] 正在打磨需求...")
            try:
                result = core.polish(use_llm=True)
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            console.print(f"[green]{result.message}[/green]")
            _print_pm_output(result.pm_output)
            _print_meta(result.meta)
            continue
        if command.startswith("/issues"):
            include_resolved = "--all" in command.split()
            try:
                queue = core.issues(include_resolved=include_resolved)
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            _print_issue_queue(queue)
            continue
        if command == "/doctor":
            try:
                result = core.doctor()
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            _print_doctor_result(result)
            continue
        if command == "/review":
            try:
                result = core.review()
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            _print_review_result(result)
            continue
        if command == "/assess":
            try:
                assessment = core.assess()
                meta, _ = core.status()
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            _print_assessment_result(assessment, core.store.artifact_path("project_plan", meta))
            continue
        if command == "/approve":
            try:
                result = core.approve()
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            console.print(f"[green]{result.message}[/green]")
            _print_meta(result.meta)
            continue
        if command.startswith("/export"):
            parts = command.split()
            target = parts[1] if len(parts) > 1 else "codex"
            force = "--force" in parts
            try:
                exported = core.export(target=target, force=force)
            except (MemoryError, ValueError) as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            _print_export_result(exported)
            continue
        if command.startswith("/reopen"):
            reason = command.removeprefix("/reopen").strip()
            user_input = f"修改需求：{reason or '用户要求重新打开需求。'}"
            console.print()
            console.print("[bold cyan]PM Agent[/bold cyan]")
            result = core.resume(
                user_input,
                ready=False,
                use_llm=True,
                on_token=_stream_token,
            )
            console.print()
            _print_chat_result(result)
            continue

        ready = command == "/ready"
        latest_input = "可以了，请输出完整 requirements.md。" if ready else user_input
        console.print()
        console.print("[bold cyan]PM Agent[/bold cyan]")
        result = core.resume(
            latest_input,
            ready=ready,
            use_llm=True,
            on_token=_stream_token,
        )
        console.print()
        _print_chat_result(result)


def _print_chat_result(result) -> None:
    if not result.pm_output.strip():
        console.print(f"[yellow]{result.message}[/yellow]")
    elif result.message == "已回答问题，状态未变化。":
        _print_pm_output(result.pm_output)
        console.print(f"[dim]{result.message}[/dim]")
    elif result.message:
        console.print(f"\n[dim]{result.message}[/dim]")
    if result.meta.status == "ready_for_approval":
        console.print("[green]requirements.md 已准备好。建议输入 /lint 或 /polish，审批后再 /export codex。[/green]")


def _stream_token(token: str) -> None:
    console.print(token, end="", markup=False, highlight=False)


def main() -> None:
    app()


def chat_main() -> None:
    run_chat()


if __name__ == "__main__":
    main()
