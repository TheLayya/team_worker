# Multi-Agent Role Templates

This directory provides portable, zero-dependency engineering role definitions used by `scripts/init_team.py` to bootstrap a complete AI development team across coding hosts.

## Team Presets

| Preset | Roles Included | Best For |
| --- | --- | --- |
| `core` (default) | `architect`, `frontend`, `backend`, `reviewer`, `qa`, `devops` | Everyday full-stack software delivery |
| `full` | All 6 `core` roles + `ux`, `infra` | Multi-page product redesigns, complex networking, or multi-node infrastructure |

## Roles & Bound Skills

| Role | Focus | Bound Skills | Mode |
| --- | --- | --- | --- |
| `architect` | System boundaries, API/DB contracts, minimal specs, safe refactors | `spec-before-code`, `systematic-debugging`, `safe-migration-cleanup` | read/write |
| `frontend` | User-facing UI, honest error propagation, responsive layouts, builds | `frontend-ui-craft`, `real-browser-qa`, `tdd-vertical`, `systematic-debugging` | read/write |
| `backend` | Data integrity, APIs, persistence, migrations, vertical-slice tests | `spec-before-code`, `tdd-vertical`, `systematic-debugging`, `safe-migration-cleanup` | read/write |
| `reviewer` | Independent five-axis bug-hunting diff review | `bug-hunting-review` | read-only |
| `qa` | Real-browser and real-data-clone end-to-end verification | `real-browser-qa`, `systematic-debugging`, `tdd-vertical` | read/write |
| `devops` | Releases, rollbacks, CI/CD, cache freshness, live smoke checks | `production-shipping`, `safe-migration-cleanup`, `systematic-debugging` | read/write |
| `ux` | User journeys, copy without jargon, state matrices, accessibility | `frontend-ui-craft`, `spec-before-code` | read/write |
| `infra` | Hosts, DNS, TLS, storage CORS, network paths, target-side probes | `production-shipping`, `systematic-debugging`, `safe-migration-cleanup` | read/write |

## Generated Host Layouts

- **Claude Code**: `.claude/agents/<role>.md` (or `~/.claude/agents/<role>.md`)
- **Codex CLI**: `.codex/agents/<role>.toml` (or `~/.codex/agents/<role>.toml`, with `sandbox_mode = "read-only"` on `reviewer`; no model hardcoded so it inherits your session model)
- **Portable `.agents`**: `.agents/agents/<role>.md` (or `~/.agents/agents/<role>.md`)

Run `python scripts/init_team.py --apply` to install both skills and role definitions safely. Managed files are tracked in `.team-worker-agents.json` so `--uninstall` never removes unrelated custom agents.
