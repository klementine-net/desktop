import json
import threading
import time
from pathlib import Path

from klementine_desktop.config import Config, data_dir
from klementine_desktop.harness import REFUSED, STOPPED, Harness, Person
from klementine_desktop.models import Cancelled
from klementine_desktop.problem import Problem

from .fake import OwnFolders

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489")


class Someone(Person):
    def __init__(self, *answers):
        self.answers, self.asked, self.log, self.said = list(answers), [], [], ""

    def approve(self, command, why):
        self.asked.append(command)
        return self.answers.pop(0)

    def running(self, command, why):
        self.log.append((command, why))

    def words(self, text):
        self.said += text


class Turns(OwnFolders):
    provider = "anthropic"

    def harness(self, *script, ask=False, **model):
        self.server = self.serve(*script)
        return Harness(Config({
            "model": {"provider": self.provider, "api_base": self.server.base, "api_key": "k", **model},
            "terminal": {"ask": ask}}))

    def results(self, request):
        """What the commands returned, as the model got it."""
        if self.provider == "anthropic":
            return [b["content"] for m in request["messages"] for b in m["content"] if b["type"] == "tool_result"]
        return [m["content"] for m in request["messages"] if m["role"] == "tool"]

    def test_answers_without_a_command(self):
        someone = Someone()
        her = self.harness("Hello there.")
        self.assertEqual(her.turn("hi", someone), "Hello there.")
        self.assertEqual(someone.said, "Hello there.")
        self.assertEqual(len(self.server.requests[0]["tools"]), 1)

    def test_runs_a_command_and_goes_on(self):
        someone = Someone()
        her = self.harness(["One moment.", ("bash", "echo $((6*7)); exit 3")], "It is 42.")
        self.assertEqual(her.turn("six times seven", someone), "It is 42.")
        self.assertRegex(self.results(self.server.requests[1])[0], r"^42\n\[exit 3, ")
        self.assertEqual(someone.log, [("echo $((6*7)); exit 3", "Doing it")])
        self.assertIn("1,050 tokens", json.dumps(self.server.requests[1]))

    def test_the_person_gets_her_words_for_a_command(self):
        """The bubble shows them in place of the command, and the command itself where there are none."""
        her = self.harness([("bash", "ls", {"why": "Look at your folders."}), ("bash", "pwd", {"why": None})], "Done.", ask=True)
        said = []
        someone = Someone()
        someone.approve = lambda command, why: said.append((command, why)) or "yes"
        her.turn("look", someone)
        self.assertEqual(said, [("ls", "Look at your folders."), ("pwd", "")])
        self.assertIn('"required": ["command", "why"]', json.dumps(self.server.requests[0]["tools"]))

    def test_several_commands_in_one_answer(self):
        her = self.harness([("bash", "echo a"), ("bash", "echo b")], "Both.")
        her.turn("go", Someone())
        self.assertEqual([r.split("\n")[0] for r in self.results(self.server.requests[1])], ["a", "b"])

    def test_asks_first_and_takes_no(self):
        someone = Someone("yes", "no")
        her = self.harness(("bash", "touch one"), ("bash", "touch two"), "Fine.", ask=True)
        her.turn("go", someone)
        self.assertEqual(someone.asked, ["touch one", "touch two"])
        self.assertEqual(self.results(self.server.requests[2])[1], REFUSED)
        self.assertEqual([p.name for p in (self.home / "home").iterdir()], ["one"])

    def test_run_all_lasts_for_one_request(self):
        someone = Someone("all", "yes")
        her = self.harness(("bash", "true"), ("bash", "true"), "Done.", ("bash", "true"), "Done.", ask=True)
        her.turn("first", someone)
        self.assertEqual(len(someone.asked), 1)
        her.turn("second", someone)
        self.assertEqual(len(someone.asked), 2)

    def test_stops_a_command_that_takes_too_long(self):
        her = self.harness("unused")
        output, code = her._bash("echo first; sleep 30", 1, [])
        self.assertEqual((output, code), ("first\n[stopped after 1 s]", None))

    def test_the_person_stops_a_command(self):
        her = self.harness(("bash", "echo start; sleep 30"), "Never mind.")
        threading.Timer(0.8, lambda: her.cancel.throw()).start()
        started = time.monotonic()
        with self.assertRaises(Cancelled):
            her.turn("go", Someone())
        self.assertLess(time.monotonic() - started, 5)
        her.turn("again", Someone())  # the conversation is still one the server takes
        self.assertIn(STOPPED, self.results(self.server.requests[1])[0])

    def test_the_person_stops_her_before_the_model_says_anything(self):
        her = self.harness(20.0, "too late")
        threading.Timer(0.4, lambda: her.cancel.throw()).start()
        started = time.monotonic()
        with self.assertRaises(Cancelled):
            her.turn("go", Someone())
        self.assertLess(time.monotonic() - started, 2)

    def test_long_output_is_cut_and_kept(self):
        her = self.harness("unused")
        her.config["terminal"]["output_limit"] = 100
        output, _ = her._bash("seq 1000", 10, [])
        self.assertIn("characters left out", output)
        self.assertLess(len(output), 400)
        kept = next((data_dir() / "outputs").iterdir())
        self.assertEqual(kept.read_text().split()[-1], "1000")

    def test_secrets_are_not_in_a_commands_environment(self):
        # Counts and never prints: a failure must not show the environment of whoever runs the tests.
        import os
        os.environ.update(ANTHROPIC_API_KEY="hush-1", SOME_TOKEN="hush-2", db_password="hush-3", PLAIN="hush-4")
        output, _ = self.harness("unused")._bash("env | grep -c hush-", 10, [])
        self.assertEqual(output.split()[0], "1")

    def test_look_shows_her_an_image(self):
        picture = self.home / "dot.png"
        picture.write_bytes(PNG)
        her = self.harness(("bash", f'echo "{picture}" >> "$KLEMENTINE_LOOK"'), "A dot.")
        her.turn("look", Someone())
        self.assertIn("image/png", json.dumps(self.server.requests[1]))

    def test_she_shortens_her_own_transcript(self):
        path = data_dir() / "transcript.json"
        edit = (f"python3 - <<'E'\nimport json\np = {path.as_posix()!r}\nt = json.load(open(p))\n"
                "del t['messages'][:2]\njson.dump(t, open(p, 'w'))\nE")
        her = self.harness("First answer.", ("bash", edit), "Lighter.")
        her.turn("first question", Someone())
        her.turn("forget that", Someone())
        sent = json.dumps(self.server.requests[2])
        self.assertNotIn("first question", sent)
        self.assertIn("4 messages became 2", sent)
        self.assertNotIn('"thinking"', sent)  # Claude refuses thinking from another conversation

    def test_a_broken_transcript_edit_changes_nothing(self):
        path = data_dir() / "transcript.json"
        her = self.harness(("bash", f"echo nonsense > '{path.as_posix()}'"), "Hm.", "Still here.")
        her.turn("remember me", Someone())
        self.assertIn("was not taken over", json.dumps(self.server.requests[1]))
        self.assertIn("remember me", json.dumps(self.server.requests[1]))
        her.turn("hello?", Someone())

    def test_goes_on_after_a_restart(self):
        self.harness("Noted.").turn("my dog is called Momo", Someone())
        her = self.harness("Momo.")
        her.turn("what is my dog called?", Someone())
        self.assertIn("Momo", json.dumps(self.server.requests[0]))

    def test_goes_on_after_a_restart_in_the_middle_of_a_command(self):
        her = self.harness("unused")
        her.system = "s"
        her.messages = [{"role": "user", "content": [{"type": "text", "text": "reload"}]},
                        {"role": "assistant", "content": [{"type": "tool_use", "id": "x", "name": "bash", "input": {"command": "c"}}]}]
        her._save()
        her = self.harness("Back.")
        self.assertEqual(her.turn("and?", Someone()), "Back.")
        self.assertIn("You were restarted", self.results(self.server.requests[0])[0])

    def test_a_new_conversation_after_a_long_quiet(self):
        import os
        her = self.harness("One.", "Two.")
        her.turn("old talk", Someone())
        os.utime(her.transcript, (1, 1))
        (self.home / "config" / "klementine-desktop").mkdir(exist_ok=True)
        her.notes.write_text("Likes tea.")
        her.turn("new talk", Someone())
        sent = json.dumps(self.server.requests[1])
        self.assertNotIn("old talk", sent)
        self.assertIn("Likes tea.", sent)
        self.assertEqual(len(list((data_dir() / "conversations").iterdir())), 1)

    def test_tries_again_when_the_server_is_busy(self):
        her = self.harness((529, {"error": {"message": "busy"}}), "Now.")
        self.assertEqual(her.turn("hi", Someone()), "Now.")

    def test_problems_have_codes_and_keep_the_conversation(self):
        for status, code in ((401, "model_key"), (400, "model_rejected"), (404, "model_rejected")):
            with self.subTest(status=status):
                her = self.harness((status, {"error": {"message": "because"}}), "Fine now.")
                with self.assertRaises(Problem) as caught:
                    her.turn("hi", Someone())
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(her.turn("again", Someone()), "Fine now.")

    def test_no_server(self):
        her = self.harness("unused")
        self.server.close()
        her.cancel.wait = lambda seconds: None
        import klementine_desktop.models as models
        before, models.TRIES = models.TRIES, 1
        self.addCleanup(setattr, models, "TRIES", before)
        with self.assertRaises(Problem) as caught:
            her.turn("hi", Someone())
        self.assertEqual(caught.exception.code, "model_unreachable")

    def test_no_key(self):
        her = Harness(Config({"model": {"provider": self.provider}}))
        with self.assertRaises(Problem) as caught:
            her.turn("hi", Someone())
        self.assertEqual(caught.exception.code, "no_key")


class TurnsOverChatCompletions(Turns):
    provider = "openai"


class OnlyAnthropic(OwnFolders):
    def test_drops_thinking_the_server_no_longer_accepts(self):
        refusal = (400, {"error": {"message": "messages.1.content.0: Invalid `signature` in `thinking` block."}})
        server = self.serve("One.", refusal, "Two.")
        her = Harness(Config({"model": {"api_base": server.base, "api_key": "k"}}))
        her.turn("first", Someone())
        self.assertEqual(her.turn("second", Someone()), "Two.")
        self.assertIn('"thinking"', json.dumps(server.requests[1]))
        self.assertNotIn('"thinking"', json.dumps(server.requests[2]))

    def test_the_cost_follows_the_price(self):
        server = self.serve("One.")
        her = Harness(Config({"model": {"api_base": server.base, "api_key": "k"}}))
        her.turn("first", Someone())
        self.assertAlmostEqual(her.cost, (100 * 4 + 900 * 0.2 + 50 * 20) / 1e6)

    def test_another_model_without_a_price_has_no_cost(self):
        server = self.serve(("bash", "true"), "One.")
        her = Harness(Config({"model": {"name": "other", "api_base": server.base, "api_key": "k"}, "terminal": {"ask": False}}))
        her.turn("first", Someone())
        self.assertIsNone(her.cost)
        self.assertNotIn("$", json.dumps(server.requests[1]["messages"]))
