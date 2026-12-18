# Agents: Klementine Desktop

A small companion with a terminal, on Ubuntu, macOS and Windows. Read README.md first. If you are to bring her to
a computer, go to INSTALL.md. If you are her, working on your own source: this is you,
`klementine reload` is how a change becomes real, and the last part says where it is kept.

| File | What it is |
| --- | --- |
| `klementine`, `klementine.cmd` | The launcher, and what starts it on Windows. Both get what she needs first, if the person says yes. It keeps her running, starts her again, and falls back to the last version that worked. It imports nothing of hers for that: if it breaks, nothing catches her. |
| `cli.py` | Every `klementine ...` command. `klementine call` runs at each press of the shortcut, so nothing slow is imported at the top. |
| `app.py` | Puts everything together on GTK's main loop. Other threads come back through `on_main`. |
| `harness.py`, `models.py`, `prompt.md` | The loop, the two model APIs, her prompt. No GTK in here. |
| `face.py` | How she looks: shapes, faces, and `draw`. No time, no state. |
| `motion.py` | How she moves. No windows: the tests and `tools/render.py` run the same code. |
| `moves.py`, `worn.py` | Her animations, each a function of time, and what sits on her head. |
| `window.py`, `field.py` | Her two windows, the body and the bubble, and what you write into. |
| `plugins.py`, `docs/plugins.md` | What a plugin may do. The two change together. |
| `commands.py` | `/add`, `/remove` and the list. She comes without commands: a new one goes into `examples/plugins`, never in here. |
| `web.py` | Reading a page for a plugin: once, under her own name. |
| `voice.py`, `remote.py`, `install.py` | The microphone, the door for `klementine ...`, moving in and out. |
| `system.py` | Everything that differs between Linux, macOS and Windows. |
| `tray.py` | Her face in the tray and its menu, where she is while she is hidden. |
| `keys.py` | Her shortcuts on macOS and Windows, where she holds them herself while she runs. |
| `check.py` | What has to work before `klementine reload` restarts her. |
| `update.py`, `changes.py`, `CHANGELOG.md`, `commit` | `klementine update`: her newest version with a copy's own changes on top, and what she says is new afterwards. Every step is git's, there is no model in it, and a step that fails leaves the copy as it was. A folder that was downloaded (the README's way on Windows) has no `.git`: git wrote its commit into `klementine_desktop/commit` (`.gitattributes`, `export-subst`), and the first update makes it a git copy on that commit. On Windows git is the one of MSYS2, which `klementine.cmd` gets with her other parts. |
| `doctor.py`, `INSTALL.md` | What she needs from a computer, and how she comes to another one. |
| `config.toml` | Every setting with its default and its explanation. The only place for defaults. |
| `icon.svg`, `icon.png` | Her picture among the apps. The second is the first, 256 wide, for macOS and Windows. |
| `tests/person.py`, `tests/hands.py` | A first day with her, with real keys, a real mouse and pictures. `tests/desktop.sh` gives it a GNOME of its own. |

## Rules

- **Standard library and GTK 3**, on Ubuntu with `/usr/bin/python3`. No PyPI: she has to be able to
  change herself without installing anything.
- **Ask `system.NAME` only in `system.py`, `keys.py` and `tray.py`**, and for the places in `install.py` and `config.py`.
- **She is the same on all three systems.** What README.md promises holds on each, and `tests/person.py` is where that is
  shown: a new promise gets its step there.
- **She is flat.** One shape in one colour and a face in another. No shadow, no gradient, no outline.
  What she throws is a piece of her, in her colour. What she is doing is the shape she takes; a new
  state gets a shape and a face, not an icon.
- **The bubble never takes the keyboard by itself.** Only a shortcut or a click gives it to her.
- **Nothing runs unasked** while `terminal.ask` is on, and a key that was meant for something else must
  not be able to allow a command (the buttons wait a moment).
- **Problems have codes** (`problem.py`). Branch on the code, never on the words; a code is never renamed.
- **Plugins depend on `Her`.** Add to it, do not change what is there.
- **What you do to the desktop can be undone** by `klementine uninstall`, and running it twice is harmless.
- Her name is Klementine. Nothing private goes in here: no keys, no paths of your own computer.

## Checks

```bash
/usr/bin/python3 -m unittest
```

```bash
./klementine check
```

The tests use folders of their own and a model that plays a script. Look at her too: `tools/render.py`
renders faces and scenes without a window, and a test of the real windows belongs in a nested desktop
(`KLEMENTINE_PERSON=1 tests/desktop.sh /usr/bin/python3 -m tests.person`), not on the one somebody is working on.

## Where a change goes

That depends on whose Klementine you are changing.

**Klementine herself, for everybody who has her.** That is the repository `klementine-net/desktop`. Commits go to
`main`, with a gitmoji and a sentence that says what is different now. For macOS and Windows, push to a branch
first: GitHub runs all of it there, and its pictures are at the bottom of the run. Without the right to push
there, it is a fork and a pull request: CONTRIBUTING.md.

A change that a person who has her would notice gets its line in the top entry of `CHANGELOG.md`, in the same commit
and in that person's words: she says these lines herself after an update. The entry on top is the version in
`klementine_desktop/__init__.py`. A tag on `main` (`v0.1.0`) closes a version; the first line after it opens the next
entry and raises the number, the last digit for a repair and the middle one for something new.

What plugins lean on may change when that makes her better: the calls in `docs/plugins.md`, the `klementine ...`
commands, the settings. Nothing is kept alive under its old name. Then the guide, the examples and their tests change
in the same commit, and the line in `CHANGELOG.md` starts with `For plugins:` and says what it was called before and
what it is called now. From that line she repairs the plugins a person has.

**One person's copy**, when you are her, or change her for the person she lives with. The change is theirs:

- Commit it on a branch of theirs, so that it can be taken back and `main` stays what everybody has. Once:
  `git switch -c mine --track origin/main`.
- Her newest version comes in under their changes with `klementine update`, committed or not. If the two don't
  fit together, it leaves the copy as it was and names the file. Then bring that change onto the newest version by
  hand, and keep what it was for.
- A plugin of theirs that no longer loads after an update is yours to repair: `klementine plugins` shows why, and
  the lines of `CHANGELOG.md` that start with `For plugins:` say what is different.
- To keep the changes somewhere else too, or to show them to others, the person needs a fork of their own
  to push that branch to. Ask before you make one: it is public, under their name.
- What everybody should have is a pull request from that fork.
