"""/news: the headlines. /news in three sentences: she reads them and sums them up, or answers what you ask.

    [plugin.news]
    feeds = ["https://feeds.bbci.co.uk/news/world/rss.xml", "https://www.tagesschau.de/index~rss2.xml"]
    at = "08:00"         # the headlines, every day by herself

The headlines alone need no model and no key. A question is a request like any other.
"""

import re
import xml.etree.ElementTree as ET

from klementine_desktop.problem import Problem

FEEDS = ["https://feeds.bbci.co.uk/news/world/rss.xml"]
ATOM = "{http://www.w3.org/2005/Atom}"


def setup(her):
    feeds = her.settings.get("feeds", FEEDS)

    def headlines():
        if len(feeds) == 1:
            return read(her.fetch(feeds[0]), 7)
        parts = []
        for feed in feeds:
            try:
                parts.append(read(her.fetch(feed), 4))
            except Problem as problem:  # the others may be there
                parts.append(problem.detail)
        return "\n\n".join(parts)

    def news(question):
        if not question:
            return her.background(headlines)
        # She gets the headlines from the command, as something she read and not as something you said.
        her.ask(f"{question}\n\nThis is about today's news: `klementine /news` prints the headlines.")

    her.command("news", news, "without more words: today's headlines, with links")
    if her.settings.get("at"):
        her.at(her.settings["at"], lambda: her.ask("/news"))


def read(feed, most):
    """The name of an RSS or Atom feed and its first entries, as links."""
    root = ET.fromstring(feed.strip())
    name = root.findtext("channel/title") or root.findtext(f"{ATOM}title") or "News"
    lines = [f"**{plain(name).split(' - ')[0]}**"]  # many add a slogan
    for entry in [*root.iter("item"), *root.iter(f"{ATOM}entry")][:most]:
        title = plain(entry.findtext("title") or entry.findtext(f"{ATOM}title") or "")
        other = entry.find(f"{ATOM}link")
        link = (entry.findtext("link") or (other.get("href") if other is not None else "") or "").strip()
        lines.append(f"- [{title}]({link.replace('(', '%28').replace(')', '%29')})" if link else f"- {title}")
    return "\n".join(lines)


def plain(text):
    """Somebody else's words, without what would count as formatting in her bubble."""
    return " ".join(re.sub(r"[\[\]*`]", "", text).split())
