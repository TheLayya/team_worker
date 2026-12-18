#!/usr/bin/env python3
"""Unified PreToolUse, PostToolUse, and SessionStart/SubagentStart guard for Claude, Codex, and Antigravity."""
from __future__ import annotations

import json
import os
import pathlib
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile

BOT_ROOT_WHITELIST = {"soul.md", "memory.md", "agents.md", "claude.md", "gemini.md", "readme.md"}
WRITE_TOOLS = {
    "write", "edit", "multiedit",
    "write_file", "edit_file", "apply_patch",
    "write_to_file", "replace_file_content", "multi_replace_file_content",
}

SKIP_DIRS = {
    ".git", "node_modules", "dist", "build", "out", "vendor",
    "venv", ".venv", "__pycache__", "coverage", ".next", "target",
    "tests", "__tests__", "spec", "migrations", ".pytest_cache", ".ruff_cache",
}
SRC_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs"}
TEXT_CHECK_EXTS = SRC_EXTS | {".md", ".json", ".toml", ".yaml", ".yml", ".css", ".scss", ".html", ".sh", ".sql", ".vue", ".svelte"}
SKIP_FILE_RE = re.compile(r"^(?:test_.*|.*(?:_test|\.test|\.spec|\.gen|\.min|\.d)\.[a-z]+)$", re.I)
DEF_RE = re.compile(
    r"^(?:"
    r"async\s+def\s+|def\s+|class\s+|"
    r"func\s+(?:\([^)]+\)\s*)?|"
    r"export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|type|interface)\s+|"
    r"pub\s+(?:async\s+)?(?:fn|struct|enum|trait)\s+"
    r")([A-Za-z_][A-Za-z0-9_]*)",
    re.M,
)

UNIVERSAL_INJECTION = (
    "[TEAM-GUARD] 工程执行红线：\n"
    "1. 直接在目标工作区改代码并跑项目原生测试（pytest / go test / npm test / playwright），"
    "严禁生成 SHA256SUMS、docs/reports/、evidence/ 过程报告或跑 dispatch_check / evidence_lint；\n"
    "2. 先查复用，按职责拆深模块与窄接口（不按行数硬拆，不造纯透传 helper，有两个真实实现或外部边界才建接缝），提交前自简化 Diff；\n"
    "3. git commit 已启用机检硬闸门（阻断语法/冲突/UTF-8乱码/前端静态产物过期）；"
    "代码改动过 1 轮独立 Diff 评审后由作者本人直接合主并清工作区，<=10 行明确修复就地补齐；\n"
    "4. 涉及 UI 改动须真浏览器实点并附截图，发布/配置改动须跑真实公网烟测与包版本核对，数据切流必走停写与增量对账；"
    "严禁绕过应用层直接裸写数据库加密或鉴权字段；排查先用 <=60s 只读查询再决定是否拉大文件；\n"
    "5. 明显缺陷、已批准未接齐缺口与被替代的旧代码由团队自主清零（建新必拆旧），不推给客户排序。"
)

ORCA_ENGINEER_INJECTION = (
    "\n6. 常驻工程师 Bot 接单后直接在目标工作区干活，"
    "严禁再调 worker-start 套娃或另建子事项，也不得在 Bot 家目录根目录留临时草稿。"
)

REASON_NESTING = (
    "[TEAM-GUARD] 禁止三层套娃：常驻工程师 Bot 必须直接在目标工作区读写代码与跑测试，"
    "严禁再调 worker-start 起子代理（临时旁路请设 TEAM_GUARD=off）。"
)
REASON_RITUAL = (
    "[TEAM-GUARD] 禁止形式审计仪式（dispatch_check / evidence_lint / SHA256SUMS 封签 / docs/reports 过程报告）。"
    "请直接运行项目原生测试（pytest/go test/npm test/playwright）并汇报真实结果。"
)
REASON_BOT_ROOT_DRAFT = (
    "[TEAM-GUARD] 禁止在 Bot 家目录根目录遗留临时草稿/报告文件。"
    "发信请走 stdin（--body-file -），笔记放 memory/，临时物放系统临时目录（$TMPDIR / %TEMP%）。"
)
REASON_CTRL_CHAR = (
    "[TEAM-GUARD] 检测到命令中含有疑似反斜杠转义破坏的控制字符（如 \\b / \\a），"
    "请改用 --body-file - 或 --text-file - 从标准输入传入 UTF-8 文本，避免消息被截断/吃字。"
)
REASON_RAW_DB_SECRET = (
    "[TEAM-GUARD] 禁止用 sqlite3/psql/mysql 直接裸写 secret_cipher/key_ciphertext/password_hash 等加密或鉴权字段；"
    "请调用应用自身的加密封装 CLI/API，确需紧急维护请显式设 TEAM_GUARD=off。"
)
REASON_CTRL_TECH_DEBT = (
    "[TEAM-GUARD] 禁止把内部工程排期、合并顺序、分支选择或显性缺陷清零问题挂 Needs you 反问客户；"
    "请带团队按工程原则自主决策推进，仅保留业务取舍、界面终验、生产写入授权与费用账号给客户。"
)


def _norm_posix(raw_path: str) -> str:
    if not raw_path or not raw_path.strip():
        return ""
    cleaned = raw_path.replace("\\", "/").strip()
    return posixpath.normpath(cleaned).lower()


def _resolve_norm_path(raw_path: str, cwd: str) -> str:
    if not raw_path or not raw_path.strip():
        return ""
    s = raw_path.replace("\\", "/").strip()
    is_abs = s.startswith("/") or bool(re.match(r"^[A-Za-z]:/", s))
    if cwd and not is_abs:
        base = cwd.replace("\\", "/").strip().rstrip("/")
        return _norm_posix(f"{base}/{s}")
    return _norm_posix(s)


def _resolve_fs_path(raw_path: str, cwd: str) -> pathlib.Path | None:
    if not raw_path or not raw_path.strip():
        return None
    p = pathlib.Path(raw_path.strip())
    if not p.is_absolute() and cwd:
        p = pathlib.Path(cwd) / p
    return p


def _load_config() -> dict:
    cfg_env = os.environ.get("TEAM_GUARD_CONFIG", "").strip()
    cfg_path = pathlib.Path(cfg_env) if cfg_env else pathlib.Path(__file__).resolve().parent / "config.json"
    try:
        if not cfg_path.is_file():
            return {}
        data = json.loads(cfg_path.read_text(encoding="utf-8", errors="ignore"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _detect_orca_bot(raw_cwd: str) -> tuple[str, pathlib.Path | None]:
    if not raw_cwd or not raw_cwd.strip():
        return "", None
    s = raw_cwd.replace("\\", "/").strip().rstrip("/")
    m = re.match(r"^((?:.*?/)?\.orca/bots/([^/]+))(?:/.*)?$", s, re.I)
    if not m:
        return "", None
    return m.group(2).lower(), pathlib.Path(m.group(1))


def _is_controller_bot(bot_name: str, bot_root: pathlib.Path | None, config: dict) -> bool:
    ctrl = config.get("controller_bots")
    if isinstance(ctrl, list):
        return bot_name in {str(x).strip().lower() for x in ctrl if isinstance(x, str) and x.strip()}
    if bot_root is not None:
        soul_path = bot_root / "SOUL.md"
        try:
            if soul_path.is_file():
                soul_txt = soul_path.read_text(encoding="utf-8", errors="ignore")
                return bool(re.search(r"\bcontroller\b", soul_txt, re.I))
        except OSError:
            pass
    return False


def _is_orca_engineer_cwd(raw_cwd: str, config: dict) -> bool:
    bot_name, bot_root = _detect_orca_bot(raw_cwd)
    if not bot_name:
        return False
    return not _is_controller_bot(bot_name, bot_root, config)


def _temp_prefixes() -> tuple[str, ...]:
    candidates = [
        tempfile.gettempdir(),
        os.environ.get("TMPDIR", ""),
        os.environ.get("TEMP", ""),
        os.environ.get("TMP", ""),
        "/tmp",
        "/var/tmp",
        "/private/tmp",
    ]
    prefixes: list[str] = []
    for raw in candidates:
        norm = _norm_posix(raw)
        if not norm:
            continue
        pref = norm.rstrip("/") + "/"
        if pref not in prefixes:
            prefixes.append(pref)
    return tuple(prefixes)


def _extract_payload(host: str, data: dict) -> tuple[str, str, str, list[str]]:
    if host == "antigravity":
        ws = data.get("workspacePaths") or []
        cwd = data.get("cwd") or (ws[0] if ws else "") or ""
        tc = data.get("toolCall") or {}
        tool = tc.get("name") or ""
        args = tc.get("args") or {}
        if not isinstance(args, dict):
            args = {}
        cmd = str(args.get("CommandLine") or args.get("command") or "")
        paths: list[str] = []
        for k in ("Path", "TargetFile", "file_path", "path"):
            v = args.get(k)
            if isinstance(v, str) and v.strip():
                paths.append(v.strip())
                break
        return cwd, tool, cmd, paths

    cwd = data.get("cwd") or ""
    tool = data.get("tool_name") or data.get("tool") or ""
    ti = data.get("tool_input")
    cmd = ""
    paths = []
    if isinstance(ti, dict):
        cmd = str(ti.get("command") or ti.get("cmd") or "")
        for k in ("file_path", "path", "target_file"):
            v = ti.get(k)
            if isinstance(v, str) and v.strip():
                paths.append(v.strip())
                break
        patch_txt = ti.get("patch") or ti.get("input") or ""
        if not paths and isinstance(patch_txt, str):
            for m in re.finditer(r"^\*\*\* (?:Update|Add|Delete) File:\s*(.+)$", patch_txt, re.M):
                paths.append(m.group(1).strip())
    elif isinstance(ti, str):
        if "apply_patch" in tool.lower():
            for m in re.finditer(r"^\*\*\* (?:Update|Add|Delete) File:\s*(.+)$", ti, re.M):
                paths.append(m.group(1).strip())
        else:
            cmd = ti
    return cwd, tool, cmd, paths


def _is_pure_search_cmd(cmd: str) -> bool:
    s = cmd.strip().lstrip("& ").strip()
    return bool(re.match(r"^(?:rg|grep|fgrep|egrep|findstr|select-string)\b", s, re.I))


def _is_skill_test_cwd(raw_cwd: str) -> bool:
    if not raw_cwd or not raw_cwd.strip():
        return False
    try:
        root = pathlib.Path(raw_cwd)
        if not root.is_dir():
            return False
        return (
            (root / "tests" / "test_dispatch_check.py").exists()
            or (root / "scripts" / "dispatch_check.py").exists()
        )
    except OSError:
        return False


def _is_test_relpath(rel_norm: str) -> bool:
    base = rel_norm.rsplit("/", 1)[-1]
    return (
        rel_norm.startswith(("tests/", "__tests__/", "test/", "spec/"))
        or "/tests/" in rel_norm
        or "/__tests__/" in rel_norm
        or bool(SKIP_FILE_RE.match(base))
    )


GBK_MOJIBAKE_RE = re.compile(
    r"(?:锛[氱氳紝€Œ锛]|銆[傦€]|鐨[勨殑勪€]|鏄[€]|涓[嶅€]|鍙[€]|璇[达疯€]|鎴[戠戝€]|浠[ュ€]|鏈[€]|闇[€]|閲[嶅€])"
)


def _check_text_mojibake(text: str, is_test_file: bool) -> str | None:
    if not is_test_file:
        if "\ufffd" in text:
            return "存在 UTF-8 替换乱码字符 (U+FFFD)"
        if re.search(r"[\u4e00-\u9fff]\?{3,}|\?{3,}[\u4e00-\u9fff]", text):
            return "存在紧邻中文的连续 `???` 编码乱码"
        if GBK_MOJIBAKE_RE.search(text):
            return "存在 UTF-8→GBK 双重编码乱码（请以纯 UTF-8 重写，勿用 GBK 管道/Set-Content）"
    return None


def _run_git(repo_dir: str, args: list[str], timeout: float = 2.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", repo_dir, *args],
        capture_output=True,
        timeout=timeout,
    )


def _resolve_git_repo_dir(raw_cwd: str, cmd: str, match_start: int, opts: str) -> str:
    repo_dir = raw_cwd
    c_matches = re.findall(r'-C\s+(?:"([^"]+)"|\'([^\']+)\'|([^\s;&|]+))', opts)
    if c_matches:
        last = c_matches[-1]
        repo_dir = next((x for x in last if x), raw_cwd)
    else:
        before = cmd[:match_start]
        cd_matches = re.findall(
            r'(?:^|[;&|])\s*(?:cd|pushd|Set-Location)\s+(?:"([^"]+)"|\'([^\']+)\'|([^\s;&|]+))',
            before,
            re.I,
        )
        if cd_matches:
            last_cd = cd_matches[-1]
            cand = next((x for x in last_cd if x), "")
            if cand:
                repo_dir = cand
    if not repo_dir:
        repo_dir = "."
    if raw_cwd and not pathlib.Path(repo_dir).is_absolute():
        repo_dir = str(pathlib.Path(raw_cwd) / repo_dir)
    return repo_dir


def _extract_git_commit_context(raw_cwd: str, cmd: str) -> tuple[str, str] | None:
    m = re.search(
        r"\bgit\b(?P<opts>(?:\s+(?:-C\s+(?:\"[^\"]+\"|'[^']+'|\S+)|--git-dir=\S+|--work-tree=\S+|--no-optional-locks))*)\s+commit\b(?P<tail>[^\n]*)",
        cmd,
        re.I,
    )
    if not m:
        return None
    tail = m.group("tail") or ""
    if re.search(r"--(?:help|dry-run)\b", tail, re.I):
        return None
    repo_dir = _resolve_git_repo_dir(raw_cwd, cmd, m.start(), m.group("opts") or "")
    return repo_dir, tail


def _check_git_commit(raw_cwd: str, cmd: str) -> str | None:
    ctx = _extract_git_commit_context(raw_cwd, cmd)
    if not ctx:
        return None
    repo_dir, tail = ctx

    try:
        top_proc = _run_git(repo_dir, ["rev-parse", "--show-toplevel"], timeout=2.0)
    except Exception:
        return None
    if top_proc.returncode != 0:
        return None
    repo_root = pathlib.Path(top_proc.stdout.decode("utf-8", errors="ignore").strip())
    if not repo_root.is_dir():
        return None

    use_all = bool(re.search(r"(?:^|\s)-(?:[A-Za-z]*a[A-Za-z]*|-all)\b", tail))
    changed_files: list[str] = []
    seen: set[str] = set()
    diff_specs = [["diff", "--cached", "--name-only", "--diff-filter=ACMR"]]
    if use_all:
        diff_specs.append(["diff", "--name-only", "--diff-filter=ACMR"])

    for spec in diff_specs:
        try:
            r = _run_git(str(repo_root), spec, timeout=2.0)
        except Exception:
            continue
        if r.returncode == 0:
            for line in r.stdout.decode("utf-8", errors="replace").splitlines():
                rel = line.strip().replace("\\", "/")
                if rel and rel not in seen:
                    seen.add(rel)
                    changed_files.append(rel)

    if not changed_files:
        return None

    errors: list[str] = []

    # 1. Inspect added lines in staged (+ unstaged if -a) diffs for conflict markers & UTF-8 mojibake
    patch_specs = [["diff", "--cached", "-U0"]]
    if use_all:
        patch_specs.append(["diff", "-U0"])
    for spec in patch_specs:
        try:
            r = _run_git(str(repo_root), spec, timeout=3.0)
        except Exception:
            continue
        if r.returncode != 0:
            continue
        cur_file = ""
        for raw_line in r.stdout.decode("utf-8", errors="replace").splitlines():
            if raw_line.startswith("+++ "):
                target = raw_line[4:].strip()
                cur_file = target[2:] if target.startswith("b/") else ("" if target == "/dev/null" else target)
                continue
            if not raw_line.startswith("+") or raw_line.startswith("+++"):
                continue
            if not cur_file:
                continue
            added = raw_line[1:]
            if re.match(r"^(?:<{7}(?:\s|$)|={7}$|>{7}(?:\s|$))", added):
                errors.append(f"{cur_file}: Diff 新增行包含冲突标记")
                continue
            cur_norm = cur_file.replace("\\", "/").lower()
            mojibake = _check_text_mojibake(added, _is_test_relpath(cur_norm))
            if mojibake:
                errors.append(f"{cur_file}: {mojibake}")

    # 2. Python UTF-8 decode + in-process compile + optional ruff critical rules
    py_paths: list[pathlib.Path] = []
    for rel in changed_files:
        if not rel.lower().endswith(".py"):
            continue
        fpath = repo_root / rel
        raw_bytes: bytes | None = None
        if not use_all:
            try:
                show = _run_git(str(repo_root), ["show", f":{rel}"], timeout=2.0)
                if show.returncode == 0 and len(show.stdout) <= 500_000:
                    raw_bytes = show.stdout
            except Exception:
                pass
        if raw_bytes is None:
            try:
                if fpath.is_file() and fpath.stat().st_size <= 500_000:
                    raw_bytes = fpath.read_bytes()
            except OSError:
                continue
        if raw_bytes is None:
            continue
        try:
            src = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"{rel}: 非法 UTF-8 编码 ({exc.reason})")
            continue
        try:
            compile(src, rel, "exec")
        except SyntaxError as exc:
            errors.append(f"{rel}:{exc.lineno}: Python 语法错误 ({exc.msg})")
        if fpath.is_file() and fpath.stat().st_size <= 500_000:
            py_paths.append(fpath)

    ruff_bin = shutil.which("ruff")
    has_ruff_cfg = any((repo_root / cfg).is_file() for cfg in ("pyproject.toml", "ruff.toml", ".ruff.toml"))
    if ruff_bin and has_ruff_cfg and py_paths:
        try:
            rr = subprocess.run(
                [ruff_bin, "check", "--preview", "--quiet", "--select", "E9,F63,F7,F82,E303,W391", *[str(p) for p in py_paths]],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3.0,
            )
            if rr.returncode != 0:
                diag = [ln.strip() for ln in rr.stdout.splitlines() if ln.strip()][:3]
                if diag:
                    errors.append("Ruff 致命/空行门禁未过: " + " | ".join(diag))
        except Exception:
            pass

    # 3. Frontend source changed while tracked static bundle directories untouched
    fe_src_changed = any(
        re.match(r"^(?:frontend|web)/src/.*\.(?:ts|tsx|js|jsx|css|scss|vue|svelte)$", rel, re.I)
        for rel in changed_files
    )
    if fe_src_changed:
        try:
            ls = _run_git(
                str(repo_root),
                ["ls-files", "backend/static/console", "backend/static/assets", "static/dist"],
                timeout=2.0,
            )
            if ls.returncode == 0:
                tracked_bundles = [
                    ln.strip().replace("\\", "/")
                    for ln in ls.stdout.decode("utf-8", errors="ignore").splitlines()
                    if ln.strip().lower().endswith((".js", ".css", ".mjs"))
                ]
                if tracked_bundles and not any(
                    rel.lower().startswith(("backend/static/console/", "backend/static/assets/", "static/dist/"))
                    for rel in changed_files
                ):
                    errors.append(
                        "改了前端源码但受跟踪的静态构建产物未同步更新，请先 build 再 commit（纯源码提交可设 TEAM_GUARD=off）"
                    )
        except Exception:
            pass

    if errors:
        # Deduplicate while preserving order
        uniq = list(dict.fromkeys(errors))[:5]
        return "[TEAM-GUARD] git commit 前置机检拦截：\n- " + "\n- ".join(uniq)
    return None


def _check_dirty_git_destructive(raw_cwd: str, cmd: str) -> str | None:
    pat = re.compile(
        r"(?:^|[;&|\n]|&&|\|\|)\s*(?:&\s+)?git\b"
        r"(?P<opts>(?:\s+(?:-C\s+(?:\"[^\"]+\"|'[^']+'|\S+)|--git-dir=\S+|--work-tree=\S+|--no-optional-locks))*)"
        r"\s+(?P<subcmd>reset|checkout|restore|clean)\b(?P<tail>[^\n;&|]*)",
        re.I,
    )
    for m in pat.finditer(cmd):
        subcmd = m.group("subcmd").lower()
        tail = m.group("tail") or ""
        if re.search(r"(?:^|\s)(?:--help|-h|--dry-run|-[A-Za-z]*n[A-Za-z]*)(?:\s|$)", tail, re.I):
            continue

        label: str | None = None
        check_untracked = False
        check_ignored = False
        checkout_candidates: list[str] | None = None

        if subcmd == "reset":
            if re.search(r"(?:^|\s)--hard(?:\s|$)", tail, re.I):
                label = "git reset --hard"
        elif subcmd == "restore":
            has_staged = bool(re.search(r"(?:^|\s)(?:--staged|-[A-Za-z]*S[A-Za-z]*)(?:\s|$)", tail))
            has_worktree = bool(re.search(r"(?:^|\s)(?:--worktree|-[A-Za-z]*W[A-Za-z]*)(?:\s|$)", tail))
            if not (has_staged and not has_worktree):
                label = "git restore"
        elif subcmd == "clean":
            if re.search(r"(?:^|\s)(?:--force|-[A-Za-z]*f[A-Za-z]*)(?:\s|$)", tail):
                label = "git clean -f"
                check_untracked = True
                check_ignored = bool(re.search(r"(?:^|\s)-[A-Za-z]*x[A-Za-z]*(?:\s|$)", tail))
        elif subcmd == "checkout":
            if re.search(r"(?:^|\s)-b(?:\s|$)", tail, re.I):
                continue
            if re.search(r"(?:^|\s)(?:--(?:\s|$)|--force(?:\s|$)|-[A-Za-z]*f[A-Za-z]*(?:\s|$)|\.(?:\s|$))", tail):
                label = "git checkout --"
            else:
                checkout_candidates = [
                    tok.strip("\"'").replace("\\", "/")
                    for tok in tail.split()
                    if tok and not tok.startswith("-")
                ]
                if not checkout_candidates:
                    continue
                label = "git checkout"

        if not label:
            continue

        repo_dir = _resolve_git_repo_dir(raw_cwd, cmd, m.start(), m.group("opts") or "")
        try:
            top = _run_git(repo_dir, ["rev-parse", "--show-toplevel"], timeout=2.0)
        except Exception:
            continue
        if top.returncode != 0:
            continue
        repo_root = pathlib.Path(top.stdout.decode("utf-8", errors="ignore").strip())
        if not repo_root.is_dir():
            continue

        status_args = ["status", "--porcelain"]
        if check_ignored:
            status_args.append("--ignored")
        try:
            st = _run_git(str(repo_root), status_args, timeout=2.0)
        except Exception:
            continue
        if st.returncode != 0:
            continue

        status_lines = [ln for ln in st.stdout.decode("utf-8", errors="replace").splitlines() if ln.strip()]
        if not status_lines:
            continue

        if check_untracked:
            has_risk = any(ln.startswith(("?? ", "!! ")) for ln in status_lines)
        else:
            tracked_dirty_paths: list[str] = []
            for ln in status_lines:
                if ln.startswith(("?? ", "!! ")):
                    continue
                p_part = ln[3:].strip().strip('"').replace("\\", "/")
                if " -> " in p_part:
                    p_part = p_part.split(" -> ")[-1].strip().strip('"')
                tracked_dirty_paths.append(p_part)
            if not tracked_dirty_paths:
                has_risk = False
            elif checkout_candidates is not None:
                has_risk = any(
                    cand == dirty or dirty.startswith(cand.rstrip("/") + "/")
                    for cand in checkout_candidates
                    for dirty in tracked_dirty_paths
                )
            else:
                has_risk = True

        if has_risk:
            return (
                f"[TEAM-GUARD] 检测到工作区存在未提交改动，已拦截破坏性命令 `{label}`，"
                "禁止用 reset/checkout/restore/clean 直接抹除他项未提交文件（临时旁路请设 TEAM_GUARD=off）。"
            )
    return None


def _check_command(raw_cwd: str, cmd: str, config: dict) -> str | None:
    if not cmd.strip():
        return None

    # 0. Mangled control characters inside orca CLI invocations (\a / \b from unescaped backslashes)
    if re.search(r"\borca\b", cmd, re.I) and ("\x07" in cmd or "\x08" in cmd):
        return REASON_CTRL_CHAR

    if _is_pure_search_cmd(cmd):
        return None

    # 1. Engineer Bot calling worker-start -> hard deny
    if _is_orca_engineer_cwd(raw_cwd, config):
        if re.search(r"\borca\s+orchestration\s+worker-start\b", cmd, re.I):
            if not re.search(r"--help\b", cmd, re.I):
                return REASON_NESTING

    # 2. Controller Bot trying to push internal engineering order/tech-debt back to owner via Needs you
    bot_name, bot_root = _detect_orca_bot(raw_cwd)
    if bot_name and _is_controller_bot(bot_name, bot_root, config):
        if re.search(r"\borca\s+bot\s+item\s+set\b.*--status\s+needs-you\b", cmd, re.I | re.S):
            if re.search(r"(?:先修哪波|要不要修|合并顺序|用哪个分支|建哪个工作区|拆分方案)", cmd):
                return REASON_CTRL_TECH_DEBT

    # 3. Forbid raw SQL DB writes to encrypted secret/auth columns bypassing app code
    if (
        re.search(r"\b(?:sqlite3|psql|mysql)\b", cmd, re.I)
        and re.search(r"\b(?:update|insert)\b", cmd, re.I)
        and re.search(r"\b(?:secret_cipher|key_ciphertext|password_hash|encrypted_secret)\b", cmd, re.I)
    ):
        return REASON_RAW_DB_SECRET

    # 4. Optional machine-local extra blocked command rules
    extra = config.get("extra_blocked_commands")
    if isinstance(extra, list):
        for item in extra:
            if isinstance(item, str) and item.strip():
                pat, reason = item, "[TEAM-GUARD] 该命令已被本机 team-guard 配置拦截。"
            elif isinstance(item, dict) and isinstance(item.get("pattern"), str) and item["pattern"].strip():
                pat = item["pattern"]
                reason = str(item.get("reason") or "[TEAM-GUARD] 该命令已被本机 team-guard 配置拦截。")
            else:
                continue
            try:
                if re.search(pat, cmd, re.I):
                    return reason
            except re.error:
                continue

    # 5. Formal audit rituals: evidence_lint / dispatch_check / run dispatch / SHA256SUMS generation
    is_test_runner = bool(
        re.search(r"(?:^|\s|-m\s+)(?:pytest|unittest|go\s+test|npm\s+test|vitest|jest|cargo\s+test)\b", cmd, re.I)
    )
    is_skill_repo_test = _is_skill_test_cwd(raw_cwd) and bool(
        re.search(r"(?:tests[\\/]|test_|run(?:\.cmd)?\s+test\b)", cmd, re.I)
    )
    if not (is_test_runner or is_skill_repo_test):
        if re.search(r"(?:^|[/\\\s'\"`])(?:evidence_lint|dispatch_check)\.py\b", cmd, re.I):
            if not re.search(r"--help\b", cmd, re.I):
                return REASON_RITUAL
        if re.search(r"(?:^|[;&|\s'\"`/\\])run(?:\.cmd)?['\"]?\s+dispatch\b", cmd, re.I):
            return REASON_RITUAL

    if re.search(
        r"(?:sha256sum|get-filehash|shasum).*(?:>|out-file|set-content).*?(?:sha256sums|diag_.*sums|manifest)",
        cmd,
        re.I | re.S,
    ):
        return REASON_RITUAL

    # 6. Pre-commit quality gate (syntax, conflicts, mojibake, ruff fatal/blank-lines, stale static bundle)
    commit_err = _check_git_commit(raw_cwd, cmd)
    if commit_err:
        return commit_err

    # 7. Dirty-tree protection against destructive reset / checkout -- / restore / clean -f
    dirty_err = _check_dirty_git_destructive(raw_cwd, cmd)
    if dirty_err:
        return dirty_err

    return None


def _check_write_path(p_norm: str, config: dict) -> str | None:
    if not p_norm:
        return None

    extra_allow = {
        str(x).strip().lower()
        for x in (config.get("allow_bot_root_files") or [])
        if isinstance(x, str) and x.strip()
    }

    m_bot = re.search(r"(?:^|/)\.orca/bots/([^/]+)/([^/]+)$", p_norm)
    if m_bot:
        fname = m_bot.group(2)
        if fname.endswith((".md", ".txt")) and fname not in (BOT_ROOT_WHITELIST | extra_allow):
            return REASON_BOT_ROOT_DRAFT

    if re.search(r"(?:^|/)\.orca/bots/[^/]+/memory/", p_norm):
        return None
    if any(p_norm.startswith(pref) for pref in _temp_prefixes()):
        return None

    basename = p_norm.rsplit("/", 1)[-1]
    if basename.startswith("sha256sums"):
        return REASON_RITUAL
    if p_norm.startswith(("docs/reports/", "evidence/")) or "/docs/reports/" in p_norm or "/evidence/" in p_norm:
        return REASON_RITUAL
    if re.match(r"^(?:report|evidence|status|acceptance|signoff)-.*\.md$", basename):
        return REASON_RITUAL

    return None


def _find_local_node_tool(fpath: pathlib.Path, tool_name: str) -> str | None:
    cur = fpath.parent
    exe_names = (f"{tool_name}.cmd", tool_name) if os.name == "nt" else (tool_name,)
    for _ in range(4):
        for exe in exe_names:
            cand = cur / "node_modules" / ".bin" / exe
            if cand.is_file():
                return str(cand)
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def _autofix_file(fpath: pathlib.Path) -> None:
    if os.environ.get("TEAM_GUARD_AUTOFIX", "").strip().lower() in ("0", "false", "off"):
        return
    ext = fpath.suffix.lower()
    try:
        if ext == ".py":
            ruff_bin = shutil.which("ruff")
            if ruff_bin:
                subprocess.run(
                    [ruff_bin, "check", "--preview", "--fix", "--quiet", "--select", "E303,W391,W291,W292,W293", str(fpath)],
                    capture_output=True,
                    timeout=4.0,
                )
        elif ext == ".go":
            gofmt_bin = shutil.which("gofmt")
            if gofmt_bin:
                subprocess.run([gofmt_bin, "-w", str(fpath)], capture_output=True, timeout=4.0)
        elif ext in (".ts", ".tsx", ".js", ".jsx"):
            biome_bin = _find_local_node_tool(fpath, "biome")
            if biome_bin:
                subprocess.run([biome_bin, "check", "--write", str(fpath)], capture_output=True, timeout=4.0)
                return
            eslint_bin = _find_local_node_tool(fpath, "eslint")
            if eslint_bin:
                subprocess.run([eslint_bin, "--fix", "--quiet", str(fpath)], capture_output=True, timeout=4.0)
    except Exception:
        pass


def _handle_posttool(host: str, data: dict) -> int:
    has_error = bool(data.get("error"))
    tr = data.get("tool_response")
    if isinstance(tr, dict) and tr.get("is_error"):
        has_error = True

    cwd, tool, _cmd, paths = _extract_payload(host, data)
    warnings: list[str] = []

    if not has_error and tool.lower() in WRITE_TOOLS:
        for raw_p in paths:
            fpath = _resolve_fs_path(raw_p, cwd)
            if fpath is None:
                continue
            parts_low = {part.lower() for part in fpath.parts}
            if parts_low & SKIP_DIRS:
                continue
            try:
                if not fpath.is_file() or fpath.stat().st_size > 500_000:
                    continue
            except OSError:
                continue

            _autofix_file(fpath)

            ext = fpath.suffix.lower()
            if ext in TEXT_CHECK_EXTS:
                try:
                    raw_bytes = fpath.read_bytes()
                    txt = raw_bytes.decode("utf-8")
                    p_norm = _resolve_norm_path(str(fpath), cwd)
                    moj = _check_text_mojibake(txt, _is_test_relpath(p_norm))
                    if moj:
                        warnings.append(f"{fpath.name}: {moj}，请立即修复。")
                except UnicodeDecodeError:
                    warnings.append(f"{fpath.name}: 非合法 UTF-8 编码，请立即重写为 UTF-8。")
                except OSError:
                    pass

    if host == "antigravity":
        if warnings:
            msg = "文件已写入，但检测到异常：" + "；".join(warnings)
            print(json.dumps({"overwriteResult": msg}, ensure_ascii=False))
        else:
            print("{}")
        return 0

    if warnings:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PostToolUse",
                        "additionalContext": "[TEAM-GUARD] " + "；".join(warnings),
                    }
                },
                ensure_ascii=False,
            )
        )
    return 0


def _read_capped(path: pathlib.Path, max_chars: int) -> str:
    try:
        if not path.is_file() or path.stat().st_size > 100_000:
            return ""
        txt = path.read_text(encoding="utf-8", errors="ignore").strip()
        if not txt:
            return ""
        if len(txt) > max_chars:
            return txt[:max_chars].rstrip() + "\n..."
        return txt
    except OSError:
        return ""


def _load_project_context(cwd: str) -> str:
    if not cwd:
        return ""
    cwd_norm = _norm_posix(cwd)
    if "/.orca/bots/" in cwd_norm or cwd_norm.startswith(".orca/bots/"):
        return ""
    root = pathlib.Path(cwd)
    if not root.is_dir() or not (root / ".git").exists():
        return ""

    sections: list[str] = []
    agents_txt = _read_capped(root / "AGENTS.md", 1200)
    if agents_txt:
        sections.append(f"[PROJECT-AGENTS]\n{agents_txt}")

    for rel in ("PRODUCT-STATUS.md", "docs/PRODUCT-STATUS.md"):
        status_txt = _read_capped(root / rel, 700)
        if status_txt:
            sections.append(f"[PRODUCT-STATUS]\n{status_txt}")
            break

    return "\n".join(sections)


def _build_code_map(cwd: str) -> str:
    if not cwd:
        return ""
    cwd_norm = _norm_posix(cwd)
    if "/.orca/bots/" in cwd_norm or cwd_norm.startswith(".orca/bots/"):
        return ""
    root = pathlib.Path(cwd)
    if not root.is_dir() or not (root / ".git").exists():
        return ""

    lines: list[str] = []
    files_seen = 0
    total_chars = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith("."))
        for fn in sorted(filenames):
            ext = os.path.splitext(fn)[1].lower()
            if ext not in SRC_EXTS or SKIP_FILE_RE.match(fn):
                continue
            files_seen += 1
            if files_seen > 200:
                break
            fpath = pathlib.Path(dirpath) / fn
            try:
                if fpath.stat().st_size > 150_000:
                    continue
                txt = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            syms = []
            for m in DEF_RE.finditer(txt):
                name = m.group(1)
                if not name.startswith("_") and name not in syms:
                    syms.append(name)
                if len(syms) >= 8:
                    break
            if syms:
                rel = os.path.relpath(fpath, root).replace("\\", "/")
                row = f"- {rel}: {', '.join(syms)}"
                if total_chars + len(row) + 1 > 1100:
                    return "\n".join(lines)
                lines.append(row)
                total_chars += len(row) + 1
        if files_seen > 200:
            break
    return "\n".join(lines)


def _emit_pretool(host: str, deny_reason: str | None) -> int:
    if host == "antigravity":
        if deny_reason:
            print(json.dumps({"decision": "deny", "reason": deny_reason}, ensure_ascii=False))
        else:
            print('{"decision":"allow"}')
        return 0
    if deny_reason:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": deny_reason,
                    }
                },
                ensure_ascii=False,
            )
        )
    return 0


def _emit_inject(host: str, event: str, text: str) -> int:
    if host == "antigravity":
        print(
            json.dumps(
                {"injectSteps": [{"systemMessage": {"systemMessage": text}}]},
                ensure_ascii=False,
            )
        )
    else:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": event,
                        "additionalContext": text,
                    }
                },
                ensure_ascii=False,
            )
        )
    return 0


def main(argv: list[str]) -> int:
    host = argv[1].lower() if len(argv) > 1 else "claude"
    event = argv[2] if len(argv) > 2 else "PreToolUse"

    if os.environ.get("TEAM_GUARD", "").strip().lower() in ("0", "false", "off"):
        if host == "antigravity":
            if event == "PreToolUse":
                print('{"decision":"allow"}')
            elif event == "PostToolUse":
                print("{}")
        return 0

    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    data = json.loads(raw) if raw.strip() else {}
    if not isinstance(data, dict):
        data = {}

    if event == "PostToolUse":
        return _handle_posttool(host, data)

    config = _load_config()
    cwd, tool, cmd, paths = _extract_payload(host, data)

    if event == "PreToolUse":
        deny_reason = _check_command(cwd, cmd, config)
        if not deny_reason and tool.lower() in WRITE_TOOLS:
            for p in paths:
                deny_reason = _check_write_path(_resolve_norm_path(p, cwd), config)
                if deny_reason:
                    break
        return _emit_pretool(host, deny_reason)

    if event in ("SessionStart", "SubagentStart"):
        parts = [UNIVERSAL_INJECTION + (ORCA_ENGINEER_INJECTION if _is_orca_engineer_cwd(cwd, config) else "")]
        proj_ctx = _load_project_context(cwd)
        if proj_ctx:
            parts.append(proj_ctx)
        cmap = _build_code_map(cwd)
        if cmap:
            parts.append(f"[CODEBASE-MAP]\n{cmap}")
        return _emit_inject(host, event, "\n".join(parts))

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Exception:
        host_arg = sys.argv[1].lower() if len(sys.argv) > 1 else "claude"
        if host_arg == "antigravity":
            print("{}")
        sys.exit(0)
