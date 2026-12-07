"""Local bridge that lets the Chrome extension call the real XML library.

Run: python bridge/server.py --port 8787
The server binds to 127.0.0.1 only and whitelists public ConversationLibrary methods.
"""
import argparse
import dataclasses
import json
import os
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from conversation_store import ConversationLibrary  # noqa: E402

ALLOWED = {
    "create_conversation", "get_conversation", "list_conversations",
    "rename_conversation", "delete_conversation", "set_pinned",
    "batch_pin", "batch_delete", "search", "rebuild_search_index",
    "get_search_index_status", "append_user_message", "append_assistant_response",
    "get_message", "get_context", "edit_user_message", "regenerate_response",
    "select_version", "list_versions", "start_assistant_response",
    "append_response_text", "stop_response", "resume_response", "complete_response",
    "set_feedback", "clear_feedback", "get_feedback", "create_share", "get_share",
    "list_shares", "revoke_share", "add_pending_attachment",
    "remove_pending_attachment", "get_attachment", "list_pending_attachments",
    "update_response_metadata", "get_response_metadata", "get_data_preferences",
    "set_data_preferences", "delete_all_conversations",
}


def encode(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: encode(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {str(k): encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [encode(v) for v in value]
    return value


class Handler(BaseHTTPRequestHandler):
    library = None

    def log_message(self, fmt, *args):
        sys.stderr.write("[bridge] " + (fmt % args) + "\n")

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self._cors()
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/api/status"):
            self._json(200, {
                "ok": True,
                "store": str(self.library._repository.root),
                "methods": len(ALLOWED),
            })
            return
        if self.path.startswith("/api/export"):
            fd, name = tempfile.mkstemp(prefix="cw2-bridge-export-", suffix=".xml")
            os.close(fd)
            try:
                result = self.library.export_collection(name)
                payload = Path(name).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/xml; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="soe-cw2-collection.xml"')
                self.send_header("Content-Length", str(len(payload)))
                self._cors()
                self.end_headers()
                self.wfile.write(payload)
            except Exception as exc:
                try:
                    os.unlink(name)
                except OSError:
                    pass
                self._json(400, {"ok": False, "error": str(exc)})
            return
        self._json(404, {"ok": False, "error": "Unknown endpoint"})

    def do_POST(self):
        if not self.path.startswith("/api/invoke"):
            self._json(404, {"ok": False, "error": "Unknown endpoint"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(size) or b"{}")
            method = body.get("method")
            args = body.get("args") or []
            kwargs = body.get("kwargs") or {}
            if method not in ALLOWED:
                raise ValueError("Method not allowed: " + str(method))
            if not isinstance(args, list) or not isinstance(kwargs, dict):
                raise ValueError("args must be a list and kwargs must be an object")
            result = getattr(self.library, method)(*args, **kwargs)
            self._json(200, {"ok": True, "result": encode(result)})
        except Exception as exc:
            self._json(400, {"ok": False, "error": str(exc), "type": type(exc).__name__})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--data", default=str(Path(__file__).parent / "data"))
    args = parser.parse_args()
    store = Path(args.data).expanduser().resolve()
    store.mkdir(parents=True, exist_ok=True)
    Handler.library = ConversationLibrary(store)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print("CW2 bridge listening on http://127.0.0.1:%d" % args.port)
    print("XML store:", store)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
