from __future__ import annotations
import json, os, sys, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pkt_export.exporter import export_project
from pkt_export.project_loader import resolve_project_dir
from pkt_export.errors import PktExportError

def json_bytes(obj):
    return json.dumps(obj, ensure_ascii=False).encode('utf-8')

class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        p = urlparse(self.path)
        if p.path == '/api/health':
            body = json_bytes({'ok': True, 'service': 'pkt-export'})
            self.send_response(200); self._cors()
            self.send_header('Content-Type','application/json'); self.send_header('Content-Length', str(len(body)))
            self.end_headers(); self.wfile.write(body); return
        self.send_error(404)

    def do_POST(self):
        p = urlparse(self.path)
        if p.path != '/api/export-pkt':
            self.send_error(404); return
        qs = parse_qs(p.query)
        project = (qs.get('project') or [None])[0]
        # also allow json body
        if not project:
            length = int(self.headers.get('Content-Length') or 0)
            if length:
                try:
                    body = json.loads(self.rfile.read(length).decode('utf-8'))
                    if isinstance(body, dict): project = body.get('project')
                except Exception:
                    pass
        if not project:
            payload = json_bytes({'ok':False,'error':'bad_request','message':'Missing "project" query/body parameter (registered folder name).'})
            self.send_response(400); self._cors(); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(payload))); self.end_headers(); self.wfile.write(payload); return
        try:
            project_dir = resolve_project_dir(ROOT, project)
            report = export_project(project_dir)
            pkt = report.pop('_bytes')
            report.pop('_xml', None)
            filename = ''.join(c if c.isalnum() or c in ('-','_','.') else '-' for c in (report.get('project_name') or project)).strip('-').lower() or project.lower()
            filename = filename + '.pkt'
            # Return binary .pkt and expose metadata via CORS-readable headers
            self.send_response(200)
            self._cors()
            self.send_header('Content-Type','application/octet-stream')
            self.send_header('Content-Disposition', f"attachment; filename=\"{filename}\"")
            self.send_header('X-PKT-File-Name', filename)
            self.send_header('X-PKT-Device-Count', str(report.get('device_count',0)))
            self.send_header('X-PKT-Link-Count', str(report.get('link_count',0)))
            self.send_header('X-PKT-Format', str(report.get('format_name') or ''))
            self.send_header('X-PKT-Root', str(report.get('root_tag') or ''))
            self.send_header('X-PKT-PT-Version', str(report.get('pt_version') or ''))
            self.send_header('X-PKT-Validation', str(report.get('validation') or ''))
            # expose headers for browser
            self.send_header('Access-Control-Expose-Headers', 'Content-Disposition,X-PKT-File-Name,X-PKT-Device-Count,X-PKT-Link-Count,X-PKT-Format,X-PKT-Root,X-PKT-PT-Version,X-PKT-Validation')
            self.send_header('Content-Length', str(len(pkt)))
            self.end_headers()
            self.wfile.write(pkt)
        except PktExportError as e:
            payload = json_bytes({'ok':False,'error':e.code,'message':e.message,'details':e.details})
            self.send_response(400); self._cors(); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(payload))); self.end_headers(); self.wfile.write(payload)
        except Exception as e:
            traceback.print_exc()
            payload = json_bytes({'ok':False,'error':'internal_error','message':str(e)})
            self.send_response(500); self._cors(); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(payload))); self.end_headers(); self.wfile.write(payload)

    def log_message(self, fmt, *args):
        sys.stderr.write("[pkt-export] " + (fmt % args) + "\n")

def main():
    port = int(os.environ.get('PKT_EXPORT_PORT', '8765'))
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    print(f'PKT export server listening on http://127.0.0.1:{port}')
    print(f'Workspace: {ROOT}')
    server.serve_forever()

if __name__ == '__main__':
    main()
