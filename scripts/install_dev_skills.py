#!/usr/bin/env python3
"""Cross-platform installer for modular engineering skills (stdlib only).

Installs, verifies, or cleanly uninstalls the engineering skill pack into
coding-agent skill directories (~/.agents/skills, ~/.claude/skills,
~/.codex/skills, or explicit --target / --bot-home directories).

Deduplicates paths that resolve to the same physical directory (e.g. Windows
junctions or symlinks) so files are never double-copied. Tracks installed
skills via a manifest (.team-worker-skills.json) so --uninstall never touches
unrelated user skills.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
from typing import Any

MANIFEST_NAME = ".team-worker-skills.json"

SKILL_NAMES: tuple[str, ...] = (
    "spec-before-code",
    "greenfield-bootstrap",
    "async-integration-craft",
    "tdd-vertical",
    "systematic-debugging",
    "frontend-ui-craft",
    "real-browser-qa",
    "bug-hunting-review",
    "safe-migration-cleanup",
    "production-shipping",
    "compound-learning",
)

ROLE_PRESETS: dict[str, tuple[str, ...]] = {
    "all": SKILL_NAMES,
    "lead": ("spec-before-code", "greenfield-bootstrap", "compound-learning"),
    "architect": ("spec-before-code", "greenfield-bootstrap", "async-integration-craft", "systematic-debugging", "safe-migration-cleanup", "compound-learning"),
    "frontend": ("frontend-ui-craft", "real-browser-qa", "spec-before-code", "tdd-vertical", "systematic-debugging", "compound-learning"),
    "backend": ("spec-before-code", "async-integration-craft", "tdd-vertical", "systematic-debugging", "safe-migration-cleanup", "compound-learning"),
    "reviewer": ("bug-hunting-review", "systematic-debugging"),
    "qa": ("real-browser-qa", "systematic-debugging", "tdd-vertical", "compound-learning"),
    "ux": ("frontend-ui-craft", "spec-before-code", "greenfield-bootstrap"),
    "devops": ("production-shipping", "async-integration-craft", "safe-migration-cleanup", "systematic-debugging", "compound-learning"),
    "infra": ("production-shipping", "async-integration-craft", "systematic-debugging", "safe-migration-cleanup"),
}

BROKEN_DIRECTIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("disable_model_invocation", re.compile(r"^disable-model-invocation:\s*true\s*$", re.M)),
    ("dead_setup_command", re.compile(r"/setup-matt-pocock-skills")),
    ("dead_rollout_lint", re.compile(r"\brollout_lint\.py\b")),
    ("dead_contract_lint", re.compile(r"\bcontract_lint\.py\b")),
    ("dead_evidence_lint", re.compile(r"\bevidence_lint\.py\b")),
    ("dead_billing_lint", re.compile(r"\bbilling_lint\.py\b")),
    ("dead_net_plan_lint", re.compile(r"\bnet_plan_lint\.py\b")),
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _realpath_key(path: pathlib.Path) -> str:
    resolved = os.path.realpath(str(path))
    return os.path.normcase(resolved)


def _default_source_dir() -> pathlib.Path:
    here = pathlib.Path(__file__).resolve().parent
    candidate_host = here / "dev-skills"
    if candidate_host.is_dir() and any((candidate_host / s / "SKILL.md").is_file() for s in SKILL_NAMES):
        return candidate_host
    candidate_repo = here.parent / "skills"
    if candidate_repo.is_dir() and any((candidate_repo / s / "SKILL.md").is_file() for s in SKILL_NAMES):
        return candidate_repo
    return candidate_repo


def _parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---\n", 4)
    if end == -1:
        end = text.find("\n---", 4)
        if end == -1:
            return {}
    block = text[4:end]
    result: dict[str, str] = {}
    for line in block.splitlines():
        if not line or line.startswith((" ", "\t")) or ":" not in line:
            continue
        key, val = line.split(":", 1)
        result[key.strip()] = val.strip().strip('"').strip("'")
    return result


def _validate_skill_file(path: pathlib.Path, expected_name: str, expected_sha: str | None = None) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return ["missing SKILL.md"]
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append("has UTF-8 BOM")
    if b"\r" in raw:
        errors.append("contains CR (expected LF)")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return errors + [f"invalid UTF-8: {exc}"]
    fm = _parse_frontmatter(text)
    if fm.get("name") != expected_name:
        errors.append(f"frontmatter name mismatch: {fm.get('name')!r} != {expected_name!r}")
    if not fm.get("description"):
        errors.append("missing frontmatter description")
    for label, pat in BROKEN_DIRECTIVE_PATTERNS:
        if pat.search(text):
            errors.append(f"broken directive: {label}")
    if expected_sha is not None and _sha256_bytes(raw) != expected_sha:
        errors.append("sha256 mismatch with source")
    return errors


def _discover_targets(home: pathlib.Path, targets: list[str], bot_homes: list[str]) -> list[pathlib.Path]:
    raw_targets: list[pathlib.Path] = []
    for t in targets:
        raw_targets.append(pathlib.Path(t).expanduser())
    for bh in bot_homes:
        bpath = pathlib.Path(bh).expanduser()
        raw_targets.append(bpath / "skills")
        agents_skills = bpath / ".agents" / "skills"
        if agents_skills.exists():
            raw_targets.append(agents_skills)
    if not raw_targets:
        candidates = (
            (home / ".agents", home / ".agents" / "skills"),
            (home / ".claude", home / ".claude" / "skills"),
            (home / ".codex", home / ".codex" / "skills"),
        )
        for parent, skill_dir in candidates:
            if parent.exists():
                raw_targets.append(skill_dir)
        if not raw_targets:
            raw_targets.append(home / ".agents" / "skills")

    deduped: list[pathlib.Path] = []
    seen: set[str] = set()
    for p in raw_targets:
        key = _realpath_key(p)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(p)
    return deduped


def _load_manifest(target_dir: pathlib.Path) -> dict[str, Any]:
    mf = target_dir / MANIFEST_NAME
    if not mf.is_file():
        return {"version": 1, "skills": {}}
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("skills"), dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"version": 1, "skills": {}}


def _write_manifest(target_dir: pathlib.Path, data: dict[str, Any]) -> None:
    mf = target_dir / MANIFEST_NAME
    payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    mf.write_bytes(payload.encode("utf-8"))


def _copy_skill(source_dir: pathlib.Path, target_dir: pathlib.Path, name: str) -> str:
    src_file = source_dir / name / "SKILL.md"
    raw = src_file.read_bytes()
    dst_dir = target_dir / name
    dst_dir.mkdir(parents=True, exist_ok=True)
    (dst_dir / "SKILL.md").write_bytes(raw)
    return _sha256_bytes(raw)


def _apply(source_dir: pathlib.Path, targets: list[pathlib.Path], skills: tuple[str, ...]) -> dict[str, Any]:
    source_errors: dict[str, list[str]] = {}
    for name in skills:
        errs = _validate_skill_file(source_dir / name / "SKILL.md", name)
        if errs:
            source_errors[name] = errs
    if source_errors:
        return {"mode": "apply", "ok": False, "source": str(source_dir), "source_errors": source_errors}

    results: list[dict[str, Any]] = []
    for target in targets:
        target.mkdir(parents=True, exist_ok=True)
        manifest = _load_manifest(target)
        installed: dict[str, str] = {}
        for name in skills:
            digest = _copy_skill(source_dir, target, name)
            installed[name] = digest
            manifest["skills"][name] = digest
        manifest["version"] = 1
        _write_manifest(target, manifest)
        results.append({
            "target": str(target),
            "installed_count": len(installed),
            "skills": installed,
        })
    return {
        "mode": "apply",
        "ok": True,
        "source": str(source_dir),
        "selected_skills": list(skills),
        "targets": results,
    }


def _check(source_dir: pathlib.Path, targets: list[pathlib.Path], skills: tuple[str, ...]) -> dict[str, Any]:
    source_hashes: dict[str, str] = {}
    source_errors: dict[str, list[str]] = {}
    for name in skills:
        sf = source_dir / name / "SKILL.md"
        errs = _validate_skill_file(sf, name)
        if errs:
            source_errors[name] = errs
        elif sf.is_file():
            source_hashes[name] = _sha256_bytes(sf.read_bytes())

    all_ok = not source_errors
    target_reports: list[dict[str, Any]] = []
    for target in targets:
        skill_reports: dict[str, Any] = {}
        target_ok = target.is_dir()
        for name in skills:
            expected = source_hashes.get(name)
            errs = _validate_skill_file(target / name / "SKILL.md", name, expected_sha=expected)
            if errs:
                target_ok = False
                all_ok = False
            skill_reports[name] = {"ok": not errs, "errors": errs}
        target_reports.append({
            "target": str(target),
            "exists": target.is_dir(),
            "ok": target_ok,
            "skills": skill_reports,
        })
        if not target_ok:
            all_ok = False
    return {
        "mode": "check",
        "all_ok": all_ok,
        "source": str(source_dir),
        "source_errors": source_errors,
        "selected_skills": list(skills),
        "targets": target_reports,
    }


def _uninstall(targets: list[pathlib.Path]) -> dict[str, Any]:
    reports: list[dict[str, Any]] = []
    for target in targets:
        manifest = _load_manifest(target)
        removed: list[str] = []
        skipped: list[str] = []
        for name in sorted(manifest.get("skills", {})):
            sdir = target / name
            if sdir.is_dir() and not sdir.is_symlink():
                shutil.rmtree(sdir)
                removed.append(name)
            else:
                skipped.append(name)
        mf = target / MANIFEST_NAME
        if mf.is_file():
            mf.unlink()
        reports.append({"target": str(target), "removed": removed, "skipped": skipped})
    return {"mode": "uninstall", "ok": True, "targets": reports}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Install, check, or uninstall modular engineering skills.")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Install or update selected skills.")
    mode.add_argument("--check", action="store_true", help="Read-only validation and SHA-256 parity check.")
    mode.add_argument("--uninstall", action="store_true", help="Remove only skills recorded in manifest.")
    p.add_argument("--source", help="Directory containing <skill>/SKILL.md folders.")
    p.add_argument("--role", default="all", choices=sorted(ROLE_PRESETS), help="Role preset subset to install/check.")
    p.add_argument("--target", action="append", default=[], help="Explicit skills target dir (repeatable).")
    p.add_argument("--bot-home", action="append", default=[], help="Agent home dir; syncs skills/ and distinct .agents/skills/.")
    p.add_argument("--home", help="Override home directory (useful for isolated tests).")
    p.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    home = pathlib.Path(args.home).expanduser() if args.home else pathlib.Path.home()
    source_dir = pathlib.Path(args.source).expanduser() if args.source else _default_source_dir()
    skills = ROLE_PRESETS[args.role]
    targets = _discover_targets(home, args.target, args.bot_home)

    if args.apply:
        report = _apply(source_dir, targets, skills)
        rc = 0 if report["ok"] else 1
    elif args.check:
        report = _check(source_dir, targets, skills)
        rc = 0 if report["all_ok"] else 1
    else:
        report = _uninstall(targets)
        rc = 0

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "OK" if rc == 0 else "FAIL"
        print(f"install_dev_skills ({report['mode']}): {status} | targets={len(targets)} | role={args.role}")
        for t in report.get("targets", []):
            if report["mode"] == "check":
                bad = [k for k, v in t["skills"].items() if not v["ok"]]
                print(f"  {t['target']}: {'ok' if t['ok'] else 'FAIL bad=' + ','.join(bad)}")
            elif report["mode"] == "apply":
                print(f"  {t['target']}: installed {t['installed_count']} skills")
            else:
                print(f"  {t['target']}: removed {len(t['removed'])} skills")
        if report.get("source_errors"):
            print(f"  source_errors: {report['source_errors']}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
