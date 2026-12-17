"""/weather [place]: the next seven days. On a rainy day at home she wears an umbrella.

    [plugin.weather]
    place = "Lisbon"     # or "Lisbon, Portugal"; without it you name one each time
    at = "07:30"         # every morning by herself
    fahrenheit = true

From open-meteo.com, which is free for personal use and needs no key.
"""

import datetime
import json
import math
from urllib.parse import urlencode

PLACES = "https://geocoding-api.open-meteo.com/v1/search?"
FORECAST = "https://api.open-meteo.com/v1/forecast?"
# The weather codes of the WMO: each word counts up to its number.
SKY = ((0, "clear"), (1, "mostly clear"), (2, "some clouds"), (3, "cloudy"), (48, "fog"), (57, "drizzle"), (67, "rain"),
       (77, "snow"), (82, "showers"), (86, "snow showers"), (99, "thunderstorms"))
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WET = 50  # percent from which she calls it a wet day


def setup(her):
    home = her.settings.get("place", "")
    umbrella = []  # what takes it off, while she wears it

    def find(place):
        """The place as the map knows it, or None. "Lisbon, Portugal" tells two Lisbons apart."""
        name, _, where = (part.strip() for part in place.partition(","))
        found = json.loads(her.fetch(PLACES + urlencode({"name": name, "count": 10}))).get("results", [])
        return next((p for p in found if where.lower() in f"{p.get('country', '')} {p.get('admin1', '')}".lower()), None)

    def forecast(spot):
        """Seven days: the date, the sky in a word, the lowest, the highest, the chance of rain in percent."""
        days = json.loads(her.fetch(FORECAST + urlencode({
            "latitude": spot["latitude"], "longitude": spot["longitude"], "timezone": "auto", "forecast_days": 7,
            "daily": "weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max",
            "temperature_unit": "fahrenheit" if her.settings.get("fahrenheit") else "celsius"})))["daily"]
        return [(datetime.date.fromisoformat(day), next(word for most, word in SKY if code <= most), round(low), round(high), rain or 0)
                for day, code, low, high, rain in zip(*days.values())]

    def week(place):
        spot = find(place)
        if not spot:
            return f"I can't find {place} on the map."
        days = forecast(spot)
        lines = [f"**{spot['name']}, {spot.get('country', '')}**", summary(days)]
        for day, sky, low, high, rain in days:
            lines.append(f"**{DAYS[day.weekday()][:3]}** {low} to {high}°, {sky}" + (f", {rain} %" if rain >= 20 else ""))
        return "\n".join(lines)

    def weather(text):
        place = text or home
        if not place:
            return "Where? Try `/weather Lisbon`, or put your `place` under `[plugin.weather]` in my settings."
        return her.background(lambda: week(place))

    def rains_today():
        spot = find(home)
        return bool(spot) and forecast(spot)[0][4] >= WET

    def dress(rain):
        if rain and not umbrella:
            umbrella.append(her.wear(paint_umbrella, width=150, height=112))
        elif not rain and umbrella:
            umbrella.pop()()

    her.command("weather", weather, "[PLACE]: the weather of the next seven days")
    if home:
        look = lambda: her.background(rains_today, dress)  # noqa: E731
        her.after(5, look)
        her.every(3 * 3600, look)
        if her.settings.get("at"):
            her.at(her.settings["at"], lambda: her.ask("/weather"))


def summary(days):
    wet = [(DAYS[day.weekday()], "snow" in sky) for day, sky, _, _, rain in days if rain >= WET]
    if not wet:
        return "Probably dry all week."
    what = {(True,): "Snow", (False,): "Rain"}.get(tuple({snow for _, snow in wet}), "Rain or snow")
    names = [name for name, _ in wet]
    when = "every day" if len(wet) == len(days) else "on " + (", ".join(names[:-1]) + " and " if names[1:] else "") + names[-1]
    return f"{what} is likely {when}."


def paint_umbrella(ctx):
    """It stands on (0, 0): a handle, and a roof with three arches."""
    ctx.set_line_width(7)
    ctx.set_source_rgb(0.14, 0.14, 0.11)
    ctx.move_to(0, 4)
    ctx.line_to(0, -104)
    ctx.stroke()
    ctx.arc(0, -36, 75, math.pi, 0)
    for x in (50, 0, -50):
        ctx.arc_negative(x, -36, 25, 0, math.pi)
    ctx.close_path()
    ctx.set_source_rgb(0.25, 0.5, 0.95)
    ctx.fill()
