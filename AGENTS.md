# Agent Instructions

This repository is the chezmoi source for managed dotfiles. `.chezmoiroot` is `home`, so only `home/` deploys to `$HOME`; repository-root files like this one govern work on the repository itself.

## Agent skills

### Issue tracker

Issues live in this repo's GitHub Issues, via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical triage labels, verbatim: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Multi-context: root `GLOSSARY-MAP.md` names each context and links its `GLOSSARY.md` under `docs/<context>/`; system-wide ADRs live under `docs/adr/`. The map lists in-repo contexts only. See `docs/agents/domain.md`.

When introducing or revising Sacrysty or Codiquary domain concepts in this repository's design work, follow the [shared domain naming convention](docs/research/CRYPTO_RELEASE_OPS_NAMING.md#domain-naming-convention).

## Git and validation

Use Conventional Commits for commits and pull request titles; `cog.toml` and the repository hooks enforce the policy. Every change requires `git diff --check`.

Treat `$HOME/.local/share/chezmoi` as the stable primary checkout. Preserve whichever branch is checked out there: do not switch or detach that checkout unless Ivan explicitly directs the branch change. Perform other branch work in a persistent sibling worktree under `$HOME/.local/share/chezmoi.wt/`.

Before publication, run the suites that own the touched files.

- Run `zsh tests/platform-portability.zsh` for deployment bindings and the required CI workflow, `platform-portability.yml`. For changes to that workflow, also run `zsh tests/ci-test-group.zsh` for concurrency and matrix coverage.
- Run `GLOBAL_AGENTS_POLICY_PUBLIC_ONLY=1 zsh -f tests/global-agents-policy.zsh` for the repository's `AGENTS.md`.
- Run `zsh tests/public-agent-skills.zsh` for agent skills.
- Run `zsh tests/privacy-scan.zsh` and `python3 scripts/privacy-scan --root . --require-age-manifest` for anything touching encrypted or private material.

CI runs these checks. Local full scanning requires the official checksum-pinned `age-inspect` from `.github/workflows/privacy-age-integrity.yml` with exact version output `v1.3.1`, installed in an absolute directory outside the scan root named by `AGE_TOOLING_DIRECTORY`. Invoke it with `AGE_TOOLING_DIRECTORY=/absolute/external/age-bin python3 scripts/privacy-scan --root . --require-age-manifest`; a PATH-only `age` or `age-inspect` installation is insufficient.

`Verify trusted base against candidate data` is the sole job in `privacy-age-integrity.yml`. With no job condition or dependencies, it serves as the workflow's gate. Lost-signer recovery requires that exact check name and removes it for one merge. A separate gate would duplicate the expected failure. Reconsider the gate design if the workflow gains a second job.

Never commit plaintext secrets. Secret-bearing snippets live as `.age` envelopes under `home/`; treat any plaintext credential in the working tree as a stop-and-report gate.

## Cross-Harness Work

A concern is cross-harness when it spans more than one agent harness: a shared rule, skill, tool binding, hook, or shared behavior. Work on it covers every harness it reaches across spec, design, implementation, tests, review, deployment, and regression coverage.

Keep one source for shared behavior and vary only where harnesses differ. Test each part in its own harness against the shared contract; evidence or review from one harness does not stand in for another. When a harness is deferred or unsupported, state which and why in the spec and pull request, track what remains, and never claim coverage for an omitted harness.

## Mislabeled Versions

A build artifact (package, plugin, skill bundle, archive, release, or snapshot) or versioned record (tag or release entry) is mislabeled when its version string does not match what it actually is (for example, a snapshot carrying a release version).

When a mislabeled artifact is found, block further publication, delete or revoke existing publications, correct current public references (leaving edit histories and merged commits intact), and omit the wrong version string in new public references unless historical context requires marking it clearly as mislabeled. A mislabeled artifact does not occupy that version slot; only the human operator may grant an exception. Local or test-rig installs are unaffected.

## After merging to `main`

Applying the merge to the dotfiles host is part of the merge: the merger does it before calling the merge finished, following `docs/agents/post-merge-apply.md`. While any hold exists, never run a bare `chezmoi apply`, `chezmoi update` or `chezmoi init --apply`, because each also applies held targets.

## Operating Policy

- This repository uses agentic engineering and operations. Agents should perform assigned tasks autonomously until they reach a boundary that requires stakeholder policy or an unavailable control surface.
- The user reserves authority over project initiatives and over initiation or continuation of work sessions. Within an active user-directed session, agents should drive execution, review loops, commits, publication steps, and cleanup unless escalation is required.
- Escalate when a decision or action impacts stakeholder concerns and the stakeholder's policy is unknown or uncertain.
- Escalate when an action must be taken but the agent lacks an autonomous control surface for it.
- When escalating a decision and a set of plausible, distinct choices is known, use a multiple-choice input tool if one is available in the interactive context. Include a way for the human operator to provide custom input.
- When escalating an action with a known prescribed path, present the steps clearly for the human operator to perform. Prefer fewer steps; present commands in easily copyable blocks, and prefer a single one-line command when practical.
- For every escalation, make the return contract clear: state exactly what result, confirmation, artifact, or output is needed to hand control back to the agent, and make it easy to validate.
- Prefer verified repository facts over guesses or aspirational guidance.
- When adding new agent-facing instructions, ask whether the information is durable, non-obvious, and useful before scouting a task.
- Remove guidance that becomes redundant with ordinary file discovery.
