#!/usr/bin/env python3
"""Unified PreToolUse, PostToolUse, SessionStart/SubagentStart guard, and local telemetry CLI."""
from __future__ import annotations

import datetime
import json
import os
import pathlib
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import time

BOT_ROOT_WHITELIST = {"soul.md", "memory.md", "agents.md", "claude.md", "gemini.md", "readme.md"}
WRITE_TOOLS = {
    "write", "edit", "multiedit",
    "write_file", "edit_file", "apply_patch",
    "write_to_file", "replace_file_content", "multi_replace_file_content",
}

SKIP_DIRS = {
    ".git", "node_modules", "dist", "build", "out", "vendor",
    "venv", ".venv", "__pycache__", "coverage", ".next", "target",
    ".pytest_cache", ".ruff_cache",
}
CODEMAP_SKIP_DIRS = SKIP_DIRS | {"tests", "__tests__", "spec", "migrations"}
SRC_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs"}
TEXT_CHECK_EXTS = SRC_EXTS | {".md", ".json", ".toml", ".yaml", ".yml", ".css", ".scss", ".html", ".sh", ".sql", ".vue", ".svelte"}
PS_WRITE_EXTS_PAT = "|".join(re.escape(e.lstrip(".")) for e in sorted(TEXT_CHECK_EXTS | {".mjs", ".cjs"}))
PS_FILE_WRITE_RE = re.compile(
    r"(?:^|[;&|\n]|&&|\|\|)\s*(?:&\s+)?(?P<cmdlet>Set-Content|Out-File|Add-Content)\b(?P<tail>[^\n;&|]*)",
    re.I,
)
PS_TARGET_EXT_RE = re.compile(rf"\.(?:{PS_WRITE_EXTS_PAT})(?:['\"\s;|&)>]|$)", re.I)

ALLOW_MOJIBAKE_MARK = "team-guard: allow-mojibake"
ALLOW_SKIP_MARK = "team-guard: allow-skip"
ALLOW_EXCLUSION_MARK = "team-guard: allow-exclusion"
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
TS_NOCHECK_RE = re.compile(r"//\s*@ts-nocheck\b")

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
    "0. 先按「规模/清晰度 × 风险（Size × Stakes）」定路线：需求明确且低风险的小改/单文件脚本走「直办」（直接改完自验，禁起子代理/上团队/写规格书）；单一能力、根因未明 Bug 或碰鉴权/资金/迁库/删除级联/线上写/共享契约的高风险改动（哪怕仅 2 行）走「单人聚焦」闭环+独立 Diff 评审；仅存在 2+ 个无共享状态独立子域或大型多端/切流上线才按需拉「多岗团队」；途中发现隐雷或范围扩大立刻停下明说升档；\n"
    "1. 直接在目标工作区改代码并跑项目原生测试（pytest / go test / npm test / playwright），"
    "严禁生成 SHA256SUMS、docs/reports/、evidence/ 过程报告或跑 dispatch_check / evidence_lint；\n"
    "2. 先查复用，按职责拆深模块与窄接口（不按行数硬拆，不造纯透传 helper，有两个真实实现或外部边界才建接缝），提交前自简化 Diff；\n"
    "3. git commit 已启用机检硬闸门（阻断语法/冲突/BOM/UTF-8与GBK乱码/新增测试skip/前端静态产物过期）与防 --no-verify/强推；"
    "代码改动过 1 轮轻量 Diff/契约异构评审（评审禁重跑重型浏览器套件；复用评审会话须严格按本单 Diff 与范围独立判责，不沿用前单禁改清单）后由作者本人直接合主并清工作区，<=10 行明确修复就地补齐；\n"
    "4. UI 改动须在真浏览器同时点测桌面与移动端（390x844）弹窗/抽屉可见性与热更新新包生效，"
    "状态类产品大版本签收前须克隆真实数据至隔离容器，按 1280/1440 桌面与 390x844 移动端全按钮点穿增删改与到期/离线资源清理，断言零 4xx/5xx 与零控制台报错；"
    "核心功能交工前必跑真实用户端到端链路，多源或目标侧抓包确认前不甩锅外部防火墙；排查先用 <=60s 只读查询，优先复用本机缓存而非重装依赖；严禁绕过应用层直接裸写数据库加密或鉴权字段；\n"
    "5. 明显缺陷、已批准未接齐缺口与被替代的旧代码由团队自主清零（建新必拆旧），不推给客户排序；\n"
    "6. 动手前按任务激活已装工程 Skill（0→1 开局 `greenfield-bootstrap`、规格 `spec-before-code`、异步/集成 `async-integration-craft`、红绿 `tdd-vertical`、排障 `systematic-debugging`、UI `frontend-ui-craft`、真机 `real-browser-qa`、评审 `bug-hunting-review`、拆迁/迁移 `safe-migration-cleanup`、上线 `production-shipping`、复利沉淀 `compound-learning`）。"
)

ORCA_ENGINEER_INJECTION = (
    "\n7. 常驻工程师 Bot 接单后直接在目标工作区干活，"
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
NON_ASCII_CHUNK_RE = re.compile(r"[^\x00-\x7f]{3,}")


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


def _check_bytes_bom(raw: bytes) -> str | None:
    if raw.startswith(b"\xef\xbb\xbf"):
        return "文件包含 UTF-8 BOM (\\xef\\xbb\\xbf)，请改写为无 BOM 纯 UTF-8"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "文件包含 UTF-16 BOM，请改写为无 BOM 纯 UTF-8"
    return None


def _check_text_mojibake(text: str) -> str | None:
    for line in text.splitlines():
        if ALLOW_MOJIBAKE_MARK in line:
            continue
        if "\ufffd" in line:
            return "存在 UTF-8 替换乱码字符 (U+FFFD)"
        if re.search(r"[\u4e00-\u9fff]\?{3,}|\?{3,}[\u4e00-\u9fff]", line):
            return "存在紧邻中文的连续 `???` 编码乱码"
        if GBK_MOJIBAKE_RE.search(line):
            return "存在 UTF-8→GBK 双重编码乱码（请以纯 UTF-8 重写，勿用 GBK 管道/Set-Content）"
        rt = _detect_gbk_roundtrip_mojibake(line)
        if rt:
            return f"疑似存在 UTF-8→GBK 双重编码乱码（{rt}，请以纯 UTF-8 重写或标注 {ALLOW_MOJIBAKE_MARK}）"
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
    return _check_staged_commit(repo_root, use_all=use_all)


def _check_staged_commit(repo_root: pathlib.Path, use_all: bool = False) -> str | None:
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

    # 1. Inspect added lines in staged (+ unstaged if -a) diffs for conflicts, mojibake, test-skip, and fake exclusions
    patch_specs = [["diff", "--cached", "-U8"]]
    if use_all:
        patch_specs.append(["diff", "-U8"])
    for spec in patch_specs:
        try:
            r = _run_git(str(repo_root), spec, timeout=3.0)
        except Exception:
            continue
        if r.returncode != 0:
            continue
        cur_file = ""
        cur_norm = ""
        is_test = False
        excl_depth = 0
        for raw_line in r.stdout.decode("utf-8", errors="replace").splitlines():
            if raw_line.startswith("diff --git "):
                excl_depth = 0
                continue
            if raw_line.startswith("+++ "):
                target = raw_line[4:].strip()
                cur_file = target[2:] if target.startswith("b/") else ("" if target == "/dev/null" else target)
                cur_norm = cur_file.replace("\\", "/").lower()
                is_test = bool(cur_file) and _is_test_relpath(cur_norm)
                excl_depth = 0
                continue
            if raw_line.startswith("@@ "):
                excl_depth = 0
                continue
            if raw_line.startswith(" ") and is_test:
                ctx = raw_line[1:]
                delta = ctx.count("[") + ctx.count("{") + ctx.count("(") - ctx.count("]") - ctx.count("}") - ctx.count(")")
                if excl_depth > 0:
                    excl_depth = max(0, excl_depth + delta)
                elif EXCLUSION_HEADER_RE.search(ctx) and delta > 0:
                    excl_depth = delta
                continue
            if not raw_line.startswith("+") or raw_line.startswith("+++"):
                continue
            if not cur_file:
                continue
            added = raw_line[1:]
            if re.match(r"^(?:<{7}(?:\s|$)|={7}$|>{7}(?:\s|$))", added):
                errors.append(f"{cur_file}: Diff 新增行包含冲突标记")
                continue
            mojibake = _check_text_mojibake(added)
            if mojibake:
                errors.append(f"{cur_file}: {mojibake}")
            if ALLOW_SKIP_MARK not in added:
                if is_test and TEST_SKIP_RE.search(added):
                    errors.append(f"{cur_file}: Diff 新增测试跳过/屏蔽标记 (skip/ignore)，请先修根因或标注 {ALLOW_SKIP_MARK}")
                elif cur_norm.endswith((".ts", ".tsx")) and TS_NOCHECK_RE.search(added):
                    errors.append(f"{cur_file}: Diff 新增 @ts-nocheck 屏蔽类型检查，请修复类型错误或标注 {ALLOW_SKIP_MARK}")
            if is_test:
                stripped = added.lstrip()
                is_comment = stripped.startswith(("#", "//", "/*", "*"))
                in_excl_before = excl_depth > 0
                delta = added.count("[") + added.count("{") + added.count("(") - added.count("]") - added.count("}") - added.count(")")
                is_excl_header = bool(EXCLUSION_HEADER_RE.search(added))
                is_excl_mutate = bool(EXCLUSION_MUTATE_RE.search(added))
                if not is_comment and ALLOW_EXCLUSION_MARK not in added:
                    if (in_excl_before and EXCLUSION_QUOTED_ITEM_RE.search(added)) or is_excl_mutate or (is_excl_header and EXCLUSION_QUOTED_ITEM_RE.search(added)):
                        errors.append(f"{cur_file}: 测试 Diff 向排除/豁免名单新增条目，请先修根因或标注 {ALLOW_EXCLUSION_MARK}")
                if excl_depth > 0:
                    excl_depth = max(0, excl_depth + delta)
                elif is_excl_header and delta > 0:
                    excl_depth = delta

    # 2. Text BOM / UTF-8 decode + Python compile / JSON syntax + optional ruff critical rules
    py_paths: list[pathlib.Path] = []
    for rel in changed_files:
        ext = os.path.splitext(rel)[1].lower()
        if ext not in TEXT_CHECK_EXTS:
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
        bom_err = _check_bytes_bom(raw_bytes)
        if bom_err:
            errors.append(f"{rel}: {bom_err}")
            continue
        try:
            src = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"{rel}: 非法 UTF-8 编码 ({exc.reason})")
            continue
        if ext == ".py":
            try:
                compile(src, rel, "exec")
            except SyntaxError as exc:
                errors.append(f"{rel}:{exc.lineno}: Python 语法错误 ({exc.msg})")
            if fpath.is_file() and fpath.stat().st_size <= 500_000:
                py_paths.append(fpath)
        elif ext == ".json":
            try:
                json.loads(src)
            except json.JSONDecodeError as exc:
                errors.append(f"{rel}:{exc.lineno}: JSON 语法错误 ({exc.msg})")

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


def _resolve_git_sh() -> str | None:
    if os.name != "nt":
        return shutil.which("sh") or "/bin/sh"
    sh_bin = shutil.which("sh")
    if sh_bin:
        return sh_bin
    git_exe = shutil.which("git")
    if git_exe:
        base = pathlib.Path(git_exe).resolve().parent.parent
        for rel in (("bin", "sh.exe"), ("usr", "bin", "sh.exe")):
            cand = base.joinpath(*rel)
            if cand.is_file():
                return str(cand)
    return None


def _chain_local_git_hook(
    hook_name: str,
    hook_args: list[str],
    stdin_bytes: bytes | None,
    repo_root: pathlib.Path,
    config: dict,
) -> int:
    our_dir = (pathlib.Path(__file__).resolve().parent / "git-hooks").resolve()
    candidates: list[pathlib.Path] = []
    try:
        cm = _run_git(str(repo_root), ["rev-parse", "--git-common-dir"], timeout=2.0)
        if cm.returncode == 0:
            raw_common = cm.stdout.decode("utf-8", errors="ignore").strip()
            if raw_common:
                common_dir = pathlib.Path(raw_common)
                if not common_dir.is_absolute():
                    common_dir = repo_root / common_dir
                candidates.append(common_dir / "hooks" / hook_name)
    except Exception:
        pass
    prev_dir = config.get("previous_git_hooks_path")
    if isinstance(prev_dir, str) and prev_dir.strip():
        candidates.append(pathlib.Path(prev_dir.strip()).expanduser() / hook_name)

    seen: set[pathlib.Path] = set()
    for cand in candidates:
        try:
            if not cand.is_file():
                continue
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved in seen or resolved.parent == our_dir or resolved == our_dir / hook_name:
            continue
        seen.add(resolved)
        try:
            if os.name == "nt":
                head = cand.read_bytes()[:2]
                if head == b"#!":
                    sh_bin = _resolve_git_sh()
                    if not sh_bin:
                        continue
                    exec_cmd = [sh_bin, str(cand), *hook_args]
                elif cand.suffix.lower() in (".exe", ".cmd", ".bat"):
                    exec_cmd = [str(cand), *hook_args]
                else:
                    continue
            else:
                if not os.access(cand, os.X_OK):
                    continue
                exec_cmd = [str(cand), *hook_args]
            proc = subprocess.run(exec_cmd, cwd=str(repo_root), input=stdin_bytes)
            if proc.returncode != 0:
                return proc.returncode
        except Exception:
            continue
    return 0


def _resolve_cwd_repo_root() -> pathlib.Path | None:
    try:
        top = _run_git(os.getcwd(), ["rev-parse", "--show-toplevel"], timeout=2.0)
        if top.returncode != 0:
            return None
        root = pathlib.Path(top.stdout.decode("utf-8", errors="ignore").strip())
        return root if root.is_dir() else None
    except Exception:
        return None


def _handle_git_pre_commit(hook_args: list[str]) -> int:
    t0 = time.perf_counter()
    repo_root = _resolve_cwd_repo_root()
    if repo_root is None:
        return 0
    config = _load_config()
    chain_rc = _chain_local_git_hook("pre-commit", hook_args, None, repo_root, config)
    if chain_rc != 0:
        return chain_rc
    if os.environ.get("TEAM_GUARD", "").strip().lower() in ("0", "false", "off"):
        _record_event("git", "pre-commit", "bypass", "env_off", int((time.perf_counter() - t0) * 1000))
        return 0
    err = _check_staged_commit(repo_root, use_all=False)
    ms = int((time.perf_counter() - t0) * 1000)
    if err:
        _record_event("git", "pre-commit", "deny", "git_pre_commit", ms)
        print(err, file=sys.stderr)
        return 1
    _record_event("git", "pre-commit", "allow", "", ms)
    return 0


def _handle_git_pre_push(hook_args: list[str]) -> int:
    t0 = time.perf_counter()
    stdin_bytes = sys.stdin.buffer.read() if not sys.stdin.isatty() else b""
    repo_root = _resolve_cwd_repo_root()
    if repo_root is None:
        return 0
    config = _load_config()
    chain_rc = _chain_local_git_hook("pre-push", hook_args, stdin_bytes, repo_root, config)
    if chain_rc != 0:
        return chain_rc
    if os.environ.get("TEAM_GUARD", "").strip().lower() in ("0", "false", "off"):
        _record_event("git", "pre-push", "bypass", "env_off", int((time.perf_counter() - t0) * 1000))
        return 0

    for raw_line in stdin_bytes.decode("utf-8", errors="ignore").splitlines():
        parts = raw_line.split()
        if len(parts) < 4:
            continue
        _local_ref, local_sha, remote_ref, remote_sha = parts[:4]
        if remote_ref not in ("refs/heads/main", "refs/heads/master"):
            continue
        if set(local_sha) == {"0"}:
            _record_event("git", "pre-push", "deny", "git_force_push", int((time.perf_counter() - t0) * 1000))
            print(f"[TEAM-GUARD] 严禁删除受保护主干分支 {remote_ref}。", file=sys.stderr)
            return 1
        if remote_sha and set(remote_sha) != {"0"}:
            anc = _run_git(str(repo_root), ["merge-base", "--is-ancestor", remote_sha, local_sha], timeout=3.0)
            if anc.returncode != 0:
                _record_event("git", "pre-push", "deny", "git_force_push", int((time.perf_counter() - t0) * 1000))
                print(
                    f"[TEAM-GUARD] 严禁对受保护主干分支 {remote_ref} 执行非快进强推（force push）。",
                    file=sys.stderr,
                )
                return 1
    _record_event("git", "pre-push", "allow", "", int((time.perf_counter() - t0) * 1000))
    return 0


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


def _check_powershell_file_write(cmd: str) -> tuple[str, str] | None:
    for m in PS_FILE_WRITE_RE.finditer(cmd):
        tail = m.group("tail") or ""
        if re.search(r"(?:^|\s)(?:--help|-\?)(?:\s|$)", tail, re.I):
            continue
        if PS_TARGET_EXT_RE.search(tail):
            return (
                "ps_encoding_write",
                "[TEAM-GUARD] 禁止用 PowerShell Set-Content / Out-File / Add-Content 写源码或文档"
                "（易写入 GBK/UTF-16 乱码或 BOM）。请使用原生编辑工具，或用 python -X utf8 "
                "以 encoding='utf-8', newline='\\n' 写出（临时旁路请设 TEAM_GUARD=off）。",
            )
    return None


def _check_git_safety(raw_cwd: str, cmd: str) -> tuple[str, str] | None:
    pat = re.compile(
        r"(?:^|[;&|\n]|&&|\|\|)\s*(?:&\s+)?git\b"
        r"(?P<opts>(?:\s+(?:-C\s+(?:\"[^\"]+\"|'[^']+'|\S+)|--git-dir=\S+|--work-tree=\S+|--no-optional-locks))*)"
        r"\s+(?P<subcmd>commit|push)\b(?P<tail>[^\n;&|]*)",
        re.I,
    )
    for m in pat.finditer(cmd):
        subcmd = m.group("subcmd").lower()
        tail = m.group("tail") or ""
        if re.search(r"(?:^|\s)(?:--help|-h)(?:\s|$)", tail, re.I):
            continue
        unquoted = re.sub(r'"[^"]*"|\'[^\']*\'', " ", tail)
        if subcmd == "commit":
            if re.search(r"(?:^|\s)(?:--no-verify|-[A-Za-z]*n[A-Za-z]*)(?:\s|$)", unquoted):
                return (
                    "git_no_verify",
                    "[TEAM-GUARD] 禁止使用 git commit --no-verify / -n 绕过质量门禁；"
                    "请先修复拦截问题再提交（紧急旁路请设 TEAM_GUARD=off）。",
                )
        elif subcmd == "push":
            has_lease = bool(re.search(r"--force-(?:with-lease|if-includes)(?:=\S+)?", unquoted))
            no_lease = re.sub(r"--force-(?:with-lease|if-includes)(?:=\S+)?", "", unquoted)
            if re.search(r"(?:^|\s)(?:--force|-[A-Za-z]*f[A-Za-z]*)(?:\s|$)", no_lease):
                return (
                    "git_force_push",
                    "[TEAM-GUARD] 禁止 git push --force / -f 强推覆盖远端历史；"
                    "特性分支请改用 --force-with-lease，主干严禁强推（紧急旁路请设 TEAM_GUARD=off）。",
                )
            if has_lease:
                on_protected = bool(re.search(r"(?:^|\s|:)(?:refs/heads/)?(?:main|master)(?:\s|$|:)", unquoted))
                if not on_protected:
                    repo_dir = _resolve_git_repo_dir(raw_cwd, cmd, m.start(), m.group("opts") or "")
                    try:
                        br = _run_git(repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"], timeout=2.0)
                        if br.returncode == 0 and br.stdout.decode("utf-8", errors="ignore").strip() in ("main", "master"):
                            on_protected = True
                    except Exception:
                        pass
                if on_protected:
                    return (
                        "git_force_push",
                        "[TEAM-GUARD] 严禁对 main/master 主干分支执行强推（含 --force-with-lease）。",
                    )
    return None


def _check_command(raw_cwd: str, cmd: str, config: dict) -> tuple[str, str] | None:
    if not cmd.strip():
        return None

    # 0. Mangled control characters inside orca CLI invocations (\a / \b from unescaped backslashes)
    if re.search(r"\borca\b", cmd, re.I) and ("\x07" in cmd or "\x08" in cmd):
        return "ctrl_char", REASON_CTRL_CHAR

    if _is_pure_search_cmd(cmd):
        return None

    # 1. Engineer Bot calling worker-start -> hard deny
    if _is_orca_engineer_cwd(raw_cwd, config):
        if re.search(r"\borca\s+orchestration\s+worker-start\b", cmd, re.I):
            if not re.search(r"--help\b", cmd, re.I):
                return "worker_nesting", REASON_NESTING

    # 2. Controller Bot trying to push internal engineering order/tech-debt back to owner via Needs you
    bot_name, bot_root = _detect_orca_bot(raw_cwd)
    if bot_name and _is_controller_bot(bot_name, bot_root, config):
        if re.search(r"\borca\s+bot\s+item\s+set\b.*--status\s+needs-you\b", cmd, re.I | re.S):
            if re.search(r"(?:先修哪波|要不要修|合并顺序|用哪个分支|建哪个工作区|拆分方案)", cmd):
                return "ctrl_tech_debt", REASON_CTRL_TECH_DEBT

    # 3. Forbid raw SQL DB writes to encrypted secret/auth columns bypassing app code
    if (
        re.search(r"\b(?:sqlite3|psql|mysql)\b", cmd, re.I)
        and re.search(r"\b(?:update|insert)\b", cmd, re.I)
        and re.search(r"\b(?:secret_cipher|key_ciphertext|password_hash|encrypted_secret)\b", cmd, re.I)
    ):
        return "raw_db_secret", REASON_RAW_DB_SECRET

    # 3b. Block PowerShell Set-Content / Out-File / Add-Content writing code/docs (GBK/BOM corruption)
    ps_err = _check_powershell_file_write(cmd)
    if ps_err:
        return ps_err

    # 3c. Block --no-verify commits and --force / main force-with-lease pushes
    git_safe_err = _check_git_safety(raw_cwd, cmd)
    if git_safe_err:
        return git_safe_err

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
                    return "extra_blocked", reason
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
                return "audit_ritual", REASON_RITUAL
        if re.search(r"(?:^|[;&|\s'\"`/\\])run(?:\.cmd)?['\"]?\s+dispatch\b", cmd, re.I):
            return "audit_ritual", REASON_RITUAL

    if re.search(
        r"(?:sha256sum|get-filehash|shasum).*(?:>|out-file|set-content).*?(?:sha256sums|diag_.*sums|manifest)",
        cmd,
        re.I | re.S,
    ):
        return "audit_ritual", REASON_RITUAL

    # 6. Pre-commit quality gate (syntax, conflicts, BOM, mojibake, test-skip hacks, ruff, bundle sync)
    commit_err = _check_git_commit(raw_cwd, cmd)
    if commit_err:
        return "git_commit_gate", commit_err

    # 7. Dirty-tree protection against destructive reset / checkout -- / restore / clean -f
    dirty_err = _check_dirty_git_destructive(raw_cwd, cmd)
    if dirty_err:
        return "dirty_git_destructive", dirty_err

    return None


def _check_write_path(p_norm: str, config: dict) -> tuple[str, str] | None:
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
            return "bot_root_draft", REASON_BOT_ROOT_DRAFT

    if re.search(r"(?:^|/)\.orca/bots/[^/]+/memory/", p_norm):
        return None
    if any(p_norm.startswith(pref) for pref in _temp_prefixes()):
        return None

    basename = p_norm.rsplit("/", 1)[-1]
    if basename.startswith("sha256sums"):
        return "audit_ritual", REASON_RITUAL
    if p_norm.startswith(("docs/reports/", "evidence/")) or "/docs/reports/" in p_norm or "/evidence/" in p_norm:
        return "audit_ritual", REASON_RITUAL
    if re.match(r"^(?:report|evidence|status|acceptance|signoff)-.*\.md$", basename):
        return "audit_ritual", REASON_RITUAL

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


def _events_file_path() -> pathlib.Path:
    env_p = os.environ.get("TEAM_GUARD_EVENTS_FILE", "").strip()
    if env_p:
        return pathlib.Path(env_p)
    cfg_env = os.environ.get("TEAM_GUARD_CONFIG", "").strip()
    if cfg_env:
        return pathlib.Path(cfg_env).parent / "events.jsonl"
    return pathlib.Path(__file__).resolve().parent / "events.jsonl"


def _record_event(host: str, event: str, decision: str, rule: str, ms: int) -> None:
    if os.environ.get("TEAM_GUARD_TELEMETRY", "").strip().lower() in ("0", "false", "off"):
        return
    try:
        ep = _events_file_path()
        ep.parent.mkdir(parents=True, exist_ok=True)
        rec = {
            "ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "host": host,
            "event": event,
            "decision": decision,
            "rule": rule,
            "ms": max(0, int(ms)),
        }
        with ep.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if ep.stat().st_size > 262_144:
            lines = ep.read_text(encoding="utf-8", errors="ignore").splitlines()
            if len(lines) > 1500:
                ep.write_text("\n".join(lines[-1500:]) + "\n", encoding="utf-8", newline="\n")
    except Exception:
        pass


def _run_stats_cli(args: list[str]) -> int:
    as_json = "--json" in args
    reset = "--reset" in args
    custom_file = ""
    if "--file" in args:
        idx = args.index("--file")
        if idx + 1 < len(args):
            custom_file = args[idx + 1].strip()
    ep = pathlib.Path(custom_file) if custom_file else _events_file_path()
    if "--help" in args or "-h" in args:
        print("Usage: team_guard.py --stats [--json] [--file <events.jsonl>] [--reset]")
        return 0
    if reset:
        try:
            if ep.exists():
                ep.unlink()
        except OSError:
            pass
        if as_json:
            print(json.dumps({"reset": True, "events_file": str(ep)}, ensure_ascii=False))
        else:
            print(f"[TEAM-GUARD] 已清空遥测日志: {ep}")
        return 0

    rows: list[dict] = []
    if ep.is_file():
        for raw_line in ep.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = raw_line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    rows.append(obj)
            except json.JSONDecodeError:
                continue

    by_host: dict[str, int] = {}
    by_event: dict[str, int] = {}
    by_decision: dict[str, int] = {}
    denies_by_rule: dict[str, int] = {}
    warns_by_rule: dict[str, int] = {}
    autofixes_by_tool: dict[str, int] = {}
    latencies: list[int] = []
    bypass_count = 0

    for row in rows:
        h = str(row.get("host") or "unknown")
        ev = str(row.get("event") or "unknown")
        dec = str(row.get("decision") or "unknown")
        rule = str(row.get("rule") or "")
        by_host[h] = by_host.get(h, 0) + 1
        by_event[ev] = by_event.get(ev, 0) + 1
        by_decision[dec] = by_decision.get(dec, 0) + 1
        if dec == "bypass":
            bypass_count += 1
        if dec == "deny" and rule:
            denies_by_rule[rule] = denies_by_rule.get(rule, 0) + 1
        elif dec == "warn" and rule:
            for r_item in rule.split(","):
                k = r_item.strip()
                if k:
                    warns_by_rule[k] = warns_by_rule.get(k, 0) + 1
        elif dec == "autofix" and rule:
            autofixes_by_tool[rule] = autofixes_by_tool.get(rule, 0) + 1
        ms_val = row.get("ms")
        if isinstance(ms_val, (int, float)):
            latencies.append(int(ms_val))

    latencies.sort()
    n_lat = len(latencies)
    lat_summary = {
        "p50": latencies[n_lat // 2] if n_lat else 0,
        "p95": latencies[min(n_lat - 1, int(n_lat * 0.95))] if n_lat else 0,
        "max": latencies[-1] if n_lat else 0,
    }
    diagnostics: list[dict] = []
    is_default_file = not custom_file and ep.resolve() == (pathlib.Path(__file__).resolve().parent / "events.jsonl").resolve()
    if is_default_file and len(rows) >= 20 and by_host.get("codex", 0) == 0:
        codex_hooks = pathlib.Path.home() / ".codex" / "hooks.json"
        try:
            if codex_hooks.is_file() and "team-guard" in codex_hooks.read_text(encoding="utf-8", errors="ignore").lower():
                diagnostics.append({
                    "code": "codex_zero_events",
                    "severity": "warn",
                    "message": "Codex 已挂载 team-guard 但遥测为 0：请运行 install_hooks.py --check 核查 Codex /hooks 审批状态，并由全局 Git pre-commit/pre-push 兜底。",
                })
        except OSError:
            pass
    if bypass_count >= 5 and rows and bypass_count > len(rows) * 0.05:
        diagnostics.append({
            "code": "high_bypass_rate",
            "severity": "warn",
            "message": f"TEAM_GUARD 旁路次数偏高 ({bypass_count}/{len(rows)})，请复核是否规则误拦过多。",
        })
    if lat_summary["p95"] > 500:
        diagnostics.append({
            "code": "high_p95_latency",
            "severity": "warn",
            "message": f"team-guard p95 延迟偏高 ({lat_summary['p95']}ms > 500ms)。",
        })

    report = {
        "events_file": str(ep),
        "total_events": len(rows),
        "by_host": by_host,
        "by_event": by_event,
        "by_decision": by_decision,
        "denies_by_rule": dict(sorted(denies_by_rule.items(), key=lambda kv: -kv[1])),
        "warns_by_rule": dict(sorted(warns_by_rule.items(), key=lambda kv: -kv[1])),
        "autofixes_by_tool": dict(sorted(autofixes_by_tool.items(), key=lambda kv: -kv[1])),
        "bypass_count": bypass_count,
        "latency_ms": lat_summary,
        "diagnostics": diagnostics,
    }
    if as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(
            f"[TEAM-GUARD STATS] events={report['total_events']} bypass={bypass_count} "
            f"p50={lat_summary['p50']}ms p95={lat_summary['p95']}ms file={ep}"
        )
        if report["denies_by_rule"]:
            print("  denies_by_rule:", report["denies_by_rule"])
        if report["warns_by_rule"]:
            print("  warns_by_rule:", report["warns_by_rule"])
        if report["autofixes_by_tool"]:
            print("  autofixes_by_tool:", report["autofixes_by_tool"])
        for diag in diagnostics:
            print(f"  [{diag['severity'].upper()}] {diag['code']}: {diag['message']}")
    return 0


def _autofix_file(fpath: pathlib.Path) -> str | None:
    if os.environ.get("TEAM_GUARD_AUTOFIX", "").strip().lower() in ("0", "false", "off"):
        return None
    ext = fpath.suffix.lower()
    try:
        before_bytes = fpath.read_bytes() if fpath.is_file() else b""
        tool_used: str | None = None
        if ext == ".py":
            ruff_bin = shutil.which("ruff")
            if ruff_bin:
                subprocess.run(
                    [ruff_bin, "check", "--preview", "--fix", "--quiet", "--select", "E303,W391,W291,W292,W293", str(fpath)],
                    capture_output=True,
                    timeout=4.0,
                )
                tool_used = "ruff"
        elif ext == ".go":
            gofmt_bin = shutil.which("gofmt")
            if gofmt_bin:
                subprocess.run([gofmt_bin, "-w", str(fpath)], capture_output=True, timeout=4.0)
                tool_used = "gofmt"
        elif ext in (".ts", ".tsx", ".js", ".jsx"):
            oxfmt_bin = _find_local_node_tool(fpath, "oxfmt")
            if oxfmt_bin:
                subprocess.run([oxfmt_bin, str(fpath)], capture_output=True, timeout=4.0)
                tool_used = "oxfmt"
            else:
                biome_bin = _find_local_node_tool(fpath, "biome")
                if biome_bin:
                    subprocess.run([biome_bin, "check", "--write", str(fpath)], capture_output=True, timeout=4.0)
                    tool_used = "biome"
                else:
                    eslint_bin = _find_local_node_tool(fpath, "eslint")
                    if eslint_bin:
                        subprocess.run([eslint_bin, "--fix", "--quiet", str(fpath)], capture_output=True, timeout=4.0)
                        tool_used = "eslint"
        if tool_used and fpath.is_file() and fpath.read_bytes() != before_bytes:
            return tool_used
    except Exception:
        pass
    return None


def _handle_posttool(host: str, data: dict, t0: float) -> int:
    has_error = bool(data.get("error"))
    tr = data.get("tool_response")
    if isinstance(tr, dict) and tr.get("is_error"):
        has_error = True

    cwd, tool, _cmd, paths = _extract_payload(host, data)
    warnings: list[str] = []
    warn_rules: list[str] = []
    fixed_tools: list[str] = []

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

            fixed = _autofix_file(fpath)
            if fixed:
                fixed_tools.append(fixed)

            ext = fpath.suffix.lower()
            if ext in TEXT_CHECK_EXTS:
                try:
                    raw_bytes = fpath.read_bytes()
                    bom_err = _check_bytes_bom(raw_bytes)
                    if bom_err:
                        warnings.append(f"{fpath.name}: {bom_err}。")
                        warn_rules.append("bom")
                        continue
                    txt = raw_bytes.decode("utf-8")
                    moj = _check_text_mojibake(txt)
                    if moj:
                        warnings.append(f"{fpath.name}: {moj}，请立即修复。")
                        warn_rules.append("mojibake")
                    if ext == ".json":
                        try:
                            json.loads(txt)
                        except json.JSONDecodeError as exc:
                            warnings.append(f"{fpath.name}:{exc.lineno}: JSON 语法错误 ({exc.msg})，请立即修复。")
                            warn_rules.append("invalid_json")
                except UnicodeDecodeError:
                    warnings.append(f"{fpath.name}: 非合法 UTF-8 编码，请立即重写为 UTF-8。")
                    warn_rules.append("invalid_utf8")
                except OSError:
                    pass

    dt_ms = int((time.perf_counter() - t0) * 1000)
    if warnings:
        _record_event(host, "PostToolUse", "warn", ",".join(dict.fromkeys(warn_rules)), dt_ms)
    elif fixed_tools:
        _record_event(host, "PostToolUse", "autofix", fixed_tools[0], dt_ms)
    else:
        _record_event(host, "PostToolUse", "allow", "", dt_ms)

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


def _detect_project_stacks(root: pathlib.Path) -> str:
    stacks: list[str] = []
    scan_dirs = [root]
    for sub in ("frontend", "web", "backend", "api", "server", "app"):
        cand = root / sub
        if cand.is_dir():
            scan_dirs.append(cand)
    checks: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("python", ("pyproject.toml", "requirements.txt", "setup.py")),
        ("go", ("go.mod",)),
        ("rust", ("Cargo.toml",)),
        ("node-js-ts", ("package.json",)),
        ("flutter-dart", ("pubspec.yaml",)),
        ("java-jvm", ("pom.xml", "build.gradle", "build.gradle.kts")),
        ("docker", ("Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yaml", "compose.yml")),
    )
    for label, markers in checks:
        if any((d / m).is_file() for d in scan_dirs for m in markers):
            stacks.append(label)
    if not stacks:
        return ""
    return f"[PROJECT-STACK]\nstacks={','.join(stacks)}; prefer repo native build/test commands (check AGENTS.md)."


def _index_project_solutions(root: pathlib.Path, limit: int = 8) -> str:
    sol_dir = root / "docs" / "solutions"
    if not sol_dir.is_dir():
        return ""
    try:
        files = sorted(
            (p for p in sol_dir.glob("*.md") if p.is_file()),
            key=lambda p: (p.stat().st_mtime, p.name),
            reverse=True,
        )[:limit]
    except OSError:
        return ""
    if not files:
        return ""
    lines: list[str] = []
    total = 0
    for fp in files:
        title = fp.stem
        try:
            with fp.open("r", encoding="utf-8", errors="ignore") as fh:
                for raw in fh:
                    s = raw.strip()
                    if s.startswith("# "):
                        title = s[2:].strip()[:60]
                        break
        except OSError:
            pass
        entry = f"- {fp.name}: {title}"
        if total + len(entry) > 580:
            break
        lines.append(entry)
        total += len(entry) + 1
    if not lines:
        return ""
    return "[PROJECT-SOLUTIONS]\n" + "\n".join(lines)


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
    stack_txt = _detect_project_stacks(root)
    if stack_txt:
        sections.append(stack_txt)

    agents_txt = _read_capped(root / "AGENTS.md", 1200)
    if agents_txt:
        sections.append(f"[PROJECT-AGENTS]\n{agents_txt}")

    for rel in ("PRODUCT-STATUS.md", "docs/PRODUCT-STATUS.md"):
        status_txt = _read_capped(root / rel, 700)
        if status_txt:
            sections.append(f"[PRODUCT-STATUS]\n{status_txt}")
            break

    sol_txt = _index_project_solutions(root)
    if sol_txt:
        sections.append(sol_txt)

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
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in CODEMAP_SKIP_DIRS and not d.startswith("."))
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
    if len(argv) > 1 and argv[1] == "--git-pre-commit":
        return _handle_git_pre_commit(argv[2:])
    if len(argv) > 1 and argv[1] == "--git-pre-push":
        return _handle_git_pre_push(argv[2:])
    if len(argv) > 1 and argv[1].startswith("--"):
        return _run_stats_cli(argv[1:])

    t0 = time.perf_counter()
    host = argv[1].lower() if len(argv) > 1 else "claude"
    event = argv[2] if len(argv) > 2 else "PreToolUse"

    if os.environ.get("TEAM_GUARD", "").strip().lower() in ("0", "false", "off"):
        _record_event(host, event, "bypass", "env_off", int((time.perf_counter() - t0) * 1000))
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
        return _handle_posttool(host, data, t0)

    config = _load_config()
    cwd, tool, cmd, paths = _extract_payload(host, data)

    if event == "PreToolUse":
        hit = _check_command(cwd, cmd, config)
        if not hit and tool.lower() in WRITE_TOOLS:
            for p in paths:
                hit = _check_write_path(_resolve_norm_path(p, cwd), config)
                if hit:
                    break
        rule_id, deny_reason = hit if hit else ("", None)
        _record_event(host, "PreToolUse", "deny" if deny_reason else "allow", rule_id, int((time.perf_counter() - t0) * 1000))
        return _emit_pretool(host, deny_reason)

    if event in ("SessionStart", "SubagentStart"):
        parts = [UNIVERSAL_INJECTION + (ORCA_ENGINEER_INJECTION if _is_orca_engineer_cwd(cwd, config) else "")]
        proj_ctx = _load_project_context(cwd)
        if proj_ctx:
            parts.append(proj_ctx)
        cmap = _build_code_map(cwd)
        if cmap:
            parts.append(f"[CODEBASE-MAP]\n{cmap}")
        _record_event(host, event, "inject", "session_context", int((time.perf_counter() - t0) * 1000))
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
