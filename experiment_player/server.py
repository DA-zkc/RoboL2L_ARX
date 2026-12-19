"""Loopback-only console; use SSH forwarding for remote access."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from experiment_player.core import Console
from experiment_player.bundle import MAX_ARCHIVE

WEB = Path(__file__).with_name("web")
class Server(ThreadingHTTPServer):
    daemon_threads = True

def handler(console):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def send(self, code, value, content_type="application/json"):
            data = json.dumps(value, ensure_ascii=False).encode() if content_type == "application/json" else value
            self.send_response(code)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)
        def trusted(self):
            host = self.headers.get("Host", "")
            if host.split(":")[0] not in ("127.0.0.1", "localhost"):
                return False
            origin = self.headers.get("Origin")
            return not origin or origin == "http://" + host
        def do_GET(self):
            if not self.trusted():
                return self.send(403, {"error": "origin_rejected"})
            path = urlparse(self.path).path
            if path == "/api/state":
                return self.send(200, console.snapshot())
            if path == "/api/export":
                return self.send(200, console.snapshot())
            assets = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                      "/style.css": ("style.css", "text/css"), "/cap.js": ("cap.js", "text/javascript")}
            if path not in assets:
                return self.send(404, {"error": "not_found"})
            name, kind = assets[path]
            self.send(200, (WEB / name).read_bytes(), kind)
        def do_POST(self):
            if not self.trusted() or self.headers.get("X-Console-Request") != "1":
                return self.send(403, {"error": "origin_rejected"})
            try:
                route = urlparse(self.path).path
                length = int(self.headers.get("Content-Length", "0"))
                if route == "/api/experiments/import":
                    if not 0 < length <= MAX_ARCHIVE:
                        raise ValueError("bundle_size_limit")
                    console.import_bundle(self.rfile.read(length))
                    return self.send(200, console.snapshot())
                if not 0 < length <= 512000:
                    raise ValueError("invalid_body_size")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("invalid_body")
                route = urlparse(self.path).path
                if route == "/api/experiments":
                    console.create(body)
                elif route == "/api/select":
                    console.select(body.get("id"), body.get("next", False))
                elif route == "/api/config":
                    console.configure(body)
                elif route == "/api/start":
                    if body.get("confirmed") is not True:
                        raise ValueError("confirmation_required")
                    console.start()
                elif route == "/api/resume":
                    console.start(resume=True, operator_message=body.get("message", ""))
                elif route == "/api/pause":
                    console.pause()
                elif route == "/api/stop":
                    console.stop()
                else:
                    return self.send(404, {"error": "not_found"})
                self.send(200, console.snapshot())
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                error = str(exc) if isinstance(exc, ValueError) and str(exc).replace("_","").isalnum() else "invalid_request"
                self.send(409, {"error": error})
            except Exception:
                self.send(500, {"error": "internal_error"})
    return Handler

def main():
    from robol2l_deploy.platforms.arx.console import main as platform_main
    return platform_main()


if __name__ == "__main__":
    main()
