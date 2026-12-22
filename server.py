"""Local server for the Real Estate Evaluator."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from engine import FORM_SPEC, analyze, compare_deals, example

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(APP_DIR, "static")
PROJECT_DIR = os.path.join(APP_DIR, "projects")
PORT_FILE = os.path.join(APP_DIR, ".port")
HOST = "127.0.0.1"

TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def project_name(name: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in " -_" else "" for ch in str(name)).strip()
    cleaned = " ".join(cleaned.split())
    return cleaned[:80]


def project_file(name: str) -> str:
    safe = project_name(name)
    if not safe:
        raise ValueError("Enter a project name.")
    return os.path.join(PROJECT_DIR, safe + ".json")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload) -> None:
        body = json.dumps(payload, allow_nan=False).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8")

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length > 2_000_000:
            raise ValueError("Request is too large.")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected an object.")
        return data

    def _static(self, path: str) -> None:
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        full = os.path.normpath(os.path.join(STATIC_DIR, rel))
        root = os.path.normpath(STATIC_DIR)
        if not full.startswith(root) or not os.path.isfile(full):
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        ext = os.path.splitext(full)[1].lower()
        with open(full, "rb") as handle:
            self._send(200, handle.read(), TYPES.get(ext, "application/octet-stream"))

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/api/health":
            self._json(200, {"ok": True})
            return
        if path == "/api/spec":
            self._json(200, FORM_SPEC)
            return
        if path == "/api/example":
            query = self.path.split("?", 1)[1] if "?" in self.path else ""
            mode = "rental"
            for part in query.split("&"):
                if part.startswith("mode="):
                    mode = part.split("=", 1)[1]
            self._json(200, example(mode))
            return
        if path == "/api/projects":
            self._json(200, {"projects": list_projects()})
            return
        self._static(path)

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        try:
            data = self._read_json()
            if path == "/api/analyze":
                self._json(200, analyze(data))
                return
            if path == "/api/compare":
                self._json(200, compare_deals(data.get("deals") or []))
                return
            if path == "/api/projects":
                name = project_name(data.get("name") or data.get("inputs", {}).get("name") or "")
                path_on_disk = project_file(name)
                os.makedirs(PROJECT_DIR, exist_ok=True)
                record = {
                    "name": name,
                    "mode": data.get("mode") or data.get("inputs", {}).get("mode") or "rental",
                    "saved": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "inputs": data.get("inputs") or {},
                }
                with open(path_on_disk, "w", encoding="utf-8") as handle:
                    json.dump(record, handle, indent=2)
                self._json(200, record)
                return
            self._json(404, {"error": "Not found"})
        except Exception as exc:  # noqa: BLE001 - return the calculation error to the page
            self._json(400, {"error": str(exc)})

    def do_DELETE(self) -> None:  # noqa: N802
        if not self.path.startswith("/api/projects"):
            self._json(404, {"error": "Not found"})
            return
        query = self.path.split("?", 1)[1] if "?" in self.path else ""
        name = ""
        for part in query.split("&"):
            if part.startswith("name="):
                from urllib.parse import unquote
                name = unquote(part.split("=", 1)[1])
        try:
            os.remove(project_file(name))
        except FileNotFoundError:
            pass
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
            return
        self._json(200, {"ok": True})


def list_projects() -> list[dict]:
    os.makedirs(PROJECT_DIR, exist_ok=True)
    found = []
    for filename in sorted(os.listdir(PROJECT_DIR)):
        if not filename.endswith(".json"):
            continue
        full = os.path.join(PROJECT_DIR, filename)
        try:
            with open(full, encoding="utf-8") as handle:
                record = json.load(handle)
        except (OSError, json.JSONDecodeError):
            continue
        found.append({
            "name": record.get("name") or filename[:-5],
            "mode": record.get("mode") or "",
            "saved": record.get("saved") or "",
            "inputs": record.get("inputs") or {},
        })
    return found


def make_server(start_port: int = 8765):
    os.makedirs(PROJECT_DIR, exist_ok=True)
    last_error = None
    for port in range(start_port, start_port + 20):
        try:
            server = ThreadingHTTPServer((HOST, port), Handler)
        except OSError as exc:
            last_error = exc
            continue
        with open(PORT_FILE, "w", encoding="utf-8") as handle:
            handle.write(str(port))
        return server, port
    raise RuntimeError(f"No open port near {start_port}: {last_error}")
