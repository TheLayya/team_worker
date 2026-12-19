# Multi-Agent Role Templates

This directory provides portable, zero-dependency engineering role definitions used by `scripts/init_team.py` to bootstrap a complete AI development team across coding hosts.

## When to Use a Team (Size × Stakes)

- **Direct (no team needed)**: Clear, low-risk edits (typos, copy/style tweaks, user-scoped small fixes, standalone single-file scripts with obvious defaults) go straight to implementation and minimal verification — **do not spin up subagents or a team**.
- **Focused Build (1 builder + independent reviewer for feature/high-stakes)**: Single cohesive capability, root-cause-unknown bugs, or **any high-stakes change** (auth, billing, migrations, delete cascades, production writes, shared contracts — even a 2-line diff).
- **Team (invoke only needed roles)**: 2+ independent subdomains with zero shared state, multi-surface greenfield projects, or cutovers/launches requiring QA and shipping probes. If a Direct task exposes hidden coupling mid-flight, stop and step up.

## Team Presets

| Preset | Roles Included | Best For |
| --- | --- | --- |
| `core` (default) | `architect`, `frontend`, `backend`, `reviewer`, `qa`, `devops` | Everyday full-stack software delivery |
| `full` | All 6 `core` roles + `ux`, `infra` | Multi-page product redesigns, complex networking, or multi-node infrastructure |

## Roles & Bound Skills

| Role | Focus | Bound Skills | Mode |
| --- | --- | --- | --- |
| `architect` | System boundaries, 0→1 bootstrap, API/DB contracts, async integration, refactors | `spec-before-code`, `greenfield-bootstrap`, `async-integration-craft`, `systematic-debugging`, `safe-migration-cleanup`, `compound-learning` | read/write |
| `frontend` | User-facing UI, honest error propagation, responsive layouts, builds | `frontend-ui-craft`, `real-browser-qa`, `spec-before-code`, `tdd-vertical`, `systematic-debugging`, `compound-learning` | read/write |
| `backend` | Data integrity, APIs, async/media/webhooks, migrations, vertical-slice tests | `spec-before-code`, `async-integration-craft`, `tdd-vertical`, `systematic-debugging`, `safe-migration-cleanup`, `compound-learning` | read/write |
| `reviewer` | Independent five-axis bug-hunting diff review | `bug-hunting-review`, `systematic-debugging` | read-only |
| `qa` | Real-browser and real-data-clone end-to-end verification | `real-browser-qa`, `systematic-debugging`, `tdd-vertical`, `compound-learning` | read/write |
| `devops` | Releases, rollbacks, cutover role mapping, cache freshness, live smoke checks | `production-shipping`, `async-integration-craft`, `safe-migration-cleanup`, `systematic-debugging`, `compound-learning` | read/write |
| `ux` | User journeys, copy without jargon, design tokens, state matrices, accessibility | `frontend-ui-craft`, `spec-before-code`, `greenfield-bootstrap` | read/write |
| `infra` | Hosts, DNS, TLS, storage read/write chains, network paths, target-side probes | `production-shipping`, `async-integration-craft`, `systematic-debugging`, `safe-migration-cleanup` | read/write |

## Generated Host Layouts

- **Claude Code**: `.claude/agents/<role>.md` (or `~/.claude/agents/<role>.md`)
- **Codex CLI**: `.codex/agents/<role>.toml` (or `~/.codex/agents/<role>.toml`, with `sandbox_mode = "read-only"` on `reviewer`; no model hardcoded so it inherits your session model)
- **Portable `.agents`**: `.agents/agents/<role>.md` (or `~/.agents/agents/<role>.md`)

Run `python scripts/init_team.py --apply` to install both skills and role definitions safely. Use `python scripts/init_team.py --doctor` for a read-only team health check (host parity, Codex hook approval, dead `SOUL.md` paths, copy-pasted boilerplate, bloated `MEMORY.md`, stale directives, and home-root stray files). On multi-bot runtimes, `--apply --sync-bots --sync-souls` backs up each specialist bot's existing `SOUL.md` to `memory/soul-backup-*.md` before writing a sharp role-specific persona (controller bots are never touched). Managed files are tracked in `.team-worker-agents.json` so `--uninstall` never removes unrelated custom agents.
