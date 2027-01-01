---
status: accepted
---

# Start Agent Apps Without Managed Keys

This supersedes [ADR 0002](0002-app-boundary-secret-injection.md), which passed
`TYPESAFE_API_KEY` to Claude Code, Claude Desktop, Codex, and the ChatGPT
desktop app when they started, so that their `jev-axi` hooks could inherit it.

The key is no longer passed to the apps at their start. Their hooks start
`jev-axi` by name, and its own command shim resolves the key for that one
process through a strict mapping.

The four shims remain, because they also remove every other managed credential
that the calling shell holds. Without them, `claude` started under an Anthropic
experiments profile, for example, would use that profile's key. The command
dispatcher now treats the four names as keyless: it removes every managed name
and both launcher markers, then starts the app. It uses no command map,
launcher, or provider for them, so the apps start silently while the provider is
locked or unavailable. It still refuses to start an app when it cannot read
which names are managed.

Desktop entries still start the apps by bare name, because only a start through
the shim removes those credentials.

The costs are:

- Each `jev-axi` start inside these apps takes about 3 seconds longer, because
  it does its own provider lookup.
- While the provider is unavailable, a Jev safety hook that runs on each tool
  call is skipped, `jev-axi`'s local checks included, and the call goes ahead.
  Today that affects only the Codex hook.
  [dotfiles#758](https://github.com/nisavid/dotfiles/issues/758) tracks the
  follow-up.
- Inside Codex's sandbox on Linux, `jev-axi` run as a command cannot fetch its
  key, because the readiness helper cannot write its state folder there. It
  works only when run outside the sandbox. This follows from the code and
  configuration; it has not been tested in Codex.
  [dotfiles#759](https://github.com/nisavid/dotfiles/issues/759) tracks it. Both
  issues are to be settled before Codex is used here again.
- Tools that read the key straight from an app's environment lose it.

The Codex hooks are untested.

Considered and rejected:

- Deleting the four shims would let the apps inherit every managed credential
  that the calling shell holds.
- A separate starter for the four apps would need its own target search. It
  would also fail `secret-exec-migrate --retire-plaintext`, which requires every
  shim to resolve to the one command dispatcher.
- Launching the apps through `secret-exec` under some other profile would still
  depend on the provider.
