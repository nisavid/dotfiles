#!/usr/bin/env zsh
# Keep every CI definition running exactly the groups in scripts/ci-test-group,
# and keep test commands in the script rather than in the workflow. Also check
# the script's shell syntax check, which checks each listed file on its own.
#
# Both CI definitions are pinned. The Buildkite pin omits comments and blank lines.
# YAML can spell a skip, a condition, a soft fail, a block step, a container
# override or a different checkout many ways, so a pin is the one check that
# sees them all. Before updating a pin, review the change and preserve every
# invariant listed in that pin's comments. The Buildkite pin (expected_pipeline)
# and the Actions concurrency pin (expected_concurrency) are in this file.
# The Actions workflow blob ID is in tests/helpers/check-required-ci-workflow.zsh.
#
# These checks catch accidental and "temporary" changes, not deliberate evasion
# of the checks themselves, which review has to catch.
set -euo pipefail

repo_root=${0:A:h:h}
script=$repo_root/scripts/ci-test-group
portability=$repo_root/.github/workflows/platform-portability.yml
buildkite=$repo_root/.buildkite/pipeline.yml

fail() {
  print -ru2 -- "FAIL: $*"
  exit 1
}

# Print a CI file without comment lines or blank lines.
code_lines() {
  LC_ALL=C grep -Ev '^[[:space:]]*(#.*)?$' "$1" || true
}

# Fail unless a CI file's code lines equal its pin, showing the difference.
require_pin() {
  local file=$1 pin_name=$2 expected=$3 actual
  actual=$(code_lines "$file")
  [[ $actual == "$expected" ]] ||
    fail "${file#$repo_root/} differs from $pin_name in tests/ci-test-group.zsh. Keep the invariants listed there, then update the pin:"$'\n'"$(diff -u <(print -r -- "$expected") <(print -r -- "$actual") | tail -n +3)"
}

groups=("${(@f)$(bash "$script" --list)}")
[[ ${(j: :)groups} == 'shell-bindings proton-pass discover python-checks age-admission age-provisioning zsh-deployment' ]] ||
  fail "unexpected group list: ${(j: :)groups}"
for group in "${groups[@]}"; do
  grep -Eq "^group_${group//-/_}\(\) \{$" "$script" ||
    fail "group $group has no function"
done
bash "$script" no-such-group >/dev/null 2>&1 && fail 'an unknown group must fail'
discover_calls=$(bash -ec 'source "$1"; python3() { printf "%s\n" "$*"; }; group_discover' bash "$script")
grep -Fqx -- '-B tests/plugin-sync/run.py' <<<"$discover_calls" ||
  fail 'the discovery group must run plugin-sync tests against the installed command'

# Matrix lines for the pins: one list item per group, in order.
workflow_groups=${(F)${(@)groups/#/          - }}
pipeline_groups=$workflow_groups

# The Buildkite pin and concurrency pin ignore comment lines. YAML also ends
# lines at CR, NEL, LS and PS, so a comment could hide live content. The Buildkite
# pipeline must be printable ASCII. The workflow may hold other UTF-8, such as
# the job name's middle dot, but no control characters or line breaks other
# than LF. Offending lines are printed with cat -v, so the bytes show.
for ci_file in "$portability" "$buildkite"; do
  [[ -f $ci_file ]] || fail "${ci_file#$repo_root/} is missing"
done
hidden=$(LC_ALL=C grep -anv '^[ -~]*$' "$buildkite" | cat -v) || hidden=
[[ -z $hidden ]] ||
  fail "${buildkite#$repo_root/} must hold only printable ASCII lines:"$'\n'"$hidden"
hidden=$(LC_ALL=C grep -anE $'[\x01-\x09\x0b-\x1f\x7f]|\xc2\x85|\xe2\x80[\xa8\xa9]' "$portability" | cat -v) ||
  hidden=
[[ -z $hidden ]] ||
  fail "${portability#$repo_root/} must not hold control characters or line breaks other than LF:"$'\n'"$hidden"

# Pin workflow-level admission separately so a blob refresh cannot hide a
# change to which events share the running and pending slots.
expected_concurrency=$(cat <<'PIN'
concurrency:
  group: ${{ github.workflow }}-${{ github.event_name }}-${{ github.ref }}-${{ (github.event_name == 'push' || (github.event.action == 'edited' && !github.event.changes.base)) && github.run_id || 'shared' }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
PIN
)
actual_concurrency=$(awk '
  /^concurrency:$/ { block = 1 }
  block && !/^concurrency:$/ && /^[^[:space:]]/ { exit }
  block && NF && !/^[[:space:]]*#/ { print }
' "$portability")
[[ $actual_concurrency == "$expected_concurrency" ]] ||
  fail 'the entry workflow differs from the expected_concurrency pin in tests/ci-test-group.zsh: preserve whole PR run replacement and isolate metadata edits and main pushes'

# Portability invariants to preserve when refreshing the Actions workflow blob:
# each matrix lists every group with no exclude, include or condition;
# the checkout is the pull request's own,
# tested in place; the Run test group step runs bash scripts/ci-test-group with
# GROUP from matrix.group, under shell: bash with no BASH_ENV or defaults; no
# step continues on error; each named platform aggregate needs only its own
# matrix job, always runs, and fails unless that entire matrix succeeded.
# The portability gate requires both matrices and both named aggregates. An edit
# that leaves the base alone cannot evict a running or pending matrix.
zsh -f "$repo_root/tests/helpers/check-required-ci-workflow.zsh" "$portability"
# Compare each pinned matrix with the groups the runner actually provides.
for matrix_job in verify verify-linux; do
  matrix_groups=$(awk -v job="  $matrix_job:" '
    /^  [[:alnum:]_-]+:$/ { in_job = ($0 == job) }
    in_job && /^        group:$/ { groups = 1; next }
    groups && /^          - / { print; next }
    groups { exit }
  ' "$portability")
  [[ $matrix_groups == "$workflow_groups" ]] ||
    fail "$matrix_job must run every group from scripts/ci-test-group --list"
done
# Branch protection matches checks by name. Each aggregate name must belong
# to exactly one job in this workflow and to no job in any other workflow.
for aggregate_name in 'platform portability' 'linux portability'; do
  (( $(grep -cF -- "$aggregate_name" "$portability") == 1 )) ||
    fail "the entry workflow must use '$aggregate_name' exactly once"
done
workflows=("$repo_root"/.github/workflows/*.(yml|yaml)(N))
others=(${workflows:#$portability})
if (( ${#others} )); then
  names=$(grep -Ein '(platform|linux) portability' "${others[@]}" /dev/null |
    grep -Ev '^[^:]+:[0-9]+:[[:space:]]*#') || names=
  [[ -z $names ]] ||
    fail 'only platform-portability.yml may define the "platform portability" and "linux portability" checks:'$'\n'"$names"
fi

# Exercise the actual aggregate shell command with all Actions dependency
# results. A skipped or cancelled matrix must never become a passing gate.
for aggregate in aggregate linux-aggregate; do
  aggregate_command=$(awk -v job="  $aggregate:" '
    $0 == job { found = 1; next }
    found && /^  [^ ]/ { exit }
    found && /^        run: / { sub(/^        run: /, ""); print; exit }
  ' "$portability")
  [[ -n $aggregate_command ]] || fail "$aggregate has no aggregate command"
  for dependency_result in success failure cancelled skipped ''; do
    aggregate_status=0
    VERIFY_RESULT=$dependency_result bash -e -c "$aggregate_command" || aggregate_status=$?
    if [[ $dependency_result == success ]]; then
      (( aggregate_status == 0 )) || fail "$aggregate rejects a successful matrix"
    else
      (( aggregate_status != 0 )) || fail "$aggregate accepts matrix result '$dependency_result'"
    fi
  done
done

# Retained Buildkite source pin. This pipeline is archived and supplies no
# required check. These offline checks preserve its historical behavior:
# one Linux matrix runs every group through run-group.sh, with no skip,
# condition, soft fail, block, input or trigger step, and no container
# override; then the timing annotation runs.
expected_pipeline=$(cat <<'PIN'
steps:
  - group: ":linux: Ubuntu"
    key: linux
    steps:
      - label: ":linux: {{matrix}}"
        command: .buildkite/run-group.sh "{{matrix}}"
        agents:
          queue: linux-medium
        plugins:
          - docker#v5.14.0:
              image: "ubuntu:24.04"
              workdir: /work/dotfiles
              mount-buildkite-agent: true
        timeout_in_minutes: 25
        matrix:
@GROUPS@
        retry:
          automatic:
            - exit_status: -1
              limit: 2
  - label: ":stopwatch: Timings"
    depends_on:
      - linux
    allow_dependency_failure: true
    agents:
      queue: linux-small
    command: .buildkite/annotate-timings.sh
PIN
)
require_pin "$buildkite" 'the Buildkite pin' "${expected_pipeline/@GROUPS@/$pipeline_groups}"
# Repository hooks, symlinked files, or a step that uploads more pipeline
# would run outside the pin.
[[ ! -e $repo_root/.buildkite/hooks && ! -L $repo_root/.buildkite/hooks ]] ||
  fail 'the repository must not have Buildkite hooks'
links=$(find "$repo_root/.buildkite" -type l) || links=
[[ -z $links ]] || fail '.buildkite must not hold symlinks:'$'\n'"$links"
if uploads=$(grep -RIEn 'pipeline([[:space:]"'\''\\]|$)+upload|pipeline[[:space:]]*\\$' \
  "$repo_root/.buildkite" "$script"); then
  uploads=$(grep -Ev '^[^:]+:[0-9]+:[[:space:]]*#' <<<"$uploads") || uploads=
  [[ -z $uploads ]] || fail 'Buildkite steps must not upload pipeline steps:'$'\n'"$uploads"
elif (( $? > 1 )); then
  fail 'could not scan the Buildkite scripts for pipeline uploads'
fi

# Exercise the retained run-group.sh Linux path without provider access, as
# the docker plugin runs it: in a copy of the checkout, under a clean
# environment holding the plugin's Buildkite variables, with root-only
# provisioning stubbed, downloads blocked and a fake scripts/ci-test-group.
# Every group must run alone and exit with its own status. A failed apt-get, a
# failed download on a fresh agent, and a failed buildkite-agent must not turn
# a job green. The shell syntax checks at the end of this file reuse the scratch
# copy of the checkout.
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
trap 'rm -rf -- "$scratch"; exit 1' HUP INT TERM
mkdir -p "$scratch/stubs" "$scratch/tools/bin" "$scratch/tools/venv/bin" "$scratch/job"
for stub in chown ln useradd; do
  print -r -- '#!/bin/sh' >"$scratch/stubs/$stub"
done
print -r -- '#!/bin/sh
case " $* " in *" ${GUARD_APT_FAILS:-none} "*) exit 100 ;; esac' >"$scratch/stubs/apt-get"
print -r -- '#!/bin/sh
[ -z "${GUARD_AGENT_FAILS:-}" ] || exit 1' >"$scratch/stubs/buildkite-agent"
print -r -- '#!/bin/sh
echo "curl must not run in this check: $*" >&2
exit 7' >"$scratch/stubs/curl"
print -r -- '#!/bin/sh
case "$1" in -m) echo x86_64 ;; *) echo Linux ;; esac' >"$scratch/stubs/uname"
# A cold agent has no CI user yet.
print -r -- '#!/bin/sh
if [ "$#" -eq 1 ] && [ "$1" = -u ]; then echo 0
elif [ -n "${GUARD_COLD:-}" ]; then exit 1
else echo 1000; fi' >"$scratch/stubs/id"
print -r -- '#!/bin/sh
while [ "$#" -gt 0 ] && [ "$1" != -- ]; do shift; done
shift
exec "$@"' >"$scratch/stubs/runuser"
chmod +x "$scratch"/stubs/*
for entry in "$repo_root"/*(DN); do
  [[ ${entry:t} == .git ]] || cp -pR "$entry" "$scratch/job/"
done
job_runner=$scratch/job/.buildkite/run-group.sh
runner_text=$(<$job_runner)
tools_line=$'\n      tools=/opt/dotfiles-ci\n'
tools_redirect=$'\n      tools='${(qq)scratch}$'/tools\n'
[[ $runner_text == *$tools_line* && $runner_text != *$tools_line*$tools_line* ]] ||
  fail '.buildkite/run-group.sh must keep the one line "      tools=/opt/dotfiles-ci", which this check redirects to a scratch directory'
print -r -- "${runner_text/$tools_line/$tools_redirect}" >"$job_runner"
[[ $(<$job_runner) == *$tools_redirect* ]] ||
  fail 'could not redirect .buildkite/run-group.sh to the scratch tools directory'
age_line=$(grep -E '^readonly AGE_VERSION=' "$job_runner") ||
  fail '.buildkite/run-group.sh must set readonly AGE_VERSION'
age_version=$(bash -c "$age_line"'; printf %s "$AGE_VERSION"') && [[ -n $age_version ]] ||
  fail ".buildkite/run-group.sh's AGE_VERSION line must set a version: $age_line"
warm_tools=("$scratch/tools/.installed" "$scratch/tools/age-v${age_version}-linux-amd64.tar.gz")
touch "${warm_tools[@]}"
run_job() {
  emulate -L zsh
  local group=$1 fake_status=$2
  print -r -- '#!/usr/bin/env bash
printf "%s\n" "$*" >>'"${(q)scratch}"'/ran
exit '"$fake_status" >"$scratch/job/scripts/ci-test-group"
  chmod +x "$scratch/job/scripts/ci-test-group"
  : >"$scratch/ran"
  run_status=0
  (cd "$scratch/job" && env -i PATH="$scratch/stubs:$PATH" HOME=/root \
    BUILDKITE_JOB_ID=guard BUILDKITE_BUILD_ID=guard BUILDKITE_AGENT_ACCESS_TOKEN=guard \
    BUILDKITE_AGENT_JOB_API_SOCKET=/nonexistent BUILDKITE_AGENT_JOB_API_TOKEN=guard \
    ${GUARD_APT_FAILS:+GUARD_APT_FAILS=$GUARD_APT_FAILS} \
    ${GUARD_AGENT_FAILS:+GUARD_AGENT_FAILS=1} ${GUARD_COLD:+GUARD_COLD=1} \
    sh -e -c '.buildkite/run-group.sh "$1"' sh "$group") >"$scratch/log" 2>&1 ||
    run_status=$?
}
job_log() { print -r -- "ran: $(<$scratch/ran)"$'\n'"$(tail -n 5 "$scratch/log")"; }
integer i=0
for group in "${groups[@]}"; do
  (( i += 1 ))
  # The first group gets every status; the others a shared, an own and 0.
  if (( i == 1 )); then statuses=({1..255} 0); else statuses=(1 $(( 10 + i )) 0); fi
  for fake_status in "${statuses[@]}"; do
    run_job "$group" "$fake_status"
    [[ $run_status == "$fake_status" && $(<$scratch/ran) == "$group" ]] ||
      fail ".buildkite/run-group.sh $group must run only that group and exit with its status: the group exited $fake_status and the job $run_status"$'\n'"$(job_log)"
  done
done
for GUARD_APT_FAILS in update install; do
  run_job zsh-deployment 0
  (( run_status != 0 )) ||
    fail ".buildkite/run-group.sh must fail when apt-get $GUARD_APT_FAILS fails"$'\n'"$(job_log)"
done
unset GUARD_APT_FAILS
# Real jobs start in a fresh container, with no tools and no CI user.
rm -f -- "${warm_tools[@]}"
GUARD_COLD=1
run_job zsh-deployment 0
unset GUARD_COLD
(( run_status != 0 )) && grep -q 'curl must not run' "$scratch/log" ||
  fail '.buildkite/run-group.sh must download its tools on a fresh agent and fail when a download fails'$'\n'"$(job_log)"
touch "${warm_tools[@]}"
GUARD_AGENT_FAILS=1
run_job zsh-deployment 1
unset GUARD_AGENT_FAILS
(( run_status == 1 )) ||
  fail ".buildkite/run-group.sh must keep a failed group's status when buildkite-agent fails: the job exited $run_status"$'\n'"$(job_log)"

# shell-bindings checks each file's syntax on its own, because bash -n and
# zsh -n check only their first operand, and checks zsh files with zcompile,
# because zsh -n misjudges valid files. The only -n call allowed is
# bash_syntax's, which checks one file. The scan guards against accidental
# multi-file -n calls: it must flag every line in n_call_samples and none in
# n_call_safe_samples, and spellings beyond those are not covered.
n_call_pattern='(^|[^[:alnum:]_-])(bash|zsh)([[:space:]]+([-+][oO][[:space:]]+[^[:space:]]+|--?[[:alnum:]][[:alnum:]_-]*))*[[:space:]]+-[[:alpha:]]*n[[:alpha:]]*([[:space:]]|$)'
n_call_samples=(
  'zsh -n a b'
  'zsh -fn a b'
  'bash -x -n a b'
  'bash -O extglob -n a b'
  'zsh --no-rcs -n a b'
)
n_call_safe_samples=(
  "zsh -f -c 'print -n x'"
  'zsh -f -c "print hi" zsh'
  'zsh -f tests/ci-test-group.zsh'
)
for sample in "${n_call_samples[@]}"; do
  grep -qE "$n_call_pattern" <<<"$sample" ||
    fail "the -n call scan misses: $sample"
done
for sample in "${n_call_safe_samples[@]}"; do
  if grep -qE "$n_call_pattern" <<<"$sample"; then
    fail "the -n call scan flags a line with no -n call: $sample"
  fi
done
if direct=$(grep -nE "$n_call_pattern" "$script"); then
  direct=$(grep -Ev '^[0-9]+:[[:space:]]*(#|bash -n -- "\$1"$)' <<<"$direct") || (( $? == 1 )) ||
    fail 'could not filter the scan of scripts/ci-test-group for -n calls'
  [[ -z $direct ]] ||
    fail "the only -n call allowed in scripts/ci-test-group is bash_syntax's one-file bash -n -- \"\$1\"; found:"$'\n'"$direct"
elif (( $? > 1 )); then
  fail 'could not scan scripts/ci-test-group for -n calls'
fi
# These checks reuse the run-group.sh checks' scratch copy of the checkout,
# where run_job left a fake scripts/ci-test-group; put the real one back.
cp -p -- "$script" "$scratch/job/scripts/ci-test-group"
# Run bash code in the scratch copy, with scripts/ci-test-group's functions.
job_bash() {
  (cd "$scratch/job" && bash -c 'source scripts/ci-test-group; eval "$1"' bash "$1") 2>&1
}
output=$(job_bash check_shell_syntax) ||
  fail "the shell syntax checks must pass on the repository's files:"$'\n'"$output"
# Valid files that zsh -n misjudges. It flips its exit status on each
# top-level ! pipeline it skips, so the first exits 1 silently on zsh 5.9 and
# 5.9.2. zsh 5.9 still reads $(<file), so the second warns that the file is
# missing and exits 1 there.
print -r -- '! true' >"$scratch/misjudged-negation.zsh"
print -r -- 'lines=("${(@f)$(<"$missing_dir/missing")}")' >"$scratch/misjudged-read.zsh"
output=$(job_bash "check_each zsh_syntax ${(qq)scratch}/misjudged-negation.zsh ${(qq)scratch}/misjudged-read.zsh") ||
  fail "zsh_syntax must pass valid files that zsh -n misjudges:"$'\n'"$output"
# When mktemp -d fails, zsh_syntax must fail the file without running zcompile,
# which would otherwise write its output to /check.zwc. A failing mktemp
# function stands in for the failure: a missing TMPDIR fails GNU mktemp, but
# macOS mktemp falls back and succeeds. A zsh function stands in for zsh and
# records any call in a marker file, which a redirection on the call cannot
# hide.
output=$(job_bash "
  mktemp() { return 1; }
  zsh() { : >${(qq)scratch}/zsh-called; printf '%s\n' zsh-called; return 1; }
  check_each zsh_syntax tests/claude-skill-sync.zsh
") &&
  fail 'zsh_syntax must fail when mktemp -d fails'
[[ $output == *'tests/claude-skill-sync.zsh: syntax check failed'* && $output != *check.zwc* &&
  $output != *zsh-called* && ! -e $scratch/zsh-called ]] ||
  fail "zsh_syntax must stop when mktemp -d fails:"$'\n'"$output"
# List each check_each call as its check, file count, first file and last file.
syntax_lists=$(job_bash '
  check_each() {
    printf "%s %s %s %s\n" "$1" "$(($# - 1))" "$2" "${!#}"
  }
  check_shell_syntax') || fail "could not list the shell syntax checks:"$'\n'"$syntax_lists"
[[ ${(j: :)${(@)${(@f)syntax_lists}%% *}} == 'bash_syntax zsh_syntax' ]] ||
  fail "expected one bash and one zsh syntax check, got:"$'\n'"$syntax_lists"
# Replace files in the scratch copy with a syntax error, or put them back.
break_files() {
  local file
  for file; do
    cp -p -- "$scratch/job/$file" "$scratch/syntax-original-${file//\//%}"
    print -r -- 'if then fi fi (' >"$scratch/job/$file"
  done
}
restore_files() {
  local file
  for file; do
    cp -p -- "$scratch/syntax-original-${file//\//%}" "$scratch/job/$file"
  done
}
# Breaking the first or the last file of either list must fail the check and
# name that file. With all four broken, one run must name them all, so a
# failing file stops neither the rest of its list nor the other list.
end_files=()
for line in "${(@f)syntax_lists}"; do
  words=(${=line})
  # Require more than one file, so the first and last are different files.
  (( words[2] > 1 )) || fail "check_each $words[1] must cover more than one file"
  end_files+=($words[3] $words[4])
  for broken in $words[3] $words[4]; do
    break_files $broken
    output=$(job_bash check_shell_syntax) &&
      fail "check_each $words[1] must fail when $broken is broken"
    [[ $output == *"$broken: syntax check failed"* ]] ||
      fail "check_each $words[1] must name its broken file, $broken:"$'\n'"$output"
    restore_files $broken
  done
done
break_files "${end_files[@]}"
output=$(job_bash check_shell_syntax) &&
  fail 'check_shell_syntax must fail when the first and last file of each list are broken'
for broken in "${end_files[@]}"; do
  [[ $output == *"$broken: syntax check failed"* ]] ||
    fail "check_shell_syntax must name every broken file in one run, including $broken:"$'\n'"$output"
done
restore_files "${end_files[@]}"

print -r -- 'ci test group checks passed'
