#!/usr/bin/env python3
"""Cross-platform installer for team-guard hooks across Claude Code, Codex, and Antigravity."""
from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys

ALL_HOSTS = ("claude", "codex", "antigravity")
CLAUDE_EVENTS = (
    ("PreToolUse", "Bash|PowerShell|Write|Edit|MultiEdit", "claude-pretool"),
    ("PostToolUse", "Write|Edit|MultiEdit", "claude-posttool"),
    ("SessionStart", None, "claude-session"),
    ("SubagentStart", None, "claude-subagent"),
)
CODEX_EVENTS = (
    ("PreToolUse", None, "codex-pretool"),
    ("PostToolUse", None, "codex-posttool"),
    ("SessionStart", None, "codex-session"),
    ("SubagentStart", None, "codex-subagent"),
)
AGY_PRETOOL_MATCHER = (
    "run_command|write_file|edit_file|write_to_file|"
    "replace_file_content|multi_replace_file_content"
)
AGY_POSTTOOL_MATCHER = (
    "write_file|edit_file|write_to_file|"
    "replace_file_content|multi_replace_file_content"
)


def _find_guard_source() -> pathlib.Path:
    here = pathlib.Path(__file__).resolve().parent
    candidates = (
        here / "team_guard.py",
        here.parent / "hooks" / "team_guard.py",
    )
    for cand in candidates:
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Could not locate team_guard.py near {here}")


def _resolve_os(os_arg: str) -> str:
    if os_arg == "auto":
        return "windows" if os.name == "nt" else "posix"
    return os_arg


def _detect_hosts(home: pathlib.Path, hosts_arg: str | None) -> list[str]:
    if hosts_arg:
        selected = [h.strip().lower() for h in hosts_arg.split(",") if h.strip()]
        invalid = [h for h in selected if h not in ALL_HOSTS]
        if invalid:
            raise ValueError(f"Unsupported hosts: {', '.join(invalid)}")
        return selected

    detected: list[str] = []
    if (home / ".claude").is_dir():
        detected.append("claude")
    if (home / ".codex").is_dir():
        detected.append("codex")
    if (home / ".gemini" / "config").is_dir():
        detected.append("antigravity")
    return detected


def _detect_orca_controllers(home: pathlib.Path, override: list[str] | None) -> tuple[bool, list[str]]:
    bots_dir = home / ".orca" / "bots"
    orca_detected = bots_dir.is_dir()
    if override is not None:
        cleaned = []
        for item in override:
            name = item.strip().lower()
            if name and name not in cleaned:
                cleaned.append(name)
        return orca_detected, cleaned

    if not orca_detected:
        return False, []

    controllers: list[str] = []
    for entry in sorted(bots_dir.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir():
            continue
        soul = entry / "SOUL.md"
        if not soul.is_file():
            continue
        try:
            text = soul.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if re.search(r"\bcontroller\b", text, re.I):
            controllers.append(entry.name.lower())
    return True, controllers


def _host_config_path(home: pathlib.Path, host: str) -> pathlib.Path:
    if host == "claude":
        return home / ".claude" / "settings.json"
    if host == "codex":
        return home / ".codex" / "hooks.json"
    return home / ".gemini" / "config" / "hooks.json"


def _wrapper_specs(hosts: list[str]) -> list[tuple[str, str, str]]:
    specs: list[tuple[str, str, str]] = []
    if "claude" in hosts:
        for ev, _matcher, stem in CLAUDE_EVENTS:
            specs.append((stem, "claude", ev))
    if "codex" in hosts:
        for ev, _matcher, stem in CODEX_EVENTS:
            specs.append((stem, "codex", ev))
    if "antigravity" in hosts:
        specs.append(("agy-pretool", "antigravity", "PreToolUse"))
        specs.append(("agy-posttool", "antigravity", "PostToolUse"))
        specs.append(("agy-session", "antigravity", "SessionStart"))
    return specs


def _all_wrapper_stems() -> list[str]:
    return [stem for stem, _, _ in _wrapper_specs(list(ALL_HOSTS))]


def _format_cmd_path(path: pathlib.Path, target_os: str, prefer_posix: bool = False) -> str:
    if prefer_posix or target_os == "posix":
        return path.as_posix()
    return str(path).replace("/", "\\")


def _wrapper_content(
    target_os: str,
    python_exec: str,
    guard_path: pathlib.Path,
    host: str,
    event: str,
) -> str:
    guard_str = _format_cmd_path(guard_path, target_os)
    if target_os == "windows":
        py_str = python_exec.replace("/", "\\")
        if host == "antigravity":
            return (
                "@echo off\r\n"
                f'"{py_str}" -I -S -X utf8 -B "{guard_str}" {host} {event} || echo {{}}\r\n'
                "exit /b 0\r\n"
            )
        return (
            "@echo off\r\n"
            f'"{py_str}" -I -S -X utf8 -B "{guard_str}" {host} {event} || exit /b 0\r\n'
        )

    py_str = python_exec.replace("\\", "/")
    if host == "antigravity":
        return (
            "#!/usr/bin/env sh\n"
            f'"{py_str}" -I -S -X utf8 -B "{guard_str}" {host} {event} || echo \'{{}}\'\n'
            "exit 0\n"
        )
    return (
        "#!/usr/bin/env sh\n"
        f'"{py_str}" -I -S -X utf8 -B "{guard_str}" {host} {event} || exit 0\n'
    )


def _is_team_guard_entry(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    cmd = entry.get("command")
    if isinstance(cmd, str) and "team-guard" in cmd.replace("\\", "/").lower():
        return True
    hooks = entry.get("hooks")
    if isinstance(hooks, list):
        for h in hooks:
            if isinstance(h, dict):
                h_cmd = h.get("command")
                if isinstance(h_cmd, str) and "team-guard" in h_cmd.replace("\\", "/").lower():
                    return True
    return False


def _read_json_dict(path: pathlib.Path) -> tuple[dict, bool]:
    if not path.is_file():
        return {}, False
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return {}, True
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return obj, True


def _write_json_with_backup(
    target_path: pathlib.Path,
    new_data: dict,
    backup_dir: pathlib.Path,
    backup_prefix: str,
) -> tuple[bool, str | None]:
    serialized = json.dumps(new_data, indent=2, ensure_ascii=False) + "\n"
    existing_raw = target_path.read_text(encoding="utf-8") if target_path.is_file() else None
    if existing_raw == serialized:
        return False, None

    backup_path_str: str | None = None
    if target_path.is_file():
        backup_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        bak_path = backup_dir / f"{backup_prefix}-{ts}.json.bak"
        idx = 1
        while bak_path.exists():
            bak_path = backup_dir / f"{backup_prefix}-{ts}-{idx}.json.bak"
            idx += 1
        shutil.copy2(target_path, bak_path)
        backup_path_str = str(bak_path)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(serialized, encoding="utf-8", newline="\n")
    json.loads(target_path.read_text(encoding="utf-8"))
    return True, backup_path_str


def _sync_claude_or_codex(
    host: str,
    cfg_path: pathlib.Path,
    install_dir: pathlib.Path,
    ext: str,
    target_os: str,
    apply_mode: bool,
    backup_dir: pathlib.Path,
) -> dict:
    data, existed = _read_json_dict(cfg_path)
    events = CLAUDE_EVENTS if host == "claude" else CODEX_EVENTS
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError(f"Expected hooks object in {cfg_path}")

    for ev_name, matcher, stem in events:
        arr = hooks.get(ev_name)
        if arr is None:
            arr_list: list = []
        elif isinstance(arr, list):
            arr_list = [item for item in arr if not _is_team_guard_entry(item)]
        else:
            raise ValueError(f"Expected hooks.{ev_name} list in {cfg_path}")

        if apply_mode:
            wrapper = install_dir / f"{stem}{ext}"
            cmd_path = _format_cmd_path(wrapper, target_os, prefer_posix=True)
            entry: dict = {}
            if matcher:
                entry["matcher"] = matcher
            entry["hooks"] = [{"type": "command", "command": cmd_path, "timeout": 10}]
            arr_list.append(entry)

        if arr_list:
            hooks[ev_name] = arr_list
        else:
            hooks.pop(ev_name, None)

    prefix = "claude-settings" if host == "claude" else "codex-hooks"
    if not apply_mode and not existed:
        return {"path": str(cfg_path), "changed": False, "backup": None}
    changed, bak = _write_json_with_backup(cfg_path, data, backup_dir, prefix)
    return {"path": str(cfg_path), "changed": changed, "backup": bak}


def _sync_antigravity(
    cfg_path: pathlib.Path,
    install_dir: pathlib.Path,
    ext: str,
    target_os: str,
    apply_mode: bool,
    backup_dir: pathlib.Path,
) -> dict:
    data, existed = _read_json_dict(cfg_path)
    if apply_mode:
        pre_cmd = _format_cmd_path(install_dir / f"agy-pretool{ext}", target_os)
        post_cmd = _format_cmd_path(install_dir / f"agy-posttool{ext}", target_os)
        ses_cmd = _format_cmd_path(install_dir / f"agy-session{ext}", target_os)
        data["team-guard"] = {
            "PreToolUse": [
                {
                    "matcher": AGY_PRETOOL_MATCHER,
                    "hooks": [{"type": "command", "command": pre_cmd, "timeout": 10}],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": AGY_POSTTOOL_MATCHER,
                    "hooks": [{"type": "command", "command": post_cmd, "timeout": 10}],
                }
            ],
            "SessionStart": [
                {
                    "type": "command",
                    "command": ses_cmd,
                    "timeout": 10,
                }
            ],
        }
    else:
        data.pop("team-guard", None)

    if not apply_mode and not existed:
        return {"path": str(cfg_path), "changed": False, "backup": None}
    changed, bak = _write_json_with_backup(cfg_path, data, backup_dir, "gemini-hooks")
    return {"path": str(cfg_path), "changed": changed, "backup": bak}


def _git_global_env(home: pathlib.Path) -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_CONFIG_GLOBAL"] = str(home / ".gitconfig")
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    return env


def _git_hooks_dir(install_dir: pathlib.Path) -> pathlib.Path:
    return install_dir / "git-hooks"


def _git_hook_script_content(hook_name: str, python_exec: str, guard_path: pathlib.Path) -> str:
    py_posix = python_exec.replace("\\", "/")
    guard_posix = guard_path.as_posix()
    subcmd = "--git-pre-commit" if hook_name == "pre-commit" else "--git-pre-push"
    return (
        "#!/bin/sh\n"
        f'if [ -x "{py_posix}" ]; then\n'
        f'  exec "{py_posix}" -I -S -X utf8 -B "{guard_posix}" {subcmd} "$@"\n'
        "fi\n"
        'if command -v python >/dev/null 2>&1 && python -c "" >/dev/null 2>&1; then\n'
        f'  exec python -I -S -X utf8 -B "{guard_posix}" {subcmd} "$@"\n'
        "fi\n"
        'if command -v python3 >/dev/null 2>&1 && python3 -c "" >/dev/null 2>&1; then\n'
        f'  exec python3 -I -S -X utf8 -B "{guard_posix}" {subcmd} "$@"\n'
        "fi\n"
        "exit 0\n"
    )


def _get_global_git_hooks_path(home: pathlib.Path) -> str:
    try:
        r = subprocess.run(
            ["git", "config", "--global", "--get", "core.hooksPath"],
            env=_git_global_env(home),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=5.0,
        )
        if r.returncode == 0:
            return r.stdout.strip()
    except Exception:
        pass
    return ""


def _set_global_git_hooks_path(home: pathlib.Path, value: str | None) -> bool:
    cmd = (
        ["git", "config", "--global", "core.hooksPath", value]
        if value
        else ["git", "config", "--global", "--unset", "core.hooksPath"]
    )
    try:
        r = subprocess.run(cmd, env=_git_global_env(home), capture_output=True, timeout=5.0)
        return r.returncode == 0 or (value is None and r.returncode == 5)
    except Exception:
        return False


def _norm_hook_path(p: str) -> str:
    return p.strip().replace("\\", "/").rstrip("/").lower()


def _check_codex_approval(home: pathlib.Path, cfg_path: pathlib.Path, data: dict) -> tuple[bool | None, list[str]]:
    toml_path = home / ".codex" / "config.toml"
    if not toml_path.is_file():
        return None, []
    try:
        toml_txt = toml_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None, []
    if "[hooks.state" not in toml_txt:
        return None, []

    ev_map = {
        "SessionStart": "session_start",
        "PreToolUse": "pre_tool_use",
        "PostToolUse": "post_tool_use",
        "SubagentStart": "subagent_start",
    }
    hooks_obj = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks_obj, dict):
        return None, []

    expected: list[tuple[str, str]] = []
    for ev_name, ev_snake in ev_map.items():
        groups = hooks_obj.get(ev_name)
        if not isinstance(groups, list):
            continue
        for g_idx, grp in enumerate(groups):
            if not isinstance(grp, dict):
                continue
            subhooks = grp.get("hooks")
            if not isinstance(subhooks, list):
                continue
            for h_idx, h_item in enumerate(subhooks):
                if isinstance(h_item, dict) and "team-guard" in str(h_item.get("command") or "").lower():
                    expected.append((ev_name, f"{ev_snake}:{g_idx}:{h_idx}"))

    if not expected:
        return False, list(ev_map.keys())

    # Parse [hooks.state.'<path>:<ev>:<g>:<h>'] sections and collect approved suffixes
    cfg_norm = _norm_hook_path(str(cfg_path))
    approved_suffixes: set[str] = set()
    cur_suffix: str | None = None
    cur_enabled = False

    def _flush() -> None:
        if cur_suffix and cur_enabled:
            approved_suffixes.add(cur_suffix)

    for raw_line in toml_txt.splitlines():
        s = raw_line.strip()
        if s.startswith("["):
            _flush()
            cur_suffix = None
            cur_enabled = False
            m = re.match(r"""^\[hooks\.state\.(?:'([^']+)'|"([^"]+)")\]$""", s)
            if m:
                full_key = (m.group(1) or m.group(2) or "").replace("\\", "/")
                parts = full_key.rsplit(":", 3)
                if len(parts) == 4:
                    k_path, k_ev, k_g, k_h = parts
                    if _norm_hook_path(k_path) == cfg_norm or k_path.lower().endswith("/.codex/hooks.json"):
                        cur_suffix = f"{k_ev}:{k_g}:{k_h}"
        elif cur_suffix is not None and re.match(r"^enabled\s*=\s*true\b", s, re.I):
            cur_enabled = True
    _flush()

    unapproved = [ev_name for ev_name, suffix in expected if suffix not in approved_suffixes]
    return len(unapproved) == 0, list(dict.fromkeys(unapproved))


def _check_host_status(
    host: str,
    cfg_path: pathlib.Path,
    install_dir: pathlib.Path,
    ext: str,
    home: pathlib.Path | None = None,
) -> dict:
    info: dict = {"path": str(cfg_path), "exists": cfg_path.is_file(), "installed": False}
    if not cfg_path.is_file():
        return info
    try:
        data, _ = _read_json_dict(cfg_path)
    except Exception as exc:
        info["error"] = str(exc)
        return info

    if host in ("claude", "codex"):
        hooks = data.get("hooks") or {}
        events = CLAUDE_EVENTS if host == "claude" else CODEX_EVENTS
        missing: list[str] = []
        for ev_name, _matcher, stem in events:
            wrapper_ok = (install_dir / f"{stem}{ext}").is_file()
            entries = hooks.get(ev_name) if isinstance(hooks, dict) else None
            mounted = isinstance(entries, list) and any(
                _is_team_guard_entry(it) and stem in json.dumps(it, ensure_ascii=False).lower()
                for it in entries
            )
            if not (wrapper_ok and mounted):
                missing.append(ev_name)
        info["missing_events"] = missing
        info["installed"] = not missing
        if host == "codex" and home is not None:
            approved, unapproved = _check_codex_approval(home, cfg_path, data)
            if approved is not None:
                info["approved_in_config"] = approved
                info["unapproved_events"] = unapproved
        return info

    tg = data.get("team-guard")
    pre_ok = (
        isinstance(tg, dict)
        and isinstance(tg.get("PreToolUse"), list)
        and any(_is_team_guard_entry(it) for it in tg["PreToolUse"])
        and (install_dir / f"agy-pretool{ext}").is_file()
    )
    post_ok = (
        isinstance(tg, dict)
        and isinstance(tg.get("PostToolUse"), list)
        and any(_is_team_guard_entry(it) for it in tg["PostToolUse"])
        and (install_dir / f"agy-posttool{ext}").is_file()
    )
    ses_ok = (
        isinstance(tg, dict)
        and isinstance(tg.get("SessionStart"), list)
        and any(_is_team_guard_entry(it) for it in tg["SessionStart"])
        and (install_dir / f"agy-session{ext}").is_file()
    )
    missing = []
    if not pre_ok:
        missing.append("PreToolUse")
    if not post_ok:
        missing.append("PostToolUse")
    if not ses_ok:
        missing.append("SessionStart")
    info["missing_events"] = missing
    info["installed"] = not missing
    return info


def run_installer(args: argparse.Namespace) -> dict:
    home = pathlib.Path(args.home).expanduser()
    install_dir = pathlib.Path(args.install_dir).expanduser() if args.install_dir else home / ".agents" / "team-guard"
    target_os = _resolve_os(args.os)
    ext = ".cmd" if target_os == "windows" else ".sh"
    hosts = _detect_hosts(home, args.hosts)
    orca_detected, controller_bots = _detect_orca_controllers(home, args.controller)
    config_path = install_dir / "config.json"

    if args.apply:
        mode = "apply"
    elif args.uninstall:
        mode = "uninstall"
    else:
        mode = "check"

    result: dict = {
        "mode": mode,
        "os": target_os,
        "home": str(home),
        "install_dir": str(install_dir),
        "config_path": str(config_path),
        "orca_detected": orca_detected,
        "controller_bots": controller_bots,
        "hosts": {},
        "warnings": [],
    }
    manage_git_hooks = not bool(getattr(args, "no_git_hooks", False))
    git_hooks_dir = _git_hooks_dir(install_dir)
    git_hooks_posix = git_hooks_dir.as_posix()

    if mode == "check":
        guard_ok = (install_dir / "team_guard.py").is_file()
        cfg_ok = False
        if config_path.is_file():
            try:
                json.loads(config_path.read_text(encoding="utf-8"))
                cfg_ok = True
            except Exception:
                cfg_ok = False
        result["guard_script_present"] = guard_ok
        result["config_valid"] = cfg_ok
        for h in hosts:
            h_info = _check_host_status(h, _host_config_path(home, h), install_dir, ext, home=home)
            result["hosts"][h] = h_info
            if h == "codex" and h_info.get("approved_in_config") is False:
                unapp = ", ".join(h_info.get("unapproved_events") or [])
                result["warnings"].append(
                    f"Codex CLI has unapproved team-guard hooks ({unapp}). "
                    "Open /hooks inside Codex to approve them; standard Git pre-commit/pre-push hooks stay active meanwhile."
                )
        cur_hooks_path = _get_global_git_hooks_path(home)
        result["git_hooks"] = {
            "enabled": manage_git_hooks,
            "hooks_path": str(git_hooks_dir),
            "pre_commit_present": (git_hooks_dir / "pre-commit").is_file(),
            "pre_push_present": (git_hooks_dir / "pre-push").is_file(),
            "global_hooks_path": cur_hooks_path,
            "global_configured": bool(cur_hooks_path and _norm_hook_path(cur_hooks_path) == _norm_hook_path(git_hooks_posix)),
        }
        result["all_installed"] = (
            guard_ok
            and cfg_ok
            and bool(hosts)
            and all(result["hosts"][h].get("installed") for h in hosts)
        )
        return result

    backup_dir = install_dir / "backups"

    if mode == "apply":
        install_dir.mkdir(parents=True, exist_ok=True)
        src_guard = _find_guard_source()
        dst_guard = install_dir / "team_guard.py"
        if src_guard.resolve() != dst_guard.resolve():
            shutil.copy2(src_guard, dst_guard)

        existing_cfg: dict = {}
        if config_path.is_file():
            try:
                loaded, _ = _read_json_dict(config_path)
                existing_cfg = loaded
            except Exception:
                existing_cfg = {}

        prev_git_hooks_path = existing_cfg.get("previous_git_hooks_path")
        if not isinstance(prev_git_hooks_path, str):
            prev_git_hooks_path = ""

        git_hooks_res: dict = {"enabled": manage_git_hooks, "hooks_path": str(git_hooks_dir), "global_configured": False}
        if manage_git_hooks:
            cur_hp = _get_global_git_hooks_path(home)
            if cur_hp and _norm_hook_path(cur_hp) != _norm_hook_path(git_hooks_posix) and not prev_git_hooks_path:
                prev_git_hooks_path = cur_hp
            git_hooks_dir.mkdir(parents=True, exist_ok=True)
            written_git: list[str] = []
            for h_name in ("pre-commit", "pre-push"):
                hp = git_hooks_dir / h_name
                hp.write_bytes(_git_hook_script_content(h_name, args.python, dst_guard).encode("utf-8"))
                try:
                    os.chmod(hp, 0o755)
                except OSError:
                    pass
                written_git.append(str(hp))
            configured = _set_global_git_hooks_path(home, git_hooks_posix)
            git_hooks_res = {
                "enabled": True,
                "hooks_path": str(git_hooks_dir),
                "scripts": written_git,
                "global_configured": configured,
                "previous_git_hooks_path": prev_git_hooks_path,
            }
        result["git_hooks"] = git_hooks_res

        cfg_obj = {
            "orca_detected": orca_detected,
            "controller_bots": controller_bots,
            "extra_blocked_commands": existing_cfg.get("extra_blocked_commands")
            if isinstance(existing_cfg.get("extra_blocked_commands"), list)
            else [],
            "allow_bot_root_files": existing_cfg.get("allow_bot_root_files")
            if isinstance(existing_cfg.get("allow_bot_root_files"), list)
            else [],
            "previous_git_hooks_path": prev_git_hooks_path,
        }
        config_path.write_text(json.dumps(cfg_obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")

        wrappers_written: list[str] = []
        for stem, host, ev in _wrapper_specs(hosts):
            w_path = install_dir / f"{stem}{ext}"
            content = _wrapper_content(target_os, args.python, dst_guard, host, ev)
            w_path.write_bytes(content.encode("utf-8"))
            if target_os == "posix":
                try:
                    cur_mode = w_path.stat().st_mode
                    os.chmod(w_path, cur_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                except OSError:
                    pass
            wrappers_written.append(str(w_path))
        result["wrappers"] = wrappers_written

        for h in hosts:
            cfg_p = _host_config_path(home, h)
            if h in ("claude", "codex"):
                result["hosts"][h] = _sync_claude_or_codex(h, cfg_p, install_dir, ext, target_os, True, backup_dir)
            else:
                result["hosts"][h] = _sync_antigravity(cfg_p, install_dir, ext, target_os, True, backup_dir)
        return result

    for h in hosts:
        cfg_p = _host_config_path(home, h)
        if h in ("claude", "codex"):
            result["hosts"][h] = _sync_claude_or_codex(h, cfg_p, install_dir, ext, target_os, False, backup_dir)
        else:
            result["hosts"][h] = _sync_antigravity(cfg_p, install_dir, ext, target_os, False, backup_dir)

    removed_wrappers: list[str] = []
    for stem in _all_wrapper_stems():
        for w_ext in (".cmd", ".sh"):
            wp = install_dir / f"{stem}{w_ext}"
            if wp.is_file():
                wp.unlink()
                removed_wrappers.append(str(wp))
    result["removed_wrappers"] = removed_wrappers

    if manage_git_hooks:
        removed_git: list[str] = []
        for h_name in ("pre-commit", "pre-push"):
            hp = git_hooks_dir / h_name
            if hp.is_file():
                hp.unlink()
                removed_git.append(str(hp))
        try:
            if git_hooks_dir.is_dir() and not any(git_hooks_dir.iterdir()):
                git_hooks_dir.rmdir()
        except OSError:
            pass
        cur_hp = _get_global_git_hooks_path(home)
        prev_hp = ""
        if config_path.is_file():
            try:
                loaded_cfg, _ = _read_json_dict(config_path)
                raw_prev = loaded_cfg.get("previous_git_hooks_path")
                if isinstance(raw_prev, str) and raw_prev.strip():
                    prev_hp = raw_prev.strip()
            except Exception:
                prev_hp = ""
        restored = False
        if cur_hp and _norm_hook_path(cur_hp) == _norm_hook_path(git_hooks_posix):
            restored = _set_global_git_hooks_path(home, prev_hp or None)
        result["git_hooks"] = {
            "enabled": True,
            "removed_scripts": removed_git,
            "restored_previous": prev_hp or None,
            "global_hooks_updated": restored,
        }
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Portable installer for team-guard hooks.")
    mode_grp = parser.add_mutually_exclusive_group()
    mode_grp.add_argument("--check", action="store_true", help="Inspect current installation (default)")
    mode_grp.add_argument("--apply", action="store_true", help="Install wrappers, config.json, and mount hooks")
    mode_grp.add_argument("--uninstall", action="store_true", help="Remove team-guard hooks while keeping user hooks")
    parser.add_argument("--home", default=str(pathlib.Path.home()), help="Target user home directory")
    parser.add_argument("--install-dir", default="", help="Override <home>/.agents/team-guard")
    parser.add_argument("--python", default=sys.executable, help="Python executable path for generated wrappers")
    parser.add_argument("--os", choices=["auto", "windows", "posix"], default="auto", help="Wrapper style")
    parser.add_argument("--hosts", default="", help="Comma-separated hosts (claude,codex,antigravity)")
    parser.add_argument("--controller", action="append", default=None, help="Explicit controller bot dir name (repeatable)")
    parser.add_argument("--no-git-hooks", action="store_true", help="Skip managing global Git pre-commit/pre-push hooksPath")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.hosts:
        args.hosts = None
    res = run_installer(args)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(f"team-guard {res['mode']} ({res['os']}) -> hosts={list(res['hosts'].keys())} controllers={res['controller_bots']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
