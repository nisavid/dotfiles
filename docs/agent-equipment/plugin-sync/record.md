# Record a comparison

Supply the private baseline used for the diff, the successful JSON diff report, and a Markdown file containing the account section you intend to append. Select that section in the calling workflow. Start the UTF-8 section with one to six hash marks in column one, followed by a space or tab and heading text. The title must contain a non-whitespace character before any optional closing hash marks. End the section with LF or CRLF. The command preserves its bytes and the existing baseline, inserting a blank line between the two when needed.

```sh
plugin-sync record --baseline baseline.md --section section.md --report diff.json \
  --evidence evidence.json --checksum evidence.sha256 --output baseline.sha256
```

Both section modes require the report from a policy comparison. A pairwise comparison uses a saved JSON inventory as its baseline. To preserve those inventories for replay, record accepts a UTF-8 Markdown baseline and rejects JSON documents and paths ending in `.json`. The baseline and supplied section must be free of NUL bytes.

Record checks that each reported result agrees with its evidence before writing. A version or SHA-256 pin includes the expected value, the observed value, and whether they match. A mismatch can be recorded as a failed check. For a first append, regenerate an older report if an excluded-version check omits its exclusion list. Retries can reuse that report when it matches the original record evidence.

Record also compares rows within the report. For each name, source, and layer, the per-copy checks must cover the same number of copies. Version and digest observations shared by two checks must agree, including the number of times each value appears. A rule’s copy count must account for checks, setting mismatches, reported excess copies, and distinct duplicate sources within its selection. A cross-layer duplicate can use an observed spelling shared across aliases. It establishes a copy of the named rule in both layers when all-source selectors cover both layers. Names identified by a rule must agree with the classification of extra and unfamiliar entries. Each archive check needs its own installed-copy key. Within that check, each path can occur in only one difference group. To verify the report’s completeness against the saved inventory and rules, rerun the diff with those inputs.

For a private record, supply distinct new paths for the evidence, its checksum, and the current baseline digest. Their parent directories must exist. The baseline hash in the diff report must identify the baseline being extended. Evidence records the report, the SHA-256 of the supplied section, the original baseline length in bytes, and the baseline SHA-256 before and after the append. The checksum file contains the lowercase SHA-256 of the evidence file followed by a newline. On success, `--output` saves the SHA-256 of the current baseline followed by a newline in an owner-only file. Omitting it prints that digest.

Concurrent invocations using the same baseline directory serialize with a file lock. Keep other writers off the baseline during a record because only `plugin-sync record` takes the lock and an edit can still land between the final byte comparison and replacement. The command publishes and checks the evidence and checksum, then saves the optional digest file before atomically replacing the baseline. The files can describe a prospective append while it is pending. Verify completion from the command's success and the SHA-256 of the actual baseline, which should match the saved or printed digest.

After an interrupted run, repeat the same command with the same inputs and destinations. A retry syncs the directories containing the reused files before returning success. Reused evidence, checksums, and baseline digest files must match the expected bytes and be regular files owned by the invoking user with no group or other permissions. The same requirements apply if another writer creates the evidence or checksum during publication. A conflicting or unsafe file stops the append. Use a fresh `--output` path if its destination conflicts or if the baseline has grown since the record. If the recorded section is already present at its recorded offset, a retry leaves it in place, including after subsequent appends. If another record has superseded the input baseline before the append, generate a fresh diff and choose new output paths. Keep private inputs and outputs on a local filesystem that supports file locks and hard links.

## Generate the account section

The command accepts a private UTF-8 JSON object whose keys are opaque references and whose values are distinct single-line section titles. Both references and titles must be printable and free of leading or trailing whitespace. Supply a separate UTF-8 file containing one reference, optionally followed by a newline. References match exactly. Use both paths in place of `--section`.

```sh
plugin-sync record --baseline baseline.md --account-map map.json --account-ref reference.txt \
  --report diff.json --evidence evidence.json --checksum evidence.sha256 --output baseline.sha256
```

The generated section displays the selected title as literal text, counts and lists the findings in each diff group, and reports how many checks failed. Unclassified rows retain the observed state when the report supplies it. Archive check details retain the relative filenames from the diff, including spaces and literal POSIX backslashes. The saved evidence binds the generated section to the same report. Keep both selector inputs distinct from all output files.
