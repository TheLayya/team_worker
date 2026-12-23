"""Regression tests for the four-root visual Skill synchronization doctor."""
from __future__ import annotations

import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("check_visual_skill_sync", ROOT / "scripts" / "check_visual_skill_sync.py")
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def make_tree(root: Path) -> None:
    for rel in MODULE.FILES:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"{rel}\n".encode())


def test_four_roots_match(tmp_path):
    source = tmp_path / "source"
    make_tree(source)
    for rel, headings in MODULE.DOCUMENT_HEADINGS.items():
        path = source / rel
        path.write_text("\n".join(f"## {heading}" for heading in headings) + "\n", encoding="utf-8")
    roots = [tmp_path / f"root-{index}" for index in range(4)]
    for root in roots:
        make_tree(root)
        for rel, headings in MODULE.DOCUMENT_HEADINGS.items():
            (root / rel).write_text("\n".join(f"## {heading}" for heading in headings) + "\n", encoding="utf-8")
    result = MODULE.check(source, roots)
    assert result["status"] == "PASS"
    assert result["errors"] == []


def test_drift_is_reported(tmp_path):
    source = tmp_path / "source"
    make_tree(source)
    roots = [tmp_path / f"root-{index}" for index in range(4)]
    for root in roots:
        make_tree(root)
    (roots[2] / "run.cmd").write_text("stale\n", encoding="utf-8")
    result = MODULE.check(source, roots)
    assert result["status"] == "FAIL"
    assert any("hash mismatch run.cmd" in error for error in result["errors"])


def test_document_encoding_and_headings_are_checked(tmp_path):
    source = tmp_path / "source"
    make_tree(source)
    for rel, headings in MODULE.DOCUMENT_HEADINGS.items():
        path = source / rel
        path.write_text("## ?????\n", encoding="utf-8")
    roots = [tmp_path / f"root-{index}" for index in range(4)]
    for root in roots:
        make_tree(root)
        for rel in MODULE.DOCUMENT_HEADINGS:
            (root / rel).write_text("## ?????\n", encoding="utf-8")
    result = MODULE.check(source, roots)
    assert result["status"] == "FAIL"
    assert any("repeated question-mark mojibake" in error for error in result["errors"])


def test_document_bom_and_invalid_utf8_are_rejected(tmp_path):
    source = tmp_path / "source"
    make_tree(source)
    for rel, headings in MODULE.DOCUMENT_HEADINGS.items():
        path = source / rel
        path.write_bytes(b"\xef\xbb\xbf" + "\n".join(f"## {heading}" for heading in headings).encode("utf-8"))
    roots = [tmp_path / f"root-{index}" for index in range(4)]
    for root in roots:
        make_tree(root)
    (roots[0] / "templates" / "dispatch-brief.md").write_bytes(b"\xff\xfe\xfd")
    result = MODULE.check(source, roots)
    assert result["status"] == "FAIL"
    assert any("BOM" in error for error in result["errors"])
    assert any("invalid UTF-8" in error for error in result["errors"])


def test_document_heading_is_required(tmp_path):
    source = tmp_path / "source"
    make_tree(source)
    for rel, headings in MODULE.DOCUMENT_HEADINGS.items():
        (source / rel).write_text("\n".join(f"## {heading}" for heading in headings) + "\n", encoding="utf-8")
    (source / "templates" / "ui-visual-signoff.md").write_text("# only title\n", encoding="utf-8")
    roots = [tmp_path / f"root-{index}" for index in range(4)]
    for root in roots:
        make_tree(root)
        for rel, headings in MODULE.DOCUMENT_HEADINGS.items():
            (root / rel).write_bytes((source / rel).read_bytes())
    result = MODULE.check(source, roots)
    assert result["status"] == "FAIL"
    assert any("missing readable Markdown heading" in error for error in result["errors"])
