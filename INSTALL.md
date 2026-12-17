# Bringing Klementine to a computer

This page is for an agent (Claude Code, Codex, whichever you use) that is asked to bring her to a
computer. If you are a person: open this folder with your agent and say

> Read INSTALL.md and bring Klementine to this computer.

On Ubuntu 24.04 you need no agent: `./klementine`, and she asks the rest herself.

## How far she is

| | Linux with GNOME | macOS | Windows |
| --- | --- | --- | --- |
| Her body, the moves, the bubble | tested | doctor only | doctor only |
| Commands, Stop | tested | doctor only | doctor only |
| Plugins, her own source | tested | never run | never run |
| `klementine ...` from a terminal | tested | doctor only | doctor only |
| Listening | tested with a generated voice | never run | never run |
| Starts with the desktop | tested | never run | never run |
| Sets her own shortcut | tested | not there: by hand, see below | not there: by hand, see below |
| An entry among the apps | tested | not there | not there |

"Doctor only" means: GitHub's computers run `klementine doctor` there for every new version, and nobody has
seen her. What it found last is in the step of that name in the newest
[check](https://github.com/klementine-net/desktop/actions/workflows/check.yml).

"Never run" means: the code is there, written from GTK's source and the manuals of the two systems. It
was rehearsed on Linux, with stand-ins for what belongs to macOS and Windows, so it has no slips of the
pen; but nobody has started it on a real one. **You may be the first.** Expect to put something right,
and say what you found.

## What has to be true at the end

This is what she is, on any system. The doctor's codes are in brackets.

1. She stands on the desktop as one flat shape. Around her there is nothing but the desktop: no box,
   no border, no shadow, and a click beside her reaches what is behind her. [`display`, `seen`]
2. She stays in front of other windows, and stands and hops where she wants to. [`place`, `frames`]
3. She never takes the keyboard by herself. When the person calls her, they can type at once; Escape
   gives the keyboard back to where they were. [`modest`, `keyboard`, `seen`]
4. If the person wants one, a shortcut of their choice calls her from anywhere.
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
- letting her start with the desktop (`klementine install`),
- giving her a shortcut, and which,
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

Then find the Python that got the bindings. Apple's own is too old:

```bash
for p in "$(brew --prefix)"/bin/python3.*; do "$p" -c "import gi, tomllib" 2>/dev/null && echo "$p"; done
```

If that prints nothing, Homebrew builds the bindings for another version by now: `brew info pygobject3`
names the Pythons it was built with. Install one of those and look again.

**Windows**, with [MSYS2](https://www.msys2.org), in its **UCRT64** terminal (not the MSYS one: its
Python cannot open windows)

```bash
pacman -S mingw-w64-ucrt-x86_64-gtk3 mingw-w64-ucrt-x86_64-python-gobject mingw-w64-ucrt-x86_64-python-cairo mingw-w64-ucrt-x86_64-sox
```

**Another Linux or BSD**: the same parts under their local names, an X server or XWayland, and a
compositor, without which she stands in a box. Her shortcut she can only set in GNOME.

## Try her

`python3` is the one you just found. On Ubuntu leave it out.

```bash
python3 klementine check
```

```bash
python3 klementine doctor
```

The doctor prints a line for each thing: `ok`, `failed`, or `look`, a question only somebody who sees
the screen can answer. It shows her for a few seconds and takes the keyboard for one. It uses folders
of its own and leaves nothing behind.

Then start her (`python3 klementine`) and go through the `look` lines, with a screenshot or with the
person. They know best whether she looks right.

The unit tests (`python3 -m unittest`) are written for Linux. Elsewhere one that fails tells you
something, but not that she is broken.

## When something fails

Everything that differs between systems is in [`system.py`](klementine_desktop/system.py), plus the
places in [`install.py`](klementine_desktop/install.py) and the two doors in
[`remote.py`](klementine_desktop/remote.py). Put it right there, not where you noticed it, and keep
what Linux does as it is. [AGENTS.md](AGENTS.md) has the rules of the house.

What GTK 3.24's source says, so that you need not look it up:

| Code | macOS | Windows |
| --- | --- | --- |
| `seen`: a shadow, or she vanishes when another app is in front | The kind of window decides both. `TOOLBAR` has neither; `UTILITY`, `DOCK` and `NORMAL` have a shadow, `UTILITY` also hides (`kind_of_window`). Only counts before the window is first shown. | `UTILITY` keeps her off the taskbar. |
| `seen`: clicks beside her | GTK's input shape does nothing here. It depends on macOS letting clicks through fully transparent pixels. | GTK answers "nobody is here" outside her shape. |
| `seen`: in front | Only one level above normal windows. | Set as topmost when shown. |
| `display` | Every window can be transparent. | Only windows without decoration, which hers are, and not with `GDK_WIN32_LAYERED=0`. |
| `keyboard` | GTK makes the window the key window but does not bring the *app* to the front, so nobody could type in the field. She activates the app first (`_become_the_active_app`); macOS may still refuse that to an app the person has not used. | Windows may refuse the foreground to a program that was not used last (`take_keyboard`). |
| `modest` | GTK refuses the keyboard for her body. | The same, also when she is clicked. |
| `stop` | As on Linux. | A job keeps everything a command starts (`keep_together`). `taskkill /T` alone follows parents and misses what bash has started. |
| `shell` | Apple's bash 3.2, with Homebrew added to the `PATH`. | The bash of the MSYS2 her Python lives in, never WSL's (`bash`). `klementine: command not found` means the `PATH` did not arrive (`around_bash`). |
| `ears` | Perfect silence means the permission is missing: System Settings, Privacy & Security, Microphone, for the program that started her. | Windows' default input. |

On macOS she also has an icon in the Dock, and stays on the Space she was started on.

Stay with Python's standard library and GTK where you can: she has to be able to change herself
without installing anything.

## Moving in

With the person's yes:

```bash
python3 klementine install
```

It prints what it did. On macOS that is a LaunchAgent and `~/.local/bin/klementine`, on Windows a file
in the Startup folder. `klementine uninstall` takes it back. Where `klementine` is not found, the
folder it lies in is missing from the `PATH`; on Windows that is `~/.local/share/klementine-desktop/bin`.

**The shortcuts.** In GNOME she sets them. Elsewhere one has to run `klementine call`, to write to her, and, if
the person wants a second one, another `klementine talk`, to speak. With only the first, pressing it in the open
bubble makes her listen.

- *macOS:* in the Shortcuts app, a new shortcut with "Run Shell Script" and
  `~/.local/bin/klementine call`, then "Add Keyboard Shortcut" in its details. Not `Ctrl+Space`: macOS
  switches keyboard layouts with it. `Ctrl+Option+Space` does that too.
- *Windows:* a link in the start menu can carry one, with `Ctrl+Alt` and a letter. In PowerShell:

  ```powershell
  $link = (New-Object -ComObject WScript.Shell).CreateShortcut("$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Klementine.lnk")
  $link.TargetPath = "$env:USERPROFILE\.local\share\klementine-desktop\bin\klementine.cmd"
  $link.Arguments = "call"; $link.WindowStyle = 7; $link.Hotkey = "CTRL+ALT+K"; $link.Save()
  ```

  `klementine uninstall` does not know about this link: remove it yourself.
- *KDE, XFCE, Sway …:* in the settings for shortcuts, with the path `klementine install` prints.

A click on her does the same as the shortcut, so she is of use without one.

## Say how it went

Tell the person in a few lines which of the eight points above are true now, which are not, and which
you could not see. Do not call it done while one of the first six is open; a shortcut or a microphone
they did not want is not open.

If you corrected something, commit it here, change the table at the top to what you have really seen
("works on macOS 15.5"), and offer the person to send it back to the project. They decide.
