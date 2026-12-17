"""Talking to a model: Anthropic's Messages, or OpenAI's chat completions, which most others speak.

The conversation is kept in Anthropic's shape (messages of content blocks) and translated on the
way out for the other one. Standard library only, so she runs on a fresh Ubuntu and can rewrite
this file without installing anything.
"""

from __future__ import annotations

import http.client
import json
import random
import socket
import threading
import time
import urllib.error
import urllib.request
from typing import Callable, Iterator

from .config import Config
from .problem import Problem

BASES = {"anthropic": "https://api.anthropic.com/v1", "openai": "https://api.openai.com/v1"}
TRIES = 4

BASH = {
    "name": "bash",
    "description": (
        "Runs a command with bash and returns its output and exit code. For something that should keep "
        "running, start it detached and read its log later: nohup CMD > LOG 2>&1 &"
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "command": {"type": "string"},
            "why": {
                "type": "string",
                "description": "What this does, for the person, who may never have seen a terminal and often reads "
                "only this before they allow it. One plain sentence in their language, at most 20 words, starting with "
                "a verb and without technical words. If it changes, deletes, installs or sends something, say what. "
                "If not, add that nothing is changed.",
            },
            "timeout": {"type": "integer", "description": "seconds before the command is stopped"},
        },
        "required": ["command", "why"],
    },
}


class Cancelled(Exception):
    """The person stopped her."""


class Cancel:
    """A switch another thread can throw; whatever is under way registers how to end it."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._end: Callable[[], None] | None = None

    @property
    def thrown(self) -> bool:
        return self._event.is_set()

    def throw(self) -> None:
        self._event.set()
        with self._lock:
            end = self._end
        if end:
            end()

    def check(self) -> None:
        if self.thrown:
            raise Cancelled

    def wait(self, seconds: float) -> None:
        self._event.wait(seconds)
        self.check()

    def while_running(self, end: Callable[[], None] | None) -> None:
        with self._lock:
            self._end = end
        if end and self.thrown:
            end()


class Reply:
    """What came back: content blocks in Anthropic's shape, why it stopped, and the tokens used."""

    def __init__(self) -> None:
        self.content: list[dict] = []
        self.stop = ""
        self.usage = {"input": 0, "cached": 0, "output": 0}


class Rejected(Exception):
    """A non-2xx answer, before it is turned into a Problem."""

    def __init__(self, status: int, body: str, retry_after: str | None):
        super().__init__(body)
        self.status, self.body = status, body
        try:
            self.retry_after = float(retry_after) if retry_after else None
        except ValueError:
            self.retry_after = None

    @property
    def message(self) -> str:
        try:
            error = json.loads(self.body).get("error")
            return str(error.get("message") if isinstance(error, dict) else error)
        except (ValueError, AttributeError):
            return self.body.strip()[:300] or f"HTTP {self.status}"


def ask(config: Config, system: str, messages: list[dict], cancel: Cancel,
        on_text: Callable[[str], None] = lambda text: None) -> Reply:
    """One request, streamed, with retries. `on_text` gets her words as they arrive."""
    model = config["model"]
    if model["provider"] not in BASES:
        raise Problem("bad_config", f'model.provider is "anthropic" or "openai", not "{model["provider"]}".')
    key = config.key("model")
    if not key and not model["api_base"]:
        raise Problem("no_key", f"I need a key for {model['name']}.")
    build, read = (_anthropic_request, _read_anthropic) if model["provider"] == "anthropic" else (
        _openai_request, _read_openai)
    base = (model["api_base"] or BASES[model["provider"]]).rstrip("/")
    stripped = False
    attempt = 0
    while True:
        attempt += 1
        cancel.check()
        path, headers, body = build(model, key, system, messages)
        spoke = False

        def heard(text: str) -> None:
            nonlocal spoke
            spoke = True
            on_text(text)

        try:
            return read(_events(base + path, headers, body, cancel), cancel, heard)
        except Rejected as exc:
            # Claude ties its thinking to the conversation it was in. After an edit of the
            # transcript, or a change of key or model, the blocks no longer fit: go on without them.
            if exc.status == 400 and "thinking" in exc.message and not stripped and drop_thinking(messages):
                stripped = True
                continue
            if exc.status in (401, 403):
                raise Problem("model_key", f"The server does not accept the key: {exc.message}") from exc
            if exc.status not in (408, 409, 429) and exc.status < 500:
                raise Problem("model_rejected", exc.message) from exc
            if attempt >= TRIES:
                raise Problem("model_busy", exc.message) from exc
            wait = exc.retry_after
        except (OSError, EOFError) as exc:  # no connection, or it broke off
            cancel.check()
            if attempt >= TRIES or spoke:
                raise Problem("model_unreachable", f"I can't reach {base}: {exc}") from exc
            wait = None
        cancel.wait(min(60, wait if wait is not None else 2 ** (attempt - 1) + random.random()))


def drop_thinking(messages: list[dict]) -> int:
    """Takes every thinking block out of the conversation, in place. Returns how many there were."""
    dropped = 0
    for message in messages:
        if message["role"] == "assistant" and isinstance(message["content"], list):
            kept = [b for b in message["content"] if b.get("type") not in ("thinking", "redacted_thinking")]
            dropped += len(message["content"]) - len(kept)
            message["content"] = kept or [{"type": "text", "text": "(no words)"}]
    return dropped


# ---- the wire ---------------------------------------------------------------------------------


def _events(url: str, headers: dict, body: dict, cancel: Cancel) -> Iterator[dict]:
    """Posts `body` and yields the JSON of every server-sent event."""
    request = urllib.request.Request(
        url, json.dumps(body).encode(),
        {"content-type": "application/json", "accept": "text/event-stream", "user-agent": "klementine-desktop", **headers})
    try:
        try:
            response = _opener(cancel).open(request, timeout=600)
        except urllib.error.HTTPError as exc:
            with exc:
                raise Rejected(exc.code, exc.read().decode("utf-8", "replace"), exc.headers.get("retry-after")) from exc
        with response:
            for line in response:
                cancel.check()
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data and data != b"[DONE]":
                    yield json.loads(data)
        cancel.check()
    finally:
        cancel.while_running(None)


def _opener(cancel: Cancel) -> urllib.request.OpenerDirector:
    """Like urlopen, but `cancel` can hang up as soon as the line is open: a model may think for
    minutes before it sends its first byte."""
    def watched(kind: type) -> type:
        class Connection(kind):  # type: ignore[misc]
            def connect(self) -> None:
                super().connect()
                line = self.sock

                def hang_up() -> None:
                    try:
                        socket.socket.shutdown(line, socket.SHUT_RDWR)
                    except OSError:
                        pass  # already over
                cancel.while_running(hang_up)
        return Connection

    class Http(urllib.request.HTTPHandler):
        def http_open(self, request: urllib.request.Request) -> http.client.HTTPResponse:
            return self.do_open(watched(http.client.HTTPConnection), request)

    class Https(urllib.request.HTTPSHandler):
        def https_open(self, request: urllib.request.Request) -> http.client.HTTPResponse:
            return self.do_open(watched(http.client.HTTPSConnection), request)
    return urllib.request.build_opener(Http, Https)


# ---- Anthropic --------------------------------------------------------------------------------


def _anthropic_request(model: dict, key: str, system: str, messages: list[dict]) -> tuple[str, dict, dict]:
    body = {
        "model": model["name"],
        "max_tokens": model["max_tokens"],
        "system": system,
        "messages": messages,
        "tools": [BASH],
        "cache_control": {"type": "ephemeral"},
        "stream": True,
        **model["extra"],
    }
    if model["effort"]:
        body.setdefault("output_config", {})["effort"] = model["effort"]
    return "/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"}, body


def _read_anthropic(events: Iterator[dict], cancel: Cancel, on_text: Callable[[str], None]) -> Reply:
    reply = Reply()
    partial: dict[int, str] = {}
    complete = False
    for event in events:
        kind = event.get("type")
        if kind == "message_start":
            _count_anthropic(reply, event["message"].get("usage") or {})
        elif kind == "content_block_start":
            reply.content.append(dict(event["content_block"]))
        elif kind == "content_block_delta":
            block, delta = reply.content[event["index"]], event["delta"]
            if delta["type"] == "text_delta":
                block["text"] += delta["text"]
                on_text(delta["text"])
            elif delta["type"] == "input_json_delta":
                partial[event["index"]] = partial.get(event["index"], "") + delta["partial_json"]
            elif delta["type"] == "thinking_delta":
                block["thinking"] = block.get("thinking", "") + delta["thinking"]
            elif delta["type"] == "signature_delta":
                block["signature"] = block.get("signature", "") + delta["signature"]
        elif kind == "content_block_stop":
            if event["index"] in partial:
                reply.content[event["index"]]["input"] = _arguments(partial[event["index"]])
        elif kind == "message_delta":
            reply.stop = event["delta"].get("stop_reason") or reply.stop
            _count_anthropic(reply, event.get("usage") or {})
        elif kind == "message_stop":
            complete = True
        elif kind == "error":
            error = event.get("error") or {}
            status = {"overloaded_error": 529, "rate_limit_error": 429}.get(error.get("type"), 500)
            raise Rejected(status, json.dumps({"error": error}), None)
    if not complete:
        raise EOFError("the answer broke off")
    if reply.stop == "refusal":
        raise Problem("model_declined", "The model declined to answer that.")
    return reply


def _count_anthropic(reply: Reply, usage: dict) -> None:
    if usage.get("input_tokens") is not None:
        cached = usage.get("cache_read_input_tokens") or 0
        reply.usage["cached"] = cached
        reply.usage["input"] = usage["input_tokens"] + cached + (usage.get("cache_creation_input_tokens") or 0)
    if usage.get("output_tokens") is not None:
        reply.usage["output"] = usage["output_tokens"]


def _arguments(text: str) -> dict:
    """The tool's input. A broken one becomes an input without a command, which the harness answers."""
    try:
        value = json.loads(text or "{}")
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


# ---- OpenAI and everything that speaks like it ------------------------------------------------


def _openai_request(model: dict, key: str, system: str, messages: list[dict]) -> tuple[str, dict, dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for message in messages:
        out.extend(_to_openai(message))
    body = {
        "model": model["name"],
        "messages": out,
        "tools": [{"type": "function", "function": {
            "name": BASH["name"], "description": BASH["description"], "parameters": BASH["input_schema"]}}],
        "stream": True,
        "stream_options": {"include_usage": True},
        **model["extra"],
    }
    return "/chat/completions", {"authorization": f"Bearer {key}"} if key else {}, body


def _to_openai(message: dict) -> list[dict]:
    blocks = message["content"]
    if isinstance(blocks, str):
        return [{"role": message["role"], "content": blocks}]
    if message["role"] == "assistant":
        calls = [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": json.dumps(b["input"])}}
                 for b in blocks if b["type"] == "tool_use"]
        text = "".join(b["text"] for b in blocks if b["type"] == "text")
        return [{"role": "assistant", "content": text or None, **({"tool_calls": calls} if calls else {})}]
    out, parts = [], []
    for block in blocks:
        if block["type"] == "tool_result":
            out.append({"role": "tool", "tool_call_id": block["tool_use_id"], "content": block["content"]})
        elif block["type"] == "text":
            parts.append({"type": "text", "text": block["text"]})
        elif block["type"] == "image":
            source = block["source"]
            parts.append({"type": "image_url", "image_url": {"url": f"data:{source['media_type']};base64,{source['data']}"}})
    if parts:
        plain = all(p["type"] == "text" for p in parts)
        out.append({"role": "user", "content": "\n".join(p["text"] for p in parts) if plain else parts})
    return out


def _read_openai(events: Iterator[dict], cancel: Cancel, on_text: Callable[[str], None]) -> Reply:
    reply = Reply()
    text = ""
    calls: dict[int, dict] = {}
    for event in events:
        if event.get("error"):
            raise Rejected(500, json.dumps(event), None)
        usage = event.get("usage")
        if usage:
            reply.usage["input"] = usage.get("prompt_tokens") or 0
            reply.usage["cached"] = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
            reply.usage["output"] = usage.get("completion_tokens") or 0
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("content"):
                text += delta["content"]
                on_text(delta["content"])
            for position, part in enumerate(delta.get("tool_calls") or []):
                call = calls.setdefault(part.get("index", position), {"id": "", "name": "", "arguments": ""})
                function = part.get("function") or {}
                call["id"] = part.get("id") or call["id"]
                call["name"] = function.get("name") or call["name"]
                call["arguments"] += function.get("arguments") or ""
            reply.stop = choice.get("finish_reason") or reply.stop
    if not reply.stop:
        raise EOFError("the answer broke off")
    if reply.stop == "content_filter":
        raise Problem("model_declined", "The model declined to answer that.")
    if text:
        reply.content.append({"type": "text", "text": text})
    for index in sorted(calls):
        call = calls[index]
        reply.content.append({"type": "tool_use", "id": call["id"] or f"call_{index}_{time.time_ns()}",
                              "name": call["name"], "input": _arguments(call["arguments"])})
    return reply
