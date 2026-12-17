"""/watch ADDRESS: tells you when that page changes. /watch ADDRESS sold out: when these words come or go.

"/watch" alone lists what she looks at, "/unwatch 1" ends the first of them.

    [plugin.watch]
    every = 60           # minutes between two looks, 30 without it and never less than 15

She looks from your computer, so it can also be a page only you can reach: your router, your printer, the
intranet. She sees what the server sends, not what a script in the browser adds. She does it under her own
name, and where a site says no, she stops and tells you.
"""

import datetime
import json
import time
from html.parser import HTMLParser

from klementine_desktop.problem import Problem

LITTLE = 40  # characters: with less than that to read, the page is made by a script


def setup(her):
    file = her.folder / "pages.json"
    pages = json.loads(file.read_text()) if file.exists() else []  # address, words, seen, when, looked
    pause = max(15, her.settings.get("every", 30)) * 60
    at_work = []

    def keep():
        file.write_text(json.dumps(pages, indent=1))

    def look(address, words):
        """What counts about the page: whether the words are there, or all of its text."""
        text = words_of(her.fetch(address))
        return words.lower() in text.lower() if words else text

    def watch(text):
        address, _, words = text.partition(" ")
        words = words.strip(" \"“”'")
        if not address:
            return listed()
        if "://" not in address:
            address = f"https://{address}"

        def begin(seen):
            now = time.time()
            pages[:] = [page for page in pages if (page["address"], page["words"]) != (address, words)]
            pages.append({"address": address, "words": words, "seen": seen, "when": "", "looked": now})
            keep()
            often = f"I'll look every {round(pause / 60)} minutes."
            if words:
                return f"“{words}” is {'there' if seen else 'not there'} now. {often}"
            if len(seen) < LITTLE:
                return f"There is hardly anything to read on that page, it is probably made by a script. {often}"
            return f"I know it now. {often}"
        return her.background(lambda: look(address, words), begin)

    def listed():
        lines = [f"{i}. {name(page)}" + (f", changed {page['when']}" if page["when"] else "") for i, page in enumerate(pages, 1)]
        return "\n".join(lines) or "Nothing yet. Try `/watch example.org/tickets sold out`."

    def unwatch(text):
        if not text.isdigit() or not 0 < int(text) <= len(pages):
            return f"Which one? `/unwatch 1` ends the first.\n{listed()}"
        page = pages.pop(int(text) - 1)
        keep()
        return f"I don't look at {name(page)} any more."

    def round_trip():
        """Looks at what is due, one page after the other."""
        due = [page for page in pages if time.time() - page["looked"] >= pause]
        if due and not at_work:
            at_work.append(True)
            her.background(lambda: [(page, visit(page)) for page in due], compare)

    def visit(page):
        try:
            return look(page["address"], page["words"])
        except Problem as problem:
            return problem

    def compare(seen):
        at_work.clear()
        for page, now in seen or []:
            if page not in pages:
                continue
            page["looked"] = time.time()
            if isinstance(now, Problem):
                if now.code in ("web_refused", "web_missing"):  # anything else may pass
                    pages.remove(page)
                    her.say(f"{now.detail} I've stopped looking at {name(page)}.", "sad", stays=0)
            elif now != page["seen"]:
                her.say(news(page, now), "surprised", stays=0)  # it stays until you have seen it
                page["seen"], page["when"] = now, f"{datetime.datetime.now():%d.%m. at %H:%M}"
        keep()

    def news(page, now):
        link = f"[{short(page['address'])}]({page['address'].replace('(', '%28').replace(')', '%29')})"
        if page["words"]:
            return f"“{page['words']}” is " + ("there now" if now else "gone") + f": {link}"
        return f"This page has changed: {link}"

    her.command("watch", watch, "[ADDRESS [WORDS]]: tells them when a page changes, or when the words come or go; alone it lists the pages")
    her.command("unwatch", unwatch, "NUMBER: stops watching that page")
    her.every(60, round_trip)


def short(address):
    address = address.partition("://")[2].rstrip("/")
    return address if len(address) < 48 else f"{address[:45]}..."


def name(page):
    return short(page["address"]) + (f" for “{page['words']}”" if page["words"] else "")


class Reader(HTMLParser):
    """Collects what a person could read."""

    HIDDEN = ("script", "style", "template", "noscript", "svg")

    def __init__(self):
        super().__init__()
        self.words, self.hidden = [], 0

    def handle_starttag(self, tag, attributes):
        self.hidden += tag in self.HIDDEN

    def handle_endtag(self, tag):
        self.hidden -= tag in self.HIDDEN and self.hidden > 0

    def handle_data(self, data):
        if not self.hidden:
            self.words += data.split()


def words_of(page):
    reader = Reader()
    reader.feed(page)
    return " ".join(reader.words)
