# agentsmd

> Generate a lean `AGENTS.md` for coding agents.

Generate and maintain lean `AGENTS.md` files for coding agents.
Point at any repo - local or GitHub - and get a routing-layer instruction file
for Codex and Gemini.

```bash
pip install -e '.[dev]'
export GEMINI_API_KEY=your-gemini-api-key

agentsmd generate .
# ✓ Written to ./AGENTS.md
```

## Why

Most agent instruction files fail because they are too long, too generic, or too
README-like. The better pattern is a lean core file with session-critical rules,
commands, escalation boundaries, and pointers to deeper reference docs.

agentsmd runs a two-pass analysis using Gemini to extract what a long-time
maintainer would tell an agent before it starts editing.

## Use In Projects

If you want to run it against a repo you already pushed to GitHub:

```bash
git clone https://github.com/<you>/<project>.git
cd <project>
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
export GEMINI_API_KEY=your-gemini-api-key
agentsmd generate . --dry-run
agentsmd generate .
```

If you want it to keep the instructions fresh:

```bash
agentsmd install-hook .
```

## Commands

```bash
# Generate AGENTS.md from a local repo
agentsmd generate .
agentsmd generate ~/projects/my-api

# Generate from a GitHub URL (shallow clone)
agentsmd generate https://github.com/org/repo

# Dry run — print without writing
agentsmd generate . --dry-run

# Install the git hook (auto-patches on commit)
agentsmd install-hook .

# See what's stale
agentsmd diff .

# Incrementally patch stale sections only
agentsmd patch .
```

## Options

```
agentsmd generate [OPTIONS] [TARGET]

  --output, -o PATH     Output file path (default: <repo>/AGENTS.md)
  --model TEXT          Gemini model (default: gemini-2.5-flash)
  --max-files INT       Max files to analyze (default: 200)
  --no-hook             Skip git hook installation prompt
  --dry-run             Print output without writing
  --verbose, -v         Show detailed steps
```

## What it extracts

| Section | What it contains |
|---|---|
| **Operating Rules** | The small set of rules worth loading in every session |
| **Autonomy** | What the agent can do directly vs what needs confirmation |
| **Repo Map** | Module boundaries, key paths, load-bearing code |
| **Commands** | Build, test, lint, dev, and inspection commands |
| **Change Workflow** | Safe change process, gotchas, verification expectations |
| **Reference Files** | Files/docs to load only when relevant |

## Why AGENTS.md

- Codex uses `AGENTS.md` files scoped by directory.
- Gemini tooling now supports `AGENTS.md` files in project trees.
- A lean `AGENTS.md` keeps the agent instructions portable across tools.

## Pitch

Keep all your AI coding agents in sync with one source of truth. Write your
agent instructions once. Run them across Claude, Codex, and more.

## The git hook

```bash
agentsmd install-hook .
```

Installs a `post-commit` hook that runs `agentsmd patch .` after every commit.
The patch command is incremental — it only re-analyzes sections that correspond to
changed modules, keeping the operation fast (~3–5s for small changesets).

## Requirements

- Python 3.10+
- `GEMINI_API_KEY` environment variable
- `git` in PATH (for GitHub URL support and hook features)

## Quick start for this repo

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
export GEMINI_API_KEY=your-gemini-api-key

agentsmd generate . --dry-run
```

If you want to target a different Gemini model, pass `--model`, for example
`agentsmd generate . --model gemini-2.5-pro`.

## License

MIT
