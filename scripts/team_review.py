#!/usr/bin/env python3
"""Offline weekly capability review gate with monthly compatibility.

The checker validates record shape and evidence-reference syntax only.  It does
not open Orca, inspect private files, or decide whether an engineer is
permanently competent.

Examples:
    python -X utf8 scripts/team_review.py --input review.json --json
    python -X utf8 scripts/team_review.py --dir reviews --summary --json
    python -X utf8 scripts/team_review.py --template
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

PERIODS = ("week", "month")
WEEK_RE = re.compile(r"[0-9]{4}-W[0-9]{2}")
MONTH_RE = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EVIDENCE_RE = re.compile(r"^ev-\d+$")
STATUSES = {"proven", "gap", "unassessed"}
PASS_CAVEAT = "pass 只表示结构与证据引用齐全，不表示能力已被证明。"
CONFIDENCE_NOTE = "单周/单次证据不代表长期胜任"


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def _text(value: Any, field: str, errors: list[str]) -> str | None:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{field}: 必须是非空字符串")
        return None
    return value.strip()


def _evidence(value: Any, field: str, errors: list[str]) -> list[str]:
    values = [value] if isinstance(value, str) else value
    if not isinstance(values, list) or not values:
        errors.append(f"{field}: 至少提供一个 ev-数字 证据引用")
        return []
    refs: list[str] = []
    for index, ref in enumerate(values):
        if not isinstance(ref, str) or not EVIDENCE_RE.fullmatch(ref.strip()):
            errors.append(f"{field}[{index}]: 证据 ID 必须匹配 ^ev-[0-9]+$")
        else:
            refs.append(ref.strip())
    return refs


def _valid_date(value: Any, field: str, errors: list[str]) -> str | None:
    text = _text(value, field, errors)
    if text is None:
        return None
    if not DATE_RE.fullmatch(text):
        errors.append(f"{field}: 必须是 YYYY-MM-DD")
        return None
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        errors.append(f"{field}: 不是有效日期")
        return None
    return text


def validate_record(record: Any) -> dict[str, Any]:
    """Return the machine-readable review result without reading external data."""
    errors: list[str] = []
    warnings: list[str] = [PASS_CAVEAT]
    if not isinstance(record, dict):
        return {
            "pass": False,
            "errors": ["record: 必须是 JSON 对象"],
            "warnings": warnings,
            "coverage": {},
            "gaps": [],
            "actions": [],
        }

    period = record.get("period", "month")
    period_value = None
    if period not in PERIODS:
        errors.append("period: 必须是 week 或 month")
        period = None
    else:
        period_value = _text(record.get(period), period, errors)
        if period_value and period == "week":
            try:
                if not WEEK_RE.fullmatch(period_value):
                    raise ValueError
                date.fromisoformat(period_value)  # Reject W53 in ISO years with only 52 weeks.
            except ValueError:
                errors.append("week: 必须是有效 ISO 周，如 2026-W05")
        elif period_value and not MONTH_RE.fullmatch(period_value):
            errors.append("month: 必须是 YYYY-MM 且月份为 01-12")
    engineer = _text(record.get("engineer"), "engineer", errors)
    _text(record.get("role"), "role", errors)
    reviewer = _text(record.get("reviewer"), "reviewer", errors)
    if engineer is not None and reviewer is not None and engineer == reviewer:
        errors.append("reviewer: 必须与 engineer 不同，由非实现者复核")

    tasks = record.get("tasks")
    task_count = 0
    evidence_count = 0
    if not isinstance(tasks, list) or not tasks:
        errors.append("tasks: 必须是至少含一条任务的列表")
        tasks = []
    for index, task in enumerate(tasks):
        prefix = f"tasks[{index}]"
        if not isinstance(task, dict):
            errors.append(f"{prefix}: 必须是对象")
            continue
        task_count += 1
        _text(task.get("id"), f"{prefix}.id", errors)
        refs = _evidence(task.get("evidence"), f"{prefix}.evidence", errors)
        evidence_count += len(refs)
        _text(task.get("outcome"), f"{prefix}.outcome", errors)

    self_review = record.get("self_review")
    if not isinstance(self_review, dict):
        errors.append("self_review: 必须是对象")
    else:
        for field in ("shipped", "failed", "lesson"):
            _text(self_review.get(field), f"self_review.{field}", errors)

    competencies = record.get("competencies")
    competency_counts = {status: 0 for status in sorted(STATUSES)}
    gap_names: list[str] = []
    competency_evidence_count = 0
    if not isinstance(competencies, list) or not competencies:
        errors.append("competencies: 必须是至少含一项能力的列表")
        competencies = []
    for index, competency in enumerate(competencies):
        prefix = f"competencies[{index}]"
        if not isinstance(competency, dict):
            errors.append(f"{prefix}: 必须是对象")
            continue
        name = _text(competency.get("name"), f"{prefix}.name", errors)
        status = competency.get("status")
        if status not in STATUSES:
            errors.append(f"{prefix}.status: 必须是 proven、gap 或 unassessed")
        else:
            competency_counts[status] += 1
            if status == "gap" and name:
                gap_names.append(name)
        has_evidence = "evidence" in competency and competency.get("evidence") not in (None, "", [])
        has_reason = "reason" in competency and isinstance(competency.get("reason"), str) and competency["reason"].strip()
        if not has_evidence and not has_reason:
            errors.append(f"{prefix}: 必须提供 evidence 或 reason")
        if has_evidence:
            competency_evidence_count += len(_evidence(competency["evidence"], f"{prefix}.evidence", errors))
        if has_reason:
            _text(competency["reason"], f"{prefix}.reason", errors)

    if not gap_names:
        errors.append("competencies: 至少有一项 status=gap，才能形成学习闭环")

    actions = record.get("actions")
    normalized_actions: list[dict[str, Any]] = []
    if not isinstance(actions, list) or not actions:
        errors.append("actions: 至少提供一项含 owner、due、measure 的行动")
        actions = []
    for index, action in enumerate(actions):
        prefix = f"actions[{index}]"
        if not isinstance(action, dict):
            errors.append(f"{prefix}: 必须是对象")
            continue
        action_id = _text(action.get("id"), f"{prefix}.id", errors)
        owner = _text(action.get("owner"), f"{prefix}.owner", errors)
        due = _valid_date(action.get("due"), f"{prefix}.due", errors)
        measure = _text(action.get("measure"), f"{prefix}.measure", errors)
        if action_id and owner and due and measure:
            normalized_actions.append({"id": action_id, "owner": owner, "due": due, "measure": measure})

    if competency_counts["unassessed"]:
        warnings.append("存在 unassessed 能力：下一轮应补充任务或明确 reason。")
    if any(item.get("status") == "proven" and "evidence" not in item for item in competencies if isinstance(item, dict)):
        warnings.append("proven 项缺少 evidence 字段；文字 reason 不等于能力证明。")

    coverage = {
        "tasks": task_count,
        "task_evidence_refs": evidence_count,
        "competencies": competency_counts,
        "competency_evidence_refs": competency_evidence_count,
        "evidence_refs": evidence_count + competency_evidence_count,
    }
    return {
        "pass": not errors,
        "errors": errors,
        "warnings": warnings,
        "period": period,
        "period_value": period_value,
        "confidence_note": CONFIDENCE_NOTE,
        "coverage": coverage,
        "gaps": gap_names,
        "actions": normalized_actions,
    }


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_keys)


def _failure(message: str) -> dict[str, Any]:
    return {
        "pass": False,
        "errors": [message],
        "warnings": [],
        "coverage": {},
        "gaps": [],
        "actions": [],
    }


def check_input(path: Path) -> dict[str, Any]:
    try:
        return validate_record(_load_json(path))
    except FileNotFoundError:
        return _failure(f"input: 找不到 {path}；下一步：创建 JSON 记录后重试")
    except (OSError, UnicodeError) as exc:
        return _failure(f"input: 读取失败（{exc}）；下一步：检查路径与 UTF-8 编码")
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        return _failure(f"input: JSON 无效（{exc}）；下一步：修正 JSON 后重试")


Review = tuple[Path, dict[str, Any], dict[str, Any]]


def _completed_actions(record: Any) -> set[str]:
    if not isinstance(record, dict) or not isinstance(record.get("completed_actions"), list):
        return set()
    return {item.strip() for item in record["completed_actions"] if isinstance(item, str) and item.strip()}


def _history_outputs(
    records: dict[str, dict[str, Review]], period: str, target: str,
) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    """Compare current records with the nearest prior/next record per engineer."""
    repeated = []
    overdue = {}
    today = date.today().isoformat()
    for engineer, history in sorted(records.items()):
        if target not in history:
            continue
        path, record, result = history[target]
        previous = max((value for value in history if value < target), default=None)
        if previous:
            previous_gaps = history[previous][2]["gaps"]
            for name in sorted(set(previous_gaps).intersection(result["gaps"])):
                repeated.append({
                    "engineer": engineer, "name": name,
                    f"previous_{period}": previous, f"target_{period}": target,
                })
        completed = _completed_actions(record)
        later = min((value for value in history if value > target), default=None)
        if later:
            completed.update(_completed_actions(history[later][1]))
        for action in result["actions"]:
            if action["due"] < today and action["id"] not in completed:
                overdue[(engineer, action["id"])] = {"engineer": engineer, "source": path.name, **action}
    overdue_output = sorted(overdue.values(), key=lambda item: (item["due"], item["engineer"], item["id"]))
    return repeated, overdue_output


def summarize_directory(directory: Path, month: str | None = None, *, period: str = "week") -> dict[str, Any]:
    if month is not None:  # Existing callers may pass a target month positionally.
        period = "month"
    if period not in PERIODS:
        return _failure("period: 必须是 week 或 month")
    target = month or date.today().strftime("%G-W%V" if period == "week" else "%Y-%m")
    if not directory.is_dir():
        return _failure(f"dir: 找不到目录 {directory}；下一步：创建 reviews 目录并放入 .json 记录")
    paths = sorted(path for path in directory.iterdir() if path.is_file() and path.suffix.lower() == ".json")
    if not paths:
        return _failure(f"dir: {directory} 中没有 JSON 记录；下一步：放入至少一份评审 JSON")

    errors: list[str] = []
    warnings: list[str] = [PASS_CAVEAT]
    records: dict[str, dict[str, Review]] = {}
    people: dict[str, dict[str, Any]] = {}
    due_actions: list[dict[str, Any]] = []
    total_records = 0
    status_totals = {status: 0 for status in sorted(STATUSES)}
    for path in paths:
        try:
            record = _load_json(path)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
            errors.append(f"{path.name}: 读取失败（{exc}）；下一步：修正该 JSON 后重试")
            continue
        if isinstance(record, dict):
            record_period = record.get("period", "month")
            if record_period in PERIODS and record_period != period:
                continue
        result = validate_record(record)
        total_records += 1
        if not result["pass"]:
            errors.extend(f"{path.name}: {error}" for error in result["errors"])
            continue
        engineer = record["engineer"].strip()
        value = result["period_value"]
        history = records.setdefault(engineer, {})
        if value in history:
            errors.append(f"{path.name}: {engineer} 的 {value} 评审记录与 {history[value][0].name} 重复")
            continue
        history[value] = (path, record, result)
        if value != target:
            continue
        entry = {status: set() for status in STATUSES}
        people[engineer] = entry
        for status, count in result["coverage"]["competencies"].items():
            status_totals[status] += count
        for competency in record["competencies"]:
            entry[competency["status"]].add(competency["name"].strip())
        for action in result["actions"]:
            if action["due"] <= date.today().isoformat():
                due_actions.append({"engineer": engineer, "source": path.name, **action})

    people_output = {
        name: {
            "proven": sorted(data["proven"]),
            "gap": sorted(data["gap"]),
            "unassessed": sorted(data["unassessed"]),
            "records": 1,
        }
        for name, data in sorted(people.items())
    }
    themes = sorted({theme for data in people.values() for status in ("gap", "unassessed") for theme in data[status]})
    unreviewed = sorted(records.keys() - people.keys())
    repeated_gaps, overdue_actions = _history_outputs(records, period, target)
    if repeated_gaps:
        warnings.append("发现相邻两次评审出现同一 gap：安排可观察的练习与复核。")
    if overdue_actions:
        warnings.append("存在逾期 action：在下一轮回顾完成字段或重新安排。")
    if not people:
        warnings.append(f"{target} 没有可汇总的评审记录；下一步：补齐本期记录。")
    return {
        "pass": not errors,
        "errors": errors,
        "warnings": warnings,
        "period": period,
        "period_value": target,
        period: target,
        "coverage": {"records": total_records, "engineers_reviewed": len(people), "status_totals": status_totals},
        "people": people_output,
        "unreviewed_engineers": unreviewed,
        "gaps": themes,
        "actions": sorted(due_actions, key=lambda item: (item["due"], item["engineer"], item["id"])),
        "due_actions": sorted(due_actions, key=lambda item: (item["due"], item["engineer"], item["id"])),
        "next_learning_themes": themes,
        "repeated_gaps": repeated_gaps,
        "overdue_actions": overdue_actions,
        "confidence_note": CONFIDENCE_NOTE,
    }


def template(period: str = "week") -> dict[str, Any]:
    return {
        "period": period,
        period: "YYYY-Www" if period == "week" else "YYYY-MM",
        "engineer": "填写工程师姓名",
        "role": "填写岗位",
        "reviewer": "填写非实现者复核人",
        "tasks": [{"id": "task-id", "evidence": ["ev-数字"], "outcome": "填写真实结果", "unverified": "可选说明"}],
        "self_review": {"shipped": "填写已交付", "failed": "填写失败或暂无", "lesson": "填写要沉淀的 lesson"},
        "competencies": [{"name": "能力主题", "status": "gap", "reason": "填写观察到的缺口"}],
        "actions": [{"id": "action-id", "owner": "负责人", "due": "YYYY-MM-DD", "measure": "可检查的完成指标"}],
    }


def _print_result(result: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        return
    print(f"pass: {result.get('pass', False)}")
    for error in result.get("errors", []):
        print(f"error: {error}")
    for warning in result.get("warnings", []):
        print(f"warning: {warning}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--input", type=Path, help="单条评审 JSON，按记录内的周期校验")
    mode.add_argument("--dir", type=Path, help="包含评审 JSON 的目录")
    mode.add_argument("--template", action="store_true", help="输出不会直接通过验证的 JSON 模板")
    parser.add_argument("--summary", action="store_true", help="汇总 --dir 的本期记录")
    parser.add_argument("--period", choices=PERIODS, default="week", help="目录汇总或模板周期（默认 week）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 结果")
    args = parser.parse_args(argv)

    if args.template:
        _print_result(template(args.period), True)
        return 0
    if args.input is None and args.dir is None:
        parser.error("需要 --input、--dir 或 --template")
    if args.input is not None and args.summary:
        parser.error("--summary 只能与 --dir 一起使用")
    result = check_input(args.input) if args.input else summarize_directory(args.dir, period=args.period)
    _print_result(result, args.json)
    return 0 if result.get("pass") else 1


if __name__ == "__main__":
    sys.exit(main())
