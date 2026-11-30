# Codex worker profile for caller-owned workers

Select the `caller-owned-worker` profile when you start a Codex worker that
needs the local bridge plugins, such as a Codex review that uses Tricritical.
The profile enables one local copy of each bridge plugin and disables their
known remote copies for that worker only. It is opt-in: any launcher may use
it, none has to, and the main Codex profile keeps its own plugin settings.

A caller-owned worker is a process or chat whose caller controls its task and
lifecycle. The operator's existing Desktop chats are not caller-owned workers,
and this profile never becomes their default.

## Source and precedence

| Part | Source | Installed as |
| --- | --- | --- |
| Profile | `home/dot_codex/caller-owned-worker.config.toml` | `$CODEX_HOME/caller-owned-worker.config.toml` (normally `~/.codex/`) |
| Converter | `home/private_dot_local/bin/executable_codex-worker-profile.tmpl` | `~/.local/bin/codex-worker-profile` |
| Claude launcher | `home/private_dot_local/private_state/dotfiles-orchestrator/codex_dispatch.py` | `~/.local/state/dotfiles-orchestrator/codex_dispatch.py` |
| Claude sender | `home/private_dot_local/private_state/dotfiles-orchestrator/codex_send.py` | `~/.local/state/dotfiles-orchestrator/codex_send.py` |

The profile is a Codex profile-v2 file: ordinary top-level tables, not a
`[profiles.<name>]` table. It holds plugin enablement only: nine
`@api-bridge-collection` entries on, the nine matching `@created-by-me-remote`
entries off, `impeccable@openai-curated-remote` off, and this default:

```toml
[plugins._default]
enabled = true
```

The default is load-bearing. Codex replaces a configured entry with
remote-installed metadata of the same key, and honors explicit plugin entries
only while `plugins._default` exists. Without it, a remote copy that the
account publishes later can load despite its `false` entry. With it, the
covered remote identities stay off whether or not their metadata is cached.
It also makes other inherited `false` plugin entries effective; it does not
enable a source-disabled package, and marketplace policy still applies.

The shipped file's SHA-256 is
`19ead8482bf5603931d97c1058db6f928dbc314fdade31560d908636e08a1d86`. It differs
from the reviewed design candidate
(`52a2f8254d81db8214d55664f88063bc91d683ef5f64f688d816347195f36570`) only in
its first comment line. A test pins that the parsed plugins table is unchanged
and pins the reworded first line; it does not check other comment lines.

The main config template (`modify_private_config.toml.tmpl`) gains no profile
selector and no plugin entries. The profile is a sibling file.

Codex 0.172.0 orders its layers as base user config, the selected profile-v2,
project layers, then session overrides; managed requirements still prevail.
The two selection routes therefore sit at different precedence:

- **Native profile-v2** (`codex --profile caller-owned-worker exec …`) places
  the profile below project config. Codex `app-server` rejects `--profile`.
- **The converter's session overlay** (`codex -c plugins=<table> …`) places the
  same settings above project config. It works for `exec` and `app-server`.

Use the session overlay for both unless a launcher has verified that the lower
native precedence is what it needs. Never combine the two routes, and never let
a later thread or `-c` setting reverse the selected plugins.

## Converter contract

```text
codex-worker-profile --profile caller-owned-worker [--format argv-json|evidence-json]
codex-worker-profile --profile-file FILE --expected-sha256 DIGEST [--format …]
```

`--profile` reads the installed file. `--profile-file` reads a reviewed
candidate, before it is installed, and only when its SHA-256 equals
`DIGEST`. Both run the same parser and checks. The converter parses the file
as data with the repository's sealed TOMLKit and rejects a missing or
non-UTF-8 file, malformed TOML, an unsupported profile name, any key other
than `plugins`, any entry other than `enabled = <boolean>`, a key that is not
one `plugin@marketplace` ID or holds a control character, a missing or false
`_default`, and two enabled marketplaces for the same plugin.

`argv-json` prints a JSON array, `["-c", "plugins=<inline TOML table>"]`. Quotes
and special characters in plugin keys are TOML data inside that one element.
Pass the array as argv, before the Codex subcommand; never interpolate it into
a shell command, and never split it into dotted `plugins."id".enabled` keys,
which the Codex override parser does not unquote. `evidence-json` prints an
object with the mode, the file path and SHA-256, the converter's own SHA-256,
the argv, and the plugins table.

The converter starts nothing, selects no credentials, model, permissions or
budget, writes no config, and never substitutes the main config's settings for
a missing profile. A caller that does not select the profile does not run the
converter and passes no overlay.

### One plugins setting per session

With the profile selected, the session carries exactly one `plugins` setting:
the converter's single whole-table assignment. Reading the Codex 0.172.0
source shows why. Codex merges that table into the main config key by key, so
plugins the profile does not list keep their main-config state, including
explicit `enabled = false`. But it builds the session layer by inserting each
override in turn, and app-server adds the thread/start request config to the
same layer. A later whole-table `plugins` value from a second `-c` or from
`thread/start` `config.plugins` therefore replaces the profile's table; it can
drop `_default` and the required providers. This is a conclusion from reading
the source, not an executed result.

So a launcher that selects the profile:

- emits only the converter's one `-c plugins=<table>` pair;
- passes each of its own `-c` or `--config` values to the converter as
  `--caller-override KEY=VALUE`, and the config it will send in `thread/start`
  as `--session-config JSON`;
- never forwards another whole-table or dotted `plugins` key, and never merges
  extra plugin overrides into the profile's table.

The converter refuses, and prints no overlay, when any such override or
request key is `plugins` or begins `plugins.`, or names `profile` or
`profiles`. It reads each key both as Codex splits it and as a TOML dotted
key, so whitespace and quoted segments (`"plugins".x`, `plugins . x`) are
caught. A malformed override is refused too. Unrelated overrides, such as
`model="x"`, pass unchanged.

### Launch preflight

A launcher passes these three options together, plus one `--caller-override`
for each `-c` value it will send:

```text
--verify-cwd DIR --codex-version "$(codex --version)" --session-config JSON
[--caller-override KEY=VALUE]...
```

With them, the converter reads the main config, each project
`.codex/config.toml` from the filesystem root down to `DIR`, and the plugin
cache; it writes none of them. It fails when:

- the Codex version is older than 0.172.0;
- the session config the launcher will send, or one of its own overrides,
  sets `plugins`, `profile` or `profiles`, or an override is malformed;
- the main config selects a legacy profile named `caller-owned-worker` or
  defines `[profiles.caller-owned-worker]`;
- the main config sets a `plugins._default` other than `enabled = true`
  (reconcile it first; the overlay never overrides it silently);
- a project layer sets a profile key to a different value;
- the main config or a project layer enables another marketplace's copy of a
  plugin the profile enables;
- an enabled entry's marketplace is not registered in the main config, or no
  package with a `plugin.json` is installed for it in the plugin cache.

The evidence then also records the Codex version, the session config keys, the
caller override keys, the main config's SHA-256, the project layers read, and the installed package
versions.

## Launchers

**Claude.** `codex_dispatch.py` takes an optional first option:

```text
python3 ~/.local/state/dotfiles-orchestrator/codex_dispatch.py \
  --worker-profile caller-owned-worker <cwd> <brief> <log> <model> <effort>
python3 ~/.local/state/dotfiles-orchestrator/codex_dispatch.py \
  --worker-profile-file <file> <sha256> <cwd> <brief> <log> <model> <effort>
```

With it, the driver runs `codex --version`, runs the converter with the launch
preflight, logs `PROFILE <evidence>`, and starts `codex -c plugins=… app-server`
as its own dedicated stdio server. The driver sends no `-c` values of its own,
accepts none from its caller, and sends the converter its fixed `thread/start`
config (model and effort). Any failure logs a `REFUSED` line and exits 3
before Codex starts. Without the option, the driver runs `codex app-server`
exactly as before. It still checks the model and effort against the live catalog
in both cases. `codex_send.py` has no profile option: a message it sends runs
in a new server without the overlay, so it does not carry the selection.

This is a binding condition: the acceptance run, and any review it releases,
never continues a profile-selected thread through `codex_send.py`. A follow-up
turn is a new dispatch with the profile option.

To try a candidate before installation, render the converter
(`chezmoi execute-template < home/private_dot_local/bin/executable_codex-worker-profile.tmpl`)
into a directory on `PATH` for that run, and use `--worker-profile-file`.

**Codex `exec`.** Use the converter's argv before `exec`, or native
`--profile caller-owned-worker exec` where its lower precedence is intended.
`exec --remote` rejects local profile and config selection and is not covered.

**Cursor: not covered.** This repository has no Cursor launcher, and no Cursor
review could run here. Cursor gets the same portable interface (the profile file
and the converter) and nothing more. Its adoption and review are tracked in
[#630](https://github.com/nisavid/dotfiles/issues/630).

**Other harnesses.** The portable interface only, untested. A launcher that
adopts it needs its own qualification first.

## Prerequisites

The selected host must already have the `api-bridge-collection` marketplace
registered and all nine bridge packages installed. The profile and converter
install nothing; a missing bridge is a failed prerequisite, not a reason to
install one. Bridge package versions and provenance stay with their owner.
Workers use the subscription-backed Codex route the caller already uses; this
profile starts no API-key route and changes no budget.

## Acceptance and qualification

Static and fixture coverage lives in `tests/test_codex_worker_profile.py` and
`tests/test_codex_worker_profile_deployment.py`. It models the pinned Codex
0.172.0 plugin policy; it is not runtime evidence.

No profile-selected runtime has qualified yet. One authorized run, with the
reviewed candidate through the converter, qualifies the Codex route
([#629](https://github.com/nisavid/dotfiles/issues/629)). It records the
candidate revision, the profile digest, the converter digest, the Codex version,
the route, the effective plugin policy, the bridge package versions and the
skills the model first sees. It passes only when exactly one local Tricritical
provider appears, with its review, critic and adjudication entry points, and no
matching remote provider is enabled. A missing or duplicate entry fails; a
failed run is diagnosed and is not a reason to raise the skill budget. The
reviewing session and every critic and adjudicator it starts must carry the
selected configuration. A changed dependency makes the acceptance stale.
Evidence from one harness is not evidence for another.

The receipt must also show both of these:

- **Cached copies from other marketplaces.** List
  `plugins/cache/*/<plugin>` under the Codex home for each covered plugin, and
  show whether any copy from a marketplace that is not registered, such as
  `provingkit-local`, appears in the effective catalog. If one loads, that is a
  blocking defect, and the profile goes back for review again.
- **How `-c plugins=<table>` merges.** Show the effective state of at least two
  plugins that the profile does not list but the main config sets explicitly to
  `enabled = false` (any plugin outside the bridge set). If either plugin is
  not off under the overlay, or fewer than two such plugins exist so the
  receipt cannot show two, the run fails and the profile or converter changes
  before any review is released. One example cause is Codex replacing the
  whole `plugins` table instead of merging it.

## Known limits

- `codex_send.py` does not carry the selection.
- The Codex version check has a lower bound but no upper bound.
- The system config layer (`/etc/codex`) is not read by the preflight.
- The preflight does not see a same-name copy that sits in the plugin cache
  with no config entry.
- The TOMLKit loader and its digest are copied into the converter rather than
  shared with the main config modifier.
- The policy tests run a model of the pinned Codex 0.172.0 loader. They are
  not runtime evidence.
- That policy model lives in the converter's test file.
- The plugin names are listed in several tests.

## Ownership

The dotfiles repository owns the profile, the converter, the Claude driver and
sender, and their review and deployment. After merge, apply only these targets,
by path. The orchestrator state folder holds other records that chezmoi neither
manages nor removes.
