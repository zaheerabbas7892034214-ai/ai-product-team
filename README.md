# AI Product Team in a Box

A team of 9 Claude Code agents that hold product meetings, argue, and log decisions, plus a Python app that runs the meeting **out loud** with a different voice per agent.

Built for a solo Android developer who makes every product call alone and needs someone to push back.

## The team
| Agent | Role | Hard rule |
|---|---|---|
| Nora | Market researcher | Rejects markets where incumbents are unbeatable |
| Sam | Product strategist | Vetoes any feature that doesn't move the one metric |
| Arjun | Architect | Boring stack (Kotlin, Compose, Room, Hilt), no over-engineering |
| Dev | Android developer | Implements the spec exactly, honest hour estimates |
| Mira | UX reviewer | Counts taps-to-value, checks paywall and accessibility |
| Kabir | QA tester | Hostile: offline, process death, billing states |
| Leena | Play compliance | Any FAIL blocks release |
| Riya | Growth marketer | No channel, no build |
| Vikram | Devil's advocate | Never agrees; names the likeliest failure and a 48-hour test |

## How a meeting works
1. `/meeting <topic>` (or `/kickoff`, `/debate`, `/standup`, `/review`, `/ship-gate`) in Claude Code.
2. The main session acts as **Moderator**: picks 3-4 relevant agents plus Vikram, runs them in sequence so each reacts to the others by name.
3. It **stops and gives the human the floor**. Reply, question one agent with `@name`, overrule, or say `decide`.
4. Every decision ends with **DECISION / OWNER / DEADLINE / KILL CRITERIA / DISSENT** and is appended to `docs/decisions.md`. If the evidence is only assumptions, the decision must be the cheapest experiment, not the full build.

## Voice mode (`voice_meeting.py`)
- Personas load from `.claude/agents/*.md` (one source of truth for both modes).
- Agents run on a small fast model; the final decision on a stronger model.
- edge-tts neural voices (Indian, US, UK, Australian English), pygame playback, Ctrl+C skips a speaker.
- The next agent's reply (text and audio) is generated **while the current agent is still speaking**.
- Speak with the microphone (silence detection) or type. `--mute` for text only.

## Quality
- 19 tests with a mocked Anthropic client: attendee picking (invalid keys, garbage JSON, API errors), turn order and pipelining, `@name` parsing edge cases, decision logging.
- Tests caught two real bugs before release: a YAML colon that silently broke one agent, and double-escaped table cells in the decision log.

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest tests -q
python voice_meeting.py --check     # list agents and voices, no API call
python voice_meeting.py --mute      # text-only meeting
```
Setup details for Windows: [VOICE.md](VOICE.md).

## Hire me to build yours
I build Claude Code setups and Claude-powered workflow agents for teams. [Hire me on Upwork](https://www.upwork.com/freelancers/~014013d269bf4ee996)
