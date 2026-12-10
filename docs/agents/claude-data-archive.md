# Archiving old Claude Code data

> **DRAFT: awaiting the owner's approval.** No archiving or removal under this
> procedure may run until the owner approves it. Approval of the procedure
> does not start a run: each run also needs the owner to ask for it or agree
> to it. Until both, the only permitted step is running
> `claude-data-disk-check`, which reads metadata and changes nothing.

Claude Code keeps its data for ten years (#650, #662), so old data has to
leave the home filesystem some other way (#663). This procedure moves the old data worth keeping to the cold archive and removes data that is
not worth keeping, kind by kind. The kinds, their paths, and the check that
measures them are in [Claude Code data on disk](../CLAUDE_CODE_DATA.md).

The cold archive's README holds its layout, its rules, and the commands that
store and restore an entry. Read it before the first run in a task, and take
every store and restore command from it. This document gives none.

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
   holds a credential, and tell the owner which files were left out. Name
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
| `transcripts` | Archive, a whole session at a time | The primary record of each session. Reports cite transcripts, and nothing can regenerate them. They are plaintext and can hold anything a tool read or printed, credentials included, so rule 2 applies to every file. |
| `tool-results` | Archive with their session | Part of the session's record: the transcript points to these files, and some hold output the transcript does not repeat. They can hold the same secrets as transcripts. Images and other binary files are handled as described in [Files the credential check cannot read](#files-the-credential-check-cannot-read). |
| `paste-cache` | Remove | Never packed. Removed only after the transcript copy is confirmed; see [The paste cache](#the-paste-cache). |
| `uploads` | Archive with their session | The transcript refers to them by path, and the host may hold the only copy. Most are photos or documents, which the credential check cannot read; see [Files the credential check cannot read](#files-the-credential-check-cannot-read). |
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

### Files the credential check cannot read

A credential check reads text. It cannot clear an image, a PDF, an archive,
or another binary file, yet a screenshot or a photographed document can show
a credential. Such files in an archived kind are not packed by default: the
run lists them for the owner, who decides per file or per run. Until the
owner decides, they stay on disk.

## Procedure

Each run covers the kinds and the age the owner agreed to.

1. **Measure.** Run `claude-data-disk-check`, with `--repo` for repositories
   whose worktrees matter, and keep its output for the run's report. Do not
   publish the figures.
2. **Select.** List the candidates: for the archived kinds, whole sessions
   whose transcript and session files were all last modified before the
   agreed age, together with that session's `uploads/<session>/`, and plan
   files older than that age; for the removed kinds, files older than that
   age. Leave out everything of a session that is still running or was used
   since the cutoff. The paste cache is a candidate only once its
   precondition has been met.
3. **Find citations.** Search the places that cite these files by path (local
   notes, agent memory, the owner's repositories, and their issues and pull
   requests) for the candidates' paths and session IDs. Mark each cited file
   as kept in place.
4. **Stage and check for credentials.** Create a new staging folder that only
   the owner can read, outside every repository and synced folder. Copy the
   archive candidates into it, with paths relative to the data directory,
   and record the SHA-256 of each copy in a hash list kept beside the
   staging folder, not in it. Check every file in the staging folder with a
   credential scanner, which writes nothing into the staging folder: its
   reports go beside it, and hold paths, never matched values. Each file that holds a credential, and each file the
   scanner cannot read as text, is deleted from the staging folder, dropped
   from the hash list, and listed by path. Never print, quote, or log a
   matched value.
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
   agreed age and belongs to no running session. Keep the files kept in
   place by step 3. Remove nothing else.
9. **Leave pointers.** In local notes and agent memory, name the store
   entry. In public text, write "the cold archive" and `<project>/<effort>`
   only.
10. **Clean up and report.** Delete the staging folder, the hash list, the
    scanner's reports, the local tarball with its `MANIFEST.md` and
    `.sha256` copies, and the read-back folder, unless the cold archive's
    README says to keep one of them. Do the same at whatever step a run
    stops, before reporting: these hold copies of private data, and a run
    that stops during step 4 can leave files that hold credentials. Then tell the owner,
    in a private channel: the entry, what was packed, what was left out and
    why, what stayed because it is cited, what stayed because it changed
    after staging or belongs to a running session, what was removed, and the
    check's output before and after.

## Open questions for the owner

- Approve, or change, the decision for each kind, the paste cache included.
- The age past which data is archived or removed.
- The cold archive `<project>` and `<effort>` names for these entries, for
  example `claude-code-data/<kinds>-through-<YYYY-MM-DD>`.
- Which credential scanner the run uses.
- How a run tells that a session is running, for steps 2 and 8 (for
  example, from the running-session records in `sessions/` in the data
  directory).
- Where the staging folder lives: it must be private and local, and it
  briefly holds a full copy of every candidate, credentials included.
- Approve the paste cache's precondition: removal waits until a fabricated
  session shows that the transcript keeps the full text of a large paste.
