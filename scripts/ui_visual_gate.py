#!/usr/bin/env python3
"""Mechanical gate for real-browser visual evidence manifests."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
import subprocess
import sys
from datetime import datetime
from pathlib import Path

VIEWPORTS = {(3840, 2160), (2560, 1440), (1440, 900), (1280, 720), (390, 844)}
PAGE_TYPES = {"reading", "workspace", "form_detail"}
ROLE_LENS_ROLES = {"end_user", "manager", "owner"}
DATA_STATES = {"empty", "seeded"}
EXTRA_STATES = {"loading", "error"}
REQUIRED_MACHINE_KEYS = (
    "scrollWidth", "consoleErrors", "pageErrors", "unhandledRejections",
    "sameOriginApiErrors", "visibleText", "visibleBlacklistedText",
    "brokenImages", "stretchedImages", "contrastViolations", "tokenSource",
    "headingHierarchy", "keyEntrypoints", "viewportWidth", "containerRect",
    "sideGutters", "utilizationRatio", "pageType",
)
BLACKLIST_RE = re.compile(
    r"(?:/api/|\b(?:enabled|sourceRetained|AUTH_REQUIRED|HTTP\s*[45]\d\d)\b|"
    r"\b(?:TBD|JSON|database\s+id|internal\s+field)\b)", re.I)
HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$", re.I)


class GateError(ValueError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def nonempty_string(value, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GateError(f"{name}: required non-empty string")
    return value.strip()


def iso_timestamp(value, name: str) -> str:
    text = nonempty_string(value, name)
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise GateError(f"{name}: invalid ISO timestamp") from exc
    return text


def resolve_file(manifest_path: Path, value, name: str) -> Path:
    rel = nonempty_string(value, name)
    if rel.replace("\\", "/").startswith("//"):
        raise GateError(f"{name}: network paths are not accepted")
    path = (manifest_path.parent / rel).resolve()
    try:
        path.relative_to(manifest_path.parent.resolve())
    except ValueError as exc:
        raise GateError(f"{name}: file must stay under the manifest directory") from exc
    if not path.is_file():
        raise GateError(f"{name}: file does not exist: {rel}")
    return path


def git_head(project_root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(project_root), "rev-parse", "HEAD"],
            check=False, capture_output=True, text=True, encoding="utf-8", timeout=5,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise GateError(f"projectRoot: unable to read git HEAD: {exc}") from exc
    if result.returncode != 0 or not result.stdout.strip():
        raise GateError("projectRoot: not a readable git repository")
    return result.stdout.strip()


def current_commit(data: dict, expected_commit: str | None) -> str:
    manifest_commit = nonempty_string(data.get("commit"), "commit")
    if expected_commit:
        expected = nonempty_string(expected_commit, "expectedCommit")
        if manifest_commit != expected:
            raise GateError(f"BLOCKED: manifest commit {manifest_commit} does not match expected commit {expected}")
        return expected
    project_root = data.get("projectRoot")
    if not project_root:
        raise GateError("BLOCKED: provide projectRoot or --expected-commit")
    actual = git_head(Path(nonempty_string(project_root, "projectRoot")).resolve())
    if manifest_commit != actual:
        raise GateError(f"BLOCKED: manifest commit {manifest_commit} does not match git HEAD {actual}")
    return actual


def read_png_dimensions(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise GateError(f"screenshot: not a valid PNG file: {path.name}")
    if raw[12:16] != b"IHDR" or struct.unpack(">I", raw[8:12])[0] != 13 or len(raw) < 33:
        raise GateError(f"screenshot: PNG IHDR missing or malformed: {path.name}")
    width, height = struct.unpack(">II", raw[16:24])
    if width <= 0 or height <= 0:
        raise GateError(f"screenshot: PNG dimensions must be positive: {path.name}")
    return width, height


def check_array(value, name: str) -> list:
    if not isinstance(value, list):
        raise GateError(f"{name}: expected array")
    return value


def check_machine(machine, label: str) -> list[str]:
    if not isinstance(machine, dict):
        raise GateError(f"{label}.machine: required object")
    missing = [key for key in REQUIRED_MACHINE_KEYS if key not in machine]
    if missing:
        raise GateError(f"{label}.machine: missing {', '.join(missing)}")
    failures: list[str] = []
    viewport_width = machine["viewportWidth"]
    if isinstance(viewport_width, bool) or not isinstance(viewport_width, int) or viewport_width not in {3840, 2560, 1440, 1280, 390}:
        raise GateError(f"{label}.machine.viewportWidth: use 3840, 2560, 1440, 1280 or 390")
    page_type = machine["pageType"]
    if page_type not in PAGE_TYPES:
        raise GateError(f"{label}.machine.pageType: use reading, workspace or form_detail")
    rect = machine["containerRect"]
    if not isinstance(rect, dict):
        raise GateError(f"{label}.machine.containerRect: expected object")
    for key in ("left", "right", "width"):
        value = rect.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise GateError(f"{label}.machine.containerRect.{key}: expected finite number >= 0")
    if rect["width"] <= 0 or rect["left"] + rect["width"] > viewport_width + 1:
        raise GateError(f"{label}.machine.containerRect: outside viewport")
    if abs(rect["right"] - (rect["left"] + rect["width"])) > 2:
        raise GateError(f"{label}.machine.containerRect.right: must equal left + width")
    gutters = machine["sideGutters"]
    if not isinstance(gutters, dict):
        raise GateError(f"{label}.machine.sideGutters: expected object")
    for key in ("left", "right"):
        value = gutters.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise GateError(f"{label}.machine.sideGutters.{key}: expected finite number >= 0")
    if abs(gutters["left"] - rect["left"]) > 2 or abs(gutters["right"] - (viewport_width - rect["left"] - rect["width"])) > 2:
        raise GateError(f"{label}.machine.sideGutters: does not match container rect")
    utilization = machine["utilizationRatio"]
    if isinstance(utilization, bool) or not isinstance(utilization, (int, float)) or not math.isfinite(utilization) or not 0 <= utilization <= 1:
        raise GateError(f"{label}.machine.utilizationRatio: expected number in [0, 1]")
    expected_utilization = rect["width"] / viewport_width
    if abs(utilization - expected_utilization) > 0.02:
        raise GateError(f"{label}.machine.utilizationRatio: does not match container width")
    if viewport_width >= 2560 and page_type == "workspace" and utilization < 0.55:
        failures.append("workspace container too narrow on wide viewport")
    if viewport_width >= 2560 and page_type == "reading" and utilization > 0.72:
        failures.append("reading column too wide on wide viewport")
    if viewport_width >= 1280 and page_type == "form_detail" and utilization < 0.42:
        failures.append("form/detail container too narrow")
    if page_type == "form_detail":
        if not nonempty_string(machine.get("containerRule"), f"{label}.machine.containerRule"):
            raise GateError(f"{label}.machine.containerRule: required for form_detail")
        if not nonempty_string(machine.get("widthRationale"), f"{label}.machine.widthRationale"):
            raise GateError(f"{label}.machine.widthRationale: required for form_detail")
    if viewport_width == 390 and machine["scrollWidth"] is True:
        failures.append("mobile horizontal overflow")
    if not isinstance(machine["scrollWidth"], bool):
        raise GateError(f"{label}.machine.scrollWidth: expected boolean")
    if machine["scrollWidth"]:
        failures.append("scrollWidth overflow")
    for key in ("consoleErrors", "pageErrors", "unhandledRejections", "sameOriginApiErrors", "visibleBlacklistedText", "brokenImages", "stretchedImages"):
        value = check_array(machine[key], f"{label}.machine.{key}")
        if any(not isinstance(item, (str, dict)) for item in value):
            raise GateError(f"{label}.machine.{key}: entries must be strings or objects")
        if value:
            failures.append(f"{key}={len(value)}")
    visible = machine["visibleText"]
    if isinstance(visible, list):
        if any(not isinstance(item, str) for item in visible):
            raise GateError(f"{label}.machine.visibleText: list entries must be strings")
        visible_text = "\n".join(visible)
    elif isinstance(visible, str):
        visible_text = visible
    else:
        raise GateError(f"{label}.machine.visibleText: expected string or string array")
    rescanned = BLACKLIST_RE.findall(visible_text)
    if rescanned:
        failures.append(f"visibleText blacklist={len(rescanned)}")
    contrast = check_array(machine["contrastViolations"], f"{label}.machine.contrastViolations")
    for index, item in enumerate(contrast):
        if not isinstance(item, dict):
            raise GateError(f"{label}.machine.contrastViolations[{index}]: expected object")
        ratio = item.get("ratio")
        threshold = item.get("threshold", 4.5)
        if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not math.isfinite(ratio) or ratio < 0:
            raise GateError(f"{label}.machine.contrastViolations[{index}].ratio: expected finite number >= 0")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 < threshold <= 21:
            raise GateError(f"{label}.machine.contrastViolations[{index}].threshold: expected number in (0, 21]")
    if contrast:
        failures.append(f"contrastViolations={len(contrast)}")
    token_source = machine["tokenSource"]
    if not isinstance(token_source, dict) or not isinstance(token_source.get("consistent"), bool):
        raise GateError(f"{label}.machine.tokenSource: consistent must be boolean")
    if token_source.get("consistent") is not True:
        failures.append("token source is not single-source")
    heading = machine["headingHierarchy"]
    if not isinstance(heading, dict) or not isinstance(heading.get("valid"), bool):
        raise GateError(f"{label}.machine.headingHierarchy: valid must be boolean")
    h1_count = heading.get("h1Count")
    if isinstance(h1_count, bool) or not isinstance(h1_count, int) or h1_count < 0:
        raise GateError(f"{label}.machine.headingHierarchy.h1Count: expected integer >= 0")
    if heading.get("valid") is not True or h1_count != 1:
        failures.append("heading hierarchy invalid")
    entries = check_array(machine["keyEntrypoints"], f"{label}.machine.keyEntrypoints")
    if not entries:
        failures.append("key entrypoints missing")
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or not isinstance(entry.get("visible"), bool) or not isinstance(entry.get("covered"), bool):
            raise GateError(f"{label}.machine.keyEntrypoints[{index}]: visible and covered booleans required")
        if entry.get("visible") is not True or entry.get("covered") is not False:
            failures.append(f"key entrypoint {index} not visible and uncovered")
    return failures


def row_key(page_name: str, width: int, height: int, state: str) -> str:
    return f"{page_name}|{width}x{height}|{state}"


def check_role_lens(role_lens, page_route: str, label: str) -> list[str]:
    if not isinstance(role_lens, list) or len(role_lens) != len(ROLE_LENS_ROLES):
        raise GateError(f"{label}.roleLens: provide exactly end_user, manager and owner")
    seen: set[str] = set()
    machine_failures: list[str] = []
    required_text = ("situation", "task", "judgment", "success", "nextAction", "keyAction", "uncovered")
    for index, lens in enumerate(role_lens):
        item_label = f"{label}.roleLens[{index}]"
        if not isinstance(lens, dict):
            raise GateError(f"{item_label}: expected object")
        role = nonempty_string(lens.get("role"), f"{item_label}.role")
        if role not in ROLE_LENS_ROLES or role in seen:
            raise GateError(f"{item_label}.role: use each of end_user, manager and owner once")
        seen.add(role)
        if not isinstance(lens.get("applicable"), bool):
            raise GateError(f"{item_label}.applicable: expected boolean")
        if lens["applicable"]:
            for field in required_text:
                nonempty_string(lens.get(field), f"{item_label}.{field}")
        else:
            reason = lens.get("notApplicableReason")
            role_evidence = lens.get("roleEvidence")
            if (not isinstance(reason, str) or not reason.strip()) and (not isinstance(role_evidence, str) or not role_evidence.strip()):
                raise GateError(f"{item_label}: applicable=false requires notApplicableReason or roleEvidence")
        route = lens.get("evidenceRoute")
        if not isinstance(route, list) or any(not isinstance(entry, str) or not entry.strip() for entry in route):
            raise GateError(f"{item_label}.evidenceRoute: expected string array")
        viewport_states = lens.get("viewportDataStates")
        if not isinstance(viewport_states, list) or not viewport_states:
            raise GateError(f"{item_label}.viewportDataStates: provide viewport/data-state evidence")
        for state_index, state_item in enumerate(viewport_states):
            state_label = f"{item_label}.viewportDataStates[{state_index}]"
            if not isinstance(state_item, dict):
                raise GateError(f"{state_label}: expected object")
            viewport = nonempty_string(state_item.get("viewport"), f"{state_label}.viewport")
            if viewport not in {f"{width}x{height}" for width, height in VIEWPORTS}:
                raise GateError(f"{state_label}.viewport: use a gate viewport")
            data_state = nonempty_string(state_item.get("dataState"), f"{state_label}.dataState").lower()
            if data_state not in DATA_STATES | EXTRA_STATES:
                raise GateError(f"{state_label}.dataState: use empty, seeded, loading or error")
        if lens["applicable"]:
            if page_route not in route:
                raise GateError(f"{item_label}.evidenceRoute: must include the visible page route")
            if lens["uncovered"].strip().lower() not in {"none", "无", "无未覆盖项"}:
                machine_failures.append(f"{item_label}.uncovered={lens['uncovered'].strip()}")
        elif lens.get("uncovered") is not None and not isinstance(lens.get("uncovered"), str):
            raise GateError(f"{item_label}.uncovered: expected string when provided")
        role_text = "\n".join(str(lens.get(field, "")) for field in required_text + ("evidenceRoute", "notApplicableReason", "roleEvidence"))
        if BLACKLIST_RE.search(role_text):
            machine_failures.append(f"{item_label}: visible role lens contains technical jargon")
    if seen != ROLE_LENS_ROLES:
        raise GateError(f"{label}.roleLens: missing role entry")
    return machine_failures


def check_migration_role_evidence(value, label: str) -> None:
    if not isinstance(value, list) or len(value) != len(ROLE_LENS_ROLES):
        raise GateError(f"{label}: provide end_user, manager and owner evidence before UI design")
    seen: set[str] = set()
    for index, item in enumerate(value):
        item_label = f"{label}[{index}]"
        if not isinstance(item, dict):
            raise GateError(f"{item_label}: expected object")
        role = nonempty_string(item.get("role"), f"{item_label}.role")
        if role not in ROLE_LENS_ROLES or role in seen:
            raise GateError(f"{item_label}.role: use each declared role once")
        seen.add(role)
        for field in ("task", "judgment", "evidenceRoute", "uncovered"):
            nonempty_string(item.get(field), f"{item_label}.{field}")
        if BLACKLIST_RE.search("\n".join(str(item.get(field, "")) for field in ("task", "judgment", "evidenceRoute"))):
            raise GateError(f"{item_label}: role evidence contains technical jargon")
    if seen != ROLE_LENS_ROLES:
        raise GateError(f"{label}: missing role evidence")


def check_review(review, submitter: str, screenshot_hash: str, expected_row_key: str, label: str) -> None:
    if not isinstance(review, dict):
        raise GateError(f"{label}.review: required object")
    reviewers = review.get("reviewers")
    if not isinstance(reviewers, list) or len(reviewers) < 2:
        raise GateError(f"{label}.review: requires two distinct reviewers")
    names: list[str] = []
    for index, item in enumerate(reviewers):
        if not isinstance(item, dict):
            raise GateError(f"{label}.review.reviewers[{index}]: expected signed reviewer object")
        name = nonempty_string(item.get("name"), f"{label}.review.reviewers[{index}].name")
        if name in names or name == submitter:
            raise GateError(f"{label}.review: reviewer names must be distinct and exclude submitter")
        names.append(name)
        iso_timestamp(item.get("openedAt"), f"{label}.review.reviewers[{index}].openedAt")
        if nonempty_string(item.get("screenshotHash"), f"{label}.review.reviewers[{index}].screenshotHash").lower() != screenshot_hash:
            raise GateError(f"{label}.review.reviewers[{index}].screenshotHash: does not match row screenshot")
        if nonempty_string(item.get("rowKey"), f"{label}.review.reviewers[{index}].rowKey") != expected_row_key:
            raise GateError(f"{label}.review.reviewers[{index}].rowKey: does not match evidence row")
        if item.get("opened") is not True or item.get("blind") is not True or item.get("decision") != "PASS":
            raise GateError(f"{label}.review.reviewers[{index}]: opened, blind and PASS are required")
    if review.get("opened") is not True or review.get("blind") is not True or review.get("decision") != "PASS":
        raise GateError(f"{label}.review: aggregate opened, blind and PASS are required")


def check_route_closure(data: dict, pages: list) -> None:
    changed = data.get("changedPages")
    if not isinstance(changed, list) or not changed or any(not isinstance(item, str) or not item.strip() for item in changed):
        raise GateError("changedPages: required non-empty page list")
    changed_set = set(changed)
    if len(changed_set) != len(changed):
        raise GateError("changedPages: duplicate page")
    page_names = [nonempty_string(page.get("page"), "pages[].page") for page in pages]
    if set(page_names) != changed_set:
        raise GateError("BLOCKED: changedPages and pages are not a closed set")
    route_manifest = data.get("routeManifest")
    if not isinstance(route_manifest, list):
        raise GateError("routeManifest: required array")
    route_pages: set[str] = set()
    for index, item in enumerate(route_manifest):
        if not isinstance(item, dict):
            raise GateError(f"routeManifest[{index}]: expected object")
        name = nonempty_string(item.get("page"), f"routeManifest[{index}].page")
        route = nonempty_string(item.get("route"), f"routeManifest[{index}].route")
        nonempty_string(item.get("navLabel"), f"routeManifest[{index}].navLabel")
        if name in route_pages:
            raise GateError(f"routeManifest: duplicate page {name}")
        route_pages.add(name)
        if not route.startswith("/"):
            raise GateError(f"routeManifest[{index}]: route must start with /")
    if route_pages != changed_set:
        raise GateError("BLOCKED: routeManifest and changedPages are not a closed set")


def validate(path: str, expected_commit: str | None = None) -> dict:
    manifest_path = Path(path).resolve()
    data = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise GateError("manifest: expected JSON object")
    commit = current_commit(data, expected_commit)
    submitter = nonempty_string(data.get("submittedBy"), "submittedBy")
    entry_asset = resolve_file(manifest_path, data.get("entryAsset"), "entryAsset")
    entry_hash = nonempty_string(data.get("entryAssetHash"), "entryAssetHash").lower()
    if not HEX_SHA256.fullmatch(entry_hash):
        raise GateError("entryAssetHash: expected SHA-256")
    actual_entry_hash = sha256(entry_asset)
    if actual_entry_hash != entry_hash:
        raise GateError(f"BLOCKED: entryAssetHash mismatch, expected {entry_hash}, actual {actual_entry_hash}")
    pages = data.get("pages")
    if not isinstance(pages, list) or not pages:
        raise GateError("pages: provide at least one page")
    check_route_closure(data, pages)
    evidence_count = 0
    machine_failures: list[str] = []
    seen_keys: set[tuple[str, int, int, str]] = set()
    for page_index, page in enumerate(pages):
        label = f"pages[{page_index}]"
        if not isinstance(page, dict):
            raise GateError(f"{label}: expected object")
        page_name = nonempty_string(page.get("page"), f"{label}.page")
        page_route = nonempty_string(page.get("route"), f"{label}.route")
        machine_failures.extend(f"{label}: {item}" for item in check_role_lens(page.get("roleLens"), page_route, label))
        evidence = page.get("evidence")
        if not isinstance(evidence, list):
            raise GateError(f"{label}.evidence: expected array")
        coverage: set[tuple[int, int, str]] = set()
        for evidence_index, row in enumerate(evidence):
            row_label = f"{label}.evidence[{evidence_index}]"
            if not isinstance(row, dict):
                raise GateError(f"{row_label}: expected object")
            if nonempty_string(row.get("commit"), f"{row_label}.commit") != commit:
                raise GateError(f"{row_label}.commit: does not match current commit")
            if nonempty_string(row.get("entryAssetHash"), f"{row_label}.entryAssetHash").lower() != entry_hash:
                raise GateError(f"{row_label}.entryAssetHash: does not match manifest asset hash")
            viewport = row.get("viewport")
            if not isinstance(viewport, dict):
                raise GateError(f"{row_label}.viewport: required object")
            try:
                width, height = int(viewport["width"]), int(viewport["height"])
            except (KeyError, TypeError, ValueError) as exc:
                raise GateError(f"{row_label}.viewport: width and height are required integers") from exc
            if (width, height) not in VIEWPORTS:
                raise GateError(f"{row_label}.viewport: use 3840x2160, 2560x1440, 1440x900, 1280x720 or 390x844")
            state = nonempty_string(row.get("dataState"), f"{row_label}.dataState").lower()
            if state not in DATA_STATES | EXTRA_STATES:
                raise GateError(f"{row_label}.dataState: use empty, seeded, loading or error")
            screenshot = resolve_file(manifest_path, row.get("screenshot"), f"{row_label}.screenshot")
            if nonempty_string(row.get("screenshotMime"), f"{row_label}.screenshotMime") != "image/png":
                raise GateError(f"{row_label}.screenshotMime: must be image/png")
            image_width, image_height = read_png_dimensions(screenshot)
            if (image_width, image_height) != (width, height):
                raise GateError(f"{row_label}.screenshot: dimensions {image_width}x{image_height} do not match viewport {width}x{height}")
            screenshot_hash = nonempty_string(row.get("screenshotHash"), f"{row_label}.screenshotHash").lower()
            if not HEX_SHA256.fullmatch(screenshot_hash) or sha256(screenshot) != screenshot_hash:
                raise GateError(f"{row_label}.screenshotHash: does not match screenshot SHA-256")
            iso_timestamp(row.get("capturedAt"), f"{row_label}.capturedAt")
            nonempty_string(row.get("ua"), f"{row_label}.ua")
            clicks = row.get("routeClicks")
            if not isinstance(clicks, list) or not clicks or any(not isinstance(item, str) or not item.strip() for item in clicks):
                raise GateError(f"{row_label}.routeClicks: real visible navigation clicks are required")
            typed_url = row.get("typedUrl")
            if not isinstance(typed_url, bool) or typed_url is not False:
                raise GateError(f"{row_label}.typedUrl: must be boolean false")
            if page_route not in clicks:
                raise GateError(f"{row_label}.routeClicks: typed URL or missing visible route click")
            key = row_key(page_name, width, height, state)
            check_review(row.get("review"), submitter, screenshot_hash, key, row_label)
            machine = row.get("machine")
            if isinstance(machine, dict) and machine.get("viewportWidth") != width:
                raise GateError(f"{row_label}.machine.viewportWidth: does not match evidence viewport")
            machine_failures.extend(f"{row_label}: {item}" for item in check_machine(machine, row_label))
            evidence_count += 1
            unique_key = (page_name, width, height, state)
            if unique_key in seen_keys:
                raise GateError(f"duplicate evidence row: {unique_key}")
            seen_keys.add(unique_key)
            coverage.add((width, height, state))
        required = {(w, h, state) for w, h in VIEWPORTS for state in DATA_STATES}
        missing = sorted(required - coverage)
        if missing:
            raise GateError(f"{label}: missing empty/seeded 3x2 coverage: {missing}")
        extra_missing = sorted({state for state in EXTRA_STATES if not any(item[2] == state for item in coverage)})
        if extra_missing:
            raise GateError(f"{label}: missing loading/error evidence: {extra_missing}")
    migration = data.get("nextMigrationValidation")
    if not isinstance(migration, dict) or not nonempty_string(migration.get("page"), "nextMigrationValidation.page"):
        raise GateError("nextMigrationValidation: name the next different page to validate")
    if migration["page"] in {page["page"] for page in pages}:
        raise GateError("nextMigrationValidation.page: must be a different page")
    if not nonempty_string(migration.get("method"), "nextMigrationValidation.method"):
        raise GateError("nextMigrationValidation.method: required")
    check_migration_role_evidence(migration.get("roleEvidence"), "nextMigrationValidation.roleEvidence")
    status = "FAIL" if machine_failures else "PASS"
    return {"status": status, "commit": commit, "entryAssetHash": entry_hash, "pages": len(pages), "evidence": evidence_count, "machineFailures": machine_failures, "nextMigrationValidation": migration}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", help="JSON visual evidence manifest")
    parser.add_argument("--expected-commit", default="", help="Expected commit when manifest projectRoot is unavailable")
    args = parser.parse_args(argv)
    try:
        result = validate(args.manifest, args.expected_commit or None)
    except (OSError, ValueError, GateError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "BLOCKED", "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
