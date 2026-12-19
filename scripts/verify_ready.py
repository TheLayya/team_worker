#!/usr/bin/env python3
"""Portable pre-review / pre-commit mechanical gate for any Git repository."""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

SKIP_DIRS = {
    ".git", "node_modules", "dist", "build", "out", "vendor",
    "venv", ".venv", "__pycache__", "coverage", ".next", "target",
}
SKIP_FILE_RE = re.compile(r"^(?:test_.*|.*(?:_test|\.test|\.spec|\.gen|\.min|\.d)\.[a-z]+)$", re.I)
GBK_MOJIBAKE_RE = re.compile(
    r"(?:锛[氱氳紝€Œ锛]|銆[傦€]|鐨[勨殑勪€]|鏄[€]|涓[嶅€]|鍙[€]|璇[达疯€]|鎴[戠戝€]|浠[ュ€]|鏈[€]|闇[€]|閲[嶅€])"
)
NON_ASCII_CHUNK_RE = re.compile(r"[^\x00-\x7f]{3,}")
ALLOW_MOJIBAKE_MARK = "team-guard: allow-mojibake"
ALLOW_SKIP_MARK = "team-guard: allow-skip"
ALLOW_EXCLUSION_MARK = "team-guard: allow-exclusion"
ALLOW_ASSERT_DROP_MARK = "team-guard: allow-assert-drop"
ALLOW_EMPTY_CATCH_MARK = "team-guard: allow-empty-catch"
EMPTY_CATCH_RE = re.compile(r"\bcatch\s*(?:\([^)]*\))?\s*\{\s*(?:/\*.*?\*/\s*|//[^\n]*)?\}")
PY_EXCEPT_PASS_RE = re.compile(r"^\s*except\s*:\s*pass\b")
TEST_SKIP_RE = re.compile(
    r"(?:@pytest\.mark\.skip\b(?!if)|pytest\.skip\s*\(|@unittest\.skip\b(?!If|Unless)|"
    r"self\.skipTest\s*\(|\b(?:test|it|describe)\.skip\s*\(|\bx(?:it|test|describe)\s*\(|"
    r"\bt\.Skip(?:f|Now)?\s*\(|#\[ignore\b)"
)
EXCLUSION_HEADER_RE = re.compile(
    r"^\s*(?:export\s+|const\s+|let\s+|var\s+)?"
    r"(?:EXCLUSIONS|EXCLUDED_[A-Z0-9_]*|IGNORE_(?:FILES|MODULES|PATHS)|SKIP_(?:FILES|MODULES|PATHS))\b"
    r"(?:\s*:\s*[^=]+)?\s*=\s*[\[\{\(]"
)
EXCLUSION_MUTATE_RE = re.compile(
    r"\b(?:EXCLUSIONS|EXCLUDED_[A-Z0-9_]*|IGNORE_(?:FILES|MODULES|PATHS)|SKIP_(?:FILES|MODULES|PATHS))\."
    r"(?:add|append|extend|update|push)\s*\("
)
EXCLUSION_QUOTED_ITEM_RE = re.compile(r"""['"][^'"]{2,}['"]""")
ASSERT_LINE_RE = re.compile(r"^\s*(?:assert\b|self\.assert\w+\s*\(|expect\s*\(|pytest\.raises\s*\()")
TS_NOCHECK_RE = re.compile(r"//\s*@ts-nocheck\b")
TEXT_EXTS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs",
    ".md", ".json", ".toml", ".yaml", ".yml", ".css", ".scss", ".html", ".sh", ".sql", ".vue", ".svelte",
}


def _git(root: pathlib.Path, args: list[str], timeout: float = 5.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        timeout=timeout,
    )


def _is_test_relpath(rel_norm: str) -> bool:
    base = rel_norm.rsplit("/", 1)[-1]
    return (
        rel_norm.startswith(("tests/", "__tests__/", "test/", "spec/"))
        or "/tests/" in rel_norm
        or "/__tests__/" in rel_norm
        or bool(SKIP_FILE_RE.match(base))
    )


def _collect_changed_files(root: pathlib.Path, base_ref: str | None) -> list[str]:
    specs: list[list[str]] = [
        ["diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        ["diff", "--name-only", "--diff-filter=ACMR"],
        ["ls-files", "--others", "--exclude-standard"],
    ]
    if base_ref:
        specs.insert(0, ["diff", "--name-only", "--diff-filter=ACMR", f"{base_ref}...HEAD"])

    files: list[str] = []
    seen: set[str] = set()
    for spec in specs:
        r = _git(root, spec)
        if r.returncode != 0:
            continue
        for raw in r.stdout.decode("utf-8", errors="replace").splitlines():
            rel = raw.strip().replace("\\", "/")
            if not rel or rel in seen:
                continue
            parts_low = {p.lower() for p in rel.split("/")[:-1]}
            if parts_low & SKIP_DIRS:
                continue
            seen.add(rel)
            files.append(rel)
    return files


def _check_bytes_bom(raw: bytes) -> str | None:
    if raw.startswith(b"\xef\xbb\xbf"):
        return "contains UTF-8 BOM (\\xef\\xbb\\xbf)"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "contains UTF-16 BOM"
    return None


def _detect_gbk_roundtrip_mojibake(line: str) -> str | None:
    for m in NON_ASCII_CHUNK_RE.finditer(line):
        ch = m.group(0)[:300]
        n = len(ch)
        for i in range(0, n - 2):
            for w in (3, 4, 6):
                j = i + w
                if j > n:
                    continue
                sub = ch[i:j]
                if "\ufffd" in sub:
                    continue
                try:
                    raw = sub.encode("gb18030")
                    if len(raw) < 6 or len(raw) % 3 != 0:
                        continue
                    dec = raw.decode("utf-8")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    continue
                if len(dec) >= 2 and all(
                    ("\u3000" <= c <= "\u9fff") or ("\uff00" <= c <= "\uffef") or ("\u2000" <= c <= "\u206f")
                    for c in dec
                ):
                    return f"{sub} -> {dec}"
    return None


def _find_mojibake_issue(text: str, rel: str, scope: str) -> str | None:
    for line in text.splitlines():
        if ALLOW_MOJIBAKE_MARK in line:
            continue
        if "\ufffd" in line:
            return f"{rel}: U+FFFD replacement character in {scope}"
        if re.search(r"[\u4e00-\u9fff]\?{3,}|\?{3,}[\u4e00-\u9fff]", line):
            return f"{rel}: CJK-adjacent ??? mojibake in {scope}"
        if GBK_MOJIBAKE_RE.search(line):
            return f"{rel}: UTF-8-to-GBK double-encoding mojibake in {scope}"
        rt = _detect_gbk_roundtrip_mojibake(line)
        if rt:
            return f"{rel}: UTF-8-to-GBK roundtrip mojibake ({rt}) in {scope}"
    return None


def _check_diff_added_lines(root: pathlib.Path, base_ref: str | None) -> tuple[list[str], list[str], list[str], list[str], list[str]]:
    mojibake_errs: list[str] = []
    conflict_errs: list[str] = []
    integrity_errs: list[str] = []
    swallow_warns: list[str] = []
    assert_stats: dict[str, dict[str, int | bool]] = {}
    specs = [["diff", "--cached", "-U8"], ["diff", "-U8"]]
    if base_ref:
        specs.insert(0, ["diff", "-U8", f"{base_ref}...HEAD"])

    for spec in specs:
        r = _git(root, spec)
        if r.returncode != 0:
            continue
        cur_file = ""
        cur_norm = ""
        is_test = False
        excl_depth = 0
        for raw in r.stdout.decode("utf-8", errors="replace").splitlines():
            if raw.startswith("diff --git "):
                excl_depth = 0
                continue
            if raw.startswith("+++ "):
                target = raw[4:].strip().strip('"')
                cur_file = target[2:] if target.startswith("b/") else ("" if target == "/dev/null" else target)
                cur_norm = cur_file.replace("\\", "/").lower()
                is_test = bool(cur_file) and _is_test_relpath(cur_norm)
                excl_depth = 0
                continue
            if raw.startswith("@@ "):
                excl_depth = 0
                continue
            if raw.startswith(" ") and is_test:
                ctx = raw[1:]
                delta = ctx.count("[") + ctx.count("{") + ctx.count("(") - ctx.count("]") - ctx.count("}") - ctx.count(")")
                if excl_depth > 0:
                    excl_depth = max(0, excl_depth + delta)
                elif EXCLUSION_HEADER_RE.search(ctx) and delta > 0:
                    excl_depth = delta
                continue
            if raw.startswith("-") and not raw.startswith("---") and is_test and cur_file:
                removed = raw[1:]
                if ASSERT_LINE_RE.search(removed):
                    st = assert_stats.setdefault(cur_file, {"removed": 0, "added": 0, "exempt": False})
                    st["removed"] = int(st["removed"]) + 1
                continue
            if not raw.startswith("+") or raw.startswith("+++") or not cur_file:
                continue
            added = raw[1:]
            if re.match(r"^(?:<{7}(?:\s|$)|={7}$|>{7}(?:\s|$))", added):
                conflict_errs.append(f"{cur_file}: conflict marker found")
                continue
            issue = _find_mojibake_issue(added, cur_file, "added diff")
            if issue:
                mojibake_errs.append(issue)
            if ALLOW_SKIP_MARK not in added:
                if is_test and TEST_SKIP_RE.search(added):
                    integrity_errs.append(f"{cur_file}: added test skip/ignore marker without {ALLOW_SKIP_MARK}")
                elif cur_norm.endswith((".ts", ".tsx")) and TS_NOCHECK_RE.search(added):
                    integrity_errs.append(f"{cur_file}: added @ts-nocheck without {ALLOW_SKIP_MARK}")
            if is_test:
                st = assert_stats.setdefault(cur_file, {"removed": 0, "added": 0, "exempt": False})
                if ASSERT_LINE_RE.search(added):
                    st["added"] = int(st["added"]) + 1
                if ALLOW_ASSERT_DROP_MARK in added or ALLOW_SKIP_MARK in added:
                    st["exempt"] = True
                stripped = added.lstrip()
                is_comment = stripped.startswith(("#", "//", "/*", "*"))
                in_excl_before = excl_depth > 0
                delta = added.count("[") + added.count("{") + added.count("(") - added.count("]") - added.count("}") - added.count(")")
                is_excl_header = bool(EXCLUSION_HEADER_RE.search(added))
                is_excl_mutate = bool(EXCLUSION_MUTATE_RE.search(added))
                if not is_comment and ALLOW_EXCLUSION_MARK not in added:
                    if (in_excl_before and EXCLUSION_QUOTED_ITEM_RE.search(added)) or is_excl_mutate or (is_excl_header and EXCLUSION_QUOTED_ITEM_RE.search(added)):
                        integrity_errs.append(f"{cur_file}: added test exclusion-list entry without {ALLOW_EXCLUSION_MARK}")
                if excl_depth > 0:
                    excl_depth = max(0, excl_depth + delta)
                elif is_excl_header and delta > 0:
                    excl_depth = delta
            if not is_test and ALLOW_EMPTY_CATCH_MARK not in added:
                if cur_norm.endswith((".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte")) and EMPTY_CATCH_RE.search(added):
                    swallow_warns.append(f"{cur_file}: empty catch block may swallow errors (annotate {ALLOW_EMPTY_CATCH_MARK} if intentional)")
                elif cur_norm.endswith(".py") and PY_EXCEPT_PASS_RE.search(added):
                    swallow_warns.append(f"{cur_file}: bare except: pass may swallow errors (annotate {ALLOW_EMPTY_CATCH_MARK} if intentional)")

    assert_warns: list[str] = []
    for fpath, st in assert_stats.items():
        if not (root / fpath).is_file():
            continue
        if int(st["removed"]) > 0 and int(st["added"]) == 0 and not st["exempt"]:
            assert_warns.append(
                f"{fpath}: removed {st['removed']} assertion(s) with 0 added (annotate {ALLOW_ASSERT_DROP_MARK} if intentional)"
            )
    return mojibake_errs, conflict_errs, integrity_errs, swallow_warns, assert_warns


def _find_local_bin(root: pathlib.Path, name: str) -> str | None:
    exe_names = (f"{name}.cmd", name) if os.name == "nt" else (name,)
    for sub in (".", "frontend", "web"):
        for exe in exe_names:
            cand = root / sub / "node_modules" / ".bin" / exe
            if cand.is_file():
                return str(cand)
    return None


def verify_repo(project_dir: str = ".", base_ref: str | None = None) -> dict:
    root = pathlib.Path(project_dir).resolve()
    top = _git(root, ["rev-parse", "--show-toplevel"])
    if top.returncode != 0:
        return {
            "ok": False,
            "project_root": str(root),
            "error": "Not a git repository",
            "checks": {},
        }
    repo_root = pathlib.Path(top.stdout.decode("utf-8", errors="ignore").strip())
    changed = _collect_changed_files(repo_root, base_ref)

    checks: dict[str, dict] = {}

    # 1. UTF-8, BOM & mojibake (all changed text & test files + diff added lines)
    moj_errs, conf_errs, integ_errs, swallow_warns, assert_warns = _check_diff_added_lines(repo_root, base_ref)
    for rel in changed:
        fpath = repo_root / rel
        if not fpath.is_file() or fpath.stat().st_size > 500_000:
            continue
        if fpath.suffix.lower() in TEXT_EXTS:
            raw_bytes = fpath.read_bytes()
            bom_err = _check_bytes_bom(raw_bytes)
            if bom_err:
                moj_errs.append(f"{rel}: {bom_err}")
                continue
            try:
                raw_text = raw_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                moj_errs.append(f"{rel}: invalid UTF-8 ({exc.reason})")
                continue
            issue = _find_mojibake_issue(raw_text, rel, "file content")
            if issue:
                moj_errs.append(issue)
    moj_errs = list(dict.fromkeys(moj_errs))
    checks["utf8_and_mojibake"] = {"status": "failed" if moj_errs else "passed", "errors": moj_errs}

    # 2. Conflicts & git diff --check
    for spec in (["diff", "--cached", "--check"], ["diff", "--check"]):
        rc_chk = _git(repo_root, spec)
        if rc_chk.returncode != 0:
            for ln in rc_chk.stdout.decode("utf-8", errors="replace").splitlines():
                if ln.strip():
                    conf_errs.append(ln.strip())
    conf_errs = list(dict.fromkeys(conf_errs))
    checks["conflicts_and_whitespace"] = {"status": "failed" if conf_errs else "passed", "errors": conf_errs}

    # 3. Language compile / fast lint (+ JSON syntax + local oxlint)
    lang_errs: list[str] = []
    lang_notes: list[str] = []
    py_files = [repo_root / r for r in changed if r.lower().endswith(".py") and (repo_root / r).is_file()]
    json_files = [repo_root / r for r in changed if r.lower().endswith(".json") and (repo_root / r).is_file()]
    js_ts_files = [repo_root / r for r in changed if r.lower().endswith((".ts", ".tsx", ".js", ".jsx")) and (repo_root / r).is_file()]
    go_changed = any(r.lower().endswith(".go") for r in changed)
    ts_changed = any(r.lower().endswith((".ts", ".tsx")) for r in changed)

    for py_p in py_files:
        if py_p.stat().st_size > 500_000:
            continue
        rel = str(py_p.relative_to(repo_root)).replace("\\", "/")
        try:
            src = py_p.read_bytes().decode("utf-8")
            compile(src, rel, "exec")
        except SyntaxError as exc:
            lang_errs.append(f"{rel}:{exc.lineno}: Python SyntaxError ({exc.msg})")
        except UnicodeDecodeError:
            pass

    for j_p in json_files:
        if j_p.stat().st_size > 500_000:
            continue
        rel = str(j_p.relative_to(repo_root)).replace("\\", "/")
        try:
            json.loads(j_p.read_bytes().decode("utf-8"))
        except json.JSONDecodeError as exc:
            lang_errs.append(f"{rel}:{exc.lineno}: invalid JSON ({exc.msg})")
        except UnicodeDecodeError:
            pass

    ruff_bin = shutil.which("ruff")
    if ruff_bin and py_files and any((repo_root / c).is_file() for c in ("pyproject.toml", "ruff.toml", ".ruff.toml")):
        rr = subprocess.run(
            [ruff_bin, "check", "--preview", "--quiet", "--select", "E9,F63,F7,F82,E303,W391", *[str(p) for p in py_files]],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10.0,
        )
        if rr.returncode != 0:
            lang_errs.extend(ln.strip() for ln in rr.stdout.splitlines()[:5] if ln.strip())
    elif py_files:
        lang_notes.append("ruff check skipped (no tool or ruff config)")

    oxlint_bin = _find_local_bin(repo_root, "oxlint")
    if oxlint_bin and js_ts_files:
        ol = subprocess.run(
            [oxlint_bin, *[str(p) for p in js_ts_files]],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20.0,
        )
        if ol.returncode != 0:
            lang_errs.extend(ln.strip() for ln in (ol.stdout or ol.stderr).splitlines()[:5] if ln.strip())

    if go_changed:
        go_bin = shutil.which("go")
        go_dir = repo_root / "backend" if (repo_root / "backend" / "go.mod").is_file() else repo_root
        if go_bin and (go_dir / "go.mod").is_file():
            gr = subprocess.run(
                [go_bin, "vet", "./..."],
                cwd=str(go_dir),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30.0,
            )
            if gr.returncode != 0:
                lang_errs.extend(ln.strip() for ln in (gr.stderr or gr.stdout).splitlines()[:5] if ln.strip())
        else:
            lang_notes.append("go vet skipped (go toolchain or go.mod absent)")

    if ts_changed:
        tsc_bin = _find_local_bin(repo_root, "tsc") or shutil.which("tsc")
        ts_dir = None
        for cand in (repo_root, repo_root / "frontend", repo_root / "web"):
            if (cand / "tsconfig.json").is_file():
                ts_dir = cand
                break
        if tsc_bin and ts_dir:
            tr = subprocess.run(
                [tsc_bin, "--noEmit"],
                cwd=str(ts_dir),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30.0,
            )
            if tr.returncode != 0:
                lang_errs.extend(ln.strip() for ln in (tr.stdout or tr.stderr).splitlines()[:5] if ln.strip())
        else:
            lang_notes.append("tsc --noEmit skipped (tsc or tsconfig.json absent)")

    lang_status = "failed" if lang_errs else ("passed" if (py_files or json_files or go_changed or js_ts_files) else "skipped")
    checks["compile_and_lint"] = {"status": lang_status, "errors": lang_errs, "notes": lang_notes}

    # 4. Frontend bundle sync check
    fe_errs: list[str] = []
    fe_src = any(
        re.match(r"^(?:frontend|web)/src/.*\.(?:ts|tsx|js|jsx|css|scss|vue|svelte)$", r, re.I)
        for r in changed
    )
    if fe_src:
        ls = _git(repo_root, ["ls-files", "backend/static/console", "backend/static/assets", "static/dist"])
        tracked_bundles = [
            ln.strip() for ln in ls.stdout.decode("utf-8", errors="ignore").splitlines()
            if ln.strip().lower().endswith((".js", ".css", ".mjs"))
        ]
        if tracked_bundles and not any(
            r.lower().startswith(("backend/static/console/", "backend/static/assets/", "static/dist/"))
            for r in changed
        ):
            fe_errs.append("frontend/web src modified while tracked static bundle directories were not updated")
    checks["frontend_bundle_sync"] = {"status": "failed" if fe_errs else "passed", "errors": fe_errs}

    # 5. Audit artifact clutter check
    clutter_errs: list[str] = []
    for r in changed:
        r_low = r.lower()
        base = r_low.rsplit("/", 1)[-1]
        if (
            base.startswith("sha256sums")
            or r_low.startswith(("docs/reports/", "evidence/"))
            or "/docs/reports/" in r_low
            or "/evidence/" in r_low
            or re.match(r"^(?:report|evidence|status|acceptance|signoff)-.*\.md$", base)
        ):
            clutter_errs.append(f"{r}: forbidden audit artifact / process report")
    checks["audit_artifacts"] = {"status": "failed" if clutter_errs else "passed", "errors": clutter_errs}

    # 6. Anti-reward-hacking test integrity check (no unannotated new test skips / @ts-nocheck)
    integ_errs = list(dict.fromkeys(integ_errs))
    checks["test_integrity"] = {"status": "failed" if integ_errs else "passed", "errors": integ_errs}

    # 7. Non-blocking error-swallowing risk warning (empty catch / bare except: pass)
    swallow_warns = list(dict.fromkeys(swallow_warns))
    checks["error_swallowing_risks"] = {"status": "warn" if swallow_warns else "passed", "warnings": swallow_warns}

    # 8. Non-blocking assertion-retention warning (removed assertions without replacements in modified test files)
    assert_warns = list(dict.fromkeys(assert_warns))
    checks["assertion_retention"] = {"status": "warn" if assert_warns else "passed", "warnings": assert_warns}

    ok = all(v["status"] != "failed" for v in checks.values())
    return {
        "ok": ok,
        "project_root": str(repo_root),
        "changed_files_count": len(changed),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pre-review / pre-commit mechanical quality verification.")
    parser.add_argument("project_dir", nargs="?", default=".", help="Git repository path (default: .)")
    parser.add_argument("--base", default="", help="Optional base git ref to include committed branch diff")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    args = parser.parse_args(argv)

    res = verify_repo(args.project_dir, args.base or None)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        tag = "READY" if res["ok"] else "BLOCKED"
        print(f"[VERIFY-READY] {tag} ({res.get('changed_files_count', 0)} changed files in {res['project_root']})")
        for name, info in res.get("checks", {}).items():
            print(f"  - {name}: {info['status']}")
            for err in info.get("errors", []):
                print(f"      * {err}")
            for warn in info.get("warnings", []):
                print(f"      ! {warn}")
            for note in info.get("notes", []):
                print(f"      note: {note}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
