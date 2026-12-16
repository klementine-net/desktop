"""Reminds you to drink. [plugin.water] every = 45 changes the minutes; "/water" says how often you did."""

import datetime


def setup(her):
    diary = her.folder / f"{datetime.date.today()}.txt"

    def glasses():
        return len(diary.read_text()) if diary.exists() else 0

    def remind():
        her.burst("drop", 5)
        her.say("Time for a glass of water.", face="curious")

    def drank():
        diary.write_text("x" * (glasses() + 1))
        her.face("proud")
        her.say(f"Glass number {glasses()} today.")

    her.every(her.settings.get("every", 60) * 60, remind)
    her.menu("I had some water", drank)
    her.command("water", lambda _text: f"You had {glasses()} today.", "how much you drank")
