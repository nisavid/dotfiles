# Hooks-off Git wrapper

On Linux, chezmoi installs a `git` wrapper and a companion environment file
with private permissions (`0700` directories, `0700` wrapper, `0600`
environment file):

- `~/.local/share/git-hooks-off/path-v1/git` — the sole file in its directory
- `~/.local/share/git-hooks-off/hooks-off-env-v1.sh` — rendered with the
  absolute path to `~/.local/share/git-hooks-off/path-v1`

Neither file is deployed on macOS. Nothing in this repository puts
`~/.local/share/git-hooks-off/path-v1` on `PATH` or sets `CLAUDE_ENV_FILE`.

## What it does

### Wrapper (`path-v1/git`)

`path-v1/git` runs `/usr/bin/git` with command-line options that disable hook
files, the filesystem monitor, and each of Git's 29 hook events:

- `-c core.hooksPath=/dev/null`
- `-c core.fsmonitor=false`
- `-c hook.<event>.enabled=false` for all 29 events

Because these settings are passed as arguments, they hold even when a caller
strips or replaces `GIT_*` environment variables. The wrapper edits no
configuration file and passes arguments, standard streams, exit status, and
working directory through unchanged.

Before running Git, `path-v1/git` inspects the configuration visible to the
invocation (all scopes, pre-command options such as `-C`, `-c`, `--config-env`,
and `--git-dir`, and `GIT_CONFIG_*` variables). It refuses without running the
command—printing a `git (hooks off): refused` line to standard error and
exiting with status `125`—when:

- `/usr/bin/git` is missing, unreadable, or older than 2.55.0;
- `GIT_CONFIG` is set;
- Git cannot read the configuration or rejects a pre-command option;
- any `hook.*` setting is present other than command-scope
  `hook.<event>.enabled=false` entries for the 29 events; or
- any `includeIf` setting uses an `onbranch:` condition.

### Environment file (`hooks-off-env-v1.sh`)

`hooks-off-env-v1.sh` is a `bash` and `zsh` snippet. Each time it is sourced,
it:

1. prepends `~/.local/share/git-hooks-off/path-v1` to `PATH`;
2. exports the same 31 settings as `GIT_CONFIG_COUNT` / `GIT_CONFIG_KEY_*` /
   `GIT_CONFIG_VALUE_*` variables while preserving any existing caller entries
   and reusing its own slice (`GITNH_ENV_BASE`) on repeated runs; and
3. runs `path-v1/git --version` so any refusal line for the current directory
   appears.

Claude Code sources it before each shell command when `CLAUDE_ENV_FILE` names
it.

If `command -v git` does not resolve to `path-v1/git` after updating `PATH`, it
skips the `--version` check and prints a `git (hooks off): WARNING` line to
standard error. If `GIT_CONFIG_COUNT` is set to a non-numeric, zero-prefixed,
or overly long value, it exports `GIT_CONFIG_COUNT=git-hooks-are-not-off` to
block Git in that shell and prints a `git (hooks off): STOP` line.

### Checking whether it is active

Run:

```sh
command -v git
git config --show-scope --get hook.pre-commit.enabled
```

The wrapper is active when the first command prints
`~/.local/share/git-hooks-off/path-v1/git` (expanded) and the second prints
`command` and `false` (or a `git (hooks off): refused` line).

## Requirements

- Linux and `/usr/bin/git` 2.55.0 or later (Git 2.31.0+ reads
  `GIT_CONFIG_COUNT`; Git 2.55.0+ adds `hook.<event>.enabled`).
- Only the owning user and root may have write permission on the wrapper, its
  directory, every ancestor directory, and the environment file. After
  applying, check that `~`, `~/.local`, `~/.local/share`, and the installed
  folders are not writable by group or others. An apply can keep the earlier mode
  of a folder that already existed.
- The wrapper directory holds only `git` and has an absolute path with no
  spaces and no trailing slash.

## Where it does not work

The header comments of `path-v1/git` and `hooks-off-env-v1.sh` hold the full
list of limits.

- **Non-Linux platforms and older Git:** neither file deploys on macOS, and
  `path-v1/git` refuses to run when `/usr/bin/git` is older than 2.55.0.
- **Git started outside the shell:** Git processes launched directly by Claude
  Code or the Claude desktop app itself (such as worktree creation) are not
  covered.
- **Unloaded environment file:** a shell or session that never loaded
  `hooks-off-env-v1.sh` gives no warning. Only running the check above shows
  it.
- **Future Git hook events:** Git newer than 2.98.0 may add hook events absent
  from the wrapper's 29-event list.
- **Other repositories and newly created repositories:** submodules, other
  worktrees, other repositories entered by Git, and repositories created by
  `git clone` or `git init` do not have their configuration checked beforehand.
- **Includes that change or match during a command:** only `includeIf` with
  `onbranch:` is refused; `hasconfig:` includes or tracked included files that
  change mid-command can still configure hooks.
- **Caller overrides and child invocations:** command-line `-c` or
  `--config-env` options setting `core.hooksPath` or `core.fsmonitor` replace
  the wrapper's settings; programs or aliases started by Git run with Git's own
  exec directory first on `PATH` and can clear `GIT_*` or pass `-c`.
- **Direct calls, `PATH` changes, and environment clearing:** invoking
  `/usr/bin/git`, another full path, or a `git-*` binary bypasses the wrapper,
  as does prepending another `git` to `PATH`. With `hooks-off-env-v1.sh`, only
  `GIT_CONFIG_COUNT` remains in those cases—without configuration checks or
  refusals—and environment-clearing programs (`sudo`, `tox`, containers, `ssh`)
  or programs setting their own `GIT_CONFIG_COUNT` drop those variables too.
- **Receiving repositories and standalone tools:** hooks in the receiving
  repository of a `git push` still run, as do standalone programs that execute
  hook files themselves (such as `git cvsserver`).
- **Tools that inspect `core.hooksPath` or rely on hooks:** `git config
  core.hooksPath` reports `/dev/null` (so commands such as `git lfs install
  --local` fail), hook side effects (such as Git LFS upload) do not happen, and
  test suites that expect hooks or configure `hook.*` settings fail.
- **Non-hook execution paths:** only hooks and `core.fsmonitor` are disabled.
  Git still runs clean/smudge/process filters, SSH commands, credential and
  askpass helpers, pagers, editors, signing programs, external diff/textconv/
  merge drivers, remote helpers, `!` aliases, `!` submodule update commands,
  `uploadpack.packObjectsHook`, and `gc.recentObjectsHook`.
- **Not tested:** the Claude desktop app, and `CLAUDE_ENV_FILE` set in Claude
  Code's settings.
