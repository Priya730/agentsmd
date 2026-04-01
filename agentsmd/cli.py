"""agentsmd CLI - generate and maintain lean AGENTS.md files."""

import sys
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from .diff import diff_context
from .generator import AgentsMDGenerator
from .hooks import install_git_hook, uninstall_git_hook
from .llm import DEFAULT_MODEL

console = Console()
DEFAULT_AGENT_FILE = "AGENTS.md"


def print_banner() -> None:
    text = Text()
    text.append("agents", style="bold white")
    text.append("md", style="bold green")
    text.append("  v0.1.0", style="dim")
    console.print(Panel(text, expand=False, border_style="dim"))


@click.group()
@click.version_option("0.1.0", prog_name="agentsmd")
def cli() -> None:
    """Generate and maintain lean AGENTS.md files for coding agents.

    \b
    Examples:
      agentsmd generate ./my-repo
      agentsmd generate https://github.com/org/repo
      agentsmd install-hook ./my-repo
      agentsmd diff ./my-repo
    """


@cli.command()
@click.argument("target", default=".")
@click.option("--output", "-o", default=None, help="Output path (default: <repo>/AGENTS.md)")
@click.option("--model", default=DEFAULT_MODEL, show_default=True, help="Gemini model to use")
@click.option("--max-files", default=200, show_default=True, help="Max files to analyze")
@click.option("--no-hook", is_flag=True, default=False, help="Skip git hook installation prompt")
@click.option("--dry-run", is_flag=True, default=False, help="Print output without writing file")
@click.option("--verbose", "-v", is_flag=True, default=False, help="Show detailed analysis steps")
def generate(target, output, model, max_files, no_hook, dry_run, verbose) -> None:
    """Analyze a repo and generate a lean AGENTS.md.

    TARGET can be a local path or a GitHub URL.
    """
    print_banner()

    generator = AgentsMDGenerator(
        model=model,
        max_files=max_files,
        verbose=verbose,
        console=console,
    )

    try:
        repo_path, agents_md_content, score = generator.run(target)
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/yellow]")
        sys.exit(1)
    except Exception as exc:
        console.print(f"\n[red]Error:[/red] {exc}")
        if verbose:
            import traceback

            traceback.print_exc()
        sys.exit(1)

    if dry_run:
        console.print("\n[dim]─── dry run output ───[/dim]\n")
        console.print(agents_md_content)
        return

    out_path = Path(output) if output else Path(repo_path) / DEFAULT_AGENT_FILE
    out_path.write_text(agents_md_content)

    console.print(f"\n[green]✓[/green] Written to [bold]{out_path}[/bold]")
    console.print(f"[green]✓[/green] Context score: [bold green]{score}/100[/bold green]")

    if not no_hook and Path(repo_path).joinpath(".git").exists():
        console.print()
        if click.confirm("  Install git hook to keep AGENTS.md updated on commit?", default=True):
            install_git_hook(Path(repo_path))
            console.print("[green]✓[/green] Git hook installed -> .git/hooks/post-commit")


@cli.command("install-hook")
@click.argument("repo_path", default=".", type=click.Path(exists=True))
def install_hook(repo_path) -> None:
    """Install the post-commit git hook in a repo."""
    path = Path(repo_path).resolve()
    if not path.joinpath(".git").exists():
        console.print(f"[red]Error:[/red] {path} is not a git repository.")
        sys.exit(1)

    install_git_hook(path)
    console.print(f"[green]✓[/green] Hook installed at [bold]{path}/.git/hooks/post-commit[/bold]")
    console.print("  agentsmd will patch AGENTS.md automatically on each commit.")


@cli.command("uninstall-hook")
@click.argument("repo_path", default=".", type=click.Path(exists=True))
def uninstall_hook(repo_path) -> None:
    """Remove the agentsmd git hook from a repo."""
    path = Path(repo_path).resolve()
    uninstall_git_hook(path)
    console.print(f"[green]✓[/green] Hook removed from [bold]{path}[/bold]")


@cli.command()
@click.argument("repo_path", default=".", type=click.Path(exists=True))
@click.option("--model", default=DEFAULT_MODEL, show_default=True)
@click.option("--verbose", "-v", is_flag=True, default=False)
def diff(repo_path, model, verbose) -> None:
    """Show what has changed in your repo since AGENTS.md was last generated."""
    print_banner()
    path = Path(repo_path).resolve()
    agents_md = path / DEFAULT_AGENT_FILE

    if not agents_md.exists():
        console.print(f"[yellow]No AGENTS.md found in {path}.[/yellow]")
        console.print("  Run [bold]agentsmd generate .[/bold] first.")
        sys.exit(1)

    diff_context(path, model=model, verbose=verbose, console=console)


@cli.command()
@click.argument("repo_path", default=".", type=click.Path(exists=True))
@click.option("--model", default=DEFAULT_MODEL, show_default=True)
@click.option("--verbose", "-v", is_flag=True, default=False)
def patch(repo_path, model, verbose) -> None:
    """Incrementally patch AGENTS.md for changed modules only."""
    print_banner()
    path = Path(repo_path).resolve()
    agents_md = path / DEFAULT_AGENT_FILE

    if not agents_md.exists():
        console.print("[yellow]No AGENTS.md found. Running full generation...[/yellow]")
        generator = AgentsMDGenerator(model=model, verbose=verbose, console=console)
        _, content, score = generator.run(str(path))
        agents_md.write_text(content)
        console.print(f"[green]✓[/green] Generated AGENTS.md (score: {score}/100)")
        return

    from .patcher import patch_context

    patch_context(path, model=model, verbose=verbose, console=console)


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
