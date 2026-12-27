#!/usr/bin/env python3
"""Normalize `packetTracerModel` fields in project datamodels to real Packet Tracer model IDs.

The UI keeps using `hardwareModel` / `modelLabel` for human-readable labels; only the
machine-readable `packetTracerModel` is normalized so the export validator can
resolve every device to an actual template in the `pkt_core` library.

Substitutions are explicit and reported (never silent):
- `Printer-PT` has no template in the toolkit -> `PC-PT` endpoint template.
- `Webcam`/`Webcam-PT` use a Packet Tracer IoT `customModel` asset
  (`PT-IOT-NM-1CFE`) that causes "not compatible with the version of Packet
  Tracer" errors -> `PC-PT` built-in endpoint template.
In both cases `hardwareModel` / `modelLabel` continue to show the original label.

Usage:
    py tools/normalize_project_models.py            # all registered projects
    py tools/normalize_project_models.py DataModel3  # specific project folder(s)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CANONICAL_MODELS = {
    "Catalyst 3560-24PS": "3560-24PS",
    "Catalyst 2960-24TT": "2960-24TT",
    "WAP-PT": "AccessPoint-PT",
    "Webcam-PT": "PC-PT",  # documented substitution: IoT customModel is not version-portable
    "Webcam": "PC-PT",     # documented substitution: IoT customModel is not version-portable
    "Printer-PT": "PC-PT",  # documented substitution: no Printer-PT template in pkt_core
}

FIELD_RE = re.compile(r'("packetTracerModel"\s*:\s*")([^"]*)(")')


def normalize_file(path: Path) -> list[tuple[str, str]]:
    original = path.read_text(encoding="utf-8")
    changes: list[tuple[str, str]] = []

    def repl(m: re.Match[str]) -> str:
        old = m.group(2)
        new = CANONICAL_MODELS.get(old, old)
        if new != old:
            changes.append((old, new))
        return m.group(1) + new + m.group(3)

    updated = FIELD_RE.sub(repl, original)
    if updated != original:
        # Verify the result is still valid JSON before writing.
        json.loads(updated)
        path.write_text(updated, encoding="utf-8", newline="")
    return changes


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args:
        projects = args
    else:
        reg = json.loads((ROOT / "project-register.json").read_text(encoding="utf-8-sig"))
        projects = reg["projects"]

    total = 0
    for name in projects:
        pdir = ROOT / name
        if not pdir.is_dir():
            print(f"SKIP {name}: directory not found", file=sys.stderr)
            continue
        for fname in ("topology.json", "cli.json"):
            fp = pdir / fname
            if not fp.exists():
                continue
            changes = normalize_file(fp)
            for old, new in sorted(set(changes)):
                n = sum(1 for a, b in changes if a == old and b == new)
                print(f"{name}/{fname}: {old} -> {new} ({n})")
                total += n
    print(f"Normalized {total} packetTracerModel field(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
