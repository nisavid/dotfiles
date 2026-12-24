# Auto-fix on Pull Requests

Auto-fix is Claude Desktop's per-PR monitor switch (Claude Code only).

- **Standing grant:** Turn Auto-fix on immediately for pull requests you or your subagent open in Ivan-owned repositories (bind first if needed). Never bypass an approval prompt; if declined or failed, leave it off and report. In other repositories, offer it and wait. Keep GitHub auto-merge off unless Ivan asks for it.
- **Leave off:** Pull requests opened by another session, harness, or bot (unless handed off); during any pull request or branch hold; and in terminal or headless sessions without a monitor tool (report it and never run `/autofix-pr`).
- **Wake contract and quirks:** Auto-fix wakes only on three events: a failed check, a conflict, or a new bot or collaborator comment. It does not wake when checks pass, the branch falls behind base, a comment is edited, or the acting account comments. Do not poll checks or comments (timers, schedules, and wait commands count as polling). Never end a turn expecting Auto-fix to wake on green or ready: state what will wake you or say plainly that nothing will, and re-read live pull request state (comments and reviews included) before reporting ready or merging. Keep the holding session until close or merge; on handoff, note the pull request is unwatched so one new holder binds it.
