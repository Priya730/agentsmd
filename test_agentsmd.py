"""Tests for agentsmd core components."""

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from agentsmd.indexer import RepoIndexer
from agentsmd.hooks import HOOK_MARKER, install_git_hook, uninstall_git_hook
from agentsmd.diff import _assess_staleness, _parse_generated_date, _parse_sections
from agentsmd.patcher import _replace_section


class TestRepoIndexer:
    def _make_repo(self, files: dict[str, str]) -> Path:
        """Create a temp repo with given file contents."""
        tmp = Path(tempfile.mkdtemp())
        (tmp / ".git").mkdir()
        for rel_path, content in files.items():
            full = tmp / rel_path
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(content)
        return tmp

    def test_basic_index(self):
        repo = self._make_repo(
            {
                "src/main.py": "def main():\n    pass\n",
                "src/utils.py": "def helper(): ...\n",
                "README.md": "# My project",
            }
        )
        indexer = RepoIndexer(str(repo))
        index = indexer.build()

        assert index["file_count"] >= 2
        assert "Python" in index["languages"]
        assert any("main.py" in p for p in index["selected_file_paths"])

    def test_ignores_node_modules(self):
        repo = self._make_repo(
            {
                "index.js": "console.log('hi')",
                "node_modules/lodash/index.js": "// lodash",
            }
        )
        indexer = RepoIndexer(str(repo))
        index = indexer.build()

        for p in index["selected_file_paths"]:
            assert "node_modules" not in p

    def test_prioritizes_entry_points(self):
        repo = self._make_repo(
            {
                "main.py": "if __name__ == '__main__': pass",
                "utils/helpers.py": "pass",
                "utils/deep/nested/thing.py": "pass",
            }
        )
        indexer = RepoIndexer(str(repo))
        index = indexer.build()

        assert index["selected_file_paths"][0] == "main.py"

    def test_detects_test_files(self):
        repo = self._make_repo(
            {
                "src/app.py": "pass",
                "tests/test_app.py": "import pytest",
            }
        )
        indexer = RepoIndexer(str(repo))
        index = indexer.build()

        assert any("test_app" in f for f in index["test_files"])

    def test_empty_repo(self):
        repo = self._make_repo({})
        indexer = RepoIndexer(str(repo))
        index = indexer.build()

        assert index["file_count"] == 0
        assert index["languages"] == []


class TestGitHooks:
    def _make_git_repo(self) -> Path:
        tmp = Path(tempfile.mkdtemp())
        (tmp / ".git" / "hooks").mkdir(parents=True)
        return tmp

    def test_install_creates_hook(self):
        repo = self._make_git_repo()
        install_git_hook(repo)

        hook_path = repo / ".git" / "hooks" / "post-commit"
        assert hook_path.exists()
        content = hook_path.read_text()
        assert HOOK_MARKER in content
        assert hook_path.stat().st_mode & 0o111

    def test_install_is_idempotent(self):
        repo = self._make_git_repo()
        install_git_hook(repo)
        install_git_hook(repo)

        hook_path = repo / ".git" / "hooks" / "post-commit"
        content = hook_path.read_text()
        assert content.count(HOOK_MARKER) == 1

    def test_install_appends_to_existing_hook(self):
        repo = self._make_git_repo()
        hook_path = repo / ".git" / "hooks" / "post-commit"
        hook_path.write_text("#!/bin/sh\necho 'existing hook'\n")

        install_git_hook(repo)
        content = hook_path.read_text()
        assert "existing hook" in content
        assert HOOK_MARKER in content

    def test_uninstall_removes_hook(self):
        repo = self._make_git_repo()
        install_git_hook(repo)
        uninstall_git_hook(repo)

        hook_path = repo / ".git" / "hooks" / "post-commit"
        assert not hook_path.exists()

    def test_uninstall_preserves_existing_hook(self):
        repo = self._make_git_repo()
        hook_path = repo / ".git" / "hooks" / "post-commit"
        hook_path.write_text("#!/bin/sh\necho 'existing'\n")

        install_git_hook(repo)
        uninstall_git_hook(repo)

        assert hook_path.exists()
        content = hook_path.read_text()
        assert "existing" in content
        assert HOOK_MARKER not in content


class TestDiff:
    SAMPLE_AGENTS_MD = """\
# AGENTS.md
<!-- Generated: 2025-01-15 -->

## Operating Rules
Keep it lean.

## Autonomy
Ask before risky actions.

## Repo Map
Auth lives in src/auth.
"""

    def test_parse_generated_date(self):
        date = _parse_generated_date(self.SAMPLE_AGENTS_MD)
        assert date == "2025-01-15"

    def test_parse_generated_date_missing(self):
        assert _parse_generated_date("# No date here") is None

    def test_parse_sections(self):
        sections = _parse_sections(self.SAMPLE_AGENTS_MD)
        assert "Operating Rules" in sections
        assert "Autonomy" in sections
        assert "Repo Map" in sections
        assert "Keep it lean." in sections["Operating Rules"]

    def test_staleness_auth_change(self):
        sections = _parse_sections(self.SAMPLE_AGENTS_MD)
        changed = ["src/auth/tokens.py", "src/auth/middleware.py"]
        staleness = _assess_staleness(changed, sections)
        assert staleness["Autonomy"][0] == "stale"

    def test_staleness_config_change(self):
        sections = _parse_sections(self.SAMPLE_AGENTS_MD)
        changed = ["pyproject.toml"]
        staleness = _assess_staleness(changed, sections)
        assert staleness["Operating Rules"][0] in ("stale", "maybe")

    def test_no_changes_all_current(self):
        sections = _parse_sections(self.SAMPLE_AGENTS_MD)
        staleness = _assess_staleness([], sections)
        for section, (status, _) in staleness.items():
            assert status == "current"


class TestPatcher:
    def test_replace_section_middle(self):
        content = """\
## First
first content

## Second
old content

## Third
third content
"""
        result = _replace_section(content, "Second", "new content")
        assert "new content" in result
        assert "old content" not in result
        assert "first content" in result
        assert "third content" in result

    def test_replace_section_last(self):
        content = """\
## First
first content

## Last
old last content
"""
        result = _replace_section(content, "Last", "new last content")
        assert "new last content" in result
        assert "old last content" not in result
        assert "first content" in result


class TestGeneratorSmoke:
    """Smoke test: mock the Gemini client and verify the pipeline runs end-to-end."""

    def test_generate_pipeline(self, tmp_path):
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.py").write_text("def main(): pass\n")
        (tmp_path / "src" / "utils.py").write_text("def helper(): pass\n")
        (tmp_path / "tests").mkdir()
        (tmp_path / "tests" / "test_main.py").write_text("def test_main(): pass\n")
        (tmp_path / "pyproject.toml").write_text('[project]\nname = "fake"\n')

        fake_analysis = "## Module Architecture\nOne module: src/main.py"
        fake_agents_md = """\
# AGENTS.md
<!-- Generated: 2025-01-01 -->

## Operating Rules
Keep changes focused and verify them.

## Autonomy
Ask before deleting data or touching production config.

## Repo Map
- src/main.py - entry point

## Commands
Run: python -m pytest

## Change Workflow
Run tests before calling work complete.

## Reference Files
- README.md - project overview
"""

        with patch("agentsmd.generator.GeminiClient") as mock_gemini:
            mock_client = MagicMock()
            mock_gemini.return_value = mock_client
            mock_client.generate.side_effect = [fake_analysis, fake_agents_md]

            from agentsmd.generator import AgentsMDGenerator

            gen = AgentsMDGenerator(model="gemini-2.5-flash")
            repo_path, content, score = gen.run(str(tmp_path))

        assert repo_path == str(tmp_path)
        assert "AGENTS.md" in content
        assert score > 0
