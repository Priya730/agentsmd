"""Git hook management."""

from pathlib import Path
import stat

HOOK_SCRIPT = """\
#!/bin/sh
# agentsmd post-commit hook
# Detects changed modules and patches AGENTS.md automatically.

REPO_ROOT=$(git rev-parse --show-toplevel)
AGENTS_MD="$REPO_ROOT/AGENTS.md"

# Only run if AGENTS.md exists
if [ ! -f "$AGENTS_MD" ]; then
  exit 0
fi

# Check if agentsmd is available
if ! command -v agentsmd > /dev/null 2>&1; then
  exit 0
fi

# Get changed files in this commit
CHANGED=$(git diff-tree --no-commit-id -r --name-only HEAD 2>/dev/null | head -50)

if [ -z "$CHANGED" ]; then
  exit 0
fi

# Run patch (fast incremental update)
agentsmd patch "$REPO_ROOT" >/dev/null 2>&1 &

exit 0
"""

HOOK_MARKER = "# agentsmd post-commit hook"


def install_git_hook(repo_path: Path) -> None:
    """Install or update the agentsmd post-commit hook."""
    hooks_dir = repo_path / ".git" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_path = hooks_dir / "post-commit"

    if hook_path.exists():
        existing = hook_path.read_text()
        if HOOK_MARKER in existing:
            hook_path.write_text(HOOK_SCRIPT)
        else:
            hook_path.write_text(existing.rstrip() + "\n\n" + HOOK_SCRIPT)
    else:
        hook_path.write_text(HOOK_SCRIPT)

    current = hook_path.stat().st_mode
    hook_path.chmod(current | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def uninstall_git_hook(repo_path: Path) -> None:
    """Remove the agentsmd section from the post-commit hook."""
    hook_path = repo_path / ".git" / "hooks" / "post-commit"
    if not hook_path.exists():
        return

    content = hook_path.read_text()
    if HOOK_MARKER not in content:
        return

    lines = content.splitlines(keepends=True)
    filtered = []
    in_our_block = False
    for line in lines:
        if HOOK_MARKER in line:
            in_our_block = True
        if not in_our_block:
            filtered.append(line)

    new_content = "".join(filtered).rstrip()
    if new_content.strip() in ("#!/bin/sh", ""):
        hook_path.unlink()
    else:
        hook_path.write_text(new_content + "\n")
