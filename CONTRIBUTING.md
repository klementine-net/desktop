# Contributing

Klementine Desktop is small on purpose: plain Python with GTK 3 and nothing from PyPI, so that you and she can
read all of her. There are three ways to help.

## Say what broke, or what is missing

[Open an issue](https://github.com/klementine-net/desktop/issues/new/choose). `klementine doctor` prints what she
finds on your computer; put that in. A way to make her do what she should not is reported privately instead:
[SECURITY.md](SECURITY.md).

## Share a plugin

A new command, reminder, hat or animation is a plugin: one file, and [docs/plugins.md](docs/plugins.md) is the
whole interface. One that others should have goes into [`examples/plugins`](examples/plugins): `/add` then
offers it to everybody. Its first line says what it does, and the tests load every file in that folder.

## Change her

1. Fork the repository and make a branch.
2. Read [AGENTS.md](AGENTS.md): which file does what, and the rules every change keeps.
3. Run the unit tests and her own check, with the Python she runs in:

   | | The unit tests | Her check |
   | --- | --- | --- |
   | Ubuntu | `/usr/bin/python3 -m unittest` | `./klementine check` |
   | macOS | `"$(brew --prefix)"/bin/python3.14 -m unittest` | `./klementine check` |
   | Windows | `C:\msys64\ucrt64\bin\python.exe -m unittest` | `.\klementine.cmd check` |

4. Open a pull request against `main`. GitHub then uses her like a person does, on Ubuntu, macOS and Windows,
   and puts pictures of it at the bottom of the run.

What a change comes with:

- **Its test.** What README.md newly promises gets its step in `tests/person.py`, the first day with her.
- **A picture**, when she looks or moves differently: `tools/render.py` paints her without a window.
- **Its line in `CHANGELOG.md`**, when a person who has her would notice it. She says these lines herself after an
  update, so write them for that person. AGENTS.md has the rules, also for a change to what plugins call.
- **Commits** with a gitmoji and a sentence that says what is different now.
- **No new dependency.** She has to be able to change herself without installing anything.

`tests/person.py` takes the keyboard and the mouse. Run it in a desktop of its own, as AGENTS.md shows, and
never on the one you are working on.

Her code is under the [MIT licence](LICENSE), and so is what you contribute.
