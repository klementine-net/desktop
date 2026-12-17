"""The examples that read the web, with made-up pages: what they say in each case."""

import datetime
import json
import threading
import time
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from klementine_desktop import web
from klementine_desktop.config import SOURCE
from klementine_desktop.plugins import load
from klementine_desktop.problem import Problem

from .fake import OwnFolders
from .test_plugins import App

LISBON = {"results": [{"name": "Lisbon", "country": "Portugal", "admin1": "Lisbon", "latitude": 38.7, "longitude": -9.1},
                      {"name": "Lisbon", "country": "United States", "admin1": "Ohio", "latitude": 40.8, "longitude": -80.8}]}


def week(*rain):
    first = datetime.date(2026, 12, 17)  # a Thursday
    return {"daily": {"time": [str(first + datetime.timedelta(days=i)) for i in range(7)], "weather_code": [45, 80, 3, 0, 95, 73, 2],
                      "temperature_2m_min": [9.5] * 7, "temperature_2m_max": [14.2] * 7, "precipitation_probability_max": rain}}


class Examples(OwnFolders):
    def use(self, name, pages, **settings):
        """Loads an example; `pages` maps a piece of an address to what is there, text, data or a Problem."""
        self.app, self.pages, self.read = App({"plugin": {name: settings}}), pages, []

        def fetch(address):
            self.read.append(address)
            page = next((page for part, page in self.pages.items() if part in address), Problem("web_missing", "Nothing there."))
            if isinstance(page, Problem):
                raise page
            return page if isinstance(page, str) else json.dumps(page)
        patch = unittest.mock.patch("klementine_desktop.plugins.fetch", fetch)
        patch.start()
        self.addCleanup(patch.stop)
        self.plugin = load(self.app, SOURCE / f"examples/plugins/{name}.py")
        self.assertEqual(self.plugin.trouble, "")
        self.assertEqual(self.read, [], "nothing is read while it loads")

    def say(self, command, text=""):
        """What she answers to /command text: her words, or the code of the problem."""
        answer = self.plugin.her.commands[command][0](text)
        if answer is None or isinstance(answer, str):
            return answer
        out = []
        answer.done = out.append
        self.app.land()
        return out[0].code if isinstance(out[0], Problem) else out[0]

    def test_reads_aloud_with_the_voice_of_each_system(self):
        self.use("read_aloud", {})
        [speak] = self.plugin.her.listeners["answered"]
        for system, program in (("linux", "spd-say"), ("darwin", "say"), ("win32", "powershell.exe")):
            with unittest.mock.patch("sys.platform", system), unittest.mock.patch("subprocess.Popen") as start:
                speak("**Grüße** from `her`")
                (command,), more = start.call_args
                self.assertEqual(command[0], program)
                self.assertIn("Grüße from her", more["env"]["HER_WORDS"] if system == "win32" else command[-1])
                self.assertEqual(self.say("hush"), "Quiet now.")
                self.assertEqual(start.return_value.terminate.called, system != "linux")

    def test_weather(self):
        self.use("weather", {"geocoding": LISBON, "forecast": week(13, 55, 35, 0, 80, 10, 0)})
        said = self.say("weather", "Lisbon")
        self.assertIn("**Lisbon, Portugal**\nRain is likely on Friday and Monday.\n**Thu** 10 to 14°, fog\n**Fri** 10 to 14°, showers, 55 %", said)
        self.assertIn("United States", self.say("weather", "Lisbon, Ohio"))
        self.assertIn("can't find", self.say("weather", "Lisbon, Mars"))
        self.assertIn("Where?", self.say("weather"))
        self.pages["forecast"] = week(*[90] * 7)
        self.assertIn("\nRain or snow is likely every day.\n", self.say("weather", "Lisbon"))
        self.pages["forecast"] = week(0, 0, 0, 0, 0, 90, 0)
        self.assertIn("\nSnow is likely on Tuesday.\n", self.say("weather", "Lisbon"))
        self.pages["forecast"] = week(*[0] * 7)
        self.assertIn("dry all week", self.say("weather", "Lisbon"))
        self.pages["geocoding"] = {}
        self.assertIn("can't find", self.say("weather", "Atlantis"))
        self.pages["geocoding"] = Problem("web_unreachable", "No.")
        self.assertEqual(self.say("weather", "Lisbon"), "web_unreachable")

    def test_she_wears_the_umbrella_only_on_a_wet_day(self):
        self.use("weather", {"geocoding": LISBON, "forecast": week(80, 0, 0, 0, 0, 0, 0)}, place="Lisbon", at="07:30")
        soon, again, morning = [entry[1] for entry in self.app.timers]
        for rain, worn in ((80, 1), (90, 1), (0, 0), (0, 0), (60, 1)):
            self.pages["forecast"] = week(rain, 0, 0, 0, 0, 0, 0)
            again()
            self.app.land()
            self.assertEqual(len(self.app.motion.worn), worn)
        morning()
        self.assertEqual(self.app.asked, ["/weather"])
        self.assertIn("Lisbon", self.say("weather"))
        self.plugin.her.leave()
        self.assertEqual((self.app.motion.worn, self.app.timers), ([], []))

    def test_wikipedia(self):
        article = {"titles": {"normalized": "Mercury (planet)"}, "extract": "It is small. " + "It is hot. " * 40,
                   "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Mercury_(planet)"}}}
        self.use("wikipedia", {"featured": {"tfa": article}, "search/page": {"pages": [{"key": "Mercury_(planet)"}]}, "summary": article})
        said = self.say("wiki")
        self.assertTrue(said.startswith("**Mercury (planet)**\nIt is small. It is hot."))
        self.assertLess(len(said), 450)
        self.assertTrue(said.endswith("[Read on](https://en.wikipedia.org/wiki/Mercury_%28planet%29)"))
        self.assertEqual(self.say("wiki", "the planet"), said)
        self.assertIn("summary/Mercury_%28planet%29", self.read[-1])
        self.pages["featured"] = {}
        self.assertIn("no article of the day", self.say("wiki"))
        self.pages["search/page"] = {"pages": []}
        self.assertIn("nothing about", self.say("wiki", "qwxz"))

    def test_dates_are_read_the_way_people_write_them(self):
        self.use("dates", {})
        namespace = {}  # the function by itself: what a plugin keeps is only what it gave her
        exec(compile((SOURCE / "examples/plugins/dates.py").read_text("utf-8"), "dates.py", "exec"), namespace)
        today = datetime.date(2026, 12, 17)  # a Thursday
        for text, day in {"": "2026-12-17", "Tomorrow": "2026-12-18", "24 december": "2026-12-24", "Dec 24th": "2026-12-24",
                          "the 24th of December, 2027": "2027-12-24", "24.12.": "2026-12-24", "24.12.2027": "2027-12-24",
                          "1. 3.": "2027-03-01", "2025-02-28": "2025-02-28", "friday": "2026-12-18", "next thursday": "2026-12-24",
                          "in 100 days": "2027-03-27", "in 2 weeks": "2026-12-31", "29 feb": "2028-02-29", "march 1": "2027-03-01"}.items():
            self.assertEqual(str(namespace["read"](text, today)), day, text)
        for text in ("12/24", "soon", "31 april", "2026-13-01", "2027-02-29", "the 5th"):
            self.assertIsNone(namespace["read"](text, today), text)

    def test_dates(self):
        self.use("dates", {"PublicHolidays/2027": [
            {"date": "2027-01-06", "name": "Epiphany", "counties": ["DE-BW", "DE-BY"]},
            {"date": "2027-12-25", "name": "Christmas Day", "counties": None}],
            "selected/01/06": {"selected": [{"year": y, "text": f"event{y} (hat pictured) (or not)"} for y in (2001, 1838, 1912, -217, 1994)]}},
            country="DE")
        said = self.say("date", "6.1.2027")
        self.assertIn("**Wednesday, 6 January 2027**", said)
        self.assertIn("Epiphany, a holiday in DE, but only in BW, BY.", said)
        self.assertTrue(said.endswith("\n**217 BC** event-217 (or not)\n**1912** event1912 (or not)"), said)
        self.assertIn("Christmas Day, a holiday in DE.", self.say("date", "25.12.2027"))
        self.assertIn("No public holiday in DE.", self.say("date", "24.12.2027"))
        self.assertIn("can't read", self.say("date", "12/24"))
        self.pages = {"": Problem("web_unreachable", "No net.")}
        self.assertEqual(self.say("date", "6.1.2027").count("No net."), 2)  # and still the weekday

    def test_news(self):
        rss = ('<?xml version="1.0" encoding="UTF-8"?><rss><channel><title>The Daily</title><item><title>A [big] *thing*</title>'
               '<link>https://x.org/a_(b)</link></item></channel></rss>')
        atom = ('<feed xmlns="http://www.w3.org/2005/Atom"><title>Other</title><entry><title>News</title>'
                '<link href="https://y.org/1"/></entry></feed>')
        self.use("news", {"one": rss, "two": atom, "three": Problem("web_failed", "Broken.")},
                 feeds=["https://one", "https://two", "https://three"])
        self.assertEqual(self.say("news"), "**The Daily**\n- [A big thing](https://x.org/a_%28b%29)\n\n"
                         "**Other**\n- [News](https://y.org/1)\n\nBroken.")
        self.assertIsNone(self.say("news", "anything about trains?"))
        self.assertIn("anything about trains?", self.app.asked[0])
        self.assertNotIn("big", self.app.asked[0])  # what others wrote never counts as your words

    def test_watch(self):
        page = "<html><style>p {}</style><p>Tickets: Sold  <b>out</b></p><script>sold out</script></html>"
        self.use("watch", {"x.org": page})
        again = self.app.timers[0][1]

        def later():
            file = self.plugin.her.folder / "pages.json"
            self.assertTrue(file.exists())
            with unittest.mock.patch.object(time, "time", return_value=time.time() + self.hours * 3600):
                again()
                self.app.land()
            self.hours += 1
        self.hours = 1
        self.assertIn("Nothing yet", self.say("watch"))
        self.assertIn("“sold out” is there now. I'll look every 30 minutes.", self.say("watch", "x.org/t sold out"))
        again()
        self.assertEqual(self.app.works, [])  # it is not time yet
        later()
        self.assertEqual(self.app.notes, [])
        self.pages["x.org"] = "<p>Tickets: from 20</p><script>sold out</script>"
        later()
        self.assertEqual(self.app.notes, ["“sold out” is gone: [x.org/t](https://x.org/t)"])
        self.pages["x.org"] = Problem("web_unreachable", "No net.")
        later()  # that may pass
        self.assertEqual(len(self.app.notes), 1)
        self.assertIn("1. x.org/t for “sold out”, changed ", self.say("watch"))
        self.pages["x.org"] = Problem("web_refused", "No.")
        later()
        self.assertIn("I've stopped looking", self.app.notes[1])
        self.assertIn("Nothing yet", self.say("watch"))
        self.pages["x.org"] = "<script>all()</script>"
        self.assertIn("hardly anything", self.say("watch", "https://x.org"))
        self.assertIn("Which one?", self.say("unwatch", "2"))
        self.assertIn("don't look at x.org", self.say("unwatch", "1"))


class Fetch(unittest.TestCase):
    def test_reads_a_page_and_names_what_went_wrong(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                seen.append((self.path, self.headers["user-agent"]))
                status = int(self.path[1:4])
                self.send_response(status)
                self.send_header("content-type", "text/html")
                self.end_headers()
                self.wfile.write('<meta charset="latin-1">Grüße'.encode("latin-1"))
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        self.assertIn("Grüße", web.fetch(f"{base}/200/ü b"))
        self.assertEqual(seen[0], ("/200/%C3%BC%20b", web.AGENT))
        for address, code in ((f"{base}/403", "web_refused"), (f"{base}/429", "web_refused"), (f"{base}/404", "web_missing"),
                              (f"{base}/500", "web_failed"), ("http://127.0.0.1:9", "web_unreachable"),
                              ("file:///etc/passwd", "web_address"), ("nonsense", "web_address")):
            with self.assertRaises(Problem) as caught:
                web.fetch(address, timeout=3)
            self.assertEqual(caught.exception.code, code, address)


if __name__ == "__main__":
    unittest.main()
