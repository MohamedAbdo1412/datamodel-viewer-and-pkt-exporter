from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pkt_export.errors import PktExportError
from pkt_export.exporter import export_project_to_file
from pkt_export.project_loader import get_project_info, resolve_project_dir


def _print_report(report: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, ensure_ascii=False))
        return
    print(f"Exported: {report['output_path']}")
    print(f"Project: {report['project_name']} ({report['project_id']})")
    print(f"Devices: {report['device_count']}  Links: {report['link_count']}  Bytes: {report['pkt_bytes']}")
    print(f"Format: {report.get('format_name')}  Root: {report.get('root_tag')}  Validation: {report.get('validation')}")
    if report.get('aliases_used'):
        print("Model aliases used:")
        for a in report['aliases_used']:
            print(f"  - {a['requested']} -> {a['resolved']}: {a.get('note', '')}")


def _safe_filename(name: str) -> str:
    cleaned = "".join(c if c.isalnum() or c in ("-", "_") else "-" for c in name)
    cleaned = "-".join(part for part in cleaned.lower().split("-") if part)
    return (cleaned or "project") + ".pkt"


def _project_filename(project_dir: Path) -> str:
    meta_path = project_dir / "project-metadata.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
            name = meta.get("project", {}).get("name")
            if name:
                return _safe_filename(name)
        except (ValueError, OSError):
            pass
    return _safe_filename(project_dir.name)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Export Agentic Packet Tracer project(s) to real Cisco Packet Tracer .pkt files"
    )
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--project-id", help="Project id from project-register.json (source of truth)")
    mode.add_argument("--project-dir", help="Path to a project folder containing the 5 JSON files")
    mode.add_argument("--all-projects", action="store_true", help="Export every project in project-register.json")
    ap.add_argument("--output", help="Output .pkt path (single-project mode)")
    ap.add_argument("--output-dir", help="Output directory (--all-projects mode; default: exports/)")
    ap.add_argument("--json", action="store_true", help="Print JSON report(s)")
    args = ap.parse_args(argv)

    if args.all_projects:
        reg = json.loads((ROOT / "project-register.json").read_text(encoding="utf-8-sig"))
        raw_projects = reg.get("projects", []) if isinstance(reg, dict) else reg
        out_dir = Path(args.output_dir) if args.output_dir else ROOT / "exports"
        reports = []
        try:
            for entry in raw_projects:
                if isinstance(entry, dict):
                    pid = entry.get("id") or entry.get("name") or entry.get("key")
                    ppath = entry.get("path") or entry.get("src") or entry.get("dir") or pid
                else:
                    pid = entry
                    ppath = entry
                if not pid:
                    continue
                pdir = ROOT / ppath
                report = export_project_to_file(pdir, out_dir / _project_filename(pdir))
                reports.append(report)
                if not args.json:
                    _print_report(report, False)
                    print()
        except PktExportError as e:
            payload = {"ok": False, "error": e.code, "message": e.message, "details": e.details}
            if args.json:
                print(json.dumps(payload, ensure_ascii=False))
            else:
                print(f"ERROR [{e.code}]: {e.message}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(reports, ensure_ascii=False))
        return 0

    if args.project_id:
        try:
            info = get_project_info(ROOT, args.project_id)
        except PktExportError as e:
            payload = {"ok": False, "error": e.code, "message": e.message, "details": e.details}
            if args.json:
                print(json.dumps(payload, ensure_ascii=False))
            else:
                print(f"ERROR [{e.code}]: {e.message}", file=sys.stderr)
            return 2
        pdir = info["dir"]
    else:
        pdir = Path(args.project_dir)

    if not args.output:
        ap.error("--output is required with --project-id or --project-dir")

    try:
        report = export_project_to_file(pdir, args.output)
    except PktExportError as e:
        payload = {"ok": False, "error": e.code, "message": e.message, "details": e.details}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(f"ERROR [{e.code}]: {e.message}", file=sys.stderr)
        return 2
    except Exception as e:
        payload = {"ok": False, "error": "unexpected_error", "message": str(e)}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1
    _print_report(report, args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
