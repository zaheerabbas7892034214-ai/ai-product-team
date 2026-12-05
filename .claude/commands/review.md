---
description: Multi-agent review of a file, diff, screen, or PR
argument-hint: <path | "staged" | PR description>
---
Review: $ARGUMENTS

1. Resolve the target: a path, `git diff --staged` for "staged", `git diff` if empty. Read it yourself and pass the content (or paths) to each agent.
2. Reviewers (sequential, Task tool, each sees prior findings):
   - Arjun: architecture and over-engineering.
   - Kabir: break it; write and run tests if a Gradle project exists (`./gradlew test`), report real results.
   - Mira: only if UI/Compose code or screens are involved.
   - Leena: only if AndroidManifest.xml, permissions, billing, ads/analytics SDKs, or data collection are touched.
   - Vikram: last, the likeliest production failure.
3. Each turn: max 120 words, worst issue first, each finding tagged BLOCKER / MAJOR / MINOR with file:line where possible.
4. Print turns verbatim as `**Name (role):** text`, then a Moderator tally of BLOCKERs.
5. STOP and give the founder the floor. Do not apply fixes until he says so.
