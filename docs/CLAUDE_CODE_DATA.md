# Claude Code data on disk

Claude Code keeps session transcripts and other application data under
`~/.claude` until they are older than `cleanupPeriodDays`, then a background
sweep deletes them. The managed settings set that period to ten years (#650,
#662), so the sweep no longer bounds how much of it stays on disk.
`claude-data-disk-check` shows how much there is, by kind, and warns when the
home filesystem runs low (#663). Moving old data off the host is a separate
procedure, still a draft awaiting the owner's approval:
[Archiving old Claude Code data](agents/claude-data-archive.md).

chezmoi installs the check as `~/.local/bin/claude-data-disk-check` on Linux
and macOS. On Linux, a user timer also runs it daily and shows a desktop
notification when free space is low or the check fails; see
[Daily check on Linux](#daily-check-on-linux).

## What it does and does not do

It reports:

- free space on the filesystem that holds the home directory, as a size and a
  percentage of the filesystem;
- the warning threshold, if one is set; and
- for each kind of data below, the total size and the number of files.

Sizes are apparent sizes (the sum of file lengths), not disk blocks.

It reads file metadata only: names, types, and sizes, through `stat`, plus
the output of `df`. It never opens a data file and never prints file
contents. Inside the data directory and the worktree roots it does not follow
symbolic links: a link, whether to a file or to a directory at any depth, is
neither counted nor entered. The data directory and each worktree root are
read where they resolve. A directory it lacks permission to list or enter,
or a file it cannot measure (for example, one whose path is longer than the
system accepts), stops the check with exit status `3` rather than leaving a
smaller total. A file is left out only when its name is gone from its
directory, as when a running session removes it while the check runs. A
worktree can hold directories that your user cannot read, such as those a
rootless container created under another user ID; the check then exits `3`
and names the directory. Fix that directory's permissions (for a rootless
Podman container, through `podman unshare chmod`), or leave out the `--repo`
that holds it. It prints paths under the home directory as `~/…`, even when
the home directory is reached through a link. It changes nothing.

## Usage

```shell
claude-data-disk-check                  # report; no warning
claude-data-disk-check --min-free 50G   # warn below 50 GiB free
claude-data-disk-check --min-free 10%   # warn below 10% of the filesystem free
claude-data-disk-check --repo ~/src/app # also count that repository's worktrees
claude-data-disk-check --bytes          # exact byte counts
```

| Option | Meaning |
|---|---|
| `-m`, `--min-free SIZE` | Warn when free space is below `SIZE`: a whole number of bytes with an optional `K`, `M`, `G`, or `T` suffix (powers of 1024), or a percentage of the filesystem such as `10%`. |
| `-r`, `--repo DIR` | Also count the worktrees under `DIR/.claude/worktrees`, with `DIR` resolved as the system resolves it, so `..` after a link leads where the link leads. Repeat for each repository. |
| `-b`, `--bytes` | Print exact byte counts instead of rounded binary units. |
| `-h`, `--help` | Show help. |

The owner sets the threshold. `CLAUDE_DATA_MIN_FREE` gives a default for
`--min-free`, and the option overrides it; an empty `--min-free` is a usage
error, and an empty `CLAUDE_DATA_MIN_FREE` means no threshold. With neither,
the check reports and never warns. The daily timer passes its own threshold; a
check you run by hand has none unless you give one. `CLAUDE_CONFIG_DIR`, the
variable Claude Code itself reads, moves the data directory; the default is
`~/.claude`. The check takes `CLAUDE_CONFIG_DIR` and `HOME` as Claude Code
does, with `..` dropped as text, so `<link>/..` names the directory that holds
the link; unlike `--repo`, they do not follow the link before `..`.

Exit status: `0` when free space is at or above the threshold or no threshold
is set, `1` when it is below (with a warning on standard error), `2` for a
usage error, and `3` for any other failure, such as free space that cannot be
read, a `HOME` that is not a directory, data that cannot be read, or output
that cannot be written. When free space was read and is below the threshold
but Claude Code data then cannot be read, the check still exits `3`, and
prints the warning on standard error after the failure's cause. Free space can
be negative when blocks reserved for the superuser are in use; it is reported
as such, and it is below any threshold.

## Daily check on Linux

chezmoi installs `claude-data-disk-check.timer`, a systemd user timer that
runs `claude-data-disk-check.service` once a day, and enables it under
`graphical-session.target`, so it runs while you are logged in to the desktop
and stops when you log out. A running user manager does not start a newly
enabled unit, so after an apply chezmoi runs a script that reloads the units
and starts the timer if the desktop session is running; otherwise the next
login starts it. The script counts the session as ending once a stop of
`graphical-session.target` is queued, because the target stays active until
the units ordered after it have stopped. If the session ends, or its stop is
queued, as the script starts the timer, the script stops the timer again, and
the next login starts it. If a new login starts the session in the moment
between that check and the stop, the stop applies to the new session's timer
too, and it waits for the login after; `systemctl --user start
claude-data-disk-check.timer` starts it sooner.
If the script cannot reach the user manager at all, it
reloads nothing, and the timer starts after a later apply that reaches it, or
after the user manager restarts (at a reboot, or when your last login session
ends, on a host without lingering) and the desktop session starts. After the
first apply that brings the timer, confirm it with
`systemctl --user list-timers claude-data-disk-check.timer`, which shows the
next run. The timer is persistent: a run missed while the machine was off or
you were logged out happens at your next desktop login, not at boot, when no
desktop could show the warning. The service runs
`~/.local/bin/claude-data-disk-check-notify`, which runs the check with
`--min-free 50000000000`. The service runs at the lowest CPU and I/O
priority.

The threshold is 50 GB, written in bytes. The check reads a `G` suffix as a
power of 1024, so `--min-free 50G` would mean 50 GiB, about 53.7 GB. The
check prints sizes in binary units, so the warning names the threshold as
46.6 GiB.

The notifier shows a critical desktop notification through `notify-send`:

- **Low disk space for Claude Code data** when the check warns (exit `1`),
  with the warning text, or when it fails after finding free space below the
  threshold (exit `3`), with the warning text and the failure's cause; and
- **Claude Code disk check failed** when the check fails for any other
  reason (a usage error, unreadable data, a missing check, or a signal), with
  the first line of its error output.

The check's output goes to the journal either way:

```shell
journalctl --user -u claude-data-disk-check
systemctl --user list-timers claude-data-disk-check.timer
systemctl --user start claude-data-disk-check.service   # run it now
```

A run that catches up at login can start before the desktop's notification
service is up, so the notifier retries a warning that it cannot show: up to
ten attempts, 30 seconds apart. A failure notification is shown once and not
retried.

The service counts a warning as success, so only a real failure marks the
unit failed. A warning that still cannot be shown, because `notify-send` is
missing or keeps failing, exits `4` and marks the unit failed too, with the
warning kept in the journal.

macOS is left out. Scheduling there would need a launchd agent and a
different notifier, and nothing in this repository runs one for this check;
run the check by hand.

## Kinds

This table owns the mapping from kinds to paths; the check follows it, and
the two change together. The paths come from the Claude Code documentation:
[Explore the `.claude` directory](https://code.claude.com/docs/en/claude-directory),
sections "Cleaned up automatically" and "Clear local data", and
[Clean up subagent and background-session worktrees](https://code.claude.com/docs/en/worktrees#clean-up-subagent-and-background-session-worktrees),
both read on 2026-12-10. They were checked against a listing of directory
names on the dotfiles host; no file there was opened.

| Kind | Paths (in the data directory unless the row says otherwise) | Contents |
|---|---|---|
| `transcripts` | `projects/<project>/<session>.jsonl`, the set-aside `….orphaned-….jsonl` and `….jsonl.superseded-…` copies, and everything in `projects/<project>/<session>/` except `tool-results/` and `mcp-tasks/` | Session transcripts, set-aside transcripts, and subagent transcripts (`subagents/`). The host also keeps workflow files in session directories (`workflows/`), which the documentation does not list; they are counted here. |
| `tool-results` | `projects/<project>/<session>/tool-results/` | Large tool outputs and full-size images that MCP tools return. |
| `paste-cache` | `paste-cache/` | Contents of large pastes, in plaintext. |
| `uploads` | `uploads/<session>/` | Files and photos attached from the web or mobile app to a Remote Control session. |
| `file-history` | `file-history/<session>/` | Pre-edit snapshots of files Claude changed, for checkpoint restore. |
| `claude-json-backups` | `backups/` | Earlier copies of `~/.claude.json`. |
| `debug-logs` | `debug/` | Per-session debug logs, written only while debug logging is on. |
| `plans` | `plans/` | Plan files written in plan mode. |
| `shell-snapshots` | `shell-snapshots/` | The shell aliases, functions, and options the Bash tool applies. Removed on clean exit; the sweep clears leftovers. |
| `worktrees` | `~/.claude/worktrees`, and `<repo>/.claude/worktrees` for each `--repo` | Worktrees Claude Code created for subagents and background sessions. Orphaned ones are a subset; the check cannot tell them apart by metadata, so it counts every worktree under those roots. |
| `other` | `projects/<project>/<session>/mcp-tasks/`, `child-logs/` (always in `~/.claude`, even when `CLAUDE_CONFIG_DIR` is set), `image-cache/`, `dev-mods/`, `session-env/`, `tasks/`, `feedback-bundles/`, `feedback/drafts/`, `usage-data/`, `skills/.trash/`, `plugins/.trash/`, `plugins/data/.set-aside/`, `plugins/mcpb/`, `plugins/installed_plugins.set-aside.<date>.<hash>.json`, `plugins/installed_plugins.unreadable.<date>.<hash>.kept`, and the legacy `todos/`, `statsig/`, and `logs/` | The rest of what the documentation says the sweep deletes in the data directory. Images that current versions save under the temporary directory are outside it and not counted. |

Worktrees live in each repository, not in the data directory, so the check
finds them only under the roots it is given. `~/.claude/worktrees` is always
counted: it is where worktrees of a repository rooted at the home directory
go, and the dotfiles host keeps per-project worktree folders there.

Not counted, because the sweep does not delete them: a project's auto memory
(`projects/<project>/memory/`), `sessions/`, `history.jsonl`, settings,
credentials, synced skills, and installed plugins and their install record,
apart from the plugin and skill paths in the `other` row.

## Tests

`tests/claude-data-disk-check.zsh` runs the check against fabricated data in
a scratch home, in the `shell-bindings` CI group on Linux and macOS.
`tests/claude-data-disk-check-notify.zsh` runs the notifier with a fake check
and a fake `notify-send`, then once with the real check against an empty
scratch home. It also checks the service and timer settings above, and runs
the start script against a fake `systemctl`. It runs in the same group.
`tests/platform-portability.zsh` keeps the notifier, the units, and the start
script out of the macOS deployment.
