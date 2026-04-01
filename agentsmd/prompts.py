"""
Prompt engineering for agentsmd.

The prompts are designed to produce lean agent instruction files that act as
routing layers, not README replacements.
"""

from __future__ import annotations


ANALYSIS_SYSTEM = """\
You are a senior staff engineer designing an instruction file for coding agents.
Your job is NOT to summarize what the project does for humans.
Your job is to extract the information that an AI coding agent needs to work
effectively in this codebase without making costly mistakes.

Think like a 10-year employee who knows where all the bodies are buried:
- What are the real module boundaries (not just folder names)?
- What patterns does this team actually use (not what they say they use)?
- What are the things you must never touch carelessly?
- What anti-patterns exist that an agent might accidentally replicate?
- What are the implicit contracts between modules?

Be concrete, specific, and honest. Do not write marketing copy.
Use exact file paths, function names, and module names from the codebase.
Prefer a lean routing layer over an encyclopedia. Put session-critical guidance
inline, and point to files the agent should read when needed.
"""


def build_analysis_prompt(index: dict) -> str:
    """First-pass prompt: extract raw structural signals."""

    file_section = _build_file_section(index["file_contents"], max_total_chars=80_000)
    config_section = _build_config_section(index["config_files"])

    return f"""\
Analyze this codebase and extract structural signals for a high-signal AGENTS.md file.

## Repository Overview
- Root: {index['root']}
- Files analyzed: {index['file_count']} total, {len(index['file_contents'])} read
- Lines of code: {index['loc']:,}
- Languages: {', '.join(index.get('languages', ['unknown']))}

## Directory Structure
```
{index['directory_tree']}
```

## Configuration & Build Files
{config_section}

## Git History (last 30 commits)
```
{index.get('git_log', 'not available')}
```

## Test Files Detected
{chr(10).join('- ' + f for f in index.get('test_files', [])[:20]) or 'none detected'}

## Source Files
{file_section}

---

Based on the above, produce a structured analysis covering:

### 1. Module Architecture
- What are the real top-level modules and their responsibilities?
- What depends on what? (dependency direction)
- Which modules are "load-bearing" vs leaf/utility?
- Are there circular dependencies or architectural violations?

### 2. Detected Conventions
- Language version and runtime
- Code style (formatting, naming, import ordering)
- Error handling patterns (exceptions vs result types, logging approach)
- Async patterns (if any)
- Testing conventions (framework, factory vs fixture, naming)
- How are configs/secrets managed?

### 3. Repo Map & Key Files
List the 8-15 most important files an agent must understand before touching the codebase.
Format: `path/to/file.py` — one sentence on why it matters.

### 4. Danger Zones
Files or modules that are risky to modify. Be specific about WHY:
- Cryptographic primitives
- Shared state / global singletons
- Database migration scripts
- Files modified in many commits (churn = risk)
- Security-sensitive paths
- Files with non-obvious external dependencies

### 5. Anti-Patterns to Avoid
What patterns exist in older code that agents must NOT replicate?
Look for: deprecated APIs still in use, known bad patterns in comments/TODOs,
inconsistent approaches that were superseded.

### 6. Commands & Workflow Hints
- What's the correct way to run tests?
- How do you start the dev server?
- Are there pre-commit hooks or linters to run?
- Any non-obvious gotchas for making changes?

### 7. Escalation & Safe Autonomy
- What can an agent do without asking?
- What actions should always be confirmed first?
- Which actions are risky in this repo even if technically reversible?

### 8. Reference Files
- Which existing docs should be loaded on demand instead of copied inline?
- Prefer specific files like `README.md`, `docs/*.md`, CI configs, build files.

Be specific. Use actual file paths and symbol names from the codebase.
"""


def build_synthesis_prompt(index: dict, analysis: str) -> str:
    """Second-pass prompt: synthesize the final AGENTS.md."""
    return f"""\
You have analyzed a codebase. Now write the AGENTS.md file.

## Your Analysis
{analysis}

## Repository Stats
- Languages: {', '.join(index.get('languages', ['unknown']))}
- Scale: {index['file_count']} files, {index['loc']:,} LOC

---

Write an AGENTS.md file for this repository.

CRITICAL REQUIREMENTS:
1. This is NOT a README. Do not describe what the project does for end users.
2. Keep it lean. Only include guidance that is worth loading every session.
3. Every piece of information must be actionable for an AI agent.
4. Use exact file paths, function/class names, and module names.
5. Prefer principles and escalation rules over long edge-case lists.
6. Point to reference files for deeper docs instead of copying them inline.
7. Be terse. Agents don't need prose — they need precise facts.

Use EXACTLY this structure:

```markdown
# AGENTS.md
<!-- Generated by agentsmd. Do not edit manually — run `agentsmd patch .` to update. -->
<!-- Generated: {_timestamp()} -->

## Operating Rules
- Prefer the smallest safe change that solves the problem.
- Reuse existing commands, modules, and conventions before inventing new ones.
- If a command exists in the repo, use that command instead of a generic fallback.
- Keep diffs tight and readable; avoid broad refactors unless they are the task.

## Autonomy
- Act directly on documentation, tests, and small code fixes when the impact is local.
- Confirm before deleting files, changing public APIs, altering dependencies, or touching secrets/infra.
- Confirm before rewiring core file discovery, hook behavior, or output format changes.
- If you are unsure whether a change is reversible or cross-cutting, pause and ask.

## Repo Map
[module boundaries, key paths, dependency directions]

## Commands
- Include the exact install, test, lint, and first-run commands that actually work here.
- Prefer repo-specific commands from `README.md`, `pyproject.toml`, and CI configs.
- If a command is missing, say so explicitly instead of guessing.

## Change Workflow
- Make the smallest change that fixes the issue, then verify it.
- Run the relevant tests before claiming the task is done.
- Update this file when commands, workflow, or safe-change boundaries shift.
- Treat generated instruction files as source of truth for agent behavior.

## Reference Files
- List docs and configs an agent should read on demand, not everything inline.
- Prefer `README.md`, `pyproject.toml`, CI configs, and domain docs.
```

The file should work well as a shared instructions file for Codex and Gemini.
Keep this document tool-agnostic.

Write the complete AGENTS.md now. Do not include any preamble or explanation outside the markdown.
"""


def _build_file_section(file_contents: dict[str, str], max_total_chars: int = 80_000) -> str:
    """Build the file contents section, respecting a total character budget."""
    parts = []
    total = 0
    for path, content in file_contents.items():
        if len(content) > 8000:
            content = content[:8000] + f"\n... (truncated, {len(content) - 8000} chars omitted)"

        chunk = f"### {path}\n```\n{content}\n```\n"
        if total + len(chunk) > max_total_chars:
            parts.append(f"... ({len(file_contents) - len(parts)} more files omitted due to context limit)")
            break
        parts.append(chunk)
        total += len(chunk)

    return "\n".join(parts)


def _build_config_section(config_files: dict[str, str]) -> str:
    parts = []
    for path, content in config_files.items():
        parts.append(f"**{path}**\n```\n{content[:2000]}\n```")
    return "\n".join(parts) if parts else "No config files found."


def _timestamp() -> str:
    from datetime import datetime

    return datetime.now().strftime("%Y-%m-%d")
