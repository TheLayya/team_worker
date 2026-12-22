"""Regression tests for the real-browser visual evidence gate."""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ui_visual_gate.py"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def png_bytes(width: int, height: int) -> bytes:
    raw = b"".join(b"\x00" + b"\xff\xff\xff\xff" * width for _ in range(height))
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def git_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "qa@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Visual QA"], check=True)
    (repo / "README").write_text("visual gate", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "README"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "baseline"], check=True, capture_output=True)
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    return repo, head


def base_manifest(tmp_path: Path) -> Path:
    repo, head = git_repo(tmp_path)
    (tmp_path / "entry.js").write_text("console.log('entry')", encoding="utf-8")
    rows = []
    for width, height in ((1440, 900), (1280, 720), (390, 844)):
        for state in ("empty", "seeded", "loading", "error"):
            shot = tmp_path / f"home-{width}-{state}.png"
            shot.write_bytes(png_bytes(width, height))
            shot_hash = digest(shot)
            key = f"home|{width}x{height}|{state}"
            rows.append({
                "commit": head,
                "entryAssetHash": digest(tmp_path / "entry.js"),
                "screenshot": shot.name,
                "screenshotMime": "image/png",
                "screenshotHash": shot_hash,
                "viewport": {"width": width, "height": height},
                "ua": "Chromium test",
                "dataState": state,
                "capturedAt": "2026-12-23T10:00:00+08:00",
                "routeClicks": ["首页", "/home"],
                "typedUrl": False,
                "review": {
                    "reviewers": [
                        {"name": "qa-a", "openedAt": "2026-12-23T10:01:00+08:00", "screenshotHash": shot_hash, "rowKey": key, "opened": True, "blind": True, "decision": "PASS"},
                        {"name": "qa-b", "openedAt": "2026-12-23T10:02:00+08:00", "screenshotHash": shot_hash, "rowKey": key, "opened": True, "blind": True, "decision": "PASS"},
                    ],
                    "opened": True, "blind": True, "decision": "PASS",
                },
                "machine": {
                    "scrollWidth": False,
                    "consoleErrors": [], "pageErrors": [], "unhandledRejections": [], "sameOriginApiErrors": [],
                    "visibleText": ["首页", "今天要处理的事"], "visibleBlacklistedText": [],
                    "brokenImages": [], "stretchedImages": [], "contrastViolations": [],
                    "tokenSource": {"consistent": True}, "headingHierarchy": {"valid": True, "h1Count": 1},
                    "keyEntrypoints": [{"visible": True, "covered": False}],
                },
            })
    manifest = tmp_path / "visual-manifest.json"
    manifest.write_text(json.dumps({
        "projectRoot": str(repo), "commit": head, "submittedBy": "frontend-a",
        "entryAsset": "entry.js", "entryAssetHash": digest(tmp_path / "entry.js"),
        "changedPages": ["home"], "routeManifest": [{"page": "home", "route": "/home", "navLabel": "首页"}],
        "pages": [{"page": "home", "route": "/home", "evidence": rows}],
        "nextMigrationValidation": {"page": "customers", "method": "repeat visible navigation and all states"},
    }, ensure_ascii=False), encoding="utf-8")
    return manifest


def invoke(path: Path):
    return subprocess.run([sys.executable, "-X", "utf8", "-B", str(SCRIPT), str(path)], capture_output=True, text=True, timeout=10)


def result(path: Path):
    run = invoke(path)
    assert not run.stderr
    return run.returncode, json.loads(run.stdout)


def test_valid_manifest_passes(tmp_path):
    code, payload = result(base_manifest(tmp_path))
    assert code == 0 and payload["status"] == "PASS" and payload["evidence"] == 12


def test_asset_hash_mismatch_is_blocked(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8")); data["entryAssetHash"] = "0" * 64
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and "entryAssetHash mismatch" in payload["error"]


def test_head_mismatch_is_blocked(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8")); data["commit"] = "0" * 40
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and "git HEAD" in payload["error"]


def test_blacklist_leak_is_rescanned_and_fails(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8")); data["pages"][0]["evidence"][0]["machine"]["visibleText"] = ["/api/runtime"]
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 1 and payload["status"] == "FAIL" and any("visibleText blacklist" in item for item in payload["machineFailures"])


def test_wrong_png_dimensions_are_blocked(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8")); row = data["pages"][0]["evidence"][0]
    shot = path.parent / row["screenshot"]; shot.write_bytes(png_bytes(1, 1)); row["screenshotHash"] = digest(shot)
    for reviewer in row["review"]["reviewers"]: reviewer["screenshotHash"] = row["screenshotHash"]
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and "dimensions" in payload["error"]


def test_machine_failure_is_fail(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8")); data["pages"][0]["evidence"][0]["machine"]["scrollWidth"] = True
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 1 and payload["status"] == "FAIL" and payload["machineFailures"]


@pytest.mark.parametrize("field", ["review", "routeClicks", "nextMigrationValidation"])
def test_missing_human_or_route_evidence_is_blocked(tmp_path, field):
    path = base_manifest(tmp_path); data = json.loads(path.read_text(encoding="utf-8"))
    if field == "nextMigrationValidation": data.pop(field)
    else: data["pages"][0]["evidence"][0].pop(field)
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED"
