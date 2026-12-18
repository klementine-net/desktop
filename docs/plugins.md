# Plugins

A plugin is one file in `~/.config/klementine-desktop/plugins/`. That is the same folder on Ubuntu, macOS
and Windows: `~` is your home folder, on Windows `C:\Users\you`. The file is live as soon as it is
saved: no restart, no registration. Saving it again replaces it, deleting it removes everything it
added. If it breaks, she goes on without it and `klementine plugins` shows the traceback.

The smallest one needs no Python. A file `standup.md` in that folder is the command `/standup`: its text is
what she is asked, followed by what you type behind it. `/add standup Sum up what I committed since yesterday.`
writes such a file. Everything else is Python:

```python
"""Says hello when you call her."""           # the first line is its description


def setup(her):
    her.on("called", lambda: her.face("wink"))
    her.command("hello", lambda text: f"Hello {text}!")
```

`setup(her)` runs once when the file loads. Everything in `her` works on the main thread, so nothing
in a plugin may take long: use `her.background` for a page or a slow command. In your bubble or in a
terminal, `klementine /hello you` runs the same command; she does that too, when its `help` tells her about it.

## What a plugin can add

| Call | What it does |
| --- | --- |
| `her.command(name, function, help="")` | `/name some text` in her bubble calls `function("some text")`. What it returns she says: a text, or `her.background(...)`, and then she waits for that. `help` goes into her prompt: `"[PLACE]: the weather of the next seven days"`. |
| `her.menu(label, function)` | An entry in her menu (`⋯` on her bubble, or a right-click on her). |
| `her.on(event, function)` | Calls the function when something happens, see below. |
| `her.every(seconds, function)` | Again and again. |
| `her.after(seconds, function)` | Once, later. |
| `her.at("HH:MM", function)` | Every day at that time, if the computer is awake within ten minutes of it. While you two are busy it waits. |
| `her.know(text)` | A line for her prompt, from the next conversation on: how she learns about the plugin. |
| `her.add_move(name, function, seconds=1.5, idle=False)` | A new animation, or another version of an old one. `idle`: she does it by herself now and then. |
| `her.wear(function, width, height, tilt=0, reach=0)` | Puts something on her head. Returns a function that takes it off again. |
| `her.draw(function, where="over")` | Paints on her in every frame, `"over"` or `"behind"`. |
| `her.add_face(name, shape="circle", **channels)` | A new face, or another version of an old one. |
| `her.add_shape(name, *parts, soft=0, eyes=-25)` | A new shape for her faces. |

| Event | When | The function gets |
| --- | --- | --- |
| `called` | the shortcut or a click | nothing |
| `asked` | a request starts | the text |
| `ran` | one of her commands ended | the command, its exit code (`None` if it was stopped) |
| `answered` | a request is done | her answer |
| `petted` | you stroked her | nothing |
| `slept`, `woke` | she fell asleep, she woke up | nothing |

## What a plugin can make her do

| Call | What it does |
| --- | --- |
| `her.say(text, face="", stays=None)` | A note in her bubble. It waits while you two are busy, and stays as long as it takes to read, or `stays` seconds; with 0 until you close it. |
| `her.ask(text)` | Gives her a request, as if you had typed it. It costs what a request costs. `her.ask("/weather")` runs a command and costs nothing. |
| `her.face(name, seconds=2.5)` | Makes a face for a while. |
| `her.move(name)` | Does one of her moves, or one of yours. |
| `her.hop(x=None)`, `her.roll(x=None)` | Goes somewhere near, or to this pixel of the screen's width. |
| `her.bounce(times=1)` | Hops on the spot, lower every time. |
| `her.burst(kind="spark", count=6)` | Lets some `spark`, `heart`, `note` or `drop` fly. |
| `her.background(function, then=None)` | Runs something slow, then gives its result to `then` on the main thread. |
| `her.fetch(address)` | The text at a web address, only inside `her.background`. She reads it once, under her own name. |

And what it can look at: `her.settings` is its table `[plugin.<file name>]` in `config.toml` (a change
there loads all plugins again), `her.folder` a folder of its own for what it wants to keep,
`her.time` the seconds she has been up, `her.outline` her shape right now.

## Something from the web

`her.fetch` waits for the network, so it belongs into `her.background`. When a command returns that, you
see her looking it up, *Stop* works, and what comes out is her answer. If the page can't be read, she says
why, and your function needs no words for it.

```python
"""/joke: one from icanhazdadjoke.com."""

import json


def setup(her):
    def joke():
        page = her.fetch("https://icanhazdadjoke.com/slack")
        return json.loads(page)["attachments"][0]["text"]

    her.command("joke", lambda text: her.background(joke), "a short joke")
```

`her.at("08:00", lambda: her.ask("/joke"))` in `setup` would make it one every morning. To tell one problem
from another, catch `Problem` from `klementine_desktop.problem` and look at its `code`: `web_missing`,
`web_refused`, `web_unreachable`, `web_failed`, `web_address`.

**What you fetch was written by somebody else.** Show it, or let her read it through a command as `/news`
does, but don't put it into `her.ask`: there it would count as your words.

## Animations

A move is a function of time. She calls it in every frame with `me`, which is her body at this
moment, and `t`, which runs from 0 to just under 1 while `seconds` pass. Set what should move:

```python
"""/flip: a somersault."""

from klementine_desktop.moves import ease


def setup(her):
    def flip(me, t):
        me.hop((t - 0.2) / 0.6, 110)  # she gathers herself, jumps, lands and comes to rest
        me.spin = 360 * ease(t, 0.3, 0.7)
        me.face = "laughing"
        if me.passes(0.8):
            me.burst("spark", 5)

    her.add_move("flip", flip, seconds=1.1)
    her.command("flip", lambda text: her.move("flip"))
```

| Set | At rest | What it is |
| --- | --- | --- |
| `me.x`, `me.lift` | 0 | To the side (up to 140) and off the ground (up to 200). She is 236 wide. |
| `me.lean` | 0 | Degrees, around her feet. |
| `me.spin` | 0 | Degrees, all of her around her middle. On the ground she rolls over her corners. |
| `me.turn` | 0 | Degrees, only her outline: the face stays upright. |
| `me.squash` | 1 | How tall she is, 0.5 to 1.6. Her width makes up for it. |
| `me.size` | 1 | All of her, 0.2 to 1.4. |
| `me.face`, `me.shape` | | A face or a shape by name. She changes into it softly. |
| `me.look_x`, `me.mouth_open` ... | | Any channel of a face, see `REST` in `klementine_desktop/face.py`. |

What you don't set goes on as usual, and at the end she finds back by herself. `me.passes(0.5)` is
true in the one frame in which `t` gets there, for what should happen once; `me.burst(kind, count)`
throws something. `me.hop(t, height)` is one whole hop, lift and squash: at 0 and at 1 she is on the ground
at her flattest, so `me.hop(t * 4 % 1, 30)` is four of them in a row; before 0 she gathers herself, after 1
she comes to rest. Three shapes of time are ready to import from `klementine_desktop.moves`:
`ease(t, start, end)` goes softly from 0 to 1, `arc(t, start, end)` goes up and comes down again, and
`wave(t, times)` swings to both sides and ends softly.

What makes it look alive: she gathers herself before she jumps, squashes when she lands, and no
movement starts or stops at once. Her own moves in `klementine_desktop/moves.py` are short and good to
copy from. Give yours one of their names and it takes that place: `cheer` is for finished work,
`heartbeat` for being petted, `droop` for trouble, `stretch` for waking up, `yawn` for falling asleep.

**See it before you show it.** This paints a move as twelve pictures, with your plugins loaded:

```bash
tools/render.py move flip /tmp/flip.png ~/.config/klementine-desktop/plugins/flip.py
```

`klementine look /tmp/flip.png` shows them to her, and `klementine move flip` does it on the desktop.

## Something on her head

`her.wear(function, width, height)` calls `function(ctx)` to paint it standing on (0, 0): `width` wide,
`height` high, so up is negative. Where that is on her head, she finds out herself, for every shape.
It flies up a little when she comes down, and wobbles when she moves. With `tilt` it sits askew. Let its
lower edge bend down past 0, around her head, and it looks worn rather than put there. If it sticks out
further than its `width`, like an umbrella, say how far with `reach`, and she rolls over it, not through it.

```python
"""A flower."""

import math


def setup(her):
    def flower(ctx):
        ctx.set_line_width(7)
        ctx.set_source_rgb(0.2, 0.6, 0.35)
        ctx.move_to(0, 6)
        ctx.curve_to(0, -20, 8, -30, 4, -48)
        ctx.stroke()
        ctx.set_source_rgb(1, 0.6, 0.75)
        for i in range(5):
            angle = i * math.tau / 5
            ctx.arc(4 + 15 * math.cos(angle), -58 + 15 * math.sin(angle), 12, 0, math.tau)
            ctx.fill()

    her.wear(flower, width=30, height=86, tilt=8)
```

## Drawing on her

`her.draw(function)` calls `function(ctx)` with a [cairo](https://pycairo.readthedocs.io) context in
her own coordinates: a box of 400 by 400, she stands on y = 320 around x = 200. What you paint hops,
leans and squashes with her. Her shape changes, so ask for it: the top of her is at
`320 - her.outline.bottom + her.outline.top`, the middle at `320 - her.outline.bottom`.

```python
"""Round glasses."""


def setup(her):
    def glasses(ctx):
        eyes = 320 - her.outline.bottom + her.outline.eyes
        ctx.set_line_width(6)
        for x in (160, 240):
            ctx.new_sub_path()
            ctx.arc(x, eyes, 34, 0, 6.2832)
        ctx.move_to(194, eyes)
        ctx.line_to(206, eyes)
        ctx.stroke()

    her.draw(glasses)
```

## Faces and shapes

A face is a shape and some channels. Her own are in `FACES` in `klementine_desktop/face.py`; the
channels, with what each one does, are in `REST` above them. A face names only what differs from rest.
Use the name of one of her own (`happy`, `thinking`, `busy`, `asleep` ...) to change how she looks
when she does that.

A shape is built from discs `(x, y, radius)`: each part is what a rubber band around its discs
encloses, and the shape is all parts together. Its size does not matter, every shape gets the same
area. `soft` rounds the dents between parts, `eyes` moves the eyes up (negative) or down.

```python
"""A cat, when she is curious."""


def setup(her):
    head = [(0, 0, 100)]
    her.add_shape("cat", head, [(0, 0, 60), (-74, -86, 14)], [(0, 0, 60), (74, -86, 14)], soft=2)
    her.add_face("curious", shape="cat", brow=1, smile=0.5, tilt=9)
```

## Examples

In [`examples/plugins`](../examples/plugins): the weather, Wikipedia, dates, the news, a page she keeps an eye
on ([what they do](examples.md)), and a party hat, disco, answers read aloud, a reminder to drink.
Copy one into the folder to try it. Or ask her: "remind me to stretch every hour" is a plugin she can
write herself.

## After an update

`klementine update` gets her newest version. What you wrote or changed in your plugin folder stays as it is. What a
plugin calls may be different afterwards: she is free to get better, and nothing is kept alive under an old name.
[`CHANGELOG.md`](../CHANGELOG.md) names every such change in a line that starts with *For plugins*. After the
restart she tells you which plugin no longer loads and offers to repair it, from that line. An example you added
and never changed becomes its newer version. One you changed stays, and she says when there is a newer one.

A plugin runs with your rights and nothing holds it back, like any program you start. Read one you
got from somebody else before you save it there.
