"""/date 24 december: the weekday, the holiday, and what happened then. Also /date friday, /date in 100 days.

The day can be written as 24.12.2027, 2027-12-24, friday, tomorrow or "in 100 days". `/date` alone is about today.

    [plugin.dates]
    country = "DE"       # for the holidays; without it your system's region
    language = "de"      # of the Wikipedia that tells what happened; English without it

The holidays are from date.nager.at, the events from Wikipedia. Both need no key.
"""

import datetime
import json
import os
import re

from klementine_desktop.problem import Problem

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December")


def setup(her):
    region = re.match(r"[a-z]+_([A-Z]{2})", os.environ.get("LC_TIME") or os.environ.get("LC_ALL") or os.environ.get("LANG") or "")
    country = her.settings.get("country") or (region[1] if region else "")
    feed = f"https://{her.settings.get('language', 'en')}.wikipedia.org/api/rest_v1/feed/onthisday/selected"

    def holidays(day):
        if not country:
            return []
        year = json.loads(her.fetch(f"https://date.nager.at/api/v3/PublicHolidays/{day.year}/{country}"))
        lines = []
        for holiday in year:
            if holiday["date"] == day.isoformat():
                parts = [part.partition("-")[2] for part in holiday["counties"] or []]
                only = f", but only in {', '.join(parts)}" if parts else ""
                lines.append(f"{holiday['name']}, a holiday in {country}{only}.")
        return lines or [f"No public holiday in {country}."]

    def events(day):
        """Two of them, the oldest and one from the middle."""
        there = sorted(json.loads(her.fetch(f"{feed}/{day:%m/%d}")).get("selected", []), key=lambda event: event["year"])
        return [tell(event) for event in (there if len(there) < 3 else (there[0], there[len(there) // 2]))]

    def look_up(day, today):
        lines = [f"**{DAYS[day.weekday()]}, {day.day} {MONTHS[day.month - 1]} {day.year}**",
                 f"{how_far((day - today).days)}, in week {day.isocalendar().week}."]
        for part in (holidays, events):
            try:
                lines += part(day)
            except Problem as problem:  # the calendar itself needs no network
                if problem.code != "web_missing":  # a country or a language they do not have
                    lines.append(problem.detail)
        return "\n".join(lines)

    def date(text):
        today = datetime.date.today()
        day = read(text, today)
        if not day:
            return f"I can't read “{text}” as a date. Try `/date 24 december`, `/date 24.12.2027` or `/date friday`."
        return her.background(lambda: look_up(day, today))

    her.command("date", date, "[DATE]: its weekday, how far away it is, whether it is a holiday, what happened then")


def read(text, today):
    """The day somebody means, or None. Without a year it is the next one. 12/24 is nobody's guess."""
    text = text.lower().strip(" .?!")
    if text in ("", "today", "tomorrow", "yesterday"):
        return today + datetime.timedelta(days={"tomorrow": 1, "yesterday": -1}.get(text, 0))
    if ahead := re.fullmatch(r"in (\d{1,5}) (day|week)s?", text):
        return today + datetime.timedelta(days=int(ahead[1]) * (7 if ahead[2] == "week" else 1))
    if weekday := re.fullmatch(r"(?:next |on )?([a-z]{3,})", text):
        names = [name.lower().startswith(weekday[1]) for name in DAYS]
        return today + datetime.timedelta(days=(names.index(True) - today.weekday() - 1) % 7 + 1) if any(names) else None
    if iso := re.fullmatch(r"(\d{4})-(\d\d?)-(\d\d?)", text):
        year, month, day = map(int, iso.groups())
    elif dotted := re.fullmatch(r"(\d\d?)\. ?(\d\d?)(?:\. ?(\d{4}))?", text):
        day, month, year = (int(part or 0) for part in dotted.groups())
    else:
        named = re.fullmatch(r"(?:the )?(\d\d?)(?:st|nd|rd|th|\.)? (?:of )?([a-z]{3,}),?(?: (\d{4}))?", text)
        turned = re.fullmatch(r"([a-z]{3,}) (\d\d?)(?:st|nd|rd|th)?,?(?: (\d{4}))?", text)
        if not named and not turned:
            return None
        day, name, year = named.groups() if named else (turned[2], turned[1], turned[3])
        month = next((i for i, month in enumerate(MONTHS, 1) if month.lower().startswith(name)), 0)
        day, year = int(day), int(year or 0)
    for guess in (year,) if year else range(today.year, today.year + 9):  # nine, for the 29th of February
        try:
            found = datetime.date(guess, month, day)
        except ValueError:
            continue
        if year or found >= today:
            return found
    return None


def tell(event):
    year, text = event["year"], event["text"].replace("\xad", "")
    text = re.sub(r"\s*\([^()]*(?:pictured|depicted)\)", "", text)  # the picture is not here
    return f"**{year if year > 0 else f'{-year} BC'}** {' '.join(text.split())}"


def how_far(days):
    if abs(days) < 2:
        return ("Yesterday", "Today", "Tomorrow")[days + 1]
    return f"In {days} days" if days > 0 else f"{-days} days ago"
