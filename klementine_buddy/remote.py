"""How `klementine hop` in a terminal reaches the one on your desktop: JSON over a socket only you
can open. One line asks, one line answers: {"ok": true, "text": ...} or {"ok": false, "code": ...,
"detail": ...}."""

from __future__ import annotations

import json
import os
import socket
import threading
from typing import Callable

from .config import socket_path
from .problem import Problem


def send(do: str, wait: float = 15, **more: object) -> str:
    """Asks the running one to do something and returns what she answers."""
    with socket.socket(socket.AF_UNIX) as link:
        link.settimeout(wait)
        try:
            link.connect(str(socket_path()))
        except (FileNotFoundError, ConnectionRefusedError) as exc:
            raise Problem("not_running", "She is not on the desktop. `klementine` starts her.") from exc
        link.sendall(json.dumps({"do": do, **more}).encode() + b"\n")
        line = link.makefile("rb").readline()
    answer = json.loads(line or b'{"ok": false, "code": "not_running", "detail": "She left before she answered."}')
    if not answer["ok"]:
        raise Problem(answer["code"], answer["detail"])
    return answer.get("text", "")


def is_there() -> bool:
    try:
        send("hello", wait=3)
        return True
    except (Problem, OSError):
        return False


class Ears:
    """Listens on the socket. `handle(request)` runs wherever the app puts it and returns a text."""

    def __init__(self, handle: Callable[[dict], str]):
        self.handle = handle
        path = socket_path()
        path.unlink(missing_ok=True)
        self.server = socket.socket(socket.AF_UNIX)
        before = os.umask(0o177)
        try:
            self.server.bind(str(path))
        finally:
            os.umask(before)
        self.server.listen()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                link, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._answer, args=(link,), daemon=True).start()

    def _answer(self, link: socket.socket) -> None:
        with link:
            link.settimeout(60)
            try:
                try:
                    request = json.loads(link.makefile("rb").readline())
                    answer = {"ok": True, "text": self.handle(request)}
                except Problem as exc:
                    answer = {"ok": False, "code": exc.code, "detail": exc.detail}
                except (ValueError, KeyError, TypeError) as exc:
                    answer = {"ok": False, "code": "bad_command", "detail": f"I don't understand that: {exc}"}
                link.sendall(json.dumps(answer).encode() + b"\n")
            except OSError:
                pass  # whoever asked has left

    def close(self) -> None:
        self.server.close()
        socket_path().unlink(missing_ok=True)
