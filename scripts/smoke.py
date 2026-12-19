"""Loopback launcher, native desk, mock task with frozen Meta and ZIP export."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Thread
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import requests
from experiment_player.core import Console
from experiment_player.server import Server, handler
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler
from studio.live import ARX, ReadPort
from studio.native_ui import native_surface
from studio.server import handler_class


def require(ok, info):
    if not ok:
        raise RuntimeError(info)


def spare_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def launcher_check(root, client):
    port, runtime_port = spare_port(), spare_port()
    while runtime_port == port:
        runtime_port = spare_port()
    data = root / "launcher"
    env = dict(os.environ, ROBOL2L_PYTHON=sys.executable, ROBOL2L_ARX_STUDIO="1",
               ROBOL2L_MANUAL_CONSOLE="1", PYTHONDONTWRITEBYTECODE="1")
    cmd = (["bash", "scripts/start-studio.sh"] if sys.platform == "linux"
           else [sys.executable, "-B", "-m", "robol2l_deploy.launcher"])
    with (root / "launcher.log").open("wb") as log:
        proc = subprocess.Popen(cmd + ["--port", str(port), "--runtime-port", str(runtime_port),
                                        "--data-dir", str(data), "--station", str(root/"no-workcell.json")],
                                cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            url = f"http://127.0.0.1:{port}"
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline and proc.poll() is None:
                try:
                    page = client.get(url + "/", timeout=1)
                    break
                except requests.ConnectionError:
                    time.sleep(.05)
            else:
                raise RuntimeError((root / "launcher.log").read_text(errors="replace"))
            require(page.ok and "station-entry.mjs" in page.text, "launcher did not serve its station page")
            state = client.get(url + "/api/launcher/state", timeout=3)
            state.raise_for_status()
            snapshot = state.json()
            require(snapshot.get("running") is False and snapshot.get("runtime") is None,
                    "a Runtime was started without selecting a station")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=4)
    print("PASS launcher starts on loopback without hardware", flush=True)


@contextmanager
def fixture(root):
    runtime = StationRuntime(MockAdapter(), root/"runtime")
    console = Console(root/"console")
    server = Server(("127.0.0.1", 0), native_surface(
        hardware_handler(handler(console), runtime, experiment_root=root/"experiment")))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", runtime, server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=4)
        runtime.close()
        console.shutdown()


class FixtureReadPort(ReadPort):
    """Present ARX identity only to the smoke's GET-only evidence reader."""
    def obj(self, name, query=None):
        value = super().obj(name, query)
        if name == "session":
            return dict(value, backend=ARX, session_id="software-smoke-station")
        if name == "state":
            return dict(value, session_id="software-smoke-station",
                        capabilities=dict(value["capabilities"], robot_backend=ARX, synthetic=False))
        if name in ("experiment/state", "experiment/record"):
            return dict(value, synthetic=False)
        return value


def experiment_check(root, client):
    with fixture(root) as (url, runtime, server):
        def get(path):
            response = client.get(url+path, timeout=5)
            response.raise_for_status()
            return response
        api = "/api/hardware/experiment/"
        def post(action, body, expected=200):
            response = client.post(url+api+action, json=body, headers={"X-Console-Request":"1"}, timeout=10)
            require(response.status_code == expected, f"{action}: {response.status_code} {response.text[:400]}")
            return response.json()

        require('data-station="operator"' in get("/panel").text, "native desk entry unavailable")
        require("recording-ranges.js" in get("/studio.js").text, "recording range service worker missing")
        require(get("/assets/icons.svg").content.startswith(b"<svg"), "operator icon assets missing")
        require(get("/api/live/permissions").json()["mode"] == "operator", "native permissions missing")
        require(client.get(url+"/simulation", timeout=3).status_code == 404, "legacy simulation still served")
        meta = ROOT/"references/meta/bimanual-handover-v01.md"
        source = meta.read_text(encoding="utf-8")
        installed = post("skills", {"markdown_files":[{"name":meta.name,"content":source}]})
        require(installed["file_count"] == 1, "Meta not loaded")
        post("settings", {"mode":"fixture"})
        goal, criteria = "Inspect release smoke fixture", "Recorded fixture state"
        post("start", {"goal":goal,"criteria":criteria,"confirmed":True}, 202)
        deadline = time.monotonic()+10
        while time.monotonic() < deadline:
            result = get(api+"state").json()
            if not result["busy"]:
                break
            time.sleep(.05)
        else:
            raise RuntimeError("mock task did not settle")
        require(result.get("status") not in {"error","idle"}, f"mock run failed: {result.get('status')} {result.get('error') or result.get('message')}")
        sid = result["session_id"]
        require(sid and not runtime.allow_motion, "missing experiment ID or motion enabled in fixture")
        preview = post("preview", {})
        require(preview["context"]["skills"]["name"] == installed["name"], "wrong Meta in prompt")
        require(get("/api/live/state").json()["online"] is False, "ordinary mock must fail physical identity")
        # Keep the production gate intact. Share exactly this fixture's loopback Runtime
        # and substitute only its hardware identity for the read-only evidence handler.
        port = server.server_port
        server._studio_reader = handler_class(port, FixtureReadPort(port))
        download = get("/api/live/evidence/"+sid+"/export")
        require(download.headers.get("Content-Type","").startswith("application/zip"), "wrong evidence MIME")
        with ZipFile(BytesIO(download.content)) as bundle:
            require(bundle.testzip() is None and sid+"/experiment.json" in bundle.namelist(),
                    "invalid or missing experiment ZIP")
            persisted = json.loads(bundle.read(sid+"/experiment.json"))
            require(goal in json.dumps(persisted), "export lacks the selected mock task")
        print(f"PASS mock task, native desk and evidence ZIP; Meta source {sha256(meta.read_bytes()).hexdigest()[:12]}",
              flush=True)


def main():
    with tempfile.TemporaryDirectory(prefix="arx-release-smoke-") as tmp, requests.Session() as client:
        client.trust_env = False
        launcher_check(Path(tmp), client)
        experiment_check(Path(tmp), client)


if __name__ == "__main__":
    main()
