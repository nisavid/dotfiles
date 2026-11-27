# Record a comparison

Supply the private baseline used for the diff, the successful JSON diff report, and a Markdown file containing the account section you intend to append. Select that section in the calling workflow. Start it with a heading and finish it with a newline. The command preserves its bytes and the existing baseline, inserting a blank line between the two when needed.

```sh
plugin-sync record --baseline baseline.md --section section.md --report diff.json \
  --evidence evidence.json --checksum evidence.sha256
```

Choose a new evidence and checksum path for each comparison. Their parent directories must exist. The baseline hash in the diff report must identify the baseline being extended. Evidence records the report, the SHA-256 of the supplied section, the original baseline length in bytes, and the baseline SHA-256 before and after the append. The checksum file contains the lowercase SHA-256 of the evidence file followed by a newline. On success, standard output contains the SHA-256 of the current baseline followed by a newline.

Concurrent invocations using the same baseline directory serialize with a file lock. The command publishes evidence and checksum files before atomically replacing the baseline. After an interrupted run, repeat the same command with the same inputs and destinations. If the recorded section is already present at its recorded offset, a retry leaves it in place, even if subsequent records have appended another section. If another record has superseded the input baseline before the append, generate a fresh diff and choose new output paths. Keep private inputs and outputs on a local filesystem that supports file locks and hard links.

## Generate the account section

The proposed account-map interface accepts a private UTF-8 JSON object whose keys are opaque references and whose values are distinct single-line section titles. Supply a separate UTF-8 file containing one reference, optionally followed by a newline. References match exactly. Use both paths in place of `--section`.

```sh
plugin-sync record --baseline baseline.md --account-map map.json --account-ref reference.txt \
  --report diff.json --evidence evidence.json --checksum evidence.sha256
```

The generated section displays the selected title as literal text, counts and lists the findings in each diff group, and reports how many checks failed. Archive check details retain the relative filenames from the diff, including spaces and literal POSIX backslashes. The saved evidence binds the generated section to the same report. Keep both selector inputs distinct from all output files.
