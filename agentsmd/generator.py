"""Core generator: repo ingestion + multi-pass Gemini analysis."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

from .indexer import RepoIndexer
from .llm import DEFAULT_MODEL, GeminiClient
from .prompts import ANALYSIS_SYSTEM, build_analysis_prompt, build_synthesis_prompt


class AgentsMDGenerator:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        max_files: int = 200,
        verbose: bool = False,
        console: Optional[Console] = None,
    ):
        self.model = model
        self.max_files = max_files
        self.verbose = verbose
        self.console = console or Console()
        self.client = GeminiClient()

    def run(self, target: str) -> tuple[str, str, int]:
        """
        Main entry point.
        Returns (repo_path, agents_md_content, score).
        """
        repo_path = self._resolve_target(target)

        with self._progress("Indexing repository...") as progress:
            task = progress.add_task("index", total=None)
            indexer = RepoIndexer(repo_path, max_files=self.max_files)
            index = indexer.build()
            progress.update(task, description=f"Indexed {index['file_count']} files, {index['loc']:,} LOC")

        if self.verbose:
            self._print_index_summary(index)

        with self._progress("Running analysis agent...") as progress:
            task = progress.add_task("analysis", total=None)
            analysis = self._run_analysis(index)
            progress.update(task, description="Analysis complete")

        with self._progress("Synthesizing AGENTS.md...") as progress:
            task = progress.add_task("synthesis", total=None)
            claude_md = self._run_synthesis(index, analysis)
            progress.update(task, description="Synthesis complete")

        score = self._compute_score(claude_md)
        return repo_path, claude_md, score

    def _resolve_target(self, target: str) -> str:
        """Clone a GitHub URL or resolve a local path."""
        if target.startswith("https://github.com") or target.startswith("git@"):
            return self._clone_repo(target)

        path = Path(target).expanduser().resolve()
        if not path.exists():
            raise ValueError(f"Path does not exist: {path}")
        return str(path)

    def _clone_repo(self, url: str) -> str:
        """Shallow-clone a GitHub repo to a temp directory."""
        tmp = tempfile.mkdtemp(prefix="agentsmd_")
        with self._progress(f"Cloning {url}...") as progress:
            task = progress.add_task("clone", total=None)
            result = subprocess.run(
                ["git", "clone", "--depth=1", url, tmp],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                raise RuntimeError(f"git clone failed:\n{result.stderr}")
            progress.update(task, description="Clone complete")
        return tmp

    def _run_analysis(self, index: dict) -> str:
        """First Gemini pass: structural analysis."""
        prompt = build_analysis_prompt(index)
        return self.client.generate(
            model=self.model,
            system_instruction=ANALYSIS_SYSTEM,
            prompt=prompt,
            max_tokens=4096,
        )

    def _run_synthesis(self, index: dict, analysis: str) -> str:
        """Second Gemini pass: generate the final AGENTS.md."""
        prompt = build_synthesis_prompt(index, analysis)
        content = self.client.generate(
            model=self.model,
            system_instruction=ANALYSIS_SYSTEM,
            prompt=prompt,
            max_tokens=8000,
        )

        if content.strip().startswith("```"):
            lines = content.strip().splitlines()
            lines = [line for line in lines if not line.strip().startswith("```")]
            content = "\n".join(lines)

        return content

    def _compute_score(self, claude_md: str) -> int:
        """
        Heuristic quality score 0-100.
        Checks for presence of required sections and content depth.
        """
        required_sections = [
            "## Operating Rules",
            "## Autonomy",
            "## Repo Map",
            "## Commands",
            "## Change Workflow",
            "## Reference Files",
        ]
        score = 0
        for section in required_sections:
            if section in claude_md:
                score += 12
        lines = claude_md.strip().splitlines()
        if len(lines) > 60:
            score += 10
        if len(lines) > 100:
            score += 10
        return min(score, 100)

    def _progress(self, description: str) -> Progress:
        return Progress(
            SpinnerColumn(style="green"),
            TextColumn("[progress.description]{task.description}"),
            TimeElapsedColumn(),
            console=self.console,
            transient=False,
        )

    def _print_index_summary(self, index: dict) -> None:
        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_row("[dim]files[/dim]", str(index["file_count"]))
        table.add_row("[dim]loc[/dim]", f"{index['loc']:,}")
        table.add_row("[dim]languages[/dim]", ", ".join(index.get("languages", [])))
        self.console.print(table)
