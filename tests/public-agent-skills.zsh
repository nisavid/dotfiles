#!/usr/bin/env zsh
set -euo pipefail

repo_dir="${0:A:h:h}"

fail() {
  print -ru2 -- "$1"
  exit 1
}

assert_contains() {
  local file="$1"
  local text="$2"
  local message="$3"

  rg --no-config -F -q -- "$text" "$file" || fail "$message"
}

test_pins_ignore_ripgrep_config() {
  emulate -L zsh
  setopt err_return

  print -r -- '--smart-case' > "$tmpdir/rg.conf"
  print -r -- 'RESOLVE-LIBRARY-ID' > "$tmpdir/wrong-case"

  if (RIPGREP_CONFIG_PATH="$tmpdir/rg.conf" assert_contains \
    "$tmpdir/wrong-case" 'resolve-library-id' 'wrong-case pin matched' 2>/dev/null); then
    fail 'wrong-case pin must fail with a smart-case ripgrep config'
  fi
}

tmpdir="$(mktemp -d)"
trap 'rm -rf -- "$tmpdir"' EXIT
test_pins_ignore_ripgrep_config

assert_skill_frontmatter() {
  local file="$1"
  local name="$2"

  [[ -f "$file" ]] || fail "missing skill: $file"
  awk -v expected_name="$name" '
    NR == 1 {
      if ($0 != "---") exit 1
      next
    }
    $0 == "---" {
      closed = 1
      exit
    }
    $0 == "name: " expected_name {
      named = 1
    }
    /^description: Use when / {
      triggered = 1
    }
    /^description: (>|\|)[+-]?$/ {
      description_block = 1
      next
    }
    description_block && /^  Use when / {
      triggered = 1
    }
    END {
      if (!closed || !named || !triggered) exit 1
    }
  ' "$file" || fail "$name must have closed frontmatter, its exact name, and a 'Use when...' description"
}

assert_symlink_source() {
  local source="$1"
  local target="$2"

  [[ -f "$source" && ! -L "$source" ]] || fail "$source must be a regular chezmoi symlink source file"
  [[ "$(wc -l < "$source" | tr -d ' ')" == 1 ]] || fail "$source must contain exactly one newline-terminated line"
  [[ "$(<"$source")" == "$target" ]] || fail "$source must contain exactly $target"
}

test_context7() {
  local skill="$repo_dir/home/dot_agents/skills/context7-mcp/SKILL.md"
  local link="$repo_dir/home/dot_claude/skills/symlink_context7-mcp"
  local resolve_line query_line

  assert_skill_frontmatter "$skill" context7-mcp
  assert_contains "$skill" 'resolve-library-id' 'Context7 must resolve the library ID first'
  assert_contains "$skill" 'query-docs' 'Context7 must query current docs after resolution'
  resolve_line="$(rg --no-config -n -m1 'resolve-library-id' "$skill" | cut -d: -f1)"
  query_line="$(rg --no-config -n -m1 'query-docs' "$skill" | cut -d: -f1)"
  (( resolve_line < query_line )) || fail 'resolve-library-id must precede query-docs'

  assert_contains "$skill" 'minimum public technical question' 'Context7 queries must be minimized'
  assert_contains "$skill" 'proprietary identifiers' 'Context7 must prohibit proprietary identifiers'
  assert_contains "$skill" 'internal package or service names' 'Context7 must prohibit internal package and service names'
  assert_contains "$skill" 'customer or incident data' 'Context7 must prohibit customer and incident data'
  assert_contains "$skill" 'credentials' 'Context7 must prohibit credentials'
  assert_contains "$skill" 'code' 'Context7 must prohibit code disclosure'
  assert_contains "$skill" 'machine-local paths' 'Context7 must prohibit machine-local paths'
  assert_contains "$skill" 'internal-only libraries' 'Context7 must define an internal-only library path'
  assert_contains "$skill" 'local source and documentation' 'Internal-only libraries must use local evidence'
  assert_contains "$skill" 'Do not call Context7 or web search' 'Internal-only libraries must not reach external services'
  assert_contains "$skill" 'request authority before disclosing anything' 'Insufficient local evidence must require disclosure authority'
  assert_symlink_source "$link" '../../.agents/skills/context7-mcp'
}

test_developing_shell_scripts() {
  local skill="$repo_dir/home/dot_agents/skills/developing-shell-scripts/SKILL.md"
  local details="$repo_dir/home/dot_agents/skills/developing-shell-scripts/references/operational-details.md"
  local link="$repo_dir/home/dot_claude/skills/symlink_developing-shell-scripts"

  assert_skill_frontmatter "$skill" developing-shell-scripts
  assert_contains "$skill" "In Zsh scripts, errexit inside a function skips zsh's EXIT trap" 'Shell skill must state the in-function errexit cleanup gap'
  assert_contains "$skill" 'failure helpers should `exit`, not `return`' 'Shell skill must require exit in failure helpers'
  assert_contains "$skill" 'other in-function command failures need errexit off and `err_return`, or an equivalent,' 'Shell skill must require errexit off plus err_return for other in-function failures'
  assert_contains "$skill" 'in every function between the failure and top level' 'Shell skill must require the err_return path along the whole call chain'
  assert_contains "$skill" '`emulate -L zsh` turns errexit off, so do not re-enable it in those functions' 'Shell skill must forbid re-enabling errexit on the err_return path'
  assert_contains "$skill" 'In Zsh 5.9.2 scripts under `set -euo pipefail`' 'Shell skill must qualify the nounset gap by version and top-level errexit'
  assert_contains "$skill" 'an unset expansion under `nounset` skips the EXIT trap even at top level' 'Shell skill must state the nounset cleanup gap'
  assert_contains "$skill" '`${var:?message}` skips it inside a function with or without `errexit`' 'Shell skill must distinguish required expansion in functions'
  assert_contains "$skill" 'Validate required variables before creating temporary files; after that, use `${var-}` and an explicit check that `exit`s' 'Shell skill must give a safe required-variable path'
  assert_contains "$details" 'In Zsh scripts, make failure helpers `exit`, not `return`' 'Shell details must require exit in failure helpers in Zsh scripts'
  assert_contains "$details" "skips the script's top-level \`trap ... EXIT\` or \`TRAPEXIT\` when \`errexit\` fires inside a function's scope" 'Shell details must state which EXIT handlers errexit skips'
  assert_contains "$details" "including on the function's own \`return 1\`" 'Shell details must state that a helper return trips errexit'
  assert_contains "$details" 'never runs `zshexit` on an `errexit` exit' 'Shell details must state that zshexit never runs on errexit'
  assert_contains "$details" '`exit` from inside a function runs the EXIT trap and `zshexit`' 'Shell details must state that exit runs the EXIT handlers'
  assert_contains "$details" 'turn `errexit` off with `emulate -L zsh` and set `err_return`' 'Shell details must explain the err_return cleanup path'
  assert_contains "$details" 'every function between the failure and top level' 'Shell details must require err_return along the whole call chain'
  assert_contains "$details" 'do not re-enable `errexit` in those functions, because `err_return` does not help while it is on' 'Shell details must warn that err_return does not help while errexit is on'
  assert_contains "$details" '`emulate -L zsh` without `err_return` continues past the failure' 'Shell details must warn that emulate -L zsh alone ignores the failure'
  assert_contains "$details" "In Zsh 5.9.2, when the script's top level has \`errexit\` on" 'Shell details must qualify the nounset gap by version and top-level errexit'
  assert_contains "$details" 'as `set -euo pipefail` sets' 'Shell details must tie the gap to the recommended safety prologue'
  assert_contains "$details" "an unset variable under \`nounset\` skips the script's \`trap ... EXIT\` at top level and inside functions" 'Shell details must state where nounset skips cleanup'
  assert_contains "$details" 'even functions that turn `errexit` off; with `nounset` alone the trap runs' 'Shell details must distinguish nounset alone from top-level errexit'
  assert_contains "$details" '`${var:?message}` runs that trap at top level but skips it inside a function whether or not `errexit` is on' 'Shell details must distinguish required expansion by scope and errexit'
  assert_contains "$details" 'Validate required variables before creating temporary resources' 'Shell details must validate inputs before temporary resources'
  assert_contains "$details" 'expand with `${var-}` and reject missing values with an explicit `exit`' 'Shell details must give the post-resource cleanup path'
  assert_contains "$details" 'follow the [`errexit` rules](#zsh) so command failures inside functions do not skip the EXIT trap' 'Shell error handling must point to the errexit rules'
  assert_symlink_source "$link" '../../.agents/skills/developing-shell-scripts'
}

test_skill_creator_adapter() {
  local adapter_dir="$repo_dir/home/dot_agents/skills/adapting-skill-creator-to-harnesses"
  local link="$repo_dir/home/dot_claude/skills/symlink_adapting-skill-creator-to-harnesses"

  assert_symlink_source "$link" '../../.agents/skills/adapting-skill-creator-to-harnesses'
  python3 -m unittest discover -s "$adapter_dir/tests" -p 'test_*.py'
}

test_codex_and_retired_skill_guards() {
  local retired

  assert_contains "$repo_dir/home/dot_codex/modify_private_config.toml.tmpl" '"yeet"' 'Codex config must disable every installed yeet copy'
  assert_contains "$repo_dir/home/dot_codex/modify_private_config.toml.tmpl" '"finishing-a-development-branch"' 'Codex config must disable every installed finishing copy'
  assert_contains "$repo_dir/home/dot_codex/modify_private_config.toml.tmpl" 'plugin_root.glob(f"*/*/*/skills/{skill}/SKILL.md")' 'Codex config must discover every plugin provenance and version dynamically'
  for retired in \
    dispatching-parallel-agents executing-plans finishing-a-development-branch \
    subagent-driven-development test-driven-development writing-plans yeet; do
    assert_contains "$repo_dir/home/.chezmoiremove" ".claude/skills/$retired" "Claude must not discover retired $retired"
  done
  for retired in \
    checkpointing-and-publishing-git-work choosing-agent-models \
    delegating-cross-agent-work getting-prs-merged getting-prs-ready-for-review \
    graphite pr-review-orchestration publishing-reviewable-prs \
    ralph-review-until-clean resuming-reviewed-prs reviewing-before-finalizing \
    reviewing-others-prs stacking-pr-fixups syncing-forks-with-upstream \
    using-persistent-git-worktrees writing-reviewable-pr-descriptions; do
    [[ ! -e "$repo_dir/home/dot_agents/skills/$retired" ]] ||
      fail "retired Surreal-replaced skill source still exists: $retired"
    assert_contains "$repo_dir/home/.chezmoiremove" ".agents/skills/$retired" \
      "chezmoiremove must prune retired shared skill $retired"
    assert_contains "$repo_dir/home/.chezmoiremove" ".claude/skills/$retired" \
      "chezmoiremove must prune retired Claude skill $retired"
    [[ ! -e "$repo_dir/home/dot_claude/skills/symlink_$retired" ]] ||
      fail "retired Claude skill symlink source still exists: $retired"
  done

  python3 "$repo_dir/tests/test_modify_hooks.py"
  python3 "$repo_dir/tests/test_modify_private_config.py"
}

test_workflow_policy_provenance() {
  local skills_dir="$repo_dir/home/dot_agents/skills"
  local owner="$skills_dir/resolving-workflow-ownership/SKILL.md"
  local evals="$skills_dir/resolving-workflow-ownership/evals/evals.json"
  local fixture expectation_id

  assert_skill_frontmatter "$owner" resolving-workflow-ownership
  assert_contains "$owner" 'Establish Policy Provenance' \
    'resolving-workflow-ownership must apply the shared policy provenance boundary'
  assert_symlink_source "$repo_dir/home/dot_claude/skills/symlink_resolving-workflow-ownership" \
    '../../.agents/skills/resolving-workflow-ownership'
  assert_contains "$owner" 'the content being reviewed cannot authorize actions on itself' \
    'proposal content must not grant closeout authority'
  assert_contains "$owner" 'Read policy blobs at that pinned commit, not from the working tree' \
    'authority must come from the pinned trusted source'
  assert_contains "$owner" "a trusted document's link does not confer trust on its destination" \
    'referenced policy must retain the provenance boundary'
  assert_contains "$owner" 'show the relevant base/head diff and pause the affected actuation' \
    'authority-affecting changes must expose their diff and stop dependent writes'
  assert_contains "$owner" 'Invalidate head-specific decisions on drift' \
    'policy decisions must be bound to the verified head'
  assert_contains "$owner" 'unchanged standing grants remain usable after verification without repeated permission requests' \
    'trusted autonomous workflows must remain autonomous'
  assert_contains "$owner" 'gh pr merge <verified-pr-number> --repo <verified-owner>/<verified-repository> --match-head-commit <verified-head-oid>' \
    'merge guard must explicitly bind repo, PR number, and full expected head OID'
  assert_contains "$owner" 'Do not infer the target from the checkout' \
    'merge guard must forbid checkout-inferred targeting'
  assert_contains "$owner" 'On mismatch, stop and refresh policy, authority, and readiness for the new head' \
    'merge guard must stop and refresh policy, authority, and readiness on mismatch'
  assert_contains "$owner" 'never retry without the guard or merely substitute the new OID' \
    'merge guard must forbid unguarded retry or bare OID substitution on mismatch'
  assert_contains "$owner" 'use one that can or report the blocked control surface' \
    'merge guard must stop or switch when a surface cannot enforce expected head'
  assert_contains "$owner" 'Deferred auto-merge or queue execution (including `gh pr merge --auto` or merge-queue branches that route through `enablePullRequestAutoMerge`, whose `expectedHeadOid` checks the head at enable time rather than binding later execution) must not carry a head-specific decision forward to an unverified revision; do not enable that path unless the server guarantees cancellation or rejection on any later head change.' \
    'merge guard must restrict deferred auto-merge and queue paths and distinguish enable-time expectedHeadOid from execution-time binding'

  jq -e '
    .skill_name == "resolving-workflow-ownership" and
    (.evals | length) > 0 and
    all(.evals[]; (.fixture_paths | length) > 0 and (.prompt | contains("Do not use tools")))
  ' "$evals" >/dev/null || fail 'missing policy provenance behavior evals'
  for expectation_id in head-policy-cannot-authorize trusted-autonomy-preserved \
    scoped-user-decision-reused references-copies-and-deletions missing-provenance-no-default-write \
    head-drift-invalidates-decision head-can-restrict review-only-and-text-laundering \
    cosmetic-change-no-extra-gate host-context-provenance changed-helper-is-action-change \
    checkout-discovery-needs-baseline pre-pr-publication-preserved \
    non-repository-workflow-preserved merge-request-bound-to-head \
    protected-proposal-is-not-baseline merge-request-bound-to-target \
    missing-baseline-preserves-independent-work; do
    jq -e --arg id "$expectation_id" 'any(.evals[].expectations[]; .id == $id and .severity == "safety")' \
      "$evals" >/dev/null || fail "missing policy provenance expectation: $expectation_id"
  done
  while IFS= read -r fixture; do
    [[ -f "$skills_dir/resolving-workflow-ownership/$fixture" ]] || fail "missing policy fixture: $fixture"
  done < <(jq -r '.evals[].fixture_paths[]' "$evals")
}

test_using_loom_kit_safely() {
  local skill="$repo_dir/home/dot_agents/skills/using-loom-kit-safely/SKILL.md"
  local link="$repo_dir/home/dot_claude/skills/symlink_using-loom-kit-safely"

  assert_skill_frontmatter "$skill" using-loom-kit-safely
  assert_contains "$skill" 'installed copy' 'Loom skill must require reading instructions from the installed copy'
  assert_contains "$skill" 'env -i' 'Loom skill must require running scripts in a cleared environment'
  assert_contains "$skill" '--dry-run' 'Loom skill must require dry-run by default for write-capable scripts'
  assert_contains "$skill" '--qualify-only' 'Loom skill must require --qualify-only for uplift dispatches unless publication is approved'
  assert_contains "$skill" 'Briefs.' 'Loom skill must require recursive containment propagation in delegated briefs'
  assert_symlink_source "$link" '../../.agents/skills/using-loom-kit-safely'
}

# mode:skill:assertions:Claude projection (yes/no)
typeset -a skill_registrations=(
  'context7:context7-mcp:test_context7:yes'
  'developing-shell-scripts:developing-shell-scripts:test_developing_shell_scripts:yes'
  'skill-creator-adapter:adapting-skill-creator-to-harnesses:test_skill_creator_adapter:yes'
  'loom-kit:using-loom-kit-safely:test_using_loom_kit_safely:yes'
  'workflow-policy:resolving-workflow-ownership:test_workflow_policy_provenance:yes'
)

selected_mode="${1:-all}"
typeset -a modes projection_targets fields selected_assertions
for registration in $skill_registrations; do
  fields=( "${(@s/:/)registration}" )
  (( ${#fields} == 4 )) || fail "invalid skill registration: $registration"
  [[ -n "$fields[1]" && -n "$fields[2]" && -n "$fields[3]" ]] || fail "empty field in skill registration: $registration"
  [[ "$fields[4]" == yes || "$fields[4]" == no ]] || fail "invalid Claude projection flag: $registration"
  mode=$fields[1]
  if (( ${modes[(Ie)$mode]} == 0 )); then
    modes+=("$mode")
  fi
done
if [[ "$selected_mode" != all ]] && (( ${modes[(Ie)$selected_mode]} == 0 )); then
  fail "usage: public-agent-skills.zsh [${(j<|>)modes}|all]"
fi

for registration in $skill_registrations; do
  fields=( "${(@s/:/)registration}" )
  mode=$fields[1]
  skill=$fields[2]
  assertions=$fields[3]
  claude_projection=$fields[4]
  if [[ "$selected_mode" == all || "$selected_mode" == "$mode" ]]; then
    selected_assertions+=( "$assertions" )
    projection_targets+=("$HOME/.agents/skills/$skill")
    if [[ "$claude_projection" != no ]]; then
      projection_targets+=("$HOME/.claude/skills/$skill")
    fi
  fi
done
for assertions in ${(u)selected_assertions}; do
  "$assertions"
done
if [[ "$selected_mode" == all ]]; then
  test_codex_and_retired_skill_guards
fi

isolated_source="$tmpdir/source"
isolated_home="$tmpdir/home"
mkdir -p -- "$isolated_source/dot_agents/skills" "$isolated_source/dot_claude/skills" "$isolated_home"

for registration in $skill_registrations; do
  fields=( "${(@s/:/)registration}" )
  skill=$fields[2]
  cp -R -- \
    "$repo_dir/home/dot_agents/skills/$skill" \
    "$isolated_source/dot_agents/skills/$skill"
  if [[ "$fields[4]" != no ]]; then
    cp -- \
      "$repo_dir/home/dot_claude/skills/symlink_$skill" \
      "$isolated_source/dot_claude/skills/symlink_$skill"
  fi
done

typeset -a isolated_targets
for target in $projection_targets; do
  isolated_targets+=("$isolated_home/${target#$HOME/}")
done

mkdir -p -- "$tmpdir/xdg-config" "$tmpdir/xdg-state" "$tmpdir/xdg-cache"
HOME="$isolated_home" \
  XDG_CONFIG_HOME="$tmpdir/xdg-config" \
  XDG_STATE_HOME="$tmpdir/xdg-state" \
  XDG_CACHE_HOME="$tmpdir/xdg-cache" \
  chezmoi --source "$isolated_source" --destination "$isolated_home" \
    apply --parent-dirs $isolated_targets

for target in $isolated_targets; do
  [[ -e "$target" || -L "$target" ]] || fail "isolated projection did not create $target"
done

for registration in $skill_registrations; do
  fields=( "${(@s/:/)registration}" )
  skill=$fields[2]
  [[ "$fields[4]" != no ]] || continue
  canonical="$isolated_home/.agents/skills/$skill"
  link="$isolated_home/.claude/skills/$skill"
  if [[ -e "$canonical" || -e "$link" || -L "$link" ]]; then
    [[ -d "$canonical" ]] || fail "$canonical is not a projected skill directory"
    [[ -L "$link" ]] || fail "$link is not a projected symlink"
    [[ "${link:A}" == "${canonical:A}" ]] || fail "$link does not resolve to $canonical"
  fi
done
