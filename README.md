# Klementine Desktop

**She'll figure it out.**

Klementine is a small orange shape with a face that hops around on your screen. Call her, type or say what you want, and
she does it, because she has a terminal. What she can't do yet, she writes herself: a reminder, a dance, a hat.

Free and open source. Runs on Ubuntu, Windows and macOS.
She has no account and shares nothing with the Klementine app on a phone.

![Somebody asks what they spent on train tickets this year, and for one PDF of them. She says what she wants to do, waits for a yes, and answers: 455.90 euros for six tickets. One was there twice, one was cancelled and refunded. Asked to open it, she does.](docs/tickets.gif)

*A real run on a test desktop. The files are made up, the run isn't: nobody told her that one ticket was there twice and
another refunded. Only the waiting is shortened.* [Three more](docs/examples.md#what-she-did-when-asked)

> [!WARNING]
> Early development. On Windows and macOS she has only run on test computers. On Ubuntu one person has used her with a key
> of their own, for a first evening. A real microphone and everyday use are untried. The runs you see here were decided by a
> Claude model that answered her through files instead of over the network. She runs commands on your computer with your
> rights. By default she tells you what each one does, and waits.

## Start

She lives in her folder, so put it where it can stay.

**Ubuntu** 24.04 and **macOS** (with [Homebrew](https://brew.sh)):

```bash
git clone https://github.com/klementine-net/desktop.git klementine-desktop
cd klementine-desktop
./klementine
```

**Windows**: [download her folder](https://github.com/klementine-net/desktop/archive/refs/heads/main.zip), unpack it, and
double-click `klementine.cmd` in it.

Ubuntu has everything she needs. On a Mac and on Windows she first asks whether she may get it: Python, the window
toolkit GTK and SoX for the microphone, from Homebrew or from [MSYS2](https://www.msys2.org). That takes a few minutes, once.
On a Mac with an Intel chip Homebrew builds most of it on the spot, which takes far longer, and nobody has seen her run there.

She pops up and asks whether she may move in. If you let her, she starts with your desktop, appears
among your apps, and `Ctrl+Space` calls her from anywhere. `klementine uninstall` takes all of that back.

Then she needs a key to think with. "Open settings" takes you to the file: put your key into
`api_key` under `[model]` and save. She notices.

And she asks where you keep your things. Tell her, or let her look around: at the names of your folders and
files, not into them. What she learns goes into her notes, `~/.config/klementine-desktop/notes.md`, which she has
at hand in every conversation. To do it again, say "Look around again".

For her newest version, `git pull` in her folder and `klementine reload`.

## With her

- **`Ctrl+Space` to write**: her bubble opens, and you type right into it. Again closes it.
- **`Ctrl+Shift+Space` to speak**: it opens and she listens. What you say appears in the bubble at every
  pause, between what you typed. Again, and she stops listening. The microphone button does the same.
- **`Enter`** sends it, `Shift+Enter` begins a new line. `Escape` closes the bubble, and the keyboard goes
  back to where you were; what you wrote is still there the next time.
- **The two signs on her bubble**: `×` closes it, also while she works, and what she does goes on. `⋯` opens her
  menu, with *Quit* in it, which ends her and what she is doing. Under it stands what brings her back.
- **A click** on her opens and closes the bubble, a **right-click** opens the same menu. Drag her anywhere.
  Stroke her with the pointer and see.
- **Hide**, in the same menu, takes her off the screen. Her face stays in the tray, with *Show* behind it, and the
  shortcut brings her back too. Windows keeps new faces behind the `^` in the taskbar until you drag them out. Reminders and whatever she is doing go on: she comes out to tell you, and goes back when
  you close her bubble. With `disappear_after = 10` under `[behaviour]` she hides by herself after ten minutes of sleep.
- **Before a command** she says in plain words what it does. *Yes* allows this one, *Yes to all* the rest of
  this request, *No* tells her to find another way. "Show the command" opens the command itself. If you always
  want to see it, set `show = "command"` under `[terminal]`.
- **From a terminal**: `klementine say "Dinner!"`, `klementine move dance`, `klementine -p "which
  process uses port 3000"`. `klementine --help` has the rest.

VS Code and JetBrains use both, Emacs the first, and they stop seeing them once they are hers. Any other keys go into
`[shortcut]`, for example `call = "<Super>k"`. She tells you if your desktop uses them already. A Mac with two keyboard
layouts switches between them with `Ctrl+Space`: there she takes `Option+Space`.

## Commands are yours to add

Ask her for things in your own words: "What did I work on this week?" What you ask for often can become a
command. She comes without any. Type this into her bubble:

```
/add standup Sum up what I committed since yesterday, in three sentences.
```

From now on `/standup` does it. `/add standup` with other words changes it, `/remove standup` takes it away, and
`/` alone shows what you have.

Some examples come along, to add or to learn from. `/add` lists them all:

- `/add weather`, and `/weather Lisbon` tells you the next seven days. When it rains at home, she takes an umbrella.
- `/add wiki`, and `/wiki` gives you Wikipedia's article of the day in a few sentences.
- `/add watch`, and `/watch example.org/tickets sold out` tells you when that is no longer true.

These three need no key and cost nothing. [More about the examples](docs/examples.md). A command can also do
things a sentence can't, with a little Python: [docs/plugins.md](docs/plugins.md), or let her write it.

## Settings

Everything is in one file, `~/.config/klementine-desktop/config.toml`, and every setting is explained in
it. Save it and the change is there: her size and colours, the model, the shortcut, how often she
wanders, when she sleeps.

**Any model.** `provider = "anthropic"` speaks to Claude. `provider = "openai"` speaks to every server
with OpenAI's chat completions, so also OpenRouter, Mistral, Groq, or Ollama on your own computer:

```toml
[model]
provider = "openai"
name = "qwen3:14b"
api_base = "http://localhost:11434/v1"
```

**Her bubble** has its two buttons, for talking and for sending, under your text. `buttons` under
`[window]` puts them on its edge, or leaves them out: then you click on her to talk. With `send = "pause"` under
`[voice]`, what you said goes off by itself when you stop talking.

**Your voice** becomes text on the server you name in `[voice]`, or with a program on your own computer
(`engine = "command"`, for example whisper.cpp). Anthropic has no service for it, so with Claude alone
you need a second key to talk to her.

## If something is wrong, or your system is another one

`klementine doctor` tries out on your computer what she needs from it, and says what is missing. The agent you already use
can do the rest. Open her folder with it and say:

> Read INSTALL.md and bring Klementine to this computer.

[INSTALL.md](INSTALL.md) tells it what she needs, also on another Linux, what has to be true at the end, what it has to ask
you first, and where to put something right.

## How she works

![Her faces: one orange shape that becomes a triangle to think, a square to work, a heart when you pet her](docs/faces.png)

What she is doing is the shape she takes: a triangle thinks, a square works, a heart was petted. She has one tool: `bash`. The idea is from Microsoft's
[Freehand](https://github.com/microsoft/FreeHand) ([paper](https://arxiv.org/abs/2612.02442)): instead
of many tools and rules, the model gets a shell, its own transcript as a file it may edit, and a meter
that shows the length, the time and the cost. The loop is [`harness.py`](klementine_desktop/harness.py),
about 330 lines. What is added for a desktop is that a person may be asked first.

She changes herself in two ways:

![Asked for a party hat, she writes one, and after that a dance.](docs/klementine.gif)

*Drawn with her own code, the hat and the dance included; what she is asked here is staged.*

- **Plugins.** One Python file each, live when saved: a reminder, a command, a hat, a new shape, a dance.
  [docs/plugins.md](docs/plugins.md) is the whole interface, for you and for her.
- **Her own source.** It is a git repository she may edit. `klementine reload` checks the change and
  restarts her into it. If she does not come up, the launcher starts the last version that did, and
  she tells you.

It is plain Python with GTK 3 and nothing to install from PyPI, so that she can read and change all of
it. On Linux she is an X11 window (through XWayland), because GNOME lets no Wayland window place itself
or stay in front; on a scaled screen she can look a little soft. What other systems want differently
is in one file, [`system.py`](klementine_desktop/system.py).

## What to know before you let her

- Nothing holds her commands back: no sandbox, your rights. That is what makes her useful, and why
  `terminal.ask` is on. Turn it off only if you would give the same terminal to a stranger who is
  mostly right.
- What a command prints goes to the model you chose. Environment variables that look like secrets are
  kept from her commands (`terminal.hide`); files are not.
- A page or a file she reads can contain instructions meant for her. And what she says about a command is her
  word for it; what runs is the command. If something seems odd, open it.
- Conversations stay on your computer, in `~/.local/share/klementine-desktop`. There is no telemetry.

## What she is not

- **Not a chat window.** [Clippy](https://github.com/felixrieseberg/clippy), a homage to the old one, lets you
  chat with models that run on your own computer. She does things on it.
- **Not a server for your messengers.** [OpenClaw](https://github.com/openclaw/openclaw) is an assistant you
  write to from WhatsApp, Telegram and many more, with a large set of tools. She is where you are working, has one
  tool, and is small enough to know and change all of herself. By default she asks before every command, in plain words.
- **Not dictation.** [Whisper](https://github.com/openai/whisper) and the apps built on such models turn your
  voice into text. For her that is only the beginning: it is how she hears you.

## Roadmap

What comes next, roughly in this order:

1. **Everyday use.** With a key and a microphone, for weeks and not for a demo.
2. **Web search.** She can read a page whose address she knows. She should find it herself, with a search service
   of your choice.
3. **Using a browser.** Many sites are made by scripts, and she sees little or nothing of them. With a browser of her own
   she can look up a train on [bahn.de](https://www.bahn.de): pick the day, compare the connections, show you the
   best one. She stops before anything is bought or sent: that part is yours.
4. **A safe mode.** Folders she stays in, things she never does, and commands that run closed off from the rest.
5. **A simpler way in.** One file to download and open on Windows and macOS, with everything she needs inside.

Missing something? [Say so](https://github.com/klementine-net/desktop/issues).

## Contributing

The most useful thing right now is to try her and [say what broke](https://github.com/klementine-net/desktop/issues), above
all on a Mac or on Windows, where only test computers have run her. Found a way to make her do what she should not? See [SECURITY.md](SECURITY.md).

`/usr/bin/python3 -m unittest` runs the tests; they need no key and open no window. For every change GitHub also uses her
like a person does, on all three systems, with real keys and [pictures of it](https://github.com/klementine-net/desktop/actions/workflows/check.yml).
[AGENTS.md](AGENTS.md) says how the code is organised. The idea of a character on the desktop you can talk to is an old one;
[Felix Rieseberg's Clippy](https://github.com/felixrieseberg/clippy) is a lovely homage to it and where this began.

This project is built openly with AI: Claude writes most of the code, a person decides and reviews.

MIT, see [LICENSE](LICENSE).
