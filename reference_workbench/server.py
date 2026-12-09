"""Standalone local HTTP server for the isolated V0.1 workbench."""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import WORKBENCH_VERSION
from .bundle import BundleError, build_bundle

STATIC = Path(__file__).with_name("static")
MAX_BODY = 64 * 1024 * 1024
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/session.js": ("session.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


class Handler(BaseHTTPRequestHandler):
    server_version = "PaperCraftReference/0.1"

    def log_message(self, fmt, *args):
        print("reference-workbench:", fmt % args)

    def _send(self, status: int, data: bytes, content_type: str, *, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status: int, value) -> None:
        self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/version":
            self._json(200, {"version": WORKBENCH_VERSION, "isolated": True})
            return
        item = STATIC_FILES.get(path)
        if item is None:
            self.send_error(404)
            return
        name, media = item
        self._send(200, (STATIC / name).read_bytes(), media)

    def do_POST(self):
        if urlsplit(self.path).path not in ("/api/package", "/api/check"):
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                raise BundleError("导出请求必须在 1 字节到 64 MB 之间。")
            payload = json.loads(self.rfile.read(length))
            package, manifest = build_bundle(payload)
            if urlsplit(self.path).path == "/api/check":
                self._json(200, manifest["validation"])
                return
            self._send(200, package, "application/vnd.easygrade.reference+zip",
                       filename="reference-answer.jygrade")
        except (BundleError, ValueError, TypeError, json.JSONDecodeError) as exc:
            self._json(400, {"error": str(exc)})
        except (ConnectionError, TimeoutError):
            pass
        except Exception:
            self._json(500, {"error": "工作台导出失败。"})


def create_server(host: str = "127.0.0.1", port: int = 8091) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="PaperCraft 参考答案工作台 V0.1（隔离原型）")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8091)
    args = parser.parse_args(argv)
    server = create_server(args.host, args.port)
    print(f"Reference workbench {WORKBENCH_VERSION}: http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

