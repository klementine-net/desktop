# Bringing Klementine to a computer

This page is for an agent (Claude Code, Codex, whichever you use) that is asked to bring her to a
computer. If you are a person: open this folder with your agent and say

> Read INSTALL.md and bring Klementine to this computer.

On Ubuntu, macOS and Windows you need no agent: [README.md](README.md#start) has the way in, and she asks the rest herself.
This page is for when that went wrong, and for every other system.

## How far she is

For every new version GitHub's computers use her the way a person does on a first day
([`tests/person.py`](tests/person.py)), on Ubuntu 24.04 with GNOME, on macOS and on Windows, each beginning without
anything she needs: they start her as the README says, click, call her with the shortcut, type, allow a command, stop one,
let her listen, change her, restart her with the desktop, and send her away again. The newest
[check](https://github.com/klementine-net/desktop/actions/workflows/check.yml) says how that went and has a picture of
every step.

What no test computer can tell is how she does on yours: with a real microphone (theirs hear a recording), with two
screens, with the programs you have, and for longer than a few minutes. On macOS and Windows nobody has used her yet.
Other systems are untried. **You may be the first.** Say what you found.

## What has to be true at the end

This is what she is, on any system. The doctor's codes are in brackets.

1. She stands on the desktop as one flat shape. Around her there is nothing but the desktop: no box,
   no border, no shadow, and a click beside her reaches what is behind her. [`display`, `seen`]
2. She stays in front of other windows, and stands and hops where she wants to. [`place`, `frames`]
3. She never takes the keyboard by herself. When the person calls her, they can type at once; Escape
   gives the keyboard back to where they were. [`modest`, `keyboard`, `seen`]
4. A shortcut calls her from anywhere: `Ctrl+Space`, or the one the person would rather have.
5. Her commands run in bash with the person's rights. She says what each one does first, and can show it.
   Stop ends it and everything it started. [`shell`, `stop`]
6. `klementine ...` in a terminal reaches her, and nobody else on the computer can. [`door`]
7. She hears, if the person wants that. [`ears`]
8. Settings, plugins, notes and source are files she and the person can change, and she comes back
   after a change. The same on every system: `~/.config/klementine-desktop` and
   `~/.local/share/klementine-desktop`.

## What is the person's, not yours

Ask before each of these, one by one, and do without if the answer is no:

- installing packages,
- letting her move in (`klementine install`): she starts with the desktop then, has her two shortcuts and stands among the apps,
- opening the microphone (`klementine doctor ears`).

And leave these to them entirely: **the API key** (they put it into the settings file themselves; do
not ask for it, read it or print it), and turning off `terminal.ask`.

## What she needs

Python 3.11 or newer with GTK 3, cairo and their bindings, and bash. Nothing from PyPI. SoX if she is
to hear.

**Ubuntu, Debian**

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 alsa-utils
```

The launcher's first line is `/usr/bin/python3`, the Python these belong to. On a Wayland desktop she
needs XWayland, which most have.

**macOS**, with [Homebrew](https://brew.sh)

```bash
brew install gtk+3 pygobject3 python@3.14 sox
```

`./klementine` runs that itself after a yes, and goes on in the Python of Homebrew's that got the bindings; Apple's own is too
old. If it finds none, Homebrew builds the bindings for another version by now: `brew info pygobject3` names the
Pythons it was built with. Install one of those and start her again.

For a Mac with an Intel chip Homebrew has most of this only as source and builds it on the spot. That took longer than the 25
minutes the test waits, so nobody has seen her run there.

**Windows**, with [MSYS2](https://www.msys2.org)

`klementine.cmd` installs it with winget after a yes, and these parts of it. By hand, in its **UCRT64** terminal (not the
MSYS one: its Python cannot open windows):

```bash
pacman -S mingw-w64-ucrt-x86_64-gtk3 mingw-w64-ucrt-x86_64-python-gobject mingw-w64-ucrt-x86_64-python-cairo mingw-w64-ucrt-x86_64-sox
```

**Another Linux or BSD**: the same parts under their local names, an X server or XWayland, and a
compositor, without which she stands in a box. Her shortcut she can only set in GNOME.

## Try her

On Windows it is `klementine.cmd` wherever this page says `./klementine`.

```bash
./klementine check
```

```bash
./klementine doctor
```

The doctor prints a line for each thing: `ok`, `failed`, or `look`, a question only somebody who sees
the screen can answer. It shows her for a few seconds and takes the keyboard for one. It uses folders
of its own and leaves nothing behind.

Then start her (`./klementine`) and go through the `look` lines, with a screenshot or with the
person. They know best whether she looks right.

The unit tests run on all three systems, with the Python she runs in (the doctor's line `system` names it): `-m unittest`.
`tests/person.py` uses her for real. It takes the keyboard and moves her in and out again, so it is for a computer nobody is
working on.

## When something fails

Everything that differs between systems is in [`system.py`](klementine_desktop/system.py), plus the shortcuts in
[`keys.py`](klementine_desktop/keys.py), the places in [`install.py`](klementine_desktop/install.py) and the two doors in
[`remote.py`](klementine_desktop/remote.py). Put it right there, not where you noticed it, and keep
what Linux does as it is. [AGENTS.md](AGENTS.md) has the rules of the house.

What GTK 3.24's source says and the test computers have shown, so that you need not look it up:

| Code | macOS | Windows |
| --- | --- | --- |
| `seen`: a shadow, or she vanishes when another app is in front | The kind of window decides both. `TOOLBAR` has neither; `UTILITY`, `DOCK` and `NORMAL` have a shadow, `UTILITY` also hides (`kind_of_window`). Only counts before the window is first shown. | `UTILITY` keeps her off the taskbar. |
| `seen`: clicks beside her | GTK's input shape does nothing here. It depends on macOS letting clicks through fully transparent pixels. | GTK answers "nobody is here" outside her shape. |
| `seen`: in front | GTK's level lets other windows cover her, and it knows no Spaces. She asks macOS for both herself (`stay_in_front`). | Set as topmost when shown. |
| `seen`: a button of hers needs two clicks | GTK spends the first click on waking the app. She tells it that it is awake (`_hear_every_click`). | Not there. |
| `display` | Every window can be transparent. | Only windows without decoration, which hers are, and not with `GDK_WIN32_LAYERED=0`. |
| `keyboard` | GTK makes the window the key window but does not bring the *app* to the front, so nobody could type in the field. She activates the app first (`take_keyboard`), and the one from before when her bubble closes (`give_keyboard_back`). | Windows refuses the foreground to a program that was not used last. Her shortcut counts as use. |
| `modest` | GTK refuses the keyboard for her body. | The same, also when she is clicked. |
| `stop` | As on Linux. | A job keeps everything a command starts (`keep_together`). `taskkill /T` alone follows parents and misses what bash has started. |
| `shell` | Apple's bash 3.2, with Homebrew added to the `PATH`. | The bash of the MSYS2 her Python lives in, never WSL's (`bash`). `klementine: command not found` means the `PATH` did not arrive (`around_bash`). |
| `ears` | Perfect silence means the permission is missing: System Settings, Privacy & Security, Microphone, for the program that started her. | Windows' default input. |

On GNOME with Wayland two things come from GNOME and not from her:

- **She looks blurry.** With "Fractional Scaling" on, GNOME lets X11 programs draw at 100% and enlarges the picture. At 100% or
  200% you can switch it off in Settings, Displays: the size stays, and she is sharp.
- **She looks at the pointer only when it is over her.** GNOME tells an X11 program where the pointer is only over X11 windows,
  and most are Wayland windows by now. On macOS, Windows and X11 she sees it from four times her own width away.

Stay with Python's standard library and GTK where you can: she has to be able to change herself
without installing anything.

## Moving in

With the person's yes:

```bash
./klementine install
```

It prints what it did, and `klementine uninstall` takes all of it back.

| | Linux | macOS | Windows |
| --- | --- | --- | --- |
| Starts with the desktop | `~/.config/autostart` | a LaunchAgent | a link in the Startup folder |
| Among the apps | `~/.local/share/applications` | `~/Applications/Klementine.app` | a link in the start menu |
| `klementine` in a terminal | `~/.local/bin` | Homebrew's `bin` | `~/.local/share/klementine-desktop/bin`, added to your `PATH` |
| The shortcuts | GNOME's own settings keep them | she holds them while she runs | she holds them while she runs |

**The shortcuts.** `Ctrl+Space` to write to her and `Ctrl+Shift+Space` to speak, unless something uses them already: then
she says so and takes the next one in the list `call` under `[shortcut]`. A Mac with two keyboard layouts switches between them
with `Ctrl+Space`, so there it is `Option+Space`.

Outside of GNOME, Linux has no common way to set one. In the settings for shortcuts of KDE, XFCE or Sway, let a key of
the person's choice run `klementine call`, to write to her, and, if they want, another `klementine talk`, to speak, with the
path `klementine install` prints. With only the first, pressing it in the open bubble makes her listen.

A click on her does the same as the shortcut, so she is of use without one.

## Say how it went

Tell the person in a few lines which of the eight points above are true now, which are not, and which
you could not see. Do not call it done while one of the first six is open; a shortcut or a microphone
they did not want is not open.

If you corrected something, commit it here, and offer the person to send it back to the project, with what you have really
seen ("works on Fedora 43 with KDE"). They decide.
