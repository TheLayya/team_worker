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
    for width, height in ((3840, 2160), (2560, 1440), (1440, 900), (1280, 720), (390, 844)):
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
                    "viewportWidth": width,
                    "containerRect": {"left": width * 0.1, "right": width * 0.9, "width": width * 0.8},
                    "sideGutters": {"left": width * 0.1, "right": width * 0.1},
                    "utilizationRatio": 0.8,
                    "pageType": "workspace",
                },
            })
    role_lens = [
        {"role": "end_user", "applicable": True, "situation": "处理当前业务事项", "task": "找到入口并完成任务", "judgment": "判断当前状态和下一步", "success": "任务完成且结果看得懂", "nextAction": "继续处理下一项", "keyAction": "完成任务", "evidenceRoute": ["/home"], "viewportDataStates": [{"viewport": "1440x900", "dataState": "seeded"}], "uncovered": "none"},
        {"role": "manager", "applicable": True, "situation": "处理团队业务", "task": "筛选异常并批量处置", "judgment": "判断优先级和权限边界", "success": "批量处理结果可核对", "nextAction": "转交或复核异常", "keyAction": "批量处理", "evidenceRoute": ["/home"], "viewportDataStates": [{"viewport": "1440x900", "dataState": "seeded"}], "uncovered": "none"},
        {"role": "owner", "applicable": False, "notApplicableReason": "当前页面没有经营判断需求", "roleEvidence": "不适用", "evidenceRoute": [], "viewportDataStates": [{"viewport": "1440x900", "dataState": "empty"}], "uncovered": "当前页面没有经营判断需求"},
    ]
    manifest = tmp_path / "visual-manifest.json"
    manifest.write_text(json.dumps({
        "projectRoot": str(repo), "commit": head, "submittedBy": "frontend-a",
        "entryAsset": "entry.js", "entryAssetHash": digest(tmp_path / "entry.js"),
        "changedPages": ["home"], "routeManifest": [{"page": "home", "route": "/home", "navLabel": "首页"}],
        "pages": [{"page": "home", "route": "/home", "roleLens": role_lens, "evidence": rows}],
        "nextMigrationValidation": {"page": "customers", "method": "record role evidence before UI design", "roleEvidence": [
            {"role": "end_user", "task": "完成客户查询", "judgment": "判断是否需要下一步", "evidenceRoute": "/customers", "uncovered": "待验证"},
            {"role": "manager", "task": "筛选客户异常", "judgment": "判断是否需要批量处置", "evidenceRoute": "/customers", "uncovered": "待验证"},
            {"role": "owner", "task": "查看经营结果", "judgment": "判断风险趋势", "evidenceRoute": "/customers", "uncovered": "待验证"},
        ]},
    }, ensure_ascii=False), encoding="utf-8")
    return manifest


def invoke(path: Path):
    return subprocess.run([sys.executable, "-X", "utf8", "-B", str(SCRIPT), str(path)], capture_output=True, text=True, timeout=30)


def result(path: Path):
    run = invoke(path)
    assert not run.stderr
    return run.returncode, json.loads(run.stdout)


def test_valid_manifest_passes(tmp_path):
    code, payload = result(base_manifest(tmp_path))
    assert code == 0 and payload["status"] == "PASS" and payload["evidence"] == 20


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


def test_role_lens_requires_all_roles_and_complete_fields(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["pages"][0]["roleLens"] = data["pages"][0]["roleLens"][:2]
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and "roleLens" in payload["error"]


def test_role_lens_jargon_and_unreachable_route_are_blocked(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["pages"][0]["roleLens"][0]["evidenceRoute"] = ["/wrong"]
    data["pages"][0]["roleLens"][0]["task"] = "查看 /api/orders"
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and "evidenceRoute" in payload["error"]


def test_applicable_false_requires_reason_or_role_evidence(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["pages"][0]["roleLens"][2].pop("notApplicableReason")
    data["pages"][0]["roleLens"][2].pop("roleEvidence")
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and "applicable=false" in payload["error"]


@pytest.mark.parametrize("field", ["situation", "task", "judgment", "success", "nextAction", "keyAction", "uncovered", "evidenceRoute", "viewportDataStates"])
def test_applicable_role_requires_each_schema_field(tmp_path, field):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["pages"][0]["roleLens"][0].pop(field)
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and field in payload["error"]


def test_next_page_migration_requires_role_task_evidence(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["nextMigrationValidation"].pop("roleEvidence")
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and "evidence before UI" in payload["error"]


@pytest.mark.parametrize("value", [None, "false", "0", True])
def test_typed_url_is_fail_closed(tmp_path, value):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["pages"][0]["evidence"][0]["typedUrl"] = value
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and "typedUrl" in payload["error"]


def test_container_rect_right_must_close_geometry(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["pages"][0]["evidence"][0]["machine"]["containerRect"]["right"] += 8
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and "left + width" in payload["error"]


def test_form_detail_requires_rule_and_rationale(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    machine = data["pages"][0]["evidence"][0]["machine"]
    machine["pageType"] = "form_detail"
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED" and "containerRule" in payload["error"]
    machine["containerRule"] = "clamp(40rem, 62vw, 72rem)"
    machine["widthRationale"] = "保持表单可读并利用桌面宽度"
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 0 and payload["status"] == "PASS"


def test_4k_workspace_container_too_narrow_fails(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    row = next(item for item in data["pages"][0]["evidence"] if item["viewport"]["width"] == 3840)
    row["machine"]["containerRect"] = {"left": 1200, "right": 2640, "width": 1440}
    row["machine"]["sideGutters"] = {"left": 1200, "right": 1200}
    row["machine"]["utilizationRatio"] = 1440 / 3840
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 1 and any("workspace container too narrow" in item for item in payload["machineFailures"])


def test_4k_reading_column_too_wide_fails(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    row = next(item for item in data["pages"][0]["evidence"] if item["viewport"]["width"] == 3840)
    row["machine"]["pageType"] = "reading"
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 1 and any("reading column too wide" in item for item in payload["machineFailures"])


def test_mobile_overflow_fails(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    row = next(item for item in data["pages"][0]["evidence"] if item["viewport"]["width"] == 390)
    row["machine"]["scrollWidth"] = True
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 1 and any("scrollWidth overflow" in item for item in payload["machineFailures"])


def test_dense_table_requires_wide_workspace_evidence(tmp_path):
    path = base_manifest(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    row = next(item for item in data["pages"][0]["evidence"] if item["viewport"]["width"] == 2560)
    row["machine"]["pageType"] = "workspace"
    row["machine"]["containerRect"] = {"left": 100, "right": 2460, "width": 2360}
    row["machine"]["sideGutters"] = {"left": 100, "right": 100}
    row["machine"]["utilizationRatio"] = 2360 / 2560
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 0 and payload["status"] == "PASS"


@pytest.mark.parametrize("field", ["review", "routeClicks", "nextMigrationValidation"])
def test_missing_human_or_route_evidence_is_blocked(tmp_path, field):
    path = base_manifest(tmp_path); data = json.loads(path.read_text(encoding="utf-8"))
    if field == "nextMigrationValidation": data.pop(field)
    else: data["pages"][0]["evidence"][0].pop(field)
    path.write_text(json.dumps(data), encoding="utf-8")
    code, payload = result(path)
    assert code == 2 and payload["status"] == "BLOCKED"
