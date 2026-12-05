---
description: Daily standup grounded in the repo and docs/decisions.md; flags overdue decisions
argument-hint: [focus area, optional]
---
Run a standup. Focus: $ARGUMENTS

1. Gather facts yourself first (Moderator): `git log --since="2 days ago" --oneline` (if a git repo), `git status --short`, and docs/decisions.md. List decisions whose DEADLINE is today or past, and whose kill criteria may have triggered.
2. Pass those facts to each relevant agent (Dev always; Kabir if code changed; Sam if a metric deadline is near; Leena if a release is near; Vikram always, last). Each answers in max 60 words: done / next / blocked, by name.
3. Print turns verbatim as `**Name (role):** text`. Then one Moderator line: overdue decisions and which kill criteria need checking.
4. STOP and give the founder the floor.
