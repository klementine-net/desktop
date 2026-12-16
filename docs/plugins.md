# Plugins

A plugin is one Python file in `~/.config/klementine-buddy/plugins/`. It is live as soon as it is
saved: no restart, no registration. Saving it again replaces it, deleting it removes everything it
added. If it breaks, she goes on without it and `klementine plugins` shows the traceback.

```python
"""Says hello when you call her."""           # the first line is its description


def setup(her):
    her.on("called", lambda: her.face("wink"))
    her.command("hello", lambda text: f"Hello {text}!")
```

`setup(her)` runs once when the file loads. Everything in `her` works on the main thread, so nothing
in a plugin may take long: use `her.background` for a download or a slow command.

## What a plugin can add

| Call | What it does |
| --- | --- |
| `her.command(name, function, help="")` | `/name some text` in her field calls `function("some text")`. What it returns she says. |
| `her.menu(label, function)` | An entry in her menu (right-click). |
| `her.on(event, function)` | Calls the function when something happens, see below. |
| `her.every(seconds, function)` | Again and again. |
| `her.after(seconds, function)` | Once, later. |
| `her.at("HH:MM", function)` | Every day at that time, if the computer is awake within ten minutes of it. |
| `her.know(text)` | A line for her prompt, from the next conversation on: how she learns about the plugin. |
| `her.draw(function, where="over", above=0)` | Paints on her in every frame, `"over"` or `"behind"`. `above` is how far it sticks out over her head. |
| `her.add_face(name, shape="circle", **channels)` | A new face, or another version of an old one. |
| `her.add_shape(name, *parts, soft=0, eyes=-6)` | A new shape for her faces. |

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
| `her.say(text, face="")` | A note in her bubble. It waits while you two are busy. |
| `her.ask(text)` | Gives her a request, as if you had typed it. It costs what a request costs. |
| `her.face(name, seconds=2.5)` | Makes a face for a while. |
| `her.hop(x=None)` | Hops somewhere near, or to this pixel of the screen's width. |
| `her.bounce(times=1)` | Hops on the spot. |
| `her.burst(kind="spark", count=6)` | Lets some `spark`, `heart`, `note` or `drop` fly. |
| `her.background(function, then=None)` | Runs something slow, then gives its result to `then` on the main thread. |

And what it can look at: `her.settings` is its table `[plugin.<file name>]` in `config.toml` (a change
there loads all plugins again), `her.folder` a folder of its own for what it wants to keep,
`her.time` the seconds she has been up, `her.outline` her shape right now.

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
        for x in (157, 243):
            ctx.new_sub_path()
            ctx.arc(x, eyes, 34, 0, 6.2832)
        ctx.move_to(191, eyes)
        ctx.line_to(209, eyes)
        ctx.stroke()

    her.draw(glasses)
```

## Faces and shapes

A face is a shape and some channels. Her own are in `FACES` in `klementine_buddy/face.py`; the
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

In [`examples/plugins`](../examples/plugins): a party hat, answers read aloud, a reminder to drink.
Copy one into the folder to try it. Or ask her: "remind me to stretch every hour" is a plugin she can
write herself.

A plugin runs with your rights and nothing holds it back, like any program you start. Read one you
got from somebody else before you save it there.
