#!/usr/bin/env python3
"""Check that the visual Skill is identical at every real loading root."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import re
from pathlib import Path

FILES = (
    "SKILL.md",
    "scripts/ui_visual_gate.py",
    "skills/frontend-ui-craft/SKILL.md",
    "templates/dispatch-brief.md",
    "templates/ui-visual-signoff.md",
    "run",
    "run.cmd",
)

DOCUMENT_HEADINGS = {
    "SKILL.md": ("视觉交付硬门禁", "视觉任务的角色核对"),
    "skills/frontend-ui-craft/SKILL.md": ("1.1 三种角色心智先行", "0.3 宽屏容器与页面类型"),
    "templates/dispatch-brief.md": ("角色与任务证据",),
    "templates/ui-visual-signoff.md": ("Role lens / 角色核对",),
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def document_errors(path: Path, rel: str) -> list[str]:
    raw = path.read_bytes()
    errors: list[str] = []
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append(f"{rel}: UTF-8 BOM is not allowed")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [f"{rel}: invalid UTF-8: {exc}"]
    if "\ufffd" in text:
        errors.append(f"{rel}: contains U+FFFD")
    if re.search(r"\?{4,}", text):
        errors.append(f"{rel}: contains repeated question-mark mojibake")
    headings = {line.lstrip("#").strip() for line in text.splitlines() if line.startswith("#")}
    for heading in DOCUMENT_HEADINGS.get(rel, ()):
        if heading not in headings:
            errors.append(f"{rel}: missing readable Markdown heading {heading}")
    return errors


def default_roots() -> list[Path]:
    home = Path.home()
    return [
        home / ".orca" / "bots" / "bot" / "skills" / "production-project",
        home / ".orca" / "bots" / "bot" / ".agents" / "skills" / "production-project",
        home / ".orca" / "bots" / "bot" / ".claude" / "skills" / "production-project",
        home / ".agents" / "skills" / "production-project",
    ]


def check(source: Path, roots: list[Path]) -> dict:
    source = source.resolve()
    expected: dict[str, str] = {}
    errors: list[str] = []
    for rel in FILES:
        path = source / rel
        if not path.is_file():
            errors.append(f"source missing: {rel}")
        else:
            if rel in DOCUMENT_HEADINGS:
                errors.extend(document_errors(path, rel))
            expected[rel] = digest(path)
    results: dict[str, dict[str, str]] = {}
    for root in roots:
        root = root.resolve()
        key = str(root)
        results[key] = {}
        for rel in FILES:
            path = root / rel
            if not path.is_file():
                results[key][rel] = "MISSING"
                errors.append(f"{root}: missing {rel}")
                continue
            if rel in DOCUMENT_HEADINGS:
                errors.extend(f"{root}: {error}" for error in document_errors(path, rel))
            actual = digest(path)
            results[key][rel] = actual
            if rel in expected and actual != expected[rel]:
                errors.append(f"{root}: hash mismatch {rel}")
    return {
        "status": "PASS" if not errors else "FAIL",
        "source": str(source),
        "roots": [str(root.resolve()) for root in roots],
        "files": FILES,
        "hashes": {"source": expected, "roots": results},
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--root", action="append", dest="roots", help="loading root, repeat four times")
    args = parser.parse_args(argv)
    roots = [Path(item) for item in args.roots] if args.roots else default_roots()
    if len(roots) != 4:
        print(json.dumps({"status": "BLOCKED", "error": "exactly four loading roots are required"}, ensure_ascii=False))
        return 2
    result = check(Path(args.source), roots)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
