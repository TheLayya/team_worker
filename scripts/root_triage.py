#!/usr/bin/env python3
"""root_triage.py — 接手体检：先量「根」有多脏，再决定能不能写代码。

## 为什么（GOAL 第 1 根：项目治理）

> 「任何项目接手（新/旧/中途），第一件事不是读代码、不是写代码，是先量这四类垃圾。」
> 实测代价：陌生项目里大部分文件可能都是副本/临时/md，真源码只占很小一部分。

## 四分类

| 类 | 判据 | 为什么算垃圾 |
|----|------|-------------|
| **副本** | 路径含 reports/ .delivery/ build/ dist/ artifacts/ | 同一份代码的 N 个拷贝，改一份另几份还在 |
| **临时脚本** | 在 .tmp/ 下，或 `test_*.py` 里没有 assert | 披着测试皮的临时脚本 |
| **真测试** | `test_*.py` 且有 assert | **不是垃圾，不许一刀切** |
| **md 总结** | 除白名单外的 .md | 每轮总结都堆着，真文档被埋 |

## 判据（相对比例，与项目形态无关）

| 项 | 阈值 | 档位 |
|----|------|------|
| 副本+临时 占比 | ≥ 50% 文件 | **MUST_FIX** |
| 同名文件 | ≥ 3 份 | **MUST_FIX** |
| md 报告堆 | ≥ 50 份 | **MUST_FIX** |
| 单源码文件 | ≥ 1500 行 | SHOULD_FIX |
| 目录深度 | ≥ 8 层 | SHOULD_FIX |

退出码：1 = 有 MUST_FIX（当门禁用）；0 = 只有 SHOULD_FIX 或干净。

另用 --markdown [--json] [--details] 盘点物理树，不读取门禁配置、不写文件。
只读报告的预算和 30 天提示只供复核；读取失败时返回部分结果并退出 1。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import stat
import sys
import time
from collections import Counter

SKIP_PARTS = {".git", "__pycache__", "node_modules", ".venv", "venv",
              "site-packages", ".pytest_cache"}
POLLUTION_MARKERS = ("reports", ".delivery", ".tmp", "build", "dist",
                     "artifacts", "backup", "backups", ".cache")
SOURCE_MARKERS = ("src", "app", "backend", "frontend", "lib", "scripts",
                  "tests", "test", "pkg", "internal", "cmd", "core", "server",
                  "client")
MD_ALLOWLIST = {"GOAL.md", "README.md"}

MAX_SOURCE_LINES = 1500
MAX_DUPLICATE_COPIES = 3
MAX_MD_REPORTS = 50
MAX_DEPTH = 8
# md 占 tracked 文件的比例上限。扁平计数在 4000 文件的仓库上太严：
# 示例：Markdown 占比偏高时提示复核，项目可按自定目标判达标，
# 两边标准对不上，没人能说清理完了。比例口径给一个共同的尺子。
MAX_MD_SHARE = 0.08

_THRESHOLD_FILE = ".agent-guard/root-thresholds.json"


def load_thresholds(root: pathlib.Path) -> dict:
    """项目可覆盖阈值：<root>/.agent-guard/root-thresholds.json。"""
    global MAX_SOURCE_LINES, MAX_DUPLICATE_COPIES, MAX_MD_REPORTS, MAX_MD_SHARE, MAX_DEPTH
    p = pathlib.Path(root) / _THRESHOLD_FILE
    applied = {}
    if not p.is_file():
        return applied
    try:
        # utf-8-sig: Notepad/PowerShell write a BOM, json.loads chokes on it
        data = json.loads(p.read_text(encoding="utf-8-sig", errors="replace"))
    except (json.JSONDecodeError, OSError) as e:
        # Silent fallback is what made the BOM bug cost four rounds: the tool
        # looked like it ran fine and produced wrong numbers.
        return {"_error": "THRESHOLD_CONFIG_UNREADABLE: %s (%s)" % (p, e)}
    for key, name in (
        ("max_md_reports", "MAX_MD_REPORTS"),
        ("max_md_share", "MAX_MD_SHARE"),
        ("max_duplicate_copies", "MAX_DUPLICATE_COPIES"),
        ("max_source_lines", "MAX_SOURCE_LINES"),
        ("max_depth", "MAX_DEPTH"),
    ):
        if key in data:
            globals()[name] = data[key]
            applied[key] = data[key]
    return applied
POLLUTION_PCT_LIMIT = 50.0


def _count_lines(p: pathlib.Path) -> int:
    try:
        return len(p.read_text("utf-8", errors="replace").split("\n"))
    except OSError:
        return 0


def _iter_files(root: pathlib.Path):
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        s = str(p)
        if any(("/" + k + "/") in s.replace("\\", "/") or
               ("/" + k) in s.replace("\\", "/").rsplit("/", 1)[0] + "/"
               for k in SKIP_PARTS):
            continue
        if any(k in p.parts for k in SKIP_PARTS):
            continue
        yield p


def classify(root: pathlib.Path) -> dict:
    """四分类 + 计数。"""
    buckets = {"副本": [], "临时脚本": [], "真测试": [], "md 总结": [], "源码": []}
    names = Counter()
    for p in _iter_files(root):
        rel = p.relative_to(root)
        parts = [x.lower() for x in rel.parts[:-1]]
        names[rel.name] += 1
        if rel.as_posix() in MD_ALLOWLIST:
            continue
        if p.suffix == ".md":
            buckets["md 总结"].append(rel.as_posix())
            continue
        if p.suffix != ".py":
            continue
        if any(m in parts for m in POLLUTION_MARKERS):
            buckets["副本"].append(rel.as_posix())
        elif rel.name.startswith("test_"):
            body = p.read_text("utf-8", errors="replace")
            if "assert" in body:
                buckets["真测试"].append(rel.as_posix())
            else:
                buckets["临时脚本"].append(rel.as_posix())
        elif any(m in parts for m in SOURCE_MARKERS):
            buckets["源码"].append(rel.as_posix())
        else:
            buckets["源码"].append(rel.as_posix())
    return {"buckets": buckets, "names": names}


def triage(root: pathlib.Path) -> dict:
    c = classify(root)
    b = c["buckets"]
    total = sum(len(v) for v in b.values()) or 1
    pollution = len(b["副本"]) + len(b["临时脚本"])
    pct = round(100.0 * pollution / total, 1)

    findings = []
    if pct >= POLLUTION_PCT_LIMIT:
        findings.append({
            "id": "POLLUTION_MAJORITY", "level": "MUST_FIX",
            "measured": "副本+临时 %d / %d = %.1f%%" % (pollution, total, pct),
            "act": "先把副产物目录移出仓库；再谈代码改造"})
    _md = len(b["md 总结"])
    _total = sum(len(v) for v in b.values()) or 1
    _md_share = _md / _total
    if _md >= MAX_MD_REPORTS or _md_share > MAX_MD_SHARE:
        findings.append({
            "id": "MARKDOWN_REPORT_PILE", "level": "MUST_FIX",
            "measured": "md 总结 %d 份（上限 %d）；占 tracked %.1f%%（上限 %.0f%%）"
                        % (_md, MAX_MD_REPORTS, 100.0 * _md_share, 100.0 * MAX_MD_SHARE),
            "act": "按主题合并后归档；保留结论，丢弃逐轮过程"})

    dups = {n: k for n, k in c["names"].items() if k >= MAX_DUPLICATE_COPIES}
    if dups:
        worst = sorted(dups.items(), key=lambda kv: -kv[1])[:5]
        findings.append({
            "id": "DUPLICATE_FILES", "level": "MUST_FIX",
            "measured": "%d 个文件名 ≥%d 份" % (len(dups), MAX_DUPLICATE_COPIES),
            "act": "保留权威那份，其余移出；先确认哪份被 import",
            "where": ["%s × %d" % (n, k) for n, k in worst]})

    big = []
    for rels in (b["源码"],):
        for rel in rels:
            p = root / rel
            n = _count_lines(p)
            if n >= MAX_SOURCE_LINES:
                big.append((rel, n))
    if big:
        big.sort(key=lambda x: -x[1])
        findings.append({
            "id": "OVERSIZE_FILES", "level": "SHOULD_FIX",
            "measured": "%d 个源码文件 ≥%d 行" % (len(big), MAX_SOURCE_LINES),
            "act": "按职责切分，一次一个文件并保测试绿",
            "where": ["%s (%d 行)" % (r, n) for r, n in big[:5]]})

    deep = max((len(p.relative_to(root).parts) for p in _iter_files(root)), default=0)
    if deep >= MAX_DEPTH:
        findings.append({
            "id": "DEEP_NESTING", "level": "SHOULD_FIX",
            "measured": "最深 %d 层" % deep,
            "act": "扁平化到 ≤%d 层" % MAX_DEPTH})

    return {"root": str(root), "total": total,
            "counts": {k: len(v) for k, v in b.items()},
            "pollution_pct": pct, "findings": findings,
            "verdict": ("needs_fix" if any(f["level"] == "MUST_FIX"
                                           for f in findings) else
                        ("attention" if findings else "ok"))}


# --markdown 看物理树而非 Git 索引；只跳过版本控制内部目录，外部内容只计量。
_VCS = {".git", ".hg", ".svn", ".bzr", "_darcs"}
_EXTERNAL = (SKIP_PARTS - _VCS) | {
    ".cache", "cache", ".ruff_cache", ".mypy_cache", ".tox", ".nox", ".pnpm-store", ".npm", ".yarn",
    "vendor", "vendors", "third_party", "third-party", "thirdparty", "build", "dist",
    ".claude", ".codex", ".agents", ".cursor", ".tasks", ".agent-guard", ".acceptance",
}
_MANUALS = {"readme", "skill", "goal", "agents", "contributing", "code_standards", "code_of_conduct",
            "license", "security", "changelog", "claude", "architecture", "adr", "template", "handbook", "manual"}
_REFERENCE_DIRS = {"adr", "adrs", "decisions", "architecture", "architecture-decisions", "architecture-decision-records",
                   "template", "templates", "issue_template", "pull_request_template", "manual", "manuals",
                   "handbook", "guides", "架构决策", "模板", "手册"}
_PROCESS_DIRS = {"reports", "report", "diary", "diaries", "journal", "journals", "logs", "worklogs", "daily",
                 ".tmp", "tmp", "报告", "日记", "日报", "周报"}
_PROCESS_DAYS, _PROCESS_COUNT, _PROCESS_BYTES = 30, 50, 1024 * 1024
_ADVICE = {
    "reference": "规范、手册、决策或模板：保留，随项目更新",
    "knowledge": "正式知识：复核结论和依据，失效时显式退休",
    "retired": "已标记退休：默认不注入上下文，保留原件备查；正式知识已退出检索",
    "draft": "知识草稿：去重、提炼，核实后再入库",
    "process": f"过程记录：暂留，满 {_PROCESS_DAYS} 天复核",
    "review": "普通文档：人工复核用途和引用，按需提炼",
    "external": "工具、依赖或缓存：仅计量，不读正文、不处置",
}


def _md_category(rel: pathlib.Path) -> str:
    *dirs, name = rel.as_posix().casefold().split("/")
    stem = name[:-3]
    if _EXTERNAL.intersection(dirs):
        return "external"
    if (stem in _MANUALS or _REFERENCE_DIRS.intersection(dirs)
            or stem.startswith(("adr-", "adr_", "readme.", "template-", "架构决策"))
            or stem.endswith(("_template", "-template", "模板", "手册"))):
        return "reference"
    if not stem:
        return "review"
    if dirs[:2] == ["knowledge", "drafts"]:
        return "draft"
    if dirs == ["knowledge"]:
        return "knowledge"
    if (_PROCESS_DIRS.intersection(dirs)
            or re.search(r"(?:^|[-_.])(report|diary|journal|worklog|daily)(?:[-_.]|$)", stem)
            or stem.endswith(("报告", "日记", "日报", "周报"))):
        return "process"
    return "review"


def _header_category(rel: pathlib.Path, category: str, lines: list[str]) -> str:
    if not lines:
        return category
    if rel.parent.as_posix().casefold() == "knowledge" and rel.name.casefold() != ".md":
        # 与 knowledge_base.lesson_parts 保持一致；正式条目可能与规范同名。
        if not lines[0].startswith("# "):
            return category
        meta = {}
        for line in lines[1:]:
            if not meta and not line.strip():
                continue
            if not (m := re.fullmatch(r"- ([\w-]+):(.*)", line)):
                break
            meta[m[1]] = m[2].strip()
        if meta.get("status") == "retired":
            return "retired"
        return "knowledge" if "level" in meta or "trigger" in meta else category
    # 只认顶部闭合的 frontmatter 中顶格的独立标记，不解析嵌套 YAML。
    if category != "reference" and lines[0] == "---" and "---" in lines[1:]:
        if any(line.rstrip() == "status: retired" for line in lines[1:lines.index("---", 1)]):
            return "retired"
    return category


def _sections(lines: list[str]) -> dict:
    """仅给核查位置，不回传标题、代码或正文。"""
    hits = {}
    fence = ""
    for n, line in enumerate(lines, 1):
        if fence:
            if line.strip().startswith(fence):
                fence = ""
        elif line.lstrip().startswith(("```", "~~~")):
            fence = line.lstrip()[:3]
        elif m := re.match(r"^ {0,3}#{1,6}[ \t]+(.+)", line):
            title = m[1].casefold()
            for key, labels in (("distill", ("决定", "决策", "结论", "根因", "decision", "conclusion", "root cause")),
                                ("verify", ("验收", "验证", "acceptance", "verification")),
                                ("pending", ("待办", "todo"))):
                if title.startswith(labels) and len(hits.setdefault(key, [])) < 3:
                    hits[key].append(n)
    return hits


def _markdown_files(root, errors):
    # lstat 兼容 Python 3.11（Path.is_junction 从 3.12 才有）；也不打开管道等特殊文件。
    stack = [root]
    while stack:
        path = stack.pop()
        try:
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None):
                continue
            if stat.S_ISDIR(info.st_mode):
                if path.name.casefold() not in _VCS:
                    stack.extend(sorted(path.iterdir(), reverse=True))
            elif stat.S_ISREG(info.st_mode) and path.name.casefold().endswith(".md"):
                yield path, info
        except OSError as exc:
            errors.append({"path": path.relative_to(root).as_posix(), "error": type(exc).__name__})


def markdown_report(root: pathlib.Path, *, details: bool = False) -> dict:
    """只读；全文件字节判重，头部状态和章节线索只看前 64 KiB。"""
    categories = {k: {"count": 0, "bytes": 0, "advice": v} for k, v in _ADVICE.items()}
    files, errors = [], []
    first, duplicates = {}, set()
    extras = expired = 0
    now = time.time()
    for path, info in _markdown_files(root, errors):
        rel = path.relative_to(root)
        kind = _md_category(rel)
        row = {"path": rel.as_posix(), "bytes": info.st_size}
        if kind != "external":
            try:
                with path.open("rb") as stream:
                    head = stream.read(65536)
                    sha = hashlib.sha256(head)
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        sha.update(block)
                digest = sha.digest()
                if digest in first:
                    row["duplicate_of"] = first[digest]
                    duplicates.add(digest)
                    extras += 1
                else:
                    first[digest] = row["path"]
                if len(head) < info.st_size:  # 截断的一行不能作为退休依据
                    head = head.rpartition(b"\n")[0]
                lines = head.decode("utf-8-sig", errors="replace").splitlines()
                kind = _header_category(rel, kind, lines)
                if details and kind in {"review", "process"} and (hints := _sections(lines)):
                    row["sections"] = hints
            except OSError as exc:
                row["error"] = type(exc).__name__
                errors.append({"path": row["path"], "error": row["error"]})
        group = categories[kind]
        group["count"] += 1
        group["bytes"] += info.st_size
        row.update(category=kind, advice=group["advice"])
        if "error" in row:
            row["advice"] = "读取失败，检查权限后复核"
        elif kind == "process":
            row["age_days"] = max(0, int((now - info.st_mtime) / 86400))
            if row["age_days"] >= _PROCESS_DAYS:
                row["advice"] = "到期复核：先提炼结论，确认无引用后再移出"
                expired += 1
        if details:
            files.append(row)

    process = categories["process"]
    reached = process["count"] >= _PROCESS_COUNT or process["bytes"] >= _PROCESS_BYTES
    if reached:
        process["advice"] += "；达到预算，优先合并旧稿"
    report = {"total": sum(g["count"] for g in categories.values()), "bytes": sum(g["bytes"] for g in categories.values()),
              "categories": categories, "expired": expired, "duplicate_groups": len(duplicates),
              "duplicate_extras": extras, "errors": len(errors),
              "process_budget": {"max_count": _PROCESS_COUNT, "max_bytes": _PROCESS_BYTES, "reached": reached}}
    if details:
        report.update(files=files, failures=errors)
    return report


def _print_markdown(report):
    print(f"Markdown 只读盘点：{report['total']} 份，{report['bytes']} B；读取失败 {report['errors']} 处")
    for key, group in report["categories"].items():
        if group["count"]:
            print(f"  {key} {group['count']} 份 / {group['bytes']} B · {group['advice']}")
    print(f"过程预算 {_PROCESS_COUNT} 份或 {_PROCESS_BYTES} B；按修改时间满 {_PROCESS_DAYS} 天 {report['expired']} 份，先提炼再复核移出")
    print(f"自有文件字节相同 {report['duplicate_groups']} 组，多出 {report['duplicate_extras']} 份；仅作复核线索。")
    if "files" not in report:
        print("加 --details 看明细。")
    for row in report.get("files", []) + report.get("failures", []):
        print(json.dumps(row, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--markdown", action="store_true", help="只读汇总物理树内的 Markdown 数量、字节和处置建议")
    ap.add_argument("--details", action="store_true", help="随 --markdown 显示逐文件明细和前 64 KiB 的章节行号")
    a = ap.parse_args(argv)
    if a.details and not a.markdown:
        ap.error("--details 须与 --markdown 一起使用")
    root = pathlib.Path(a.root).absolute() if a.markdown else pathlib.Path(a.root).resolve()
    if not root.is_dir():
        print(f"NO_SUCH_DIR: {root} —— 修：传一个存在的目录（相对或绝对路径都行）")
        return 2
    if a.markdown:
        report = markdown_report(root, details=a.details)
        if a.json:
            print(json.dumps(report, ensure_ascii=False))
        else:
            _print_markdown(report)
        return 1 if report["errors"] else 0
    applied = load_thresholds(root)
    r = triage(root)
    r["thresholds_applied"] = applied
    if "_error" in applied:
        print("!" * 60)
        print(applied["_error"])
        print("阈值未生效，按默认值判定。修正上面的文件后重跑。")
        print("!" * 60)
        # Numbers computed against the wrong thresholds are not trustworthy.
        # Say so in the exit code too, or CI reads this as a normal run.
        return 2
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print("接手体检：{}".format(r["root"]))
        print()
        for k, v in r["counts"].items():
            print("  %-10s %4d" % (k, v))
        print("  污染占比 {:.1f}%".format(r["pollution_pct"]))
        print()
        for f in r["findings"]:
            mark = "✗ 必须先治" if f["level"] == "MUST_FIX" else "! 排进计划"
            print("  {} · {}".format(mark, f["id"]))
            print("      {}".format(f["measured"]))
            print("      → {}".format(f["act"]))
        if not r["findings"]:
            print("  ✓ 没有触及阈值的项")
        print()
        print("结论：{}".format(r["verdict"]))
    return 1 if r["verdict"] == "needs_fix" else 0


if __name__ == "__main__":
    sys.exit(main())