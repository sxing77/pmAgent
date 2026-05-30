"""Command line interface for PM Agent."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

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

    _print_meta(meta)
    table = Table(title="产物")
    table.add_column("文件", style="cyan")
    table.add_column("状态", style="green")
    for key, exists in artifacts.items():
        table.add_row(key, "exists" if exists else "missing")
    console.print(table)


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

    console.print(f"[green]已导出 {result.target} handoff prompt[/green]")
    console.print(f"[dim]{result.path}[/dim]")
    for path in result.root_paths.values():
        console.print(f"[dim]{path}[/dim]")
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
    console.print(f"[green]需求规模评估完成：{assessment.level} / {assessment.score}[/green]")
    console.print(f"[dim]{core.store.artifact_path('project_plan', meta)}[/dim]")
    if assessment.should_decompose:
        console.print("[yellow]建议先拆模块，不要一次性交付完整大需求。[/yellow]")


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
    table = Table(title="PM Agent 任务状态")
    table.add_column("字段", style="cyan")
    table.add_column("值", style="green")
    table.add_row("project_name", meta.project_name)
    table.add_row("status", meta.status)
    table.add_row("user_name", meta.user_name)
    table.add_row("created_at", meta.created_at)
    table.add_row("updated_at", meta.updated_at)
    console.print(table)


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


def _print_next_step(meta) -> None:
    suggestions = {
        "clarifying": "继续回答 PM 问题，或输入 /ready 要求收敛。",
        "ready_for_approval": "建议执行 /lint -> /polish -> /approve -> /export codex。",
        "approved": "可以执行 /export codex 导出开发交接提示词。",
        "exported": "已导出，可把 .pmmemory/exports 下的文件交给开发智能体。",
    }
    console.print(f"[dim]下一步建议：{suggestions.get(meta.status, '查看状态并决定下一步。')}[/dim]")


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

    console.rule("[bold cyan]PM Agent")
    console.print("[dim]输入 /exit 退出，/status 查看状态，/logs 看日志，/assess 评估规模，/lint 检查，/polish 按摩，/approve 审批，/export 导出，/ready 收敛。[/dim]")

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
            meta, _ = core.status()
            console.print(f"[green]已载入任务：{meta.project_name}[/green] [dim]({meta.status})[/dim]")
            _print_next_step(meta)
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
        if command == "/status":
            try:
                meta, artifacts = core.status()
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            _print_meta(meta)
            table = Table(title="产物")
            table.add_column("文件", style="cyan")
            table.add_column("状态", style="green")
            for key, exists in artifacts.items():
                table.add_row(key, "exists" if exists else "missing")
            console.print(table)
            _print_next_step(meta)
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
        if command == "/assess":
            try:
                assessment = core.assess()
                meta, _ = core.status()
            except MemoryError as exc:
                console.print(f"[red]{exc}[/red]")
                continue
            console.print(f"[green]需求规模评估完成：{assessment.level} / {assessment.score}[/green]")
            console.print(f"[dim]{core.store.artifact_path('project_plan', meta)}[/dim]")
            if assessment.should_decompose:
                console.print("[yellow]建议先拆模块，不要一次性交付完整大需求。[/yellow]")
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
            console.print(f"[green]已导出 {exported.target}: {exported.path}[/green]")
            for path in exported.root_paths.values():
                console.print(f"[dim]root copy: {path}[/dim]")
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
