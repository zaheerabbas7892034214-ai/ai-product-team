#!/usr/bin/env python3
"""Voice meeting room: The founder + AI Android team, spoken aloud.

Personas are loaded from .claude/agents/*.md (single source of truth).
Run:  python voice_meeting.py            (voice)
      python voice_meeting.py --mute     (text only, no mic, no audio)
      python voice_meeting.py --check    (validate personas/voices, no API)
"""
from __future__ import annotations

import argparse
import asyncio
import atexit
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AGENT_MODEL = os.environ.get("AGENT_MODEL", "claude-haiku-5-5")
DECIDE_MODEL = os.environ.get("DECIDE_MODEL", "claude-sonnet-5-5")
STT_LANG = os.environ.get("STT_LANG", "en-IN")
USER = os.environ.get("MEETING_USER", "Founder")
DEVIL = "devils-advocate"
MAX_WORDS = 90
MAX_ATTENDEES = 4  # excluding Vikram
MIN_ATTENDEES = 3

VOICES = {
    "market-researcher": "en-IN-NeerjaNeural",
    "product-strategist": "en-US-ChristopherNeural",
    "architect": "en-IN-PrabhatNeural",
    "android-dev": "en-AU-WilliamNeural",
    "ux-reviewer": "en-GB-SoniaNeural",
    "qa-tester": "en-GB-RyanNeural",
    "play-compliance": "en-AU-NatashaNeural",
    "devils-advocate": "en-US-GuyNeural",
    "growth-marketer": "en-US-JennyNeural",
}
MODERATOR_VOICE = os.environ.get("VOICE_MODERATOR", "en-US-AriaNeural")
FALLBACK_VOICE_POOL = ["en-US-EmmaNeural", "en-GB-LibbyNeural", "en-IN-NeerjaNeural", "en-AU-NatashaNeural"]

DEFAULT_ORDER = ["product-strategist", "market-researcher", "architect", "android-dev",
                 "ux-reviewer", "qa-tester", "play-compliance", "growth-marketer"]
KEYWORDS = {
    "market-researcher": ["market", "niche", "competitor", "keyword", "aso", "idea", "demand",
                          "download", "install", "play store", "listing", "audience"],
    "product-strategist": ["mvp", "scope", "pricing", "price", "paywall", "monetiz", "subscription",
                           "feature", "metric", "retention", "freemium", "revenue", "trial"],
    "architect": ["architecture", "room", "hilt", "compose", "kotlin", "database", "sync", "mvvm",
                  "backend", "api", "stack", "migrat", "java"],
    "android-dev": ["implement", "build", "code", "estimate", "hours", "bug", "refactor", "widget"],
    "ux-reviewer": ["ux", "onboarding", "design", "screen", "ui", "accessib", "flow", "taps"],
    "qa-tester": ["test", "crash", "qa", "offline", "process death", "anr", "billing state"],
    "growth-marketer": ["marketing", "aso", "launch", "channel", "users", "installs", "reddit", "promot",
                        "growth", "conversion", "screenshots", "revenue"],
    "play-compliance": ["policy", "permission", "data safety", "compliance", "privacy", "launch",
                        "release", "ads", "gdpr", "rejected", "suspend"],
}


# --------------------------------------------------------------------------- personas
@dataclass
class Agent:
    key: str
    name: str
    role: str
    description: str
    persona: str
    voice: str


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    text = text.lstrip("﻿")
    m = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n?(.*)$", text, re.S)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "\t", "#")):
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, m.group(2).strip()


def load_agents(agents_dir: Path) -> dict[str, Agent]:
    agents: dict[str, Agent] = {}
    files = sorted(Path(agents_dir).glob("*.md"))
    if not files:
        raise SystemExit(f"No agent files found in {agents_dir}")
    for i, f in enumerate(files):
        meta, body = _parse_frontmatter(f.read_text(encoding="utf-8"))
        key = meta.get("name") or f.stem
        m = re.search(r"You are (\w+), (?:the |an? )?([^.\n]+)\.", body)
        name = m.group(1) if m else key.split("-")[0].title()
        role = m.group(2).strip() if m else key.replace("-", " ")
        env_voice = os.environ.get("VOICE_" + key.upper().replace("-", "_"))
        voice = env_voice or VOICES.get(key) or FALLBACK_VOICE_POOL[i % len(FALLBACK_VOICE_POOL)]
        agents[key] = Agent(key, name, role, meta.get("description", ""), body, voice)
    return agents


def resolve_key(token: str, agents: dict[str, Agent]) -> str | None:
    t = token.strip().lstrip("@").lower()
    if t in agents:
        return t
    for a in agents.values():
        if a.name.lower() == t:
            return a.key
    return None


def parse_address(text: str, agents: dict[str, Agent]) -> str | None:
    """'@Arjun ...' anywhere, or 'Arjun, ...' / 'Hey Arjun: ...' at the start. Else None."""
    for m in re.finditer(r"(?<![\w@.])@([A-Za-z][\w-]*)", text):
        k = resolve_key(m.group(1), agents)
        if k:
            return k
    m = re.match(r"\s*(?:(?:hey|ok|okay|so)\s+)?([A-Za-z][\w-]*)\s*[,:]", text, re.I)
    if m:
        return resolve_key(m.group(1), agents)
    return None


# --------------------------------------------------------------------------- text utils
def clean_spoken(text: str, name: str = "", max_words: int = MAX_WORDS) -> str:
    t = re.sub(r"```.*?```", " ", text, flags=re.S)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)              # links
    if name:                                                    # "**Nora (role):**" / "Nora:"
        t = re.sub(rf"^\s*\**\s*{re.escape(name)}\b[^:\n]{{0,40}}:\s*\**\s*", "", t, flags=re.I)
    t = re.sub(r"(?m)^\s*(?:[-*+•]|\d+[.)])\s+", "", t)          # bullets
    t = re.sub(r"(?m)^\s*#+\s*", "", t)                         # headings
    t = re.sub(r"[*_`#>|~]+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    words = t.split()
    if len(words) > max_words:
        cut = " ".join(words[:max_words])
        end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
        t = cut[: end + 1] if end > len(cut) * 0.5 else cut.rstrip(",;:") + "."
    return t


def parse_json_obj(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I)
    for candidate in (text,):
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        s, e = text.find(open_c), text.rfind(close_c)
        if s != -1 and e > s:
            try:
                return json.loads(text[s : e + 1])
            except json.JSONDecodeError:
                continue
    return None


# --------------------------------------------------------------------------- LLM
class LLM:
    def __init__(self, client=None):
        if client is None:
            import anthropic  # lazy: tests inject a mock
            client = anthropic.Anthropic()
        self.client = client

    def ask(self, model: str, system: str, user: str, max_tokens: int = 300) -> str:
        resp = self.client.messages.create(
            model=model, max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(getattr(b, "text", "") for b in resp.content
                       if getattr(b, "type", "text") == "text").strip()


def fallback_attendees(topic: str, agents: dict[str, Agent]) -> list[str]:
    low = topic.lower()
    order = [k for k in DEFAULT_ORDER if k in agents] + \
            [k for k in agents if k not in DEFAULT_ORDER and k != DEVIL]
    score = {k: sum(w in low for w in KEYWORDS.get(k, [])) for k in order}
    ranked = sorted(order, key=lambda k: (-score[k], order.index(k)))
    picked = ranked[:MIN_ATTENDEES]
    if len(ranked) > MIN_ATTENDEES and score[ranked[MIN_ATTENDEES]] > 0:
        picked.append(ranked[MIN_ATTENDEES])
    return picked


def pick_attendees(llm: LLM, topic: str, agents: dict[str, Agent], out=print) -> list[str]:
    roster = "\n".join(f"- {a.key}: {a.name}, {a.description}" for a in agents.values() if a.key != DEVIL)
    system = "You pick meeting attendees. Reply with JSON only, no prose."
    user = (f"Topic: {topic}\n\nTeam:\n{roster}\n\n"
            f'Return ONLY {{"attendees": ["key", ...]}} with the {MIN_ATTENDEES} or {MAX_ATTENDEES} '
            f"most relevant keys from the list, most relevant first. Do not include {DEVIL}.")
    picked: list[str] = []
    try:
        data = parse_json_obj(llm.ask(AGENT_MODEL, system, user, max_tokens=120))
        items = data.get("attendees") if isinstance(data, dict) else data
        if isinstance(items, list):
            for it in items:
                k = resolve_key(it, agents) if isinstance(it, str) else None
                if k and k != DEVIL and k not in picked:
                    picked.append(k)
    except Exception as e:  # network/API/parse: fall back
        out(f"[attendee pick failed, using fallback: {e}]")
    picked = picked[:MAX_ATTENDEES]
    if len(picked) < MIN_ATTENDEES:
        for k in fallback_attendees(topic, agents):
            if len(picked) >= MIN_ATTENDEES:
                break
            if k not in picked:
                picked.append(k)
    if DEVIL in agents:
        picked.append(DEVIL)
    return picked


# --------------------------------------------------------------------------- audio
class Speaker:
    """TTS via edge-tts, playback via pygame.mixer. Ctrl+C skips the current clip."""

    def __init__(self, mute: bool = False, out=print):
        self.mute, self.out = mute, out
        self.skip = threading.Event()
        self.tmpdir = None
        if not mute:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame
            pygame.mixer.init()
            self._music = pygame.mixer.music
            self.tmpdir = tempfile.mkdtemp(prefix="voicemeeting_")
            atexit.register(self.close)

    def prepare(self, text: str, voice: str) -> str | None:
        """Synthesize to a unique temp mp3. Safe to call from a worker thread."""
        if self.mute or not text:
            return None
        import edge_tts
        fd, path = tempfile.mkstemp(suffix=".mp3", dir=self.tmpdir)
        os.close(fd)
        for v in dict.fromkeys([voice, MODERATOR_VOICE]):
            try:
                asyncio.run(edge_tts.Communicate(text, v).save(path))
                if os.path.getsize(path) > 0:
                    return path
            except Exception as e:
                self.out(f"[tts failed for {v}: {e}]")
        self._remove(path)
        return None

    def play(self, path: str | None) -> bool:
        """Blocks until done. Returns True if skipped with Ctrl+C."""
        if not path:
            return False
        self.skip.clear()
        t = threading.Thread(target=self._worker, args=(path,), daemon=True)
        t.start()
        skipped = False
        while t.is_alive():
            try:
                t.join(0.1)
            except KeyboardInterrupt:
                self.skip.set()
                skipped = True
                self.out("  [skipped]")
        self._remove(path)
        return skipped

    def _worker(self, path: str):
        m = self._music
        try:
            m.load(path)
            m.play()
            while m.get_busy():
                if self.skip.is_set():
                    m.stop()
                    break
                time.sleep(0.05)
        except Exception as e:
            self.out(f"[playback failed: {e}]")
        finally:
            try:
                m.unload()  # release Windows file lock before delete
            except Exception:
                pass

    def say(self, text: str, voice: str = MODERATOR_VOICE):
        self.play(self.prepare(text, voice))

    @staticmethod
    def _remove(path):
        for _ in range(5):
            try:
                os.remove(path)
                return
            except FileNotFoundError:
                return
            except OSError:
                time.sleep(0.1)

    def close(self):
        if self.tmpdir:
            shutil.rmtree(self.tmpdir, ignore_errors=True)
            self.tmpdir = None


def listen(lang: str = STT_LANG, out=print) -> str:
    """Record until silence, transcribe with Google Web Speech. Returns '' on failure."""
    try:
        import numpy as np
        import sounddevice as sd
        import speech_recognition as sr
    except Exception as e:
        out(f"[mic unavailable: {e}. Type instead.]")
        return ""
    rate, block_s = 16000, 0.05
    block = int(rate * block_s)
    rms = lambda d: float(np.sqrt(np.mean(d.astype(np.float32) ** 2)))
    dev = os.environ.get("MIC_DEVICE") or None
    if dev and dev.isdigit():
        dev = int(dev)
    min_level = float(os.environ.get("MIC_MIN_LEVEL", "300"))
    try:
        with sd.InputStream(samplerate=rate, channels=1, dtype="int16", blocksize=block, device=dev) as stream:
            ambient = [rms(stream.read(block)[0]) for _ in range(int(0.7 / block_s))]
            threshold = max(float(np.median(ambient)) * 2.5, min_level)
            out("  Listening... (stop talking to finish)")
            pre = deque(maxlen=8)
            frames, started, silent, t0 = [], False, 0, time.time()
            while True:
                data = stream.read(block)[0].copy()
                loud = rms(data) > threshold
                if not started:
                    pre.append(data)
                    if loud:
                        started, frames = True, list(pre)
                    elif time.time() - t0 > 8:
                        out("  [heard nothing]")
                        return ""
                    continue
                frames.append(data)
                silent = 0 if loud else silent + 1
                if silent * block_s >= 1.2 or time.time() - t0 > 45:
                    break
    except Exception as e:
        out(f"[mic error: {e}]")
        return ""
    audio = sr.AudioData(np.concatenate(frames).tobytes(), rate, 2)
    try:
        return sr.Recognizer().recognize_google(audio, language=lang)
    except sr.UnknownValueError:
        out("  [could not understand]")
    except sr.RequestError as e:
        out(f"  [speech service error: {e}]")
    return ""


# --------------------------------------------------------------------------- decisions
DECISION_KEYS = ["decision", "owner", "deadline", "kill_criteria", "dissent"]
LOG_HEADER = ("# Decisions\n\n| Date | Topic | Decision | Owner | Deadline | Kill criteria | Dissent | Source |\n"
              "|---|---|---|---|---|---|---|---|\n")


def _flat(v) -> str:
    if isinstance(v, list):
        v = "; ".join(map(str, v))
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def _cell(v) -> str:
    return _flat(v).replace("|", "\\|")


def log_decision(path: Path, topic: str, d: dict, source: str = "voice", today: dt.date | None = None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or not path.read_text(encoding="utf-8").strip():
        path.write_text(LOG_HEADER, encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    row = "| " + " | ".join(_cell(x) for x in [(today or dt.date.today()).isoformat(), topic,
                                                  *[d.get(k) for k in DECISION_KEYS], source]) + " |\n"
    with path.open("a", encoding="utf-8") as f:
        if not text.endswith("\n"):
            f.write("\n")
        f.write(row)
    return row


# --------------------------------------------------------------------------- meeting
SPOKEN_RULES = """
VOICE MEETING RULES (override any conflicting rule above):
You are in a live voice meeting with {user}, a solo Android developer who makes the final call, and your colleagues. Your words are converted to speech.
- Plain spoken English only: no markdown, no lists, no headings, no emojis, no stage directions, no name prefix.
- Maximum {max_words} words.
- First person. Address {user} and colleagues by first name.
- One blunt position. Say "assumption" before any guess.
- At most one question to {user}. No flattery, no filler, do not repeat others.
"""


class Meeting:
    def __init__(self, llm: LLM, agents: dict[str, Agent], speaker: Speaker, input_fn=input,
                 decisions_path: Path = ROOT / "docs" / "decisions.md", mute: bool = False, out=print,
                 listen_fn=listen):
        self.llm, self.agents, self.speaker = llm, agents, speaker
        self.input_fn, self.decisions_path, self.mute, self.out = input_fn, Path(decisions_path), mute, out
        self.listen_fn = listen_fn
        self.topic = ""
        self.attendees: list[str] = []
        self.transcript: list[tuple[str, str, str]] = []  # (name, role, text)
        self.user_spoke = False

    # ---- helpers
    def add(self, name: str, role: str, text: str):
        self.transcript.append((name, role, text))
        self.out(f"\n{name} ({role}): {text}")

    def moderator(self, text: str):
        self.out(f"\nModerator: {text}")
        self.speaker.say(text, MODERATOR_VOICE)

    def _ordered(self, keys):
        keys = list(dict.fromkeys(keys))
        return [k for k in keys if k != DEVIL] + ([DEVIL] if DEVIL in keys else [])

    def _transcript_text(self, snapshot, limit=30):
        lines = [f"{n} ({r}): {t}" for n, r, t in snapshot[-limit:]]
        return "\n".join(lines) or "(nobody has spoken yet)"

    def agent_reply(self, key: str, instruction: str, snapshot) -> str:
        a = self.agents[key]
        names = ", ".join(f"{self.agents[k].name} ({self.agents[k].role})" for k in self.attendees)
        system = a.persona + "\n" + SPOKEN_RULES.format(user=USER, max_words=MAX_WORDS)
        if key == DEVIL:
            system += "- If everyone so far agrees, attack that consensus first.\n"
        user = (f"Meeting topic: {self.topic}\nIn the room: {USER} (decision maker), {names}\n\n"
                f"Transcript so far:\n{self._transcript_text(snapshot)}\n\n{instruction}\n"
                f"Your turn, {a.name}. Speak now.")
        return clean_spoken(self.llm.ask(AGENT_MODEL, system, user, max_tokens=300), a.name)

    def _prepare(self, key, instruction, snapshot):
        a = self.agents[key]
        try:
            text = self.agent_reply(key, instruction, snapshot)
        except Exception as e:
            self.out(f"[{a.name} unavailable: {e}]")
            return None
        if not text:
            return None
        audio = None
        try:
            audio = self.speaker.prepare(text, a.voice)
        except Exception as e:
            self.out(f"[voice failed for {a.name}: {e}]")
        return key, text, audio

    def _wait(self, fut):
        skipped = False
        while True:
            try:
                res = fut.result(timeout=0.2)
                break
            except FutureTimeout:
                continue
            except KeyboardInterrupt:
                skipped = True
                self.out("  [skipping next speaker]")
        if skipped and res:
            if res[2]:
                Speaker._remove(res[2])
            return None
        return res

    def run_round(self, keys: list[str], instruction: str):
        """Sequential turns; agent i+1 is generated (text + audio) while agent i is speaking."""
        if not keys:
            return
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(self._prepare, keys[0], instruction, list(self.transcript))
            for i in range(len(keys)):
                res = self._wait(fut)
                if res:
                    key, text, _ = res
                    a = self.agents[key]
                    self.add(a.name, a.role, text)  # next speaker sees this turn
                if i + 1 < len(keys):
                    fut = pool.submit(self._prepare, keys[i + 1], instruction, list(self.transcript))
                if res:
                    self.speaker.play(res[2])

    def get_input(self) -> str | None:
        for _ in range(20):
            try:
                hint = "type" if self.mute else "type, or Enter to speak"
                msg = self.input_fn(f"\nYour move ({hint}; 'decide' / 'quit'): ")
            except (EOFError, KeyboardInterrupt):
                return None
            if msg is None:
                return None
            msg = msg.strip()
            if msg:
                return msg
            if not self.mute:
                try:
                    msg = (self.listen_fn(STT_LANG, self.out) or "").strip()
                except KeyboardInterrupt:
                    self.out("  [listening cancelled]")
                    continue
                if msg:
                    self.out(f"  You said: {msg}")
                    return msg
        return None

    # ---- decision
    def decide(self) -> dict | None:
        names = ", ".join(self.agents[k].name for k in self.attendees)
        system = ("You are the Moderator of a product meeting. Produce the final decision as JSON only.\n"
                  f"Keys: {', '.join(DECISION_KEYS)} (all strings).\n"
                  f"- owner: exactly one of {USER}, {names}.\n"
                  f"- deadline: a concrete date YYYY-MM-DD. Today is {dt.date.today().isoformat()}.\n"
                  "- kill_criteria: a measurable condition that stops the plan.\n"
                  "- dissent: the strongest unresolved objection, with the person's name.\n"
                  "- If the supporting evidence is mostly assumptions (no verified data), the decision MUST be "
                  "the cheapest experiment (48 hours to 1 week) testing the riskiest assumption, not the full build.\n"
                  f"- {USER}'s explicit statements and overrules take priority over agents.\n"
                  "- Plain text values, one or two sentences each.")
        user = f"Topic: {self.topic}\n\nTranscript:\n{self._transcript_text(self.transcript, limit=80)}"
        try:
            raw = self.llm.ask(DECIDE_MODEL, system, user, max_tokens=600)
        except Exception as e:
            self.out(f"[decision failed: {e}]")
            return None
        data = parse_json_obj(raw)
        if not isinstance(data, dict) or not str(data.get("decision", "")).strip():
            self.out(f"[decision output unparseable, not logged]\n{raw[:400]}")
            return None
        d = {k: _flat(data.get(k)) or "none" for k in DECISION_KEYS}
        self.out("\n" + "\n".join(f"{k.replace('_', ' ').upper()}: {d[k]}" for k in DECISION_KEYS))
        log_decision(self.decisions_path, self.topic, d)
        self.out(f"  [logged to {self.decisions_path}]")
        self.speaker.say(f"Decision: {d['decision']} Owner: {d['owner']}. Deadline: {d['deadline']}. "
                         f"Kill criteria: {d['kill_criteria']} Dissent: {d['dissent']}", MODERATOR_VOICE)
        return d

    # ---- main loop
    def run(self, topic: str | None = None):
        if not topic:
            self.moderator(f"Moderator here, {USER}. What's the topic?")
            topic = self.get_input()
            if not topic or topic.lower() in ("quit", "exit"):
                return
        self.topic = topic
        self.attendees = self._ordered(pick_attendees(self.llm, topic, self.agents, self.out))
        self.moderator("Attending: " + ", ".join(f"{self.agents[k].name} the {self.agents[k].role}"
                                                  for k in self.attendees) + ".")
        self.run_round(self.attendees, f"Open the meeting with your position on the topic. "
                                       f"React to anyone who spoke before you.")
        while True:
            msg = self.get_input()
            if msg is None:
                break
            cmd = msg.lower().strip(" .!")
            if cmd in ("quit", "exit", "bye"):
                break
            if cmd == "decide":
                if not self.user_spoke and not self.transcript:
                    self.out("[nothing to decide yet]")
                    continue
                self.decide()
                self.out("\n(Keep talking, give a new instruction, or 'quit'.)")
                continue
            self.user_spoke = True
            self.transcript.append((USER, "decision maker", msg))
            key = parse_address(msg, self.agents)
            if key:
                if key not in self.attendees:
                    self.attendees = self._ordered(self.attendees + [key])
                self.run_round([key], f"{USER} addressed you directly. Answer {USER}'s last message.")
            else:
                self.run_round(self.attendees, f"React to {USER}'s last message and to each other by name. "
                                               f"Change your position only if given a reason.")
        self.moderator("Meeting closed.")


# --------------------------------------------------------------------------- entry
def main(argv=None):
    p = argparse.ArgumentParser(description="Voice meeting room with an AI Android team.")
    p.add_argument("--mute", action="store_true", help="text only: no TTS, no mic")
    p.add_argument("--topic", help="skip the topic prompt")
    p.add_argument("--agents-dir", default=str(ROOT / ".claude" / "agents"))
    p.add_argument("--decisions", default=str(ROOT / "docs" / "decisions.md"))
    p.add_argument("--check", action="store_true", help="validate personas and exit (no API)")
    args = p.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    agents = load_agents(Path(args.agents_dir))
    if args.check:
        for a in agents.values():
            print(f"{a.key:20} {a.name:8} {a.role:28} {a.voice}")
        print(f"moderator{'':11} {'':8} {'':28} {MODERATOR_VOICE}")
        return 0
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set. Run:  setx ANTHROPIC_API_KEY \"sk-ant-...\"  then open a NEW terminal.")
        return 1
    speaker = Speaker(mute=args.mute)
    print(f"Agents: {AGENT_MODEL} | Decisions: {DECIDE_MODEL} | Ctrl+C skips the current speaker.")
    try:
        Meeting(LLM(), agents, speaker, decisions_path=Path(args.decisions), mute=args.mute).run(args.topic)
    except KeyboardInterrupt:
        print("\n[exit]")
    finally:
        speaker.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
