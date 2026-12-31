---
name: routing-hf-test-caches
description: Use when changing or diagnosing Codex-only Hugging Face cache routing for repo tests, pytest or test wrappers, HF_HUB_CACHE enforcement hooks, bypass markers, or adapting the same test-cache policy to another repository.
---

# Routing HF Test Caches

## Core Rule

Repo tests that may consume Hugging Face artifacts use the repo's local testing cache through Codex-only wrappers. Normal HF work keeps the ambient user cache unless the operator asks otherwise.

Never print, commit, or summarize private local cache paths. Treat the policy's exact paths as local secrets.

## Quick Reference

| Situation | Action |
| --- | --- |
| Run repo tests | Use the normal test command; wrappers route known test entrypoints. |
| Diagnose policy state | Run `codex-hf-cache-policy inspect`; it withholds private paths. |
| Intentional exception | Set `CODEX_HF_CACHE_POLICY_BYPASS=1` and state the reason first. |
| Hook blocks a false positive | Bypass once, then narrow the matcher or wrapper rule. |
| Add another repo | Add a private policy entry; do not put local cache paths in tracked docs or skills. |

## Workflow

1. Check `codex-hf-cache-policy inspect` from the target repo.
2. Prefer ordinary test entrypoints (`pytest`, `python -m pytest`, `uv run pytest`, `tox`, `nox`, `hatch test`).
3. If a command is blocked, decide whether it is a real exception or a matcher bug.
4. For a real exception, announce the reason and rerun with `CODEX_HF_CACHE_POLICY_BYPASS=1`.
5. For a matcher bug, update the private wrapper or hook policy and run its verification tests.

## Updating the Policy

Keep exact repo identities, cache roots, and wrapper directories in the private local policy bundle. Keep user-global skills generic and path-free.

When changing behavior, verify:

- Wrapper routes known test commands inside the repo.
- Wrapper delegates unchanged outside the repo.
- Bypass prevents routing and hook denials.
- Hooks deny absolute-path or explicit-cache test bypasses.
- `inspect` does not print private paths.

## Adapting to Another Repo

Create a private per-repo policy entry with:

- Stable repo identity, preferably git common dir or canonical remote.
- Testing cache root.
- Wrapped test entrypoints.
- Deny rules for bypassing wrappers.
- A bypass marker and operator-facing reason requirement.

Do not encode these specifics in committed repo files, global skills, or chat summaries unless the human operator explicitly approves.

## Common Mistakes

| Mistake | Fix |
| --- | --- |
| Setting `HF_HUB_CACHE` globally in Codex config | Route only test entrypoints through wrappers. |
| Relying on the agent to remember the cache | Put routing in wrappers and hooks. |
| Blocking every command containing `test` | Match known test entrypoints and keep an explicit bypass. |
| Printing configured paths while debugging | Use sanitized `inspect` output or inspect files locally without quoting paths. |
