"""Commands are added: the ones that come along, and your own in a sentence."""

from klementine_desktop import commands
from klementine_desktop.config import data_dir
from klementine_desktop.plugins import Plugins
from klementine_desktop.problem import Problem

from .fake import OwnFolders
from .test_plugins import App


class Commands(OwnFolders):
    def setUp(self):
        super().setUp()
        self.app = App()
        self.plugins = Plugins(self.app)
        self.plugins.sync()
        self.folder = self.app.config.plugins_dir()

    def type(self, text):
        """What happens in her bubble with "/..."; the answer, or the code of what is wrong."""
        name, _, rest = text[1:].partition(" ")
        command = self.plugins.command(name) or commands.hers(self.plugins, name)
        if not command:
            return "for the model"
        try:
            return command(rest.strip())
        except Problem as problem:
            return problem.code

    def test_she_comes_without_any(self):
        self.assertIn("No commands yet", self.type("/"))
        self.assertIn("`/add weather` adds it", self.type("/weather Lisbon"))
        self.assertEqual(self.type("/etc is full, why?"), "for the model")
        self.assertEqual(self.type("/home/me/notes.txt says what?"), "for the model")

    def test_what_comes_along_is_added_by_its_command_or_its_file(self):
        offered = self.type("/add")
        for name in ("/weather", "/wiki", "/date", "/news", "/watch", "/disco", "party_hat", "read_aloud", "water"):
            self.assertIn(f"- {name}", offered)
        self.assertTrue(self.type("/add wiki").startswith("Added. /wiki"))
        self.assertTrue(self.type("/add /dates").startswith("Added. /date"))
        self.assertTrue(self.type("/add party_hat").startswith("Added."))
        self.assertEqual(len(self.app.motion.worn), 1)
        self.assertNotIn("- /wiki", self.type("/add"))
        self.assertEqual(self.type("/").split("\n")[1:-1], [
            "- /date 24 december: the weekday, the holiday, and what happened then",
            "- /wiki: Wikipedia's article of the day in a few sentences"])
        self.assertEqual(self.type("/add wiki"), "command_exists")
        self.assertEqual(self.type("/add weather tell me what to wear"), "command_exists")

    def test_a_sentence_of_yours_is_one_too(self):
        self.assertEqual(self.type("/add standup Sum up my work. Keep it short."), "Added. `/standup` asks me that from now on.")
        self.assertIsNone(self.type("/standup"))
        self.type("/standup only since noon")
        self.assertEqual(self.app.asked, ["Sum up my work. Keep it short.", "Sum up my work. Keep it short.\n\nonly since noon"])
        self.assertIn("- /standup: Sum up my work\n", self.type("/"))
        self.assertTrue(self.type("/add standup What did I do?").startswith("Changed."))
        self.type("/standup")
        self.assertEqual(self.app.asked[-1], "What did I do?")

    def test_what_cannot_be_added_says_why(self):
        for text, code in {"/add standup": "command_missing", "/add add more": "command_name", "/add new x": "command_name",
                           "/add ../../x y": "command_name", "/add häh x": "command_name"}.items():
            self.assertEqual(self.type(text), code, text)
        self.assertEqual(list(self.folder.iterdir()), [])
        self.type("/add watch")
        self.assertEqual(self.type("/add unwatch Stop it"), "command_exists")

    def test_what_is_removed_is_gone_but_not_lost(self):
        self.type("/add wiki")
        self.assertEqual(self.type("/remove wiki"), "Removed. `/add wiki` brings it back.")
        self.type("/add standup Sum up my work.")
        self.assertTrue(self.type("/remove /standup").startswith("Removed."))
        self.assertEqual((data_dir() / "removed/standup.md").read_text(), "Sum up my work.\n")
        self.type("/add party_hat")
        (self.folder / "party_hat.py").write_text((self.folder / "party_hat.py").read_text() + "# mine\n")
        self.type("/remove party_hat")
        self.assertTrue((data_dir() / "removed/party_hat.py").read_text().endswith("# mine\n"))
        self.assertEqual((list(self.folder.iterdir()), self.app.motion.worn), ([], []))
        self.assertEqual(self.type("/remove wiki"), "command_missing")
        self.assertEqual(self.type("/remove"), "command_missing")

    def test_a_file_in_the_folder_is_enough(self):
        (self.folder / "tidy.md").write_text("Tidy my downloads.\nAsk before you delete.\n")
        (self.folder / "README.md").write_text("Not a command.\n")
        (self.folder / "empty.md").write_text("\n")
        self.plugins.sync()
        self.type("/tidy")
        self.assertEqual(self.app.asked, ["Tidy my downloads.\nAsk before you delete."])
        self.assertEqual(sorted(self.plugins.all), ["empty", "tidy"])
        self.assertIn("it is empty", self.plugins.all["empty"].trouble)
