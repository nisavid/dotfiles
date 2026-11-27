# Compare a page read with the CLI

The probe tests whether the synced CLI rows reproduce the names, enabled states, and counts in one saved page observation. Run it in the same account context that supplied the page read. Each run is one observation. The result covers those fields for that read. Page source attribution, authored versions, and skill settings require separate evidence.

```sh
plugin-sync probe --page page.json --save-cli listing.json --output comparison.json
```

The command checks the page input, runs `claude plugin list --json`, and saves its stdout byte for byte at the supplied path beside the page read. For a private probe, supply separate fresh paths for the CLI listing and the JSON comparison. Both files grant access only to their owner. Omitting `--output` prints the comparison. The listing remains available for inspection if successful CLI output cannot be parsed. An invalid input, a failed CLI call, or a conflicting destination exits with an error.

To replay a saved pair offline, pass the existing CLI capture as an input. This reads both files without starting the CLI.

```sh
plugin-sync probe --page page.json --read-cli listing.json --output replay.json
```

A saved page can supply a `rows` array containing `name`, `marketplace`, and a boolean `enabled` flag for each observed listing. This format requires both `has_more` and `degraded` to be false. Both probe modes check these flags on portable and positional pages when supplied. A capture from an enabled-only listing covers the rows visible there; it cannot establish which other entries are installed but disabled.

A portable page read declares `row_count` and a `plugins` array. Each row supplies `name` (the plugin identifier before its source suffix), `source`, `layer`, and `state`. The probe validates every row using the same fields as a portable inventory read and checks that an optional `layers` array covers every observed layer. It then selects the `page` layer and requires at least one such row. See [saved reads and results](README.md#saved-reads-and-results) for the portable inventory format.

The probe compares the exact identifier, including case, with CLI rows whose scope is `synced` and whose identifier ends in `@synced`. Identifiers, source names, and scopes must be nonempty and free of leading or trailing whitespace. CLI `enabled` supplies the account-layer state. Duplicate rows retain their counts. A successful empty CLI array leaves all page rows unmatched.

The positional page format identifies its three columns with `fields` set to `["name@marketplace", "display_name", "authored_version"]`. It supports a name-and-count comparison. Equal name counts in this format leave enabled state undetermined. A summary or an untagged desktop listing does not supply a page observation.

Read `status` in the JSON result. `match` means the observed names, enabled flags, and counts agree. `different` includes counted rows in `page_only` and `cli_only`. The probe matches known page states first. Page rows with an unknown state can account for any remaining CLI state under that name. A difference with `state: null` gives a count whose state the probe cannot determine. `inconclusive` names the plugins with missing enabled-state evidence or indistinguishable sources when no difference is established. A CLI ID encodes the synced layer, so when two page sources use the same identifier the probe cannot distinguish them.
