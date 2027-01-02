# Process-scoped secret injection

`secret-exec <profile> -- <command> [args...]` resolves one managed profile,
removes every managed credential name inherited from the parent, exports only
the selected values, and replaces itself with the target command.

Ordinary login, interactive, and non-interactive shells do not receive managed
credentials. Consumer configuration contains launcher arguments rather than
literal values, credential-bearing URLs, or ambient environment bindings.

## Profile contract

Chezmoi keeps the profile catalog encrypted. Apply renders individual profile
files into a mode-`0700` directory with mode-`0600` files. Profile names must be
unique across the catalog. Credential names must be unique within each profile.
Both must be syntactically valid.

### OpenAI experiments

Each entry in the encrypted catalog's `[[openaiExperiments]]` list defines one
profile. Its `name` is a unique `openai-experiments.<account>` and its single
`binding` is `OPENAI_API_KEY=pass://<share-id>/<item-id>/password`. A duplicate
name or an invalid entry fails the render for the whole list, and so does a
single `[openaiExperiments]` table in place of the list. To enroll a destination
that has the catalog's age identity, create an empty marker in the installed
broker directory:

```sh
install -m 600 /dev/null "$HOME/.config/secret-exec/enroll-openai-experiments"
```

`chezmoi managed "$HOME/.config/secret-exec/profiles"` lists one
`openai-experiments.<account>.env` file per account. Apply the profiles you
need. To give the child process `OPENAI_API_KEY` for a particular account, use
that profile's name without `.env` in `secret-exec <profile> -- <command>`. On
unenrolled destinations, chezmoi skips all the OpenAI experiment profiles.

Share and item IDs keep the locator usable even when the item's title contains
a slash, which the provider CLI treats as a path separator.

The key reaches the launched command and the processes it starts, except those
that pass through a command shim or a `secret-exec` launch of another profile,
which drop it. A command name that resolves to a shim relaunches under its own
mapped profile (see [Command shims](#command-shims)), and that launch removes
every managed name its profile does not set. The shims for the agent apps, such
as `codex` and `chatgpt`, remove every managed name (see [Keyless
apps](#keyless-apps)). The shim's own path, which `command -v codex` prints,
acts the same way. To give such a command the key, name the real executable's
absolute path outside the shim directory, for example the entry of
`whence -a codex` that is not in the shim directory.

On an enrolled destination, `OPENAI_API_KEY` is a managed name. A launch of
another OpenAI experiment profile replaces an inherited key with the selected
account's key; a launch of any other profile removes it, as it does for every
managed name.

### Anthropic experiments

Each entry in the encrypted catalog's `[[anthropicExperiments]]` list defines
one profile. Its `name` is a unique `anthropic-experiments.<account>` and its
single `binding` is `ANTHROPIC_API_KEY=pass://<share-id>/<item-id>/password`.
A duplicate name or an invalid entry fails the render for the whole list.
To enroll a destination that has the catalog's age identity, create the empty
marker:

```sh
install -m 600 /dev/null "$HOME/.config/secret-exec/enroll-anthropic-experiments"
```

`chezmoi managed "$HOME/.config/secret-exec/profiles"` lists one
`anthropic-experiments.<account>.env` file per account. Apply the profiles you
need. To give a trial the key for a particular account, use that profile's name
without `.env` in `secret-exec <profile> -- <command>`. On unenrolled
destinations, chezmoi skips all the Anthropic experiment profiles.

Share and item IDs keep the locator usable even when the item's title contains
a slash, which the provider CLI treats as a path separator.

`claude` is a command shim, so `secret-exec anthropic-experiments.<account> --
claude ...` does not give Claude Code the key. The shim removes every managed
name before it starts Claude Code (see [Keyless apps](#keyless-apps)). The
shim's own path, which `command -v claude` prints, acts the same way. To give
Claude Code the key, name the real executable's absolute path outside the shim
directory, for example the entry of `whence -a claude` that is not in the shim
directory.
Anything else the launched command starts keeps the key, except processes that
pass through a shim or another profile's launch.

Anthropic's
[monthly API credits article](https://support.claude.com/en/articles/17154008)
describes the monthly API credits included with Max, Ultra, and Team plans for
a linked Claude Console organization; it does not describe promotional credits.
The monthly credits cover Claude Platform usage, including the Claude API and
the Claude Agent SDK, as well as `claude -p` when you run it yourself with an
API key from the linked organization (billed as Agent SDK usage). They do not
cover interactive Claude Code (terminal, IDE, desktop, or web), extra usage in
Claude, Claude Code, or Claude Cowork, or runs started by the Claude Code
GitHub Action, an IDE extension, or the Claude desktop app, which count as
Claude Code usage even with `-p`. When you are signed in with a Claude plan
instead, `claude -p` and Agent SDK usage draw from plan limits rather than
monthly API credits.

On 2026-12-18, Claude Code failed with "Credit balance is too low" against a
non-purchased Console credit balance, both with a `secret-exec` profile's key
and with an `ant` OAuth token plus `CLAUDE_CONFIG_DIR` pointing at an empty
folder, while the same balance paid for
`ant --profile <ant-profile> messages create` with Haiku and Fable. On
2026-12-31, with an empty `CLAUDE_CONFIG_DIR` folder, `claude -p` reported
`ANTHROPIC_API_KEY` as its key source and was still refused with "Credit
balance is too low"; the same key then paid for `ant messages create`, so the
balance was usable. It is not known whether the balance was monthly or
promotional credits. If monthly, the likely cause of that `claude -p` refusal
(not established) is the desktop-app exclusion above: shells under the Claude
desktop app carry `CLAUDE_CODE_ENTRYPOINT=claude-desktop`, so runs started
there may be counted as Claude Code usage rather than `claude -p` you run
yourself with a key. Do not remove or change `CLAUDE_CODE_ENTRYPOINT` to get a
run paid.

In interactive mode Claude Code asks once whether to use `ANTHROPIC_API_KEY`
and remembers the answer, so the key can reach the process and still go unused.
Pointing `CLAUDE_CONFIG_DIR` at an empty folder drops that answer and the
stored login.

Switching to another Anthropic experiment profile replaces the inherited key
with the selected account's key. An ordinary `claude` session on an enrolled
destination drops an inherited key, because its shim removes every managed
name.

### Host-bound GitHub profiles

The GitHub consumer is selected from an encrypted host binding. Each supported
host renders its selected profile and expected GitHub.com login.
There is no fallback `github` profile: an unknown or incomplete hostname
binding, or one that names a missing profile, fails during rendering.

The rendered `github.env` file carries only the selected profile name and
expected login as comments alongside the process-scoped token locator. Before
the consumer starts, `secret-exec github` runs a bounded
`gh api --hostname github.com user` check
with the resolved token held in the child environment. The check gets an empty
private `GH_CONFIG_DIR`, created under `TMPDIR` only where no other user can
swap it (the directory rule below), and runs without the caller's proxy and CA
variables (`HTTPS_PROXY`, `SSL_CERT_FILE`, and their relatives), so caller `gh`
settings such as `http_unix_socket` or a chosen proxy cannot reroute the
request. The configured consumer, `mcp-remote` without `--enable-proxy`,
ignores those variables too; it keeps the caller's environment. The resolved
token reaches `gh` as `GH_TOKEN` only inside the check, so a `GH_TOKEN` the
caller set reaches the consumer unchanged. The check compares the login with
the rendered expectation, so a stale or cross-host credential cannot silently
start the MCP process.

The check runs on every `github` launch. An inherited provenance marker never
lets the launcher reuse injected GitHub values. Every check failure stops the
launch, even with `--best-effort`: a login mismatch, missing metadata, a missing
or untrusted `gh`, a `gh` failure or timeout, or an unreachable API.
Best-effort covers only the credential provider, before the check; an
unverified credential never starts the consumer.

The check compares the login itself and never shows anything `gh` prints; it
reads only the HTTP status that `gh` reports with an error. Once the checker is
trusted, each failure reports `GitHub identity self-check failed:` followed by
its cause alone, without the token or either login:

- `cannot create a private gh configuration under TMPDIR`: `TMPDIR` is missing
  or not writable.
- `another user can change TMPDIR or a directory above it`: the private
  configuration fails the directory rule below.
- `the token belongs to a different GitHub account than the profile expects`:
  the stored token is another account's.
- `GitHub rejected the token (HTTP 401: invalid, expired, or revoked)`: replace
  the stored token.
- `GitHub refused the request (HTTP <status>)`: another HTTP error response
  whose status `gh` reports, such as a policy block or a JSON server error.
- `no HTTP status was reported`: an unreachable network, a `gh` or launcher
  failure, or an error response that `gh` reports without its status, such as
  a non-JSON error page.
- `no answer from GitHub within 3 seconds`: the bounded check timed out.

The checker is the first `gh` on `PATH`, resolved through symbolic links. It
must belong to root or the current user and must not be group- or
world-writable. Every directory above it must also belong to root or the
current user, and one writable by its group or by others must be sticky, with
the next path component owned by root or the current user, so no other user can
rename the checker away after these checks. On macOS, neither the checker nor
any directory above it may carry an access control list (ACL) entry that allows
more than reading; deny entries, such as the one on home directories, are fine.
On Linux, a POSIX ACL that grants writes shows in the group bits, as its mask,
so the group-writable rule already covers it. Homebrew's prefix directories are
group-writable and not sticky, so a Homebrew-installed `gh` fails this check;
#357 tracks a trusted-group rule.

Codex's configured `github` MCP launches GitHub's remote server through
`secret-exec` and `mcp-remote`. A separately enabled GitHub app has its own
authentication; its plugin label does not establish which route a tool uses.

After updating a credential or profile, verify both a fresh configured MCP
connection and the active harness's `get_me` tool. An existing process can retain
the credential injected at startup. If necessary, reinitialize that connection
and repeat the identity query; configuration inspection alone is not acceptance.

For a launcher-only check, run `secret-exec github -- /usr/bin/true`: the launcher's
own guard verifies the injected token. Running an unqualified `gh api user` as
the child is not proof of that token's identity, because `gh` does not consume
`GITHUB_PERSONAL_ACCESS_TOKEN` and may use its separately stored credentials.
Keep credential values out of output and inspect only the returned login or
success status. Compare the installed launcher's bytes with the managed source
before attributing a failed check to configuration or the stored credential.

If startup fails, distinguish the readiness helper's diagnostic from MCP
initialization or provider errors. Verify failures under the intended host
permissions before diagnosing a read-only home directory or inaccessible
desktop keyring; a restricted tool sandbox can produce those symptoms. Once
readiness passes, retry the actual MCP connection and query its identity before
requesting another application restart.

Each assignment uses one of these locators:

- `pass://...` resolves a single field through the Proton Pass CLI.
- `secret-service://` resolves an exact attribute tuple through Secret Service
  on Linux. General profile lookup is not supported on macOS; Keychain is used
  only for the fixed Proton bootstrap item.
- `!ENV` removes an inherited variable without resolving a replacement.

The launcher rejects malformed profiles, loose permissions, unsupported
locators, missing values, duplicate names, and multiline values before starting
the consumer. It disables shell tracing before secret resolution and never
places resolved values in command arguments. Each Proton Pass item read and
Secret Service lookup has a three-second deadline. The provider and all of its
descendants run in a dedicated process group; timeout cleanup sends `TERM`,
then `KILL`, and reaps the managed child before the launcher returns. Resolved
values travel only through inherited anonymous descriptors and shell memory.

The launcher also exports `SECRET_EXEC_INJECTED_PROFILES`, a non-secret
provenance marker that names the profile whose values the target received. The
launcher drops any inherited marker before it resolves anything, so readiness
checks, providers, and failed launches never see a stale one. Because the scrub
removes every other profile's credentials, a nested launch replaces the marker
rather than appending to it: after `secret-exec A -- secret-exec B -- cmd`, the
marker names only `B`. The marker never carries a value. Profiles must not map
or unset it or any other `SECRET_EXEC_*` name, which the launcher reserves for
its own state.

When the inherited marker names the selected profile as a whole
space-separated word and every value that profile maps is present, non-empty,
and a single line, the launcher reuses those values. It skips readiness and
resolution, still removes every other managed name, including names the profile
unsets with `!`, and then execs the target with the marker set to that profile.
A marker that merely contains the name, such as `typesafe-extra` for
`typesafe`, does not match. If any value is missing, the launcher resolves the
profile normally. `aws-credential-process` and the `github` profile always
resolve; `github` must repeat its identity check (see
[Host-bound GitHub profiles](#host-bound-github-profiles)).

The marker is not authenticated, and reuse trusts the inherited value. A
process that sets the marker next to its own value for a mapped name gets that
value passed through in place of the managed one, exactly as if it had run the
target directly. A spoofed marker cannot make the launcher fetch, reveal, or
widen access to any value: it only suppresses a lookup whose result would have
replaced the caller's own value.

Proton Pass sessions are local to each host and can become unauthenticated
while local session files remain. A successful remote `pass-cli info` call,
with its output suppressed, is the readiness signal. Local files, a running
Secret Service, and notification delivery are not readiness signals.

### npx launches

When the target is `npx`, named on `PATH` or by an absolute path, the launcher
changes to the root directory before it execs the target, on every path that
reaches the target, including reuse and fallback. The `PATH` search for a bare
`npx` happens after that change, so a relative or empty `PATH` entry, such as
`node_modules/.bin`, resolves under `/`: a project's own `npx` reached through
such an entry can no longer take the place of one in an absolute `PATH`
directory, and a launch that found `npx` only through such an entry now finds a
different one, or none. An absolute `PATH` entry, such as a project directory
that direnv adds, is searched as given. A relative command path that contains a
slash, such as `./node_modules/.bin/npx`, resolves from the caller's directory,
so it keeps that directory and runs exactly as before; npm files above that
directory still apply to it. Every other target keeps the caller's directory.

npm treats the nearest directory at or above the working directory that holds
`package.json` or `node_modules` as the project and applies its `.npmrc`, and a
Node version manager whose `npx` shim comes first on `PATH` also reads `.npmrc`
files and Node version settings from each parent. The consumer bindings launch
pinned packages through `npx` from whatever directory the harness started in,
usually a project under the home directory, so a stray file anywhere above it
applied to the launch: a `devEngines` entry naming another package manager
stopped it, a project `.npmrc` could point it at another registry, and a
project's own `node_modules` could supply the package in place of the pinned
one, credentials included. Only the superuser can create files in `/`.

npm options such as `--prefix` are not enough, because a version manager's shim
reads the working directory before npm starts. User and global npm
configuration and the environment still apply, because they do not come from
the working directory.

### Best-effort launches

`secret-exec --best-effort <profile> -- <command> [args...]` injects exactly
like an ordinary launch while the provider is available. If it is not, the
launcher starts the target without the profile's credentials instead of
failing. Profile names cannot start with `-`, so the option cannot be mistaken
for a profile. Shims reach it through `name=profile?` mappings (see
[Command shims](#command-shims)); agent-equipment MCP routes still require the
profile as the launcher's first argument and do not accept the option.

Best-effort covers provider availability, not the launch contract. These
failures stop the launch in both modes:

- usage errors: a missing `--` or target, or `--best-effort` combined with
  `aws-credential-process`
- profile-catalog errors: directory or file permissions, symbolic links,
  malformed or duplicate mappings, unsupported locators, an unknown or empty
  profile, or a profile that manages a reserved `SECRET_EXEC_*` name
- a failure to remove an inherited credential name

The fallback boundary is the scrub. Once the catalog has loaded and every
managed name is gone, a later resolution failure falls back. That includes a
missing or failing readiness helper (a locked native store, for example), a
missing or untrusted provider command, a provider timeout or failure, including
one whose process group became unmanageable, and a resolved value that is empty
or spans lines. Four post-scrub failures still stop the launch: signals, a
failed GitHub identity check, a failure to close the launcher's diagnostic
channel after every value resolved, and a failure to start an `npx` target from
the root directory.

On fallback, the launcher unsets every value it had already exported and the
provider request variables, and it does not export the provenance marker.
Standard error keeps the usual value-free diagnostic and gains one `starting
<command> without <profile> credentials` line. The launcher sends one desktop
notification, except as described next, and then execs the target, so the
target's own exit status is the launch status.

A fallback sends no notification when the readiness state folder,
`${XDG_STATE_HOME:-$HOME/.local/state}/secret-exec`, exists and the launcher
cannot create a file in it. Inside a sandbox that mounts that folder read-only,
such as Codex's, the provider is unavailable by design, and a notification
that asks for a restart cannot help. The launcher tells by trying to create a
probe file in the folder, which it removes at once. It does not rely on a
permission test such as `access(2)`, which can report a folder writable that a
sandbox still refuses; Landlock does that. The probe runs only on fallback,
after the line on standard error, and leaves the folder's entries as it found
them. Every other fallback still notifies: a locked store, a provider failure
or timeout, a missing helper, or a state folder that does not exist yet. The
exception covers every profile and every cause, so a folder that is unwritable
for another reason, such as a wrong owner, also sends no notification; standard
error still carries the reason.

A fallback also adds the profile's name to `SECRET_EXEC_FALLBACK_PROFILES`, a
non-secret, space-separated marker that the target and its children inherit.
Inside that process tree, a later launch of a profile the marker names, strict
or best-effort, starts its target at once without credentials: it removes every
managed name, skips the readiness helper and the provider, and prints nothing
and sends no notification. The provider failed moments earlier, and the command
that fell back has already reported it. This keeps nested launches inside it
from waiting on an unavailable provider or notifying again. A [keyless
app](#keyless-apps) drops the marker, so launches inside it start afresh.
Launches of other profiles resolve as usual and pass the marker through. A
`github` launch ignores the marker, as it ignores an inherited provenance
marker, so the marker never skips its resolution or identity check. A
best-effort `github` launch whose provider fails still falls back as described
above. A spoofed marker can only make a launch start without credentials.

The notification's title is `Credentials unavailable`. Its body names only the
profile and the command's base name, or `A command` when that name contains
unusual characters. It never includes a value, locator, or provider output,
and it does not guess at a cause: it asks only for a restart once the
credential provider is available. Stderr keeps the value-free reason, and so
does the readiness status when the readiness helper records the failure. Linux sends it with `notify-send`; macOS passes the text to
`osascript` as arguments, not as script source. Either command is found on
`PATH`, like `pass-cli`, and a missing notifier skips the notification. It runs
detached with its output discarded and is killed after two seconds, so it
neither delays the target nor outlives its bound.

## Provider readiness and recovery

`proton-pass-ensure-ready` owns one idempotent repair path. It disables tracing,
removes any inherited Proton personal access token before starting a child,
validates the remote session, and returns without reading the bootstrap item
when the session is ready. `secret-exec` and the `proton-pass-session`
compatibility entrypoint apply the same unconditional bootstrap-token scrub;
the result does not depend on the encrypted profile catalog being complete.
Those entrypoints and the native-store adapter use the fixed `/bin/zsh -f`
interpreter, so neither `PATH` nor zsh startup files can run code ahead of that
scrub.

`proton-pass-ensure-ready`, `secret-exec`, and `secret-exec-migrate` invoke
`pass-cli` as an ordinary command through their runtime `PATH`. They do not
encode package-manager preferences, fixed candidate paths, executable-path
overrides, or a separate symbolic-link policy; package-managed entrypoints such
as Homebrew's normal `bin/pass-cli` symlink therefore work when that entrypoint
is selected by `PATH`.
Native-store access does not use `PATH` and crosses the verified fixed sibling
`~/.local/bin/secret-exec-native-store`; it alone selects
`/usr/bin/secret-tool` on Linux or `/usr/bin/security` on macOS. The parent
validates the adapter before every use, and the adapter applies the same checks
to the system command. Each native-store executable must be regular,
non-symlinked, executable, owned by root or the current user, and not writable
by its group or other users. Readiness status housekeeping also uses fixed
system utility paths instead of ambient `PATH` resolution.

When readiness fails, `secret-exec` preserves the readiness helper's fixed,
value-free diagnostic. It does not replace an unknown, timeout, lock,
stale-session cleanup, login, verification, or native-store failure with
inferred unlock guidance.

When repair is needed, the helper serializes callers and classifies a second
bounded readiness check from a private diagnostic file. Unknown or transient
failures preserve the local session and fail closed. For a positively
classified state, the helper retrieves the fixed bootstrap item from the native
credential store and validates it before changing anything:

- An unauthenticated state, with no stored local authentication, proceeds
  directly to login.
- An orphaned session is one the provider no longer recognizes while
  `pass-cli` still stores local authentication. The provider reports it with
  the byte-exact non-existent-session error chain, and `pass-cli` refuses login
  locally while that authentication remains. The same chain appears when a
  concurrent `pass-cli` process wins a token-refresh race, and the helper
  cannot tell the two apart. It accepts that trade-off: the first readiness
  check must fail and the exclusive classifying check must then report the
  exact chain. The worst outcome replaces a still-valid local session with a
  fresh one; if that login then fails, the call fails with no local session and
  the next call repairs.
- An invalidated session is the automatic-logout report of older `pass-cli`
  releases.
- An undecryptable local store is one the stored local key cannot open:
  `pass-cli` reports the byte-exact database error chain that ends by
  recommending `pass-cli logout --force`. Even an unauthenticated `pass-cli
  info` creates the local database under the local key it resolves, so two
  processes that each create a key for an empty session can leave the database
  under one key and the keyring holding the other. The local data is
  unreadable either way, and login rebuilds it.
- An interrupted repair is one whose login marker (below) survives. The
  session it left may pass `pass-cli info`, so the helper treats a positively
  ready, absent, orphaned, invalidated, or undecryptable state the same way
  behind a marker: it resets the local state and logs in again.

Orphaned, invalidated, and undecryptable states, and every state behind an
interrupted repair, require a successful `pass-cli logout --force` before login.
Forced logout is local only: it removes the provider's local session directory,
its session-scoped keyring key, and any legacy shared `cli-local-key` keyring
entry, and it never contacts the provider. A repair holds the readiness lock
exclusively from before it records its login marker until it has published its
status, and the helper's first readiness check runs under a shared hold on the
same lock. That check therefore waits out a repair, including its cleanup and
login, instead of racing it, while concurrent checks still run side by side.
`secret-exec` value reads stay unlocked until
[#314](https://github.com/nisavid/dotfiles/issues/314) lands: consumers already
resolving values are not serialized with the cleanup and the following login.
In that brief window one of them can observe the removed session or recreate a
local key and make this repair fail closed, or leave an undecryptable store
that the next call resets. The helper
gives the bootstrap value only to a background subshell that immediately
replaces itself with the trusted `pass-cli login` backend. The
controller clears its non-exported copy immediately after the fork, the caller
clears its shell value after registering the process group, and readiness
verifies the repaired session before returning.
The lock uses zsh's `zsystem flock`, so the repair path has no external `flock`
dependency. The helper rejects symbolic-link, non-regular, wrong-owner, or
replaced lock files and compares the locked descriptor with the published
device and inode before using it, for shared and exclusive holds alike. The
first check waits up to one second for its shared hold. If a repair still holds
the lock, the caller skips that check and takes the exclusive path, whose
acquisition allows a six-second takeover window, plus up to twenty more seconds
while a valid repair is in progress. A caller always releases its shared hold
before it waits for the exclusive one, so it never upgrades a lock.
The bootstrap item identity is:

- Linux Secret Service: `application=secret-exec`,
  `profile=proton-session`, and
  `name=PROTON_PASS_PERSONAL_ACCESS_TOKEN`.
- macOS Keychain: service `secret-exec` and account `proton-session`.

Every selected `pass://` profile invokes this operation before resolving its
first value. The first consumer after later session loss therefore performs the
same serialized repair. Direct Secret Service profiles do not invoke Proton
Pass readiness.

`proton-pass-session` remains as a compatibility name and delegates to
`proton-pass-ensure-ready`. New operations can invoke the readiness helper
directly:

```text
proton-pass-ensure-ready
```

The helper accepts no arguments and does not accept an ambient token as a
bootstrap source. An unclassified readiness failure, failed stale-session
cleanup, failed native-store lookup, failed login, or failed verification stops
before the consumer starts. The first remote info check, forced stale-session
cleanup, and native-store read each have a three-second deadline; the
classifying info check and post-login verification each have five seconds;
login has eight. Each bounded operation and all of its descendants run in a
dedicated process group. Timeout cleanup sends `TERM`, then `KILL` within a
100-millisecond cleanup window and reaps the managed child. Provider output
bypasses the process-group controller through inherited anonymous
descriptors; the controller receives only an exit-status marker. The first
check waits up to one second for its shared hold. The exclusive lock grants a
six-second takeover window when no repair succeeds; it outlasts a timed-out
classifying check, and a shared holder runs only the shorter first check, so a
caller that began waiting as either started can still take over. A caller that
finds a valid repair still in progress can wait another twenty seconds, then
rechecks readiness without starting a second repair. Every path remains below
the 36-second per-call startup budget, including cleanup and bounded polling
overhead: after a full shared wait and a timed-out first check, a takeover
followed by forced cleanup and login and the extended concurrent wait each
need at most 35.6 seconds.
`secret-exec` and its shims call the helper without an outer deadline, so a
lazy consumer can wait up to that bound before its first value resolves.
Before login, the helper logs out only when the provider reports the complete
recognized invalidated-session diagnostic, the byte-exact orphaned-session
diagnostic, or the byte-exact undecryptable-store diagnostic, or when a login
marker survives. After a failed login, it logs out as described below.
The readiness and secret-resolution controllers disable Zsh background-job
priority adjustment before creating their PTY sessions, so a denied
`setpriority` operation cannot enter the private status channel.
The complete recognized absent diagnostic may be immediately preceded by the
exact unstyled `Command is not logout there is no session` record. One or more
non-empty corresponding `pass-cli` main-command error records may otherwise
frame a complete recognized absent or invalidated diagnostic. Every such
framing record must be either plain or use the canonical reset, dim, and red
SGR decoration emitted by the supported CLI around its timestamp, severity,
source path, separator, and colon-terminated line number. A diagnostic cannot
mix the two forms. The recognized terminal diagnostic remains byte-exact and
unstyled.
Empty framing, blank records, other controls or structured logs, arbitrary
prefixes or suffixes, and diagnostic fragments remain unclassified. The
orphaned-session diagnostic accepts no framing record, styling, or trailing
line; other forms of the same error, such as the user-account variant or a
failed token refresh, remain unclassified. The undecryptable-store diagnostic
may be preceded only by the local database engine's plain records, each of the
form `YYYY-MM-DD HH:MM:SS.mmm: ERROR CORE <text>` with no control characters;
styled, blank, or `pass-cli` main-command framing, a trailing line, or a
truncated chain remain unclassified. The forced local cleanup must succeed
before login.

A login that fails or times out can leave local authentication behind:
`pass-cli` stores its session before its private token key, so an interrupted
login passes `pass-cli info` while every item read fails, and later readiness
checks would report that session as ready. When login starts, `pass-cli info`
has already rejected any stored local authentication, so none of it is usable.
After any failed login except `login-already-authenticated`, the helper
therefore runs the same forced local logout and records the login's reason.
If that cleanup fails or times out, the helper records `logout-failed` or
`logout-timeout` instead, because the unusable session may survive. The
cleanup's three-second deadline replaces the five-second verification on that
path, so the per-call budget is unchanged.

The cleanup removes whatever local authentication exists when it runs, and the
helper cannot tell how far a failed login got. After a failed waiter, the
login may have completed; the cleanup then discards a complete session and
leaves its provider-side session behind, and the next call logs in again. A
`pass-cli login` run outside the lock between classification and the end of
login can also lose its session. The provider's exact, prompt refusal keeps
that session, but a refusal that times out or arrives with any other text is
unclassified and triggers the cleanup. The helper accepts both outcomes so it
never reports an unusable session as ready.

A helper killed during login, one stopped by a signal, or one whose login child
became unmanageable cannot run that cleanup. Once the bootstrap value is
validated, and before any forced logout and the login, the helper therefore
records a login marker, `proton-pass-login.pending`, holding only its start
time, as a mode-`0600` file in the private state directory. It removes the
marker once the repaired session verifies, or once the cleanup after a failed
login succeeds. It also removes it after an exact
`login-already-authenticated` refusal, which stored nothing. A failed forced
logout, a failed cleanup, a failed verification, or any exit that skips all of
them leaves the marker in place. Every repair runs under the exclusive
readiness lock, and the lock dies with its holder, so a marker found while
holding the lock, shared or exclusive, belongs to a repair that never finished.

The first readiness check runs only under its shared hold and only while no
marker exists. No repair can record a marker, store a partial session, or
clear its marker while that check runs, so the check never reports a
half-written session ready, even one that a failed repair is about to force
out. A caller that finds a marker skips the check and takes the exclusive
path, which forces a local reset and logs in again, unless its classifying
check times out or stays unclassified, which keeps both the session and the
marker. A caller that waited for another repair fails as
`concurrent-repair-failed` behind a marker, like any waiter, and the next call
repairs. A marker that is not a regular file, such as a symbolic link or a
directory, is never followed or replaced: the exclusive path fails as
`login-marker-failed` before it classifies or changes anything, until the
operator removes it. A marker that outlives a repair that did complete costs one
extra login. So does a forced logout that fails without deleting anything: the
next call resets even a session that was still valid, and if that login fails,
readiness is lost where it would otherwise have held. A `pass-cli login` run
by hand outside the helper leaves no marker, and `pass-cli logout --force`
still clears what such a login leaves.

Login writes its standard error only to a fresh mode-`0600` file in the
private state directory; its standard output, which names the account, is
discarded. The helper opens that file and unlinks it before login starts, so
the captured text is reachable only through the helper's and the provider's
descriptors, and not even an uncatchable kill leaves a named copy. Catchable
signals and unmanageable-child escapes close those descriptors before child
teardown. The classifying readiness check captures its diagnostic the same
way. Only after the bounded controller reports a nonzero provider exit does the
helper read, stopping one byte past 4,096 bytes, and compare the text
byte-exactly with fixed provider texts. A match
selects an enumerated status reason and a fixed message; anything else remains
`login-failed`. Captured text never reaches the status file, logs, or
messages.

Platform selection uses zsh's `OSTYPE`, so no external platform probe runs
ahead of the first bounded info call. Every readiness info check runs with
provider telemetry disabled, and the helper removes inherited Rust backtrace
requests and `PASS_LOG_LEVEL` and `MUON_LOG_LEVEL` overrides, so no scheduled
telemetry request, appended backtrace, or extra log record can change the text
being classified. Unknown provider failures never read the
bootstrap item or mutate local authentication state, preserving a potentially
usable session during a network failure.

### Graphical-session startup

Linux installs `proton-pass-ensure-ready.service` as a oneshot user service
wanted by `plasma-workspace.target`. It runs after the KWallet PAM service and
before desktop autostart. The activation hook reloads user units and starts the
service immediately only when both the Plasma workspace and graphical session
targets are active; otherwise the next Plasma login starts it. The unit does
not unlock KWallet, enable lingering, or use a systemd restart loop.

macOS installs the `io.nisavid.secret-exec-provider-ready` per-user LaunchAgent
for Aqua sessions. It runs once at GUI login and has no `KeepAlive` or periodic
polling. The activation hook registers a missing agent in the current user's
Aqua domain and leaves a healthy registration intact. After scrubbing the
bootstrap token, `proton-pass-startup` resets its path to the system baseline
and sources the shared `~/.config/zsh/startup.zsh` policy with `launcher darwin`.
Provider readiness therefore uses the managed graphical-session `PATH` without
depending on LaunchAgent ordering. PATH derivation runs in its own process group
and discards policy output; its private transport accepts only the renderer's
one non-empty PATH line. Policy failure, an invalid result, or surviving
descendants fail startup closed.

Both startup targets call `proton-pass-startup`, which uses a fixed finite
two-attempt schedule with a five-second backoff around the shared readiness
helper. On macOS, the controlled PATH-policy phase allows three seconds, one
50-millisecond polling interval, and 100 milliseconds of termination grace.
Two 36-second attempts, the backoff, that 3.15-second controlled phase, and a
2.15-second notification ceiling total 82.30 seconds. The PATH phase runs only
on macOS, so that part of the Linux worst case is 79.15 seconds.

The Linux unit passes `--await-prerequisites`. Before its attempts, startup then
waits up to 60 seconds for the Secret Service default collection to report
unlocked and for NetworkManager to report a global connection, polling once a
second. The deadline follows the boot clock in `/proc/uptime`, which only moves
forward, so an NTP step during login cannot stretch the wait; if that clock
cannot be read, startup does not wait. Each probe is a read-only D-Bus property
read through the fixed `/usr/bin/busctl`, bounded at two seconds and captured
the way the macOS PATH phase is. A probe that fails or returns anything else
counts as locked for the wallet; if its private transport cannot be created,
startup stops waiting. For the network, only NetworkManager's own report of a
non-global state holds startup; without NetworkManager the network is not
awaited. The wait never prompts for an unlock, and after it expires the attempts
run regardless. The last one-second sleep can begin just before the deadline and
be followed by one more round of both probes, so the wait can end 65.30 seconds
after it began, and the Linux worst case is 144.45 seconds. Process-group
creation and other fixed local handling use the remaining 15.55-second margin
under the service's 160-second startup ceiling. Because the service runs before
desktop autostart, a wait plus double exhaustion delays autostart by up to that
long. The Linux activation hook starts the oneshot service synchronously, so
the same worst case can hold `chezmoi apply` for up to that long. The macOS
LaunchAgent and direct invocations do not wait.

Exhaustion emits a best-effort notification and one fixed-form diagnostic
naming the reason and what to do: unlock the credential store, check the
network, or replace the bootstrap token. Startup reads the readiness status
when it begins and again when it gives up. A value counts as this run's only if
it changed in between, whether its own attempts or a concurrent consumer
changed it, so no clock ordering is involved, and only values in an enumerated
shape are read. Startup names:

1. the status's `last-failure-reason`, if it changed during this run. A
   specific failure is newer evidence than the prerequisite verdict sampled
   before the attempts. The exceptions are the helper's catch-alls,
   `login-failed` and `verify-failed`, which name no cause: `network-offline`
   replaces them, because an offline `pass-cli login` fails with text the
   helper does not recognize. `native-store-locked` does not, because those
   attempts had already read the bootstrap item from the store.
2. otherwise, an unmet prerequisite, `native-store-locked` or
   `network-offline`, which also explains a generic timeout or unclassified
   state better than that state does;
3. otherwise, the status's current reason, if the status changed during this
   run and reports `unavailable`.

Without any of them, the diagnostic names no reason. Startup clears any
inherited copy of its own state before it runs, so only values it computed
reach a message. Lazy consumer recovery stays enabled.

### Status and locked stores

Readiness publishes an atomic mode-`0600` status file beneath
`$XDG_STATE_HOME/secret-exec`, defaulting to
`~/.local/state/secret-exec/proton-pass-readiness.status`. It contains only
`state`, an enumerated `reason`, an enumerated `waiter-stage`, an update
timestamp, and, once a specific failure has occurred, `last-failure-reason` and
`last-failure-at`. `state` is `ready` or `unavailable`. A ready `reason` is
`existing-session`, `concurrent-repair`, or `repaired`. An unavailable
`reason` is one of:

- `unsafe-lock`, `lock-timeout`, or `concurrent-repair-failed`;
- `session-probe-timeout` or `session-state-unknown`;
- `native-store-timeout`, `native-store-unavailable`, or
  `invalid-bootstrap-value`;
- `logout-timeout` or `logout-failed`;
- `login-timeout`, `login-failed`, `login-already-authenticated`,
  `login-token-rejected`, `login-token-malformed`, or `login-session-refused`;
- `verify-timeout` or `verify-failed`;
- `login-marker-failed`, when the login marker cannot be recorded or cleared.

Any other value is recorded as `unrecorded`. The specific `login-*` reasons
come only from the private byte-exact comparison of a reported provider exit.
`login-already-authenticated` means `pass-cli` still stores local
authentication. `login-token-rejected` means the provider rejected the
bootstrap token as invalid, expired, or deleted. `login-token-malformed` means
the bootstrap value is not a well-formed personal access token.
`login-session-refused` means the provider refused to open the preliminary
login session, for example because of rate limiting or a human-verification
challenge. Every other login failure remains `login-failed`.

`waiter-stage` is `record`, `identity`, `liveness-retry`,
`child-status`, `retirement`, or `unrecorded`; `child-status` means the bounded
controller reported a nonzero status and does not imply a natural provider
exit. The atomic `reason`/`waiter-stage` tuple is last-writer-wins shared
readiness state; it identifies the latest recorded outcome and is not correlated
to an individual concurrent consumer attempt.

So that a later generic outcome cannot hide the evidence, `last-failure-reason`
and `last-failure-at` keep the most recent specific failure. They cover
`unsafe-lock`, `native-store-unavailable`, `invalid-bootstrap-value`,
`logout-failed`, every `login-*` failure except `login-timeout`,
`verify-failed`, and `login-marker-failed`. Timeouts, lock waits,
`concurrent-repair-failed`, and `session-state-unknown` never replace them,
and later ready writes keep them. Each write carries them over from the
previous file only when that file is a regular file, the carried reason is one
of those enumerated values, and the carried time is an integer. Anything else
is dropped. Concurrent writers can still race, so the fields record the latest
specific failure one writer saw, not a complete history. The file never
contains provider output, account metadata, locators, or credential values.

If the native store is locked or unavailable, unlock it through the operating
system and retry the consumer. The lazy path will attempt recovery again; no
manual login command is required. Enrollment, bootstrap-item rotation, and
revocation remain explicit operator actions.

### Temporary native-store bridge

The current native-store adapter is an incident bridge. The bounded parent
invokes it only from its verified fixed sibling path. It resolves the fixed
Secret Service item with `/usr/bin/secret-tool` on Linux and the fixed Keychain
item with `/usr/bin/security` on macOS. Output is captured only in the resolving
process, provider diagnostics are suppressed, and the value is never persisted
or placed in arguments.

These command-line adapters are not the final strict native boundary. In
particular, `/usr/bin/security` does not provide the interaction-control and
memory-zeroization contract required of the planned Security.framework
adapter. The future native `secretctl` implementation should absorb the same
fixed item identities, shared state machine, startup bindings, and lazy caller
contract.

## Command shims

The encrypted catalog may also map command names to profiles. Apply renders the
map privately and manages a shim for each command. A shim resolves the first
later executable with the same name, then launches it through the mapped
profile, except for the [keyless apps](#keyless-apps). The shim launches that
executable by its `PATH` location without resolving symbolic links, so a
symlinked multi-call binary still receives the command name it dispatches on.

Every other shim goes through the launcher. Inside a process tree that already
carries the mapped profile, the launcher reuses the injected values instead of
repeating the provider lookup (see [Profile contract](#profile-contract)), so a
shimmed command still receives only its profile's credentials. A `github`
mapping is the exception: it always resolves and repeats its identity check
(see [Host-bound GitHub profiles](#host-bound-github-profiles)).

A mapping ends with `?`, as in `name=profile?`, to make it best-effort. Its
shim launches through `secret-exec --best-effort`, so an unavailable provider
starts the command without that profile's credentials and sends a
notification. Where the launch cannot write the readiness state folder, as
inside Codex's sandbox, it still prints its fallback line on standard error
but sends no notification (see [Best-effort launches](#best-effort-launches)). A failed
GitHub identity check still stops a best-effort `github` shim. A mapping
without the suffix keeps failing closed. The suffix follows the profile name
exactly once: `name=profile??`, `name=?`, and `name=?profile` are malformed.
A command may appear only once, with or without the suffix.

The dispatcher rejects missing, duplicate, malformed, and recursive mappings.
The absolute path of the real executable, outside the shim directory, bypasses
command lookup and therefore bypasses the shim. The shim's own absolute path,
which `command -v` prints when the shim directory comes first on `PATH`, does
not: it relaunches under the shim's profile, or under none for a keyless app,
and drops any other profile's key. The command map, shim directory, and later
`PATH` entries are trusted user configuration.

### Keyless apps

Claude Code, Claude Desktop, Codex, and the ChatGPT desktop app start without
any managed credential. Their shims, `claude`, `claude-desktop`, `codex`, and
`chatgpt`, no longer pass `TYPESAFE_API_KEY` to them.
[ADR 0003](adr/0003-start-agent-apps-without-managed-keys.md) records the
decision.

The dispatcher holds these four names itself. For them it uses neither the
command map nor the launcher, so the start makes no provider lookup and sends no
notification, and an unavailable provider does not affect it. The shim:

- removes every name that a rendered profile maps or unsets, plus
  `TYPESAFE_API_KEY`, the Proton Pass bootstrap token, and both launcher markers
  (`SECRET_EXEC_INJECTED_PROFILES` and `SECRET_EXEC_FALLBACK_PROFILES`), even
  when the calling shell has them
- then execs the first later executable of the same name, as every shim does

It checks the ownership and permissions of the profile folder and its files, and
the format of each line, as the launcher does. A missing, empty, or loosely
permitted folder, a loosely permitted or unreadable profile, a malformed line,
or a reserved `SECRET_EXEC_*` name stops the start, because a name that cannot
be read could not be removed. Unlike the launcher, it does not reject duplicate
names or invalid profile file names.

The shim does not set `PROTON_PASS_LINUX_KEYRING=dbus`, which the launcher
exports when it resolves a key from Proton Pass. On Linux,
`home/dot_config/environment.d/98-proton-pass.conf` sets it for the desktop
session, and `secret-exec` and the readiness helper set it themselves. Only an
app started outside that session, for example from a bare SSH login, goes
without it.

The command map still lists the four names (`claude=typesafe?` and so on). The
dispatcher ignores those entries, but keep them: `secret-exec-migrate
--retire-plaintext` requires one map entry for each shim.

The `jev-axi` hooks in Claude Code, Claude Desktop, and Codex start `jev-axi` by
name, so its own shim supplies the key. That mapping stays strict
(`jev-axi=typesafe`). The consequences are:

- Each `jev-axi` start inside these apps takes about 3 seconds longer, for its
  own provider lookup.
- While the provider is unavailable, the shim fails before `jev-axi` runs. A Jev
  safety hook that runs on each tool call is then skipped, `jev-axi`'s local
  checks included, and the call goes ahead. Today that affects only the Codex
  hook. [dotfiles#758](https://github.com/nisavid/dotfiles/issues/758) tracks
  the follow-up.
- Inside Codex's sandbox on Linux, `jev-axi` run as a command cannot fetch its
  key, because the readiness helper cannot write its state folder there. It
  works only when run outside the sandbox. This follows from the code and
  configuration; it has not been tested in Codex.
  [dotfiles#759](https://github.com/nisavid/dotfiles/issues/759) tracks it. Both
  issues are to be settled before Codex is used here again.
- A tool that reads `TYPESAFE_API_KEY` straight from an app's environment no
  longer finds it. Launch such a tool with `secret-exec typesafe -- <command>`.
- A rotated key reaches the next `jev-axi` start. No app needs a restart.

The Codex hooks are untested.

An app starts keyless only through its shim. Desktop entries and launchers must
therefore run it by its bare name, with the shim directory first on the
graphical session's `PATH`. On Linux, apply manages the Claude Desktop login
entry and the Claude Code URL handler for that reason: the applications write
their own copies with absolute paths, which bypass the shim and keep whatever
managed names the caller has. An application update or its "launch at login"
setting can rewrite those entries; the next apply restores them. On macOS,
applications started from Finder, the Dock, or a login item do not search
`PATH`, so they bypass the shim too.

The hooks also need the shim directory ahead of the real `jev-axi` on the app's
`PATH`. Otherwise they start it without a key. A hook entry that names the real
`jev-axi` by its absolute path also bypasses the shim, so it gets no key.

## Legacy migration

The migration helper imports supported legacy plaintext sources without
placing values in arguments or temporary files. It verifies that duplicate
sources agree, refuses to overwrite a different existing value, and is
idempotent. Its installed entrypoint uses `/bin/zsh -f`. Commands that directly
encode, inspect, or retire plaintext are selected through runtime `PATH` before
use and must resolve to absolute paths; migration invokes those selected paths
directly.

Run import first:

```text
secret-exec-migrate
```

After applying the encrypted profiles and process-scoped consumer bindings,
retire the old sources:

```text
secret-exec-migrate --retire-plaintext
```

Retirement fails closed unless every required profile, shim, session binding,
and consumer binding matches the canonical contract. It also rejects unexpected
ambient credential exports and known legacy credential files. Failed validation
or cleanup preserves the plaintext sources.

## Claude MCP diagnostics

Claude Code expands `${NAME}` in MCP server arguments from its own environment
before it launches the server. The GitHub and Greptile consumer bindings pass
`mcp-remote` an `Authorization` header built from a `${NAME}` placeholder, and
Claude's environment does not carry those credential names, so Claude keeps the
literal placeholder and lists the name under "Missing environment variables".
`mcp-remote` then substitutes the value from its own environment after
`secret-exec` injects the credential profile. The warning carries only variable
names and confirms that Claude's own environment does not hold the credential.
Do not export the credential into Claude's environment to silence it: Claude
would then place the value in `mcp-remote`'s arguments.

As of Claude Code 2.1.278, Claude also loads `.mcp.json` from the launch
directory and each parent directory as project scope, so an unmanaged
`~/.mcp.json` applies to every project under the home directory. Anthropic's
MCP documentation describes only the project-root `.mcp.json`, so recheck this
behavior after each Claude Code upgrade. Claude reports a same-name server with
a different launch command as a scope conflict. A project server approved
through `enabledMcpjsonServers` or `enableAllProjectMcpServers` also replaces
the managed user-scope consumer binding. In that version,
`claude mcp remove <name> -s project` edits only the current directory's
`.mcp.json`, so run it from the directory that holds the file. Without `-s`,
the command cannot see a parent directory's file and may remove the managed
user-scope entry instead.

The `~/.claude.json` modifier removes a user-scope `firecrawl` server.
`secret-exec-migrate --retire-plaintext` fails while a `firecrawl` server
remains in the Claude (user scope), Codex, or generic MCP config.

Claude Code takes Context7 from the official `context7@claude-plugins-official`
plugin, which connects to Context7's remote server and signs in with OAuth. It
does not use the `context7` profile, and no `secret-exec` launch is involved.
The `~/.claude.json` modifier removes a user-scope `context7` server in any
form. The settings modifier keeps the official plugin on, even where its entry
exists as false, and keeps the account copies `context7@inline` and
`context7@synced` off, so no second Context7 server needs its own sign-in.
`secret-exec-migrate --retire-plaintext` fails while `~/.claude.json` still has
a `context7` server. The owner signs the plugin in once, through `/mcp`: choose
the plugin's `context7` server and authenticate in the browser. Claude Code
keeps that sign-in on the host in its own credentials file, outside this
repository, so a new host, or one that lost that file, needs it again. Until the
sign-in, Claude Code has no Context7 tools from a server; the `ctx7` command is
not affected. The plugin's tools carry the plugin's prefix rather than
`mcp__context7__`. Codex and OpenCode reach the same remote server, and Cursor
and the Antigravity command line run a local server through `secret-exec`; the
sections below describe each route. The Codex route builds on the policy for Codex's MCP entries, described
next.

## Codex MCP entries

The `~/.codex/config.toml` modifier manages two `mcp_servers` entries:
`context7`, which uses Codex's streamable HTTP transport, and `github`, which
uses stdio. It also deletes retired `firecrawl` and `serena` entries. It
removes the same key-carrying fields from each managed entry, every field that
can carry a key or choose the credential Codex sends:

- `env`, `env_vars`, `headers`, `http_headers`, `env_http_headers`, and
  `bearer_token_env_var`, which hold a key or name the variable that holds one.
- `cwd`, because it can hold a `.env` file that a server loads.
- `oauth`, because it can hold a client secret.
- `bearer_token`, because Codex refuses to load any config that has it, for
  either transport (Codex 0.171.0: "bearer_token is not supported for stdio",
  and the same for `streamable_http`).
- `auth` and `oauth_resource`, because they choose the credential Codex sends.
  `auth = "ema_auth"` turns the Context7 helper route off without an error:
  Codex 0.171.0 lists the entry as not enabled, with `auth_status`
  `"unsupported"`.

It also removes every field of the transport the entry does not use, since
Codex rejects an entry that mixes them. From `context7` it removes the stdio
fields `type`, `command`, `args`, `cwd`, `env`, and `env_vars`. From `github`
it removes the HTTP fields `type`, `url`,
`bearer_token_env_var`, `http_headers_helper`, `http_headers`,
`env_http_headers`, `oauth`, `oauth_resource`, and `auth`. Codex ignores
`type`, so it goes from both.

A managed entry written with dotted keys, or split over several table headers,
is first rewritten as one plain table. An `mcp_servers` table split around
other tables, or written inline, is rebuilt whole as one plain table, which
reformats its other entries and drops their comments without changing their
settings.

The modifier fails closed for every setting it writes, not only
`mcp_servers`: the `[tui]` and `[desktop]` preferences, writable roots,
project trusts, and skill entries come from the same run. Any failure of its
Python script, such as malformed TOML or a failed check of the bundled
TOMLKit, makes it exit 1 with no output, and chezmoi leaves `config.toml` as
it was. The script also refuses a rewritten config that would read back as
different settings: tomlkit renders some top-level dotted `mcp_servers` keys
that way, and a config that holds a NaN value fails this check too, a known
limit. The script exits with status 86 only after it has written the whole
config, and the shell launcher treats every other status, including the 0 of
an empty or cut-short script, as a failure. chezmoi would delete
`config.toml` if the modifier exited 0 with no output.

## Codex Context7 route

Codex reaches Context7's remote server, `https://mcp.context7.com/mcp`, and
takes the key from a header helper. The `~/.codex/config.toml` modifier writes
the `context7` entry with `url` and `http_headers_helper`, and removes the
key-carrying and stdio fields listed in [Codex MCP entries](#codex-mcp-entries).
Other settings of the entry, such as `enabled` and its timeouts, stay. The
helper command is:

```text
~/.local/bin/secret-exec context7 -- ~/.local/lib/secret-exec/context7-http-headers
```

The modifier writes both paths in full and quotes them for the shell. Codex runs
the command through `sh -c` when it connects, with a cleared environment plus
the variables it gives MCP servers, and sends the one JSON object the command
prints as HTTP headers. `secret-exec` resolves the `context7` profile for the
helper alone. The helper reads `CONTEXT7_API_KEY`, prints
`{"Authorization":"Bearer <key>"}`, and writes the key nowhere else; when the
variable is missing, empty, or holds a character outside the bearer-token
characters, it prints nothing and fails. The key is therefore in neither
Codex's environment nor its configuration file, and no local Context7 server
starts. Codex keeps the headers for the connection and runs the helper again
only after a 401 or 403 response, so each new session reads the key once. The
key reaches Codex's memory as a header value, and Codex sends it to Context7.

Codex accepts a misspelled field in this entry without an error, so a typo
loses the helper silently. `codex mcp list --json` shows the helper command
only as `"<redacted>"`. `secret-exec-migrate --retire-plaintext` therefore
requires the remote address, a helper, and no `http_headers`,
`env_http_headers`, or `bearer_token_env_var`, and separately requires the
helper file to be an executable regular file. A trial on 2026-11-23 with
Codex 0.171.0 and the real `context7` profile listed and called Context7's
tools this way, with the helper's run under 3 seconds, no process holding the
key by name, and no `context7-mcp` process.

## Cursor MCP route

Cursor reads `~/.cursor/mcp.json`, which holds servers the dotfiles do not
own. A modifier sets its `context7` entry, to the same `secret-exec`
launcher the Claude Code binding used before dotfiles#521: `command` is
`~/.local/bin/secret-exec`, and `args` are `context7`, `--`, `npx`, `-y`, and
`@upstash/context7-mcp@3.2.4`. That starts the pinned local Context7 server
under the existing `context7` profile. `secret-exec` resolves the profile and
passes the key to that server alone, so the key reaches neither `mcp.json` nor
Cursor's environment, and no new secret is involved. The modifier removes
`type`, `url`, `auth`, `env`, `envFile`, `env_vars`, `headers`,
`http_headers`, and `bearer_token_env_var` from the entry and keeps its other
metadata, such as `timeout`. It also deletes any `firecrawl` entry, including
Cursor's hosted Firecrawl entry. Every other entry and setting passes through
unchanged. A missing or empty file gains only the managed entry; a file that is
not one JSON document fails the apply and leaves the file as it was.

The entry is local because Cursor's remote route kept its sign-in per
workspace. Dotfiles#530 had moved Cursor to Context7's remote OAuth address,
`https://mcp.context7.com/mcp/oauth`; the command-line agent's sign-in then
reached only the workspace that was signed in (observed on the host on
2026-11-24, dotfiles#522). The owner chose on 2026-11-25 to return to the local
binding (dotfiles#573).

After the apply on 2026-11-25 (dotfiles#573), `agent mcp list` showed
`context7: ready` in a folder Cursor had never seen, with no approval prompt
and no sign-in. A read-only `resolve-library-id` call succeeded there before
the command-line agent exited with a streaming error. In a folder that had
approved the earlier remote entry, the list showed `needs approval`. The owner
approves the new entry once in that folder. No sign-in is needed.
The Cursor app itself has not been observed.

The following observations on the host used the earlier remote entry:

- Cursor keeps its approval of an MCP server and its MCP sign-in in two
  separate files under each workspace's project folder, so `needs approval` and
  `requires_authentication` are distinct states (observed 2026-11-25 with Cursor
  agent 2026.11.22, dotfiles#573). On 2026-11-24, `agent mcp list` showed
  `needs approval` in the home folder (dotfiles#522); that this means the
  workspace had not approved the server is inferred, because what the approval
  IDs mean was not established.
- In print mode the command-line agent refuses an MCP tool call unless the run
  passes `--force` (observed 2026-11-24, dotfiles#522). `--approve-mcps` only
  approves loading the server (dotfiles#522). Whether the local entry also
  requires `--force` in print mode has not been established.
- Cursor's marketplace plugin `context7-plugin` defines a second Context7
  server, at Context7's address without a sign-in. This repository does not
  manage Cursor's plugins. The host checks in dotfiles#522 and dotfiles#573
  cover the managed entry.

## Antigravity MCP route

The Antigravity command line, `agy`, documents `~/.gemini/config/mcp_config.json`
as its global MCP file, read by every session. Antigravity and the tools it
installs write servers there that the dotfiles do not own. A modifier sets only
its `firecrawl` and `context7` entries, each to a `secret-exec` launch that
starts a pinned local server under the existing profile of the same name, so
the key reaches neither the file nor Antigravity's environment, and no new
secret is involved (dotfiles#669). Both entries set `command` to
`~/.local/bin/secret-exec`:

- `firecrawl` uses the launch the Claude Code and Codex bindings used: `args`
  are `firecrawl`, `--`, `npx`, `-y`, and `firecrawl-mcp@3.22.3`.
- `context7` uses the launch the Cursor binding uses: `args` are `context7`,
  `--`, `npx`, `-y`, and `@upstash/context7-mcp@3.2.4`.

Neither entry has a tool allowlist or a list of disabled tools: agents get each
server's full tool set.

The Context7 entry is local because the Codex route is not available in
Antigravity. Codex reaches Context7's remote server and takes the key from a
header helper (see [Codex Context7 route](#codex-context7-route)). Antigravity's
shipped guide (`agy-customizations/docs/mcp_servers.md`) documents only `url`,
or the legacy `serverUrl`, for a remote server. `agy mcp add --header` writes
the header value into the file as given, and the MCP server fields in the
`agy` 1.5.28 binary include `headers`, `oauth`, and `authProviderType` but no
field for a command that prints headers. A remote entry would therefore hold the
key in the file.

Antigravity's guide allows a bare executable name in `command`. The entries
write the launcher's full path so that they do not depend on the `PATH`
Antigravity starts them with; `secret-exec` then finds `npx` on the `PATH` it
inherits. The modifier removes `type`, `url`, `serverUrl`, `httpUrl`, `auth`,
`oauth`, `authProviderType`, `env`, `envFile`, `env_vars`, `headers`,
`http_headers`, and `bearer_token_env_var` from both entries, and keeps their
other metadata, including the `disabled` flag that `agy mcp disable` sets. In a
file `agy` can read, every other entry and setting passes through unchanged and
in order. A missing or empty file gains only the managed entries, and a null or
false `mcpServers` counts as missing. A file that jq cannot read as one JSON
document, or whose `mcpServers` is present and is not an object, null or false,
fails the apply and leaves the file as it was. jq also reads some forms that
strict JSON rejects (`NaN`, `Infinity`, a leading-zero number such as `01`) and
writes them back as valid JSON; `agy` cannot read such a file at all. The file
becomes private (mode `0600`).

The output is two-space JSON with a final newline, the form `agy mcp add`
writes. When `agy` writes the file it also sorts the keys; the modifier keeps
whatever order it reads. In a scratch home on 2026-12-10, `agy` 1.5.28 listed
the Firecrawl entry as an enabled stdio server, and after `agy mcp disable` and
`agy mcp enable` rewrote the file, the modifier returned it byte for byte. In a
scratch home on 2026-12-11, `agy` 1.5.28 listed both entries as enabled stdio
servers.

Antigravity also keeps a second file, `~/.gemini/antigravity/mcp_config.json`,
which dotfiles#669 ties to the desktop app and the IDE. On the host it holds a
separate Firecrawl entry that the dotfiles do not manage. Which of the two
files a headless `agy` run reads, and whether a server named in both conflicts,
has not been established.

Antigravity's Context7 plugin, which the dotfiles do not manage, stays
installed. Its server is also named `context7` and points at Context7's remote
server with no header. Antigravity's changelog gives plugin server tools the
prefix `mcp_<plugin>_<server>_`. Whether the managed entry and the plugin's
server, both named `context7`, conflict in a run, and which of them answers a
Context7 call, has not been observed. Whether a headless print-mode run lists
and calls the managed servers' tools has not been observed either.

## OpenCode Context7 route

When `~/.config/opencode/opencode.json` exists as a regular file, an
after-update script sets its `context7` entry to Context7's remote server at
its OAuth address: `type` is `remote` and `url` is
`https://mcp.context7.com/mcp/oauth`. The script removes `command`,
`environment`, `env`, `env_vars`, `headers`, `http_headers`,
`bearer_token_env_var`, and `oauth` from that entry. `oauth` goes because it
can hold a client secret or turn the sign-in off. The script keeps an explicit
`enabled` value, or sets it to true, keeps the entry's other metadata, such as
`timeout`, and leaves every other server and setting as it was. OpenCode's
configuration offers no command that could supply the key: a header is a
literal, which would put the key in the file, `{env:NAME}`, which would put it
in OpenCode's environment, or `{file:path}`, which would leave it on disk in
plain text. OpenCode therefore signs in with OAuth, and the `context7` profile
is not involved. `secret-exec-migrate --retire-plaintext` requires that remote
entry and rejects every removed field.

The sign-in is the owner's step after the apply: `opencode mcp auth context7`.
OpenCode keeps the tokens in its own data directory, outside this repository,
so a new host needs the sign-in again. Until the sign-in, OpenCode has no
Context7 tools from a server. If the sign-in does not complete, or does not
last through a restart of OpenCode, OpenCode goes back to the local binding in
a later change (dotfiles#522).

## Codex exec-policy rule for firecrawl-axi

`firecrawl-axi` takes its Firecrawl key from `secret-exec`, through a
best-effort command shim mapped to the `firecrawl` profile (see
[Command shims](#command-shims)). Inside Codex's sandbox the key cannot
resolve, as long as Codex itself does not run under the `firecrawl` profile
(its shim starts it under none): the readiness helper sets the mode of
its state folder and writes there on every call, and the sandbox mounts that
folder read-only. Without an inherited fallback marker for `firecrawl` (see
[Best-effort launches](#best-effort-launches)), a strict
`secret-exec firecrawl -- firecrawl-axi` therefore fails there. The bare name
`firecrawl-axi` goes through the shim, which, under the same conditions, falls
back: it prints `secret-exec: starting firecrawl-axi without firecrawl
credentials` on standard error, sends no notification because the state folder
exists and it cannot write there (the folder exists on any host where the
readiness helper has run), and runs the command without a key. `search`,
`scrape`, and `parse` then work under the daily limit, and the commands that
need a key fail with `firecrawl-axi`'s `AUTH_REQUIRED` error.
Outside the sandbox, in a terminal or in a call that a rule below allows, the
shim falls back the same way when the credential provider is unavailable, and
without an inherited fallback marker each such fallback sends one notification,
unless it cannot write the readiness state folder or no notifier is available
(see [Best-effort launches](#best-effort-launches)).

Codex's exec policy runs a command outside the sandbox, without a prompt, when
its rules allow it. A shell line with several commands runs outside the sandbox
only when a rule allows every one of them. Codex loads every `*.rules` file in
the `rules` folder of its home, and the strictest matching decision wins. The
dotfiles manage one such file, `home/dot_codex/rules/firecrawl-axi.rules`,
which deploys to `~/.codex/rules/firecrawl-axi.rules` beside `default.rules`.
Codex writes `default.rules` itself, and the dotfiles do not manage it.

The file holds four rules, each with a `justification`, `match` examples, and
`not_match` examples, which Codex checks when it loads the file:

1. `firecrawl-axi` followed by `search`, `scrape`, `map`, `crawl`,
   `dev-search`, `github-search`, `papers`, `agent`, or `monitors` is allowed.
2. The same nine after the prefix `secret-exec firecrawl -- firecrawl-axi` are
   allowed. This explicit form carries the key on its own. The bare form of
   rule 1 carries it through the deployed shim when the credential provider is
   available.
3. `firecrawl-axi setup` requires a prompt, because it writes hooks into
   harness settings.
4. `secret-exec firecrawl -- firecrawl-axi setup` requires a prompt for the same
   reason.

`parse` deliberately has no rule. It runs inside the sandbox, where it works
through the shim's fallback without a key under the daily limit. In version
0.1.1 of `firecrawl-axi`, uploading a local file can run `curl` with arguments
taken from the server's reply, and the code checks only that the program is
`curl`. Outside the sandbox, a crafted reply could write any file in the home
folder.

Two `host_executable` lines, for `firecrawl-axi` and for `secret-exec`, end the
file. Without them, Codex falls back to the program's base name and would match
a program of that name at any path, such as a script in the workspace. With
`paths = []`, the rules match only the bare names, and a path-qualified program
stays in the sandbox.

`tests/codex-firecrawl-axi-rules.zsh` runs `codex execpolicy check` on the
file, both as is and with `--resolve-host-executables`, the mode Codex core
uses. It asserts the decision for each of the nine subcommands in both forms,
for `parse`, for `setup`, for path-qualified and relative programs, and for
lines that must match nothing: a bare `secret-exec firecrawl -- sh` and a
`secret-exec` call for another profile. It runs Codex only when `CODEX_BIN` names
a binary. Without it, the test skips that part, with a message. It fails when
`CODEX_BIN` is set but is not executable.

### What the rule opens

Codex may run those nine subcommands with any arguments, unprompted and outside
the sandbox. Outside the sandbox, the launcher resolves the key and hands it to
that one process, so Codex's own environment does not hold the key. The nine
subcommands make HTTPS calls, and in version 0.1.1 their code starts no other
program and writes no file. One argument reads a local file: `scrape
--schema-file <path>` reads that file outside the sandbox and uploads it when it
parses as a JSON object. A bare-name `firecrawl-axi` call inside a pipeline
whose other parts no rule allows stays in the sandbox and, as long as Codex
does not run under the `firecrawl` profile, runs without the key through the
shim's fallback; without an inherited fallback marker for `firecrawl`, the
strict form, `secret-exec firecrawl -- firecrawl-axi`, fails there.

### Limits

- The rule is a standing permission that concerns the key's owner. It is
  deployed on the owner's approval.
- It trusts the code of `firecrawl-axi` to run outside the sandbox. A new
  release needs the same reading of its code before the list of subcommands is
  kept or widened. The code of its dependency `axi-sdk-js` was not read.
- It lets Codex spend Firecrawl credits through `firecrawl-axi` without a
  prompt, including the paid `agent` and `monitors` commands.
- It confines the key to one process. It does not make the key unreadable to
  other commands by other routes.
- Codex's behavior was read from its source and documentation, and the test
  checks decisions only with a Codex that `CODEX_BIN` names. A check in a real
  Codex session establishes the rest, and is not part of the test.

## Validation

For each host:

1. Confirm fresh login, interactive, and non-interactive shells do not contain
   managed credential names.
2. Run launcher tests with synthetic values and confirm traced execution does
   not reveal them.
3. Exercise each consumer with a non-destructive authenticated operation.
4. Confirm retired plaintext sources are absent.
5. Confirm managed configuration contains no literal credentials or
   credential-bearing URLs.

Never print, trace, diff, log, or paste a credential value while validating.

## Rotation

Rotate one provider at a time:

1. Create the replacement credential without revoking the old one.
2. Update the backing keyring item through its secure interface.
3. Validate the consumer on every supported host without printing the value.
4. Revoke the old credential.
5. Revalidate the consumer and confirm ordinary shells remain clean.

Rotate multi-field credentials as one unit. A process keeps the value it was
started with, so restart any long-running consumer between steps 2 and 3. The
[keyless apps](#keyless-apps) hold no managed key and need no restart.
