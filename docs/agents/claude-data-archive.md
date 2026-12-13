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

**Restorable?** Yes, as a conversation, in the terminal. Three made-up
sessions were created headless from new empty folders, archived, deleted, and
restored (Claude Code 2.1.341, 2026-12-10); each test touched only its own
session's files. The first two tests also packed and restored the session's
`file-history/<session>/` and `session-env/<session>/` folders, which a run
never packs. The third packed only what a run packs, and this answer rests on
it:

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

No test had uploads, so whether a resumed session reads restored uploads is
untested.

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

**Desktop app: the owner checks it before this change merges.** Whether the
desktop app lists and opens a restored session has not been checked yet. The
owner runs the check below before this change merges, and its result replaces
this paragraph. No agent can run it: the check needs the app quit and
reopened, and quitting it would stop every session running in it, including
the agent doing the check, the agents it reports to, and the standing seats.
A second app instance on a throwaway profile would avoid the quit, but it
would hold none of the main profile's sessions, so it could not show whether a
restored session comes back. The check does to a made-up session what a run
does:

1. In the desktop app, start a Code session in a new empty folder, give it
   only harmless invented text, and note its session ID. Its transcript should
   be `projects/<project>/<session>.jsonl` in the data directory. If it is not
   there, stop and record that, because a run would then not reach desktop
   sessions at all.
2. Quit the app. Archive the transcript, with the session folder beside it
   (its tool results) and `uploads/<session>/`, where they exist, but leave
   out the session folder's `mcp-tasks/`, which a run never packs. Delete what
   was archived and `file-history/<session>/`, and leave
   `session-env/<session>/` and any `mcp-tasks/` in place. Reopen the app and
   confirm that it no longer opens the session.
3. Quit the app again and restore the archived files as the restoring trap
   below says: reopening the app may have recreated some of the session's
   folders. Reopen the app and check that the session is listed, opens with
   its history, and can continue.

So these are usable backups of the conversation, not only forensic copies, at
least in the terminal. They do not restore the session's working state: the
files it changed, its checkpoints, or its worktree.

Restoring has one trap. Opening or resuming the session while its files are
gone can recreate some of its folders, such as `file-history/<session>/` or
the session folder beside the transcript, and possibly its transcript, with new
contents. Before restoring, move any recreated folder or transcript aside,
except the session folder: a run leaves that folder in place when it holds
`mcp-tasks/`, so a restorer cannot tell one the session recreated from the
one the run left. Extract the tarball without overwriting anything, into the
session folder if it still exists: for example with `tar --keep-old-files`,
which reports an existing file as an error and leaves it as it is. The
tarball holds no `session-env/<session>/` and no `mcp-tasks/`, so leave those
as they are.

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
staged files classified as images or PDFs (which are checked through their
extracted text), write a file at the same relative path in a canary folder
beside the staging and text folders, under the staging folder's rule, holding
one fabricated generic key line, such as
`service_api_key = "<32 random letters and digits>"`. Run the gitleaks
command on the canary folder. A path whose canary is not flagged is one
gitleaks skips: the staged file it belongs to is left out, and listed with
the files whose text could not be extracted.

### Images, PDFs, and other binary files

**The governing rule.** A staged file is packed only if the text of every
image and PDF in it (the file itself, or a decoded base64 run) was extracted,
and all its text, as written and as decoded, scanned clean. A staged file
that is neither an image, a PDF, nor text is left out and listed as text that
cannot be extracted.

The scanners read text. Leaving out every image and PDF would leave out
material the owner considers crucial, so their text is extracted and scanned
instead. Each piece of text goes into a text folder beside the staging folder,
under the same rule, at the staged path with `.txt` appended, never replacing
a suffix: `uploads/<session>/photo.png` gives
`<text>/uploads/<session>/photo.png.txt`. Under the image's own name,
gitleaks would skip the text.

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
  file, `inode/x-empty`): scanned as it is, and searched for base64 runs, as
  the next item says.
- **Anything else**, such as HEIC or AVIF photos, archives, and office
  documents, counts as a file whose text cannot be extracted.
- **Base64 runs in text.** Claude Code stores an image that was pasted, or
  that a tool read, as base64 inside transcripts and tool results, and other
  payloads can be stored the same way. So in every staged text file, whatever
  its name and whether or not it parses as JSON:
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
     - text or JSON is scanned, and searched for runs the same way;
     - anything else has its printable strings (`strings -n 8`) scanned, and
       searched for runs the same way.

  Each result goes to `<text>/<staged path>.block-<n>.txt`. A finding in it
  drops the file that holds the run, and a dropped transcript drops its whole
  session. No payload's shape, label, or file name decides whether it is
  looked at.

An image, PDF, or decoded run whose text is clean is packed with its file. One
whose text shows a credential is left out. An image or PDF whose text cannot
be extracted (the tool fails, or the PDF is encrypted) is left out too, and so
is a staged file of any other class. A photo with no text in it, where
`tesseract` succeeds and finds nothing, is clean.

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

The search for base64 runs has limits of its own. Content inside a decoded run
that `file` classes as neither an image, a PDF, nor text is read only for its
printable strings of 8 or more single-byte characters, which compressed or
encrypted content (archives, audio, image formats other than those listed
above, such as HEIC, and opaque blobs such as thinking signatures) barely has.
gitleaks reads single-byte text only, and trufflehog, which also reads UTF-16,
has no rule for a generic password or key, so a generic credential in UTF-16
text, whether a staged file or a decoded run, is not found, and UTF-16 text
inside content read for its strings is not extracted. A run shorter than 256
characters (about 190 bytes), base64 next to or split by an escape other than
`\/` (such as `\n` inside a JSON string), base64 wrapped in lines that hold
anything else or that are narrower than 60 or 77 to 255 characters wide,
base64 in the URL-safe alphabet, and other encodings, such as hex, are scanned
only as the text they are. The join cannot tell where one payload ends and the
next begins. A wrapped dump that comes directly below a line that leaves a
join open (a full-width line of another dump, or a single line of 60 to 76
base64 characters that does not end in `=`), and is no wider than that line,
has its first line joined to the run above. A dump as wide as that line is
carried inside its run, and only the payload at the start of a run is
classified; a narrower dump loses its first line and is decoded without its
start. Either way, the dump's payload is not read. Whether to accept these
risks, OCR's, and the scanners' own misses is an open question for the owner.

**Reviewing this step.** A review checks that the rule does what this section
says and that the limits above are stated truly. An encoding listed above as
a limit is not a finding, and neither is a payload's shape, label, or file
name, because the rule uses none of them.

The run needs `file`, `base64`, `strings`, `gitleaks`, `trufflehog`,
`tesseract` with English text data, `pdftotext`, `pdftoppm`, and `jq`. If any
is missing, the run stops before staging.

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
   archive candidates into it, with paths relative to the data directory.
   Each copy is an independent file, never a hard link to the live file (so
   not `cp -l` or `rsync --link-dest`): a session that writes to a linked
   file would change the staged bytes after their check. Record the SHA-256
   of each copy in a hash list kept beside the staging folder, not in it.
   Classify every staged file by its content, and extract the text of every
   image and PDF, and of every base64 run in a text file, into the text
   folder, as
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
   the hash list: they must name the same files. Then hash each file in the
   local tarball and compare with the hash list: each must have its recorded
   hash. Step 7's check that the read-back tarball hashes the same as the
   local one then carries this proof to the store. If either comparison
   fails, stop: store nothing, remove nothing, then clean up and report as
   step 10 says.
6. **Store.** Store the entry with the README's commands. Entries are
   write-once: a later run makes a new dated tarball.
7. **Verify.** Read the tarball back from the store into an empty folder
   under the same rule as the staging folder, by the README's restore
   command, and require its SHA-256 to equal the local tarball's. Then hash
   each file in the read-back tarball and compare with the hash list: the
   tarball must hold exactly the hash list's files, each with its recorded
   hash. If anything differs or the read-back fails, stop: remove nothing,
   then clean up and report as step 10 says. Report an entry already stored
   that fails this check to the owner as possibly holding unscanned bytes.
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
- Text recognition misreads text even in sharp screenshots, and the scanners
  pass some credentials that are read correctly, such as generic passwords
  that contain no digit. In a test with sharp images of generic passwords,
  about one in ten was not flagged (between 1 in 40 and 1 in 5 per batch),
  from the two causes together, so a credential shown in an image, or a
  generic password in plain text, can pass both scanners. The search for
  base64 runs has limits too: content inside a run that is not an image, a
  PDF, or text is read only for printable strings, generic credentials in
  UTF-16 text are not found, and short runs, other escapes, other wrapping, a
  dump directly below another base64 line, URL-safe base64, and other
  encodings are scanned only as written, as [Images, PDFs, and other binary
  files](#images-pdfs-and-other-binary-files) lists. Do you accept those
  risks, or should each run also hold back, for you to look at, every image
  whose text contains a long random-looking string?
- trufflehog's provider rules can match the random text of thinking
  signatures, and a match leaves the whole session out. With fabricated
  transcripts holding 400 random signatures, that happened in 5 of 19 test
  runs (real signatures were not tested), so a run may leave out many sessions
  that used extended thinking and reclaim less space than expected; such
  sessions appear in the run's list of flagged files. Do you accept that, or
  should the procedure change before you approve it?
- Approve the paste cache's precondition: removal waits until a fabricated
  session shows that the transcript keeps the full text of a large paste.
