# Voice Meeting Room: Windows setup

Talk to your AI Android team out loud. Personas come from `.claude/agents/*.md` (edit them there; the voice app and Claude Code share them).

## Install (once)
Python 3.10 to 3.12 recommended (pygame wheels lag new Python releases).
```bat
cd meeting-room
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
setx ANTHROPIC_API_KEY "sk-ant-..."
```
`setx` only affects NEW terminals. Close and reopen, then `.venv\Scripts\activate` again.
If `pip install pygame` fails: `pip install pygame-ce` (same `import pygame`).

## Run
```bat
python voice_meeting.py --check          :: personas + voices, no API call
python voice_meeting.py --mute           :: text only (no TTS, no mic): cheapest way to test
python voice_meeting.py                  :: full voice
python voice_meeting.py --topic "Paywall for my PDF scanner"
python -m pytest tests -q                :: mocked tests, no API key needed (pip install pytest)
```

## In the meeting
| You do | What happens |
|---|---|
| type text + Enter | agents react to you and to each other (new round, Vikram last) |
| Enter on empty line | speak; it stops after ~1.2 s of silence |
| `Arjun, why not Room?` or `@Arjun ...` | only Arjun answers (joins the meeting if absent) |
| `decide` | Moderator (DECIDE_MODEL) speaks DECISION / OWNER / DEADLINE / KILL CRITERIA / DISSENT and appends a row to `docs/decisions.md` |
| Ctrl+C while someone talks | skips that speaker |
| `quit` (or Ctrl+C at the prompt) | exit |

Address detection is strict on purpose: only `@name` anywhere or `Name,` / `Name:` at the very start. "Dev environment is broken" is NOT addressed to Dev.

## Environment variables
| Var | Default | |
|---|---|---|
| ANTHROPIC_API_KEY | (required) | |
| AGENT_MODEL | claude-haiku-5-5 | agent turns + attendee picking |
| DECIDE_MODEL | claude-sonnet-5-5 | final decision |
| STT_LANG | en-IN | Google speech recognition language |
| MIC_DEVICE | system default | input device index or name |
| MIC_MIN_LEVEL | 300 | minimum loudness to count as speech (raise if noise triggers it, lower if it never hears you) |
| VOICE_ARCHITECT, VOICE_QA_TESTER, ..., VOICE_MODERATOR | see `--check` | override any voice, e.g. `set VOICE_ARCHITECT=en-IN-PrabhatNeural` |
| MEETING_USER | Founder | your name in prompts |

## Needs internet
- Anthropic API (paid).
- edge-tts uses Microsoft's online Edge read-aloud service (free, unofficial, can break or rate-limit). If a voice fails, the app retries with the moderator voice, then falls back to text.
- `recognize_google` uses Google's free Web Speech endpoint (unofficial, rate-limited, sends your audio to Google).

## Mic troubleshooting
1. Windows Settings > Privacy & security > Microphone: turn on "Let desktop apps access your microphone".
2. List devices: `python -c "import sounddevice as sd; print(sd.query_devices())"`, then `set MIC_DEVICE=<index>`.
3. "heard nothing": speak within 8 s, or lower `MIC_MIN_LEVEL` (e.g. 150). Cuts you off mid-sentence or never stops: raise it (e.g. 600) or use a headset.
4. Use headphones. Otherwise the speakers are not recorded (you only speak at your turn), but room echo raises the noise floor.
5. Ctrl+C not skipping: run in Windows Terminal / cmd / PowerShell, not an IDE run console.

## Cost (rough, check current pricing at anthropic.com/pricing)
- Agent turn: ~1-3k input tokens (persona + growing transcript, capped at the last 30 lines) and <=300 output tokens on AGENT_MODEL.
- A round of 4-5 agents: ~5-15k input tokens. A 5-round meeting: ~50-80k input tokens on the small model.
- `decide`: one call, up to ~10k input / 600 output on DECIDE_MODEL.
- TTS and speech recognition: free (see caveats above).
