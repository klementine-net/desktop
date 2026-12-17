# Security

Klementine runs commands on your computer with your rights. There is no sandbox, and
[the README](README.md#what-to-know-before-you-let-her) says what that means for you.

These are security problems, and we want to hear about them:

- a command runs although `terminal.ask` is on and nobody allowed it,
- another user of the computer, or a web page, can reach her (`remote.py`),
- a key ends up somewhere besides the settings file and the service it belongs to,
- `klementine uninstall` leaves something behind that still runs.

That a model can be talked into proposing a bad command by a page it read is known, and why she asks first.
If you find a way to make her explanation hide what a command does, tell us about that too.

Please report privately: **Security, Report a vulnerability** on this repository's page. Only the newest
version on `main` gets fixes.
