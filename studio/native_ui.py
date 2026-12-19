"""Serve Studio on the existing managed Runtime. No second owner or write proxy."""
import os
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from studio.live import ReadPort
from studio.server import handler_class

STATIC = Path(__file__).with_name("static")
ENTRY = (STATIC / "index.html").read_text().replace('<html lang="en">', '<html lang="en" data-station="operator">').encode()
PUBLIC = {"/" + p.name for p in STATIC.iterdir() if p.is_file() and p.suffix in {".css", ".js", ".mjs", ".json"}}

def studio_location(route, query):
    """Old bookmarks land on native Studio pages. No device action on navigation."""
    if route == "/hardware/calibration": return "/panel#calibration/board"
    if route == "/hardware/manual-control": return "/panel#manual"
    focus = parse_qs(query).get("focus", [""])[0]
    page = {
        "exp-recovery-card":"safety", "arx-views":"hardware", "arm":"hardware",
        "hand-calibration":"hardware", "exp-settings":"library/models",
        "exp-preset-box":"library/tasks", "observe":"tools/perception",
        "perception-freeze":"tools/perception", "offset":"tools/motion", "ik":"tools/motion",
        "plan":"tools/motion", "execute":"tools/motion", "segment":"tools/perception",
        "localize":"tools/perception","project":"tools/perception","geometry":"tools/perception",
        "grasps":"tools/perception","select-grasp":"tools/perception",
        "cap-model":"tools/agent","cap-start":"tools/agent","cap-prepare":"tools/agent","cap-continue":"tools/agent",
    }.get(focus,"hardware")
    return "/panel#" + page

def native_surface(base):
    # Cache belongs to this HTTP server only. ReadPort connects exclusively to its own loopback port.
    class Studio(base):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route not in ("/panel", "/studio", "/") and not (route.startswith(("/api/live/", "/assets/")) or route in PUBLIC):
                return super().do_GET()
            if not self.trusted():
                return self.send(403, {"error":"origin_rejected"})
            port = self.server.server_port
            cls = getattr(self.server, "_studio_reader", None)
            if cls is None:
                cls = handler_class("web", port, None, None, source=ReadPort(port))
                self.server._studio_reader = cls
            class View:
                def send(me, status, data, mime='application/json'):
                    if route == '/api/live/state' and isinstance(data,dict):
                        data = dict(data,mode='operator')
                    return cls.send(me,status,data,mime)
                def __getattr__(_, key):
                    return getattr(self, key)
            view = View()
            if route in ("/panel", "/studio", "/"):
                session = escape(os.environ.get("ROBOL2L_MANAGED_SESSION", ""), quote=True).encode()
                return view.send(200, ENTRY.replace(b'data-station="operator"', b'data-station="operator" data-session="' + session + b'"'), "text/html")
            if route == "/api/live/permissions":
                return view.send(200, {"mode":"operator","can_control":True,"transport":"/api/hardware/","commands":[]})
            if route.startswith("/assets/") and not (STATIC / route.lstrip("/")).resolve().is_relative_to(STATIC / "assets"):
                return view.send(404, {"error":"not_found"})
            return cls.handle_request(view)
    return Studio
