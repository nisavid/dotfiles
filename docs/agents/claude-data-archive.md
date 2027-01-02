# Archiving old Claude Code data

> **DRAFT: awaiting the owner's approval.** No archiving or removal under this
> procedure may run until the owner approves it. Approval of the procedure
> does not start a run: each run also needs the owner to ask for it or agree
> to it. Until both, only running `claude-data-disk-check` and working out and
> proposing a run are permitted; neither archives or removes anything.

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

**When.** Whichever comes first, counting from the last run or the last
suggestion the owner declined:

- **On the daily disk warning.** On Linux, a user timer runs
  `claude-data-disk-check` daily and shows a desktop warning when the home
  filesystem has less than 50 GB free. Suggest a run only if it would free at
  least **1 GiB** and at least **7 days** have passed since the last run or
  declined suggestion.
- **Monthly.** Suggest a run a month after the last run or declined
  suggestion, whatever it would free, saying how much that is.

`claude-data-disk-check` only notifies the owner; until prompting is built, an
agent the owner shows the warning to proposes the run by following "Proposing
a run" under [Procedure](#procedure). The monthly suggestion is tracked in
#738 and is not built. What a run would free is the total of what step 3 would
select, which changes nothing. Both numbers (1 GiB and 7 days) are settings. A private local run
record (path from a setting, beside the restore note) holds when the last run
was, when a suggestion was last declined, and when a suggestion was last made
and whether it was answered; an unanswered suggestion newer than any run or
decline is open, and no other is made. Each run still needs the owner's
agreement, and the age cutoff, not the trigger, decides what leaves the host.

**Scope.** Sessions older than the age cutoff, kind by kind as the table under
[Decisions by kind](#decisions-by-kind) says, along with older files of
non-session kinds. The cutoff is a setting, now **60 days**. The target is
**90 days**, once the first runs have reclaimed enough space; moving the
setting to 90 is the owner's decision. A session is identified by its session
ID, and one project folder can hold several sessions, including empty terminal
ones. So this procedure always treats each session ID as its own session,
never assuming one session per folder. Because other programs can touch files
in bulk, age comes from inside the transcripts, not from file dates: a
session's age is the newest timestamp of any entry in its transcripts, main
and helper (decompressing any `agent-<id>.jsonl.zst` helper transcript to read
it), or its recorded restore time in the private local restore note if newer;
an entry's timestamp means its top-level `timestamp` field, not dates quoted
inside text. A session's other files share that age. A file that belongs to no
session, or a transcript with no readable timestamp, uses the file's
last-modified date. Sessions of held projects (rule 7) and any standing seat's
current transcript (below) are out of scope; while any project is held,
nothing of the kinds or files that cannot be traced to a session is removed.

**Operational context.** An agent runs it in a session the owner started, on
the dotfiles host, with the owner's agreement for that run. It does not depend
on archiving a thread in the app: the app's archive hides a thread from its
list, and this procedure selects by age.

**Standing threads.** A standing seat (a long-running agent session kept open
on purpose) is recycled under the seat-rotation policy
([IDV-3281](https://linear.app/nisavid/issue/IDV-3281/define-a-seat-rotation-policy-for-standing-agent-seats);
its owner brings the recycling limit to the owner for approval), either by
closing and replacing it or by clearing its session in place after it writes a
handover (keeping its ID and title and starting a new transcript). For a
standing seat, never select its current transcript, however old; its prior
transcripts—and a closed seat's—qualify by the normal age rule (still measured
by the latest entry inside each transcript, so no rotation log is needed).
Each run reads the seat records (path from a setting; each entry identifies
the seat's desktop app session record), shows the standing-seat list with each
proposal, and checks each seat's `cliSessionId` in its app record, stopping on
unreadable or unverified records (step 3). Every session not listed is
ordinary—including ones archived in the app, which also name a current
transcript—and qualifies by age.

**Goal.** Free space on the home filesystem while keeping every session's
record, so that a later reader, or a resumed session, can still use it.

**Restorable?** Yes, as a conversation, in both the terminal and the desktop
app (the desktop check is below). In the terminal, three made-up sessions were
created headless from new empty folders, archived, deleted, and restored
(Claude Code 2.1.341, 2026-12-10); each test touched only its own session's
files. The first two tests also packed and restored the session's
`file-history/<session>/` and `session-env/<session>/` folders, which a run
never packs. The third packed only what a run packs, and the answer for the
terminal rests on it:

- The third session read an image, and ran a command whose long output Claude
  Code saved as a tool-result file. Its transcript and its tool results were
  packed. The transcript, the tool results, and `file-history/<session>/` were
  removed, and `session-env/<session>/` was left in place. While the files
  were gone, the interactive `claude --resume` picker, opened in its folder,
  showed no session. Once the packed files were back, `claude -p --resume
  <id>` resumed it under the same session ID, and it read the restored
  tool-result file to answer. After that resume, the picker listed the
  session too, and choosing it resumed it. The resumes recreated
  `file-history/<session>/` themselves.
- In the first test, while the files were gone, `claude -p --resume <id>`
  failed with "No conversation found". Once the files were restored, it
  resumed, also from a different working directory, and appended to the
  restored transcript.
- In the second test, the picker was the first to open the restored session,
  which had read an image: it listed the session, choosing it opened the
  session with its history, and it answered a new question from the earlier
  turns.

On another made-up session in the terminal (Claude Code 2.1.358, 2026-12-28),
with only its session folder's `subagents/` moved away, the session still
resumed and knew what its helper agent had reported, a follow-up message to
that helper failed with "No transcript found for agent ID", and putting the
files back let the helper answer again.

No test had uploads, so whether a resumed session reads restored uploads is
untested.

A restore gives back:

- the transcript, so the conversation can be resumed with its full history,
  by its session ID or from the `claude --resume` picker;
- the session's tool results, `subagents/`, and uploads, where they were
  packed; and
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

**Desktop app.** Restoring passed a check in December 2026 on made-up desktop
sessions, though uploads remain untested; a test script, not this procedure,
removed and restored the files:

- One session was removed whole. While removed, it was still listed. Opening
  it showed "Couldn't find this session's messages", then "Send a message to
  start fresh in this folder.", with the buttons "Import CLI sessions",
  "Archive", and "Delete". None of those buttons was pressed and no message
  was sent in that state, so their effect is untested. After the restore, the
  session opened with its history and carried on, without another app restart,
  although it had shown the missing-messages screen earlier in that same run
  of the app.
- Separately, another session had its one helper agent's transcript compressed
  in place (as `agent-<id>.jsonl.zst`). With the helper transcript compressed,
  the parent session opened with its full history and a new helper worked. A
  follow-up message to the old helper failed with "No transcript found for
  agent ID", and nothing crashed. The check's restore decompressed the file to
  `agent-<id>.jsonl`; once the uncompressed transcript was put back, the old
  helper resumed and answered correctly.

So these are usable backups of the conversation, not only forensic copies, in
both the terminal and the desktop app. They do not restore the session's
working state: the files it changed, its checkpoints, or its worktree.

Restoring has two traps. First, opening or resuming the session while its
files are gone can recreate some of its folders, such as
`file-history/<session>/` or the session folder beside the transcript, and
possibly its transcript, with new contents. In the desktop app, if a removed
session is opened before it is restored, do not press "Import CLI sessions",
"Archive", or "Delete" on its missing-messages screen, and do not send a
message there. Before restoring, move any recreated folder or transcript
aside, except the session folder: a run leaves that folder in place when it
holds `mcp-tasks/`, so a restorer cannot tell one the session recreated from
the one the run left. Extract the wanted files from the tarball at the data
directory without overwriting anything: for example with
`tar --keep-old-files --touch`, where `--keep-old-files` reports an existing
file as an error and leaves it as it is and `--touch` sets extracted file
dates to the restore time. The tarball holds no `session-env/<session>/` and
no `mcp-tasks/`, so leave those as they are. A helper transcript packed as
`agent-<id>.jsonl.zst` comes back compressed, and that helper cannot be
resumed until the file is decompressed to `agent-<id>.jsonl`.

Second, a restored file must count from its restore, or the next run would
treat it as older than the cutoff again: `--touch` covers files counted by
file date, and because a restored transcript keeps its old internal
timestamps, every restore also appends one line per restore (the session ID
and restore time) to a private local restore note (whose path a setting
gives), so a run counts that session's age from there (or from a newer
transcript timestamp, if the session is used again).

## Rules

The cold archive's rules (the owner's cold-archive rule and the cold
archive's README) govern every run; where anything here differs from them,
they win. The rules below restate them as they apply to Claude Code data, and
add this procedure's hold rule.

1. **Only with the owner's agreement.** Archive or remove only when the owner
   has asked for it or agreed to it, for this run and these kinds.
2. **Credentials never go in an archive.** Check for credentials the exact
   bytes that get packed: copy the candidates into a staging folder, check
   the copies, and pack only those copies, never the live files, which a
   resumed session can change after the check. Leave out any file that
   either scanner flags, and tell the owner which files were left out. Name
   the files; never quote what matched. All of a run's folders and files
   (staging, text, canary, reports, the extracted-text index, the hash list,
   the post-copy listing, the local tarball with its manifest and checksum,
   and the read-back copy) sit under one working folder, which must be on a
   filesystem other than the home filesystem (needing room for several times
   what a run archives). Settings give its full path (the same for every
   run) and that filesystem's mount point (the working folder sits inside it,
   never as the mount point itself); the run checks that the mount point is
   mounted on a filesystem other than the home filesystem, and stops
   otherwise. The working folder never holds the only copy of anything, is
   local and private to the owner, outside every repository and synced folder,
   and is deleted by the run that created it when it ends, whether it finished
   or stopped (and by recovery if a run was cut off, once the owner confirms),
   with one exception: when putting files back fails, the two tarballs and the hash list stay until recovery deletes the
   folder under step 1 (once the missing or differing files are back or the
   owner says to leave them as they are).
3. **Cited files stay in place.** A file that a report cites by its path is
   never removed, so the citation still resolves. It may still be packed if
   its kind is archived.
4. **Verify before removing.** Remove none of the packed files until a copy
   of the tarball read back from the store hashes the same as the local
   tarball. The uploaded `.sha256` file was computed locally, so comparing
   against it proves nothing. Then, for the archived kinds, remove only files
   the tarball holds, and of those only files that belong to no running
   session, that no process has open, and that hash the same as their packed
   copies. Each file is first renamed aside in its own directory (by
   appending `.archive-aside`, never overwriting an existing `.archive-aside`
   file), so nothing can open it under its old name; once `fuser` confirms no
   process has it open, its hash is final, and only the renamed file is
   deleted.
   Each session is removed as one unit, whole or not at all. Any file or
   session that fails a check goes back under its own name, stays in place,
   and is named in the report, so removal of the archived kinds never deletes
   content the archive does not hold.
5. **Only material with keeping value is archived.** Unique records that
   cannot be regenerated and that a later reader might need are archived. Of
   the material that would otherwise be archived, data that can be rebuilt
   is removed instead, and so are exact duplicates of records that a
   canonical source still keeps, once the canonical copy is confirmed to
   exist. This procedure also removes, without packing, some kinds
   that are no record at all (see the table below); that is a rule of this
   procedure, not of the cold archive's rules.
6. **Public text.** In issues, pull requests, commits, and other public text,
   call the store "the cold archive" and give only the `<project>/<effort>`
   path (`claude-code-data/<kinds>-through-<YYYY-MM-DD>`), never the service,
   the store path, or the mount path.
7. **Held projects stay untouched.** Projects the owner puts on hold are
   barred from permanent deletion (a rule of this procedure, not of the cold
   archive). Every run reads the held project names from a private local file
   (whose path a setting gives): blank lines and lines starting with `#` are
   not names, and non-alphanumeric characters are trimmed from both ends of
   each name. The run stops if the file is missing or unreadable, or holds no
   name (unless its only line that is not blank or a comment is `none`, which
   declares that nothing is held), or if the desktop app's own session records
   cannot be read, none is found, or none has `cliSessionId`. It matches each
   name, ignoring case and treating any run of non-alphanumeric characters as
   equal on both sides (folder names rewrite them), as part of each session's
   project folder name, of the `cwd` entries inside its transcripts, and of the `cwd` and
   `originCwd` read from the desktop app's own session records; each record's
   `cwd` and `originCwd` apply to every transcript it names in `cliSessionId`
   or `priorCliSessionIds` (where earlier transcripts are listed when a
   session is cleared in place). A session matching in any of those places is
   left out of the run entirely (not packed, and none of its files removed)
   and added to the report. While any project is
   held, remove nothing of the kinds or files that cannot be traced to a
   session (such as the paste cache and shell snapshots): they could belong to
   a held project. A file is traced to a session only when its path names a
   session whose transcript the run read in step 3.

## Decisions by kind

Each kind has one decision: **Archive**, **Remove** (never packed; removed
only with the owner's agreement), or **Never pack** (left on disk unless the
owner says otherwise). The table below stands as decided by the owner,
including the paste cache's precondition; the procedure itself still awaits
approval.

| Kind | Decision | Why |
|---|---|---|
| `transcripts` | Archive, a whole session at a time | The primary record of each session. Reports cite transcripts, and nothing can regenerate them. They are plaintext (except helper transcripts compressed in place as `agent-<id>.jsonl.zst`, which are packed as they are and decompressed before checking) and can hold anything a tool read or printed, credentials included, so rule 2 applies to every file. If a session's main transcript is left out, the whole session is left out and stays on disk, so no archived session lacks its transcript. |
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
removing old files rather than packing them (so no pasted secret leaves the
host, while the record survives in the transcript under rule 2) is right only
if it holds. So the removal has a precondition, approved with this table:
before the first removal, confirm with a fabricated session (never real data)
that the transcript keeps the full text of a large paste. If it does not, the
paste cache stays on disk until the owner decides again.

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
the reports folder sits in the working folder under rule 2. Take only the file
paths from them—gitleaks's `File` and trufflehog's
`SourceMetadata.Data.Filesystem.file`—plus, for the first run's count, whether
a trufflehog finding matched a thinking signature (never keeping or quoting a
matched value), then delete each report at once.

**Canary probe (skipped paths and JSON decoding).** gitleaks's built-in rules
skip some paths whatever they hold: images, PDFs, lock files such as
`yarn.lock`, `*.svg`, and anything under `node_modules/`, among others. Only
trufflehog would then check such a file, and it has no rule for passwords or
generic keys. And a fault in JSON string decoding would let escaped keys pass
unflagged. So a canary probe checks skipped paths, the working folder's path,
and the decoding step before the scans. For every staged file, except images,
PDFs, and compressed helper transcripts (which are checked through their
extracted or decompressed text in the text folder), write a file at the same
relative path in the working folder's canary folder, holding one fabricated
generic key line, such as
`service_api_key = "<32 random letters and digits>"`. At the top of the canary
folder, in the same position under the working folder's path as the text
folder's numbered files, write one plain canary named `1.txt` holding that
line, and also run two fabricated transcript lines through the same JSON
decoding step into separate numbered files there: one holding the generic key
escaped once, and one holding it nested twice. Run the gitleaks command on the
canary folder. Stop the run if `1.txt` is not flagged (the working folder's
path is one gitleaks skips) or if the scan of the decoded text does not flag
each fabricated transcript line (at least one decoded file for each). Any
other path whose canary is not flagged is one gitleaks skips: that staged file
is left out, and listed with the files whose text could not be extracted.
Never quote a real match.

**Thinking signatures (accepted for the first run).** trufflehog's provider
rules can match the random text of thinking signatures, and a match leaves the
whole session out. With fabricated transcripts holding 400 random signatures,
that happened in 5 of 19 test runs (real signatures were not tested), so a run
may leave out many sessions that used extended thinking and reclaim less space
than expected; those sessions appear in the run's list of flagged files. The
owner accepted this for the first run; its report gives the count of sessions
left out because trufflehog matched a thinking signature.

### Images, PDFs, and other binary files

**The governing rule.** A staged file is packed only if the text of every
image and PDF in it (the file itself, or a decoded base64 run) was extracted,
any compressed helper transcript was decompressed, and all its text—as
written, decompressed, and decoded—scanned clean. A staged file that is
neither an image, a PDF, text, nor a compressed helper transcript is left out
and listed as text that cannot be extracted.

The scanners read text. Leaving out every image and PDF would leave out
material the owner considers crucial, so their text is extracted and scanned
instead; compressed helper transcripts are decompressed and text is decoded
the same way. Every piece of extracted, decompressed, or decoded text goes
into the working folder's text folder as `<text>/<number>.txt`, numbered from
one counter for the whole run. An index file kept beside the text folder (not
in it), under the working folder's privacy rule, records which staged file
each number came from; for text extracted or decoded from inside other text,
the index names the outermost staged file. A finding in a numbered file drops
the staged file the index names, and a dropped main transcript drops its whole
session.

Each staged file is classified by its content, with
`file --brief --mime-type`, never by its name: an upload keeps whatever name
its user gave it, and a tool result can hold binary bytes behind a
text-looking name.

- **Images** (`image/png`, `image/jpeg`, `image/gif`, `image/webp`,
  `image/tiff`, `image/bmp`, `image/x-ms-bmp`): run `tesseract` on each, with
  English text data.
- **PDFs** (`application/pdf`): run `pdftotext` on each for its text layer,
  and also render every page with `pdftoppm` and run each page through
  `tesseract`, appending to the same text file. A PDF with a text layer can
  still hold pages that are images.
- **Text** (`text/*`, `application/json`, `application/x-ndjson`, and an empty
  file, `inode/x-empty`): scanned as it is, decoded whether or not it holds
  JSON, and searched for base64 runs, as the items below say.
- **Compressed helper transcripts** (`agent-<id>.jsonl.zst` in a session's
  `subagents/`): a separate tool may have compressed a helper transcript in
  place. It is packed as it is, but decompressed with `zstd` into a numbered
  file in the text folder before checking. If the decompressed bytes classify
  as text, they are treated like any transcript (scanned, decoded, searched
  for base64 runs, and read for age). One that cannot be decompressed, or
  whose decompressed bytes are not text, is left out as text that cannot be
  extracted.
- **Anything else**, such as HEIC or AVIF photos, other archives, and office
  documents, counts as a file whose text cannot be extracted.
- **Decoding text and JSON.** A transcript stores message text as JSON, so a
  line such as `service_api_key = "<32 random letters and digits>"` is saved
  with its quotes escaped; in a test on made-up data, gitleaks flagged none of
  several such forms in the raw file while it flagged them all once decoded.
  Plain tool output such as a grep hit can hold a key with escaped quotes
  too, and in a test gitleaks flagged it only after unescaping. So every
  staged text file, whether or not it holds JSON (and every decompressed
  helper transcript and decoded base64 run that classifies as text), is
  decoded the same way into numbered files in the text folder, indexed like
  extracted text. The decoded text is scanned with the raw file, not instead
  of it. Decoding parses the file as JSON, or line by line as JSON lines;
  writes each string unescaped; writes each short string field (under 400
  characters) also as `name = "value"`; and keeps unescaping text that is
  itself escaped or nested JSON, up to four levels, writing each level. A line
  that is not valid JSON is unescaped as plain text. Image, PDF, and base64
  extraction (below) applies to the decoded strings too.
- **Base64 runs in text.** Claude Code stores an image that was pasted, or
  that a tool read, as base64 inside transcripts and tool results, and other
  payloads can be stored the same way. So in every staged text file,
  decompressed helper transcript, and decoded string, whatever its name and
  whether or not it parses as JSON:
  1. Replace the JSON escape `\/` with `/`.
  2. Join consecutive lines that hold only base64 characters when they have
     the shape of wrapped `base64` output: every line but the last has the
     same length, from 60 to 76 characters, and the last is no longer and may
     end in `=` padding. A line that is shorter than the ones before it, or
     that ends in `=`, is the last one joined.
  3. Find every run of 256 or more standard base64 characters (`A–Z`, `a–z`,
     `0–9`, `+`, `/`), with any `=` padding after it.
  4. Decode each run, restoring its padding if it lacks it; a single leftover
     character, which cannot be decoded, is dropped. Keep the decoded bytes
     even when the decoder rejects the run's last group, as GNU `base64 -d`
     does when that group's unused bits are not zero.
  5. Classify the decoded bytes by content, as above:
     - an image or a PDF has its text extracted as above, and if extraction
       fails, the file is left out;
     - text is scanned, decoded, and searched for runs the same way;
     - anything else has its printable strings (`strings -n 8`) scanned, and
       searched for runs the same way.

  No payload's shape, label, or file name decides whether it is looked at.

An image, PDF, compressed helper transcript, or decoded run whose text is
clean is packed with its file (compressed helper transcripts as compressed).
One whose text shows a credential is left out. An image or PDF whose text
cannot be extracted (the tool fails, or the PDF is encrypted), a compressed
helper transcript that cannot be decompressed, and a staged file of any other
class are left out too. A photo with no text in it, where `tesseract` succeeds
and finds nothing, is clean.

Each run lists for the owner, by path, every file whose text showed a
credential and every file whose text could not be extracted. They stay on disk
until the owner decides. OCR misreads text even in sharp screenshots, dropping
or inserting characters, and the scanners themselves pass some credentials
that are read correctly: gitleaks skips generic passwords that contain no
digit (it flagged none of 96 such test values, passphrases among them) and
some that contain a common word, and trufflehog has no rule for a generic
password. In a test with sharp images of generic passwords, about one in ten
was not flagged (between 1 in 40 and 1 in 5 per batch); the test did not
separate OCR misreads from scanner misses, and both occurred. OCR reads
provider tokens such as `ghp_…` worse. A credential shown in an image can
therefore pass both scanners, and so can a generic password in plain text.

JSON decoding and the search for base64 runs have limits of their own. Content
inside a decoded run that `file` classes as neither an image, a PDF, nor text
is read only for its printable strings of 8 or more single-byte characters,
which compressed or encrypted content (archives, audio, image formats other
than those listed above, such as HEIC, and opaque blobs such as thinking
signatures) barely has. gitleaks reads single-byte text only, and trufflehog,
which also reads UTF-16, has no rule for a generic password or key, so a
generic credential in UTF-16 text, whether a staged file or a decoded run, is
not found, and UTF-16 text inside content read for its strings is not
extracted. A run shorter than 256 characters (about 190 bytes), escaped or
nested JSON beyond four levels, base64 next to or split by an escape other
than `\/` outside decoded text (or nested past four levels), base64 wrapped in
lines that hold anything else or that are narrower than 60 or 77 to 255
characters wide, base64 in the URL-safe alphabet, and other encodings, such as
hex, are scanned only as the text they are. The join cannot tell where one
payload ends and the next begins. A wrapped dump that comes directly below a
line that leaves a join open (a full-width line of another dump, or a single
line of 60 to 76 base64 characters that does not end in `=`), and is no wider
than that line, has its first line joined to the run above. A dump as wide as that line is
carried inside its run, and only the payload at the start of a run is
classified; a narrower dump loses its first line and is decoded without its
start. Either way, the dump's payload is not read. The owner accepts these
risks—text recognition's, the scanners' own misses, and the decoding and
base64 limits above—and images whose text contains random-looking strings are
not held back.

The run needs `file`, `base64`, `strings`, `gitleaks`, `trufflehog`,
`tesseract` with English text data, `pdftotext`, `pdftoppm`, `jq`, `zstd`, and
`fuser`. If any is missing, the run stops before selecting.

## Settings

Every setting this document uses lives in one private local file,
`~/.config/claude-data/archive.toml`:

- `age_cutoff_days`: age cutoff in days (default `60`).
- `warning_min_freeable_gib`: minimum GiB a run would free before suggesting
  one on a disk warning (default `1`).
- `warning_min_interval_days`: minimum days since the last run or declined
  suggestion before suggesting one on a disk warning (default `7`).
- `working_dir`: full path to the working folder (rule 2).
- `working_mount_point`: mount point of the working folder's filesystem
  (rule 2).
- `held_projects_path`: path to the held-projects file (rule 7).
- `seat_records_path`: path to the standing-seat records.
- `restore_note_path`: path to the restore note.
- `run_record_path`: path to the run record.

A run stops without changing anything if the file is missing or unreadable, or
if a setting it needs is missing (a number with a stated default uses the
default).

## Procedure

Each run covers the kinds the owner agreed to, with the age cutoff in force
(60 days now; see [Scope](#the-owners-questions)).

**Proposing a run.** Check the private local run record (path from a setting,
beside the restore note): stop if it exists and is unreadable, or if it holds
an unanswered suggestion newer than any run or decline. Follow the triggers in
[When](#the-owners-questions); compute what a run would free as the total of
what step 3 would select (which changes nothing) and show it with the
standing-seat list from the seat records. Record the suggestion time as
unanswered in the run record when made; when the owner answers, mark it
answered, and if they decline, also record the decline time and stop.

1. **Recover.** Every run starts by recovering from an earlier one. First,
   before looking for the working folder, confirm that its mount point is
   mounted on a filesystem other than the home filesystem; if not, stop
   without changing anything. Before renaming anything, check whether the
   working folder exists: another run may still be using it, so if it exists, change
   nothing until the owner confirms that the run which made it has ended (if
   not, stop without changing anything). A leftover working folder can hold
   credentials, so recovery does not wait for the next trigger: an agent
   that finds a run was cut off starts this step at once and asks. Next,
   rename back every `*.archive-aside` file in the data directory; if the
   original name exists again, keep both (leaving the renamed file under its
   `.archive-aside` name) and tell the owner. Then, if the working folder
   exists, put files back, then delete the folder (except as below). To put
   files back: removal starts only after step 8's checks, so if the folder
   holds no read-back tarball that passes them, nothing was removed.
   Otherwise, extract from that tarball at the data directory, overwriting
   nothing, every hash-listed file that is missing. The put-back has failed
   if any hash-listed file is then missing or does not have its recorded
   hash: delete everything in the folder except the two tarballs and the
   hash list, name those files to the owner, and stop. The two tarballs and
   the hash list stay until the named files are back (recovery extracts each
   once a cut-short copy is out of the way) or, after being told which files
   are missing or differ, the owner says to leave them as they are (a live
   file can legitimately differ from its recorded hash, as when a session was
   kept or resumed). When the owner says so, recovery deletes the working
   folder without putting back or checking anything.
2. **Measure.** Run `claude-data-disk-check`, with `--repo` for repositories
   whose worktrees matter, and keep its output for the run's report. Its
   figures go by file dates, so they can differ from what a run selects. Do
   not publish the figures.
3. **Select.** First, read the desktop app's own session records (`cwd`,
   `originCwd`, `cliSessionId`, and `priorCliSessionIds`) and three private
   local records whose paths are settings: the held-projects file (rule 7),
   the seat records (each entry identifies a seat's desktop app session
   record; this list is shown with each proposal), and the restore note (one
   line per restore with session ID and time). Stop without changing anything
   if the held-projects file is missing, unreadable, or holds no name (unless
   `none` under rule 7); if the seat records cannot be read, list no seat
   without saying `none`, or list a seat with no readable app record naming a
   `cliSessionId`; if the desktop app's own session records cannot be read,
   none is found, or none has `cliSessionId`; or if the restore note exists
   and is unreadable. List the candidates using the age measure in
   [Scope](#the-owners-questions): for the archived kinds, whole sessions older
   than the cutoff, together with each session's `uploads/<session>/`, and plan
   files older than the cutoff; for the removed kinds, files older than the
   cutoff. (Read a compressed helper transcript `agent-<id>.jsonl.zst` for its
   timestamps and `cwd` entries through a pipe with `zstd -dc`, writing no
   file.)
   A file whose name ends in `.archive-aside` is never selected or packed,
   and does not by itself count as a session file. A session with any file
   that already has a `.archive-aside` file beside it is not selected, nor is
   such a plan file or removed-kind file; the owner is told.
   Check `sessions/` in the data directory: a session counts as running if a
   record there names it and that process is alive; a record that cannot be
   read counts as running (if it cannot be tied to one session, no session is
   cleared as not running). Never select a listed standing seat's
   `cliSessionId`, however old; its prior transcripts—including any in
   `priorCliSessionIds`—and every session not listed are ordinary (including
   ones archived in the app) and qualify by the normal age rule. Leave out
   those current standing-seat transcripts, every
   session matching a held project (rule 7), and every running session—along
   with all of their files across archived and removed kinds—recording them
   for the report. While any project is held, leave out any removed kind or
   removed-kind file that cannot be traced to a session. The paste cache is a
   candidate only once its precondition has been met.
4. **Find citations.** Search the places that cite these files by path (local
   notes, agent memory, the owner's repositories, and their issues and pull
   requests) for the candidates' paths and session IDs. Mark each cited file
   as kept in place.
5. **Stage and check for credentials.** Before writing anything at the
   working folder's path, confirm again that its mount point is mounted on a
   filesystem other than the home filesystem (stopping otherwise), so nothing
   silently lands on another filesystem. Create the working folder at that
   path with `mkdir -m 700` (without `-p`), so it is readable by the owner
   only, whatever its parent allows, and stop if it exists; create a staging folder inside it. Copy the archive candidates
   into the staging folder, with paths relative to the data directory; a
   session's `mcp-tasks/` is never packed or counted. Each copy is an
   independent file, never a hard link to the live file (so not `cp -l` or
   `rsync --link-dest`): a session that writes to a linked file would change
   the staged bytes after their check. Record the SHA-256 of each copy in a hash
   list kept beside the staging folder, not in it. Right after copying, and
   before anything is scanned, for each selected session, list its live files
   again (ignoring `.archive-aside` files and keeping that listing in the
   working folder) and hash each one: the list must name exactly the files
   copied, each hash must equal its copy's (hashes, not file dates, detect
   changes since copying), and the session must still be older than the
   cutoff by the age measure in [Scope](#the-owners-questions) (re-checked
   from the copied transcripts, falling back to the live file's date where a
   transcript has no readable timestamp, and from the private local restore
   note). Otherwise the whole session is dropped from the run, its copies are
   deleted from the staging folder, its entries are dropped from the hash
   list, and it is listed in the report. Each copied plan file's live file
   must still hash the same as its copy and be older than the cutoff (by its
   file date) too, or its copy is deleted from the staging folder, dropped
   from the hash list, and listed in the report. Classify every remaining
   staged file by its content, decompress every compressed helper transcript
   (`agent-<id>.jsonl.zst`), decode every staged text file (whether or not it
   holds JSON) and decompressed helper transcript, and extract the text of
   every image and PDF, and of every base64 run in staged text, decompressed
   helper transcripts, and decoded strings, into numbered files in the working
   folder's text folder, recording each numbered file's outermost staged
   source in the index file beside it, as
   [Images, PDFs, and other binary files](#images-pdfs-and-other-binary-files)
   says. Run the canary probe (including the decoded-text canary), then check
   the staging folder and the text folder with both scanners, as
   [Credential scanners](#credential-scanners) says; none of them writes into
   either folder. Each staged file that a scanner flags, directly or through
   a numbered file in the index, each file whose path gitleaks skips, and
   each file whose text cannot be extracted (including a compressed helper
   transcript that cannot be decompressed), is deleted from the staging
   folder, dropped from the hash list, and listed by path. A session whose
   main transcript is dropped is dropped whole. For the first run, count how
   many sessions are left out because trufflehog matched a thinking signature
   (taken before deleting the report, as
   [Credential scanners](#credential-scanners) says). Never print, quote, or
   log a matched value.
6. **Pack.** Pack the staging folder, and nothing else, into one tarball per
   effort in the README's layout, under project `claude-code-data` and effort
   `<kinds>-through-<YYYY-MM-DD>`, with its `MANIFEST.md` and `.sha256` file.
   Build them in a subfolder of the working folder. The manifest says which
   kinds, which age cutoff, which sessions, and which files were left out and
   why. Read the tarball's file list back and compare it with the hash list:
   they must name the same files. Then hash each file in the local tarball
   and compare with the hash list: each must have its recorded hash. Step 8's
   check that the read-back tarball hashes the same as the local one then
   carries this proof to the store. If either comparison fails, stop: store
   nothing, remove nothing, then clean up and report as step 11 says.
7. **Store.** Store the entry under
   `claude-code-data/<kinds>-through-<YYYY-MM-DD>` with the README's commands.
   Entries are write-once: a later run makes a new dated tarball.
8. **Verify.** Read the tarball back from the store into an empty subfolder
   of the working folder, by the README's restore command, and require its
   SHA-256 to equal the local tarball's. Then hash each file in the read-back
   tarball and compare with the hash list: the tarball must hold exactly the
   hash list's files, each with its recorded hash. If anything differs or the
   read-back fails, stop: remove nothing, then clean up and report as step 11
   says. Report an entry already stored that fails this check to the owner as
   possibly holding unscanned bytes.
9. **Remove.** Removal treats each session in the verified tarball (its main
   transcript, its session folder's packed files, and its packed uploads) as
   one unit, removed whole or not at all. Cited files stay in place as rule 3
   says; leaving them is not a failed check. A session's `mcp-tasks/` is
   never packed or counted, and a leftover `.archive-aside` file is never
   overwritten, deleted, or counted as a session file. For each session:
   1. Rename all of its packed files, other than cited files kept in place by
      step 4, aside in their own directories by appending `.archive-aside`,
      never overwriting an existing `.archive-aside` file; if one already
      exists for any of them, leave it untouched and go to item 3 as a failed
      check. A process that opens the old name from now on creates a new file
      instead of changing this one.
   2. Check every packed file of the session (renamed files under their
      `.archive-aside` names, cited files under their own names) in this
      order: first confirm with `fuser` that no process has it open (`fuser`
      exits `1` both when no process has the file open and when it fails, so
      a file counts as not open only when `fuser`, without `-s`, exits `1`,
      names no process, and prints no error), then confirm its content hashes
      the same as its copy in the hash list. For a renamed file, with the old
      name gone and nothing holding it open, nothing can change it, so the
      hash is final (`fuser` sees only the running user's processes, which is
      what holds this data). Also confirm that no new file has appeared under
      the session's names or folders and that the session is not running
      (re-checking `sessions/` as in step 3); a new file is any file not in
      step 5's post-copy listing (other than `.archive-aside` files) or any
      file at a renamed file's original name.
   3. If every check passes, delete the files item 1 renamed. Otherwise rename
      them back; if a new file has taken an old name meanwhile, keep both,
      leaving the renamed file under its `.archive-aside` name. Name every
      kept file in the report.

   Plan files and files of removed kinds are handled one at a time. While any
   project is held, remove nothing of the kinds or files that cannot be traced
   to a session (rule 7). For each remaining plan file that the verified
   tarball holds, other than cited files kept in place by step 4, rename it
   aside by appending `.archive-aside` (never overwriting an existing
   `.archive-aside` file; if one already exists, leave both in place and
   report it), check it with `fuser` and then its hash as in item 2, and
   delete it or rename it back as in item 3. Remove the remaining files of the
   removed kinds selected in step 3 that the owner agreed to (other than cited
   files kept in place by step 4) the same way, with the check after `fuser`
   being that each is still older than the cutoff (by the age measure in
   [Scope](#the-owners-questions)) and belongs to no session that is running
   (re-checking `sessions/` as in step 3), held, kept as a standing seat's
   current transcript, or kept above (if that session's transcripts were just
   removed above, confirm only that no new transcript or restore record has
   appeared and the session is not running). Keep the files
   kept in place by step 4, the files of sessions left out in step 3, any file
   that cannot be traced to a session while a project is held, and the files
   left out in step 5. Remove nothing else.
10. **Leave pointers.** In local notes and agent memory, name the store
    entry. In public text, write "the cold archive" and
    `claude-code-data/<kinds>-through-<YYYY-MM-DD>` only.
11. **Clean up and report.** A run cleans up the working folder only if it
    created it; one that stops without having created it changes nothing and
    goes straight to reporting. Otherwise, clean up at whatever step the run
    ends or stops, before reporting (the working folder holds copies of
    private data, and a run that stops during step 5 can leave files that
    hold credentials): first rename back any `*.archive-aside` file left by
    step 9, as step 9's item 3 says; **only if the run stopped during step
    9**, put files back the same way as step 1 (after a completed step 9
    nothing is put back); then delete the working folder (including the
    extracted-text index, hash list, and all subfolders and local tarball
    copies), or if putting files back failed, delete everything in it except
    the two tarballs and the hash list, which stay until recovery deletes the
    folder under step 1. If the run completed, record the run time in the
    private local run record. Then tell the owner, in a private channel: the
    entry, what was packed, which sessions were left out as held or as a
    standing seat's current transcript, the list of files whose text showed a
    credential or could not be extracted (and, for the first run, the count of
    sessions left out because trufflehog matched a thinking signature), what
    else was left out and why, what stayed because it is cited or could not be
    traced to a session while a project is held, what stayed because it was open, changed after staging,
    had a new file appear, already had a `.archive-aside` file, was no longer
    older than the cutoff, or belongs to a session that is running or was kept
    (including any file kept under its `.archive-aside` name), any hash-listed
    file that failed put-back (still missing or not matching its recorded
    hash), what was removed, and the check's output before and after.
