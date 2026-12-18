# Security

Klementine runs commands on your computer with your rights. There is no sandbox, and
[the README](README.md#safety-and-privacy) says what that means for you.

## What counts

These are security problems, and we want to hear about them:

- a command runs although `terminal.ask` is on and nobody allowed it, also when a key or a click that was meant
  for something else allowed it,
- her words about a command hide what the command does,
- another user of the computer, or a web page, can reach her (`remote.py`),
- a key ends up somewhere besides the settings file and the service it belongs to,
- a secret that `terminal.hide` keeps from her commands reaches them,
- `klementine uninstall` leaves something behind that still runs.

One thing is known and is why she asks first: a page she read can talk the model into proposing a bad command.

## How to report

Privately, please: [**Security, Report a vulnerability**](https://github.com/klementine-net/desktop/security/advisories/new)
on this repository's page. Say which commit you have (`git log -1`), which system, and the steps that show it.

## What happens then

You hear back from a person. The fix goes to `main`, the only version that gets fixes, and names you if you
like. `klementine update` brings it to everybody who has her. Please keep the problem to yourself until the fix
is there.
