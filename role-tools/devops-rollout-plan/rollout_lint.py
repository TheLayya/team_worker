#!/usr/bin/env python3
"""领域校验器引擎（本 skill 共用）。

判据来自同目录 `checks.json` —— **判据是数据，不是代码**，所以每个岗位
可以用自己的领域判据，而不用改引擎。

用法：
    python -X utf8 scripts/<validator>.py <目标文件或目录> --json

文件单独验收；目录内每份 Markdown 必须独立通过，不跨文件凑字段。
值须与字段名写在同一行。退出码：0 = 全部合格；1 = 无交付物或有未通过项。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

DEFAULT_CHECKS = "checks.json"
FIELD_WITH_VALUE = re.compile(r"^\s*-\s*[^:：]+[:：]\s*\S")
RELEASE_READY = re.compile(
    r"(?:[-*]\s*)?(?:release_ready|release-readiness)"
    r"(?:\s*[:：]\s*(?:true|yes|on|1|ready|是|已就绪))?", re.IGNORECASE,
)


def load_checks(script_dir: pathlib.Path) -> list[dict]:
    p = script_dir / DEFAULT_CHECKS
    if not p.is_file():
        raise SystemExit(f"CHECKS_MISSING: {p}")
    data = json.loads(p.read_text(encoding="utf-8"))
    items = data.get("checks") or []
    if not items:
        raise SystemExit("CHECKS_EMPTY: checks.json 里没有判据")
    return items


def run(checks: list[dict], text: str) -> dict:
    lines = text.splitlines()
    fields = [line for line in lines if FIELD_WITH_VALUE.match(line)]
    results = []
    release_ready = any(RELEASE_READY.fullmatch(line.strip()) for line in lines)
    for c in checks:
        if c.get("release_ready") and not release_ready:
            continue
        pat = c.get("pattern")
        if not pat:
            results.append({"id": c.get("id"), "ok": False,
                             "note": "NO_PATTERN: 判据缺 pattern（配置错误）"})
            continue
        pattern = re.compile(pat)
        hit = any(pattern.search(line) for line in fields)
        results.append({"id": c.get("id"), "text": c.get("text", ""),
                         "ok": hit,
                         "note": "" if hit else f"未见：{c.get('text','')}"})
    bad = [r for r in results if not r["ok"]]
    return {"total": len(results), "pass": len(results) - len(bad),
             "fail": len(bad), "details": bad,
             "verdict": "ok" if not bad else "needs_fix"}


def validate(checks: list[dict], target: pathlib.Path) -> dict:
    single = target.is_file()
    if not single and not target.is_dir():
        raise SystemExit(f"TARGET_MISSING: {target}")
    files = [target] if single else sorted(p for p in target.rglob("*.md") if p.is_file())
    reports = [(path, run(checks, path.read_text(encoding="utf-8", errors="replace"))) for path in files]
    if single:
        return reports[0][1]

    details = [{"file": path.relative_to(target).as_posix(), **item}
               for path, report in reports for item in report["details"]]
    return {
        "total": sum(report["total"] for _, report in reports),
        "pass": sum(report["pass"] for _, report in reports),
        "fail": len(details),
        "details": details,
        "verdict": "ok" if reports and not details else "needs_fix",
        **({"error": "NO_ARTIFACTS"} if not reports else {}),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    script_dir = pathlib.Path(__file__).resolve().parent
    checks = load_checks(script_dir)
    report = validate(checks, pathlib.Path(a.target))

    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"校验：{report['pass']} / {report['total']} 通过")
        if report.get("error"):
            print("  NO_ARTIFACTS: 目录没有可校验的 Markdown")
        for d in report["details"]:
            prefix = f"{d['file']}: " if "file" in d else ""
            print(f"  ✗ {prefix}{d['id']}: {d['note']}")
        print(f"结论：{report['verdict']}")
    return 0 if report["verdict"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
