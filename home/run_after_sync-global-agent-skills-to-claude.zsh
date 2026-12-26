#!/usr/bin/env zsh
set -euo pipefail

main() {
  emulate -L zsh
  setopt errexit nounset pipefail

  local agent_skills=${HOME:?HOME must be set}/.agents/skills
  local claude_skills=$HOME/.claude/skills
  local link skill skill_name target
  local -a broken_links skills

  is_retired_skill() {
    case $1 in
    checkpointing-and-publishing-git-work | choosing-agent-models | \
      delegating-cross-agent-work | dispatching-parallel-agents | \
      executing-plans | finishing-a-development-branch | getting-prs-merged | \
      getting-prs-ready-for-review | graphite | pr-review-orchestration | \
      publishing-reviewable-prs | ralph-review-until-clean | \
      resuming-reviewed-prs | reviewing-before-finalizing | \
      reviewing-others-prs | stacking-pr-fixups | \
      subagent-driven-development | syncing-forks-with-upstream | \
      test-driven-development | using-persistent-git-worktrees | \
      using-serena-projects | writing-plans | \
      writing-reviewable-pr-descriptions | yeet)
      return 0
      ;;
    esac
    return 1
  }

  # Names that a selected Claude plugin provides. A user skill shadows the
  # plugin's skill of the same name, so these are never projected into Claude.
  # The list is hand-kept on purpose (nisavid/dotfiles#514): which copy takes a
  # name is decided per name, and the plugins on the host depend on the signed-in
  # account.
  # These names are absent on purpose, so the shared copy stays projected:
  # - the Firecrawl skills: the shared root keeps them for every harness, and
  #   the plugins that carry them are being removed;
  # - typesafe-ai: its plugin comes from the account, and not every account
  #   has it.
  # hf-cli is listed below because huggingface-skills@inline and @synced are
  # enabled (#652); the shared workflow copy was retired (#620).
  # Keep this separate from the retired-skill list above.
  is_plugin_provided_skill() {
    case $1 in
    add-app-to-server | ask-matt | code-review | codebase-design | \
      convert-web-app | create-mcp-app | diagnosing-bugs | domain-modeling | \
      grill-me | grill-with-docs | grilling | handoff | hf-cli | implement | \
      implement-spec | improve-codebase-architecture | \
      migrate-oai-app | pr | probing | prototype | research | retro | \
      setup-matt-pocock-skills | skill-creator | \
      tdd | teach | to-questionnaire | to-spec | to-tickets | triage | \
      wait-what | wayfinder | wizard | writing-for-agents)
      return 0
      ;;
    esac
    return 1
  }

  [[ -d $agent_skills ]] || {
    print -ru2 -- "global agent skills directory does not exist: $agent_skills"
    return 1
  }
  mkdir -p -- "$claude_skills"

  broken_links=("$claude_skills"/*(ND@))
  for link in $broken_links; do
    skill_name=${link:t}
    target=$(readlink "$link")
    [[ $target == "../../.agents/skills/$skill_name" ||
      $target == "$agent_skills/$skill_name" ]] || continue
    if is_retired_skill "$skill_name" || is_plugin_provided_skill "$skill_name"; then
      rm -- "$link"
      continue
    fi
    [[ -f $link/SKILL.md ]] && continue
    rm -- "$link"
  done

  skills=("$agent_skills"/*(ND-/))
  for skill in $skills; do
    skill_name=${skill:t}
    # Removing a skill's files can leave its empty folders behind.
    [[ -f $skill/SKILL.md ]] || continue
    is_retired_skill "$skill_name" && continue
    is_plugin_provided_skill "$skill_name" && continue
    link=$claude_skills/$skill_name
    [[ -e $link || -L $link ]] && continue
    ln -s -- "../../.agents/skills/$skill_name" "$link"
  done
}

main "$@"
