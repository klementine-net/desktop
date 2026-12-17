import os
import stat

from klementine_desktop.config import Config, config_path, write_first_config
from klementine_desktop.problem import Problem

from .fake import OwnFolders


class Settings(OwnFolders):
    def write(self, text):
        config_path().parent.mkdir(parents=True, exist_ok=True)
        config_path().write_text(text)

    def test_a_file_changes_only_what_it_names(self):
        self.write('[look]\nsize = 200\n')
        config = Config.load()
        self.assertEqual((config["look"]["size"], config["look"]["body"]), (200, "#ff8432"))

    def test_the_first_file_is_the_defaults_and_private(self):
        path = write_first_config()
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(Config.load().values, Config().values)
        path.write_text("name = 'Kim'\n")
        write_first_config()
        self.assertEqual(Config.load()["name"], "Kim")

    def test_a_command_is_shown_in_words_unless_they_want_to_see_it(self):
        self.assertEqual((Config()["terminal"]["ask"], Config()["terminal"]["show"]), (True, "words"))
        self.write('[terminal]\nshow = "command"\n')
        self.assertEqual(Config.load()["terminal"]["show"], "command")

    def test_unknown_settings_are_named(self):
        self.write('[look]\ncolour = "red"\n[plugin.water]\nevery = 45\n')
        config = Config.load()
        self.assertEqual(config.notes, ["There is no setting called look.colour."])
        self.assertEqual(config["plugin"]["water"]["every"], 45)

    def test_mistakes_are_a_problem(self):
        for text in ("[look\n", '[look]\nsize = "big"\n', "[terminal]\nask = 1\n", 'look = "nice"\n'):
            with self.subTest(text=text):
                self.write(text)
                with self.assertRaises(Problem) as caught:
                    Config.load()
                self.assertEqual(caught.exception.code, "bad_config")

    def test_where_a_key_comes_from(self):
        os.environ.update(ANTHROPIC_API_KEY="a", OPENAI_API_KEY="o", MINE="m")
        self.assertEqual(Config().key("model"), "a")
        self.assertEqual(Config().key("voice"), "o")
        self.assertEqual(Config({"model": {"provider": "openai"}}).key("model"), "o")
        self.assertEqual(Config({"model": {"api_key_env": "MINE"}}).key("model"), "m")
        self.assertEqual(Config({"model": {"api_key": "f", "api_key_env": "MINE"}}).key("model"), "f")

    def test_one_key_for_model_and_voice_on_the_same_server(self):
        self.assertEqual(Config({"model": {"provider": "openai", "api_key": "k"}}).key("voice"), "k")
        self.assertEqual(Config({"model": {"provider": "anthropic", "api_key": "k"}}).key("voice"), "")
