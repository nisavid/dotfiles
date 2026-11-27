# Compare a saved plugin inventory

`plugin-sync` checks a saved inventory against a cited private policy. Run the synthetic example from this documentation directory.

```sh
plugin-sync validate --table example-table.json --baseline example-baseline.md
plugin-sync diff --read example-read.json --table example-table.json --baseline example-baseline.md
```

Validation succeeds silently. Diff prints a single JSON report on success, including when it finds differences. Invalid or insufficient input produces an error on standard error, a nonzero exit status, and no report. [Record a comparison](record.md) describes how to append the result. [Compare a page read with the CLI](probe.md) explains the separate observation needed to evaluate CLI coverage.

## Rule format

Use one version-1 JSON table for a comparison. Select the table for the intended account, baseline revision, and observation layers before running the command. The private table supplies the inventory of desired names as well as exceptions. The baseline is UTF-8 Markdown. Each row must cite a one-based line number and its complete text. The validator checks that text against the supplied baseline. The diff includes the SHA-256 of the baseline, rule table, and saved read.

`counts` gives an inclusive minimum and maximum row count for each observed layer. Choose bounds from independent evidence for the comparison. Use equal bounds for an independently counted snapshot. A range permits real inventory changes and only detects truncation outside that range.

Each rule has the following fields.

| Field | Meaning |
|---|---|
| `name` | Exact case-sensitive identifier. |
| `sources` | Optional nonempty list of interchangeable sources. Omit to match by name from any source. |
| `layer` | Limit the rule to one observed layer. Without this field a match in any covered layer satisfies presence. |
| `want` | `enabled`, `disabled`, `installed` (presence alone), `absent` (report every copy as extra), or `optional` (allow absence). |
| `versions` | `follow-listing`. An ordinary version change produces no difference. |
| `cite` | Object with `line` and `text`. |
| `allowed_states` | Optional observed states acceptable for this rule, such as an installation awaiting a connection. |
| `skills` | Optional object mapping each controlled skill name to its required boolean setting. Other skills are outside the comparison. |
| `single_entry` | When true, count every matched entry, including disabled ones. Use a layer selector for a layer-specific count. |
| `forbidden_versions` | Optional list of exact labels to flag on any matched entry. Requires observed versions. |
| `archive` | Optional archive name relative to the supplied local artifact store. See [archive comparison](archive.md). |

Two rules for the same name must select disjoint sources or layers. For an account-specific exception, pass that account's table. Resolve a changed baseline citation before comparing. Prose interpretation and the completeness of the policy inventory belong to the table author.

## Saved reads and results

A portable read declares the independently observed total in `row_count`. Each object in `plugins` has a name, source, layer, and state. Use `installed` for a presence-only observation. It cannot establish an enabled or disabled requirement. Include `skills`, `version`, and an opaque installed-copy key in `installed` when their checks need them. An optional lowercase hexadecimal SHA-256 in `sha256` accompanies the observed version in an excluded-version check. An optional `layers` array explicitly names the layers observed, including any counted at zero. The complete set must agree with the table. Never fill in missing state from the desired rule.

For an archive check, also pass `--store DIRECTORY --installations FILE`. The JSON object in the latter maps installed-copy keys to directories. Relative directories resolve beside that file. Supply the tree for each observed copy. Missing evidence stops the comparison. The command also accepts saved Desktop objects with a `plugins` array of `id`, `name`, `enabled`, and `installPath` on each row. It derives the source from the qualified ID and never opens the path in the read. Such rows can establish Desktop presence and enablement only.

`missing` lists unsatisfied presence rules. `extra` lists excluded entries, known names outside their allowed sources or layers, and copies beyond the first in one matched layer. `duplicate` lists names enabled in both the `synced` CLI layer and `desktop`. A `page` observation alone establishes neither. `state_mismatch` lists observed plugin or skill settings that differ. `unclassified` preserves unfamiliar names for the operator. `checks` reports each single-entry count, excluded-version observation, and archive comparison with its own `ok` value.

Use the portable read for complete comparisons across layers or for additional observations. A rendered summary without rows cannot establish individual states. A positional page listing without enabled flags can contribute names to the probe.
