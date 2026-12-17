"""Her settings: one TOML file over the defaults in config.toml next to this module."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

from . import system
from .problem import Problem

# Where her source is. A copy of the last version that worked (see the launcher) still names the original.
SOURCE = Path(os.environ.get("KLEMENTINE_SOURCE") or Path(__file__).resolve().parent.parent)
DEFAULTS = Path(__file__).with_name("config.toml")
FREE_TABLES = ("model.extra", "model.price", "plugin")


def _xdg(variable: str, fallback: str) -> Path:
    return Path(os.environ.get(variable) or Path.home() / fallback) / "klementine-desktop"


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def socket_path() -> Path:
    fallback = f"/run/user/{os.getuid()}" if system.NAME == "linux" else data_dir()
    return Path(os.environ.get("XDG_RUNTIME_DIR") or fallback) / "klementine-desktop.sock"


def config_path() -> Path:
    return config_dir() / "config.toml"


def _merge(base: dict, over: dict, path: str, notes: list[str]) -> dict:
    out = dict(base)
    for key, value in over.items():
        where = f"{path}.{key}" if path else key
        free = any(where == table or where.startswith(table + ".") for table in FREE_TABLES)
        if key not in base and not free:
            notes.append(f"There is no setting called {where}.")
            continue
        default = base.get(key)
        if isinstance(default, dict) and isinstance(value, dict):
            out[key] = _merge(default, value, where, notes)
        elif free or default is None or _same_kind(default, value):
            out[key] = value
        else:
            raise Problem("bad_config", f"{where} should look like {default!r}, not {value!r}.")
    return out


def _same_kind(default: Any, value: Any) -> bool:
    if isinstance(default, bool) or isinstance(value, bool):
        return isinstance(default, bool) and isinstance(value, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float))
    return isinstance(value, type(default))


class Config:
    """The settings in force. `config["model"]["name"]` reads one; `notes` lists unknown settings."""

    def __init__(self, over: dict | None = None):
        defaults = tomllib.loads(DEFAULTS.read_text("utf-8"))
        self.notes: list[str] = []
        over = over or {}
        self.values = _merge(defaults, over, "", self.notes)
        # The default price belongs to the default model: another model without its own has none.
        theirs = over.get("model", {})
        if theirs.get("name", defaults["model"]["name"]) != defaults["model"]["name"] and "price" not in theirs:
            self.values["model"]["price"] = {}

    def __getitem__(self, key: str) -> Any:
        return self.values[key]

    @classmethod
    def load(cls) -> "Config":
        path = config_path()
        try:
            return cls(tomllib.loads(path.read_text("utf-8")))
        except FileNotFoundError:
            return cls()
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
            raise Problem("bad_config", f"{path} is not valid TOML: {exc}") from exc

    def key(self, table: str) -> str:
        """The API key for `model` or `voice`: the file's, else the environment's, else ""."""
        own = self[table]
        if own["api_key"]:
            return own["api_key"].strip()
        for name in self.key_names(table):
            if os.environ.get(name):
                return os.environ[name].strip()
        if table == "voice" and self["model"]["provider"] == "openai":
            theirs = self["model"]["api_base"] or "https://api.openai.com/v1"
            if theirs.rstrip("/") == own["api_base"].rstrip("/"):
                return self.key("model")
        return ""

    def key_names(self, table: str) -> list[str]:
        """The environment variables that may hold the key, best first."""
        named = self[table]["api_key_env"]
        if named:
            return [named]
        if table == "model":
            return ["ANTHROPIC_API_KEY" if self["model"]["provider"] == "anthropic" else "OPENAI_API_KEY"]
        return ["OPENAI_API_KEY"] if "api.openai.com" in self["voice"]["api_base"] else []

    def plugins_dir(self) -> Path:
        folder = self["plugins"]["folder"]
        return Path(folder).expanduser() if folder else config_dir() / "plugins"


def write_first_config() -> Path:
    """Puts the commented defaults where the person edits them, once. Only they may read it: it
    holds keys."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
            file.write(DEFAULTS.read_text("utf-8"))
    return path
