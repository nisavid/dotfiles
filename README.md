# 🏠 dotfiles

My [dotfiles], managed by [chezmoi].

[dotfiles]: https://dotfiles.github.io
[chezmoi]: https://chezmoi.io

This incorporates my other configuration repositories by reference as
[chezmoi externals]:

[chezmoi externals]: https://chezmoi.io/user-guide/include-files-from-elsewhere

- [astronvim-config](https://github.com/nisavid/astronvim-config)

- [zsh-config](https://github.com/nisavid/zsh-config)

Zsh startup is installed from a commit-addressed archive with a SHA-256 pin in
`home/.chezmoiexternals/zsh-config.toml`. To update it, review the upstream
revision, verify the archive, and change its full commit and checksum together
in a reviewed dotfiles change. Refreshing externals cannot advance the revision
or accept changed archive bytes.

Applying the archive installs the paths it supplies from the reviewed contents
and preserves additional host-local profiles and runtime state outside those
paths in `~/.config/zsh`. The no-tracking hook retires the legacy
`zshrc.d/no-tracking.local.zsh` link when the modern profile is available.
Existing Git metadata is also retained to avoid discarding local work, but
chezmoi no longer pulls that checkout. Use the dotfiles pin to update managed
startup code; direct Git pulls or a host-defined `ZDOTDIR_ORIGIN` bypass this
deployment policy. This pin controls acquisition, not subsequent local edits or
separately downloaded Zsh plugins.

## 🛠️ Installation

#### [Install chezmoi](https://chezmoi.io/install)

#### Initialize chezmoi

```shell
chezmoi init https://github.com/nisavid/dotfiles
```

#### Apply dotfiles

```shell
chezmoi apply
```

## Services

- [Proton Drive](docs/PROTON_DRIVE.md): read-only Dolphin access during a
  Plasma session, with explicit activation and start, status, and stop controls.
- [Hindsight](docs/HINDSIGHT.md): retain reusable templates and a reviewed
  release pin, with no active consumer binding.
- [Standing resource admission](home/dot_config/systemd/user/standing-resource-admission.service)
  supervises the admission companion on Linux using the existing memory
  telemetry stream. See `OPERATING.md` alongside the installed companion for
  the standing grant and launcher check. Enable and start the service only at
  the coordinated activation step after artifact readback, grant provisioning,
  and launcher binding.

## Checks

- [Claude Code data on disk](docs/CLAUDE_CODE_DATA.md): `claude-data-disk-check`
  reports free space on the home filesystem and the size of each kind of
  Claude Code data kept under ten-year retention, and warns below a threshold
  you set. On Linux a daily user timer runs it and shows a desktop
  notification below 50 GB free or when the check fails.
  [`claude-helper-transcripts`](docs/CLAUDE_CODE_DATA.md#compress-old-helper-transcripts)
  compresses old helper-agent transcripts in place and restores them; nothing
  runs it on a schedule.
- [Disk space warning](docs/DISK_SPACE_WARNING.md): `disk-space-warning` runs
  from a minutely systemd user timer on Linux when a machine has its own
  `~/.config/disk-space-warning/config.toml`, showing desktop notifications as
  configured mount points cross free-space or percent-used warning lines and
  writing recent-write reports to `~/.local/state/disk-space-warning/report.log`.
  It stands beside `claude-data-disk-check`.

## Optional Codex quota safeguard

The [quota safeguard adapter](docs/CODEX_QUOTA_SAFEGUARD.md) installs a reviewed
`nisavid/agents` revision on Linux when explicitly selected. It is disabled by
default and never activates the watcher or MCP companion during chezmoi apply.
