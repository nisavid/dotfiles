# Claude Code data on disk

Claude Code keeps session transcripts and other application data under
`~/.claude` until they are older than `cleanupPeriodDays`, then a background
sweep deletes them. The managed settings set that period to ten years (#650,
#662), so the sweep no longer bounds how much of it stays on disk.
`claude-data-disk-check` shows how much there is, by kind, and warns when the
home filesystem runs low (#663). `claude-helper-transcripts`
[compresses old helper-agent transcripts in place](#compress-old-helper-transcripts)
when you run it (#737). Nothing in this repository moves old data off the
host.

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

## Compress old helper transcripts

`claude-helper-transcripts` compresses old transcripts of helper agents
(subagents) where they are, and puts them back on request. chezmoi installs it
as `~/.local/bin/claude-helper-transcripts` on Linux and macOS. It needs
Python 3 (CI tests 3.12) and `zstd`. `compress` runs only on Linux, where
kernel write leases and atomic no-replace renames guard the file; `dry-run`
(without open-file checks) and `restore` also work on macOS. Nothing runs it on
a schedule.

```shell
claude-helper-transcripts dry-run                    # list what compress would change
claude-helper-transcripts compress                   # compress, up to the size limit
claude-helper-transcripts restore a0123456789abcdef  # put one back, by agent ID or path
claude-helper-transcripts restore --all              # put every compressed one back
```

A session keeps its own history when its helpers are compressed. But Claude
Code cannot send a compressed helper a follow-up: resuming it fails with "No
transcript found for agent ID" and works again after `restore`. Whether the
desktop app's transcript search covers helper transcripts has not been tested.

### What it selects

Only `projects/<project>/<session>/subagents/agent-<id>.jsonl`, beside a main
transcript `projects/<project>/<session>.jsonl`. It never selects a main
transcript, the `.meta.json` and `.prefix.json` files beside a helper
transcript, or anything in `tool-results/`, `workflows/`,
`subagents/workflows/`, or a project's `memory/`. It does not follow symbolic
links when finding or scanning transcripts under the projects folder.

A transcript qualifies when its newest entry is at least 14 days old, by the
entries' top-level `timestamp`. Without any timestamp, the file's modification
time counts. When a line or a timestamp cannot be read, the later of the two
counts. A restored transcript also counts its days from the restore.

It skips a transcript that:

- a process has open;
- a record cites (see [Citations](#citations));
- belongs to a project on hold (see [Projects on hold](#projects-on-hold));
- is a link, or has more than one hard link; or
- would not get smaller.

A run takes the files with the oldest modification time first and stops before
the first one that would take it past its size limit. The limit counts bytes
before compression. A single file larger than the limit is skipped.
`dry-run` applies the same rules, except that it cannot tell which files would
not get smaller. It changes nothing.

### Settings

Each option has an environment variable for its default.

| Option | Variable | Default | Meaning |
|---|---|---|---|
| `--min-age-days N` | `CLAUDE_HELPER_MIN_AGE_DAYS` | `14` | Days since the newest entry, or since a restore. |
| `--max-size SIZE` | `CLAUDE_HELPER_MAX_SIZE` | `1G` | Size limit for one run: a whole number of bytes with an optional `K`, `M`, `G`, or `T` suffix (powers of 1024). |
| `--held-names FILE` | `CLAUDE_HELPER_HELD_NAMES` | `~/.config/claude-data/held-projects` | Names of projects on hold. |
| `--records PATH` | `CLAUDE_HELPER_RECORDS` | see [Citations](#citations) | A file or folder to search for citations, in place of all the defaults. Repeat the option for more; separate paths in the variable with colons. |
| `--app-sessions DIR` | `CLAUDE_HELPER_APP_SESSIONS` | `~/.config/Claude/claude-code-sessions`, or `~/Library/Application Support/Claude/claude-code-sessions` on macOS | The desktop app's session records. |
| `--state-dir DIR` | `CLAUDE_HELPER_STATE_DIR` | `claude-data/helper-transcripts` in `$XDG_STATE_HOME` or `~/.local/state` | Folder of the manifest. It must not be in the projects folder. |
| `-v`, `--verbose` | | | Also name each skipped file. |

`CLAUDE_CONFIG_DIR` moves the data directory, as for the disk check. `restore`
takes only `--state-dir` and either one or more targets or `--all`; it applies
no hold, citation, age, or size rule, because you ask for what to restore.

### Projects on hold

The held-names file is private and local; this repository does not manage it.
Create it before the first run, readable only by you:

```text
# One project name per line. Blank lines and lines starting with # are ignored.
example-project
```

Each line is one whole name: do not add a comment after it, because the
comment would become part of the name and the project would not be held.

Every `dry-run` and `compress` reads it, and stops when it is missing,
unreadable, or empty, or holds only blank lines and comments. To declare that
no project is on hold, make its only name `none`. A line of punctuation alone
also stops the run.

Case does not matter, characters other than letters and digits are dropped
from both ends of a name, and any run of them inside it matches any other run.
So `Example Project` matches `example-project` and `example__project`, but not
`exampleproject`. A name matches anywhere in:

- the project's folder name under `projects/`;
- any `cwd` or `originCwd` in the session's transcripts: the main one and every
  helper's, compressed or not; or
- the `cwd` or `originCwd` of a desktop app session record. This holds the
  session that the record names, and any session that ran in the same `cwd`.

A short name can match more than you mean, which only holds more. The run
stops when the app's records folder is missing or cannot be read, or no record
has a `cwd`; the tool therefore does not work on a host without the desktop
app. If an individual session record cannot be read or parsed (for example,
while being written), the tool retries briefly; if it is still unreadable and
any project is on hold, it skips every transcript whose hold answer could
depend on it and names every unreadable record, rather than treating it as
unheld or stopping the run. Project holds
(the held-names file, the desktop app's session records, and the session's
transcripts) are pre-checked before leasing each qualifying file and
re-checked under the lease before the file is set aside, using the leased
file's `cwd`s read once from its descriptor and reading only the added tail of
a growing transcript when the bytes just before its old end are unchanged. Its
output counts held files but names them only with `--verbose`.

### Citations

By default the tool searches these places, and each run prints them:

- `projects/*/memory/` and `plans/` in the data directory; and
- `~/Documents`.

**Add the other places where you keep reports and records**, such as a
repository's working notes. `--records` replaces the default places, so name
those too. A default place that does not exist is passed over; a place you
name must exist. A place that cannot be read stops the run. Links to folders
inside a place are not followed.

A transcript counts as cited when its name, `agent-<id>`, appears anywhere in
a file there, however the rest of the path is written. The tool cannot tell a
citation from a mechanical listing of many paths, so a listing in a searched
place also keeps every transcript it names. To let those go, move the listing
out of the searched places. The tool's own manifest does not count.

It does not find a citation that gives only the folder, a pattern such as
`agent-*.jsonl`, or the ID without `agent-`, nor one inside a compressed or
encoded file such as a PDF. Session transcripts are not searched by default:
they are history rather than records, and any command output that listed
transcripts would count as a citation. Add the `projects` folder to search
them.

Citations are pre-checked before leasing each qualifying file and re-checked
under the lease before the file is set aside (including default places created
during the run; when `--records` covers the leased file, its mentions come
from the same descriptor read without reopening it). A later `compress` run
does not restore a helper that was already compressed before a citation was
written; use `restore` for that.

### How it avoids losing anything

For each qualifying file, `compress` takes a Linux kernel write lease first
and holds it through every step:

1. skips and reports the file if a `….jsonl.zst` or `….jsonl.original` already
   exists beside it (`compress` never runs on a file that already has both
   forms);
2. opens the original, confirms it is a plain file with one hard link at its
   own name, takes an exclusive write lease (`F_SETLEASE` with `F_WRLCK`) on
   that descriptor, and reads it once through the descriptor to check its age,
   hash it, and read its `cwd`s (and mentions if searched);
3. compresses through the leased descriptor into `….jsonl.zst.partial` (mode
   `0600`), then unpacks that partial and compares it byte-for-byte with the
   original through the same descriptor, polling the lease in short steps and
   stopping `zstd` promptly if another process opens the file (so a resuming
   session waits at most about a second);
4. re-reads citations and project holds under the lease without reopening the
   leased file;
5. flushes the compressed partial, confirms the original name, single hard
   link, and lease, renames the original to `….jsonl.original` without
   replacing anything, waits 0.1 s, confirms the set-aside name, single hard
   link, lease, and absence of a new file under the old name, reads the
   original's owner, permissions, extended attributes, and times once after
   the rename, copies them onto the partial, flushes the partial, publishes it
   as `….jsonl.zst` without replacing anything, and flushes the folder; and
6. writes and flushes `compressed` to `manifest.jsonl`, confirms the lease,
   single hard link, set-aside name, published `.zst` identity, matching
   attributes, and absence of a new file once more, deletes
   `….jsonl.original`, flushes the folder, checks the lease and old name one
   last time, and releases the lease.

If anything is wrong or in doubt before `….jsonl.zst` is published, `compress`
puts `….jsonl.original` back under its old name before releasing the lease
(never replacing another file), deletes its partial, and skips the file (or
reports a problem with exit `1` or stops with exit `3`, depending on the
failure). If it happens after `….jsonl.zst` is published while the original is
still on disk, `compress` puts `….jsonl.original` back before releasing the
lease, drops any POSIX access list on `….jsonl.zst` and sets it to mode `0600`,
records `undone` in `manifest.jsonl` only if `compressed` was already written
and the original was put back, keeps both files, and either reports the file as
a problem with exit `1` (on a per-file failure) or stops with exit `3` (on an
interrupt or I/O error). `compress` never deletes a published `.zst`. An
interrupt after `….jsonl.original` is deleted never changes `….jsonl.zst`'s
mode or access list and leaves the `compressed` entry in place. If another
process creates a new file under the old name while the original is set aside
or just deleted, `compress` touches neither, names both (or all three) files
on standard error, does not count that file as compressed, and exits `1`.

`restore` holds `….jsonl.zst` open throughout. It writes `….jsonl.partial`,
compares its hash with the manifest's current `compressed` entry when one is
present, copies owner, permissions, extended attributes, and modification time
from `….jsonl.zst` (so permissions tightened on `….jsonl.zst` stay tightened on
restore) and access time from the manifest when present, flushes the partial,
writes and flushes `restored` to the manifest, publishes `….jsonl` without
replacing anything, checks the restored file in place (content, attributes, and
same inode), flushes the file and folder, confirms both names still point at
the held files, and only then deletes `….jsonl.zst`. On failure,
`….jsonl.partial` is deleted only while `….jsonl.zst` is still open and still
has its name. Without a current `compressed` manifest entry (for example,
without a manifest, after a `compress` cut off between publishing `.zst` and
updating the manifest, or when retrying a `restore` cut off after writing
`restored`), `zstd`'s own checksum is the check and access time comes from
`….jsonl.zst`. On macOS, extended attributes and access control lists are not
kept.

After a crash, the original always wins. Except in a project on hold (or when
an unreadable app session record leaves the hold unknown), the next run puts
back a set-aside `….jsonl.original` without replacing a new transcript, removes
a partial only while its source file is held open and still has its name (never
deleting a lone partial), and when both `….jsonl` and `….jsonl.zst` exist keeps
both and reports them with exit `1` before applying any other rule. In a
project on hold (or when an unreadable app record leaves the hold unknown), all
three are left untouched, and any set-aside `….jsonl.original` is counted
separately without naming it so you know to run `restore` (which does not check
holds). `restore` settles a `….jsonl` and `….jsonl.zst` pair through held
descriptors: if both hold the same content, it keeps the plain file with its
own attributes (attributes need not match), flushes, records `restored`, and
deletes `….jsonl.zst`. If they differ for any reason, such as a name clash, or
if a set-aside `….jsonl.original` exists beside a new `….jsonl`, the tool keeps
both (and, beside `….jsonl.original`, any `….jsonl.zst` too, plus any partial
on a later run; without `….jsonl.original`, a differing `.zst` pair still has
its partials removed as above), names the pair (`….jsonl` and `….jsonl.zst`, or
`….jsonl` and `….jsonl.original`), and for a differing `.zst` pair `restore`
says which is newer. A clash found while publishing `….jsonl` or `….jsonl.zst`
(unless `….jsonl.original` also clashed) names only `….jsonl` during that run,
and is named in full on the next run (unless skipped for a hold or unknown
hold; `restore` does not check holds and settles the pair if both copies
match). On a later run after an interruption, it also does not name a
`….jsonl.zst` (or partial) that stayed beside `….jsonl.original`, so inspect
the folder before finishing; a later run reports or handles any remaining file
once `….jsonl.original` is gone.

Do not simply pick one and delete the other, and **never** redirect a join onto
`"$X.jsonl"` (`> "$X.jsonl"` empties the file before reading it and loses its
lines). Stop the session first, change into the transcript's `subagents/`
folder, and set `X` to the transcript's base name (for example
`X=agent-a0123456789abcdef`). Inspect both files without modifying them (for
`"$X.jsonl.zst"`, unpack it to `"$X.earlier.jsonl"` first). If `"$X.jsonl"`
already starts with everything in the earlier copy (for example, because
`compress` put the original back after publishing `.zst` or `restore` published
`.jsonl` and the session then appended to it), `"$X.jsonl"` is already complete
and must **not** be joined — remove only the redundant copy. Otherwise, write
the earlier lines followed by the later lines to a new file (adding a newline
between them only when the earlier copy is not empty and lacks a final one),
check that the merged file starts with the earlier copy byte for byte and ends
with the later copy byte for byte, and move it into place before removing the
extra copy; any failure leaves both sources in place. Each block runs in a
subshell with `umask 077` without changing your shell's settings, so every file
it creates has mode `0600` (the mode Claude Code writes transcripts with),
except in a folder with a default POSIX access list, where Linux ignores
`umask`. A failed block can leave `"$X.earlier.jsonl"` or `"$X.merged.jsonl"`
behind; rerunning clears or replaces them, and they can be removed while both
source files are still there.

When `"$X.jsonl"` and `"$X.jsonl.zst"` differ:

```shell
(
  umask 077 &&
  [ -f "$X.jsonl.zst" ] && [ -f "$X.jsonl" ] &&
  rm -f "$X.earlier.jsonl" "$X.merged.jsonl" &&
  zstd -dc "$X.jsonl.zst" > "$X.earlier.jsonl" &&
  if [ ! -s "$X.earlier.jsonl" ] || head -c "$(($(wc -c < "$X.earlier.jsonl")))" "$X.jsonl" | cmp -s "$X.earlier.jsonl" -; then
    rm "$X.earlier.jsonl" && rm "$X.jsonl.zst"
  else
    { cat "$X.earlier.jsonl" && { [ ! -s "$X.earlier.jsonl" ] || [ "$(($(tail -c 1 "$X.earlier.jsonl" | wc -l)))" -eq 1 ] || echo; } && cat "$X.jsonl"; } > "$X.merged.jsonl" &&
      [ "$(($(wc -c < "$X.merged.jsonl")))" -ge "$(($(wc -c < "$X.earlier.jsonl") + $(wc -c < "$X.jsonl")))" ] &&
      head -c "$(($(wc -c < "$X.earlier.jsonl")))" "$X.merged.jsonl" | cmp -s "$X.earlier.jsonl" - &&
      { { [ -f "$X.jsonl" ] && [ ! -s "$X.jsonl" ]; } || tail -c "$(($(wc -c < "$X.jsonl")))" "$X.merged.jsonl" | cmp -s "$X.jsonl" -; } &&
      mv -f "$X.merged.jsonl" "$X.jsonl" &&
      rm "$X.earlier.jsonl" && rm "$X.jsonl.zst"
  fi
)
```

When `"$X.jsonl"` and `"$X.jsonl.original"` both exist (if `"$X.jsonl.zst"`
also stayed behind from the same clash, run the `.jsonl.zst` block afterward):

```shell
(
  umask 077 &&
  [ -f "$X.jsonl.original" ] && [ -f "$X.jsonl" ] &&
  rm -f "$X.merged.jsonl" &&
  if [ ! -s "$X.jsonl.original" ] || head -c "$(($(wc -c < "$X.jsonl.original")))" "$X.jsonl" | cmp -s "$X.jsonl.original" -; then
    rm "$X.jsonl.original"
  else
    { cat "$X.jsonl.original" && { [ ! -s "$X.jsonl.original" ] || [ "$(($(tail -c 1 "$X.jsonl.original" | wc -l)))" -eq 1 ] || echo; } && cat "$X.jsonl"; } > "$X.merged.jsonl" &&
      [ "$(($(wc -c < "$X.merged.jsonl")))" -ge "$(($(wc -c < "$X.jsonl.original") + $(wc -c < "$X.jsonl")))" ] &&
      head -c "$(($(wc -c < "$X.jsonl.original")))" "$X.merged.jsonl" | cmp -s "$X.jsonl.original" - &&
      { { [ -f "$X.jsonl" ] && [ ! -s "$X.jsonl" ]; } || tail -c "$(($(wc -c < "$X.jsonl")))" "$X.merged.jsonl" | cmp -s "$X.jsonl" -; } &&
      mv -f "$X.merged.jsonl" "$X.jsonl" &&
      rm "$X.jsonl.original"
  fi
)
```

Only one run at a time uses a `projects/` folder (shared across `dry-run`,
`compress`, and `restore` via an exclusive `flock` on `projects/`) or writes
a manifest.

`compress` runs only on Linux, where kernel exclusive file leases (`fcntl`
`F_SETLEASE` with `F_WRLCK`) require `/proc/sys/fs/leases-enable` to be
non-zero and setting a transcript aside requires an atomic no-replace rename
(`renameat2` with `RENAME_NOREPLACE`, never falling back to linking then
unlinking the transcript). The kernel checks every process, including protected
(`PR_SET_DUMPABLE=0`) and other users' processes, as well as shared and
private memory mappings. Each lease check confirms `F_GETLEASE` is still
`F_WRLCK` and that a second `F_SETLEASE(F_WRLCK)` on the same descriptor
succeeds. Outside Linux, or when leases or `renameat2` with `RENAME_NOREPLACE`
are disabled or unavailable on the system or filesystem, `compress` stops with
exit `3` without compressing any transcript, while `dry-run` (without open-file
checks when leases are unavailable) and `restore` still work. When a single
file cannot be read or leased (for example, one owned by another user or set to
mode `000`), a session or `subagents/` folder cannot be listed, a `subagents/`
folder cannot be written to, or a file disappears during `restore`, it leaves
the affected files untouched, reports the problem with exit `1`, and continues
with other files. A project folder (`projects/<project>`) that cannot be
entered (for example, mode `000`, which is also unlistable, or `0444`) stops
`dry-run` and `compress` with exit `3` under the default citation places,
because its `memory/` folder cannot be checked; when it can still be entered
(such as an unlistable `0311` folder with no unreadable `memory/`), when
`--records` replaces the default places, or during `restore`, unreadable
project or session folders are skipped with exit `1` and other files continue.

Accepted limits:

- A hold or a citation recorded in the last moments (after the in-lease refresh
  — at least a tenth of a second before the delete, a second or more on a busy
  disk) can still be missed. The file is then compressed, not lost, and
  `restore` brings it back.
- Lines written at the exact moment a file is being removed can be lost,
  possibly without notice, and everything earlier is safe in the `.zst`. An
  `open` that had already found `agent-<id>.jsonl` before the rename (not only
  one naming `.original`) and remained delayed inside the kernel past the
  0.1 s wait and final lease check can still reach the deleted inode; if it
  arrives before the post-delete lease check, that check reports it loudly with
  exit `1`.
- An idle `O_PATH` descriptor does not conflict with `F_SETLEASE` (ordinary
  writers do not use one), and a lease holds only while the tool keeps
  checking within the kernel's `lease-break-time` limit.
- If another process atomically replaces a transcript at the instant it is
  set aside, the replacement is briefly moved to `.original` and moved right
  back without losing bytes (or, if another file took the old name meanwhile,
  both are kept and reported).

`manifest.jsonl` in the state folder records every change with its path, hash,
sizes, and times. It also holds the restore dates, so without it a restored
transcript counts its days from its entries again. A damaged manifest stops
the run, including `restore` (an unfinished last line without a newline, from
a cut-off write, is ignored and overwritten on the next update). Move the
damaged file aside to continue without a manifest; `restore` then relies on
`zstd`'s checksum alone (and takes access times from `….jsonl.zst`), and
restored transcripts no longer have recorded restore dates.

Exit status: `0` when done, `1` when done but some files need attention, `2`
for a usage error, and `3` when any other failure stopped the run.

### Reverting or removing the tool

Before removing `~/.local/bin/claude-helper-transcripts` (for example, before
reverting the change and adding `.local/bin/claude-helper-transcripts` to
`home/.chezmoiremove`), restore every compressed helper transcript first:

```shell
claude-helper-transcripts restore --all
```

That verifies each file against its current `compressed` entry in
`manifest.jsonl` (falling back to `zstd`'s checksum when none is present) and
restores its access time and Linux extended attributes. You can remove
`~/.local/state/claude-data/helper-transcripts` afterward if you no longer
need the manifest.

If the command is already gone while compressed helpers remain on disk, run
the script from a Git commit that still has it for a full manifest-checked
restore:

```shell
git show <commit>:home/private_dot_local/bin/executable_claude-helper-transcripts | \
  python3 - restore --all
```

Or decompress them directly with `zstd`:

```shell
(cd "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects" && \
  find . -mindepth 4 -maxdepth 4 -type f \
    -path './*/*/subagents/agent-*.jsonl.zst' ! -path './*/memory/*' \
    -exec zstd -d --rm {} + </dev/null)
```

That command verifies `zstd`'s frame checksum, refuses to overwrite existing
`.jsonl` files and leaves damaged `.jsonl.zst` files untouched (because stdin
is `/dev/null` and `-f` is not passed), and keeps permissions and modification
times; it does not restore access times or Linux extended attributes, check
against `manifest.jsonl`, or rename back any lone `agent-….jsonl.original`
left by an interrupted run (rename those back by hand if no `.jsonl` exists
beside them, or use the `git show` command above, which recovers them). If
reverting the tool while compressed helpers may still exist, keep a short
recovery note here.

## Tests

`tests/test_claude_helper_transcripts.py` runs `claude-helper-transcripts`
against made-up data in scratch folders, in the `python-checks` CI group on
Linux and macOS (`compress` tests require Linux write leases; inode-reuse
tests run on ext4 when a writable ext4 folder is available). It also simulates
process death by cutting `compress` and `restore` (both single-file and
both-forms) off before and after each file-changing step in the tool (and checks
flush ordering directly), checking that nothing is lost.

`tests/claude-data-disk-check.zsh` runs the check against fabricated data in
a scratch home, in the `shell-bindings` CI group on Linux and macOS.
`tests/claude-data-disk-check-notify.zsh` runs the notifier with a fake check
and a fake `notify-send`, then once with the real check against an empty
scratch home. It also checks the service and timer settings above, and runs
the start script against a fake `systemctl`. It runs in the same group.
`tests/platform-portability.zsh` keeps the notifier, the units, and the start
script out of the macOS deployment.
