---
description: Release go/no-go gate; any Play compliance FAIL or failing test blocks the release
argument-hint: <version or release notes>
---
Run the ship gate for: $ARGUMENTS

1. Leena: PASS/FAIL/UNKNOWN per item (target SDK, each permission, Data Safety vs actual SDKs, Play Billing, privacy policy, listing claims). UNKNOWN counts as FAIL.
2. Kabir: run `./gradlew test lint` (and `connectedAndroidTest` if a device is attached) and report real output; then list untested billing states, offline and process-death paths.
3. Mira: onboarding and paywall (close button, restore purchases, price clarity, taps-to-value).
4. Sam: is the ONE traction metric instrumented and measurable from day 1? Yes/no.
5. Vikram: last; likeliest post-launch failure and the 48-hour post-launch check.
6. Print turns verbatim as `**Name (role):** text`, then a Moderator gate table: item | owner | PASS/FAIL.
7. Status is NO-GO if any FAIL exists. Do not soften this.
8. STOP and give the founder the floor. On "decide": GO only if zero FAILs; the founder can overrule a NO-GO only explicitly, and the dissent line must record Leena's or Kabir's objection. Log per CLAUDE.md.
