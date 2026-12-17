"""Reading a page for a plugin: one address, once, under her own name."""

from __future__ import annotations

import http.client
import re
import urllib.error
import urllib.parse
import urllib.request

from .problem import Problem

# She says who she is and never passes for a browser: what a site does not want, it can refuse.
AGENT = "klementine-desktop"
MOST = 5_000_000  # bytes


def fetch(address: str, timeout: float = 20) -> str:
    """The text at an http or https address. Raises Problem when there is none; its code says why."""
    parts = urllib.parse.urlsplit(address)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Problem("web_address", f"{address} is not the address of a page.")
    site = parts.hostname
    # What people copy has umlauts and spaces in it.
    address = urllib.parse.quote(address, safe=":/?#[]@!$&'()*+,;=%-._~")
    request = urllib.request.Request(address, headers={"user-agent": AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MOST)
            named = response.headers.get_content_charset()
    except urllib.error.HTTPError as exc:
        with exc:
            if exc.code in (401, 403, 407, 429, 451):
                raise Problem("web_refused", f"{site} doesn't want me to read that ({exc.code}).") from exc
            if exc.code in (404, 410):
                raise Problem("web_missing", f"There is nothing at that address of {site}.") from exc
            raise Problem("web_failed", f"{site} has trouble of its own ({exc.code}).") from exc
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise Problem("web_unreachable", f"I can't reach {site}. Are we online?") from exc
    inside = re.search(rb"""<meta[^>]+charset=["']?([\w-]+)|<\?xml[^>]+encoding=["']([\w-]+)""", raw[:2000], re.I)
    charset = named or (inside and (inside[1] or inside[2]).decode()) or "utf-8"
    try:
        return raw.decode(charset, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")
