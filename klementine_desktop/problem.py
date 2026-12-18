"""What went wrong, for a program and for a person."""

from __future__ import annotations


class Problem(Exception):
    """A failure with a `code` that never changes and a `detail` a person can read.

    Code branches on `code` only. The wording of `detail` is free to change. Every code there is:
    """

    CODES = {
        "bad_command": "the command line or the socket got something it does not know",
        "bad_config": "config.toml cannot be read, or a setting has the wrong type",
        "bad_source": "her own source does not pass its check, so she did not restart into it",
        "command_exists": "there is a command of that name already",
        "command_missing": "there is no command of that name to add or to remove",
        "command_name": "a command cannot have that name",
        "model_busy": "the model's server is overloaded or limits the rate, after every retry",
        "model_declined": "the model declined to answer",
        "model_key": "the model's server does not accept the key",
        "model_rejected": "the model's server refuses the request for another reason",
        "model_unreachable": "no connection to the model's server",
        "no_display": "there is no screen she can draw on",
        "no_key": "there is no key for the model",
        "no_shell": "there is no bash her commands can run in",
        "no_shortcut_here": "this desktop has no shortcuts she can set",
        "not_moved_in": "the system did not let her write what moving in needs",
        "not_running": "she is not on the desktop",
        "plugin_failed": "a plugin broke while it worked on this; the report has the traceback",
        "plugin_slow": "a plugin's command did not answer the terminal in time",
        "shortcut_taken": "the desktop uses these keys already",
        "update_broken": "her newest version does not pass its check together with what this copy changed; the copy is as before",
        "update_busy": "her copy is in the middle of a rebase or a merge of its own",
        "update_does_not_fit": "something this copy changed does not fit her newest version; the copy is as before",
        "update_failed": "a step of git failed in a way that has no code of its own",
        "update_follows_nothing": "the branch of her copy follows nothing, so there is no newest version to get",
        "update_in_the_way": "a file that is not hers has the name of one her newest version brings",
        "update_no_branch": "her copy is on no branch",
        "update_no_copy": "her folder is not a git copy of her, and does not say which version of her it is",
        "update_no_git": "there is no git on this computer",
        "update_unreachable": "no connection to where her newest version is",
        "voice_failed": "the voice could not be turned into text",
        "voice_key": "there is no key for the voice, or it is not accepted",
        "voice_microphone": "nothing can be recorded",
        "voice_off": "the voice is switched off",
        "voice_silent": "nothing was said",
        "web_address": "that is not the address of a page",
        "web_failed": "the site has trouble of its own",
        "web_missing": "there is no such page",
        "web_refused": "the site does not let her read it",
        "web_unreachable": "no connection to the site",
    }

    def __init__(self, code: str, detail: str):
        assert code in self.CODES, code
        super().__init__(detail)
        self.code = code
        self.detail = detail
