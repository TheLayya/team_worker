from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "team_review.py"


def run_cli(*args: str):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-B", str(SCRIPT), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10,
    )


def valid_record(**overrides):
    record = {
        "month": date.today().strftime("%Y-%m"),
        "engineer": "EngineerA",
        "role": "backend",
        "reviewer": "Ming",
        "tasks": [{"id": "task-1", "evidence": ["ev-101"], "outcome": "shipped API", "unverified": "可选"}],
        "self_review": {"shipped": "API", "failed": "一次回滚", "lesson": "补回归测试"},
        "competencies": [
            {"name": "API design", "status": "proven", "evidence": ["ev-102"]},
            {"name": "observability", "status": "gap", "reason": "缺少告警演练"},
        ],
        "actions": [{"id": "act-1", "owner": "EngineerA", "due": "2099-12-31", "measure": "完成一次演练并附 ev-103"}],
    }
    record.update(overrides)
    return record


def weekly_record(**overrides):
    record = valid_record(period="week", week=date.today().strftime("%G-W%V"))
    del record["month"]
    record.update(overrides)
    return record


def write_json(path: Path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def test_valid_record_passes_but_does_not_claim_permanent_competence(tmp_path):
    source = tmp_path / "review.json"
    write_json(source, valid_record())
    result = run_cli("--input", str(source), "--json")
    payload = json.loads(result.stdout)
    assert result.returncode == 0
    assert payload["pass"] is True
    assert payload["period"] == "month"
    assert payload["period_value"] == date.today().strftime("%Y-%m")
    assert payload["coverage"]["evidence_refs"] == 2
    assert payload["gaps"] == ["observability"]
    assert "不表示能力已被证明" in " ".join(payload["warnings"])


@pytest.mark.parametrize(
    ("field", "replacement", "needle"),
    [
        ("month", "2026-13", "month"),
        ("reviewer", "EngineerA", "reviewer"),
        ("tasks", [], "tasks"),
        ("self_review", {}, "self_review"),
        ("competencies", [{"name": "API design", "status": "proven", "evidence": ["ev-1"]}], "gap"),
        ("actions", [], "actions"),
    ],
)
def test_required_structure_and_review_guardrails_fail(tmp_path, field, replacement, needle):
    source = tmp_path / "review.json"
    record = valid_record(**{field: replacement})
    write_json(source, record)
    result = run_cli("--input", str(source), "--json")
    payload = json.loads(result.stdout)
    assert result.returncode == 1
    assert payload["pass"] is False
    assert any(needle in error for error in payload["errors"])


# Explicit negative marker for self_check Q2: malformed reviews must fail closed.
def test_invalid_review_has_negative_exit_marker(tmp_path):
    source = tmp_path / "invalid-review.json"
    write_json(source, valid_record(month="2026-13"))
    result = run_cli("--input", str(source), "--json")
    assert result.returncode != 0
    assert json.loads(result.stdout)["pass"] is False


@pytest.mark.parametrize("evidence", [[], ["run-1"], ["ev-x"], "ev-1"])
def test_evidence_must_be_ev_digits(tmp_path, evidence):
    source = tmp_path / "review.json"
    record = valid_record(tasks=[{"id": "task-1", "evidence": evidence, "outcome": "done"}])
    write_json(source, record)
    result = run_cli("--input", str(source), "--json")
    payload = json.loads(result.stdout)
    expected = evidence == ["ev-1"] or evidence == "ev-1"
    assert (result.returncode == 0) is expected
    if not expected:
        assert any("证据 ID" in error or "至少提供一个" in error for error in payload["errors"])


@pytest.mark.parametrize("week", ["2026-W05", "2020-W53"])
def test_iso_week_record_passes(tmp_path, week):
    source = tmp_path / "week.json"
    write_json(source, weekly_record(week=week))
    result = run_cli("--input", str(source), "--json")
    payload = json.loads(result.stdout)
    assert result.returncode == 0
    assert (payload["period"], payload["period_value"]) == ("week", week)
    assert payload["actions"][0]["due"] == "2099-12-31"


@pytest.mark.parametrize(
    ("fields", "needle"),
    [
        ({"period": "week", "month": "2026-01"}, "week"),
        ({"period": "month", "week": "2026-W05"}, "month"),
        ({"week": "2026-W05"}, "month"),
        ({"period": "year"}, "period"),
        ({"period": "week", "week": "2026-W5"}, "week"),
        ({"period": "week", "week": "2026-W00"}, "week"),
        ({"period": "week", "week": "2021-W53"}, "week"),
        ({"period": "week", "week": "2026-W54"}, "week"),
        ({"period": "week", "week": "2026-01-26"}, "week"),
    ],
)
def test_invalid_or_missing_period_fields_fail(tmp_path, fields, needle):
    source = tmp_path / "review.json"
    record = valid_record()
    del record["month"]
    write_json(source, record | fields)
    result = run_cli("--input", str(source), "--json")
    assert result.returncode == 1
    assert any(error.startswith(needle + ":") for error in json.loads(result.stdout)["errors"])


def test_weekly_action_still_requires_a_date(tmp_path):
    source = tmp_path / "review.json"
    record = weekly_record()
    record["actions"][0]["due"] = record["week"]
    write_json(source, record)
    result = run_cli("--input", str(source), "--json")
    assert result.returncode == 1
    assert any("actions[0].due" in error for error in json.loads(result.stdout)["errors"])


def test_template_is_explicitly_not_a_valid_review(tmp_path):
    template = run_cli("--template")
    assert template.returncode == 0
    record = json.loads(template.stdout)
    assert record["period"] == "week" and "week" in record and "month" not in record
    record_path = tmp_path / "template.json"
    record_path.write_text(template.stdout, encoding="utf-8")
    checked = run_cli("--input", str(record_path), "--json")
    assert checked.returncode == 1
    assert json.loads(checked.stdout)["pass"] is False


@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_help_describes_all_entrypoints(flag):
    result = run_cli(flag)
    assert result.returncode == 0
    assert "--input" in result.stdout and "--dir" in result.stdout and "--template" in result.stdout


def test_directory_summary_defaults_to_week_and_separates_histories(tmp_path):
    today = date.today()
    current_week = today.strftime("%G-W%V")
    previous_week = (today - timedelta(weeks=1)).strftime("%G-W%V")
    next_week = (today + timedelta(weeks=1)).strftime("%G-W%V")
    current = weekly_record(actions=[
        {"id": action, "owner": "EngineerA", "due": "2000-01-01", "measure": "演练"}
        for action in ("open", "done", "done-next")
    ], completed_actions=["done"])
    write_json(tmp_path / "previous.json", weekly_record(week=previous_week))
    write_json(tmp_path / "current.json", current)
    write_json(tmp_path / "next.json", weekly_record(week=next_week, completed_actions=["done-next"]))
    write_json(tmp_path / "legacy.json", valid_record(engineer="EngineerB"))
    write_json(tmp_path / "month.json", valid_record(period="month", completed_actions=["open"]))

    result = run_cli("--dir", str(tmp_path), "--summary", "--json")
    payload = json.loads(result.stdout)
    assert result.returncode == 0
    assert (payload["period"], payload["period_value"]) == ("week", current_week)
    assert payload["coverage"]["records"] == 3
    assert list(payload["people"]) == ["EngineerA"] and payload["unreviewed_engineers"] == []
    assert payload["repeated_gaps"] == [
        {"engineer": "EngineerA", "name": "observability", "previous_week": previous_week, "target_week": current_week}
    ]
    assert [item["id"] for item in payload["overdue_actions"]] == ["open"]
    assert payload["confidence_note"] == "单周/单次证据不代表长期胜任"

    result = run_cli("--dir", str(tmp_path), "--summary", "--period", "month", "--json")
    monthly = json.loads(result.stdout)
    assert result.returncode == 0
    assert monthly["period"] == "month" and monthly["period_value"] == monthly["month"]
    assert monthly["coverage"]["records"] == 2 and list(monthly["people"]) == ["EngineerA", "EngineerB"]
    assert monthly["repeated_gaps"] == monthly["overdue_actions"] == []


def test_week_summary_rejects_bad_week_instead_of_falling_back_to_month(tmp_path):
    write_json(tmp_path / "legacy.json", valid_record())
    args = ("--dir", str(tmp_path), "--summary", "--json")
    result = run_cli(*args)
    weekly = json.loads(result.stdout)
    assert result.returncode == 0
    assert weekly["period"] == "week" and weekly["coverage"]["records"] == 0
    assert weekly["people"] == {} and weekly["unreviewed_engineers"] == []
    write_json(tmp_path / "bad.json", weekly_record(week="2021-W53"))
    result = run_cli(*args)
    assert result.returncode == 1
    assert any("bad.json: week:" in error for error in json.loads(result.stdout)["errors"])
    assert run_cli(*args, "--period", "month").returncode == 0
    assert run_cli(*args, "--period", "year").returncode == 2


@pytest.mark.parametrize("period", ["week", "month"])
def test_duplicate_engineer_period_is_reported_without_overwriting(tmp_path, period):
    record = weekly_record() if period == "week" else valid_record()
    write_json(tmp_path / "a.json", record)
    write_json(tmp_path / "b.json", record | {"period": period, "engineer": " EngineerA "})
    result = run_cli("--dir", str(tmp_path), "--summary", "--period", period, "--json")
    payload = json.loads(result.stdout)
    assert result.returncode == 1 and not payload["pass"]
    assert any(all(key in error for key in ("重复", "a.json", "b.json", record[period])) for error in payload["errors"])
    assert payload["people"]["EngineerA"]["records"] == 1


def test_directory_summary_reports_people_gaps_due_actions_and_learning_theme(tmp_path):
    directory = tmp_path / "reviews"
    directory.mkdir()
    current = valid_record(actions=[{"id": "act-1", "owner": "EngineerA", "due": "2000-01-01", "measure": "演练"}])
    other = valid_record(
        engineer="EngineerB",
        reviewer="Reviewer",
        competencies=[
            {"name": "testing", "status": "unassessed", "reason": "本月没有任务"},
            {"name": "delivery", "status": "gap", "reason": "缺少可观察结果"},
        ],
        actions=[{"id": "act-2", "owner": "EngineerB", "due": "2099-01-01", "measure": "补一次任务"}],
    )
    old = valid_record(month="2020-01", engineer="EngineerC", reviewer="Reviewer")
    write_json(directory / "lin.json", current)
    write_json(directory / "mei.json", other)
    write_json(directory / "old.json", old)
    result = run_cli("--dir", str(directory), "--summary", "--period", "month", "--json")
    payload = json.loads(result.stdout)
    assert result.returncode == 0
    assert payload["people"]["EngineerA"]["gap"] == ["observability"]
    assert payload["people"]["EngineerB"]["unassessed"] == ["testing"]
    assert payload["unreviewed_engineers"] == ["EngineerC"]
    assert payload["due_actions"][0]["id"] == "act-1"
    assert payload["next_learning_themes"] == ["delivery", "observability", "testing"]


def test_history_summary_reports_repeated_gap_and_overdue_action(tmp_path):
    directory = tmp_path / "reviews"
    directory.mkdir()
    current_month = date.today().strftime("%Y-%m")
    year, number = (int(part) for part in current_month.split("-"))
    previous_month = f"{year - 1:04d}-12" if number == 1 else f"{year:04d}-{number - 1:02d}"
    previous = valid_record(month=previous_month, actions=[{"id": "act-old", "owner": "EngineerA", "due": "2000-01-01", "measure": "练习"}])
    current = valid_record(month=current_month, actions=[{"id": "act-current", "owner": "EngineerA", "due": "2000-01-01", "measure": "练习"}])
    write_json(directory / "previous.json", previous)
    write_json(directory / "current.json", current)
    result = run_cli("--dir", str(directory), "--summary", "--period", "month", "--json")
    payload = json.loads(result.stdout)
    assert result.returncode == 0
    assert payload["repeated_gaps"] == [{"engineer": "EngineerA", "name": "observability", "previous_month": previous_month, "target_month": current_month}]
    assert [item["id"] for item in payload["overdue_actions"]] == ["act-current"]
    assert payload["confidence_note"] == "单周/单次证据不代表长期胜任"


def test_next_record_completed_actions_excludes_prior_overdue(tmp_path):
    directory = tmp_path / "reviews"
    directory.mkdir()
    current_month = date.today().strftime("%Y-%m")
    year, number = (int(part) for part in current_month.split("-"))
    previous_month = f"{year - 1:04d}-12" if number == 1 else f"{year:04d}-{number - 1:02d}"
    previous = valid_record(month=previous_month, actions=[{"id": "act-old", "owner": "EngineerA", "due": "2000-01-01", "measure": "练习"}])
    current = valid_record(month=current_month, completed_actions=["act-old"], actions=[{"id": "act-current", "owner": "EngineerA", "due": "2099-01-01", "measure": "练习"}])
    write_json(directory / "previous.json", previous)
    write_json(directory / "current.json", current)
    payload = json.loads(run_cli("--dir", str(directory), "--summary", "--period", "month", "--json").stdout)
    assert payload["overdue_actions"] == []


def test_history_trend_does_not_report_single_gap_or_future_action(tmp_path):
    directory = tmp_path / "reviews"
    directory.mkdir()
    current = valid_record(month=date.today().strftime("%Y-%m"), actions=[{"id": "act-current", "owner": "EngineerA", "due": "2099-01-01", "measure": "练习"}])
    write_json(directory / "current.json", current)
    payload = json.loads(run_cli("--dir", str(directory), "--summary", "--period", "month", "--json").stdout)
    assert payload["repeated_gaps"] == []
    assert payload["overdue_actions"] == []
    assert payload["confidence_note"]


def test_empty_directory_fails(tmp_path):
    directory = tmp_path / "reviews"
    directory.mkdir()
    result = run_cli("--dir", str(directory), "--summary", "--json")
    payload = json.loads(result.stdout)
    assert result.returncode == 1
    assert payload["pass"] is False
    assert "没有 JSON 记录" in payload["errors"][0]


def test_record_input_does_not_read_or_echo_private_content(tmp_path):
    source = tmp_path / "review.json"
    secret = "TOP-SECRET-PRIVATE-CONTENT"
    record = valid_record(tasks=[{"id": "task-1", "evidence": ["ev-1"], "outcome": secret}])
    write_json(source, record)
    result = run_cli("--input", str(source), "--json")
    assert result.returncode == 0
    assert secret not in result.stdout
    assert "Orca" not in result.stdout
