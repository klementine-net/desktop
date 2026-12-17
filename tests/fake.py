"""Stand-ins for the world outside: a model server that plays a script, and folders of her own."""

import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Server:
    """Answers each request with the next entry of `script` and keeps the requests.

    An entry is text; ("bash", command) for a call; (status, body) for a refusal; or a list of text
    and calls for one answer with several blocks. A float before an entry is a pause.
    """

    def __init__(self, *script):
        self.script, self.requests, self.headers, self.paths = list(script), [], [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["content-length"]))
                outer.headers.append(dict(self.headers))
                outer.paths.append(self.path)
                if self.path.endswith("/audio/transcriptions"):
                    outer.requests.append(body)
                    entry = outer.script.pop(0)
                    status, data = entry if isinstance(entry, tuple) else (200, {"text": entry})
                    self.answer(status, "application/json", json.dumps(data).encode())
                    return
                request = json.loads(body)
                outer.requests.append(request)
                entry = outer.script.pop(0)
                if isinstance(entry, float):  # a pause before the first byte
                    time.sleep(entry)
                    entry = outer.script.pop(0)
                if isinstance(entry, tuple) and isinstance(entry[0], int):
                    self.answer(entry[0], "application/json", json.dumps(entry[1]).encode())
                    return
                blocks = entry if isinstance(entry, list) else [entry]
                events = (anthropic if self.path.endswith("/messages") else openai)(blocks, len(outer.requests))
                data = "".join(f"event: x\ndata: {e if isinstance(e, str) else json.dumps(e)}\n\n" for e in events)
                self.answer(200, "text/event-stream", data.encode())

            def answer(self, status, kind, data):
                self.send_response(status)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(data)))
                self.send_header("retry-after", "0")
                self.end_headers()
                self.wfile.write(data)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.http.server_port}/v1"
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()


def anthropic(blocks, number):
    yield {"type": "message_start", "message": {"usage": {
        "input_tokens": 100, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 0, "output_tokens": 1}}}
    yield {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}}
    yield {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": f"sig{number}"}}
    yield {"type": "content_block_stop", "index": 0}
    stop = "end_turn"
    for index, block in enumerate(blocks, 1):
        if isinstance(block, str):
            yield {"type": "content_block_start", "index": index, "content_block": {"type": "text", "text": ""}}
            for part in (block[:3], block[3:]):
                yield {"type": "content_block_delta", "index": index, "delta": {"type": "text_delta", "text": part}}
        else:
            stop = "tool_use"
            yield {"type": "content_block_start", "index": index, "content_block": {
                "type": "tool_use", "id": f"call{number}_{index}", "name": "bash", "input": {}}}
            data = json.dumps({"command": block[1], "why": "Doing it", **(block[2] if len(block) > 2 else {})})
            for part in (data[:7], data[7:]):
                yield {"type": "content_block_delta", "index": index, "delta": {"type": "input_json_delta", "partial_json": part}}
        yield {"type": "content_block_stop", "index": index}
    yield {"type": "message_delta", "delta": {"stop_reason": stop}, "usage": {"output_tokens": 50}}
    yield {"type": "message_stop"}


def openai(blocks, number):
    stop = "stop"
    for index, block in enumerate(blocks):
        if isinstance(block, str):
            for part in (block[:3], block[3:]):
                yield {"choices": [{"index": 0, "delta": {"content": part}}]}
        else:
            stop = "tool_calls"
            data = json.dumps({"command": block[1], "why": "Doing it", **(block[2] if len(block) > 2 else {})})
            yield {"choices": [{"index": 0, "delta": {"tool_calls": [
                {"index": index, "id": f"call{number}_{index}", "function": {"name": "bash", "arguments": data[:5]}}]}}]}
            yield {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": index, "function": {"arguments": data[5:]}}]}}]}
    yield {"choices": [{"index": 0, "delta": {}, "finish_reason": stop}]}
    yield {"choices": [], "usage": {"prompt_tokens": 1000, "completion_tokens": 50, "prompt_tokens_details": {"cached_tokens": 900}}}
    yield "[DONE]"


class OwnFolders(unittest.TestCase):
    """A test that never sees the person's own settings, keys or conversation."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows keeps what is still in use
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        before = dict(os.environ)

        def restore():
            os.environ.clear()
            os.environ.update(before)

        self.addCleanup(restore)
        for name in [n for n in os.environ if n.endswith("_API_KEY") or n.startswith("KLEMENTINE")]:
            del os.environ[name]
        for name in ("config", "data", "run", "home"):
            (self.home / name).mkdir()
        os.environ.update(XDG_CONFIG_HOME=str(self.home / "config"), XDG_DATA_HOME=str(self.home / "data"),
                          XDG_RUNTIME_DIR=str(self.home / "run"), HOME=str(self.home / "home"), USERPROFILE=str(self.home / "home"))

    def assertOnlyForYou(self, file):
        if os.name != "nt":  # Windows knows no modes; a home folder is closed to others there
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)

    def serve(self, *script):
        server = Server(*script)
        self.addCleanup(server.close)
        return server
