"""CLI entry point for git-blame-poet."""

from __future__ import annotations

import sys

import click
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from git_blame_poet import __version__
from git_blame_poet.blame_parser import BlameError, parse_blame_text, run_git_blame
from git_blame_poet.github_blame import fetch_github_blame, is_github_url
from git_blame_poet.poet import (
    DEFAULT_PROVIDER,
    DEFAULT_STYLE,
    PROVIDERS,
    STYLES,
    dramatize,
    resolve_style,
)

console = Console()
err_console = Console(stderr=True)

BANNER = r"""
   __ _ (_) | |        | |  | |                                                     | |
  / _` || | | | ______ | |__| | __ _ _ __ ___   ___   ______  _ __   ___   ___  | |_
 | (_| || | | ||______|| |_ | |/ _` | '_ ` _ \ / _ \ |______|| '_ \ / _ \ / _ \ | __|
  \__, || | | |        | |_)| | (_| | | | | | ||  __/         | |_) | (_) ||  __/ | |_
   __/ ||_| |_|        |_.__/|_|\__,_|_| |_| |_| \___|         | .__/ \___/  \___|  \__|
  |___/                                                         | |
                                                                |_|
"""


def _show_banner() -> None:
    console.print(Text(BANNER, style="bold magenta"))


def _show_styles() -> None:
    console.print("\n[bold]Available dramatic styles:[/bold]\n")
    for key, cfg in STYLES.items():
        marker = " [dim](default)[/dim]" if key == DEFAULT_STYLE else ""
        console.print(f"  [cyan]{key:<14}[/cyan] {cfg['label']}{marker}")
    console.print()


def _is_auth_error(error_msg: str) -> bool:
    lowered = error_msg.lower()
    return any(
        token in lowered
        for token in (
            "api_key",
            "api key",
            "missing key",
            "auth",
            "unauthorized",
            "permission_denied",
        )
    )


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(version=__version__, prog_name="git-blame-poet")
@click.argument("file", required=False, metavar="[FILE_OR_GITHUB_URL]")
@click.option(
    "-s",
    "--style",
    type=str,
    default=DEFAULT_STYLE,
    help="Preset style (see --list-styles) or any custom voice description.",
    show_default=True,
)
@click.option(
    "-r",
    "--revision",
    default=None,
    help="Git revision (branch, tag, or commit) to blame against.",
)
@click.option(
    "-p",
    "--provider",
    type=click.Choice(list(PROVIDERS.keys()), case_sensitive=False),
    default=DEFAULT_PROVIDER,
    help="LLM provider to use.",
    show_default=True,
)
@click.option(
    "-m",
    "--model",
    default=None,
    help="Model to use (defaults to provider's recommended model).",
)
@click.option(
    "--list-styles",
    is_flag=True,
    help="List available narrative styles and exit.",
)
@click.option(
    "--allow-private-cloud",
    is_flag=True,
    help="Allow sending a private GitHub repository to a cloud LLM provider.",
)
@click.option(
    "--raw",
    is_flag=True,
    help="Print the narrative as plain text (no Rich formatting).",
)
def main(
    file: str | None,
    style: str,
    revision: str | None,
    provider: str,
    model: str | None,
    list_styles: bool,
    allow_private_cloud: bool,
    raw: bool,
) -> None:
    """🎭 git-blame-poet — because every line of code has a story.

    Turn any file's git blame into a dramatic literary narrative.

    \b
    Examples:
        git-blame-poet src/main.py
        git-blame-poet -s noir app/routes.py
        git-blame-poet -p openai -m gpt-4o app/routes.py
        git-blame-poet -s horror --revision main lib/auth.rb
        cat blame.txt | git-blame-poet
    """
    if list_styles:
        _show_styles()
        raise SystemExit(0)

    # Read from stdin if no file provided
    if file is None:
        if sys.stdin.isatty():
            _show_banner()
            console.print(
                "[yellow]Usage:[/yellow] git-blame-poet <file> "
                "[dim]or pipe git blame output[/dim]\n"
            )
            console.print("Run [cyan]git-blame-poet --help[/cyan] for full options.\n")
            _show_styles()
            raise SystemExit(0)
        blame_text = sys.stdin.read()
        blame = parse_blame_text(blame_text)
        if not blame.lines:
            err_console.print("[red]Could not parse any blame lines from stdin.[/red]")
            raise SystemExit(1)
    else:
        try:
            if is_github_url(file):
                blame = fetch_github_blame(file, revision=revision)
            else:
                blame = run_git_blame(file, revision=revision)
        except BlameError as exc:
            err_console.print(f"[red]Error:[/red] {exc}")
            raise SystemExit(1)
        if not blame.lines:
            err_console.print(f"[red]No blame data for '{file}'.[/red]")
            raise SystemExit(1)

    if blame.is_private and provider != "ollama" and not allow_private_cloud:
        err_console.print(
            f"[red]Refusing to send a private GitHub repository to cloud provider "
            f"'{provider}'.[/red]\n"
            "[dim]Use local Ollama (-p ollama) or pass --allow-private-cloud "
            "to opt in.[/dim]"
        )
        raise SystemExit(1)

    style_label, _ = resolve_style(style)
    provider_cfg = PROVIDERS[provider]
    display_model = model or provider_cfg["default_model"]

    if not raw:
        _show_banner()
        muse = f"{provider_cfg['label']}: {display_model}"
        console.print(
            f"[dim]Consulting the muse ({muse})...[/dim]\n"
            f"[dim]Style: {style_label}[/dim]\n"
            f"[dim]{blame.summary()} in [cyan]{blame.file_path}[/cyan][/dim]\n"
        )

    try:
        narrative = dramatize(blame, style=style, provider=provider, model=model)
    except Exception as exc:
        error_msg = str(exc)
        if _is_auth_error(error_msg):
            err_console.print(
                f"[red]Error:[/red] {provider_cfg['label']} "
                "credentials missing or invalid.\n"
                f"Setup: [cyan]{provider_cfg['setup_hint']}[/cyan]"
            )
        elif provider == "ollama" and "connection" in error_msg.lower():
            err_console.print(
                "[red]Error:[/red] Could not connect to Ollama.\n"
                f"Make sure it is running: [cyan]{provider_cfg['setup_hint']}[/cyan]"
            )
        else:
            err_console.print(f"[red]Error from LLM:[/red] {error_msg}")
        raise SystemExit(1)

    if raw:
        print(narrative)
    else:
        panel = Panel(
            narrative,
            title=f"{style_label}",
            subtitle=f"[dim]{blame.file_path}[/dim]",
            border_style="magenta",
            padding=(1, 2),
        )
        console.print(panel)
