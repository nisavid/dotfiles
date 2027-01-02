# Disk space warning

`disk-space-warning` checks configured mount points on Linux. On each run it
sends one critical desktop notification per disk covering every warning line
newly crossed (a jump past two lines gives one), provided at least one state
store can be written (if both state stores fail to write, notifications repeat
on every run so warnings are not silently lost). A low disk warns again after
its free space recovers past its re-arm line, after a restart, when the runtime
folder has been cleared (at a login after the last logout, only where lingering
is off), or when its name or warning lines change in the settings (changing only
its path or re-arm line does not start tracking over). It stands beside
[`claude-data-disk-check`](CLAUDE_CODE_DATA.md) and does not replace or change
it.

chezmoi installs `~/.local/bin/disk-space-warning`,
`disk-space-warning.service`, `disk-space-warning.timer`, the
`graphical-session.target.wants` link that enables the timer, and the
after-apply start script on Linux only. macOS is omitted: the tool relies on
`/usr/bin/python3`, `/usr/bin/notify-send`, and systemd user units.

## What it does and does not do

- For each configured mount point, compares current free space (or percent
  used) against the disk's warning lines and tracks state per disk name in
  `$XDG_RUNTIME_DIR/disk-space-warning/state.json` (cleared after a restart, or
  when the runtime folder is cleared at a login after the last logout where
  lingering is off; falling back to `disk-space-warning.state.json` beside the
  report file, tagged with the current boot ID and an ownership marker so it
  resets across reboots and never deletes or overwrites unrelated files). State
  is saved after each disk is handled. Renaming a disk, or changing its warning
  lines, starts tracking over for that disk (saved entries for disks not in the
  settings are dropped once settings load, so renaming back to an earlier name
  warns again; earlier state files written without recorded warning lines adopt
  the current lines without re-warning); changing only a disk's path or re-arm
  line does not start tracking over. If both state stores fail to write,
  notifications repeat on every run by design so warnings stay loud.
- Bounds each disk read (`ismount` and `statvfs`) in time (10 seconds) in a
  daemon thread; a hung mount is abandoned and reported as unreadable on time
  and later disks are handled, but the process cannot exit while the kernel
  holds an unkillable wait (for example a FUSE server that took a request and
  stopped answering). Running the script directly is not held back once the
  stuck run has finished its work and released the lock. Starting the service
  through systemd (`systemctl --user start disk-space-warning.service`) joins
  the stuck start and is held back, like later timer runs, until the wait ends
  or systemd gives up on the stuck run (after `TimeoutStartSec` plus its stop
  timeouts), which marks the unit failed; the stuck process may remain.
- Bounds each disk's cause search (identifying the filesystem and walking
  `look_in`) from outside by the disk's time budget (`look_seconds`, sharing a
  210-second total budget from the start of the run) plus a 1-second margin. It
  lists direct children of each `look_in` folder first, then measures top
  folders with a small fixed set of daemon threads taking folders from a shared
  queue and nothing joined at exit, so one huge top folder, or a hang below a
  top folder (a subfolder deeper than the direct children of a `look_in`
  folder), blocks only one worker. A hung mount that is a `look_in` folder, or
  sits directly in one, stops the listing stage, so no folders may be reported
  for that disk, including `look_in` folders listed after it. Even then, the
  time limit, the `CAUSE` entry saying the search did not finish (with any
  partial results already collected safely), and later disks still hold; a hung
  mount is abandoned on time, but the process cannot exit while the kernel
  holds an unkillable wait (for example a FUSE server that took a request and
  stopped answering). Running the script directly is not held back once the
  stuck run has finished its work and released the lock. Starting the service
  through systemd (`systemctl --user start disk-space-warning.service`) joins
  the stuck start and is held back, like later timer runs, until the wait ends
  or systemd gives up on the stuck run (after `TimeoutStartSec` plus its stop
  timeouts), which marks the unit failed; the stuck process may remain. If the
  disk's filesystem cannot be identified when the search starts, the report says
  the search did not run.
- Shows desktop notifications that name only the disk, its free space, its
  percent used, and the report path (or note that no report file could be
  written). Folder names and configured mount paths never appear in
  notifications or in stderr/journal fallback lines.
- Writes timestamped warning, recovery, error, and recent-change cause entries
  to `~/.local/state/disk-space-warning/report.log` (mode `0600`), falling back
  to `$XDG_RUNTIME_DIR/disk-space-warning/report.log` if the primary report
  disk is full. If neither report file can be written, cause entries emit only
  a fixed priority-3 (`<3>`) line on stderr without folder names, and
  unreadable-disk fallback lines omit the configured mount path.
- Counts only data on the warned disk's filesystem during `look_in` cause
  searches (including same-disk btrfs subvolumes). Data on other filesystems
  mounted inside a searched folder, files outside `look_in`, unreadable files
  or directories, deleted files still held open by running processes, and
  entries skipped when the time or memory bound is reached are not counted.
  `look_in` folders skipped whole (missing, unreadable, on another filesystem,
  or a literal `~` path) are counted in the report entry so `nothing found`
  never hides them.
- Deletes nothing, stops nothing, and writes no temporary files, so it still
  runs when the filesystem holding `/tmp` is full.
- Uses an exclusive non-blocking lock in `$XDG_RUNTIME_DIR/disk-space-warning/lock`
  (falling back to `disk-space-warning.lock` beside the report file) so
  overlapping runs exit cleanly.

## Settings

A computer's own settings file goes at:

```text
~/.config/disk-space-warning/config.toml
```

This repository never manages that file (it is listed in `home/.chezmoiignore`)
and carries only an example file with placeholder paths and thresholds:
[`docs/disk-space-warning/config.example.toml`](disk-space-warning/config.example.toml).
Copy that file to `~/.config/disk-space-warning/config.toml` and replace every
mount point, folder, and threshold with values suited to your machine.

| Setting | Scope | Meaning |
|---|---|---|
| `look_seconds` | top level (optional, default `60`) | Finite positive time limit in seconds per disk for scanning `look_in` folders after a warning. All disks' searches share a 210-second total budget from the start of the run, and each disk's search runs under one outside deadline (its budget plus a 1-second margin, well inside `TimeoutStartSec=5min`). It lists direct children of each `look_in` folder first, then measures top folders with a small fixed set of daemon threads taking folders from a shared queue and nothing joined at exit, so a hang below a top folder (a subfolder deeper than the direct children of a `look_in` folder) blocks one worker only. A hung mount that is a `look_in` folder, or sits directly in one, stops the listing stage, so no folders may be reported for that disk, including `look_in` folders listed after it. Even then, the time limit, the `CAUSE` entry's "did not finish" note (with any partial results already collected), and later disks still hold; a hung mount is abandoned on time, but the process cannot exit while the kernel holds an unkillable wait (for example a FUSE server that took a request and stopped answering). Running the script directly is not held back once the stuck run has finished its work and released the lock. Starting the service through systemd (`systemctl --user start disk-space-warning.service`) joins the stuck start and is held back, like later timer runs, until the wait ends or systemd gives up on the stuck run (after `TimeoutStartSec` plus its stop timeouts), which marks the unit failed; the stuck process may remain. |
| `notify_command` | top level (optional) | Non-empty list of strings run as `[*notify_command, "--", title, body]`. Defaults to `["/usr/bin/notify-send", "--urgency=critical", "--app-name=Disk space"]`. |
| `name` | `[[disk]]` (required, unique) | Display label and state key for the disk in notifications, reports, and state (renaming a disk starts tracking over, including renaming back to an earlier name). |
| `path` | `[[disk]]` (required) | Mount point to measure (`os.path.ismount` must be true). Changing only `path` does not start tracking over. |
| `warn_free` | `[[disk]]` (with `rearm_free`) | List of free-space thresholds in strictly decreasing order, using `GB`, `GiB`, `TB`, or `TiB` (for example `["50 GiB", "25 GiB"]`). Mutually exclusive with `warn_used_percent`. Changing warning lines starts tracking over. |
| `rearm_free` | `[[disk]]` (with `warn_free`) | Free-space level that resets warnings for the disk; must be strictly above `warn_free[0]`. Changing only `rearm_free` does not start tracking over. |
| `warn_used_percent` | `[[disk]]` (with `rearm_used_percent`) | List of finite percent-used thresholds between `0` and `100` in strictly increasing order (for example `[75, 85]`). Mutually exclusive with `warn_free`. Changing warning lines starts tracking over. |
| `rearm_used_percent` | `[[disk]]` (with `warn_used_percent`) | Finite percent-used level between `0` and `100` that resets warnings for the disk; must be strictly below `warn_used_percent[0]`. Changing only `rearm_used_percent` does not start tracking over. |
| `look_in` | `[[disk]]` (optional, default `[]`) | List of directories searched for files and subdirectories on the warned disk's filesystem (including same-disk btrfs subvolumes) changed in the last hour when a warning fires (no `~` expansion; NUL characters are rejected). Paths appear only in the report log; `look_in` folders skipped whole are counted in the report entry, while other filesystems mounted inside a searched folder, files outside `look_in`, unreadable entries, unlinked open files, and entries past the time or memory bound are not counted. |

When running `disk-space-warning` by hand, `--config`, `--state`, and
`--report` override the default file and directory paths.

## Systemd user units on Linux

`disk-space-warning.timer` runs `disk-space-warning.service` every minute
(`OnCalendar=minutely`, `AccuracySec=10s`) while `graphical-session.target` is
active (`PartOf=graphical-session.target`, `WantedBy=graphical-session.target`).
The service runs at the lowest CPU and I/O priority (`Nice=19`,
`IOSchedulingClass=idle`), caps memory at `512M`, and logs only warnings and
errors (`LogLevelMax=warning`).

Both `disk-space-warning.timer` and `disk-space-warning.service` carry:

```ini
ConditionPathExists=%h/.config/disk-space-warning/config.toml
```

On a machine without `~/.config/disk-space-warning/config.toml`, neither the
timer nor the service runs, and no unit is marked failed.

### When the settings file is created or removed

`ConditionPathExists=` is checked when systemd starts a unit, not watched
continuously, so creating `~/.config/disk-space-warning/config.toml` during a
running desktop session does not start the timer by itself.

The sure way to start or stop the timer after creating or removing the settings
file is to run systemd directly:

```shell
systemctl --user start disk-space-warning.timer   # after creating config.toml
systemctl --user stop disk-space-warning.timer    # after removing config.toml
```

`run_onchange_after_start-disk-space-warning.sh.tmpl` records the hashes of
both units, the resolved `systemctl` path, whether the user service manager is
reachable, and whether the settings file is `present` or `absent` (never its
contents), and reruns whenever any of those changes. Because of that:

- If `~/.config/disk-space-warning/config.toml` was absent at the last
  `chezmoi apply` and you create it, the next `chezmoi apply` reruns the
  after-apply script and starts the timer if the desktop session is running.
- If `~/.config/disk-space-warning/config.toml` was present at the last
  `chezmoi apply` and you remove it and leave it removed, the next
  `chezmoi apply` reruns the after-apply script and stops the timer if it is
  active.
- If you remove and re-create (or create and remove) the file between
  `chezmoi apply` runs with nothing else changed (neither unit, the
  `systemctl` path, nor user service manager reachability), `chezmoi apply`
  does not rerun the after-apply script and will not start or stop the timer.
  Use `systemctl --user start disk-space-warning.timer` or
  `systemctl --user stop disk-space-warning.timer` directly instead.
- On the next desktop login, `graphical-session.target` evaluates
  `ConditionPathExists=` fresh, starting the timer if the file exists and
  skipping it if the file is absent. If the file is removed while the timer is
  still active, `ConditionPathExists=` on `disk-space-warning.service` still
  prevents further service runs immediately.

### Checking status

```shell
systemctl --user list-timers disk-space-warning.timer
systemctl --user status disk-space-warning.timer disk-space-warning.service
journalctl --user -u disk-space-warning
systemctl --user start disk-space-warning.service   # run once now
```

## Tests

- `tests/disk-space-warning.zsh` checks the systemd unit contracts, verifies
  `ConditionPathExists=` with `systemd-analyze condition` on Linux, exercises
  `run_onchange_after_start-disk-space-warning.sh.tmpl` against a fake
  `systemctl`, validates `docs/disk-space-warning/config.example.toml`, and
  checks Linux/macOS chezmoi deployment and unmanaged-config behavior. It runs
  in the `shell-bindings` CI group on Linux and macOS.
- `tests/test_disk_space_warning.py` runs portable unit tests on every platform
  and exercises `disk-space-warning` against disposable `tmpfs` mounts inside a
  new mount namespace (`unshare -Urm`, or `unshare -m` as root). Where mount
  namespaces cannot be created (for example on macOS or in restricted
  sandboxes), it runs the unit tests, prints a clear skip notice for the
  namespace tests, and exits `0`. It runs in the `python-checks` CI group on
  Linux and macOS.
- `tests/platform-portability.zsh` keeps the script, units, wants symlink, and
  start script out of macOS deployments.
