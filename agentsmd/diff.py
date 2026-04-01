"""Context drift detection: compare repo state to AGENTS.md."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Optional

from rich import box
from rich.console import Console
from rich.table import Table


def diff_context(
    repo_path: Path,
    model: str = "gemini-2.5-flash",
    verbose: bool = False,
    console: Optional[Console] = None,
) -> None:
    """Show which sections of AGENTS.md are likely stale."""
    console = console or Console()
    claude_md = repo_path / "AGENTS.md"

    generated_date = _parse_generated_date(claude_md.read_text())
    changed_files = _get_changed_since(repo_path, since=generated_date)
    sections = _parse_sections(claude_md.read_text())

    console.print()
    if not changed_files:
        console.print("[green]✓[/green] No files changed since AGENTS.md was generated.")
        return

    console.print(
        f"[yellow]{len(changed_files)} files changed[/yellow] since AGENTS.md was generated "
        f"({generated_date or 'unknown date'})\n"
    )

    if verbose:
        for changed_file in changed_files[:20]:
            console.print(f"  [dim]{changed_file}[/dim]")
        console.print()

    staleness = _assess_staleness(changed_files, sections)

    table = Table(box=box.SIMPLE, show_header=True, header_style="dim")
    table.add_column("Section", style="bold")
    table.add_column("Status")
    table.add_column("Reason", style="dim")

    for section, (status, reason) in staleness.items():
        if status == "stale":
            icon = "[red]⚠  stale[/red]"
        elif status == "maybe":
            icon = "[yellow]~  possibly stale[/yellow]"
        else:
            icon = "[green]✓  current[/green]"
        table.add_row(section, icon, reason)

    console.print(table)
    console.print()

    stale_count = sum(1 for status, _ in staleness.values() if status in ("stale", "maybe"))
    if stale_count > 0:
        console.print(f"  Run [bold]agentsmd patch .[/bold] to update {stale_count} stale section(s).")
    else:
        console.print("[green]✓[/green] All sections appear current.")


def _parse_generated_date(content: str) -> Optional[str]:
    match = re.search(r"Generated:\s*(\d{4}-\d{2}-\d{2})", content)
    return match.group(1) if match else None


def _get_changed_since(repo_path: Path, since: Optional[str]) -> list[str]:
    """Get files changed since the AGENTS.md generation date."""
    try:
        if since:
            result = subprocess.run(
                ["git", "log", f"--since={since}", "--name-only", "--format=", "--no-merges"],
                capture_output=True,
                text=True,
                cwd=repo_path,
                timeout=10,
            )
        else:
            result = subprocess.run(
                ["git", "diff", "--name-only", "HEAD~10", "HEAD"],
                capture_output=True,
                text=True,
                cwd=repo_path,
                timeout=10,
            )
        if result.returncode == 0:
            return [line for line in result.stdout.strip().splitlines() if line.strip()]
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return []


def _parse_sections(content: str) -> dict[str, str]:
    """Extract sections from AGENTS.md."""
    sections = {}
    current_title = None
    current_lines = []
    for line in content.splitlines():
        if line.startswith("## "):
            if current_title:
                sections[current_title] = "\n".join(current_lines)
            current_title = line[3:].strip()
            current_lines = []
        elif current_title:
            current_lines.append(line)
    if current_title:
        sections[current_title] = "\n".join(current_lines)
    return sections


def _assess_staleness(
    changed_files: list[str],
    sections: dict[str, str],
) -> dict[str, tuple[str, str]]:
    """Heuristic: map changed files to which sections they affect."""

    def files_match(patterns: list[str]) -> list[str]:
        matched = []
        for changed_file in changed_files:
            for pattern in patterns:
                if pattern.lower() in changed_file.lower():
                    matched.append(changed_file)
                    break
        return matched

    results = {}

    arch_signals = files_match(["__init__", "mod.rs", "lib.rs", "main.", "index.", "app.", "server."])
    if arch_signals:
        results["Repo Map"] = ("stale", f"{len(arch_signals)} entry point(s) changed")
    else:
        results["Repo Map"] = ("current", "no structural changes detected")

    conv_signals = files_match([
        "pyproject.toml", "setup.cfg", ".eslintrc", "tsconfig",
        "prettier", ".flake8", "ruff.toml", "clippy",
    ])
    if conv_signals:
        results["Operating Rules"] = ("maybe", f"config files changed: {', '.join(conv_signals[:2])}")
    else:
        results["Operating Rules"] = ("current", "no config changes")

    if len(changed_files) > 15:
        results["Reference Files"] = ("maybe", f"{len(changed_files)} files changed — references may be outdated")
    else:
        results["Reference Files"] = ("current", "")

    danger_signals = files_match(["migration", "auth", "crypto", "secret", "password", "token", "security"])
    if danger_signals:
        results["Autonomy"] = ("stale", f"sensitive files changed: {', '.join(danger_signals[:2])}")
    else:
        results["Autonomy"] = ("current", "no sensitive file changes")

    results["Change Workflow"] = ("current", "requires manual review or full regeneration")

    workflow_signals = files_match(["Makefile", ".github", "Dockerfile", "docker-compose", "scripts/", ".sh"])
    if workflow_signals:
        results["Commands"] = ("stale", "workflow files changed")
    else:
        results["Commands"] = ("current", "")

    return results

