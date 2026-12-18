# Repository operating contract

- Record the project build and test commands before editing.
- Keep persistent caches outside source control and name their location.
- Run the native tests and `scripts/verify_ready.py --json` before review.
- UI changes require a real browser check with a screenshot.
- Release and configuration changes require a public smoke test and version check.
- Data cutovers require write quiescence and an incremental reconciliation.
- Start diagnosis with a read-only query under 60 seconds before transferring large files.
- Replace obsolete paths when introducing a new path. Keep one authoritative entry point.
