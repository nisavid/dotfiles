# Archiving old Claude Code data

> **DRAFT: awaiting the owner's approval.** No archiving or removal under this
> procedure may run until the owner approves it. Approval of the procedure
> does not start a run: each run also needs the owner to ask for it or agree
> to it. Until both, the only permitted step is running
> `claude-data-disk-check`, which reads metadata and changes nothing.

Claude Code keeps its data for ten years (#650, #662), so old data has to
leave the home filesystem some other way (#663). This procedure moves the old
data worth keeping to the cold archive and removes data that is not worth
keeping, kind by kind. The kinds, their paths, and the check that measures
them are in [Claude Code data on disk](../CLAUDE_CODE_DATA.md).

The cold archive's README holds its layout, its rules, and the commands that
store and restore an entry. Read it before the first run in a task, and take
every store and restore command from it. This document gives none.

## The owner's questions

The owner asked:

> When would this take place? What would be the scope? What would be the
> operational context? (For example: Is this something we do after we archive
> a thread? What about permanently standing threads? Do we need a recycling
> schedule for them?)

> What would be the goal/outcome from this? Are the session contents
> restorable from such a cold-archive copy? Or are these not usable
> backups—would they only have forensic utility?

**When.** Three triggers were considered:

- **On a schedule**, such as monthly. Runs would come whether or not space is
  short, and each run still needs the owner's agreement, so a schedule turns
  into a recurring request.
- **When a thread is archived in the app.** No supported hook or documented
  signal tells a script that a thread was archived. Whether the app's local
  state could be watched for it is untested. And archiving a thread does not
  decide what can leave the host: the age cutoff does, by when the session
  was last used, so a thread archived today may or may not qualify.
- **On the disk warning.** On Linux, a user timer runs
  `claude-data-disk-check` daily and shows a desktop warning when the home
  filesystem has less than 50 GB free.

Proposed: **the disk warning.** When it appears, an agent proposes a run to the
owner, and the run goes ahead only with the owner's agreement. Runs then happen
only when space is short, and the age cutoff, not the trigger, decides what
leaves the host. The owner approves or changes the trigger.

**Scope.** Sessions whose files were all last changed more than the age cutoff
ago, kind by kind as the table under [Decisions by kind](#decisions-by-kind)
says. The cutoff is a setting, now **60 days**. The target is **90 days**,
once the first runs have reclaimed enough space; moving the setting to 90 is
the owner's decision. Sessions of standing seats are out of scope until the
seat is recycled (below).

**Operational context.** An agent runs it in a session the owner started, on
the dotfiles host, with the owner's agreement for that run. It does not depend
on archiving a thread in the app: the app's archive hides a thread from its
list, and this procedure selects by age on disk.

**Standing threads.** A standing seat (a long-running agent session kept open
on purpose) keeps writing to its transcript, so its files never all pass the
cutoff. The owner chose to recycle seats: a seat is closed and replaced under
the seat-rotation policy, and only a recycled seat's sessions are archived,
once they pass the cutoff. The policy, including the size or age at which a
seat is recycled, is tracked in
[IDV-3281](https://linear.app/nisavid/issue/IDV-3281/define-a-seat-rotation-policy-for-standing-agent-seats);
its owner brings that limit to the owner for approval.

**Goal.** Free space on the home filesystem while keeping every session's
record, so that a later reader, or a resumed session, can still use it.

**Restorable?** Yes, as a conversation, in the terminal. Two made-up sessions
were created headless from new empty folders, archived, deleted, and restored
(Claude Code 2.1.341, 2026-12-10); each test touched only its own session's
files.

- While the first session's files were gone, `claude -p --resume <id>` failed
  with "No conversation found". Once they were back, it resumed under the same
  session ID and answered from the earlier turns. Resuming by ID from a
  different working directory also worked, and appended to the restored
  transcript.
- The second session read an image. While its files were gone, the
  interactive `claude --resume` picker, opened in its folder, showed no
  session. Once they were back, the picker listed it by its first prompt;
  choosing it opened the session with its history, and it answered a new
  question from the earlier turns, under the same session ID and in the same
  transcript.

A restore gives back:

- the transcript, so the conversation can be resumed with its full history,
  by its session ID or from the `claude --resume` picker;
- the session's tool results and uploads, where they were packed; and
- plan files.

A restore does not give back:

- what this procedure removes rather than packs: checkpoint snapshots
  (`file-history`), so rewinding to a checkpoint no longer works; the paste
  cache, so recalled prompts lose large pasted text; debug logs; shell
  snapshots;
- what it never packs: `session-env` and the other `other` paths; worktrees,
  which version control rebuilds;
- files left out because a scanner flagged them or their text could not be
  extracted (they stay on disk, unless the owner removes them); and
- anything the desktop app keeps about a session outside the data directory.

**Desktop app: untested, and blocked for agents.** Whether the desktop app
lists and opens a restored session has not been checked. The check needs the
app quit and reopened, and quitting it stops every session running in it: the
agent doing the check, the agents it reports to, and the standing seats. So no
agent can run it from inside the app; the owner decides whether to run it. A
second app instance on a throwaway profile would avoid the quit, but it would
hold none of the main profile's sessions, so it could not show whether a
restored session comes back. The check:

1. In the desktop app, start a Code session in a new empty folder with
   harmless invented text, and note its session ID (the transcript's file
   name).
2. Quit the app. Archive that session's files, delete them, and confirm that
   the app, reopened, no longer opens the session.
3. Quit the app again, restore the files, reopen it, and check that the
   session is listed, opens with its history, and can continue.

So these are usable backups of the conversation, not only forensic copies, at
least in the terminal. They do not restore the session's working state: the
files it changed, its checkpoints, or its worktree.

Restoring has one trap. A resume attempt while the files are gone recreates
the session's `file-history/<session>/` and `session-env/<session>/` folders
with new contents. Before restoring, move any such folders aside, then
extract into paths that do not exist, never over existing files.

## Rules

The cold archive's rules (the owner's cold-archive rule and the cold
archive's README) govern every run; where anything here differs from them,
they win. The rules below restate them as they apply to Claude Code data.

1. **Only with the owner's agreement.** Archive or remove only when the owner
   has asked for it or agreed to it, for this run and these kinds.
2. **Credentials never go in an archive.** Check for credentials the exact
   bytes that get packed: copy the candidates into a staging folder, check
   the copies, and pack only those copies, never the live files, which a
   resumed session can change after the check. Leave out any file that
   either scanner flags, and tell the owner which files were left out. Name
   the files; never quote what matched. The staging folder holds copies of
   private data, and credentials too until the check has removed them, so
   it is private to the owner, outside every repository and synced folder,
   and deleted when the run ends, whether the run finished or stopped.
3. **Cited files stay in place.** A file that a report cites by its path is
   never removed, so the citation still resolves. It may still be packed if
   its kind is archived.
4. **Verify before removing.** Remove none of the packed files until a copy
   of the tarball read back from the store hashes the same as the local
   tarball. The uploaded `.sha256` file was computed locally, so comparing
   against it proves nothing. Then remove only files the tarball holds, and
   of those only a file that belongs to no running session and whose content
   hashes the same as its packed copy. Each file is first renamed aside in
   its own directory, so no session can write to it under its old name while
   it is checked, and only the renamed file is deleted. A file that fails a
   check goes back under its own name, stays in place, and is named in the
   report, so removal never deletes content the archive does not hold.
5. **Only material with keeping value is archived.** Unique records that
   cannot be regenerated and that a later reader might need are archived. Of
   the material that would otherwise be archived, data that can be rebuilt
   is removed instead, and so are exact duplicates of records that a
   canonical source still keeps, once the canonical copy is confirmed to
   exist. This procedure also proposes removing, never packing, some kinds
   that are no record at all (see the table below); that is its proposal for
   the owner, not part of the cold archive's rules.
6. **Public text.** In issues, pull requests, commits, and other public text,
   call the store "the cold archive" and give only the `<project>/<effort>`
   path, never the service, the store path, or the mount path.

## Decisions by kind

Each kind has exactly one decision: **Archive**, **Remove** (never packed;
removed only with the owner's agreement), or **Never pack** (left on disk
unless the owner says otherwise). These are recommendations for the owner to
approve or change.

| Kind | Decision | Why |
|---|---|---|
| `transcripts` | Archive, a whole session at a time | The primary record of each session. Reports cite transcripts, and nothing can regenerate them. They are plaintext and can hold anything a tool read or printed, credentials included, so rule 2 applies to every file. If a session's transcript is left out, the whole session is left out and stays on disk, so no archived session lacks its transcript. |
| `tool-results` | Archive with their session | Part of the session's record: the transcript points to these files, and some hold output the transcript does not repeat. They can hold the same secrets as transcripts. Images and PDFs are checked as [Images, PDFs, and other binary files](#images-pdfs-and-other-binary-files) says. |
| `paste-cache` | Remove | Never packed. Removed only after the transcript copy is confirmed; see [The paste cache](#the-paste-cache). |
| `uploads` | Archive with their session | The transcript refers to them by path, and the host may hold the only copy. Most are photos or documents; see [Images, PDFs, and other binary files](#images-pdfs-and-other-binary-files). |
| `file-history` | Remove | Pre-edit copies of files Claude changed, used only to restore a checkpoint in that session. Version control keeps the history of tracked files. Copies of untracked files, such as local configuration, are the likeliest place for a credential and are no record. |
| `claude-json-backups` | Never pack | Copies of `~/.claude.json`, which holds account details and MCP server configuration that can include tokens. Claude Code keeps only the five newest copies and any it could not parse, so they barely grow. |
| `debug-logs` | Remove | Diagnostics, written only while debug logging is on. They can hold request details and environment values, and they are no record. |
| `plans` | Archive | Small, unique records of what a session meant to do, which reports may cite. |
| `shell-snapshots` | Remove | Never packed. They capture shell functions, aliases, and options, which can embed credentials. Claude Code rebuilds them for each session and removes them on a clean exit, so only crash leftovers remain, and they have no record value. |
| `worktrees` | Never pack | A worktree is a checkout that version control can rebuild. Its unique work belongs in commits pushed to the repository, not in a tarball, and gitignored files copied into it (`.worktreeinclude`) can hold credentials. Claude Code's own sweep keeps a worktree that still holds changes or unpushed commits. Removing one is a version-control decision for the owner, one worktree at a time, through Git's own worktree removal; it is outside this procedure. |
| `other` | Never pack | `session-env/` holds environment values that hooks saved, which can include credentials. The rest is task, feedback, and session state, and plugins and skills that Claude Code set aside, with no record value. |

Auto memory (`projects/<project>/memory/`), prompt history, settings,
credentials, synced skills, and installed plugins (apart from the set-aside,
trash, and bundle paths in `other`) are outside this procedure: the sweep
does not govern them, and they are never packed or removed here.

### The paste cache

`paste-cache/` in the data directory holds the full text of large pastes, in
plaintext. People paste keys, tokens, configuration files, and logs, so this
is the kind most likely to hold a secret, and the least structured: a
credential check finds known token formats but cannot clear free text such as
a password in a pasted note. The documentation does not tie its files to
sessions, so a cached paste cannot be filed with the record it belongs to.

The documentation says that deleting the cache loses the pasted text in
recalled prompts (up-arrow and history search), which indicates that the
transcript keeps what was sent to the model. That has not been verified, and
removing the cache is right only if it holds. So the removal has a
precondition: before the first removal, confirm with a fabricated session
(never real data) that the transcript keeps the full text of a large paste.
If it does not, the paste cache stays on disk until the owner decides again.

Options:

| Option | Effect |
|---|---|
| **Remove old files (recommended)** | Never packed, so no secret in a paste can leak through the archive. Once the precondition holds, the record survives in the transcript, which rule 2 covers. Recalled prompts lose pasted text past the cutoff. |
| Keep on disk (never pack) | Nothing is lost, and nothing leaves the host. The cache grows for ten years and keeps every pasted secret on disk for as long. |
| Archive after the credential check | Keeps a second copy of what the transcripts already hold, and moves pastes that the check could not clear into the archive. Not recommended. |

### Credential scanners

Every run uses two scanners, both fully offline: **gitleaks** and
**trufflehog**. A file that either one flags is left out. ggshield and
detect-secrets are never used. Each scanner checks two trees, the staging
folder and the text folder (see
[Images, PDFs, and other binary files](#images-pdfs-and-other-binary-files)),
and each scan writes its own report, so that the second does not overwrite
the first. Both are run so that nothing leaves the host and no comment or
setting inside the scanned data can hide a finding:

- gitleaks makes no network requests. Run it from an empty working
  directory, with `GITLEAKS_CONFIG` and `GITLEAKS_CONFIG_TOML` unset, so it
  uses its built-in rules, and point `--gitleaks-ignore-path` at an empty
  folder, so no `.gitleaksignore` applies. The staging folder's top level
  holds only kind folders, so it has no `.gitleaks.toml` of its own.
  `--ignore-gitleaks-allow` keeps an inline `gitleaks:allow` comment in the
  data from hiding a finding. gitleaks also exits `1` on a fatal error, such
  as a missing tree or an unwritable report, so `--exit-code 99` gives a
  finding its own status:

  ```shell
  gitleaks dir --no-banner --redact --ignore-gitleaks-allow --exit-code 99 \
    --gitleaks-ignore-path <empty-folder> \
    --report-format json --report-path <reports>/gitleaks-<tree>.json <tree>
  ```

- trufflehog checks for updates and verifies each finding against its
  provider unless told not to. `--no-update` and `--no-verification` turn
  both off, so a finding is reported as unverified and still counts.
  `--no-ignore-tag` keeps a `trufflehog:ignore` tag in the data from hiding a
  finding; one transcript line holds a whole message, so a single tag would
  otherwise hide every finding in that message:

  ```shell
  trufflehog filesystem --no-verification --no-update --no-ignore-tag --json \
    --fail --fail-on-scan-errors <tree> > <reports>/trufflehog-<tree>.jsonl
  ```

`<tree>` is `staging` or `text`. A scan's result is read only when gitleaks
exits `0` (nothing found) or `99` (found), or trufflehog exits `0` or `183`,
and when its report exists and parses: a JSON array for gitleaks, JSON lines
for trufflehog (an empty file means nothing found). Any other exit, a scan
error, or a missing or unreadable report stops the run before anything is
packed. The reports can hold the matched values (trufflehog's always do), so
the reports folder follows the staging folder's rule, and only the file paths
are taken from them: gitleaks's `File` and trufflehog's
`SourceMetadata.Data.Filesystem.file`. Each report is deleted as soon as the
paths are read.

**Paths gitleaks skips.** gitleaks's built-in rules skip some paths whatever
they hold: images, PDFs, lock files such as `yarn.lock`, `*.svg`, and anything
under `node_modules/`, among others. Only trufflehog would then check such a
file, and it has no rule for passwords or generic keys. So a canary probe
finds those paths before the scans. For every file in either tree, except
staged images and PDFs (which are checked through their extracted text),
write a file at the same relative path in a canary folder that follows the
staging folder's rule, holding one fabricated generic key line, such as
`service_api_key = "<32 random letters and digits>"`. Run the gitleaks
command on the canary folder. A path whose canary is not flagged is one
gitleaks skips: the staged file it belongs to is left out, and listed with
the files whose text could not be extracted.

### Images, PDFs, and other binary files

The scanners read text. Leaving out every image and PDF would leave out
material the owner considers crucial, so their text is extracted and scanned
instead. Each piece of text goes into a text folder beside the staging folder,
under the same rule, at the staged path with `.txt` appended, never replacing
a suffix: `uploads/<session>/photo.png` gives
`<text>/uploads/<session>/photo.png.txt`. Under the image's own name,
gitleaks would skip the text.

- **Images** (PNG, JPEG, GIF, WebP, TIFF, BMP): run `tesseract` on each, with
  English text data.
- **PDFs**: run `pdftotext` on each for its text layer, and also render every
  page with `pdftoppm` and run each page through `tesseract`, appending to the
  same text file. A PDF with a text layer can still hold pages that are
  images.
- **Images and documents inside transcripts and tool results.** Claude Code
  stores an image that was pasted, or that a tool read, inside the `.jsonl`
  transcript and in `.json` tool results, as base64. Two forms were seen in a
  made-up session: a content block
  `{"type": "image", "source": {"type": "base64", "media_type": …, "data": …}}`
  (a PDF uses the same form with `"type": "document"`), and a tool result's
  `{"type": "image", "file": {"base64": …, "type": …}}`. Decode each one,
  extract its text as for a standalone file, and write it to
  `<text>/<staged path>.block-<n>.txt`. A finding in that text drops the file
  that holds the block, and a dropped transcript drops its whole session. A
  block that cannot be decoded, or that is neither an image nor a PDF, counts
  as text that cannot be extracted. If a file holds more image or document
  objects than were decoded, the run stops.

An image, PDF, or embedded block whose text is clean is packed with its file.
One whose text shows a credential is left out. One whose text cannot be
extracted (the tool fails, the PDF is encrypted, or the format is not one of
those above) is left out too. A photo with no text in it, where `tesseract`
succeeds and finds nothing, is clean. Other binary files, such as archives
and office documents, count as files whose text cannot be extracted.

Each run lists for the owner, by path, every file whose text showed a
credential and every file whose text could not be extracted. They stay on
disk until the owner decides. OCR misreads text even in a sharp screenshot:
it often loses underscores and other punctuation, so a provider token such as
`ghp_…`, `github_pat_…`, or `sk_live_…` shown in an image can pass both
scanners. Whether to accept that risk is an open question for the owner.

The run needs `gitleaks`, `trufflehog`, `tesseract` with English text data,
`pdftotext`, `pdftoppm`, and `jq`. If any is missing, the run stops before
staging.

## Procedure

Each run covers the kinds the owner agreed to, with the age cutoff in force
(60 days now; see [Scope](#the-owners-questions)).

1. **Measure.** Run `claude-data-disk-check`, with `--repo` for repositories
   whose worktrees matter, and keep its output for the run's report. Do not
   publish the figures.
2. **Select.** List the candidates: for the archived kinds, whole sessions
   whose transcript and session files were all last modified before the
   cutoff, together with that session's `uploads/<session>/`, and plan files
   older than the cutoff; for the removed kinds, files older than the cutoff.
   Leave out everything of a session that is still running or was used since
   the cutoff, and every session of a standing seat that has not been
   recycled. An idle seat can pass the age rule, so until the owner has
   said how a run tells which sessions belong to a standing seat (see the
   open questions), a run cannot select sessions and stops here. The paste
   cache is a candidate only once its precondition has been met.
3. **Find citations.** Search the places that cite these files by path (local
   notes, agent memory, the owner's repositories, and their issues and pull
   requests) for the candidates' paths and session IDs. Mark each cited file
   as kept in place.
4. **Stage and check for credentials.** Create a new staging folder that only
   the owner can read, outside every repository and synced folder. Copy the
   archive candidates into it, with paths relative to the data directory,
   and record the SHA-256 of each copy in a hash list kept beside the
   staging folder, not in it. Extract the text of every image and PDF, and of
   every image or document embedded in a transcript or tool result, into the
   text folder, as
   [Images, PDFs, and other binary files](#images-pdfs-and-other-binary-files)
   says. Run the canary probe, then check the staging folder and the text
   folder with both scanners, as
   [Credential scanners](#credential-scanners) says; none of them writes into
   either folder. Each staged file that a scanner flags, directly or through
   extracted text, each file whose path gitleaks skips, and each file whose
   text cannot be extracted, is deleted from the staging folder, dropped from
   the hash list, and listed by path. A session whose transcript is dropped
   is dropped whole. Never print, quote, or log a matched value.
5. **Pack.** Pack the staging folder, and nothing else, into one tarball per
   effort in the README's layout, with its `MANIFEST.md` and `.sha256` file.
   Build them in a folder under the same rule as the staging folder: private
   to the owner, outside every repository and synced folder. The manifest
   says which kinds, which age cutoff, which sessions, and which files were
   left out and why. Read the tarball's file list back and compare it with
   the hash list: they must name the same files. If they differ, stop: store
   nothing, remove nothing, then clean up and report as step 10 says.
6. **Store.** Store the entry with the README's commands. Entries are
   write-once: a later run makes a new dated tarball.
7. **Verify.** Read the tarball back from the store into an empty folder
   under the same rule as the staging folder, by the README's restore
   command, and require its SHA-256 to equal the local tarball's. Then hash
   each file in the read-back tarball and compare with the hash list: the
   tarball must hold exactly the hash list's files, each with its recorded
   hash. If anything differs or the read-back fails, stop: remove nothing,
   then clean up and report as step 10 says.
8. **Remove.** For each file that the verified tarball holds, other than
   the files kept in place by step 3:
   1. Rename the live file aside, in its own directory, to a name no session
      uses. A session that writes to the old name from now on creates a new
      file instead of changing this one.
   2. Check the renamed file: it must belong to no running session, and its
      content must hash the same as the copy recorded in the hash list.
   3. If both hold, delete the renamed file. Otherwise rename it back; if a
      new file has taken the old name meanwhile, keep both, the renamed one
      under its aside name. Name every kept file in the report.

   Remove the files of the removed kinds that the owner agreed to the same
   way, with the check in item 2 being that each is still older than the
   cutoff and belongs to no running session. Keep the files kept in place by
   step 3 and the files left out in step 4. Remove nothing else.
9. **Leave pointers.** In local notes and agent memory, name the store
   entry. In public text, write "the cold archive" and `<project>/<effort>`
   only.
10. **Clean up and report.** First rename back any live file still under an
    aside name from step 8, as step 8's item 3 says. Then delete the staging
    folder, the text folder, the canary folder, the hash list, the scanners'
    reports, the local tarball with its `MANIFEST.md` and `.sha256` copies,
    and the read-back folder, unless the cold archive's README says to keep
    one of them. Do the same at whatever
    step a run stops, before reporting: these hold copies of private data,
    and a run that stops during step 4 can leave files that hold
    credentials. Then tell the owner, in a private channel: the entry, what
    was packed, the list of files whose text showed a credential or could
    not be extracted, what else was left out and why, what stayed because it
    is cited, what stayed because it changed after staging or belongs to a
    running session, what was removed, and the check's output before and
    after.

## Open questions for the owner

- Approve, or change, the decision for each kind, the paste cache included.
- Approve, or change, the trigger: a run proposed when the daily disk warning
  appears.
- The cold archive `<project>` and `<effort>` names for these entries, for
  example `claude-code-data/<kinds>-through-<YYYY-MM-DD>`.
- How a run tells that a session is running, for steps 2 and 8 (for
  example, from the running-session records in `sessions/` in the data
  directory).
- How should a run tell which sessions belong to a standing seat that has
  not been recycled: from the seat records, or from a list you give for each
  run?
- A run needs room for about one and a half times the size of what it
  archives. Should staging go on a filesystem other than home, or should runs
  work in smaller batches? (Staging must also be private and local: it
  briefly holds a full copy of every candidate, credentials included. A run
  started because space is short could otherwise fill the home filesystem,
  and running sessions could then lose writes to their transcripts.)
- Text recognition often reads `ghp_` as `ghp ` even in a sharp screenshot,
  so a token shown in an image can pass both scanners. Do you accept that
  risk, or should each run also hold back, for you to look at, every image
  whose text contains a long random-looking string?
- Approve the paste cache's precondition: removal waits until a fabricated
  session shows that the transcript keeps the full text of a large paste.
- The desktop-app restore check is blocked for agents: it needs the app quit
  and reopened, and quitting it stops every session running in it, the
  standing seats included. Until the owner runs it, the desktop result stays
  untested.
