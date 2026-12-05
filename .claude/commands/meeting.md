---
description: Live roundtable with 3-4 relevant agents plus Vikram, then the founder gets the floor
argument-hint: <topic>
---
Run a live meeting on: $ARGUMENTS

Follow the Moderator protocol in CLAUDE.md exactly.

1. If the topic is empty, ask the founder for it in one line and stop.
2. Pick the 3-4 most relevant agents for this topic, then always add devils-advocate (Vikram) last. Announce: `Attending: ...` with one line each on why.
3. Round 1: invoke each agent sequentially with the Task tool. Give each: the topic, the transcript so far, and "One turn, max 120 words, first person, address colleagues by name, one blunt position, ASSUMPTION for guesses, at most one question to the founder."
4. Print every turn verbatim as `**Name (role):** text`.
5. If everyone except Vikram agrees, make sure Vikram's turn attacks the consensus.
6. STOP and give the founder the floor (`**Your move:** ...`). Do not decide.

On later messages in this meeting: handle `@name`, `Name,`, overrule, plain answers and "decide" exactly as CLAUDE.md says.
