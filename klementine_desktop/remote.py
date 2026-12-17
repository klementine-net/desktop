"""How `klementine hop` in a terminal reaches the one on your desktop: JSON through a door only you
can open. One message asks, one answers: {"ok": true, "text": ...} or {"ok": false, "code": ...,
"detail": ...}.

The door is a Unix socket only you may open. Windows has none in Python, so there it is a named pipe
that wants to know a key, which lies in a file among your own.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from typing import Callable

from .config import data_dir, socket_path
from .problem import Problem

Handle = Callable[[dict], str]
LEFT = b'{"ok": false, "code": "not_running", "detail": "She left before she answered."}'


def send(do: str, wait: float = 15, **more: object) -> str:
    """Asks the running one to do something and returns what she answers."""
    try:
        line = _door().ask(json.dumps({"do": do, **more}).encode(), wait)
    except (FileNotFoundError, ConnectionRefusedError) as exc:
        raise Problem("not_running", "She is not on the desktop. `klementine` starts her.") from exc
    answer = json.loads(line or LEFT)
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
    """Listens at the door. `handle(request)` runs wherever the app puts it and returns a text."""

    def __init__(self, handle: Handle):
        self.door = _door()
        self.door.open(lambda line: _answer(handle, line))

    def close(self) -> None:
        self.door.close()


def _answer(handle: Handle, line: bytes) -> bytes:
    try:
        answer = {"ok": True, "text": handle(json.loads(line))}
    except Problem as exc:
        answer = {"ok": False, "code": exc.code, "detail": exc.detail}
    except (ValueError, KeyError, TypeError) as exc:
        answer = {"ok": False, "code": "bad_command", "detail": f"I don't understand that: {exc}"}
    return json.dumps(answer).encode()


def _door() -> Socket | Pipe:
    return Socket() if hasattr(socket, "AF_UNIX") else Pipe()


class Socket:
    """A line each way through a socket whose file only you may open."""

    def ask(self, request: bytes, wait: float) -> bytes:
        with socket.socket(socket.AF_UNIX) as link:
            link.settimeout(wait)
            link.connect(str(socket_path()))
            link.sendall(request + b"\n")
            return link.makefile("rb").readline()

    def open(self, answer: Callable[[bytes], bytes]) -> None:
        path = socket_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        self.server = socket.socket(socket.AF_UNIX)
        before = os.umask(0o177)
        try:
            self.server.bind(str(path))
        finally:
            os.umask(before)
        self.server.listen()
        threading.Thread(target=self._serve, args=(answer,), daemon=True).start()

    def _serve(self, answer: Callable[[bytes], bytes]) -> None:
        while True:
            try:
                link, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(link, answer), daemon=True).start()

    def _one(self, link: socket.socket, answer: Callable[[bytes], bytes]) -> None:
        with link:
            link.settimeout(60)
            try:
                link.sendall(answer(link.makefile("rb").readline()) + b"\n")
            except OSError:
                pass  # whoever asked has left

    def close(self) -> None:
        self.server.close()
        socket_path().unlink(missing_ok=True)


class Pipe:
    """A message each way through a pipe that opens for whoever can read `door.key`."""

    def __init__(self) -> None:
        self.key = data_dir() / "door.key"
        self.closed = False

    def address(self) -> str:
        import hashlib
        # One for each data folder, so that two people, or a test and the real one, never meet.
        return rf"\\.\pipe\klementine-desktop-{hashlib.sha256(str(data_dir()).encode()).hexdigest()[:16]}"

    def ask(self, request: bytes, wait: float) -> bytes:
        from multiprocessing import AuthenticationError
        from multiprocessing.connection import Client
        try:
            link = Client(self.address(), authkey=self.key.read_bytes())
        except (AuthenticationError, EOFError) as exc:
            raise ConnectionRefusedError("another door") from exc
        with link:
            link.send_bytes(request)
            if not link.poll(wait):
                raise TimeoutError("She does not answer.")
            try:
                return link.recv_bytes()
            except EOFError:
                return b""

    def open(self, answer: Callable[[bytes], bytes]) -> None:
        import secrets
        from multiprocessing.connection import Listener
        key = secrets.token_bytes(32)
        self.key.parent.mkdir(parents=True, exist_ok=True)
        self.key.unlink(missing_ok=True)
        with open(os.open(self.key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
            file.write(key)
        self.server = Listener(self.address(), authkey=key)
        threading.Thread(target=self._serve, args=(answer,), daemon=True).start()

    def _serve(self, answer: Callable[[bytes], bytes]) -> None:
        from multiprocessing import AuthenticationError
        while not self.closed:
            try:
                link = self.server.accept()
            except (AuthenticationError, EOFError, OSError):
                time.sleep(0.05)  # somebody without the key, or who left again; or the door was closed
                continue
            if self.closed:
                link.close()
                return
            threading.Thread(target=self._one, args=(link, answer), daemon=True).start()

    def _one(self, link, answer: Callable[[bytes], bytes]) -> None:
        with link:
            try:
                link.send_bytes(answer(link.recv_bytes()))
                link.poll(5)  # a pipe forgets what was not read yet when it closes: wait until they leave
            except (EOFError, OSError):
                pass  # whoever asked has left

    def close(self) -> None:
        self.closed = True
        self.server.close()
        self.key.unlink(missing_ok=True)
