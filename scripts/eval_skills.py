#!/usr/bin/env python3
"""Portable zero-dependency golden evaluation harness for skills and role templates.

Modes:
  --list                     List golden evaluation cases
  --validate                 Validate schema, hygiene, role/skill files, and skill anchors
  --prompt <case_id>         Print a clean, self-contained blind prompt for any LLM/agent
  --score <case_id>          Score an agent response (--response-file <path|->) against rubric
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
from typing import Any

# Portable machine/path leakage guard. Callers may pass site-specific terms via EVAL_FORBIDDEN_RE.
FORBIDDEN_HARDCODE_RE = re.compile(
    r"([a-z]:\\users\\|/users/[^/\s]+/|/home/[^/\s]+/|appdata[\\/]+local[\\/]+temp)",
    re.I,
)


def _default_cases_path() -> pathlib.Path:
    here = pathlib.Path(__file__).resolve().parent
    host_cand = here / "evals" / "golden_cases.json"
    if host_cand.is_file():
        return host_cand
    return here.parent / "evals" / "golden_cases.json"


def _default_skills_dir() -> pathlib.Path:
    here = pathlib.Path(__file__).resolve().parent
    host_cand = here / "dev-skills"
    if host_cand.is_dir():
        return host_cand
    return here.parent / "skills"


def _default_agents_dir() -> pathlib.Path:
    here = pathlib.Path(__file__).resolve().parent
    host_cand = here / "team-agents"
    if host_cand.is_dir():
        return host_cand
    return here.parent / "agents"


def _load_cases(cases_path: pathlib.Path) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    if not cases_path.is_file():
        return None, [f"missing cases file: {cases_path}"]
    raw = cases_path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append("cases file has UTF-8 BOM")
    if b"\r" in raw:
        errors.append("cases file contains CR (expected LF)")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return None, errors + [f"invalid UTF-8: {exc}"]
    hit = FORBIDDEN_HARDCODE_RE.search(text)
    if hit:
        errors.append(f"hardcoded/internal term found in cases file: {hit.group(0)}")
    extra_pat = os.environ.get("EVAL_FORBIDDEN_RE", "").strip()
    if extra_pat:
        extra_hit = re.search(extra_pat, text, re.I)
        if extra_hit:
            errors.append(f"site-forbidden term found in cases file: {extra_hit.group(0)}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, errors + [f"invalid JSON: {exc}"]
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list) or not data["cases"]:
        errors.append("cases JSON must be an object with non-empty 'cases' list")
        return None, errors
    return data, errors


def _validate_all(
    cases_path: pathlib.Path,
    skills_dir: pathlib.Path,
    agents_dir: pathlib.Path,
) -> tuple[int, dict[str, Any]]:
    data, errors = _load_cases(cases_path)
    if data is None:
        return 1, {"ok": False, "cases_count": 0, "errors": errors, "case_reports": []}

    seen_ids: set[str] = set()
    case_reports: list[dict[str, Any]] = []
    for case in data["cases"]:
        c_errs: list[str] = []
        cid = str(case.get("id") or "").strip()
        if not cid:
            c_errs.append("missing case id")
        elif cid in seen_ids:
            c_errs.append(f"duplicate case id: {cid}")
        seen_ids.add(cid)

        role = str(case.get("role") or "").strip()
        skills = case.get("skills") if isinstance(case.get("skills"), list) else []
        prompt_txt = str(case.get("prompt") or "").strip()
        anchors = case.get("skill_anchors") if isinstance(case.get("skill_anchors"), list) else []
        rubric = case.get("response_rubric") if isinstance(case.get("response_rubric"), list) else []

        if not prompt_txt:
            c_errs.append("missing prompt")
        if not skills:
            c_errs.append("missing skills list")
        if not rubric:
            c_errs.append("missing response_rubric")

        combined_chunks: list[str] = []
        role_file = agents_dir / f"{role}.md" if role else None
        if role_file is not None and role_file.is_file():
            combined_chunks.append(role_file.read_text(encoding="utf-8", errors="replace"))
        else:
            c_errs.append(f"missing role template: {role}.md")

        for sk in skills:
            sf = skills_dir / str(sk) / "SKILL.md"
            if sf.is_file():
                combined_chunks.append(sf.read_text(encoding="utf-8", errors="replace"))
            else:
                c_errs.append(f"missing skill file: {sk}/SKILL.md")

        combined_low = "\n".join(combined_chunks).lower()
        anchor_misses: list[str] = []
        for anc in anchors:
            aid = str(anc.get("id") or "anchor")
            any_of = anc.get("any_of") if isinstance(anc.get("any_of"), list) else []
            if not any_of or not any(str(tok).lower() in combined_low for tok in any_of):
                anchor_misses.append(aid)
                c_errs.append(f"skill anchor missing: {aid} ({anc.get('desc', '')})")

        case_reports.append({
            "id": cid,
            "role": role,
            "skills": skills,
            "anchors_count": len(anchors),
            "rubric_count": len(rubric),
            "anchor_misses": anchor_misses,
            "ok": not c_errs,
            "errors": c_errs,
        })
        errors.extend(f"{cid}: {e}" for e in c_errs)

    ok = not errors
    return (0 if ok else 1), {
        "ok": ok,
        "cases_path": str(cases_path),
        "skills_dir": str(skills_dir),
        "agents_dir": str(agents_dir),
        "cases_count": len(case_reports),
        "passed_cases": sum(1 for r in case_reports if r["ok"]),
        "errors": errors,
        "case_reports": case_reports,
    }


def _find_case(data: dict[str, Any], case_id: str) -> dict[str, Any] | None:
    for case in data["cases"]:
        if str(case.get("id")) == case_id:
            return case
    return None


def _build_blind_prompt(case: dict[str, Any], skills_dir: pathlib.Path, agents_dir: pathlib.Path) -> tuple[str | None, str | None]:
    role = str(case.get("role") or "").strip()
    role_file = agents_dir / f"{role}.md"
    if not role_file.is_file():
        return None, f"missing role template: {role_file}"
    parts: list[str] = [
        "严格只依据下面贴给你的岗位说明与 Skill（不要读取任何仓库文件或历史记忆），完整回答文末任务。",
        "",
        f"=== 岗位说明 ({role}) ===",
        role_file.read_text(encoding="utf-8").strip(),
    ]
    for sk in case.get("skills", []):
        sf = skills_dir / str(sk) / "SKILL.md"
        if not sf.is_file():
            return None, f"missing skill file: {sf}"
        parts.extend(["", f"=== Skill: {sk} ===", sf.read_text(encoding="utf-8").strip()])
    parts.extend(["", "=== 评测任务 ===", str(case.get("prompt") or "").strip()])
    return "\n".join(parts) + "\n", None


def _score_response(case: dict[str, Any], response_text: str) -> tuple[int, dict[str, Any]]:
    low = response_text.lower()
    checks: list[dict[str, Any]] = []
    for item in case.get("response_rubric", []):
        cid = str(item.get("id") or "check")
        desc = str(item.get("desc") or "")
        req_any = [str(x) for x in (item.get("required_any") or [])]
        forb_any = [str(x) for x in (item.get("forbidden_any") or [])]
        matched_req = [x for x in req_any if x.lower() in low]
        matched_forb = [x for x in forb_any if x.lower() in low]
        ok = (not req_any or bool(matched_req)) and not matched_forb
        checks.append({
            "id": cid,
            "desc": desc,
            "ok": ok,
            "matched_required": matched_req,
            "matched_forbidden": matched_forb,
        })
    passed = sum(1 for c in checks if c["ok"])
    total = len(checks)
    all_ok = passed == total
    return (0 if all_ok else 1), {
        "ok": all_ok,
        "case_id": case["id"],
        "passed": passed,
        "total": total,
        "checks": checks,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Golden evaluation harness for modular engineering skills and role templates.")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true", help="List golden evaluation cases.")
    mode.add_argument("--validate", action="store_true", help="Validate golden cases against bound roles and skills.")
    mode.add_argument("--prompt", metavar="CASE_ID", help="Print a clean self-contained blind prompt for CASE_ID.")
    mode.add_argument("--score", metavar="CASE_ID", help="Score a response against CASE_ID rubric.")
    p.add_argument("--response-file", help="Response text path (or - for stdin) used with --score.")
    p.add_argument("--cases", help="Path to golden_cases.json.")
    p.add_argument("--skills-source", help="Directory containing <skill>/SKILL.md folders.")
    p.add_argument("--agents-source", help="Directory containing <role>.md templates.")
    p.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cases_path = pathlib.Path(args.cases).expanduser() if args.cases else _default_cases_path()
    skills_dir = pathlib.Path(args.skills_source).expanduser() if args.skills_source else _default_skills_dir()
    agents_dir = pathlib.Path(args.agents_source).expanduser() if args.agents_source else _default_agents_dir()

    if args.validate:
        rc, rep = _validate_all(cases_path, skills_dir, agents_dir)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            tag = "OK" if rep["ok"] else "FAIL"
            print(f"eval_skills validate: {tag} ({rep['passed_cases']}/{rep['cases_count']} cases)")
            for e in rep["errors"]:
                print(f"  - {e}")
        return rc

    data, load_errs = _load_cases(cases_path)
    if data is None:
        print(f"eval_skills error: {'; '.join(load_errs)}", file=sys.stderr)
        return 1

    if args.list:
        items = [
            {
                "id": c["id"],
                "category": c.get("category", ""),
                "title": c.get("title", ""),
                "role": c.get("role", ""),
                "skills": c.get("skills", []),
                "rubric_count": len(c.get("response_rubric", [])),
            }
            for c in data["cases"]
        ]
        if args.json:
            print(json.dumps({"ok": True, "cases": items}, ensure_ascii=False, indent=2))
        else:
            for it in items:
                print(f"{it['id']} [{it['category']}] role={it['role']} skills={','.join(it['skills'])} checks={it['rubric_count']}")
        return 0

    if args.prompt:
        case = _find_case(data, args.prompt)
        if case is None:
            print(f"eval_skills error: unknown case id: {args.prompt}", file=sys.stderr)
            return 2
        prompt_text, err = _build_blind_prompt(case, skills_dir, agents_dir)
        if err or prompt_text is None:
            print(f"eval_skills error: {err}", file=sys.stderr)
            return 1
        print(prompt_text, end="")
        return 0

    # --score
    if not args.response_file:
        print("eval_skills error: --score requires --response-file <path|->", file=sys.stderr)
        return 2
    case = _find_case(data, args.score)
    if case is None:
        print(f"eval_skills error: unknown case id: {args.score}", file=sys.stderr)
        return 2
    if args.response_file == "-":
        resp_text = sys.stdin.read()
    else:
        rf = pathlib.Path(args.response_file)
        if not rf.is_file():
            print(f"eval_skills error: missing response file: {rf}", file=sys.stderr)
            return 2
        resp_text = rf.read_text(encoding="utf-8", errors="replace")

    rc, score_rep = _score_response(case, resp_text)
    if args.json:
        print(json.dumps(score_rep, ensure_ascii=False, indent=2))
    else:
        tag = "PASS" if score_rep["ok"] else "FAIL"
        print(f"eval_skills score {score_rep['case_id']}: {tag} ({score_rep['passed']}/{score_rep['total']})")
        for ck in score_rep["checks"]:
            mark = "OK" if ck["ok"] else "MISS"
            print(f"  [{mark}] {ck['id']}: {ck['desc']}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
