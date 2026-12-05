"""Mocked tests for voice_meeting.py. Run:  python -m pytest tests -q   (or python -m unittest discover tests)"""
import json
import re
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import voice_meeting as vm  # noqa: E402

AGENTS = vm.load_agents(ROOT / ".claude" / "agents")


class FakeClient:
    """Mimics anthropic.Anthropic().messages.create. `responder(model, system, user) -> str`."""

    def __init__(self, responder):
        self.calls = []
        self.lock = threading.Lock()
        self.messages = SimpleNamespace(create=self._create)
        self.responder = responder

    def _create(self, model, max_tokens, system, messages):
        user = messages[0]["content"]
        with self.lock:
            self.calls.append({"model": model, "system": system, "user": user, "t": time.monotonic()})
        text = self.responder(model, system, user)
        if isinstance(text, Exception):
            raise text
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)])


def speaker_name(system):
    m = re.search(r"You are (\w+),", system)
    return m.group(1) if m else None


def default_responder(attendees_json='{"attendees": ["architect", "product-strategist", "qa-tester"]}',
                      decision=None):
    def r(model, system, user):
        if "pick meeting attendees" in system:
            return attendees_json
        if "Moderator" in system:
            return decision or json.dumps({"decision": "Run a 48-hour fake-door listing test.", "owner": "the founder",
                                           "deadline": "2026-12-07", "kill_criteria": "<2% CTR",
                                           "dissent": "Vikram: | nobody searches for it"})
        n = speaker_name(system)
        return f"**{n} (x):** I am {n}. My one blunt position is clear."
    return r


class RecordingSpeaker:
    """Mute speaker that records timing; play() sleeps to simulate audio."""

    def __init__(self, play_seconds=0.0):
        self.events, self.play_seconds, self.lock = [], play_seconds, threading.Lock()

    def prepare(self, text, voice):
        with self.lock:
            self.events.append(("prepare", text, time.monotonic()))
        return f"audio::{text}"

    def play(self, path):
        with self.lock:
            self.events.append(("play_start", path, time.monotonic()))
        time.sleep(self.play_seconds)
        with self.lock:
            self.events.append(("play_end", path, time.monotonic()))

    def say(self, text, voice=None):
        pass


def make_meeting(responder, inputs=(), speaker=None, decisions=None, out=None):
    it = iter(inputs)

    def input_fn(prompt):
        try:
            return next(it)
        except StopIteration:
            raise EOFError
    lines = [] if out is None else out
    m = vm.Meeting(vm.LLM(FakeClient(responder)), AGENTS, speaker or vm.Speaker(mute=True, out=lines.append),
                   input_fn=input_fn, decisions_path=decisions or Path("unused.md"), mute=True,
                   out=lines.append, listen_fn=lambda *a: "")
    return m, lines


# ----------------------------------------------------------------------------- personas
class TestPersonas(unittest.TestCase):
    def test_eight_agents_with_names_and_unique_voices(self):
        self.assertEqual(len(AGENTS), 9)
        names = {a.key: a.name for a in AGENTS.values()}
        self.assertEqual(names, {"market-researcher": "Nora", "product-strategist": "Sam", "architect": "Arjun",
                                 "android-dev": "Dev", "ux-reviewer": "Mira", "qa-tester": "Kabir",
                                 "play-compliance": "Leena", "devils-advocate": "Vikram",
                                 "growth-marketer": "Riya"})
        voices = [a.voice for a in AGENTS.values()] + [vm.MODERATOR_VOICE]
        self.assertEqual(len(voices), len(set(voices)))
        self.assertEqual({v[:5] for v in voices}, {"en-IN", "en-US", "en-GB", "en-AU"})

    def test_frontmatter_has_required_fields(self):
        for f in (ROOT / ".claude" / "agents").glob("*.md"):
            meta, body = vm._parse_frontmatter(f.read_text(encoding="utf-8"))
            for k in ("name", "description", "tools"):
                self.assertTrue(meta.get(k), f"{f.name} missing {k}")
            self.assertEqual(meta["name"], f.stem)
            self.assertIn("120 words", body)
            self.assertIn("ASSUMPTION", body)

    def test_frontmatter_is_valid_yaml(self):  # Claude Code parses it as YAML
        try:
            import yaml
        except ImportError:
            self.skipTest("pyyaml not installed")
        for f in list((ROOT / ".claude" / "agents").glob("*.md")) + list((ROOT / ".claude" / "commands").glob("*.md")):
            m = re.match(r"^---\n(.*?)\n---\n", f.read_text(encoding="utf-8"), re.S)
            self.assertIsNotNone(m, f.name)
            self.assertIsInstance(yaml.safe_load(m.group(1)), dict, f.name)
            self.assertIn("description", yaml.safe_load(m.group(1)), f.name)


# ----------------------------------------------------------------------------- attendees
class TestPickAttendees(unittest.TestCase):
    def pick(self, reply, topic="pricing for my app"):
        llm = vm.LLM(FakeClient(lambda *a: reply if not isinstance(reply, Exception) else reply))
        return vm.pick_attendees(llm, topic, AGENTS, out=lambda *a: None)

    def test_valid_json(self):
        r = self.pick('{"attendees": ["architect", "qa-tester", "ux-reviewer"]}')
        self.assertEqual(r, ["architect", "qa-tester", "ux-reviewer", "devils-advocate"])

    def test_invalid_keys_filtered_and_filled(self):
        r = self.pick('{"attendees": ["ceo", "architect", 42, null, "architect", "devils-advocate"]}')
        self.assertEqual(r[0], "architect")
        self.assertEqual(len(r), 4)                      # 3 + Vikram
        self.assertEqual(r[-1], "devils-advocate")
        self.assertEqual(r.count("devils-advocate"), 1)
        self.assertTrue(all(k in AGENTS for k in r))
        self.assertEqual(len(set(r)), len(r))

    def test_names_accepted_and_capped_at_four(self):
        r = self.pick('```json\n{"attendees": ["Nora", "Sam", "Arjun", "Dev", "Mira", "Kabir"]}\n```')
        self.assertEqual(r, ["market-researcher", "product-strategist", "architect", "android-dev",
                             "devils-advocate"])

    def test_bare_list_and_garbage(self):
        self.assertEqual(self.pick('["play-compliance","qa-tester","android-dev"]')[:3],
                         ["play-compliance", "qa-tester", "android-dev"])
        r = self.pick("Sure! I'd pick the architect.")
        self.assertEqual(len(r), 4)
        self.assertEqual(r[-1], "devils-advocate")

    def test_api_error_falls_back_by_keywords(self):
        r = self.pick(RuntimeError("503"), topic="Play policy and data safety for SMS permission")
        self.assertEqual(r[0], "play-compliance")
        self.assertEqual(r[-1], "devils-advocate")
        self.assertIn(len(r), (4, 5))


# ----------------------------------------------------------------------------- addressing
class TestParseAddress(unittest.TestCase):
    def test_cases(self):
        cases = {
            "Arjun, why not Room?": "architect",
            "arjun: why not Room?": "architect",
            "@Arjun why not Room?": "architect",
            "what do you think @kabir?": "qa-tester",
            "@qa-tester run it": "qa-tester",
            "Hey Leena, is SMS allowed?": "play-compliance",
            "Dev, how many hours?": "android-dev",
            "Riya, where do users come from?": "growth-marketer",
            "So, what now?": None,                      # ordinary word + comma
            "Okay, let's go": None,
            "Well, I disagree": None,
            "Dev environment is broken": None,          # starts with an agent name, but no comma
            "Sam said pricing is wrong": None,
            "Why not Room, Arjun?": None,               # name not at start, no @
            "mail me at zaheer@arjun.com": None,        # email is not an @mention
            "@nobody hello": None,
            "": None,
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(vm.parse_address(text, AGENTS), want)


# ----------------------------------------------------------------------------- text
class TestCleanSpoken(unittest.TestCase):
    def test_strips_markdown_prefix_and_limits_words(self):
        t = vm.clean_spoken("**Nora (market researcher):** I think\n- **bold** point\n# head\n`code`", "Nora")
        self.assertEqual(t, "I think bold point head code")
        long = " ".join(["word"] * 200) + "."
        self.assertLessEqual(len(vm.clean_spoken(long).split()), vm.MAX_WORDS)

    def test_parse_json_obj(self):
        self.assertEqual(vm.parse_json_obj('noise {"a": 1} noise'), {"a": 1})
        self.assertIsNone(vm.parse_json_obj("no json here"))


# ----------------------------------------------------------------------------- rounds
class TestRound(unittest.TestCase):
    def test_order_context_and_pipelining(self):
        spk = RecordingSpeaker(play_seconds=0.3)

        def slow(model, system, user):
            time.sleep(0.05)
            return default_responder()(model, system, user)
        m, lines = make_meeting(slow, speaker=spk)
        m.topic = "pricing"
        m.attendees = ["architect", "product-strategist", "qa-tester", "devils-advocate"]
        m.run_round(m.attendees, "Open.")

        spoken = [n for n, _, _ in m.transcript]
        self.assertEqual(spoken, ["Arjun", "Sam", "Kabir", "Vikram"])
        plays = [e for e in spk.events if e[0] == "play_start"]
        self.assertEqual([p[1].split("I am ")[1].split(".")[0] for p in plays], spoken)

        calls = m.llm.client.calls
        # each agent sees every earlier speaker's text
        for i, c in enumerate(calls):
            for prev in spoken[:i]:
                self.assertIn(f"I am {prev}.", c["user"])
            for later in spoken[i + 1:]:
                self.assertNotIn(f"I am {later}.", c["user"])
        # pipelining: speaker i+1 generation starts before speaker i finishes playing
        ends = [e[2] for e in spk.events if e[0] == "play_end"]
        for i in range(len(calls) - 1):
            self.assertLess(calls[i + 1]["t"], ends[i], f"turn {i + 1} not generated during turn {i}")
        # printed too
        self.assertTrue(any(l.strip().startswith("Arjun (architect): I am Arjun.") for l in lines))
        # plain text: no markdown reached transcript
        self.assertFalse(any("*" in t for _, _, t in m.transcript))

    def test_failed_agent_is_skipped_not_fatal(self):
        def r(model, system, user):
            if speaker_name(system) == "Sam":
                return RuntimeError("rate limited")
            return default_responder()(model, system, user)
        m, lines = make_meeting(r, speaker=RecordingSpeaker())
        m.topic = "x"
        m.attendees = ["architect", "product-strategist", "devils-advocate"]
        m.run_round(m.attendees, "Open.")
        self.assertEqual([n for n, _, _ in m.transcript], ["Arjun", "Vikram"])
        self.assertTrue(any("Sam unavailable" in l for l in lines))


class TestSkipEvent(unittest.TestCase):
    def test_skip_event_stops_worker_without_exception(self):
        sp = vm.Speaker(mute=True)
        state = {"busy": True, "stopped": False, "unloaded": False}
        sp._music = SimpleNamespace(load=lambda p: None, play=lambda: None,
                                    get_busy=lambda: state["busy"],
                                    stop=lambda: state.update(stopped=True, busy=False),
                                    unload=lambda: state.update(unloaded=True))
        t = threading.Thread(target=sp._worker, args=("x.mp3",))
        t.start()
        time.sleep(0.15)
        self.assertTrue(t.is_alive())
        sp.skip.set()
        t.join(1)
        self.assertFalse(t.is_alive())
        self.assertTrue(state["stopped"] and state["unloaded"])


# ----------------------------------------------------------------------------- full flow
class TestFlow(unittest.TestCase):
    def test_full_meeting_address_round_decide_quit(self):
        with TemporaryDirectory() as d:
            log = Path(d) / "docs" / "decisions.md"
            m, lines = make_meeting(default_responder(), decisions=log,
                                    inputs=["", "Arjun, why not Room?", "I want lifetime pricing",
                                            "So, what now?", "decide", "quit"])
            m.run(topic="Pricing for PDF scanner app")
            names = [n for n, _, _ in m.transcript]
            # round 1: 3 picked + Vikram last
            self.assertEqual(names[:4], ["Arjun", "Sam", "Kabir", "Vikram"])
            # Arjun answers alone
            self.assertEqual(names[4:6], [vm.USER, "Arjun"])
            # plain message -> full round, Vikram last
            self.assertEqual(names[6:11], [vm.USER, "Arjun", "Sam", "Kabir", "Vikram"])
            # "So, ..." is not an address -> full round
            self.assertEqual(names[11:16], [vm.USER, "Arjun", "Sam", "Kabir", "Vikram"])
            # decision used the decide model, was logged once, pipe escaped
            decide_calls = [c for c in m.llm.client.calls if "Moderator" in c["system"]]
            self.assertEqual(len(decide_calls), 1)
            self.assertEqual(decide_calls[0]["model"], vm.DECIDE_MODEL)
            agent_calls = [c for c in m.llm.client.calls if speaker_name(c["system"])]
            self.assertTrue(all(c["model"] == vm.AGENT_MODEL for c in agent_calls))
            text = log.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# Decisions"))
            rows = [l for l in text.splitlines() if l.startswith("| 20")]
            self.assertEqual(len(rows), 1)
            self.assertIn("Run a 48-hour fake-door listing test.", rows[0])
            self.assertIn("Vikram: \\| nobody", rows[0])
            self.assertTrue(rows[0].rstrip().endswith("| voice |"))
            self.assertTrue(any(l.startswith("KILL CRITERIA: <2% CTR") for l in "\n".join(lines).splitlines()))

    def test_address_absent_agent_joins_before_vikram(self):
        m, _ = make_meeting(default_responder(), inputs=["@Leena is SMS permission ok?", "quit"])
        m.run(topic="SMS backup app")
        self.assertEqual(m.transcript[-1][0], "Leena")
        self.assertEqual(m.attendees[-1], "devils-advocate")
        self.assertIn("play-compliance", m.attendees)

    def test_unparseable_decision_not_logged(self):
        with TemporaryDirectory() as d:
            log = Path(d) / "decisions.md"
            m, lines = make_meeting(default_responder(decision="I think you should build it."),
                                    decisions=log, inputs=["fine", "decide", "quit"])
            m.run(topic="x")
            self.assertFalse(log.exists())
            self.assertTrue(any("unparseable" in l for l in lines))

    def test_log_appends_to_existing_file(self):
        with TemporaryDirectory() as d:
            log = Path(d) / "decisions.md"
            log.write_text(vm.LOG_HEADER, encoding="utf-8")
            d1 = {"decision": "a\nb", "owner": "Sam", "deadline": "2026-12-10", "kill_criteria": ["x", "y"],
                  "dissent": "none"}
            vm.log_decision(log, "t1", d1)
            vm.log_decision(log, "t2", d1)
            rows = [l for l in log.read_text().splitlines() if l.startswith("| 20")]
            self.assertEqual(len(rows), 2)
            self.assertIn("| a b |", rows[0])
            self.assertIn("| x; y |", rows[0])
            self.assertEqual(rows[0].count("|") - rows[0].count("\\|"), 9)


class TestCLI(unittest.TestCase):
    def test_check_and_missing_key(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(vm.main(["--check"]), 0)
        self.assertIn("Vikram", buf.getvalue())
        import os
        old = os.environ.pop("ANTHROPIC_API_KEY", None)
        try:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(vm.main(["--mute", "--topic", "x"]), 1)
        finally:
            if old:
                os.environ["ANTHROPIC_API_KEY"] = old


if __name__ == "__main__":
    unittest.main()
