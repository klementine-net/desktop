"""CHANGELOG.md: what is new in her from version to version, and which of it a person has not been told yet."""

from __future__ import annotations

import re
from pathlib import Path

from .config import SOURCE


def read(source: Path = SOURCE) -> str:
    try:
        return (source / "CHANGELOG.md").read_text("utf-8")
    except OSError:
        return ""


def lines(text: str) -> list[str]:
    """Its entries, each one line however it was wrapped."""
    found: list[str] = []
    for line in text.splitlines():
        if line.startswith("- "):
            found.append(line[2:].strip())
        elif found and line.startswith("  ") and line.strip():
            found[-1] += " " + line.strip()
        elif line.strip():
            found.append("")  # a heading or a sentence ends the entry before it
    return [line for line in found if line]


def new(told: str, now: str) -> list[str]:
    """The entries of `now` that `told` did not have, newest first."""
    before = set(lines(told))
    return [line for line in lines(now) if line not in before]


def version(text: str) -> str:
    """The version on top."""
    heading = re.search(r"^## (\S+)", text, re.M)
    return heading[1] if heading else ""
