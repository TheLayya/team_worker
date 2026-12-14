"""Replay customer signoff records through the offline CLI."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "customer_signoff.py"


@pytest.fixture
def record(tmp_path):
    path = tmp_path / "receipt archive" / "signoff.json"
    path.parent.mkdir()
    (path.parent / "original reply.txt").write_text("我确认签收本次交付", encoding="utf-8")
    return path, {
        "delivery_version": "v1.2.3",
        "scope": "客户门户",
        "customer": "测试客户",
        "receipt_ref": "original reply.txt",
        "confirmed_at": "2026-12-07T09:30:00+08:00",
        "confirmation_text": "我确认签收本次交付。",
    }


def invoke(*args):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-B", str(SCRIPT), *args],
        cwd=SCRIPT.parent, capture_output=True, encoding="utf-8", timeout=10,
    )


def cli(*args):
    result = invoke(*args)
    assert not result.stderr and len(result.stdout.splitlines()) == 1
    return result.returncode, json.loads(result.stdout)


@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_help_explains_record_instead_of_opening_flag(flag):
    result = invoke(flag)
    assert result.returncode == 0 and not result.stderr
    assert "run signoff" in result.stdout and "record.json" in result.stdout
    assert "receipt_ref" in result.stdout and "confirmation_text" in result.stdout


def check(record):
    path, data = record
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return cli(str(path))


@pytest.mark.parametrize("receipt_ref", [
    "original reply.txt", "https://example.invalid/receipts/42", "orca:message:msg-42",
])
def test_replay_reports_structure_only(record, receipt_ref):
    path, data = record
    data["receipt_ref"] = receipt_ref
    expected = (0, {"signed": True, "controller_review_required": True})
    assert check(record) == expected
    assert cli(str(path)) == expected


@pytest.mark.parametrize("field", [
    "delivery_version", "scope", "customer", "receipt_ref", "confirmed_at", "confirmation_text",
])
def test_each_required_field_must_be_nonblank_string(record, field):
    _, data = record
    data.pop(field)
    for invalid in (None, " \t", 123, ["value"]):
        if invalid is not None:
            data[field] = invalid
        code, result = check(record)
        assert code == 1 and result["signed"] is False and field in result["error"]


@pytest.mark.parametrize(("field", "value"), [
    ("confirmed_at", "2026-12-07"),
    ("confirmed_at", "2026-02-30T09:30:00Z"),
    ("confirmed_at", "2026-12-07X09:30:00Z"),
    ("receipt_ref", "missing.txt"),
    ("receipt_ref", "."),
    ("receipt_ref", "https://"),
    ("receipt_ref", "https://example.invalid:abc/a"),
    ("receipt_ref", "https://exa mple.invalid/a"),
    ("receipt_ref", r"\\example.invalid\share\evidence.txt"),
    ("receipt_ref", "orca:message:"),
    ("receipt_ref", "orca:message:msg has spaces"),
    ("confirmation_text", "team done"),
    ("confirmation_text", "release ready"),
    ("confirmation_text", "exit 0"),
    ("confirmation_text", "please confirm acceptance"),
    ("confirmation_text", "I confirm acceptance only after QA"),
    ("confirmation_text", "我不确认签收本次交付。"),
    ("confirmation_text", "待客户确认签收"),
    ("confirmation_text", "已收到"),
])
def test_malformed_receipt_and_nonacceptance_fail(record, field, value):
    record[1][field] = value
    code, result = check(record)
    assert code == 1 and result["signed"] is False and field in result["error"]


def test_english_acceptance_and_utc_timestamp(record):
    record[1].update(confirmed_at="2026-12-07T01:30:00Z", confirmation_text="I confirm acceptance.")
    assert check(record)[0] == 0


def test_bad_input_and_usage_exit_one(record):
    path, _ = record
    for args in ((), (str(path),), (str(path), "extra"), ("--help", "extra"), ("--bad-option",)):
        code, result = cli(*args)
        assert code == 1 and result["signed"] is False and result["error"]
    for text in ("not JSON", "[]", '{"scope":"first","scope":"second"}'):
        path.write_text(text, encoding="utf-8")
        code, result = cli(str(path))
        assert code != 0 and result["signed"] is False
    assert "duplicate" in result["error"]
