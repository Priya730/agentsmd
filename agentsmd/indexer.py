"""Repo indexer: crawl files, extract language/structure signals."""

from __future__ import annotations

import os
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Optional


CODE_EXTENSIONS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java",
    ".rb", ".php", ".cs", ".cpp", ".c", ".h", ".swift", ".kt",
    ".scala", ".ex", ".exs", ".hs", ".ml", ".clj", ".r",
}

CONFIG_EXTENSIONS = {
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".env",
    ".conf", ".config",
}

CONFIG_FILENAMES = {
    "Makefile", "Dockerfile", "docker-compose.yml", "docker-compose.yaml",
    "pyproject.toml", "setup.py", "setup.cfg", "package.json",
    "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "CMakeLists.txt",
    "requirements.txt", "Pipfile", "poetry.lock", ".env.example",
    "tsconfig.json", "webpack.config.js", "vite.config.ts",
}

IGNORE_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv",
    "venv", "env", ".env", "ctx", "dist", "build", "target", ".build",
    ".next", ".nuxt", "coverage", ".coverage", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "vendor", "bower_components",
}

IGNORE_EXTENSIONS = {
    ".lock", ".sum", ".png", ".jpg", ".jpeg", ".gif", ".svg",
    ".ico", ".woff", ".woff2", ".ttf", ".eot", ".mp4", ".mp3",
    ".zip", ".tar", ".gz", ".pdf", ".pyc", ".pyo", ".class",
    ".o", ".so", ".dll", ".exe", ".bin",
}

MAX_FILE_BYTES = 150_000


class RepoIndexer:
    def __init__(self, repo_path: str, max_files: int = 200):
        self.root = Path(repo_path).resolve()
        self.max_files = max_files

    def build(self) -> dict:
        """Build a structured index of the repo."""
        all_files = self._collect_files()
        code_files = [f for f in all_files if f.suffix in CODE_EXTENSIONS]
        config_files = [f for f in all_files if f.name in CONFIG_FILENAMES or f.suffix in CONFIG_EXTENSIONS]

        prioritized = self._prioritize(code_files)
        selected = prioritized[: self.max_files]

        file_contents = {}
        total_loc = 0
        for fpath in selected:
            content = self._read_file(fpath)
            if content:
                file_contents[str(fpath.relative_to(self.root))] = content
                total_loc += content.count("\n")

        config_contents = {}
        for fpath in config_files[:20]:
            content = self._read_file(fpath, max_bytes=5000)
            if content:
                config_contents[str(fpath.relative_to(self.root))] = content

        languages = self._detect_languages(code_files)
        directory_tree = self._build_tree(depth=3)
        git_log = self._get_git_log()
        test_files = [str(f.relative_to(self.root)) for f in code_files if self._is_test(f)]

        return {
            "root": str(self.root),
            "file_count": len(code_files),
            "loc": total_loc,
            "languages": languages,
            "directory_tree": directory_tree,
            "file_contents": file_contents,
            "config_files": config_contents,
            "test_files": test_files[:30],
            "git_log": git_log,
            "selected_file_paths": [str(f.relative_to(self.root)) for f in selected],
        }

    def _collect_files(self) -> list[Path]:
        files = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [
                d for d in dirnames
                if d not in IGNORE_DIRS and not d.startswith(".")
            ]
            for fname in filenames:
                fpath = Path(dirpath) / fname
                if fpath.suffix not in IGNORE_EXTENSIONS:
                    files.append(fpath)
        return files

    def _prioritize(self, files: list[Path]) -> list[Path]:
        """Score and sort files by importance."""

        def score(f: Path) -> int:
            s = 0
            name = f.name.lower()
            parts = f.parts

            if name in (
                "main.py", "index.py", "app.py", "server.py",
                "main.ts", "index.ts", "index.js", "main.go",
                "main.rs", "lib.rs", "main.java", "application.java",
            ):
                s += 100
            depth = len(f.relative_to(self.root).parts)
            s += max(0, 10 - depth * 2)
            try:
                size = f.stat().st_size
                if size < 10_000:
                    s += 5
            except OSError:
                pass
            for part in parts:
                if part.lower() in (
                    "auth", "core", "api", "models", "routes",
                    "middleware", "services", "handlers",
                ):
                    s += 10
            return s

        return sorted(files, key=score, reverse=True)

    def _read_file(self, fpath: Path, max_bytes: int = MAX_FILE_BYTES) -> Optional[str]:
        try:
            with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                content = f.read(max_bytes)
            if len(content.strip()) == 0:
                return None
            return content
        except (OSError, PermissionError):
            return None

    def _detect_languages(self, files: list[Path]) -> list[str]:
        ext_counts: dict[str, int] = defaultdict(int)
        for f in files:
            ext_counts[f.suffix] += 1

        ext_to_lang = {
            ".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript",
            ".js": "JavaScript", ".jsx": "JavaScript", ".go": "Go",
            ".rs": "Rust", ".java": "Java", ".rb": "Ruby", ".php": "PHP",
            ".cs": "C#", ".cpp": "C++", ".c": "C", ".swift": "Swift",
            ".kt": "Kotlin", ".scala": "Scala", ".ex": "Elixir",
            ".hs": "Haskell", ".clj": "Clojure", ".r": "R",
        }

        lang_counts: dict[str, int] = defaultdict(int)
        for ext, count in ext_counts.items():
            lang = ext_to_lang.get(ext)
            if lang:
                lang_counts[lang] += count

        return [lang for lang, _ in sorted(lang_counts.items(), key=lambda item: -item[1])]

    def _build_tree(self, depth: int = 3) -> str:
        """Build a compact directory tree string."""
        lines = []
        self._walk_tree(self.root, self.root, depth, 0, lines)
        return "\n".join(lines[:80])

    def _walk_tree(self, root: Path, current: Path, max_depth: int, level: int, lines: list) -> None:
        if level > max_depth:
            return
        indent = "  " * level
        try:
            entries = sorted(current.iterdir(), key=lambda p: (p.is_file(), p.name))
        except PermissionError:
            return

        for entry in entries:
            if entry.name in IGNORE_DIRS or entry.name.startswith("."):
                continue
            if entry.is_dir():
                lines.append(f"{indent}{entry.name}/")
                self._walk_tree(root, entry, max_depth, level + 1, lines)
            elif entry.suffix not in IGNORE_EXTENSIONS:
                lines.append(f"{indent}{entry.name}")

    def _get_git_log(self) -> str:
        """Get recent git log — reveals hot files and dangerous patterns."""
        try:
            result = subprocess.run(
                ["git", "log", "--oneline", "--name-only", "-n", "30"],
                capture_output=True,
                text=True,
                cwd=self.root,
                timeout=10,
            )
            if result.returncode == 0:
                return result.stdout[:4000]
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass
        return ""

    def _is_test(self, fpath: Path) -> bool:
        name = fpath.name.lower()
        parts = [p.lower() for p in fpath.parts]
        return (
            name.startswith("test_")
            or name.endswith("_test.py")
            or name.endswith(".test.ts")
            or name.endswith(".spec.ts")
            or name.endswith(".test.js")
            or "test" in parts
            or "tests" in parts
            or "spec" in parts
            or "__tests__" in parts
        )
