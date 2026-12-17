"""Tests that leave the person's desktop alone."""

import os

# Their shortcuts are in GNOME's settings. GTK decides once for the whole program where those are, as soon as it finds a
# desktop, so this has to come before anything else. `tests/person.py` is for a desktop of its own and takes it back.
os.environ["GSETTINGS_BACKEND"] = "memory"
