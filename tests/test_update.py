"""`klementine update` on real git copies: her newest version comes in, what the copy changed stays, and whatever goes wrong
leaves the copy as it was."""

import io
import os
import shutil
import subprocess
import tarfile
import unittest
from unittest import mock

from klementine_desktop import changes, commands
from klementine_desktop.plugins import Plugins
from klementine_desktop.problem import Problem
from klementine_desktop.update import MARK, Copy, content, update

from .fake import OwnFolders
from .test_plugins import App

FIRST = "# What is new\n\n## 0.1.0\n\nThe first version.\n"
SECOND = "# What is new\n\n## 0.2.0\n\n- She waves.\n- For plugins: `her.wave` is new,\n  and `her.nod` is gone.\n\n## 0.1.0\n\nThe first version.\n"


class Copies(OwnFolders):
    """Her source as it is published (`hers`), and a person's copy of its first version (`copy`), without a name for git."""

    def setUp(self):
        super().setUp()
        (self.home / "gitconfig").write_text("")
        os.environ.update(GIT_CONFIG_GLOBAL=str(self.home / "gitconfig"), GIT_CONFIG_SYSTEM=str(self.home / "gitconfig"))
        self.hers, self.copy = self.home / "hers", self.home / "copy"
        self.git(self.home, "init", "--quiet", "--initial-branch", "main", "hers")
        self.publish("first", {"a.txt": "one\ntwo\nthree\n", "b.txt": "x\n", "CHANGELOG.md": FIRST, "examples/plugins/wave.py": '"""/wave"""\n'})
        self.git(self.home, "clone", "--quiet", str(self.hers), "copy")
        self.publish("second", {"a.txt": "one\nTWO\nthree\n", "c.txt": "new\n", "CHANGELOG.md": SECOND, "examples/plugins/wave.py": '"""/wave twice"""\n'})

    def git(self, where, *words):
        done = subprocess.run(["git", "-C", str(where), "-c", "user.name=A person", "-c", "user.email=person@example.invalid", *words],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def write(self, where, files):
        for name, text in files.items():
            (where / name).parent.mkdir(parents=True, exist_ok=True)
            (where / name).write_text(text, "utf-8", newline="\n")

    def publish(self, what, files):
        self.write(self.hers, files)
        self.git(self.hers, "add", "--all")
        self.git(self.hers, "commit", "--quiet", "--message", what)

    def commit(self, what, files):
        self.write(self.copy, files)
        self.git(self.copy, "commit", "--quiet", "--all", "--message", what)

    def read(self, name):
        return (self.copy / name).read_text("utf-8")

    def all_of_it(self):
        """The copy down to the byte: the commit it is on, what git says about it, every file, and what was put aside."""
        files = {str(path.relative_to(self.copy)): path.read_bytes() for path in sorted(self.copy.rglob("*"))
                 if path.is_file() and ".git" not in path.relative_to(self.copy).parts}
        return self.git(self.copy, "rev-parse", "HEAD"), self.git(self.copy, "status", "--porcelain"), files, self.git(self.copy, "stash", "list")

    def log(self):
        return self.git(self.copy, "log", "--format=%s").splitlines()

    def refused(self, code, **more):
        before = self.all_of_it()
        with self.assertRaises(Problem) as caught:
            update(self.copy, **more)
        self.assertEqual(caught.exception.code, code, caught.exception.detail)
        self.assertEqual(self.all_of_it(), before)
        return caught.exception.detail


class Updating(Copies):
    def test_gets_the_newest_version_and_what_is_new_in_it(self):
        done = update(self.copy)
        self.assertTrue(done.changed)
        self.assertEqual(done.new, ["She waves.", "For plugins: `her.wave` is new, and `her.nod` is gone."])
        self.assertEqual((self.read("a.txt"), self.read("c.txt"), self.log()), ("one\nTWO\nthree\n", "new\n", ["second", "first"]))

    def test_says_so_when_there_is_nothing_newer(self):
        update(self.copy)
        self.commit("mine", {"b.txt": "x\nmine\n"})
        before = self.all_of_it()
        self.assertEqual(update(self.copy), (False, []))
        self.assertEqual(self.all_of_it(), before)

    def test_what_was_changed_and_never_committed_stays_that_way(self):
        self.write(self.copy, {"b.txt": "x\nmine\n", "notes of mine.txt": "untracked\n"})
        self.git(self.copy, "stash", "push", "--quiet")  # a stash the person made earlier is none of hers
        self.write(self.copy, {"b.txt": "x\nmine\n"})
        self.assertTrue(update(self.copy).changed)
        self.assertEqual((self.read("a.txt"), self.read("b.txt"), self.read("notes of mine.txt")), ("one\nTWO\nthree\n", "x\nmine\n", "untracked\n"))
        self.assertEqual(self.git(self.copy, "status", "--porcelain").split("\n"), ["M b.txt", '?? "notes of mine.txt"'])
        self.assertEqual(len(self.git(self.copy, "stash", "list").splitlines()), 1)

    def test_own_commits_go_on_top_also_without_a_name_for_git(self):
        self.commit("mine", {"b.txt": "x\nmine\n"})
        self.write(self.copy, {"b.txt": "x\nmine\nand more\n"})
        self.assertTrue(update(self.copy).changed)
        self.assertEqual((self.log(), self.read("b.txt"), self.read("a.txt")), (["mine", "second", "first"], "x\nmine\nand more\n", "one\nTWO\nthree\n"))
        self.assertEqual(self.git(self.copy, "log", "-1", "--format=%an"), "A person")

    def test_a_copy_on_another_branch_of_hers_gets_that_branch(self):
        self.git(self.hers, "switch", "--quiet", "--create", "next")
        self.publish("next one", {"n.txt": "1\n"})
        self.git(self.copy, "fetch", "--quiet", "origin")
        self.git(self.copy, "switch", "--quiet", "--track", "origin/next")
        self.publish("next two", {"n.txt": "2\n"})
        self.git(self.hers, "switch", "--quiet", "main")
        self.publish("on main only", {"m.txt": "m\n"})
        self.assertTrue(update(self.copy).changed)
        self.assertEqual((self.log()[0], self.read("n.txt"), (self.copy / "m.txt").exists()), ("next two", "2\n", False))

    def test_a_commit_that_her_newest_version_has_too_is_no_change_any_more(self):
        self.commit("the same as hers", {"a.txt": "one\nTWO\nthree\n"})
        self.assertTrue(update(self.copy).changed)
        self.assertEqual(self.log(), ["second", "first"])


class GoingBack(Copies):
    def test_an_uncommitted_change_that_does_not_fit(self):
        self.write(self.copy, {"a.txt": "one\nmine\nthree\n", "b.txt": "x\nmine\n"})
        self.assertIn("`a.txt`", self.refused("update_does_not_fit"))

    def test_a_commit_that_does_not_fit(self):
        self.commit("mine", {"a.txt": "one\nmine\nthree\n"})
        self.write(self.copy, {"b.txt": "x\nmine\n"})
        self.assertIn("`a.txt`", self.refused("update_does_not_fit"))

    def test_a_file_in_the_way(self):
        self.write(self.copy, {"c.txt": "mine\n", "b.txt": "x\nmine\n"})
        self.assertIn("`c.txt`", self.refused("update_in_the_way"))

    def test_a_check_that_does_not_pass(self):
        self.commit("mine", {"b.txt": "x\nmine\n"})
        self.write(self.copy, {"b.txt": "x\nmine\nand more\n"})
        self.git(self.copy, "add", "b.txt")

        def check():
            self.assertEqual(self.read("a.txt"), "one\nTWO\nthree\n")  # it looks at the new version
            raise Problem("bad_source", "NameError: name 'nod' is not defined")

        said = self.refused("update_broken", check=check)
        self.assertIn("NameError", said)
        self.assertIn("together with what this copy changed", said)

    def test_a_check_that_does_not_pass_in_a_copy_without_changes(self):
        def check():
            raise Problem("bad_source", "NameError: name 'nod' is not defined")

        self.assertEqual(self.refused("update_broken", check=check),
                         "My newest version does not pass its check, so this is still the version from before.\nNameError: name 'nod' is not defined")

    def test_whatever_else_happens(self):
        self.write(self.copy, {"b.txt": "x\nmine\n"})
        before = self.all_of_it()

        def check():
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            update(self.copy, check=check)
        self.assertEqual(self.all_of_it(), before)


class Refusing(Copies):
    def test_a_folder_that_is_no_copy(self):
        (self.home / "plain").mkdir()
        with self.assertRaises(Problem) as caught:
            update(self.home / "plain")
        self.assertEqual(caught.exception.code, "update_no_copy")

    def test_a_folder_inside_somebody_elses_copy(self):
        (self.copy / "inside").mkdir()
        with self.assertRaises(Problem) as caught:
            update(self.copy / "inside")
        self.assertEqual(caught.exception.code, "update_no_copy")

    def test_a_copy_on_no_branch(self):
        self.git(self.copy, "checkout", "--quiet", "--detach")
        self.refused("update_no_branch")

    def test_a_branch_that_follows_nothing(self):
        self.git(self.copy, "switch", "--quiet", "--create", "loose")
        self.git(self.copy, "remote", "remove", "origin")
        self.refused("update_follows_nothing")

    def test_a_branch_of_ones_own_that_follows_hers(self):
        self.git(self.copy, "switch", "--quiet", "--create", "mine", "--track", "origin/main")
        self.assertTrue(update(self.copy).changed)
        self.assertEqual((self.git(self.copy, "branch", "--show-current"), self.log()), ("mine", ["second", "first"]))

    def test_a_source_that_can_not_be_reached(self):
        self.git(self.copy, "remote", "set-url", "origin", str(self.home / "gone"))
        self.assertIn(str(self.home / "gone"), self.refused("update_unreachable"))

    def test_a_copy_in_the_middle_of_a_rebase(self):
        self.commit("mine", {"a.txt": "one\nmine\nthree\n"})
        self.git(self.copy, "fetch", "--quiet")
        subprocess.run(["git", "-C", str(self.copy), "-c", "user.name=A person", "-c", "user.email=person@example.invalid", "rebase", "origin/main"],
                       capture_output=True)
        self.refused("update_busy")


class Downloaded(Copies):
    """Her folder as a download: every file of one commit, the commit written into it, and no `.git`. The README gets her
    that way on Windows."""

    def setUp(self):
        super().setUp()
        self.publish("third", {".gitattributes": f"{MARK} export-subst\n", MARK: "$Format:%H$\n"})
        self.of = self.git(self.hers, "rev-parse", "HEAD")
        self.copy = self.home / "folder"
        packed = subprocess.run(["git", "-C", str(self.hers), "archive", "--format=tar", "HEAD"], capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(packed)) as files:
            files.extractall(self.copy, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        os.environ["KLEMENTINE_PUBLISHED"] = str(self.hers)
        self.publish("fourth", {"a.txt": "one\nTWO\nthree\nfour\n", "CHANGELOG.md": SECOND.replace("- She waves.", "- She waves.\n- She bows.")})

    def files(self):
        return {str(path.relative_to(self.copy)): path.read_bytes() for path in sorted(self.copy.rglob("*")) if path.is_file()}

    def refused(self, code):
        before = self.files()
        with self.assertRaises(Problem) as caught:
            update(self.copy)
        self.assertEqual(caught.exception.code, code, caught.exception.detail)
        self.assertEqual(self.files(), before)  # no `.git` either, and nothing half made
        return caught.exception.detail

    def test_the_folder_says_which_commit_it_is_of(self):
        self.assertEqual(self.read(MARK).strip(), self.of)
        self.assertFalse((self.copy / ".git").exists())

    def test_becomes_a_copy_on_its_commit_and_gets_the_newest_version(self):
        done = update(self.copy)
        self.assertEqual((done.changed, done.new), (True, ["She bows."]))
        self.assertEqual(self.log(), ["fourth", "third", "second", "first"])
        self.assertEqual(self.git(self.copy, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.copy, "rev-parse", "--abbrev-ref", "@{u}"), "origin/main")
        self.assertEqual(self.read(MARK), "$Format:%H$\n")
        self.assertFalse(update(self.copy).changed)

    def test_what_was_changed_in_the_folder_stays(self):
        self.write(self.copy, {"b.txt": "x\nmine\n", "mine.txt": "my own\n"})
        (self.copy / "c.txt").unlink()
        self.assertTrue(update(self.copy).changed)
        self.assertEqual((self.read("b.txt"), self.read("mine.txt"), self.read("a.txt")), ("x\nmine\n", "my own\n", "one\nTWO\nthree\nfour\n"))
        self.assertEqual(self.git(self.copy, "status", "--porcelain").split(), ["M", "b.txt", "D", "c.txt", "??", "mine.txt"])
        self.assertEqual(self.log()[0], "fourth")

    def test_a_change_that_does_not_fit_leaves_every_file(self):
        self.write(self.copy, {"a.txt": "one\nTWO\nthree\nmine\n"})
        before = self.files()
        with self.assertRaises(Problem) as caught:
            update(self.copy)
        self.assertEqual(caught.exception.code, "update_does_not_fit", caught.exception.detail)
        after = {name: data for name, data in self.files().items() if name.split(os.sep)[0] != ".git"}
        self.assertEqual({**after, MARK.replace("/", os.sep): b""}, {**before, MARK.replace("/", os.sep): b""})  # the mark is a clone's now
        self.assertEqual((self.log()[0], self.git(self.copy, "status", "--porcelain").split()), ("third", ["M", "a.txt"]))

    def test_a_folder_of_the_newest_version_becomes_a_copy_too(self):
        shutil.rmtree(self.copy)
        packed = subprocess.run(["git", "-C", str(self.hers), "archive", "--format=tar", "HEAD"], capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(packed)) as files:
            files.extractall(self.copy, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        self.assertFalse(update(self.copy).changed)
        self.assertEqual((self.log()[0], self.git(self.copy, "status", "--porcelain")), ("fourth", ""))

    def test_a_folder_that_does_not_say_its_commit(self):
        self.write(self.copy, {MARK: "$Format:%H$\n"})  # copied out of a clone
        self.assertIn("does not say which version", self.refused("update_no_copy"))

    def test_a_folder_of_a_version_nobody_published(self):
        self.write(self.copy, {MARK: "1234567890" * 4 + "\n"})
        self.assertIn("1234567890", self.refused("update_no_copy"))

    def test_a_source_that_can_not_be_reached(self):
        os.environ["KLEMENTINE_PUBLISHED"] = str(self.home / "nowhere")
        self.refused("update_unreachable")


class Contents(Copies):
    def test_knows_every_content_a_file_ever_had(self):
        update(self.copy)
        example = self.copy / "examples/plugins/wave.py"
        earlier = Copy(self.copy).earlier(example)
        self.write(self.home, {"old.py": '"""/wave"""\n', "changed.py": '"""/wave, but mine"""\n'})
        (self.home / "windows.py").write_bytes(b'"""/wave"""\r\n')
        self.assertIn(content(example), earlier)
        self.assertIn(content(self.home / "old.py"), earlier)
        self.assertIn(content(self.home / "windows.py"), earlier)
        self.assertNotIn(content(self.home / "changed.py"), earlier)
        self.assertEqual(content(example), self.git(self.copy, "rev-parse", "HEAD:examples/plugins/wave.py"))


class Examples(Copies):
    """The examples a person added, after her source changed."""

    def setUp(self):
        super().setUp()
        update(self.copy)
        self.patch(self.copy)
        self.app = App()
        self.plugins = Plugins(self.app)
        self.mine = self.app.config.plugins_dir() / "wave.py"
        self.mine.parent.mkdir(parents=True)

    def patch(self, source):
        patched = mock.patch.object(commands, "SOURCE", source)
        patched.start()
        self.addCleanup(patched.stop)

    def test_one_that_was_never_touched_becomes_the_newer_one(self):
        for old in (b'"""/wave"""\n', b'"""/wave"""\r\n'):
            self.mine.write_bytes(old)
            seen = {}
            self.assertEqual(commands.refresh(self.plugins, seen), ["Your wave is the newer one now."])
            self.assertEqual((self.mine.read_bytes(), seen), (b'"""/wave twice"""\n', {"wave": content(self.mine)}))
            self.assertEqual(commands.refresh(self.plugins, seen), [])

    def test_one_with_changes_of_your_own_stays_and_is_named_when_there_is_a_newer_one(self):
        self.mine.write_text('"""/wave, the way I like it"""\n')
        seen = {}
        self.assertEqual(commands.refresh(self.plugins, seen), [])  # whether it began as an older one, nobody knows
        self.assertEqual(commands.refresh(self.plugins, seen), [])
        self.publish("third", {"examples/plugins/wave.py": '"""/wave three times"""\n'})
        update(self.copy)
        self.assertEqual(commands.refresh(self.plugins, seen), ["There is a newer wave than yours. Yours has changes of your own, so it stays as it is."])
        self.assertEqual(self.mine.read_text(), '"""/wave, the way I like it"""\n')
        self.assertEqual(commands.refresh(self.plugins, seen), [])

    def test_without_a_history_she_goes_by_what_she_saw_herself(self):
        plain = self.home / "plain"
        shutil.copytree(self.copy, plain, ignore=shutil.ignore_patterns(".git"))
        self.patch(plain)
        self.mine.write_text('"""/wave"""\n')
        self.assertEqual(commands.refresh(self.plugins, {}), [])  # an older one or a changed one: she can't tell, and says nothing
        self.assertEqual(self.mine.read_text(), '"""/wave"""\n')
        seen = {"wave": content(self.mine)}  # she saw it when it was the newest
        self.assertEqual(commands.refresh(self.plugins, seen), ["Your wave is the newer one now."])
        self.mine.write_text('"""/wave, the way I like it"""\n')
        (plain / "examples/plugins/wave.py").write_text('"""/wave three times"""\n')
        self.assertEqual(commands.refresh(self.plugins, seen), ["There is a newer wave than yours. `/remove wave` and then `/add wave` gets it."])
        self.assertEqual(self.mine.read_text(), '"""/wave, the way I like it"""\n')

    def test_nothing_to_say_about_what_is_the_newest_or_was_never_added(self):
        self.assertEqual(commands.refresh(self.plugins, {"wave": "an older answer"}), [])
        self.mine.write_text('"""/wave twice"""\n')
        self.assertEqual(commands.refresh(self.plugins, {}), [])


class Changelog(unittest.TestCase):
    def test_new_is_what_was_not_told_yet(self):
        self.assertEqual(changes.new(FIRST, SECOND), ["She waves.", "For plugins: `her.wave` is new, and `her.nod` is gone."])
        self.assertEqual(changes.new(SECOND, SECOND), [])
        self.assertEqual(changes.new("", FIRST), [])
        self.assertEqual((changes.version(SECOND), changes.version("")), ("0.2.0", ""))

    def test_the_version_on_top_is_the_one_she_says_she_is(self):
        from klementine_desktop import __version__
        from klementine_desktop.config import SOURCE
        self.assertEqual(changes.version(changes.read(SOURCE)), __version__)


if __name__ == "__main__":
    unittest.main()
