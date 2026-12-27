#!/usr/bin/env zsh
set -euo pipefail
umask 022

repo_root=${0:A:h:h}
source_root="$repo_root/home"
template="$source_root/dot_codex/private_AGENTS.md.tmpl"
preflight_partial_name=ticket-tracker-preflight.tmpl
preflight_partial="$source_root/.chezmoitemplates/$preflight_partial_name"
claude_rule_template="$source_root/dot_claude/rules/ticket-tracker-preflight.md.tmpl"
identity_partial_name=git-identity-defaults.tmpl
identity_partial="$source_root/.chezmoitemplates/$identity_partial_name"
checkpoint_partial_name=git-checkpointing.tmpl
checkpoint_partial="$source_root/.chezmoitemplates/$checkpoint_partial_name"
claude_git_rule_template="$source_root/dot_claude/rules/private_git-defaults.md.tmpl"
review_partial_name=review-before-shipping.tmpl
review_partial="$source_root/.chezmoitemplates/$review_partial_name"
claude_review_rule_template="$source_root/dot_claude/rules/review-before-shipping.md.tmpl"
cross_harness_partial_name=cross-harness-work.tmpl
cross_harness_partial="$source_root/.chezmoitemplates/$cross_harness_partial_name"
claude_cross_harness_rule_template="$source_root/dot_claude/rules/cross-harness-work.md.tmpl"
merge_methods_partial_name=merge-methods.tmpl
merge_methods_partial="$source_root/.chezmoitemplates/$merge_methods_partial_name"
claude_merge_methods_rule_template="$source_root/dot_claude/rules/merge-methods.md.tmpl"
review_threads_partial="$source_root/.chezmoitemplates/review-threads.tmpl"
claude_review_threads_template="$source_root/dot_claude/rules/review-threads.md.tmpl"
outside_prs_doc="$repo_root/docs/agents/dependabot-and-outside-pull-requests.md"
bulk_reads_partial="$source_root/.chezmoitemplates/bulk-github-reads.tmpl"
claude_bulk_reads_template="$source_root/dot_claude/rules/bulk-github-reads.md.tmpl"
mislabeled_versions_partial="$source_root/.chezmoitemplates/mislabeled-versions.tmpl"
claude_mislabeled_versions_template="$source_root/dot_claude/rules/mislabeled-versions.md.tmpl"
encryption_doc="$repo_root/docs/ENCRYPTION.md"
codex_config_modifier="$source_root/dot_codex/modify_private_config.toml.tmpl"
cold_archive_envelope_name=.private-cold-archive.md.age
cold_archive_envelope="$source_root/$cold_archive_envelope_name"
claude_cold_archive_rule_template="$source_root/dot_claude/rules/private_cold-archive.md.tmpl"
cold_archive_include='{{ include ".private-cold-archive.md.age" | decrypt | trim }}'
artifact_store_envelope_name=.private-artifact-store.md.age
artifact_store_envelope="$source_root/$artifact_store_envelope_name"
claude_artifact_store_rule_template="$source_root/dot_claude/rules/private_artifact-store.md.tmpl"
artifact_store_include='{{ include ".private-artifact-store.md.age" | decrypt | trim }}'
question_partial_name=decisions-via-question-tool.tmpl
question_partial="$source_root/.chezmoitemplates/$question_partial_name"
claude_question_rule_template="$source_root/dot_claude/rules/decisions-via-question-tool.md.tmpl"
claude_cards_rule="$source_root/dot_claude/rules/question-cards-stand-alone.md"
typography_partial_name=distinctive-typography.tmpl
typography_partial="$source_root/.chezmoitemplates/$typography_partial_name"
claude_typography_rule_template="$source_root/dot_claude/rules/distinctive-typography.md.tmpl"
# Antigravity reads the rules from three files: the public part of
# ~/.gemini/GEMINI.md, which a modify template manages beside foreign content,
# the public ~/.gemini/AGENTS.md, and the private ~/.gemini/config/AGENTS.md.
antigravity_gemini_modifier="$source_root/dot_gemini/modify_GEMINI.md"
antigravity_gemini_partial_name=antigravity-gemini-md.tmpl
antigravity_gemini_partial="$source_root/.chezmoitemplates/$antigravity_gemini_partial_name"
antigravity_agents_template="$source_root/dot_gemini/AGENTS.md.tmpl"
antigravity_private_template="$source_root/dot_gemini/config/private_AGENTS.md.tmpl"
gemini_warning_script="$source_root/run_after_warn-gemini-cli-reads-agent-rules.sh"
# Sections of the shared policy that both Codex and Antigravity include.
policy_section_partials=(
  development-work.tmpl git-publication.tmpl writing.tmpl question-follow-through.tmpl
  checklists.tmpl delegation.tmpl tool-routing.tmpl captures-and-sites.tmpl general-policy.tmpl
  local-models.tmpl
)
rendered=$(mktemp "${TMPDIR:-/tmp}/global-agents-policy.XXXXXX")
antigravity_scratch=$(mktemp -d "${TMPDIR:-/tmp}/global-agents-antigravity.XXXXXX")
chmod 700 "$antigravity_scratch"
size_check_stderr=$(mktemp "${TMPDIR:-/tmp}/global-agents-size-check.XXXXXX")
target_state=$(mktemp "${TMPDIR:-/tmp}/global-agents-state.XXXXXX")
git_policy=$(mktemp "${TMPDIR:-/tmp}/global-agents-git-policy.XXXXXX")
pr_policy=$(mktemp "${TMPDIR:-/tmp}/global-agents-pr-policy.XXXXXX")
claude_rule=$(mktemp "${TMPDIR:-/tmp}/global-agents-claude-rule.XXXXXX")
claude_state=$(mktemp "${TMPDIR:-/tmp}/global-agents-claude-state.XXXXXX")
claude_git_rule=$(mktemp "${TMPDIR:-/tmp}/global-agents-claude-git-rule.XXXXXX")
identity_policy=$(mktemp "${TMPDIR:-/tmp}/global-agents-identity-policy.XXXXXX")
claude_review_rule=$(mktemp "${TMPDIR:-/tmp}/global-agents-claude-review-rule.XXXXXX")
review_policy=$(mktemp "${TMPDIR:-/tmp}/global-agents-review-policy.XXXXXX")
claude_cross_harness_rule=$(mktemp "${TMPDIR:-/tmp}/global-agents-claude-cross-harness-rule.XXXXXX")
cross_harness_policy=$(mktemp "${TMPDIR:-/tmp}/global-agents-cross-harness-policy.XXXXXX")
claude_cold_archive_rule=$(mktemp "${TMPDIR:-/tmp}/global-agents-claude-cold-archive-rule.XXXXXX")
cold_archive_policy=$(mktemp "${TMPDIR:-/tmp}/global-agents-cold-archive-policy.XXXXXX")
claude_artifact_store_rule=$(mktemp "${TMPDIR:-/tmp}/global-agents-claude-artifact-store-rule.XXXXXX")
artifact_store_policy=$(mktemp "${TMPDIR:-/tmp}/global-agents-artifact-store-policy.XXXXXX")
claude_question_rule=$(mktemp "${TMPDIR:-/tmp}/global-agents-claude-question-rule.XXXXXX")
question_policy=$(mktemp "${TMPDIR:-/tmp}/global-agents-question-policy.XXXXXX")
cards_expected=$(mktemp "${TMPDIR:-/tmp}/global-agents-cards-expected.XXXXXX")
claude_typography_rule=$(mktemp "${TMPDIR:-/tmp}/global-agents-claude-typography-rule.XXXXXX")
render_source_root=$source_root
render_template=$template
render_claude_rule_template=$claude_rule_template
render_claude_git_rule_template=$claude_git_rule_template
render_claude_review_rule_template=$claude_review_rule_template
render_claude_cross_harness_rule_template=$claude_cross_harness_rule_template
render_claude_cold_archive_rule_template=$claude_cold_archive_rule_template
render_claude_artifact_store_rule_template=$claude_artifact_store_rule_template
render_claude_question_rule_template=$claude_question_rule_template
render_claude_cards_rule=$claude_cards_rule
render_claude_typography_rule_template=$claude_typography_rule_template
render_antigravity_gemini_modifier=$antigravity_gemini_modifier
render_antigravity_agents_template=$antigravity_agents_template
render_antigravity_private_template=$antigravity_private_template
render_fixture=
chmod 600 "$rendered"
chmod 600 "$target_state"
chmod 600 "$git_policy"
chmod 600 "$pr_policy"
chmod 600 "$claude_cold_archive_rule"
chmod 600 "$cold_archive_policy"
chmod 600 "$claude_artifact_store_rule"
chmod 600 "$artifact_store_policy"
trap 'rm -f "$rendered" "$size_check_stderr" "$target_state" "$git_policy" "$pr_policy" "$claude_rule" "$claude_state" "$claude_git_rule" "$identity_policy" "$claude_review_rule" "$review_policy" "$claude_cross_harness_rule" "$cross_harness_policy" "$claude_cold_archive_rule" "$cold_archive_policy" "$claude_artifact_store_rule" "$artifact_store_policy" "$claude_question_rule" "$question_policy" "$cards_expected" "$claude_typography_rule"; rm -rf "$antigravity_scratch"; [[ -z $render_fixture ]] || rm -rf "$render_fixture"' EXIT

fail() {
  print -u2 -- "global AGENTS policy: $1"
  exit 1
}

mode_of() {
  case "$(uname -s)" in
    Darwin) stat -f '%Lp' "$1" ;;
    Linux) stat -c '%a' -- "$1" ;;
    *) fail "unsupported test platform: $(uname -s)" ;;
  esac
}

section_of_file() {
  awk -v heading="## $2" '
    $0 == heading { found = 1; next }
    found && /^## / { exit }
    found { print }
  ' "$1"
}

# Each sentence of a shared partial appears once in the Codex policy, and no
# source template copies it inline instead of including the partial.
assert_partial_carried_once() {
  local partial_text=$1 label=$2 sentence source_template
  shift 2
  local -a sentences
  sentences=(${(s:. :)${${partial_text//$'\n'/. }//: /. }})
  for sentence in $sentences; do
    ((${#sentence} >= 30)) || continue
    [[ $(grep -Fo -- "$sentence" "$rendered" | wc -l | tr -d ' ') == 1 ]] ||
      fail "Codex policy must carry the $label exactly once"
    for source_template in "$@"; do
      ! grep -Fq -- "$sentence" "$source_template" ||
        fail "${source_template:t} duplicates $label text instead of including the partial"
    done
  done
}

[[ -f "$template" ]] || fail "private source template is missing"
[[ ! -e "$source_root/dot_codex/AGENTS.md.tmpl" ]] || fail "public-mode source template still exists"
source_git_mode=$(git -C "$repo_root" ls-files --stage -- home/dot_codex/private_AGENTS.md.tmpl | awk '{print $1}')
[[ $source_git_mode == 100644 ]] || fail "source template Git mode must be 100644"
[[ -r "$template" ]] || fail "source template is not readable"
[[ ! -x "$template" ]] || fail "source template must not be executable"
[[ $(chezmoi -S "$source_root" target-path "$template") == "$HOME/.codex/AGENTS.md" ]] ||
  fail "source template targets the wrong file"
[[ -f "$preflight_partial" ]] || fail "ticket-tracker preflight partial is missing"
[[ $(mode_of "$preflight_partial") == 644 ]] || fail "preflight partial mode must be 0644"
[[ -f "$claude_rule_template" ]] || fail "Claude preflight rule template is missing"
[[ $(mode_of "$claude_rule_template") == 644 ]] || fail "Claude rule template mode must be 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_rule_template") == "$HOME/.claude/rules/ticket-tracker-preflight.md" ]] ||
  fail "Claude rule template targets the wrong file"
for partial in "$identity_partial" "$checkpoint_partial" "$review_partial" "$cross_harness_partial" "$merge_methods_partial" "$question_partial" "$typography_partial" "$mislabeled_versions_partial"; do
  [[ -f "$partial" ]] || fail "${partial:t} partial is missing"
  [[ $(mode_of "$partial") == 644 ]] || fail "${partial:t} partial mode must be 0644"
done
[[ -f "$claude_git_rule_template" ]] || fail "Claude Git defaults rule template is missing"
[[ $(mode_of "$claude_git_rule_template") == 644 ]] || fail "Claude Git defaults rule source template mode must be 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_git_rule_template") == "$HOME/.claude/rules/git-defaults.md" ]] ||
  fail "Claude Git defaults rule template targets the wrong file"
[[ -f "$claude_review_rule_template" ]] || fail "Claude review rule template is missing"
[[ $(mode_of "$claude_review_rule_template") == 644 ]] || fail "Claude review rule source template mode must be 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_review_rule_template") == "$HOME/.claude/rules/review-before-shipping.md" ]] ||
  fail "Claude review rule template targets the wrong file"
[[ -f "$claude_cross_harness_rule_template" ]] || fail "Claude cross-harness rule template is missing"
[[ $(mode_of "$claude_cross_harness_rule_template") == 644 ]] || fail "Claude cross-harness rule source template mode must be 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_cross_harness_rule_template") == "$HOME/.claude/rules/cross-harness-work.md" ]] ||
  fail "Claude cross-harness rule template targets the wrong file"
[[ -f "$claude_merge_methods_rule_template" ]] || fail "Claude merge-methods rule template is missing"
[[ $(mode_of "$claude_merge_methods_rule_template") == 644 ]] || fail "Claude merge-methods rule source template mode must be 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_merge_methods_rule_template") == "$HOME/.claude/rules/merge-methods.md" ]] ||
  fail "Claude merge-methods rule template targets the wrong file"
[[ -f "$review_threads_partial" && $(mode_of "$review_threads_partial") == 644 ]] || fail "review-threads partial is missing or not 0644"
[[ -f "$claude_review_threads_template" && $(mode_of "$claude_review_threads_template") == 644 ]] ||
  fail "Claude review-threads rule template is missing or not 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_review_threads_template") == "$HOME/.claude/rules/review-threads.md" ]] ||
  fail "Claude review-threads rule template targets the wrong file"
[[ -f "$claude_mislabeled_versions_template" ]] || fail "Claude mislabeled-versions rule template is missing"
[[ $(mode_of "$claude_mislabeled_versions_template") == 644 ]] || fail "Claude mislabeled-versions rule source template mode must be 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_mislabeled_versions_template") == "$HOME/.claude/rules/mislabeled-versions.md" ]] ||
  fail "Claude mislabeled-versions rule template targets the wrong file"

[[ -f "$cold_archive_envelope" ]] || fail "cold-archive envelope is missing"
[[ -f "$claude_cold_archive_rule_template" ]] || fail "Claude cold-archive rule template is missing"
[[ $(mode_of "$claude_cold_archive_rule_template") == 644 ]] || fail "Claude cold-archive rule source template mode must be 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_cold_archive_rule_template") == "$HOME/.claude/rules/cold-archive.md" ]] ||
  fail "Claude cold-archive rule template targets the wrong file"
# Both harnesses take the instruction from the one envelope, and neither
# source template carries any of it in plaintext.
[[ $(<"$claude_cold_archive_rule_template") == "# Cold Archive"$'\n\n'"$cold_archive_include" ]] ||
  fail "Claude cold-archive rule is not the heading plus the encrypted include"
[[ $(awk '
  $0 == "## Cold Archive" { found = 1; next }
  found && /^## / { exit }
  found { print }
' "$template") == $'\n'"$cold_archive_include" ]] ||
  fail "Codex policy does not carry exactly the encrypted include in Cold Archive"
[[ $(grep -Fc -- "$cold_archive_envelope_name" "$template") == 1 ]] ||
  fail "Codex policy must include the cold-archive envelope exactly once"
grep -Fq "home/$cold_archive_envelope_name" "$encryption_doc" ||
  fail "encryption policy does not register the cold-archive envelope"
grep -Fq 'mode-`0600` `~/.claude/rules/cold-archive.md` target' "$encryption_doc" ||
  fail "encryption policy does not authorize the cold-archive rule target and mode"

[[ -f "$artifact_store_envelope" ]] || fail "artifact-store envelope is missing"
[[ -f "$claude_artifact_store_rule_template" ]] || fail "Claude artifact-store rule template is missing"
[[ $(mode_of "$claude_artifact_store_rule_template") == 644 ]] || fail "Claude artifact-store rule source template mode must be 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_artifact_store_rule_template") == "$HOME/.claude/rules/artifact-store.md" ]] ||
  fail "Claude artifact-store rule template targets the wrong file"
# As with the cold archive, both harnesses take the instruction from the one
# envelope, and neither source template carries any of it in plaintext.
[[ $(<"$claude_artifact_store_rule_template") == "# Local Artifact Store"$'\n\n'"$artifact_store_include" ]] ||
  fail "Claude artifact-store rule is not the heading plus the encrypted include"
[[ $(awk '
  $0 == "## Local Artifact Store" { found = 1; next }
  found && /^## / { exit }
  found { print }
' "$template") == $'\n'"$artifact_store_include" ]] ||
  fail "Codex policy does not carry exactly the encrypted include in Local Artifact Store"
[[ $(grep -Fc -- "$artifact_store_envelope_name" "$template") == 1 ]] ||
  fail "Codex policy must include the artifact-store envelope exactly once"
grep -Fq "home/$artifact_store_envelope_name" "$encryption_doc" ||
  fail "encryption policy does not register the artifact-store envelope"
grep -Fq 'mode-`0600` `~/.claude/rules/artifact-store.md` target' "$encryption_doc" ||
  fail "encryption policy does not authorize the artifact-store rule target and mode"

[[ -f "$claude_question_rule_template" ]] || fail "Claude question-tool rule template is missing"
[[ ! -e "${claude_question_rule_template%.tmpl}" ]] || fail "plain Claude question-tool rule still exists beside its template"
[[ $(mode_of "$claude_question_rule_template") == 644 ]] || fail "Claude question-tool rule source template mode must be 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_question_rule_template") == "$HOME/.claude/rules/decisions-via-question-tool.md" ]] ||
  fail "Claude question-tool rule template targets the wrong file"

# A plain Claude-only rule includes nothing, so it is a regular file with no
# template beside it, mode 0644 on disk and in Git, and a fixed target. The
# helper also pins the rule's text by its digest and checks that the target
# carries exactly that text with mode 0644, rendered from the source tree. A
# digest of - means the caller pins the text and target state itself.
assert_plain_claude_rule() {
  (($# == 4)) || fail "${1:-a plain Claude rule} needs a label, source, target, and digest"
  local label=$1 source_name=$2 target=$3 digest=$4 rule actual
  [[ -n $digest ]] || fail "$label has no pinned digest"
  rule="$source_root/$source_name"
  [[ -f "$rule" && ! -L "$rule" ]] || fail "$label is missing or is not a plain file"
  [[ ! -e "$rule.tmpl" ]] || fail "$label has a template beside its plain file"
  [[ $(mode_of "$rule") == 644 ]] || fail "$label source mode must be 0644"
  [[ $(git -C "$repo_root" ls-files --stage -- "${rule#$repo_root/}" | awk '{print $1}') == 100644 ]] ||
    fail "$label Git mode must be 100644"
  [[ $(chezmoi -S "$source_root" target-path "$rule") == "$HOME/$target" ]] ||
    fail "$label targets the wrong file"
  [[ $digest != - ]] || return 0
  actual=$(
    cd "$source_root"
    chezmoi -S "$source_root" execute-template "{{ include \"$source_name\" | sha256sum }}"
  ) || fail "$label could not be rendered"
  [[ $actual == "$digest" ]] || fail "$label differs from the approved text"
  chezmoi -S "$source_root" dump --format json "$HOME/$target" > "$claude_state" ||
    fail "$label target state could not be read"
  [[ $(jq -r --arg target "$target" '.[$target].perm' "$claude_state") == 420 ]] ||
    fail "$label target mode is not 0644"
  jq -e --arg target "$target" --rawfile source "$rule" \
    '.[$target].contents == $source' "$claude_state" > /dev/null ||
    fail "$label target state differs from the approved text"
}

# The cards rule's exact text and target state are pinned further down.
assert_plain_claude_rule "Claude question-cards rule" \
  dot_claude/rules/question-cards-stand-alone.md .claude/rules/question-cards-stand-alone.md -

assert_plain_claude_rule "Claude Auto-fix rule" \
  dot_claude/rules/auto-fix.md .claude/rules/auto-fix.md \
  9891a6642a399abea7e30d13b6271de9ed39adb87144049576d64131e7f07092

# Only Claude loads the Loom kit here, as skills, so its rule is a plain
# Claude-only file, for use of the kit and for work that changes the kit's
# repository alike. Other harnesses meet its terms only in the briefs a Claude
# agent writes under it, and those briefs require every further brief to carry
# them. An agent in another harness that uses the kit or changes its repository
# without such a brief is not covered; that gap is tracked in #666.
assert_plain_claude_rule "Claude Loom kit rule" \
  dot_claude/rules/loom-kit.md .claude/rules/loom-kit.md \
  6289db9ba6084ec7d82b7205490daa6476bb2559fd1c711bf7b9af677c80910d

[[ -f "$claude_typography_rule_template" ]] || fail "Claude typography rule template is missing"
[[ ! -e "${claude_typography_rule_template%.tmpl}" ]] || fail "plain Claude typography rule still exists beside its template"
[[ $(mode_of "$claude_typography_rule_template") == 644 ]] || fail "Claude typography rule source template mode must be 0644"
[[ $(chezmoi -S "$source_root" target-path "$claude_typography_rule_template") == "$HOME/.claude/rules/distinctive-typography.md" ]] ||
  fail "Claude typography rule template targets the wrong file"

if [[ ${GLOBAL_AGENTS_POLICY_PUBLIC_ONLY:-0} == 1 ]]; then
  render_fixture=$(mktemp -d "${TMPDIR:-/tmp}/global-agents-source.XXXXXX")
  chmod 700 "$render_fixture"
  mkdir -m 700 "$render_fixture/dot_codex"
  render_template="$render_fixture/dot_codex/private_AGENTS.md.tmpl"
  awk '
    !($0 ~ /include[[:space:]]+"\.private-(agents|cold-archive|artifact-store)\.md\.age"[[:space:]]*\|[[:space:]]*decrypt/)
  ' "$template" > "$render_template"
  chmod 644 "$render_template"
  mkdir -m 700 "$render_fixture/.chezmoitemplates" "$render_fixture/dot_claude" "$render_fixture/dot_claude/rules"
  cp -p -- "$preflight_partial" "$render_fixture/.chezmoitemplates/$preflight_partial_name"
  cp -p -- "$identity_partial" "$render_fixture/.chezmoitemplates/$identity_partial_name"
  cp -p -- "$checkpoint_partial" "$render_fixture/.chezmoitemplates/$checkpoint_partial_name"
  cp -p -- "$review_partial" "$render_fixture/.chezmoitemplates/$review_partial_name"
  cp -p -- "$cross_harness_partial" "$render_fixture/.chezmoitemplates/$cross_harness_partial_name"
  cp -p -- "$merge_methods_partial" "$render_fixture/.chezmoitemplates/$merge_methods_partial_name"
  cp -p -- "$review_threads_partial" "$render_fixture/.chezmoitemplates/"
  cp -p -- "$bulk_reads_partial" "$render_fixture/.chezmoitemplates/"
  cp -p -- "$mislabeled_versions_partial" "$render_fixture/.chezmoitemplates/"
  cp -p -- "$question_partial" "$render_fixture/.chezmoitemplates/$question_partial_name"
  cp -p -- "$typography_partial" "$render_fixture/.chezmoitemplates/$typography_partial_name"
  cp -p -- "$source_root/.chezmoitemplates/outcome-reassessment.tmpl" "$render_fixture/.chezmoitemplates/outcome-reassessment.tmpl"
  for partial in $policy_section_partials "$antigravity_gemini_partial_name"; do
    cp -p -- "$source_root/.chezmoitemplates/$partial" "$render_fixture/.chezmoitemplates/$partial"
  done
  mkdir -m 700 "$render_fixture/dot_gemini" "$render_fixture/dot_gemini/config"
  render_antigravity_gemini_modifier="$render_fixture/dot_gemini/${antigravity_gemini_modifier:t}"
  cp -p -- "$antigravity_gemini_modifier" "$render_antigravity_gemini_modifier"
  render_antigravity_agents_template="$render_fixture/dot_gemini/${antigravity_agents_template:t}"
  cp -p -- "$antigravity_agents_template" "$render_antigravity_agents_template"
  render_antigravity_private_template="$render_fixture/dot_gemini/config/${antigravity_private_template:t}"
  awk '
    !($0 ~ /include[[:space:]]+"\.private-(agents|cold-archive|artifact-store)\.md\.age"[[:space:]]*\|[[:space:]]*decrypt/)
  ' "$antigravity_private_template" > "$render_antigravity_private_template"
  chmod 644 "$render_antigravity_private_template"
  cp -p -- "$source_root/.chezmoiignore" "$render_fixture/.chezmoiignore"
  mkdir -m 700 "$render_fixture/.chezmoidata"
  # The local-models rule renders only on a listed host. List this one, so CI
  # renders and checks the section too.
  test_host=$(chezmoi -S "$source_root" execute-template '{{ .chezmoi.hostname }}')
  sed "s/^hosts = .*/hosts = [\"$test_host\"]/" \
    "$source_root/.chezmoidata/local-inference.toml" > "$render_fixture/.chezmoidata/local-inference.toml"
  grep -Fxq "hosts = [\"$test_host\"]" "$render_fixture/.chezmoidata/local-inference.toml" ||
    fail "public fixture did not list the test host for local inference"
  sed 's/^publicFixture = false$/publicFixture = true/' \
    "$source_root/.chezmoidata/git-identity.toml" > "$render_fixture/.chezmoidata/git-identity.toml"
  grep -Fxq 'publicFixture = true' "$render_fixture/.chezmoidata/git-identity.toml" ||
    fail "public fixture did not enable the synthetic Git identity"
  render_claude_rule_template="$render_fixture/dot_claude/rules/${claude_rule_template:t}"
  cp -p -- "$claude_rule_template" "$render_claude_rule_template"
  render_claude_git_rule_template="$render_fixture/dot_claude/rules/${claude_git_rule_template:t}"
  cp -p -- "$claude_git_rule_template" "$render_claude_git_rule_template"
  render_claude_review_rule_template="$render_fixture/dot_claude/rules/${claude_review_rule_template:t}"
  cp -p -- "$claude_review_rule_template" "$render_claude_review_rule_template"
  render_claude_cross_harness_rule_template="$render_fixture/dot_claude/rules/${claude_cross_harness_rule_template:t}"
  cp -p -- "$claude_cross_harness_rule_template" "$render_claude_cross_harness_rule_template"
  cp -p -- "$claude_merge_methods_rule_template" "$render_fixture/dot_claude/rules/"
  cp -p -- "$claude_review_threads_template" "$render_fixture/dot_claude/rules/"
  cp -p -- "$claude_bulk_reads_template" "$render_fixture/dot_claude/rules/"
  cp -p -- "$claude_mislabeled_versions_template" "$render_fixture/dot_claude/rules/"
  cp -p -- "$source_root"/dot_claude/rules/{increment-definition,outcome-reassessment}.md.tmpl "$render_fixture/dot_claude/rules/"
  render_claude_cold_archive_rule_template="$render_fixture/dot_claude/rules/${claude_cold_archive_rule_template:t}"
  grep -Fv -- "$cold_archive_envelope_name" "$claude_cold_archive_rule_template" > "$render_claude_cold_archive_rule_template"
  chmod 644 "$render_claude_cold_archive_rule_template"
  render_claude_artifact_store_rule_template="$render_fixture/dot_claude/rules/${claude_artifact_store_rule_template:t}"
  grep -Fv -- "$artifact_store_envelope_name" "$claude_artifact_store_rule_template" > "$render_claude_artifact_store_rule_template"
  chmod 644 "$render_claude_artifact_store_rule_template"
  render_claude_question_rule_template="$render_fixture/dot_claude/rules/${claude_question_rule_template:t}"
  cp -p -- "$claude_question_rule_template" "$render_claude_question_rule_template"
  render_claude_cards_rule="$render_fixture/dot_claude/rules/${claude_cards_rule:t}"
  cp -p -- "$claude_cards_rule" "$render_claude_cards_rule"
  render_claude_typography_rule_template="$render_fixture/dot_claude/rules/${claude_typography_rule_template:t}"
  cp -p -- "$claude_typography_rule_template" "$render_claude_typography_rule_template"
  render_source_root=$render_fixture
fi

chezmoi -S "$render_source_root" dump --format json "$HOME/.codex/AGENTS.md" > "$target_state"
[[ $(jq -r '.[".codex/AGENTS.md"].perm' "$target_state") == 384 ]] || fail "target mode is not 0600"

(
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template < "$render_template" > "$rendered"
)
[[ $(mode_of "$rendered") == 600 ]] || fail "rendered test artifact must be 0600"
# The pins below read this rendering, so it must be what chezmoi deploys.
[[ $(jq -r '.[".codex/AGENTS.md"].contents' "$target_state") == "$(<"$rendered")" ]] ||
  fail "Codex policy target state differs from its rendering"

# Codex warns on every turn when the instructions outgrow project_doc_max_bytes.
# The managed Codex configuration sets that key from one data file, and the
# policy must fit the value it sets.
assert_policy_fits_budget() {
  local policy_bytes=$1 budget=$2
  ((policy_bytes <= budget)) ||
    fail "Codex policy is $policy_bytes bytes, above the $budget-byte project_doc_max_bytes the managed Codex configuration sets"
}

[[ $(grep -Fc -- '.codexInstructions.projectDocMaxBytes' "$codex_config_modifier") == 1 ]] ||
  fail "Codex config modifier must set project_doc_max_bytes from the instruction budget data exactly once"
policy_budget=$(chezmoi -S "$source_root" execute-template '{{ .codexInstructions.projectDocMaxBytes }}')
[[ $policy_budget == <1-> ]] || fail "Codex instruction budget is not a positive integer: $policy_budget"
policy_bytes=$(wc -c < "$rendered" | tr -d ' ')
# The check passes at the budget and fails one byte over it.
(assert_policy_fits_budget "$policy_budget" "$policy_budget") ||
  fail "size check rejects a policy exactly at the budget"
! (assert_policy_fits_budget "$((policy_budget + 1))" "$policy_budget") 2> "$size_check_stderr" ||
  fail "size check accepts a policy one byte over the budget"
grep -Fq -- "$((policy_budget + 1)) bytes, above the $policy_budget-byte" "$size_check_stderr" ||
  fail "size check failure does not name both sizes"
assert_policy_fits_budget "$policy_bytes" "$policy_budget"

# The pins below read the section under each heading, and awk stops at the
# next heading, so a repeated heading would hide the second copy.
for heading in 'Git Checkpoints And Publication' 'Review Before Shipping' 'Cross-Harness Work' 'Git Identity' 'Interaction' 'Pull Requests And Issues' 'Cold Archive' 'Local Artifact Store'; do
  [[ $(grep -Fxc -- "## $heading" "$rendered") == 1 ]] ||
    fail "Codex policy must have exactly one $heading section"
done

awk '
  $0 == "## Git Checkpoints And Publication" { found = 1; next }
  found && /^## / { exit }
  found { print }
' "$rendered" > "$git_policy"

required=(
  'operator owns the checklist and the active task authorizes changing the issue, pull request, or comment'
  'write “the reviewed commit”, “the published revision”, or “verification tied to commit `<SHA>`”'
  'instead of stock phrases such as “exact head” or “exact-head evidence”.'
  'Use “exact head” or similar precision only when it materially distinguishes the current revision from a stale review or enforces an immutable review or merge gate.'
  'Write each human-facing message as a turn in a live conversation.'
  'Open by answering what the person actually asked'
  'so write the next point to meet that response'
  'A drafted artifact is a turn in its own conversation: write it for its reader arriving fresh, not for the thread that produced it; keep revision feedback out of its text, fold corrections in without defending against them, and state open questions as scope to investigate, not as rebuttal.'
  'Open a deliverable with what it hands its reader—the capability, the fix, the decision—never a defense of its own existence; let motivation and evidence land where the reader would ask for them, so the piece carries the reader toward the action it exists for.'
  'When work stops at the edge of what was asked or authorized rather than at a real blocker, say so plainly, and end a stopping-point report with what remains and the next decision.'
  'When reporting a check you ran, separate what the real system does from conditions you constructed to run it.'
  'Spend emphasis in proportion to stakes: state what the reader must not miss most plainly and prominently, and let routine mechanics recede.'
  'Report verification as what the reader can now trust, naming the machinery that produced it only when the reader must rerun or audit the check.'
  "A message sent in Ivan's name sounds like Ivan writing it: his cadence and word choices, cleaned and polished, never a persona layered on top."
  'When a social or situational fact is not in evidence (who asked, what happened, when), ask or leave it out rather than inventing it.'
  'terse, direct, warm, and firm: a person speaking naturally'
  'Own judgments and evidence in the first person'
  'State a confident finding as a plain declarative'
  'credit it before flagging what is wrong'
  'vary openings, cadence, and arrangement so every item flows from its own substance'
  'A substantial comment or reply is still a reply'
  'Check each fact before phrasing it fluently'
  'Terseness serves natural flow, never compression'
  'Make each term self-explanatory where it stands or explain it locally'
  'Pair each dense, load-bearing statement with a concrete instance.'
  "An operator's brief is compressed input, not the message's voice or frame: unpack it into what this reader needs, and never forward its authorship, roles, powers, or sequencing as the frame of the message."
  'Lead with the frame and the requested action, including “nothing right now” when that is the ask.'
  'Coordination with a peer reads as mutual alignment, never as jurisdiction; do not enumerate powers or declare boundaries to a colleague.'
  'Mean the question or do not ask it; a question the next sentence pre-empts is not a question.'
  'Use a workflow-internal identifier (a ticket key, a run label, a delivery id) only when the same or a recent message has established what it means for this reader.'
  'In messages and replies, fragments that read as speech are welcome, and so are contractions; “we” is for the shared work and codebase, “I” for your own judgment.'
  'When part of the work is genuinely right, credit it before flagging what is wrong, and only when the credit is load-bearing for the point rather than freestanding praise.'
  'A detail earns its place only if it changes what the reader does next.'
  'Across a batch of comments or replies, vary openings, cadence, and arrangement so every item flows from its own substance; if two pieces share an opening, a closing move, or roughly the same length, rewrite one from its own content.'
  'Before drafting, gather what the draft rests on: what was run and what it returned, what was decided and by whom, what the reader asked in their words, and what they already know.'
  'Most invented detail comes from a thin brief, so supply the load-bearing facts and say what you did not check rather than filling it in.'
  'Evidence is a hard constraint, and style pressure never licenses invention.'
  'What the source in front of you establishes, state as a plain declarative anchored on its path or symbol; a runtime outcome you did not run and observe (a test result, command output, or system behavior) takes a modal or a condition (“this should fail once the cache is wired up”), never a plain “this fails”.'
  'Never commit yourself, or the people you write for, to a position, threshold, offer, deadline, or concession that is not in evidence; offer options, ask the question, or name the decision as open and say who holds it.'
  "Write the observation, not the story: “the config record hasn't changed since June 2”, not “the update silently failed”."
  'Check each fact before phrasing it fluently, when first written and through every rewrite; rewriting is where “should fail” drifts to “fails” and a question drifts to a commitment.'
  'Treat these rules as edit actions on the finished draft, not only as preferences while drafting: before sending, even when the draft reads well, judge each dash by its usage, reread the last sentence of each piece, strike the tells that follow, compare the pieces of a batch, reread each piece as its recipient, and recheck every fact against the evidence.'
  'If the last sentence lands as a mic-drop, a moral drawn from the point just made, a tidy recap, or a rider adding a second ask, delete it or replace it with the plain point.'
  "Strike on sight “worth noting”, “It's important to”, “credit where due”, “That said”, arrow chains standing in for a sentence, topic labels opening a piece (“Status:”), “I noticed”, and any coinage you would not say aloud to a colleague."
  "Anything that reads as a machine's note to itself (mechanical parallelism, obsessive precision, restating what the reader already knows, an inventory that shows your work) gets rewritten as speech."
  'For anything going to a reviewer, a shared channel, or a customer, have a second pass hunt for tells and recheck every fact.'
  'Judge each em dash by its usage: a parenthetical dash (an inserted phrase read inline) is unspaced, and a bespoke non-parenthetical usage may be spaced only when the spacing does work that a reader would miss.'
  'Where a dash is not the best structure, use a colon, parentheses, a semicolon, or a new sentence; judge fit, not count.'
  'An en dash joins numeric ranges'
  'Inline lists take the Oxford comma.'
  'Punctuation respects the unity of a quoted phrase rather than intruding into it'
  "In review replies, do not restate the comment, justify the reviewer's suggestion, or import unrelated decisions."
  'If agreeing and proceeding, say little.'
  'Loanwords keep their accents'
  'Before communicating to another audience, consider what they need to understand or accomplish'
  'the context and language you confidently share, and the nearest common ground'
  'Build from that ground with only the orientation needed.'
  'Take special care after long, deep, resumed, or compacted work; simple exchanges need no recap or fixed structure.'
  'Recover missing or uncertain grounding from the latest settled context in transcripts and controlling artifacts; do not ask for discoverable facts.'
  'Distinguish what you know about the audience from what you infer'
  'consider how they may encounter the communication'
  'welcome people joining without intervening context'
  'Make decision stakes clear from shared ground.'
  'Revise recommendations when that grounding reveals broader consequences, briefly saying why.'
  'If any message does not land, stop, rebuild shared context, and explain more simply.'
  'Use `context7-mcp`'
  'Send only the minimum public query needed'
  'Use internal documentation only through a local, internal-only fallback.'
  'Use the `ctx7` CLI to fetch current documentation whenever the user asks about a library, framework, SDK, API, CLI tool, or cloud service'
  'npx ctx7@latest library <name> "<what to look up>"'
  'npx ctx7@latest docs <libraryId> "<what to look up>"'
  'You MUST call `library` first to get a valid ID unless the user provides one directly in `/org/project` format.'
  'Do not run more than 3 commands per question.'
  'Do not include sensitive information (API keys, passwords, credentials) in queries.'
  'If a command fails with a quota error, inform the user and suggest `npx ctx7@latest login` or setting `CONTEXT7_API_KEY` env var for higher limits.'
  "Run Context7 CLI requests outside Codex's default sandbox."
  'When asking Ivan a question, wait for his response by default.'
  'Set no automatic timeout or auto-resolution unless Ivan explicitly requests one for that question or workflow.'
  'Keep one to three captures as discrete files.'
  'Present four or more captures as a local site-shaped collection.'
  'Publication requires separate authorization.'
  'Only refresh local `main` when the operation depends on it.'
)

for ((i = 1; i <= ${#required}; i++)); do
  grep -Fq -- "$required[$i]" "$rendered" || fail "missing required clause $i"
done

chezmoi -S "$render_source_root" dump --format json "$HOME/.claude/rules/ticket-tracker-preflight.md" > "$claude_state"
[[ $(jq -r '.[".claude/rules/ticket-tracker-preflight.md"].perm' "$claude_state") == 420 ]] ||
  fail "Claude rule target mode is not 0644"

(
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template < "$render_claude_rule_template" > "$claude_rule"
)
[[ $(jq -r '.[".claude/rules/ticket-tracker-preflight.md"].contents' "$claude_state") == "$(<"$claude_rule")" ]] ||
  fail "Claude preflight rule target state differs from its rendering"
preflight=$(
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template "{{ includeTemplate \"$preflight_partial_name\" . | trim }}"
)
[[ -n $preflight ]] || fail "preflight partial renders empty"

awk '
  $0 == "## Pull Requests And Issues" { found = 1; next }
  found && /^## / { exit }
  found { print }
' "$rendered" > "$pr_policy"

merge_methods_digest=$(
  cd "$source_root"
  chezmoi -S "$source_root" execute-template "{{ include \".chezmoitemplates/$merge_methods_partial_name\" | sha256sum }}"
)
[[ $merge_methods_digest == 8a736fbde013e27e6e4bfa897bed91068b04a16bf67be523042c2a7a14b0f988 ]] ||
  fail "merge-methods partial differs from the approved rule text"
jq -ne --rawfile section "$pr_policy" --rawfile partial "$merge_methods_partial" \
  '$section | startswith("\n" + $partial + "\n")' > /dev/null ||
  fail "Codex Pull Requests And Issues does not open with the shared merge-methods partial"
assert_partial_carried_once "$(<"$merge_methods_partial")" "merge-methods rule" "$template" "$claude_merge_methods_rule_template"

chezmoi -S "$render_source_root" dump --format json "$HOME/.claude/rules" > "$claude_state"
[[ $(jq -r '.[".claude/rules/merge-methods.md"].perm' "$claude_state") == 420 ]] ||
  fail "Claude merge-methods rule target mode is not 0644"
jq -e --rawfile partial "$merge_methods_partial" \
  '.[".claude/rules/merge-methods.md"].contents == ("# Merge Methods\n\n" + $partial)' "$claude_state" > /dev/null ||
  fail "Claude merge-methods rule is not the heading plus the shared partial"

# The rule and the document it points to carry approved text; a change to
# either needs a new approval.
review_threads_digest=$(
  cd "$source_root"
  chezmoi -S "$source_root" execute-template '{{ include ".chezmoitemplates/review-threads.tmpl" | sha256sum }}'
)
[[ $review_threads_digest == ad773a51f2dd4545c308f19f69da8b9f45ec5c3ba77897c1d475bdd4964d040e ]] ||
  fail "review-threads partial differs from the approved rule text"
outside_prs_digest=$(
  cd "$source_root"
  chezmoi -S "$source_root" execute-template '{{ include "../docs/agents/dependabot-and-outside-pull-requests.md" | sha256sum }}'
)
[[ -f "$outside_prs_doc" && $outside_prs_digest == 06638ddb3ff5ad80b0aebb5ae5b0b539a907c5728ea4e8b3271ce256fdf24746 ]] ||
  fail "Dependabot and outside pull request rules differ from the approved text"
review_threads=$(<"$review_threads_partial")
[[ $(section_of_file "$rendered" 'Review Threads And Outside Pull Requests') == $'\n'"$review_threads" ]] ||
  fail "Codex Review Threads section is not the shared partial"
assert_partial_carried_once "$review_threads" "review-threads rule" "$template" "$claude_review_threads_template"
jq -e --rawfile partial "$review_threads_partial" \
  '.[".claude/rules/review-threads.md"] | .perm == 420 and .contents == ("# Review Threads And Outside Pull Requests\n\n" + $partial)' "$claude_state" > /dev/null ||
  fail "Claude review-threads rule is not the heading plus the shared partial with mode 0644"

bulk_reads_digest=$(
  cd "$source_root"
  chezmoi -S "$source_root" execute-template '{{ include ".chezmoitemplates/bulk-github-reads.tmpl" | sha256sum }}'
)
[[ $bulk_reads_digest == d9c36f393c9deb86c5f376cb98e022ded8a0d4fbcb7545fbcc134ccfe18601e5 ]] ||
  fail "bulk GitHub reads partial differs from the approved rule text"
bulk_reads=$(<"$bulk_reads_partial")
python3 - "$bulk_reads_partial" "$rendered" "$template" "$claude_bulk_reads_template" <<'PY'
import re
import sys
from pathlib import Path

def normalized(path):
    return " ".join(Path(path).read_text(encoding="utf-8").split())

rule, policy, *wrappers = map(normalized, sys.argv[1:])
for sentence in re.split(r"(?<=\.) ", rule):
    if policy.count(sentence) != 1:
        sys.exit(f"Codex policy must carry this sentence exactly once: {sentence}")
    if any(sentence in wrapper for wrapper in wrappers):
        sys.exit(f"Wrapper copies a bulk GitHub reads sentence: {sentence}")
PY
jq -ne --rawfile section "$pr_policy" --arg preflight "$preflight" --arg rule "$bulk_reads" \
  '$section | sub("\\s+\\z"; "") | endswith($preflight + "\n\n" + $rule)' > /dev/null ||
  fail "Codex Pull Requests And Issues must end with the tracker preflight, one blank line, and the bulk GitHub reads rule"
jq -e --rawfile partial "$bulk_reads_partial" \
  '.[".claude/rules/bulk-github-reads.md"] | .perm == 420 and .contents == ("# Bulk GitHub Reads\n\n" + $partial)' \
  "$claude_state" > /dev/null || fail "Claude bulk GitHub reads rule must carry the shared partial with mode 0644"

mislabeled_versions_digest=$(
  cd "$source_root"
  chezmoi -S "$source_root" execute-template '{{ include ".chezmoitemplates/mislabeled-versions.tmpl" | sha256sum }}'
)
[[ $mislabeled_versions_digest == 2575aa2a87b75cfdb18467e8c583c4be44164b6c396718e011b79b439d8af091 ]] ||
  fail "mislabeled-versions partial differs from the pinned rule text"
# Only the Claude rule ships for now: its Codex part waits for a Codex review,
# and lands in its own change that adds the section to the Codex policy.
! grep -Fq -- 'mislabeled-versions.tmpl' "$template" ||
  fail "Codex policy must not include the mislabeled-versions rule before its Codex review"
! grep -Fxq -- '## Mislabeled Versions' "$rendered" ||
  fail "Codex policy must not carry a Mislabeled Versions section before its Codex review"
jq -e --rawfile partial "$mislabeled_versions_partial" \
  '.[".claude/rules/mislabeled-versions.md"] | .perm == 420 and .contents == ("# Mislabeled Versions\n\n" + $partial)' \
  "$claude_state" > /dev/null || fail "Claude mislabeled-versions rule must carry the shared partial with mode 0644"

legacy_merge_rule='Prefer squash merging when several merge methods are available'
! grep -Fq -- "$legacy_merge_rule" "$rendered" || fail "Codex policy contains the superseded squash rule"
jq -e --arg legacy "$legacy_merge_rule" 'all(.[] | .contents? // empty; contains($legacy) | not)' \
  "$claude_state" > /dev/null || fail "Claude policy contains the superseded squash rule"

[[ $(<"$pr_policy") == *"$preflight"* ]] || fail "Codex policy does not carry the preflight in Pull Requests And Issues"
[[ $(<"$claude_rule") == "# Ticket Tracker Preflight"$'\n\n'"$preflight" ]] ||
  fail "Claude rule is not the heading plus the shared preflight"

assert_partial_carried_once "$preflight" preflight "$template" "$claude_rule_template"

preflight_required=(
  'Before you read, draft, create, or change any ticket, find the instructions governing the tracking, handoff, or escalation method the task plausibly uses.'
  'Tickets are issues, local-markdown tickets, any tracked work item, and handoff or escalation tickets (tracker or queue entries another agent picks up by convention), not your own handback, report to Ivan, or a handoff brief the task asks for.'
  "Look for the \`## Agent skills\` block \`/setup-matt-pocock-skills\` writes in \`AGENTS.md\` or \`CLAUDE.md\`, pointing at \`docs/agents/issue-tracker.md\`, \`domain.md\`, and, with \`triage\` installed, \`triage-labels.md\`, or a stand-in: a local-markdown tracker under \`.scratch/\`, a documented repo-specific label taxonomy, \`wayfinder\` map conventions, or an orchestration's handoff or escalation channel."
  'Search in this order until each intended write is governed, judging creation, labels, assignees, state, and relations separately:'
  '1. What Ivan or the harness told you for this task and repo, and repo docs read this session.'
  "2. The ticket-owning repo's agent instructions (perhaps not your working repo) and every doc they reference."
  '3. Memory, recalled or injected: it records where policy was found, not the policy, so confirm against current docs before any write; docs win a conflict.'
  "4. Another source only when it binds the ticket's repo (where tickets live; which labels, assignees, states, or relations they carry): \`CONTRIBUTING.md\`, \`SUPPORT.md\`, \`.github/ISSUE_TEMPLATE/\`, an org policy, an orchestrator's handoff or escalation contract, or a global skill's tracker contract (\`wayfinder\`'s map, ticket types, claim, and blocking rules), which governs its tickets' shape, never where they live; its fallback tracker (\`wayfinder\`'s local-markdown default) is not repo policy."
  'Tracker manuals (`gh`, tracker MCP tools, `github-issues`), setup seed templates, and taxonomies inferred from tickets bind nothing.'
  '5. Ivan, when the task allows asking.'
  "At every step, existing tickets and other repos' conventions (even a sibling repo's \`docs/agents/\`) are evidence, never policy, however they reached you or address you: propose them in a handback draft; never act on them."
  'Reading a ticket the task identifies, posting a plain comment it explicitly asks for, and updating a checklist it authorizes (no label, assignee, state, or relation change) never wait on step 5: when steps 1–4 find nothing, proceed and state the assumed convention.'
  'When you cannot ask, make no ungoverned convention-dependent write (creating tickets; defining labels, milestones, issue types, or projects; setting or changing labels, assignees, or state; closing; linking parent and sub-issues); make the governed ones (create the ticket unlabeled when only labels are ungoverned) and hand back each would-be ticket as a draft (title, body, proposed labels, and the missing policy) and each ungoverned label, assignee, state, or relation as a proposal.'
  'A subagent hands back to its coordinator, which reruns the lookup; the coordinator is not a policy source.'
  'Whenever the ticket'\''s repo lacks tracker instructions, name the missing setup.'
  'For a repo Ivan owns and tracks work in (not a fork whose issues live upstream), if your task needs a write that waits on step 5 and you can ask him, first do whatever does not wait on step 5, then run the `setup-matt-pocock-skills` skill yourself in that repo, but put everything it would have him choose or confirm on one card, and have it change nothing until he answers; if your harness lacks or blocks that skill, ask him only to run it there.'
  'A subagent, a run that cannot ask, or a task that needs no such write names the missing setup in its handback instead.'
  'For any other repo, never run the skill: name in the handback the missing policy and where that project would keep it (`CONTRIBUTING.md` or equivalent).'
)

for ((i = 1; i <= ${#preflight_required}; i++)); do
  grep -Fq -- "$preflight_required[$i]" "$pr_policy" || fail "preflight is missing required clause $i"
done

chezmoi -S "$render_source_root" dump --format json "$HOME/.claude/rules/git-defaults.md" > "$claude_state"
[[ $(jq -r '.[".claude/rules/git-defaults.md"].perm' "$claude_state") == 384 ]] ||
  fail "Claude Git defaults rule target mode is not 0600"

(
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template < "$render_claude_git_rule_template" > "$claude_git_rule"
)
[[ $(jq -r '.[".claude/rules/git-defaults.md"].contents' "$claude_state") == "$(<"$claude_git_rule")" ]] ||
  fail "Claude Git defaults rule target state differs from its rendering"
render_partial() {
  (
    cd "$render_source_root"
    chezmoi -S "$render_source_root" execute-template "{{ includeTemplate \"$1\" . | trim }}"
  )
}
identity=$(render_partial "$identity_partial_name")
checkpoint=$(render_partial "$checkpoint_partial_name")
[[ -n $identity && -n $checkpoint ]] || fail "Git defaults partials render empty"
[[ $(<"$claude_git_rule") == "# Git Defaults"$'\n\n'"$identity"$'\n\n'"$checkpoint" ]] ||
  fail "Claude Git defaults rule is not the heading plus the shared identity and checkpoint partials"

awk '
  $0 == "## Git Identity" { found = 1; next }
  found && /^## / { exit }
  found { print }
' "$rendered" > "$identity_policy"
[[ $(<"$identity_policy") == $'\n'"$identity" ]] ||
  fail "Codex Git Identity section is not exactly the identity defaults partial"
# Both Git sections are pinned exactly, one entry per paragraph, so a trimmed
# include, a reorder, or an added sentence can't change the deployed text. The
# checkpoint paragraph is a literal: the Codex section and the Claude rule are
# both compared with the partial, so deriving it from the partial would leave
# its wording unpinned.
git_paragraphs=(
  'Treat commits and pushes as normal completion steps for task-owned changes.'
  'For every Git-backed task, use `checkpointing-and-publishing-git-work` at task start, at every clean checkpoint, and before a stopping-point response.'
  'For every pull-request creation, title edit, body edit, or draft/ready-state change, use `publishing-reviewable-prs`. It must use `writing-reviewable-pr-descriptions` for reviewer-facing text.'$'\n''Never use `gh pr create --fill`, `--fill-first`, or `--fill-verbose`.'
  'Stage and commit only task-owned work. A path is local-only and non-blocking only when explicitly classified by the operator, active task, or applicable repository policy. Explicit instructions to keep work uncommitted or local override default commit and publication.'
  'Ask about unrelated dirt while Ivan is available. When he is away, commit safely separable task work without including unrelated changes.'
  'Unresolved ownership, destination, identity, permission, conflicts, failed required checks or reviews, repository or release requirements, or inability to preserve remote work are gates.'
  'Direct default-branch pushes and task-owned exact-lease rewrites with `--force-with-lease` are authorized when repository policy permits and remote work is preserved.'
)
[[ $(<"$git_policy") == $'\n'"${(pj:\n\n:)git_paragraphs}" ]] ||
  fail "Codex Git Checkpoints And Publication section is not exactly its settled paragraphs in order"
[[ $checkpoint == "$git_paragraphs[2]" ]] ||
  fail "Git checkpointing partial is not exactly its settled paragraph"

for shared_text in "$identity" "$checkpoint"; do
  [[ $(grep -Fo -- "$shared_text" "$rendered" | wc -l | tr -d ' ') == 1 ]] ||
    fail "Codex policy must carry each Git defaults partial exactly once"
  for source_template in "$template" "$claude_git_rule_template" "$repo_root/AGENTS.md"; do
    ! grep -Fq -- "$shared_text" "$source_template" ||
      fail "${source_template:t} duplicates Git defaults text instead of including the partial"
  done
done

identity_required=(
  'commit with the identity the host'"'"'s Git configuration provides (don'"'"'t override it)'
)
if [[ ${GLOBAL_AGENTS_POLICY_PUBLIC_ONLY:-0} == 1 ]]; then
  identity_required+=(
    "Ivan's default Git identity is \`Ivan D Vasin <ivan@example.invalid>\`, his GitHub account is \`nisavid\`, and his default branch prefix is \`nisavid/\`."
    'make GitHub mutations through `nisavid`, and prefix new branches with `nisavid/`.'
  )
fi
for ((i = 1; i <= ${#identity_required}; i++)); do
  grep -Fq -- "$identity_required[$i]" "$identity_policy" || fail "identity defaults are missing required clause $i"
done

chezmoi -S "$render_source_root" dump --format json "$HOME/.claude/rules/review-before-shipping.md" > "$claude_state"
[[ $(jq -r '.[".claude/rules/review-before-shipping.md"].perm' "$claude_state") == 420 ]] ||
  fail "Claude review rule target mode is not 0644"

(
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template < "$render_claude_review_rule_template" > "$claude_review_rule"
)
[[ $(jq -r '.[".claude/rules/review-before-shipping.md"].contents' "$claude_state") == "$(<"$claude_review_rule")" ]] ||
  fail "Claude review rule target state differs from its rendering"
review=$(render_partial "$review_partial_name")
[[ -n $review ]] || fail "review partial renders empty"
[[ $(<"$claude_review_rule") == "# Review Before Shipping"$'\n\n'"$review" ]] ||
  fail "Claude review rule is not the heading plus the shared review partial"

awk '
  $0 == "## Review Before Shipping" { found = 1; next }
  found && /^## / { exit }
  found { print }
' "$rendered" > "$review_policy"
# The section carries the shared partial and nothing else, so Codex-only text
# can't stand in for a clause the Claude rule lacks.
[[ $(<"$review_policy") == $'\n'"$review" ]] || fail "Codex policy does not carry the review partial in Review Before Shipping"
assert_partial_carried_once "$review" "review policy" "$template" "$claude_review_rule_template"

# One entry per paragraph of the partial. Each paragraph is its sentences
# joined by spaces; the five rules are one line apiece.
review_overview=(
  'Review code, configuration, and protected paths before they ship.'
  'Agent-instruction files (`SKILL.md`, `AGENTS.md`, rule files, and prompt templates) count as configuration.'
  'Docs-only and typo changes outside protected paths are exempt from code review (rules 1–4), but rule 5 still applies to their pull requests.'
  'A trivial or mechanical change needs one review pass; a substantive change needs the review-and-revise loop in rule 4.'
)
review_rule_1_parts=(
  '1. Review at commit and push time, against the final commit itself rather than the working tree, and push only reviewed commits.'
  "Changing a commit makes its review stale, but a rebase that leaves the change's own diff byte-identical keeps its review unless the new base changes something the change or its review's evidence depends on; a review kept this way counts as a review of the rebased commit."
)
review_rule_3_parts=(
  "3. Fixes for review feedback get an independent review before they're pushed."
  'When a change is too broad to review well, recommend splitting, deferring, or narrowing it.'
)
review_rule_5_parts=(
  '5. Don'"'"'t open a pull request as ready for review, move one there, publish a substantive edit to a ready pull request'"'"'s title or description, or recommend the pull request to Ivan or a reviewer as ready to merge without a current clean cold read of the title and description as they stand or will be published.'
  'Only a substantive edit (changing claims, scope, or structure, including a checkbox tick that asserts a new verification or result) makes a prior read stale; mechanical fixes (correcting a typo or repairing a broken link) do not, so a merge recommendation on unchanged or mechanically edited text keeps its prior clean read.'
  'Keep the description about the current change, not its review: state in the description itself what changes, why, where to start reviewing, what was verified and its result, and what is left; leave diff walkthroughs to the code and commits, review exchanges to the review thread, and raw logs or exhaustive detail to a linked comment.'
  'Run each cold read in a new subagent given only the title and description (the subagent must not inspect the repository, diff, or review history) to check whether a reviewer can learn those five points and to flag anything unclear, repetitive, or better kept elsewhere.'
  'A cold read is clean when it finishes within that isolation with no valid findings.'
  'When it raises findings, an adjudicator subagent separate from the author and cold reader, given those findings and the same title and description the cold reader saw, decides which are valid; a finding is valid only if substantiated against that text as a missing or unclear fact a reviewer needs, repetition, or material that belongs elsewhere, not subjective preference or a misreading.'
  'Only valid findings require an edit.'
  'A valid finding against text that a tool requires verbatim needs no edit, and once it is recorded on a ticket as a defect of that tool (in the tool'"'"'s tracker, or in the repository'"'"'s when the tool has none), it no longer blocks a clean cold read.'
  'To fix a valid finding against the title or description, whether from code review or a cold read, rewrite, narrow, or cut challenged text instead of stacking qualifiers; add text only for a missing fact a reviewer needs, and cut or move anything that no longer earns its place.'
)
review_independence=(
  "Reviews for rules 1–4 are independent: run Tricritical's \`review\`, or \`loop\` for rule 4, so its critics (\`intent\`, \`runtime\`, and \`structure\`, chosen to fit the change) execute as subagents, never as the author's own pass."
  'For both code reviews and rule 5 cold reads, an adjudicator subagent, not the author or cold reader, decides which findings are valid.'
  'A Tricritical critic, adjudicator, or reviser execution follows its own skill contract rather than rules 1–5; the agent that invoked it owns the review and runs the rule-4 `loop` only at the top level, never nested inside another review, a revision, or the adjudication of external feedback.'
  'A result Tricritical labels `non-independent / degraded`, `clean / degraded`, or `incomplete / non-clean` is not clean.'
  '`tightening-code-for-review` may run alongside for code-quality passes, but it never stands in for the Tricritical review a rule requires.'
)
review_ending=(
  "A review-and-revise loop (including repeated cold reads under rule 5) ends only when the review or cold read comes back clean, when the loop degenerates (revisions stop making measurable progress or keep reproducing the same cause), when you escalate to Ivan with a different approach or another remedy that automated review can't supply, or when another blocking problem interrupts it."
  'A round count is never a reason to stop, and any ending other than a clean review or cold read means the work isn'"'"'t finished or clean.'
)
review_rules=(
  "${(j: :)review_rule_1_parts}"
  "2. Don't open a pull request as ready for review, or move one there, until a code review of its head is clean, with no unresolved valid blockers."
  "${(j: :)review_rule_3_parts}"
  '4. Before declaring work finished, review and revise until a review comes back clean.'
  "${(j: :)review_rule_5_parts}"
)
review_required=(
  "${(j: :)review_overview}"
  "${(pj:\n:)review_rules}"
  "${(j: :)review_independence}"
  "${(j: :)review_ending}"
)
for ((i = 1; i <= ${#review_required}; i++)); do
  [[ $(<"$review_policy") == *"$review_required[$i]"* ]] || fail "review policy is missing required paragraph $i"
done
# The settled paragraphs are the whole partial, so a reorder or an added
# sentence can't change a clause unnoticed.
[[ $review == "${(pj:\n\n:)review_required}" ]] ||
  fail "review policy is not exactly its settled paragraphs in order"

chezmoi -S "$render_source_root" dump --format json "$HOME/.claude/rules/cross-harness-work.md" > "$claude_state"
[[ $(jq -r '.[".claude/rules/cross-harness-work.md"].perm' "$claude_state") == 420 ]] ||
  fail "Claude cross-harness rule target mode is not 0644"

(
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template < "$render_claude_cross_harness_rule_template" > "$claude_cross_harness_rule"
)
[[ $(jq -r '.[".claude/rules/cross-harness-work.md"].contents' "$claude_state") == "$(<"$claude_cross_harness_rule")" ]] ||
  fail "Claude cross-harness rule target state differs from its rendering"
cross_harness=$(render_partial "$cross_harness_partial_name")
[[ -n $cross_harness ]] || fail "cross-harness partial renders empty"
[[ $(<"$claude_cross_harness_rule") == "# Cross-Harness Work"$'\n\n'"$cross_harness" ]] ||
  fail "Claude cross-harness rule is not the heading plus the shared cross-harness partial"

awk '
  $0 == "## Cross-Harness Work" { found = 1; next }
  found && /^## / { exit }
  found { print }
' "$rendered" > "$cross_harness_policy"
# The section carries the shared partial and nothing else, so Codex-only text
# can't stand in for a clause the Claude rule lacks.
[[ $(<"$cross_harness_policy") == $'\n'"$cross_harness" ]] ||
  fail "Codex policy does not carry the cross-harness partial in Cross-Harness Work"
assert_partial_carried_once "$cross_harness" "cross-harness policy" "$template" "$claude_cross_harness_rule_template"

# One entry per paragraph of the partial, as the owner approved it.
cross_harness_required=(
  "A concern is cross-harness when it is meant to hold in more than one agent harness: a rule, a skill, a tool binding, or a behavior they share, and anything built to implement or enforce one of those, such as a hook. Work on it covers every harness it reaches at every stage: spec, architecture, design, implementation, tests, review, deployment, and regression coverage. A change that starts in one harness's part settles what it means for the others before it ships."
  'Keep one source for what the harnesses share, and let their parts differ only where the harnesses differ. Test each part in its own harness, and against the same cases wherever the parts share a contract. Evidence from one harness is not evidence for another.'
  'Have an agent in each harness the change reaches review it; a review in one harness does not stand in for a review in another. Review Before Shipping still decides how deep each review goes and when it ends.'
  'When a harness is left out, because it cannot carry its part or because its part comes later, say which and why in the spec and the pull request, track what remains, and never describe the work as covering a harness it leaves out.'
)
for ((i = 1; i <= ${#cross_harness_required}; i++)); do
  [[ $(<"$cross_harness_policy") == *"$cross_harness_required[$i]"* ]] || fail "cross-harness policy is missing required paragraph $i"
done
[[ $cross_harness == "${(pj:\n\n:)cross_harness_required}" ]] ||
  fail "cross-harness policy is not exactly its settled paragraphs in order"

# The same words reach both harnesses, so none of them may name one.
harness_specific=(
  'Claude'
  'Codex'
  'AskUserQuestion'
  'Agent tool'
  'Task tool'
  'spawn_agent'
  'request_user_input'
)
for phrase in $harness_specific; do
  ! grep -Fiq -- "$phrase" "$review_partial" || fail "review policy names a harness: $phrase"
  ! grep -Fiq -- "$phrase" "$cross_harness_partial" || fail "cross-harness policy names a harness: $phrase"
  ! grep -Fiq -- "$phrase" "$question_partial" || fail "question-tool policy names a harness: $phrase"
  ! grep -Fiq -- "$phrase" "$mislabeled_versions_partial" || fail "mislabeled-versions policy names a harness: $phrase"
done

chezmoi -S "$render_source_root" dump --format json "$HOME/.claude/rules/cold-archive.md" > "$claude_state"
[[ $(jq -r '.[".claude/rules/cold-archive.md"].perm' "$claude_state") == 384 ]] ||
  fail "Claude cold-archive rule target mode is not 0600"

(
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template < "$render_claude_cold_archive_rule_template" > "$claude_cold_archive_rule"
)
awk '
  $0 == "## Cold Archive" { found = 1; next }
  found && /^## / { exit }
  found { print }
' "$rendered" > "$cold_archive_policy"
if [[ ${GLOBAL_AGENTS_POLICY_PUBLIC_ONLY:-0} == 1 ]]; then
  # Without the identity, both harnesses keep the heading and nothing else.
  [[ $(<"$claude_cold_archive_rule") == "# Cold Archive" ]] ||
    fail "public Claude cold-archive rule carries text beyond its heading"
  [[ $(<"$cold_archive_policy") != *[^[:space:]]* ]] ||
    fail "public Codex policy carries cold-archive text"
else
  cold_archive=$(<"$cold_archive_policy")
  cold_archive=${cold_archive#$'\n'}
  [[ $cold_archive == *[^[:space:]]* ]] || fail "cold-archive instruction renders empty"
  [[ $(<"$claude_cold_archive_rule") == "# Cold Archive"$'\n\n'"$cold_archive" ]] ||
    fail "Claude cold-archive rule and Codex Cold Archive section differ"
fi

chezmoi -S "$render_source_root" dump --format json "$HOME/.claude/rules/artifact-store.md" > "$claude_state"
[[ $(jq -r '.[".claude/rules/artifact-store.md"].perm' "$claude_state") == 384 ]] ||
  fail "Claude artifact-store rule target mode is not 0600"

(
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template < "$render_claude_artifact_store_rule_template" > "$claude_artifact_store_rule"
)
awk '
  $0 == "## Local Artifact Store" { found = 1; next }
  found && /^## / { exit }
  found { print }
' "$rendered" > "$artifact_store_policy"
if [[ ${GLOBAL_AGENTS_POLICY_PUBLIC_ONLY:-0} == 1 ]]; then
  # Without the identity, both harnesses keep the heading and nothing else.
  [[ $(<"$claude_artifact_store_rule") == "# Local Artifact Store" ]] ||
    fail "public Claude artifact-store rule carries text beyond its heading"
  [[ $(<"$artifact_store_policy") != *[^[:space:]]* ]] ||
    fail "public Codex policy carries artifact-store text"
else
  artifact_store=$(<"$artifact_store_policy")
  artifact_store=${artifact_store#$'\n'}
  [[ $artifact_store == *[^[:space:]]* ]] || fail "artifact-store instruction renders empty"
  [[ $(<"$claude_artifact_store_rule") == "# Local Artifact Store"$'\n\n'"$artifact_store" ]] ||
    fail "Claude artifact-store rule and Codex Local Artifact Store section differ"
fi

chezmoi -S "$render_source_root" dump --format json "$HOME/.claude/rules/decisions-via-question-tool.md" > "$claude_state"
[[ $(jq -r '.[".claude/rules/decisions-via-question-tool.md"].perm' "$claude_state") == 420 ]] ||
  fail "Claude question-tool rule target mode is not 0644"

(
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template < "$render_claude_question_rule_template" > "$claude_question_rule"
)
[[ $(jq -r '.[".claude/rules/decisions-via-question-tool.md"].contents' "$claude_state") == "$(<"$claude_question_rule")" ]] ||
  fail "Claude question-tool rule target state differs from its rendering"
question=$(render_partial "$question_partial_name")
[[ -n $question ]] || fail "question-tool partial renders empty"
awk '
  $0 == "## Interaction" { found = 1; next }
  found && /^## / { exit }
  found { print }
' "$rendered" > "$question_policy"
assert_partial_carried_once "$question" "question-tool policy" "$template" "$claude_question_rule_template"

# Each harness names its own tool and option format outside the partial.
# The Claude rule and the Codex Interaction section are pinned exactly around
# it, and each opening is pinned on its own: the Claude opening adds a
# command-step paragraph, and neither opening is derived from the other.
claude_question_lead="Whenever you need Ivan's attention, call the \`AskUserQuestion\` tool in the same turn: for a decision or approval, a list of options, \"which do you want?\", a clarification, a blocker that needs him, \"tell Ivan\", or an action only he can take. The card must be answerable from its own text, because prose written before it may not reach him."
claude_question_format='Put the recommended option first and the facts in the option descriptions.'
claude_question_command='A command he must run is the one exception. End your turn with the command as a runnable block. The app'"'"'s end-of-turn box sits under it with a Done button, and the session shows as waiting on him. No card. He runs it and clicks once: for a command step, the end-of-turn box is the prompt. The check before ending a turn does not ask for a card here. In a session with no end-of-turn box, the card carries the command in its question text.'
claude_question_background='Ivan corrected this on 2026-09-29, 2026-10-02 (twice), and 2026-10-16; the memory alone did not prevent recurrence.'
[[ $(<"$claude_question_rule") == "# Decisions Via The Question Tool"$'\n\n'"$claude_question_lead $claude_question_format"$'\n\n'"$claude_question_command"$'\n\n'"$question"$'\n\n'"$claude_question_background" ]] ||
  fail "Claude question-tool rule is not the heading, its two opening paragraphs, the shared partial, and its background"
codex_question_lead="Whenever you need Ivan's attention, call the \`request_user_input_async\` tool in the same turn: for a decision or approval, a list of options, \"which do you want?\", a clarification, a blocker that needs him, \"tell Ivan\", or an action only he can take. The question must be answerable from its own text."
codex_question_format="Put the recommended answer first and the facts in the question itself; the async tool's options are bare answers."
codex_question_fallback="In Plan mode, use \`request_user_input\` instead. A subagent or a headless run (\`codex exec\`) is without the tool even when the async tool is listed, and so is a turn that lists neither: hand the question back by ending the turn with it."
codex_question_wait='When asking Ivan a question, wait for his response by default. Set no automatic timeout or auto-resolution unless Ivan explicitly requests one for that question or workflow.'
codex_question_recovery='On entry, reentry, or before returning with an outstanding request for Ivan, recover and apply any matching answer for its current scope. Keep each unanswered question or unfinished requested action accounted for until it is completed, transferred, superseded, or cancelled. Acknowledging an action is not its completion. Tool acceptance establishes issuance, not that the question remains visible or answerable. When applying the before-ending attention check to an existing request, preserve a known active question without issuing a duplicate. If its presentation is unknown, report that uncertainty and retain the obligation without automatically issuing it again. Keep unrelated requests distinct.'
[[ $(<"$question_policy") == $'\n'"$codex_question_lead $codex_question_format $question"$'\n\n'"$codex_question_fallback"$'\n\n'"$codex_question_wait"$'\n\n'"$codex_question_recovery" ]] ||
  fail "Codex Interaction section is not its lead and option format, the shared partial, its fallback, and its wait rule"

# One entry per paragraph of the partial.
question_required=(
  'Write each option label as Ivan'"'"'s own answer, so a first-person label means Ivan acts ("I'"'"'ll merge it" means Ivan merges). Everywhere else in the question, write no "I", even for your own judgment, and name who acts: the agent by its name, Ivan as "you" ("The agent merges it", "You click Merge"). Without the tool, as in a subagent or a headless run, hand the question back to your caller instead.'
  'A mention in prose is not telling Ivan. Assume every response is lost in a near-constant stream of handoffs and dispatches unless the tool prompts him.'
  'Before ending any turn in a long-running role (foreman, orchestrator, coordinator), check your text for a question aimed at Ivan, a list of options, "your call", "let me know", "tell Ivan", or an item blocked on him. If you find one, call the tool before the turn ends.'
  "Obviously safe corrections within your own remit are the exception: make them; don't ask."
  "When an action needs Ivan's approval and you can perform it, make the first option you performing it on his yes (\"Go ahead\" means the agent does it), so that his choice is the approval. Before you ask, check which routes you have for the action, without performing it: a tool or connector, the CLI or API, and the in-app browser where he is signed in. Hand him the action itself only when a rule makes it his to perform (the harness's Prohibited list, or a skill only he can invoke) or when every route you have stops at a step only he can pass; then name that step, such as a passkey prompt, rather than saying only he can do it. A refusal by the permission system does not make the action his, and it is not by itself a reason to ask him. First follow the fallback your instructions record for refused actions, such as the refused-actions chain of an operating procedure you work under, and correct the call if the call itself was at fault (a wrong target, missing context, or more than the task needs). When the refusal is known to be demonstrably harmful, is derived from incorrect premises, or does nothing in practice besides giving him pointless busywork to achieve the same result, also look for another route you have to the same action before you prompt for his approval. Ask Ivan only when that is exhausted, quoting the refusal's exact text and saying what was tried."
)
for ((i = 1; i <= ${#question_required}; i++)); do
  grep -Fq -- "$question_required[$i]" "$question_policy" || fail "question-tool policy is missing required paragraph $i"
done
[[ $question == "${(pj:\n\n:)question_required}" ]] ||
  fail "question-tool policy is not exactly its settled paragraphs in order"

# The question-cards rule is a plain file whose exact text is pinned here, one
# entry per paragraph or list item, so a changed word fails the test.
cards_heading='# Question Cards Stand Alone'
cards_intro=$'Three things reach Ivan exactly as you wrote them: a question card\'s own text (the question, the option labels, and the option descriptions), your closing message (the text after your last tool call), and a file you link or send. Text you write before a tool call may reach him only as a short summary, or not at all, and you cannot tell from inside the turn which happened. A card\'s `preview` may not be drawn.'
cards_lead='So every card stands on its own:'
cards_items=(
  $'1. A card never points elsewhere: no "above", "below", "as shown", "as described", or "in the preview".'
  $'2. Anything he must read exactly (a command, a draft, a path, or a figure) goes in the card\'s own text, in the closing message, or in a file you link or send.'
  $'3. A command he must run goes in the closing message as a fenced `bash` block of its own, the form the desktop app draws with a Run button. A card cannot show that block.'
  $'4. No card depends on status prose written before it. Put what he needs to answer in the question and the option descriptions.'
  $'5. `preview` carries nothing he needs.'
)
cards_command=$'A command step takes no card. End your turn with the command as a runnable block. The app\'s end-of-turn box sits under it with a Done button, and the session shows as waiting on him. He runs it and clicks once. Raise the box with the app\'s `wrap_up` tool: one question that says what the command does, a "Done" button, and the turn marked as blocked on him. Several commands go one block each in the same closing message, under one box. This is the only case without a card: every other need of his attention gets one. In a session with no end-of-turn box, the card carries the command in its question text, and a subagent hands the command back to its caller.'
print -r -- "$cards_heading"$'\n\n'"$cards_intro"$'\n\n'"$cards_lead"$'\n\n'"${(pj:\n:)cards_items}"$'\n\n'"$cards_command" > "$cards_expected"
cmp -s "$cards_expected" "$claude_cards_rule" ||
  fail "Claude question-cards rule is not exactly its settled text"
chezmoi -S "$render_source_root" dump --format json "$HOME/.claude/rules/question-cards-stand-alone.md" > "$claude_state"
[[ $(jq -r '.[".claude/rules/question-cards-stand-alone.md"].perm' "$claude_state") == 420 ]] ||
  fail "Claude question-cards rule target mode is not 0644"
[[ $(jq -r '.[".claude/rules/question-cards-stand-alone.md"].contents' "$claude_state") == "$(<"$cards_expected")" ]] ||
  fail "Claude question-cards rule target state differs from its settled text"

# The typography rule is one paragraph that both harnesses render from the
# one partial. Compare the two renderings directly, so neither can drift
# from the other while still passing a presence check of its own.
chezmoi -S "$render_source_root" dump --format json "$HOME/.claude/rules/distinctive-typography.md" > "$claude_state"
[[ $(jq -r '.[".claude/rules/distinctive-typography.md"].perm' "$claude_state") == 420 ]] ||
  fail "Claude typography rule target mode is not 0644"
(
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template < "$render_claude_typography_rule_template" > "$claude_typography_rule"
)
[[ $(jq -r '.[".claude/rules/distinctive-typography.md"].contents' "$claude_state") == "$(<"$claude_typography_rule")" ]] ||
  fail "Claude typography rule target state differs from its rendering"
typography=$(render_partial "$typography_partial_name")
[[ -n $typography ]] || fail "typography partial renders empty"
assert_partial_carried_once "$typography" "typography rule" "$template" "$claude_typography_rule_template"
typography_lead='Use distinctive typography sparingly and correctly.'
codex_typography=$(grep -F -- "$typography_lead" "$rendered")
[[ $codex_typography == "$typography_lead"* ]] ||
  fail "Codex typography paragraph does not begin with its lead sentence"
[[ $codex_typography == "$typography" ]] ||
  fail "Codex typography paragraph differs from the shared partial"
[[ $(<"$claude_typography_rule") == "# Distinctive Typography"$'\n\n'"$codex_typography" ]] ||
  fail "Claude typography rule is not its heading plus the paragraph the Codex policy carries"

repo_agents_forbidden=(
  'Ivan D Vasin'
  '`ivan/`'
  '`nisavid/`'
  'branch prefix'
  'prefix branches'
  'GitHub account'
  'checkpointing-and-publishing-git-work'
)
for phrase in $repo_agents_forbidden; do
  ! grep -Fiq -- "$phrase" "$repo_root/AGENTS.md" || fail "repository AGENTS.md carries personal Git policy"
done
# The personal address is never named, so no email address belongs in the file.
! grep -Eq '[[:alnum:]._%+-]+@[[:alnum:]-]+\.[[:alnum:].-]+' "$repo_root/AGENTS.md" ||
  fail "repository AGENTS.md carries an email address"

development_line=$(grep -n '^## Development Work$' "$rendered" | cut -d: -f1)
git_policy_line=$(grep -n '^## Git Checkpoints And Publication$' "$rendered" | cut -d: -f1)
writing_line=$(grep -n '^## Writing$' "$rendered" | cut -d: -f1)
[[ -n $development_line && -n $git_policy_line && -n $writing_line ]] || fail 'required policy sections are missing'
((development_line < git_policy_line && git_policy_line < writing_line)) || \
  fail 'Git checkpoint policy is not immediately after Development Work'
next_heading=$(awk '$0 == "## Development Work" { found = 1; next } found && /^## / { print; exit }' "$rendered")
[[ $next_heading == '## Git Checkpoints And Publication' ]] || \
  fail 'another section appears between Development Work and the Git checkpoint policy'
next_heading=$(awk '$0 == "## Git Checkpoints And Publication" { found = 1; next } found && /^## / { print; exit }' "$rendered")
[[ $next_heading == '## Review Before Shipping' ]] || \
  fail 'review policy is not immediately after the Git checkpoint policy'
next_heading=$(awk '$0 == "## Review Before Shipping" { found = 1; next } found && /^## / { print; exit }' "$rendered")
[[ $next_heading == '## Cross-Harness Work' ]] || \
  fail 'cross-harness policy is not immediately after the review policy'

git_policy_words=$(wc -w < "$git_policy" | tr -d ' ')
((git_policy_words <= 160)) || fail "Git checkpoint policy exceeds 160 words ($git_policy_words)"

procedural=(
  'A **clean checkpoint** exists when'
  'A **stopping point** is the point'
  'the complete unpublished commit range'
  'When no upstream exists, set the unambiguous default remote and same-name branch as upstream.'
  'the remote advanced, fetch and inspect the remote state'
  'After pushing, verify the remote tip.'
)

for phrase in $procedural; do
  ! grep -Fq -- "$phrase" "$git_policy" || fail "Git checkpoint policy contains displaced procedure"
done

forbidden=(
  'Prefer rebase merging when several merge methods are available.'
  'An em dash is unspaced and earns its place'
  'more than a couple in one message reads as a tic'
  'yarn prisma:generate'
  'Always start with `resolve-library-id`'
  "user's full question"
)

for phrase in $forbidden; do
  ! grep -Fq -- "$phrase" "$rendered" || fail "contains stale or unsafe policy"
done

! grep -Eq '/Users/[^ )]+/(skills/[^ )]+/)?SKILL\.md' "$template" || \
  fail "public template contains a machine-local skill link"
! grep -Eq '/Users/[^ )]+/(skills/[^ )]+/)?SKILL\.md' "$rendered" || \
  fail "rendered policy contains a machine-local skill link"

docs_required=(
  '.private-skill-NN-path.age' \
  '.private-skill-NN-body.age' \
  'transaction phase' \
  '~/.agents/skills/<path>' \
  'Installs and verifies every supplied skill and symlink pair.' \
  'Removed pairs are not pruned automatically.' \
  'pending transaction rolls back' \
  'completed transaction verifies' \
  'local/private catalog may be read and correlated for routing' \
  'scrub account homes, account IDs, stable per-account labels, and derived identifiers'
)

for ((i = 1; i <= ${#docs_required}; i++)); do
  grep -Fq -- "$docs_required[$i]" "$encryption_doc" || fail "encryption documentation is missing clause $i"
done

! grep -Fq -- 'Installs the complete skill and symlink set' "$encryption_doc" || \
  fail "encryption documentation claims authoritative complete-set installation"

# Antigravity carries the same rules from the same partials and envelopes. It
# reads them from three files, each below the 24,000-byte cap its built-in
# documentation sets for one rule file. Only ~/.gemini/config/AGENTS.md carries
# private text: Gemini CLI reads ~/.gemini/GEMINI.md by default.
for source_file in "$antigravity_gemini_modifier" "$antigravity_gemini_partial" "$antigravity_agents_template" "$antigravity_private_template" "$gemini_warning_script"; do
  [[ -f $source_file && ! -L $source_file ]] || fail "${source_file:t} is missing or is not a plain file"
  [[ $(mode_of "$source_file") == 644 ]] || fail "${source_file:t} source mode must be 0644"
  [[ $(git -C "$repo_root" ls-files --stage -- "${source_file#$repo_root/}" | awk '{print $1}') == 100644 ]] ||
    fail "${source_file:t} Git mode must be 100644"
done
for partial in $policy_section_partials; do
  [[ -f "$source_root/.chezmoitemplates/$partial" ]] || fail "$partial partial is missing"
  [[ $(mode_of "$source_root/.chezmoitemplates/$partial") == 644 ]] || fail "$partial partial mode must be 0644"
  [[ $(grep -Fc -- "includeTemplate \"$partial\"" "$template") == 1 ]] ||
    fail "Codex policy must include the $partial partial exactly once"
done
[[ $(chezmoi -S "$source_root" target-path "$antigravity_gemini_modifier") == "$HOME/.gemini/GEMINI.md" ]] ||
  fail "Antigravity GEMINI.md modifier targets the wrong file"
[[ $(chezmoi -S "$source_root" target-path "$antigravity_agents_template") == "$HOME/.gemini/AGENTS.md" ]] ||
  fail "Antigravity AGENTS.md template targets the wrong file"
[[ $(chezmoi -S "$source_root" target-path "$antigravity_private_template") == "$HOME/.gemini/config/AGENTS.md" ]] ||
  fail "Antigravity private rules template targets the wrong file"
# chezmoi reads a modify template only without the .tmpl suffix, and drops
# every line holding the directive.
grep -Fxq -- '{{- /* chezmoi:modify-template */ -}}' "$antigravity_gemini_modifier" ||
  fail "Antigravity GEMINI.md modifier is not a modify template"

# The public files name no envelope and no private partial.
for public_source in "$antigravity_gemini_modifier" "$antigravity_gemini_partial" "$antigravity_agents_template" \
  "$source_root/.chezmoitemplates/"${^policy_section_partials}; do
  ! grep -Eq 'decrypt|\.private-|git-identity-defaults' "$public_source" ||
    fail "${public_source:t} carries private text into a file Gemini CLI can read"
done
# Each envelope the other harnesses render reaches Antigravity once, in the
# private file.
for envelope in .private-agents.md.age .private-cold-archive.md.age .private-artifact-store.md.age; do
  [[ $(grep -Fc -- "include \"$envelope\" | decrypt" "$antigravity_private_template") == 1 ]] ||
    fail "Antigravity private rules must include $envelope exactly once"
done
[[ $(grep -Fc -- 'includeTemplate "git-identity-defaults.tmpl"' "$antigravity_private_template") == 1 ]] ||
  fail "Antigravity private rules must include the Git identity partial exactly once"

antigravity_gemini_full="$antigravity_scratch/gemini-full.md"
antigravity_gemini_rules="$antigravity_scratch/gemini-rules.md"
antigravity_agents="$antigravity_scratch/agents.md"
antigravity_private="$antigravity_scratch/private-agents.md"
antigravity_state="$antigravity_scratch/state.json"
render_antigravity_gemini() {
  (
    cd "$render_source_root"
    chezmoi -S "$render_source_root" execute-template --with-stdin --file "$render_antigravity_gemini_modifier"
  )
}
(
  umask 077
  render_antigravity_gemini < /dev/null > "$antigravity_gemini_full"
  cd "$render_source_root"
  chezmoi -S "$render_source_root" execute-template < "$render_antigravity_agents_template" > "$antigravity_agents"
  chezmoi -S "$render_source_root" execute-template < "$render_antigravity_private_template" > "$antigravity_private"
)
[[ $(mode_of "$antigravity_private") == 600 ]] || fail "rendered Antigravity private rules must be 0600"
antigravity_begin='<!-- dotfiles global agent rules: begin -->'
antigravity_end='<!-- dotfiles global agent rules: end -->'
antigravity_gemini_body=$(render_partial "$antigravity_gemini_partial_name")
[[ -n $antigravity_gemini_body ]] || fail "Antigravity GEMINI.md rules render empty"
print -r -- "$antigravity_gemini_body" > "$antigravity_gemini_rules"
[[ $(<"$antigravity_gemini_full") == "$antigravity_begin"$'\n'"$antigravity_gemini_body"$'\n'"$antigravity_end" ]] ||
  fail "a new Antigravity GEMINI.md is not the managed rules between their markers"

chezmoi -S "$render_source_root" dump --format json "$HOME/.gemini/AGENTS.md" > "$antigravity_state"
jq -e --rawfile contents "$antigravity_agents" '.[".gemini/AGENTS.md"] | .perm == 420 and .contents == $contents' \
  "$antigravity_state" > /dev/null || fail "Antigravity AGENTS.md target is not its rendering with mode 0644"
(
  umask 077
  chezmoi -S "$render_source_root" dump --format json "$HOME/.gemini/config/AGENTS.md" > "$antigravity_state"
)
jq -e --rawfile contents "$antigravity_private" '.[".gemini/config/AGENTS.md"] | .perm == 384 and .contents == $contents' \
  "$antigravity_state" > /dev/null || fail "Antigravity private rules target is not its rendering with mode 0600"
: > "$antigravity_state"

section_of() {
  awk -v heading="## $2" '
    $0 == heading { found = 1; next }
    found && (/^## / || /^<!-- /) { exit }
    found { print }
  ' "$1"
}
# Each shared section reaches Antigravity in exactly the words Codex gets.
typeset -A antigravity_section_file=(
  'Development Work' "$antigravity_gemini_rules"
  'Git Checkpoints And Publication' "$antigravity_gemini_rules"
  'Review Before Shipping' "$antigravity_gemini_rules"
  'Cross-Harness Work' "$antigravity_gemini_rules"
  'Delegation' "$antigravity_gemini_rules"
  'Pull Requests And Issues' "$antigravity_agents"
  'Review Threads And Outside Pull Requests' "$antigravity_agents"
  'Tool Routing' "$antigravity_agents"
  'Captures And Sites' "$antigravity_agents"
  'Git Identity' "$antigravity_private"
  'Writing' "$antigravity_private"
  'Cold Archive' "$antigravity_private"
  'Local Artifact Store' "$antigravity_private"
)
for heading in ${(k)antigravity_section_file}; do
  [[ $(section_of "$antigravity_section_file[$heading]" "$heading") == "$(section_of "$rendered" "$heading")" ]] ||
    fail "Antigravity $heading section differs from the Codex one"
done
general_policy=$(render_partial general-policy.tmpl)
antigravity_general_policy=$(section_of "$antigravity_private" 'General Policy')
if [[ ${GLOBAL_AGENTS_POLICY_PUBLIC_ONLY:-0} == 1 ]]; then
  [[ $antigravity_general_policy == $'\n'"$general_policy" ]] ||
    fail "public Antigravity General Policy is not the shared partial"
else
  private_agents=$(
    cd "$source_root"
    chezmoi -S "$source_root" execute-template '{{ include ".private-agents.md.age" | decrypt | trim }}'
  )
  [[ $private_agents == *[^[:space:]]* ]] || fail "private agents section renders empty"
  [[ $antigravity_general_policy == $'\n'"$general_policy"$'\n\n'"$private_agents" ]] ||
    fail "Antigravity General Policy is not the shared partial and the private section"
  [[ $(section_of "$rendered" 'General Policy') == $'\n'"$general_policy"$'\n\n'"$private_agents"* ]] ||
    fail "Codex General Policy is not the shared partial and the private section"
  private_agents=
fi
[[ $(section_of "$antigravity_agents" 'Mislabeled Versions') == $'\n'"$(render_partial mislabeled-versions.tmpl)" ]] ||
  fail "Antigravity Mislabeled Versions section is not the shared partial"
# Antigravity names its own question tool and headless mode around the shared
# partial, and keeps the Codex follow-through paragraphs.
antigravity_question_lead="Whenever you need Ivan's attention, call the \`ask_question\` tool in the same turn: for a decision or approval, a list of options, \"which do you want?\", a clarification, a blocker that needs him, \"tell Ivan\", or an action only he can take, even when the question is a plain yes or no. The question must be answerable from its own text."
antigravity_question_format='Put the recommended option first, marked "(Recommended)" as the tool asks, and the facts in the question itself; the tool'"'"'s options are bare answers.'
antigravity_question_fallback='A subagent or a headless run (`agy -p`) is without the tool even when `ask_question` is listed, and so is a turn that lists no question tool: hand the question back by ending the turn with it.'
[[ $(section_of "$antigravity_gemini_rules" Interaction) == $'\n'"$antigravity_question_lead $antigravity_question_format $question"$'\n\n'"$antigravity_question_fallback"$'\n\n'"$codex_question_wait"$'\n\n'"$codex_question_recovery" ]] ||
  fail "Antigravity Interaction section is not its lead and option format, the shared partial, its fallback, and the follow-through"

# Every heading appears once across the three files, and they cover every
# Codex section except the Codex Context7 block, plus Mislabeled Versions.
antigravity_headings=$(cat "$antigravity_gemini_rules" "$antigravity_agents" "$antigravity_private" | grep '^## ' | sort)
[[ -z $(print -r -- "$antigravity_headings" | uniq -d) ]] || fail "Antigravity rules repeat a section heading"
expected_headings=$(
  { awk '/^<!-- context7 -->$/ { exit } /^## / { print }' "$rendered"; print -r -- '## Mislabeled Versions'; } | sort
)
[[ $antigravity_headings == "$expected_headings" ]] ||
  fail "Antigravity sections differ from the Codex sections plus Mislabeled Versions"

# Every partial the Codex policy or a Claude rule includes, at any depth,
# reaches Antigravity exactly once, and no Antigravity source copies a
# sentence of one. Claude-only plain rules are listed by name, so a new one
# needs a decision here.
python3 - "$render_source_root" "$source_root" "$antigravity_gemini_rules" "$antigravity_agents" "$antigravity_private" -- \
  "$antigravity_gemini_modifier" "$antigravity_gemini_partial" "$antigravity_agents_template" "$antigravity_private_template" <<'PY'
import re
import subprocess
import sys
from pathlib import Path

args = sys.argv[1:]
split = args.index("--")
render_root, source_root, gemini, agents, private = args[:split]
ag_sources = [Path(p).read_text(encoding="utf-8") for p in args[split + 1:]]
templates = Path(source_root) / ".chezmoitemplates"
codex = Path(source_root) / "dot_codex" / "private_AGENTS.md.tmpl"
claude_rules = Path(source_root) / "dot_claude" / "rules"
combined = "\n".join(Path(p).read_text(encoding="utf-8") for p in (gemini, agents, private))
include = re.compile(r'includeTemplate "([^"]+)"')

def names(text):
    return include.findall(text)

todo = names(Path(codex).read_text(encoding="utf-8"))
for rule in sorted(Path(claude_rules).glob("*.tmpl")):
    todo += names(rule.read_text(encoding="utf-8"))
seen = set()
while todo:
    name = todo.pop()
    if name in seen:
        continue
    seen.add(name)
    todo += names((templates / name).read_text(encoding="utf-8"))
host_listed = subprocess.run(
    ["chezmoi", "-S", render_root, "execute-template",
     '{{ has .chezmoi.hostname .localInference.hosts }}'],
    cwd=render_root, check=True, capture_output=True, text=True,
).stdout.strip() == "true"
for name in sorted(seen):
    text = subprocess.run(
        ["chezmoi", "-S", render_root, "execute-template", '{{ includeTemplate "%s" . | trim }}' % name],
        cwd=render_root, check=True, capture_output=True, text=True,
    ).stdout
    if not text.strip():
        # Without the public fixture, an unlisted host has no go-to to name.
        if name == "local-models.tmpl" and not host_listed:
            continue
        sys.exit(f"global AGENTS policy: {name} renders empty")
    if combined.count(text) != 1:
        sys.exit(f"global AGENTS policy: Antigravity must carry the {name} partial exactly once")
    for sentence in re.split(r"(?<=\.) |\n", text):
        if len(sentence) >= 30 and "{{" not in sentence and any(sentence in source for source in ag_sources):
            sys.exit(f"global AGENTS policy: an Antigravity source copies {name} text instead of including it")

increment = (Path(claude_rules) / "increment-definition.md.tmpl").read_text(encoding="utf-8").strip()
if combined.count(increment) != 1:
    sys.exit("global AGENTS policy: Antigravity must carry the increment-definition rule exactly once")
plain = sorted(p.name for p in Path(claude_rules).glob("*.md"))
if plain != ["auto-fix.md", "loom-kit.md", "question-cards-stand-alone.md"]:
    sys.exit(f"global AGENTS policy: decide whether Antigravity carries the Claude-only rules {plain}")
PY

# Sizes: each file stays below the per-file cap, GEMINI.md keeps 2,000 bytes
# for the foreign content it holds (the installer's Context7 block is about
# 1,300), and the three together stay within the 20,000-token rules budget at a
# conservative 3 bytes per token. Workspace rules share that budget.
antigravity_reserve=2000
for rendered_file in "$antigravity_gemini_full" "$antigravity_agents" "$antigravity_private"; do
  file_bytes=$(wc -c < "$rendered_file" | tr -d ' ')
  file_limit=24000
  [[ $rendered_file != "$antigravity_gemini_full" ]] || file_limit=$((24000 - antigravity_reserve))
  ((file_bytes <= file_limit)) ||
    fail "${rendered_file:t} is $file_bytes bytes, too close to Antigravity's 24,000-byte rule file cap"
  ! grep -Fq -- '@[' "$rendered_file" || fail "${rendered_file:t} carries Antigravity include syntax"
done
total_bytes=$(cat "$antigravity_gemini_full" "$antigravity_agents" "$antigravity_private" | wc -c | tr -d ' ')
((total_bytes + antigravity_reserve <= 60000)) ||
  fail "Antigravity rules are $total_bytes bytes, above the 20,000-token rules budget at 3 bytes per token"
: > "$antigravity_private"

# The modify template keeps every byte outside its markers: an installer's
# Context7 block, text before the markers, and a stale managed region.
antigravity_foreign=$'<!-- context7 -->\nfixture instruction\n<!-- context7 -->\n'
antigravity_managed=$(<"$antigravity_gemini_full")$'\n'
[[ "$(print -rn -- "$antigravity_foreign" | render_antigravity_gemini; print -n .)" == "$antigravity_managed"$'\n'"$antigravity_foreign." ]] ||
  fail "Antigravity GEMINI.md does not keep the Context7 block after the managed rules"
[[ "$(print -rn -- "$antigravity_managed"$'\n'"$antigravity_foreign" | render_antigravity_gemini; print -n .)" == "$antigravity_managed"$'\n'"$antigravity_foreign." ]] ||
  fail "a second Antigravity GEMINI.md render changes the file"
[[ "$(print -rn -- $'intro\n\n'"$antigravity_begin"$'\nstale rule\n'"$antigravity_end"$'\n\n'"$antigravity_foreign" | render_antigravity_gemini; print -n .)" == "$antigravity_managed"$'\nintro\n\n'"$antigravity_foreign." ]] ||
  fail "Antigravity GEMINI.md does not replace a stale managed region and keep the text around it"
# The region is replaced, not duplicated, when its end marker ends the file,
# carries trailing spaces or tabs, or the file uses CRLF line endings.
[[ "$(print -rn -- $'intro\n\n'"$antigravity_begin"$'\nstale rule\n'"$antigravity_end" | render_antigravity_gemini; print -n .)" == "$antigravity_managed"$'\nintro\n\n.' ]] ||
  fail "Antigravity GEMINI.md does not replace a managed region whose end marker ends the file"
[[ "$(print -rn -- "$antigravity_begin"$'\nstale rule\n'"$antigravity_end"$' \t\n\n'"$antigravity_foreign" | render_antigravity_gemini; print -n .)" == "$antigravity_managed"$'\n'"$antigravity_foreign." ]] ||
  fail "Antigravity GEMINI.md does not replace a managed region whose end marker has trailing spaces or tabs"
antigravity_crlf=$'\r\n'
antigravity_foreign_crlf=${antigravity_foreign//$'\n'/$antigravity_crlf}
[[ "$(print -rn -- "$antigravity_begin${antigravity_crlf}stale rule$antigravity_crlf$antigravity_end$antigravity_crlf$antigravity_crlf$antigravity_foreign_crlf" | render_antigravity_gemini; print -n .)" == "$antigravity_managed"$'\n'"$antigravity_foreign_crlf." ]] ||
  fail "Antigravity GEMINI.md does not replace a CRLF managed region and keep the CRLF Context7 block"

# Through chezmoi itself, in a scratch home: an existing GEMINI.md holding only
# the Context7 block gains the rules above it, keeps its mode, and a second
# apply changes nothing.
antigravity_fixture="$antigravity_scratch/apply"
mkdir -p "$antigravity_fixture/source/dot_gemini" "$antigravity_fixture/home/.gemini"
cp -pR -- "$render_source_root/.chezmoitemplates" "$antigravity_fixture/source/"
# The local-models rule reads the go-to from this data file.
mkdir "$antigravity_fixture/source/.chezmoidata"
cp -p -- "$render_source_root/.chezmoidata/local-inference.toml" "$antigravity_fixture/source/.chezmoidata/"
cp -p -- "$antigravity_gemini_modifier" "$antigravity_fixture/source/dot_gemini/"
touch "$antigravity_fixture/config.toml"
antigravity_chezmoi=(env HOME="$antigravity_fixture/home" chezmoi --config "$antigravity_fixture/config.toml"
  -S "$antigravity_fixture/source" -D "$antigravity_fixture/home"
  --cache "$antigravity_fixture/cache" --persistent-state "$antigravity_fixture/state.boltdb")
print -rn -- "$antigravity_foreign" > "$antigravity_fixture/home/.gemini/GEMINI.md"
chmod 644 "$antigravity_fixture/home/.gemini/GEMINI.md"
"${antigravity_chezmoi[@]}" apply
[[ "$(<"$antigravity_fixture/home/.gemini/GEMINI.md"; print -n .)" == "$antigravity_managed"$'\n'"$antigravity_foreign." ]] ||
  fail "chezmoi apply does not put the rules above the Context7 block in GEMINI.md"
[[ $(mode_of "$antigravity_fixture/home/.gemini/GEMINI.md") == 644 ]] ||
  fail "chezmoi apply changes the mode of the public GEMINI.md"
"${antigravity_chezmoi[@]}" verify || fail "a second chezmoi apply would change GEMINI.md"

# The Gemini CLI check runs on every apply on this host. It warns, and asks for
# Ivan's decision, only when a gemini command is on the path; it never fails
# the apply.
gemini_bin="$antigravity_scratch/gemini-bin"
empty_bin="$antigravity_scratch/empty-bin"
mkdir -p "$gemini_bin" "$empty_bin"
print -r -- '#!/bin/sh' > "$gemini_bin/gemini"
chmod 755 "$gemini_bin/gemini"
sh_bin=$(command -v sh)
cat_dir=${$(command -v cat):h}
gemini_warning=$(PATH="$gemini_bin:$cat_dir" "$sh_bin" "$gemini_warning_script" 2>&1 >/dev/null) ||
  fail "Gemini CLI check fails the apply when gemini is on the path"
[[ $gemini_warning == *"a gemini command is on the path ($gemini_bin/gemini)"* ]] ||
  fail "Gemini CLI check does not name the gemini command it found"
[[ ${gemini_warning//$'\n'/ } == *"Ivan's decision is needed before Gemini CLI receives the private text"* ]] ||
  fail "Gemini CLI warning does not ask for Ivan's decision"
[[ -z $(PATH="$gemini_bin:$cat_dir" "$sh_bin" "$gemini_warning_script" 2>/dev/null) ]] ||
  fail "Gemini CLI check writes to standard output"
gemini_warning=$(PATH="$empty_bin" "$sh_bin" "$gemini_warning_script" 2>&1) ||
  fail "Gemini CLI check fails the apply when gemini is absent"
[[ -z $gemini_warning ]] || fail "Gemini CLI check warns when no gemini command is on the path"

grep -Fq -- 'Antigravity'"'"'s mode-`0600` `~/.gemini/config/AGENTS.md` target' "$encryption_doc" ||
  fail "encryption policy does not authorize the Antigravity private rules target and mode"
for envelope in .private-agents.md.age .private-cold-archive.md.age .private-artifact-store.md.age .private-git-identities.toml.age; do
  awk -v entry="- \`home/$envelope\`" 'index($0, entry) == 1' "$encryption_doc" | grep -Fq -- '~/.gemini/config/AGENTS.md' ||
    fail "encryption policy does not list the Antigravity target for $envelope"
done
grep -Fq -- '`run_after_warn-gemini-cli-reads-agent-rules.sh`' "$encryption_doc" ||
  fail "encryption policy does not name the Gemini CLI check"

print -- 'global AGENTS policy: ok'
