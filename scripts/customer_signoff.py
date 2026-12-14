#!/usr/bin/env python3
"""Offline structure gate for customer signoff records, not identity verification."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

FIELDS = ("delivery_version", "scope", "customer", "receipt_ref", "confirmed_at", "confirmation_text")
ISO_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}"
                      r"(?::[0-9]{2}(?:[.,][0-9]+)?)?(?:Z|[+-][0-9]{2}:[0-5][0-9])?")
# ponytail: allow explicit statements, not arbitrary prose; extend with real receipt examples.
ACCEPTANCE = re.compile(
    r"(?:我(?:方)?)?(?:确认签收(?:本次交付)?|签收本次交付|(?:确认)?验收通过)"
    r"|(?:i|we) (?:confirm acceptance(?: of this delivery)?|accept this delivery|sign off on this delivery)",
    re.IGNORECASE,
)


def unique_keys(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("duplicate JSON field; keep each field once")
        data[key] = value
    return data


def network_path(value: str) -> bool:
    return value.replace("\\", "/").startswith("//")


def valid_receipt_ref(value: str, base: Path) -> bool:
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        return False
    if value.startswith("orca:"):
        return bool(re.fullmatch(r"orca:message:[A-Za-z0-9][A-Za-z0-9_.:-]*", value))
    if value.lower().startswith(("http://", "https://")):
        try:
            url = urlsplit(value)
            return bool(url.hostname and (url.port is None or 0 < url.port <= 65535)
                        and not any(char.isspace() or char == "\\" for char in value))
        except ValueError:
            return False
    return "://" not in value and not network_path(value) and (base / value).is_file()


def check_record(path: str) -> None:
    if network_path(path):
        raise ValueError("record path: use a local JSON file")
    record_path = Path(path)
    record = json.loads(record_path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
    if not isinstance(record, dict):
        raise ValueError("record: use a JSON object")
    for field in FIELDS:
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field}: supply a nonempty string")
        record[field] = value.strip()
    confirmed_at = record["confirmed_at"]
    try:
        if not ISO_TIME.fullmatch(confirmed_at):
            raise ValueError
        datetime.fromisoformat(confirmed_at)
    except ValueError:
        raise ValueError("confirmed_at: use an ISO timestamp such as 2026-12-07T01:30:00Z") from None
    if not ACCEPTANCE.fullmatch(record["confirmation_text"].rstrip(".!。！")):
        raise ValueError("confirmation_text: quote an explicit acceptance such as 我确认签收本次交付")
    try:
        valid_ref = valid_receipt_ref(record["receipt_ref"], record_path.parent)
    except (OSError, ValueError):
        valid_ref = False
    if not valid_ref:
        raise ValueError("receipt_ref: use an existing local file, HTTP(S) URL or orca:message:<id>")


def main(argv: list[str]) -> int:
    if len(argv) == 1 and argv[0] in ("-h", "--help"):
        parser = argparse.ArgumentParser(prog="run signoff", description=__doc__)
        parser.add_argument("record.json", help="Local JSON file. Required fields: " + ", ".join(FIELDS))
        parser.print_help()
        return 0
    try:
        if len(argv) != 1:
            raise ValueError("usage: run signoff <record.json>")
        check_record(argv[0])
    except (OSError, ValueError, RecursionError) as exc:
        print(json.dumps({"signed": False, "error": str(exc)}))
        return 1
    print(json.dumps({"signed": True, "controller_review_required": True}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
