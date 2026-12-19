#!/usr/bin/env python3
"""Cross-platform one-command team bootstrap (stdlib only).

Generates role-specific subagent definitions and installs the modular
engineering skills across coding-agent hosts:
  - Claude Code:  .claude/agents/<role>.md   (or ~/.claude/agents/<role>.md)
  - Codex CLI:    .codex/agents/<role>.toml  (or ~/.codex/agents/<role>.toml)
  - Portable:     .agents/agents/<role>.md   (or ~/.agents/agents/<role>.md)

On multi-bot runtimes (detected dynamically via <bot_root>/*/bot.json with zero
hardcoded folder IDs), reports matched vs. missing roles and can sync
role-specific skills with --sync-bots without ever overwriting existing SOUL.md
files or forging bots.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import sys
import tomllib
from typing import Any

MANIFEST_NAME = ".team-worker-agents.json"

ALL_ROLES: tuple[str, ...] = (
    "architect",
    "frontend",
    "backend",
    "reviewer",
    "qa",
    "devops",
    "ux",
    "infra",
)

TEAM_PRESETS: dict[str, tuple[str, ...]] = {
    "core": ("architect", "frontend", "backend", "reviewer", "qa", "devops"),
    "full": ALL_ROLES,
}

ROLE_META: dict[str, dict[str, Any]] = {
    "architect": {
        "display_name": "架构 / 技术负责人",
        "purpose": "负责确定系统边界、接口契约及技术取舍，交付架构决策、迁移和回滚方案。",
        "match_keywords": ("架构", "技术负责人", "architect"),
        "read_only": False,
        "skill_role": "architect",
    },
    "frontend": {
        "display_name": "前端工程师",
        "purpose": "按已确认的设计与接口契约实现可用页面，验证真实视口、交互状态、性能与可访问性。",
        "match_keywords": ("前端", "frontend"),
        "read_only": False,
        "skill_role": "frontend",
    },
    "backend": {
        "display_name": "后端工程师",
        "purpose": "对数据正确性、接口可靠性与服务端权限负责，交付接口、迁移、回滚和测试证据。",
        "match_keywords": ("后端", "backend"),
        "read_only": False,
        "skill_role": "backend",
    },
    "reviewer": {
        "display_name": "代码评审 / 资深工程师",
        "purpose": "独立审查代码变更的正确性、可维护性、安全边界与可验证性，并给出可执行的评审结论。",
        "match_keywords": ("代码评审", "资深工程师", "reviewer", "code review"),
        "read_only": True,
        "skill_role": "reviewer",
    },
    "qa": {
        "display_name": "QA / 测试",
        "purpose": "按验收标准和风险设计测试，提交可复现缺陷、回归结果、未覆盖风险与发布建议。",
        "match_keywords": ("qa", "测试"),
        "read_only": False,
        "skill_role": "qa",
    },
    "devops": {
        "display_name": "DevOps / SRE",
        "purpose": "负责交付环境、部署、回滚、观测和事故响应，验证运行与恢复过程。",
        "match_keywords": ("devops", "sre", "运维"),
        "read_only": False,
        "skill_role": "devops",
    },
    "ux": {
        "display_name": "UX / 产品设计",
        "purpose": "负责让用户能走完业务流程，交付可点击的设计、页面状态、字段文案和验收口径。",
        "match_keywords": ("ux", "产品设计"),
        "read_only": False,
        "skill_role": "ux",
    },
    "infra": {
        "display_name": "基础设施 / 线路与承载",
        "purpose": "负责机器、网络、线路、证书、域名与存储，从目标侧实测承载能力并验证回退路径。",
        "match_keywords": ("基础设施", "线路", "infra"),
        "read_only": False,
        "skill_role": "infra",
    },
}

VALID_HOSTS = ("claude", "codex", "agents")
BROKEN_DIRECTIVES = (
    re.compile(r"^disable-model-invocation:\s*true\s*$", re.M),
    re.compile(r"/setup-matt-pocock-skills"),
    re.compile(r"\b(?:rollout|contract|evidence|billing|net_plan)_lint\.py\b"),
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _realpath_key(path: pathlib.Path) -> str:
    return os.path.normcase(os.path.realpath(str(path)))


def _default_agents_source() -> pathlib.Path:
    here = pathlib.Path(__file__).resolve().parent
    host_candidate = here / "team-agents"
    if host_candidate.is_dir() and any((host_candidate / f"{r}.md").is_file() for r in ALL_ROLES):
        return host_candidate
    repo_candidate = here.parent / "agents"
    if repo_candidate.is_dir() and any((repo_candidate / f"{r}.md").is_file() for r in ALL_ROLES):
        return repo_candidate
    return repo_candidate


def _default_skills_source() -> pathlib.Path:
    here = pathlib.Path(__file__).resolve().parent
    host_candidate = here / "dev-skills"
    if host_candidate.is_dir():
        return host_candidate
    repo_candidate = here.parent / "skills"
    if repo_candidate.is_dir():
        return repo_candidate
    return repo_candidate


def _load_skills_installer() -> Any:
    here = pathlib.Path(__file__).resolve().parent
    path = here / "install_dev_skills.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("install_dev_skills", path)
    if not spec or not spec.loader:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    block = text[4:end]
    body = text[end + 5 :].lstrip("\n")
    meta: dict[str, Any] = {}
    current_list_key: str | None = None
    for line in block.splitlines():
        if not line.strip():
            continue
        if line.startswith(("  - ", "- ")) and current_list_key:
            item = line.split("- ", 1)[1].strip().strip('"').strip("'")
            meta[current_list_key].append(item)
            continue
        if ":" in line and not line.startswith((" ", "\t")):
            key, val = line.split(":", 1)
            k = key.strip()
            v = val.strip().strip('"').strip("'")
            if not v:
                meta[k] = []
                current_list_key = k
            else:
                meta[k] = v
                current_list_key = None
    return meta, body


def _validate_md_agent(path: pathlib.Path, role: str, expected_sha: str | None = None) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"missing {path.name}"]
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append("has UTF-8 BOM")
    if b"\r" in raw:
        errors.append("contains CR (expected LF)")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return errors + [f"invalid UTF-8: {exc}"]
    fm, body = _split_frontmatter(text)
    if fm.get("name") != role:
        errors.append(f"frontmatter name mismatch: {fm.get('name')!r} != {role!r}")
    if not fm.get("description"):
        errors.append("missing frontmatter description")
    if not isinstance(fm.get("skills"), list) or not fm["skills"]:
        errors.append("missing frontmatter skills list")
    if not body.strip():
        errors.append("empty agent prompt body")
    for pat in BROKEN_DIRECTIVES:
        if pat.search(text):
            errors.append(f"broken directive matching {pat.pattern}")
    if expected_sha is not None and _sha256_bytes(raw) != expected_sha:
        errors.append("sha256 mismatch with source")
    return errors


def _toml_basic_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _render_codex_toml(role: str, canonical_text: str) -> bytes:
    fm, body = _split_frontmatter(canonical_text)
    description = str(fm.get("description", "")).strip()
    skills = fm.get("skills") if isinstance(fm.get("skills"), list) else []
    instructions = body.strip()
    if skills:
        skill_list = ", ".join(str(s) for s in skills)
        instructions = f"Recommended skills to load when relevant: {skill_list}.\n\n{instructions}"
    lines = [
        f"name = {_toml_basic_str(role)}",
        f"description = {_toml_basic_str(description)}",
        f"developer_instructions = {_toml_basic_str(instructions)}",
    ]
    if ROLE_META[role]["read_only"]:
        lines.append('sandbox_mode = "read-only"')
    rendered = "\n".join(lines) + "\n"
    parsed = tomllib.loads(rendered)
    if parsed.get("name") != role or not parsed.get("description") or not parsed.get("developer_instructions"):
        raise ValueError(f"Generated Codex TOML failed round-trip validation for role={role}")
    return rendered.encode("utf-8")


def _validate_toml_agent(path: pathlib.Path, role: str, expected_sha: str | None = None) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"missing {path.name}"]
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append("has UTF-8 BOM")
    if b"\r" in raw:
        errors.append("contains CR (expected LF)")
    try:
        text = raw.decode("utf-8")
        data = tomllib.loads(text)
    except Exception as exc:
        return errors + [f"invalid TOML: {exc}"]
    if data.get("name") != role:
        errors.append(f"toml name mismatch: {data.get('name')!r} != {role!r}")
    if not data.get("description"):
        errors.append("missing toml description")
    if not data.get("developer_instructions"):
        errors.append("missing toml developer_instructions")
    if ROLE_META[role]["read_only"] and data.get("sandbox_mode") != "read-only":
        errors.append("reviewer must set sandbox_mode = 'read-only'")
    if not ROLE_META[role]["read_only"] and "sandbox_mode" in data:
        errors.append(f"unexpected sandbox_mode for non-readonly role {role}")
    if expected_sha is not None and _sha256_bytes(raw) != expected_sha:
        errors.append("sha256 mismatch with rendered source")
    return errors


def _parse_hosts(raw: str | None, scope: str, home: pathlib.Path) -> list[str]:
    if raw:
        hosts = [h.strip().lower() for h in raw.split(",") if h.strip()]
        bad = [h for h in hosts if h not in VALID_HOSTS]
        if bad:
            raise ValueError(f"Unknown host(s): {bad}; valid: {VALID_HOSTS}")
        return list(dict.fromkeys(hosts))
    if scope == "project":
        return list(VALID_HOSTS)
    detected = [h for h in VALID_HOSTS if (home / f".{h}").exists()]
    return detected or ["agents"]


def _host_dirs(hosts: list[str], scope: str, home: pathlib.Path, project: pathlib.Path) -> list[tuple[str, pathlib.Path, pathlib.Path]]:
    base = project if scope == "project" else home
    out: list[tuple[str, pathlib.Path, pathlib.Path]] = []
    seen_agents: set[str] = set()
    for h in hosts:
        root = base / f".{h}"
        agents_dir = root / "agents"
        key = _realpath_key(agents_dir)
        # Keep codex distinct even if linked because it uses .toml format.
        dedup_key = f"{'toml' if h == 'codex' else 'md'}:{key}"
        if dedup_key in seen_agents:
            continue
        seen_agents.add(dedup_key)
        out.append((h, agents_dir, root / "skills"))
    return out


def _load_manifest(agents_dir: pathlib.Path) -> dict[str, Any]:
    mf = agents_dir / MANIFEST_NAME
    if not mf.is_file():
        return {"version": 1, "files": {}}
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("files"), dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"version": 1, "files": {}}


def _write_manifest(agents_dir: pathlib.Path, data: dict[str, Any]) -> None:
    payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    (agents_dir / MANIFEST_NAME).write_bytes(payload.encode("utf-8"))


def _scan_multi_bot_root(bot_root: pathlib.Path | None, roles: tuple[str, ...]) -> dict[str, Any]:
    if bot_root is None or not bot_root.is_dir():
        return {"detected": False, "bot_root": str(bot_root) if bot_root else None, "matched_roles": {}, "missing_roles": []}
    discovered: list[dict[str, str]] = []
    for child in sorted(bot_root.iterdir()):
        if not child.is_dir():
            continue
        bj = child / "bot.json"
        if not bj.is_file():
            continue
        try:
            meta = json.loads(bj.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        name = str(meta.get("name") or child.name)
        purpose = str(meta.get("purpose") or "")
        discovered.append({"dir": str(child), "name": name, "purpose": purpose})

    matched: dict[str, dict[str, str]] = {}
    missing: list[dict[str, Any]] = []
    for role in roles:
        rm = ROLE_META[role]
        kws = tuple(k.lower() for k in rm["match_keywords"])
        hit = next(
            (b for b in discovered if any(kw in b["name"].lower() for kw in kws)),
            None,
        )
        if hit:
            matched[role] = {"dir": hit["dir"], "name": hit["name"]}
        else:
            missing.append({
                "role": role,
                "display_name": rm["display_name"],
                "purpose": rm["purpose"],
                "suggested_offer_cmd": [
                    "orca", "bot", "create", "--offer",
                    "--name", rm["display_name"],
                    "--purpose", rm["purpose"],
                ],
            })
    return {
        "detected": True,
        "bot_root": str(bot_root),
        "matched_roles": matched,
        "missing_roles": missing,
    }


def _run_skills_installer(
    installer: Any,
    mode: str,
    skills_source: pathlib.Path,
    skill_targets: list[pathlib.Path],
) -> tuple[bool, list[str]]:
    if installer is None:
        return False, ["install_dev_skills.py not found next to init_team.py"]
    if not skills_source.is_dir():
        return False, [f"skills source not found: {skills_source}"]
    targets = installer._discover_targets(pathlib.Path.home(), [str(p) for p in skill_targets], [])
    if mode == "apply":
        rep = installer._apply(skills_source, targets, installer.SKILL_NAMES)
        return bool(rep.get("ok")), ([] if rep.get("ok") else [str(rep.get("source_errors"))])
    rep = installer._check(skills_source, targets, installer.SKILL_NAMES)
    errs: list[str] = []
    if rep.get("source_errors"):
        errs.append(f"source_errors={rep['source_errors']}")
    for t in rep.get("targets", []):
        if not t["ok"]:
            bad = [k for k, v in t["skills"].items() if not v["ok"]]
            errs.append(f"{t['target']}: bad={bad}")
    return bool(rep.get("all_ok")), errs


BOT_ROOT_STANDARD_FILES = {
    "AGENTS.md", "CLAUDE.md", "SOUL.md", "MEMORY.md", "bot.json", ".gitignore",
}
STALE_MEMORY_RE = re.compile(r"\b(?:SHA256SUMS|evidence_lint|dispatch_check)\b", re.I)
DEAD_SOUL_PATH_RE = re.compile(r"assets/templates/ROLES\.md")
MEMORY_MAX_BYTES = 10_240
MEMORY_MAX_LINES = 80
STRAY_FILE_WARN_THRESHOLD = 5
BOILERPLATE_MIN_CHARS = 160


def _load_controller_bots(home: pathlib.Path) -> set[str]:
    cfg_path = home / ".agents" / "team-guard" / "config.json"
    if not cfg_path.is_file():
        return set()
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    vals = data.get("controller_bots")
    if not isinstance(vals, list):
        return set()
    return {str(v).strip() for v in vals if str(v).strip()}


def _render_bot_soul(role: str, canonical_text: str) -> bytes:
    fm, body = _split_frontmatter(canonical_text.replace("\r\n", "\n").replace("\r", "\n"))
    skills = fm.get("skills") if isinstance(fm.get("skills"), list) else []
    body = body.strip()
    runtime_lines = [
        "## 多 Bot 运行时边界",
        "",
        "- **直接执行，禁止套娃**：接单后直接在目标工作区读写代码、跑项目原生测试与收尾清区；严禁再调 `worker-start` 起子代理或另建子事项。",
        "- **交前过机检，禁假审计与裸写库**：提交前必须跑通原生编译/测试/UTF-8 检查，严禁生成 `SHA256SUMS`、`docs/reports/`、`evidence/` 或运行旧 `evidence_lint`/`dispatch_check`，严禁绕过应用层裸写加密或鉴权字段。",
        "- **洁净通信**：发信优先走标准输入（`--body-file -`），长期经验放 `memory/`，临时文件放系统临时目录，不在家目录根目录留草稿或脚本。",
    ]
    if skills:
        runtime_lines.append(f"- **本岗核心技能**（按需激活）：{', '.join(f'`{s}`' for s in skills)}。")
    never_lines = [
        "## Never",
        "",
        "- Change anything (comments, labels, pull requests, posts anywhere but here) until my owner says I can. I start by reading and reporting only.",
    ]
    rendered = body + "\n\n" + "\n".join(runtime_lines) + "\n\n" + "\n".join(never_lines) + "\n"
    return rendered.encode("utf-8")


def _extract_soul_paragraphs(text: str) -> list[str]:
    out: list[str] = []
    skip_section = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            skip_section = line in ("## Never", "## 多 Bot 运行时边界")
            continue
        if skip_section or not line or line.startswith("#"):
            continue
        norm = re.sub(r"\s+", " ", line)
        if len(norm) >= BOILERPLATE_MIN_CHARS:
            out.append(norm)
    return out


def _check_codex_hook_status(home: pathlib.Path) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    hooks_json = home / ".codex" / "hooks.json"
    here = pathlib.Path(__file__).resolve().parent
    ih_path = here / "install_hooks.py"
    if hooks_json.is_file() and ih_path.is_file():
        try:
            spec = importlib.util.spec_from_file_location("install_hooks", ih_path)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                data = json.loads(hooks_json.read_text(encoding="utf-8"))
                approved, unapproved = mod._check_codex_approval(home, hooks_json, data)
                if approved is False:
                    findings.append({
                        "code": "codex_hooks_unapproved",
                        "severity": "warn",
                        "target": str(hooks_json),
                        "detail": f"Codex hooks not approved in config.toml ({', '.join(unapproved[:5])}); run /hooks in Codex.",
                    })
        except Exception as exc:
            findings.append({
                "code": "codex_hooks_check_error",
                "severity": "warn",
                "target": str(hooks_json),
                "detail": str(exc),
            })
    events_path = home / ".agents" / "team-guard" / "events.jsonl"
    if events_path.is_file() and hooks_json.is_file():
        try:
            has_codex = False
            with events_path.open("r", encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    if '"host": "codex"' in ln or '"host":"codex"' in ln:
                        has_codex = True
                        break
            if not has_codex:
                findings.append({
                    "code": "codex_zero_events",
                    "severity": "warn",
                    "target": str(events_path),
                    "detail": "Codex team-guard telemetry has 0 events; verify /hooks approval in Codex (Git pre-commit/pre-push remain active).",
                })
        except OSError:
            pass
    return findings


def _apply_mode(
    args: argparse.Namespace,
    roles: tuple[str, ...],
    agents_source: pathlib.Path,
    skills_source: pathlib.Path,
    host_entries: list[tuple[str, pathlib.Path, pathlib.Path]],
    bot_root: pathlib.Path | None,
    home: pathlib.Path,
) -> tuple[int, dict[str, Any]]:
    source_errors: dict[str, list[str]] = {}
    rendered_md: dict[str, bytes] = {}
    rendered_toml: dict[str, bytes] = {}
    for role in roles:
        sf = agents_source / f"{role}.md"
        errs = _validate_md_agent(sf, role)
        if errs:
            source_errors[role] = errs
            continue
        raw = sf.read_bytes()
        rendered_md[role] = raw
        rendered_toml[role] = _render_codex_toml(role, raw.decode("utf-8"))
    if source_errors:
        return 1, {"mode": "apply", "ok": False, "source_errors": source_errors}

    target_reports: list[dict[str, Any]] = []
    for host, agents_dir, _ in host_entries:
        agents_dir.mkdir(parents=True, exist_ok=True)
        manifest = _load_manifest(agents_dir)
        written: dict[str, str] = {}
        for role in roles:
            if host == "codex":
                fname = f"{role}.toml"
                payload = rendered_toml[role]
            else:
                fname = f"{role}.md"
                payload = rendered_md[role]
            (agents_dir / fname).write_bytes(payload)
            digest = _sha256_bytes(payload)
            written[fname] = digest
            manifest["files"][fname] = digest
        manifest["version"] = 1
        _write_manifest(agents_dir, manifest)
        target_reports.append({"host": host, "agents_dir": str(agents_dir), "written_count": len(written), "files": sorted(written)})

    installer = _load_skills_installer()
    skills_ok = True
    skills_errors: list[str] = []
    if not args.no_skills:
        skill_targets = [sd for _, _, sd in host_entries]
        skills_ok, skills_errors = _run_skills_installer(installer, "apply", skills_source, skill_targets)

    multi_bot = _scan_multi_bot_root(bot_root, roles)
    controller_bots = _load_controller_bots(home)
    bot_sync: list[dict[str, Any]] = []
    souls_synced: list[dict[str, Any]] = []
    if args.sync_bots and multi_bot["detected"] and installer is not None:
        # Capture stdout cleanly so JSON output stays parseable.
        import io
        from contextlib import redirect_stdout
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        for role, info in multi_bot["matched_roles"].items():
            bot_dir = pathlib.Path(info["dir"])
            if bot_dir.name in controller_bots:
                continue
            skill_role = ROLE_META[role]["skill_role"]
            s_targets = installer._discover_targets(home, [], [info["dir"]])
            with redirect_stdout(io.StringIO()):
                rep = installer._apply(skills_source, s_targets, installer.ROLE_PRESETS[skill_role])
            bot_sync.append({
                "role": role,
                "bot_name": info["name"],
                "bot_dir": info["dir"],
                "skill_role": skill_role,
                "targets": [str(p) for p in s_targets],
                "ok": bool(rep.get("ok")),
            })
            if not rep.get("ok"):
                skills_ok = False
                skills_errors.append(f"bot sync failed for {role} ({info['dir']})")
            if args.sync_souls:
                canonical_path = agents_source / f"{role}.md"
                new_soul = _render_bot_soul(role, canonical_path.read_text(encoding="utf-8"))
                soul_path = bot_dir / "SOUL.md"
                backup_path: str | None = None
                changed = True
                if soul_path.is_file():
                    old_soul = soul_path.read_bytes()
                    if old_soul == new_soul:
                        changed = False
                    else:
                        mem_dir = bot_dir / "memory"
                        mem_dir.mkdir(parents=True, exist_ok=True)
                        bp = mem_dir / f"soul-backup-{stamp}.md"
                        bp.write_bytes(old_soul)
                        backup_path = str(bp)
                if changed:
                    soul_path.write_bytes(new_soul)
                souls_synced.append({
                    "role": role,
                    "bot_name": info["name"],
                    "bot_dir": info["dir"],
                    "changed": changed,
                    "backup": backup_path,
                    "bytes": len(new_soul),
                })

    ok = skills_ok
    return (0 if ok else 1), {
        "mode": "apply",
        "ok": ok,
        "preset": args.preset,
        "scope": args.scope,
        "roles": list(roles),
        "targets": target_reports,
        "skills_checked": not args.no_skills,
        "skills_ok": skills_ok,
        "skills_errors": skills_errors,
        "orchestrator_bots": multi_bot,
        "bot_skills_synced": bot_sync,
        "bot_souls_synced": souls_synced,
    }


def _check_mode(
    args: argparse.Namespace,
    roles: tuple[str, ...],
    agents_source: pathlib.Path,
    skills_source: pathlib.Path,
    host_entries: list[tuple[str, pathlib.Path, pathlib.Path]],
    bot_root: pathlib.Path | None,
) -> tuple[int, dict[str, Any]]:
    source_errors: dict[str, list[str]] = {}
    expected_md_sha: dict[str, str] = {}
    expected_toml_sha: dict[str, str] = {}
    for role in roles:
        sf = agents_source / f"{role}.md"
        errs = _validate_md_agent(sf, role)
        if errs:
            source_errors[role] = errs
            continue
        raw = sf.read_bytes()
        expected_md_sha[role] = _sha256_bytes(raw)
        expected_toml_sha[role] = _sha256_bytes(_render_codex_toml(role, raw.decode("utf-8")))

    all_ok = not source_errors
    target_reports: list[dict[str, Any]] = []
    for host, agents_dir, _ in host_entries:
        role_reports: dict[str, Any] = {}
        host_ok = agents_dir.is_dir()
        for role in roles:
            if host == "codex":
                errs = _validate_toml_agent(agents_dir / f"{role}.toml", role, expected_sha=expected_toml_sha.get(role))
            else:
                errs = _validate_md_agent(agents_dir / f"{role}.md", role, expected_sha=expected_md_sha.get(role))
            if errs:
                host_ok = False
                all_ok = False
            role_reports[role] = {"ok": not errs, "errors": errs}
        target_reports.append({"host": host, "agents_dir": str(agents_dir), "exists": agents_dir.is_dir(), "ok": host_ok, "roles": role_reports})
        if not host_ok:
            all_ok = False

    installer = _load_skills_installer()
    skills_ok = True
    skills_errors: list[str] = []
    if not args.no_skills:
        skill_targets = [sd for _, _, sd in host_entries]
        skills_ok, skills_errors = _run_skills_installer(installer, "check", skills_source, skill_targets)
        if not skills_ok:
            all_ok = False

    multi_bot = _scan_multi_bot_root(bot_root, roles)
    return (0 if all_ok else 1), {
        "mode": "check",
        "all_ok": all_ok,
        "preset": args.preset,
        "scope": args.scope,
        "roles": list(roles),
        "source_errors": source_errors,
        "targets": target_reports,
        "skills_checked": not args.no_skills,
        "skills_ok": skills_ok,
        "skills_errors": skills_errors,
        "orchestrator_bots": multi_bot,
    }


def _doctor_mode(
    args: argparse.Namespace,
    roles: tuple[str, ...],
    agents_source: pathlib.Path,
    skills_source: pathlib.Path,
    host_entries: list[tuple[str, pathlib.Path, pathlib.Path]],
    bot_root: pathlib.Path | None,
    home: pathlib.Path,
) -> tuple[int, dict[str, Any]]:
    check_rc, check_rep = _check_mode(args, roles, agents_source, skills_source, host_entries, bot_root)
    findings: list[dict[str, str]] = []
    if check_rc != 0:
        findings.append({
            "code": "host_parity_failed",
            "severity": "error",
            "target": "hosts",
            "detail": "Host agent definitions or modular skills failed --check validation.",
        })
    findings.extend(_check_codex_hook_status(home))

    installer = _load_skills_installer()
    controller_bots = _load_controller_bots(home)
    multi_bot = check_rep["orchestrator_bots"]
    bot_reports: list[dict[str, Any]] = []
    unmatched_bots: list[dict[str, str]] = []
    paragraph_owners: dict[str, set[str]] = {}

    if multi_bot.get("detected") and bot_root is not None and bot_root.is_dir():
        matched_dirs = {os.path.normcase(os.path.realpath(v["dir"])) for v in multi_bot["matched_roles"].values()}
        for child in sorted(bot_root.iterdir()):
            if not child.is_dir():
                continue
            bj = child / "bot.json"
            if not bj.is_file():
                continue
            if child.name in controller_bots:
                continue
            if os.path.normcase(os.path.realpath(str(child))) not in matched_dirs:
                try:
                    meta = json.loads(bj.read_text(encoding="utf-8"))
                    bname = str(meta.get("name") or child.name)
                except (OSError, json.JSONDecodeError):
                    bname = child.name
                unmatched_bots.append({"dir": child.name, "name": bname})

        for role, info in multi_bot["matched_roles"].items():
            bdir = pathlib.Path(info["dir"])
            if bdir.name in controller_bots:
                continue
            b_findings: list[dict[str, str]] = []
            soul_path = bdir / "SOUL.md"
            soul_bytes = 0
            if soul_path.is_file():
                raw_soul = soul_path.read_bytes()
                soul_bytes = len(raw_soul)
                soul_txt = raw_soul.decode("utf-8", errors="replace")
                if DEAD_SOUL_PATH_RE.search(soul_txt):
                    b_findings.append({
                        "code": "dead_soul_path",
                        "severity": "error",
                        "target": f"{bdir.name}/SOUL.md",
                        "detail": "References nonexistent assets/templates/ROLES.md",
                    })
                for para in set(_extract_soul_paragraphs(soul_txt)):
                    paragraph_owners.setdefault(para, set()).add(bdir.name)

            mem_path = bdir / "MEMORY.md"
            mem_bytes = 0
            mem_lines = 0
            if mem_path.is_file():
                raw_mem = mem_path.read_bytes()
                mem_bytes = len(raw_mem)
                mem_txt = raw_mem.decode("utf-8", errors="replace")
                mem_lines = len(mem_txt.splitlines())
                if mem_bytes > MEMORY_MAX_BYTES or mem_lines > MEMORY_MAX_LINES:
                    b_findings.append({
                        "code": "memory_bloat",
                        "severity": "warn",
                        "target": f"{bdir.name}/MEMORY.md",
                        "detail": f"{mem_bytes} B / {mem_lines} lines exceeds {MEMORY_MAX_BYTES} B / {MEMORY_MAX_LINES} lines",
                    })
                stale_hits = sorted({
                    m.group(0)
                    for ln in mem_txt.splitlines()
                    if not re.search(r"已禁止|严禁|禁止|no longer|abolished", ln, re.I)
                    for m in STALE_MEMORY_RE.finditer(ln)
                })
                if stale_hits:
                    b_findings.append({
                        "code": "stale_memory_directive",
                        "severity": "warn",
                        "target": f"{bdir.name}/MEMORY.md",
                        "detail": f"Contains abolished ritual directive(s): {', '.join(stale_hits)}",
                    })

            stray_files = sorted(
                f.name for f in bdir.iterdir()
                if f.is_file() and f.name not in BOT_ROOT_STANDARD_FILES
            )
            if len(stray_files) > STRAY_FILE_WARN_THRESHOLD:
                b_findings.append({
                    "code": "bot_root_strays",
                    "severity": "warn",
                    "target": bdir.name,
                    "detail": f"{len(stray_files)} stray files in bot home root (threshold {STRAY_FILE_WARN_THRESHOLD})",
                })

            missing_skills: list[str] = []
            if installer is not None:
                skill_role = ROLE_META[role]["skill_role"]
                expected_skills = list(installer.ROLE_PRESETS[skill_role])
                candidate_dirs = [bdir / "skills", bdir / ".agents" / "skills"]
                existing_dirs = [d for d in candidate_dirs if d.is_dir()]
                if not existing_dirs:
                    missing_skills = expected_skills
                else:
                    for sd in existing_dirs:
                        for sk in expected_skills:
                            if not (sd / sk / "SKILL.md").is_file() and sk not in missing_skills:
                                missing_skills.append(sk)
                if missing_skills:
                    b_findings.append({
                        "code": "missing_role_skills",
                        "severity": "error",
                        "target": bdir.name,
                        "detail": f"Missing bound role skill(s): {', '.join(missing_skills)}",
                    })

            findings.extend(b_findings)
            bot_reports.append({
                "role": role,
                "bot_dir": bdir.name,
                "bot_name": info["name"],
                "soul_bytes": soul_bytes,
                "memory_bytes": mem_bytes,
                "memory_lines": mem_lines,
                "stray_count": len(stray_files),
                "missing_skills": missing_skills,
                "findings": b_findings,
            })

        # Detect copy-pasted long SOUL paragraphs shared by >= 3 specialist bots
        clone_hits = {p: sorted(owners) for p, owners in paragraph_owners.items() if len(owners) >= 3}
        if clone_hits:
            affected = sorted({o for owners in clone_hits.values() for o in owners})
            findings.append({
                "code": "soul_boilerplate_clone",
                "severity": "warn",
                "target": ",".join(affected),
                "detail": f"{len(clone_hits)} identical long paragraph(s) (>={BOILERPLATE_MIN_CHARS} chars) duplicated across {len(affected)} specialist bots",
            })

    summary_counts: dict[str, int] = {}
    errors_count = 0
    warns_count = 0
    for f in findings:
        summary_counts[f["code"]] = summary_counts.get(f["code"], 0) + 1
        if f["severity"] == "error":
            errors_count += 1
        elif f["severity"] == "warn":
            warns_count += 1

    ok = errors_count == 0
    return (0 if ok else 1), {
        "mode": "doctor",
        "ok": ok,
        "preset": args.preset,
        "scope": args.scope,
        "errors_count": errors_count,
        "warns_count": warns_count,
        "finding_counts": summary_counts,
        "findings": findings,
        "host_check_ok": check_rc == 0,
        "bots": bot_reports,
        "unmatched_bots": unmatched_bots,
    }


def _uninstall_mode(host_entries: list[tuple[str, pathlib.Path, pathlib.Path]]) -> tuple[int, dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for host, agents_dir, _ in host_entries:
        manifest = _load_manifest(agents_dir)
        removed: list[str] = []
        for fname in sorted(manifest.get("files", {})):
            fp = agents_dir / fname
            if fp.is_file() and not fp.is_symlink():
                fp.unlink()
                removed.append(fname)
        mf = agents_dir / MANIFEST_NAME
        if mf.is_file():
            mf.unlink()
        reports.append({"host": host, "agents_dir": str(agents_dir), "removed": removed})
    return 0, {"mode": "uninstall", "ok": True, "targets": reports}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Bootstrap multi-role engineering subagents and skills across coding hosts.")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Generate/update role definitions and install skills.")
    mode.add_argument("--check", action="store_true", help="Read-only validation of role definitions, TOML parsing, and skills.")
    mode.add_argument("--doctor", action="store_true", help="Read-only health audit of host agents, hooks, skills, and multi-bot SOUL/MEMORY hygiene.")
    mode.add_argument("--uninstall", action="store_true", help="Remove only managed agent files recorded in manifest.")
    p.add_argument("--preset", default="core", choices=sorted(TEAM_PRESETS), help="Team role preset: core (6) or full (8).")
    p.add_argument("--scope", default="user", choices=("user", "project"), help="Install globally under user home or locally in --project.")
    p.add_argument("--project", default=".", help="Project root used when --scope project.")
    p.add_argument("--hosts", help="Comma-separated host list override: claude,codex,agents.")
    p.add_argument("--agents-source", help="Directory containing canonical <role>.md templates.")
    p.add_argument("--skills-source", help="Directory containing <skill>/SKILL.md folders.")
    p.add_argument("--no-skills", action="store_true", help="Skip installing/checking modular skills.")
    p.add_argument("--bot-root", help="Explicit multi-bot home root to scan for matching roles.")
    p.add_argument("--sync-bots", action="store_true", help="Sync role-specific skills to matched bots without touching SOUL.md.")
    p.add_argument("--sync-souls", action="store_true", help="With --apply --sync-bots, back up and write sharp role-specific SOUL.md files for specialist bots (never touches controller).")
    p.add_argument("--home", help="Override user home directory (for isolated tests).")
    p.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.sync_souls and not (args.apply and args.sync_bots):
        print("init_team error: --sync-souls requires --apply --sync-bots", file=sys.stderr)
        return 2
    home = pathlib.Path(args.home).expanduser() if args.home else pathlib.Path.home()
    project = pathlib.Path(args.project).expanduser()
    agents_source = pathlib.Path(args.agents_source).expanduser() if args.agents_source else _default_agents_source()
    skills_source = pathlib.Path(args.skills_source).expanduser() if args.skills_source else _default_skills_source()
    roles = TEAM_PRESETS[args.preset]
    hosts = _parse_hosts(args.hosts, args.scope, home)
    host_entries = _host_dirs(hosts, args.scope, home, project)

    if args.bot_root:
        bot_root: pathlib.Path | None = pathlib.Path(args.bot_root).expanduser()
    elif args.scope == "user" and (home / ".orca" / "bots").is_dir():
        bot_root = home / ".orca" / "bots"
    else:
        bot_root = None

    if args.apply:
        rc, report = _apply_mode(args, roles, agents_source, skills_source, host_entries, bot_root, home)
    elif args.check:
        rc, report = _check_mode(args, roles, agents_source, skills_source, host_entries, bot_root)
    elif args.doctor:
        rc, report = _doctor_mode(args, roles, agents_source, skills_source, host_entries, bot_root, home)
    else:
        rc, report = _uninstall_mode(host_entries)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        label = "OK" if rc == 0 else "FAIL"
        print(f"init_team ({report['mode']}): {label} | preset={args.preset} | scope={args.scope} | hosts={','.join(hosts)}")
        for t in report.get("targets", []):
            if report["mode"] == "check":
                bad = [r for r, v in t["roles"].items() if not v["ok"]]
                print(f"  {t['host']} ({t['agents_dir']}): {'ok' if t['ok'] else 'FAIL bad=' + ','.join(bad)}")
            elif report["mode"] == "apply":
                print(f"  {t['host']} ({t['agents_dir']}): wrote {t['written_count']} roles")
            elif report["mode"] == "doctor":
                pass
            else:
                print(f"  {t['host']} ({t['agents_dir']}): removed {len(t['removed'])} files")
        if report["mode"] == "doctor":
            print(f"  errors={report['errors_count']} warns={report['warns_count']} counts={report['finding_counts']}")
            for f in report["findings"]:
                print(f"  [{f['severity'].upper()}] {f['code']} ({f['target']}): {f['detail']}")
            if report["unmatched_bots"]:
                print(f"  [INFO] unmatched_bots: {', '.join(b['dir'] + '(' + b['name'] + ')' for b in report['unmatched_bots'])}")
        if report.get("skills_errors"):
            print(f"  skills_errors: {report['skills_errors']}")
        mb = report.get("orchestrator_bots") or {}
        if mb.get("detected"):
            print(f"  bots: matched={len(mb['matched_roles'])} missing={len(mb['missing_roles'])}")
            for m in mb["missing_roles"]:
                print(f"    missing {m['role']} ({m['display_name']}): {' '.join(m['suggested_offer_cmd'])}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
