"""/wiki: Wikipedia's article of the day in a few sentences. /wiki clementine: the same about anything.

    [plugin.wikipedia]
    language = "de"      # any language Wikipedia has; English without it
    at = "08:00"         # the article of the day, every day by herself
"""

import datetime
import json
import re
from urllib.parse import quote

LONG = 330  # characters after which no further sentence begins


def setup(her):
    site = f"https://{her.settings.get('language', 'en')}.wikipedia.org"

    def today():
        feed = json.loads(her.fetch(f"{site}/api/rest_v1/feed/featured/{datetime.date.today():%Y/%m/%d}"))
        article = feed.get("tfa")  # not every language chooses one every day
        return tell(article) if article else "There is no article of the day today."

    def about(topic):
        found = json.loads(her.fetch(f"{site}/w/rest.php/v1/search/page?limit=1&q={quote(topic)}"))["pages"]
        if not found:
            return f"Wikipedia has nothing about {topic}."
        return tell(json.loads(her.fetch(f"{site}/api/rest_v1/page/summary/{quote(found[0]['key'], safe='')}")))

    def tell(article):
        link = article["content_urls"]["desktop"]["page"].replace("(", "%28").replace(")", "%29")
        return f"**{article['titles']['normalized']}**\n{first_sentences(article['extract'])}\n[Read on]({link})"

    her.command("wiki", lambda topic: her.background(lambda: about(topic) if topic else today()),
                "[TOPIC]: what Wikipedia says about it in a few sentences, or its article of the day")
    if her.settings.get("at"):
        her.at(her.settings["at"], lambda: her.ask("/wiki"))


def first_sentences(text):
    """The beginning, up to the end of a sentence."""
    kept = ""
    for sentence in re.split(r"(?<=[.!?])\s+(?=[^\sa-z])", text.replace("\xad", "").strip()):
        if kept and len(kept) + len(sentence) > LONG:
            break
        kept += f" {sentence}"
    return kept.strip()
