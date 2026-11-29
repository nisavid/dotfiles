# Compare a saved plugin inventory

`plugin-sync` checks a saved inventory against a cited private policy. Run the synthetic example from this documentation directory.

```sh
plugin-sync validate --table example-table.json --baseline example-baseline.md
plugin-sync diff --read example-read.json --table example-table.json --baseline example-baseline.md \
  --output diff.json
```

Validation succeeds silently. For private comparisons, pass `--output` with a fresh path in your evidence directory. Diff writes a single owner-only JSON report there, including when it finds differences. Omitting `--output` prints the same report. Invalid or insufficient input produces an error on standard error, a nonzero exit status, and no report. [Record a comparison](record.md) describes how to append the result. [Compare a page read with the CLI](probe.md) explains the separate observation needed to evaluate CLI coverage.

## Rule format

Select a version-1 rule table for the intended account, baseline revision, and observation layers. The private table supplies the desired names and exceptions. Store it as JSON so the same file works with `plugin-sync`, JSON editors, and Draft 2020-12 validators. Configure the editor or validator to use the [rule table schema](rule-table.schema.json). See the [synthetic example](example-table.json) for a complete table.

Run `plugin-sync validate` with the UTF-8 Markdown baseline before using the table. It verifies that each citation contains the complete text at the stated one-based line, each selected layer has count bounds, each minimum is at most its maximum, and selectors for the same name are disjoint. It also rejects repeated JSON keys and requires integer literals for the format, bounds, and line numbers (use `1` for the first line). Citation text must contain a non-whitespace character and fit on one line. CR, LF, and CRLF end a line. Unicode separators such as U+2028 remain part of its text. The diff includes the SHA-256 of the baseline, rule table, and saved read.

`counts` gives an inclusive minimum and maximum row count for each observed layer. Choose bounds from independent evidence for the comparison. Use equal bounds for an independently counted snapshot. A range permits real inventory changes and only detects truncation outside that range.

Claude and ChatGPT tables use the same rule fields, including the optional version and digest pins.

| Field | Meaning |
|---|---|
| `name` | Exact case-sensitive identifier. |
| `sources` | Optional nonempty list of interchangeable sources. Omit to match by name from any source. |
| `aliases` | Optional map from a source in `sources` to additional exact listing names. For example, `"aliases": {"chalk": ["dial-legacy"]}` also matches `dial-legacy` from `chalk`. The canonical `name` already matches every source selected by the rule. |
| `layer` | Limit the rule to one observed layer. Without this field a match in any covered layer satisfies presence. |
| `want` | `enabled`, `disabled`, `installed` (presence alone), `absent` (report every copy as extra), or `optional` (allow absence). |
| `versions` | `follow-listing`. Uses the listed version. With no exact or excluded version rule, a version change produces no difference. |
| `expected_version` | Optional exact, case-sensitive version label. The validator rejects a version that the same rule also forbids. |
| `expected_sha256` | Optional exact content digest, written as 64 lowercase hexadecimal digits. An all-zero placeholder cannot serve as the expected digest. |
| `cite` | Object with `line` and `text`. |
| `allowed_states` | Additional states accepted as evidence by the matching rule, such as `awaiting-link`. Every `want` accepts this field. An `absent` rule still reports an entry in a listed state as extra. |
| `skills` | Optional object mapping each controlled skill name to its required boolean setting. Other skills are outside the comparison. |
| `single_entry` | When true, an `optional` rule allows zero or one entry. A required rule needs exactly one. Every matched entry counts, including disabled ones. Use a layer selector for a layer-specific count. |
| `forbidden_versions` | Optional list of exact labels to flag on any matched entry. Requires observed versions. |
| `archive` | Optional archive name relative to the supplied local artifact store. See [archive comparison](archive.md). |

Each alias must differ from its rule’s canonical name. When two rules can match the same spelling, including an alias, their selections for that spelling must be disjoint by source or layer. The command checks those relationships. For an account-specific exception, pass that account's table. Resolve a changed baseline citation before comparing. Prose interpretation and the completeness of the policy inventory belong to the table author.

## Saved reads and results

A portable read declares the independently observed total in `row_count`. Each object in `plugins` has a name, source, layer, and state. Use `installed` for a presence-only observation. A presence-only ChatGPT read establishes installation. An enabled or disabled requirement needs a separate observation of that state. Include `skills`, `version`, and an opaque installed-copy key in `installed` when their checks need them. A row may supply its observed content digest in `sha256`. Each exact constraint requires its own field on every matched copy, including disabled copies. Omitted evidence stops the diff. A different observed value produces a failed check with both values. An excluded-version check also retains the observed digest when available. An optional `layers` array explicitly names the layers observed, including any counted at zero. The complete set must agree with the table. Never fill in missing state from the desired rule.

For an archive check, also pass `--store DIRECTORY --installations FILE`. The JSON object in the latter maps installed-copy keys to directories. Relative directories resolve beside that file. Supply the tree for each observed copy. Missing evidence stops the comparison.

A saved Desktop object has a `plugins` array with `id`, `name`, `enabled`, and `installPath` on each row. The command derives the source from the qualified ID and never opens the path in the read. These rows normally supply the `desktop` layer. For a rule that pins a version or digest, supply a portable read containing that evidence for the copy. The native Desktop row supplies neither value. To compare individual snapshots from different readers under a common policy, declare `inventory` as the table’s only layer. A Desktop snapshot then supplies presence and enablement in that layer. A portable read for the same comparison must label its rows `inventory` and report the state its reader observed. The row-count bounds apply to each read.

For a row selected by a rule, the comparison recognizes the built-in state labels `enabled`, `disabled`, and `installed` and any custom labels in that rule's `allowed_states`. An unlisted custom label stops the comparison and the error identifies the observed name, source, layer, and state. A canonical name outside its rules’ sources or layers appears in `extra`, whatever state the read reports. An alias only identifies its rule within the declared source and layer. An unmatched spelling that is also absent from the canonical names appears in `unclassified`.

`missing` lists unsatisfied presence rules. `extra` lists excluded entries, known names outside their allowed sources or layers, and copies beyond the first in one matched layer. `state_mismatch` lists observed plugin or skill settings that differ. `unclassified` preserves unfamiliar names with their observed states, including custom labels. `checks` reports each single-entry count, exact version or digest comparison, excluded-version observation, and archive comparison with its own `ok` value.

`duplicate` identifies names enabled in both the `synced` CLI layer and `desktop` by listing the two `layers`. It checks the canonical names selected by rules and also checks shared observed spellings. For each shared spelling, the report uses the canonical name if exactly one is selected across those rows. It uses the observed spelling if the rows select different canonical names or none at all. Each reported name appears once for the two layers. Within a single layer, it reports the canonical `name`, the `layer`, and the observed `sources` in two cases. A required copy and an explicitly excluded copy of the same name produce one finding per source pair, even if either copy is disabled. An excluded copy seen alone is still extra. A `single_entry` rule that matches copies from multiple sources in one layer produces one finding listing those sources.

Use the portable read for complete comparisons across layers or for additional observations. A rendered summary without rows cannot establish individual states. A positional page listing without enabled flags can contribute names to the probe.

## Compare two saved inventories

When one read serves as the baseline, select pairwise mode and supply both files. The table has an empty rules array and separate inclusive row-count bounds for each input. Choose the bounds from independent counts for the two observations. For example, two independently counted three-row reads use this descriptor.

```json
{"format": 1, "counts": {"baseline": [3, 3], "read": [3, 3]}, "rules": []}
```

```sh
plugin-sync diff --pairwise --baseline first.json --read second.json \
  --table counts.json --output pairwise.json
```

Pairwise mode validates the descriptor and both reads before publishing the report. It accepts saved Desktop rows and portable reads of a single `inventory` layer. Each portable row must report `enabled`, `disabled`, or `installed`. It compares exact observed names, counts all installed copies including disabled ones, and lists names present on only one side. For shared names with versions on every copy, it compares the two lists of version labels, including their multiplicities. Shared names with any unobserved version appear in `version_not_observed`. Desktop install paths are never opened. An opaque listing name remains opaque. Policy comparisons and `validate` still require nonempty cited rules.
