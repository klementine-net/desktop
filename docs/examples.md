# What you can do with her

Five plugins that fetch something for you, and some requests to copy. Each plugin is one file in
[`examples/plugins`](../examples/plugins). Copy it over and it runs:

```bash
cp examples/plugins/weather.py ~/.config/klementine-buddy/plugins/
```

![Her bubble with a week of weather, a date and an article, and an umbrella over her](examples.png)

## Without a key, at no cost

These five need no model. You type the command into her bubble, or run it in a terminal as
`klementine /weather Lisbon`.

| You type | She tells you | From |
| --- | --- | --- |
| `/weather`, `/weather Lisbon` | The next seven days, and first of all when it will be wet. When it rains at home, she takes an umbrella. | Open-Meteo |
| `/wiki`, `/wiki clementine` | The article of the day, or any other, in a few sentences. | Wikipedia |
| `/date 24 december`, `/date friday`, `/date in 100 days` | The weekday, how far away it is, whether it is a holiday, and two things that happened on that day. | Nager.Date, Wikipedia |
| `/news` | The headlines, each with its link. | The feeds you choose |
| `/watch example.org/tickets sold out` | When these words come or go on that page, or without words: when anything on it changes. | The page |

**By herself.** `weather`, `wikipedia` and `news` take a time, and then she brings it to you every day. If
several come at once, the next one waits until you have closed the one before.

```toml
[plugin.weather]
place = "Lisbon"
at = "07:30"
```

The first lines of each file say what else can be set: your holidays' country, Wikipedia's language, the feeds.

## With a key: things to ask her

- "Take the weather example from your folder, I live in Lisbon."
- "Is Saturday good for a bike ride?" She knows the commands above and can run them herself.
- `/news in three sentences`, or `/news anything about trains?`: she reads the headlines and answers.
- "Is there a newer version of anything I installed by hand?" She looks on your computer, and then on the web.
- "The PDF I downloaded last: by when do I have to answer?"
- "What did I work on this week?"
- "Every weekday at half past eight, tell me the weather and the one headline that matters." That is a plugin
  she can write herself, with the ones above to copy from.

These have not been tried with a real model yet. She shows you each command before she runs it.

## Why from your own computer

Some of this works from anywhere. What needs a companion at home is the rest: a page only your network can
see, such as your router, your printer or the intranet; your files next to the web; and a page she looks at
now and then for days, for one person, over your own connection, the way you would yourself.

She does not hide for that. She says who she is and does not pass for a browser. She looks at a page every 15
minutes at most. Where a site says no, she stops and tells you. She does not read a site's terms or its
`robots.txt`: whether a page may be watched by a program is for you to check.

What she reads was written by somebody else. The five plugins only show it. When you ask her about it, it
reaches her as something she read, not as something you said, and her commands still wait for your *Run*.

The weather data is from [Open-Meteo](https://open-meteo.com) (CC BY 4.0, free for non-commercial use), the articles
and events are from [Wikipedia](https://wikipedia.org) (CC BY-SA 4.0), the holidays from
[Nager.Date](https://date.nager.at).
