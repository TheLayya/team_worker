#!/usr/bin/env python3
"""adr_validator.py — 校验 ADR 文件的结构与必需章节。

## 为什么

架构决策记录（ADR）散落成 md 时，最容易退化成「有文件但没内容」：
缺 Context、缺 Consequences、状态乱写。本校验器把「一份合格 ADR 长什么样」
变成机器判据，而不是口头约定。

## 校验项

1. **必需章节**：Context / Decision / Consequences 三者缺一不可
2. **状态合法**：Proposed / Accepted / Deprecated / Superseded / Rejected
3. **命名规范**：NNNN-kebab-title.md（数字序号 + 短横线标题）
4. **非空正文**：每个章节下必须有实质内容（≥ 20 字符）

用法：
    python scripts/adr_validator.py <adr_dir> --json
    python scripts/adr_validator.py <adr_dir>

退出码：0 = 至少一份 ADR 且全部合格；1 = 无 ADR 或有不合格 ADR。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

REQUIRED_SECTIONS = ("Context", "Decision", "Consequences")
VALID_STATUS = (
    "proposed", "accepted", "deprecated", "superseded", "rejected",
)
NAME_RE = re.compile(r"^\d{4}-[a-z0-9]+(-[a-z0-9]+)*\.md$")
HEAD_RE = re.compile(r"^##\s+(.+)$", re.M)


def collect_sections(text: str) -> dict[str, str]:
    """把 md 按 ## 标题切成 {章节名: 正文}。"""
    out: dict[str, str] = {}
    marks = [(m.start(), m.group(1).strip()) for m in HEAD_RE.finditer(text)]
    for i, (start, name) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        body = text[start:end]
        body = body.split("\n", 1)[1] if "\n" in body else ""
        out[name.lower()] = body.strip()
    return out


def collect_status(text: str) -> str:
    """抓第一个状态行（- Status: xxx 或 Status: xxx）。"""
    m = re.search(r"(?im)^\s*[-*]?\s*status\s*[:：]\s*(\w+)", text)
    return m.group(1).lower() if m else ""


def validate_one(path: pathlib.Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    problems: list[str] = []

    if not NAME_RE.match(path.name):
        problems.append("NAME_NOT_NNNN: 文件名应为 NNNN-kebab-title.md")

    sections = collect_sections(text)
    for want in REQUIRED_SECTIONS:
        got = sections.get(want.lower())
        if got is None:
            problems.append(f"SECTION_MISSING: {want}")
        elif len(got.strip()) < 20:
            problems.append(f"SECTION_EMPTY: {want} 内容不足 20 字符")

    status = collect_status(text)
    if not status:
        problems.append("STATUS_MISSING: 缺 Status 行")
    elif status not in VALID_STATUS:
        problems.append(f"STATUS_INVALID: {status} 不在 {VALID_STATUS}")

    return {"file": path.name, "ok": not problems, "problems": problems}


def validate_dir(root: pathlib.Path) -> dict:
    if not root.is_dir():
        raise SystemExit(f"ADR_DIR_MISSING: {root}")
    files = sorted(p for p in root.glob("*.md")
                   if p.name.lower() not in {"readme.md", "template.md"})
    results = [validate_one(p) for p in files]
    bad = [r for r in results if not r["ok"]]
    return {
        "dir": str(root),
        "total": len(results),
        "pass": len(results) - len(bad),
        "fail": len(bad),
        "details": bad,
        "verdict": "ok" if results and not bad else "needs_fix",
        **({"error": "ADR_NO_RECORDS"} if not results else {}),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("adr_dir")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    report = validate_dir(pathlib.Path(a.adr_dir))
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"ADR 校验：{report['dir']}")
        print(f"  合格 {report['pass']} / 共 {report['total']}")
        if report.get("error") == "ADR_NO_RECORDS":
            print("  ADR_NO_RECORDS: 没有可校验的 ADR（不计 README.md 与 template.md）")
        for d in report["details"]:
            print(f"  ✗ {d['file']}")
            for p in d["problems"]:
                print(f"      {p}")
        print(f"结论：{report['verdict']}")
    return 0 if report["verdict"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
