"""Incremental patcher: update only stale AGENTS.md sections."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from .diff import _assess_staleness, _get_changed_since, _parse_generated_date, _parse_sections
from .llm import DEFAULT_MODEL, GeminiClient
from .prompts import ANALYSIS_SYSTEM, _timestamp


def patch_context(
    repo_path: Path,
    model: str = DEFAULT_MODEL,
    verbose: bool = False,
    console: Optional[Console] = None,
) -> None:
    """Patch only the stale sections of AGENTS.md."""
    console = console or Console()
    claude_md_path = repo_path / "AGENTS.md"
    content = claude_md_path.read_text()

    generated_date = _parse_generated_date(content)
    changed_files = _get_changed_since(repo_path, since=generated_date)

    if not changed_files:
        console.print("[green]✓[/green] AGENTS.md is current — no changes detected.")
        return

    sections = _parse_sections(content)
    staleness = _assess_staleness(changed_files, sections)

    stale_sections = [section for section, (status, _) in staleness.items() if status in ("stale", "maybe")]
    if not stale_sections:
        console.print("[green]✓[/green] No sections need updating.")
        return

    console.print(f"[yellow]Patching {len(stale_sections)} section(s):[/yellow] {', '.join(stale_sections)}")

    changed_contents = _read_changed_files(repo_path, changed_files[:50])
    client = GeminiClient()

    new_content = content
    for section_name in stale_sections:
        with Progress(
            SpinnerColumn(style="green"),
            TextColumn(f"  Updating: {section_name}..."),
            console=console,
            transient=True,
        ) as progress:
            progress.add_task("patch")
            updated_section = _patch_section(
                client=client,
                model=model,
                section_name=section_name,
                current_section_text=sections.get(section_name, ""),
                changed_files=changed_contents,
                all_sections=sections,
            )

        new_content = _replace_section(new_content, section_name, updated_section)
        console.print(f"  [green]✓[/green] {section_name}")

    new_content = re.sub(
        r"Generated:\s*\d{4}-\d{2}-\d{2}",
        f"Generated: {_timestamp()}",
        new_content,
    )

    claude_md_path.write_text(new_content)
    console.print(f"\n[green]✓[/green] AGENTS.md patched — {len(stale_sections)} section(s) updated.")


def _read_changed_files(repo_path: Path, file_paths: list[str]) -> dict[str, str]:
    """Read contents of changed files."""
    contents = {}
    for rel_path in file_paths:
        full_path = repo_path / rel_path
        if full_path.exists() and full_path.is_file():
            try:
                text = full_path.read_text(encoding="utf-8", errors="replace")
                contents[rel_path] = text[:6000]
            except OSError:
                pass
    return contents


def _patch_section(
    client: GeminiClient,
    model: str,
    section_name: str,
    current_section_text: str,
    changed_files: dict[str, str],
    all_sections: dict[str, str],
) -> str:
    """Ask Gemini to update a single AGENTS.md section given changed files."""

    changed_summary = "\n".join(
        f"### {path}\n```\n{content[:3000]}\n```"
        for path, content in list(changed_files.items())[:10]
    )

    prompt = f"""\
You are updating a specific section of an AGENTS.md file.
Only update the section below — do not rewrite the entire file.

## Section to update: "{section_name}"

### Current content of this section:
{current_section_text or "(empty)"}

### Files that changed recently:
{changed_summary}

### Context from other sections (for reference):
{_summarize_other_sections(all_sections, section_name)}

---

Rewrite ONLY the "{section_name}" section content.
Keep entries that are still accurate. Update or add entries based on the changed files.
Remove entries that are clearly outdated.
Be specific — use exact file paths and symbol names.
Do NOT include the "## {section_name}" header in your response — just the content.
"""

    return client.generate(
        model=model,
        system_instruction=ANALYSIS_SYSTEM,
        prompt=prompt,
        max_tokens=2000,
    ).strip()


def _summarize_other_sections(sections: dict[str, str], exclude: str) -> str:
    parts = []
    for name, text in sections.items():
        if name != exclude and text.strip():
            parts.append(f"**{name}** (first 3 lines): " + "\n".join(text.splitlines()[:3]))
    return "\n".join(parts[:5])


def _replace_section(content: str, section_name: str, new_text: str) -> str:
    """Replace a section's content in the markdown document."""
    pattern = rf"(## {re.escape(section_name)}\n)(.*?)(?=\n## |\Z)"
    replacement = rf"\g<1>{new_text}\n"
    return re.sub(pattern, replacement, content, flags=re.DOTALL)
