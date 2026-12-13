#!/usr/bin/env zsh
# Check claude-data-disk-check against fabricated Claude Code data in a
# scratch home directory. No real home data is read. A fake df on PATH fixes
# the free space so the threshold cases are exact; one case runs the real df
# against the scratch home to show that the parse works on this platform.
set -euo pipefail

repo_root=${0:A:h:h}
check=$repo_root/home/private_dot_local/bin/executable_claude-data-disk-check
test_dir=$(mktemp -d "${TMPDIR:-/tmp}/claude-data-disk-check.XXXXXX")
test_dir=${test_dir:A}
# Some cases take permissions away from fixture directories; give them back
# so that the scratch directory can always be removed.
cleanup() {
  chmod -R u+rwx -- "$test_dir" 2>/dev/null || :
  rm -rf -- "$test_dir"
}
trap cleanup EXIT HUP INT TERM

# zsh skips EXIT traps when errexit fires inside a function.
TRAPZERR() {
  if [[ -o errexit ]] && (( ZSH_SUBSHELL == 0 && ${#funcstack} > 1 )); then
    cleanup
  fi
}

# exit, not return: errexit inside a function skips zsh's EXIT trap.
fail() {
  print -ru2 -- "FAIL: $*"
  exit 1
}

# Text that only the fabricated files hold. The check must never print it.
sentinel=fixture-content-must-not-be-printed

# Write a file of exactly $2 bytes that starts with the sentinel.
fabricate() {
  local file=$1 size=$2
  mkdir -p -- "${file:h}"
  if (( size >= ${#sentinel} )); then
    printf '%s%*s' $sentinel $(( size - ${#sentinel} )) '' >"$file"
  else
    printf '%*s' $size '' >"$file"
  fi
}

home=$test_dir/home
c=$home/.claude
project=$c/projects/-fixture-project
session=11111111-2222-3333-4444-555555555555

# Counted kinds, with the bytes and files each should report.
fabricate $project/$session.jsonl 1000
fabricate $project/$session.orphaned-20260101T000000-ab.jsonl 200
fabricate $project/$session.jsonl.superseded-20260101T000000 300
fabricate $project/$session/subagents/agent-1.jsonl 400
fabricate $project/$session/subagents/workflows/run/agent-2.jsonl 500
fabricate $project/$session/workflows/scripts/run.js 250
fabricate $project/$session/tool-results/result-1.txt 2000
fabricate $project/$session/tool-results/.hidden-result 48
fabricate $c/paste-cache/paste-1.txt 3000
fabricate $c/uploads/$session/photo.jpg 4000
fabricate $c/file-history/$session/snapshot@v1 500
fabricate $c/file-history/$session/snapshot@v2 600
fabricate $c/backups/.claude.json.backup.1700000000000 700
fabricate $c/debug/$session.txt 800
fabricate $c/plans/plan-1.md 900
fabricate $c/shell-snapshots/snapshot-zsh-1-abc.sh 100
fabricate $c/worktrees/fixture/one/tracked.txt 5000
fabricate $c/worktrees/fixture/one/.git 50
fabricate $project/$session/mcp-tasks/task.json 60
fabricate $c/session-env/$session/sessionstart-hook-1.sh 70
fabricate $c/tasks/list-1/task.json 80
fabricate $c/child-logs/$session.log 11
fabricate $c/skills/.trash/removed-skill/SKILL.md 12
fabricate $c/plugins/.trash/removed-plugin/plugin.json 13
fabricate $c/plugins/data/.set-aside/replaced-plugin/state.json 14
fabricate $c/plugins/mcpb/bundle/server.js 15
fabricate $c/plugins/installed_plugins.set-aside.2026-01-01.abc123.json 16
fabricate $c/plugins/installed_plugins.unreadable.2026-01-01.abc123.kept 17
fabricate $c/feedback/drafts/draft-1.json 18
fabricate $c/image-cache/$session/1.png 19
fabricate $c/dev-mods/mod/index.js 20
fabricate $c/feedback-bundles/bundle-1.tar 21
fabricate $c/usage-data/usage.json 22
fabricate $c/todos/todo.json 23
fabricate $c/statsig/cache 24
fabricate $c/logs/log.txt 25

# Not governed by the sweep, so never counted: auto memory, running-session
# files, prompt history, settings, credentials, installed plugins and their
# install record, and synced skills.
fabricate $project/memory/MEMORY.md 9001
fabricate $c/sessions/123.json 9002
fabricate $c/history.jsonl 9003
fabricate $c/settings.json 9004
fabricate $c/.credentials.json 9005
fabricate $c/plugins/cache/plugin/file 9006
fabricate $c/plugins/installed_plugins.json 9007
fabricate $c/plugins/data/live-plugin/state.json 9008
fabricate $c/skills/live-skill/SKILL.md 9009

# Symbolic links are neither counted nor followed.
fabricate $test_dir/outside/big-file 100000
ln -s -- $test_dir/outside/big-file $c/paste-cache/link-to-outside
ln -s -- $test_dir/outside $c/plans/link-to-outside-dir
ln -s -- $test_dir/outside $c/debug/latest
# A project directory and a session directory that are links.
fabricate $test_dir/outside/linked-project/$session.jsonl 100001
fabricate $test_dir/outside/linked-project/$session/tool-results/r.txt 100002
fabricate $test_dir/outside/linked-session/subagents/agent.jsonl 100003
fabricate $test_dir/outside/linked-session/tool-results/r.txt 100004
fabricate $test_dir/outside/linked-session/mcp-tasks/t.json 100005
ln -s -- $test_dir/outside/linked-project $c/projects/-linked-project
ln -s -- $test_dir/outside/linked-session $project/linked-session

typeset -A expected_bytes=(
  transcripts 2650 tool-results 2048 paste-cache 3000 uploads 4000
  file-history 1100 claude-json-backups 700 debug-logs 800 plans 900
  shell-snapshots 100 worktrees 5050 other 480 total 20828
)
typeset -A expected_files=(
  transcripts 6 tool-results 2 paste-cache 1 uploads 1
  file-history 2 claude-json-backups 1 debug-logs 1 plans 1
  shell-snapshots 1 worktrees 2 other 18 total 36
)

# A fake df: a device and a mount point with spaces, 400000 KiB free of
# 1000000 KiB, so free space is 409600000 bytes, 40% of the filesystem.
fakebin=$test_dir/fakebin
mkdir -p -- $fakebin
cat >$fakebin/df <<'EOF'
#!/bin/sh
printf '%s\n' 'Filesystem 1024-blocks Used Available Capacity Mounted on'
printf '%s\n' 'fixture device 1000000 600000 400000 60% /mnt/fixture mount'
EOF
chmod +x $fakebin/df

typeset -g out err
typeset -gi code

# Run the check with the scratch home and the fake df, without the caller's
# CLAUDE_* settings. Leading VAR=value arguments are added to its environment.
launch_check() {
  emulate -L zsh
  local -a env_args=(LC_ALL=C HOME=$home PATH=$fakebin:$PATH)
  while (( $# )) && [[ $1 =~ '^[A-Z_]+=' ]]; do
    env_args+=($1)
    shift
  done
  env -u CLAUDE_CONFIG_DIR -u CLAUDE_DATA_MIN_FREE $env_args zsh -f $check "$@"
}

# Launch the check and keep stdout, stderr and the exit status.
run_check() {
  emulate -L zsh
  code=0
  launch_check "$@" >$test_dir/out 2>$test_dir/err || code=$?
  out=$(<$test_dir/out)
  err=$(<$test_dir/err)
  [[ $out$err != *$sentinel* ]] || fail "the check printed file contents: $*"
  [[ $out$err != *$test_dir* ]] || fail "the check printed a scratch path instead of ~: $*"
}

# Fail unless the last run reported $2 bytes and $3 files for kind $1.
expect_kind() {
  local kind=$1 bytes=$2 files=$3
  [[ $out == *$'\n'"  "${(r:20:)kind}" "${(l:12:)bytes}" "${(l:10:)files}" files"* ]] ||
    fail "expected $kind to report $bytes bytes in $files files; got:"$'\n'$out
}

# All kinds, exact bytes, no threshold.
run_check --bytes
(( code == 0 )) || fail "expected exit 0 with no threshold, got $code: $err"
[[ $out == 'Home filesystem: 409600000 free of 1024000000 (40%)'$'\n'* ]] ||
  fail "unexpected free-space line: $out"
[[ $out == *'Warning threshold: not set'* ]] || fail "expected no threshold: $out"
[[ $out == *'Claude Code data in ~/.claude:'* ]] || fail "expected the data directory as ~/.claude: $out"
[[ $out == *'Worktree roots counted: ~/.claude/worktrees' ]] || fail "unexpected worktree roots: $out"
for kind in ${(k)expected_bytes}; do
  expect_kind $kind $expected_bytes[$kind] $expected_files[$kind]
done
[[ -z $err ]] || fail "expected no diagnostics: $err"

# Rounded units by default.
run_check
[[ $out == 'Home filesystem: 390.6 MiB free of 976.6 MiB (40%)'$'\n'* ]] ||
  fail "unexpected rounded free-space line: $out"
expect_kind transcripts '2.6 KiB' 6
expect_kind shell-snapshots '100 B' 1

# Thresholds: below, at, and above the free space, by size and by percentage.
run_check --min-free 409600001
(( code == 1 )) || fail "expected exit 1 below the threshold, got $code"
[[ $err == 'claude-data-disk-check: warning: 390.6 MiB free on the home filesystem, below the 390.6 MiB threshold' ]] ||
  fail "unexpected warning: $err"
run_check --min-free 400000K
(( code == 0 )) || fail "expected exit 0 at the threshold, got $code: $err"
[[ $out == *'Warning threshold: 390.6 MiB free'* ]] || fail "unexpected threshold line: $out"
run_check --min-free=1G
(( code == 1 )) || fail "expected exit 1 below 1G, got $code"
run_check -m 41%
(( code == 1 )) || fail "expected exit 1 below 41%, got $code"
[[ $out == *'Warning threshold: 41% free (400.4 MiB)'* ]] || fail "unexpected percentage line: $out"
run_check -m 40%
(( code == 0 )) || fail "expected exit 0 at 40%, got $code: $err"
run_check CLAUDE_DATA_MIN_FREE=2g
(( code == 1 )) || fail 'expected CLAUDE_DATA_MIN_FREE to set the threshold'
run_check CLAUDE_DATA_MIN_FREE=2g --min-free 1M
(( code == 0 )) || fail 'expected --min-free to override CLAUDE_DATA_MIN_FREE'

# Usage errors.
for args in '--min-free' '--min-free 10X' '--min-free 101%' '--min-free -5' \
  '--min-free 99999999999999999999' '--unknown' 'extra' "--repo $home/missing"; do
  run_check ${=args}
  (( code == 2 )) || fail "expected exit 2 for '$args', got $code"
  [[ -z $out ]] || fail "expected no report for '$args': $out"
done
run_check --help
(( code == 0 )) && [[ $out == 'Usage: claude-data-disk-check'* ]] || fail 'expected help'
# A usage error that echoes a path the shell made from ~ shows it under ~.
run_check $home/src/repo
(( code == 2 )) && [[ $err == *': unknown argument: ~/src/repo'$'\n'* ]] ||
  fail "expected an unknown path argument to show under ~: $err"
run_check -- $home/src/repo
(( code == 2 )) && [[ $err == *': unexpected argument: ~/src/repo'$'\n'* ]] ||
  fail "expected an unexpected path argument to show under ~: $err"
run_check --min-free $home/src
(( code == 2 )) && [[ $err == *' or a percentage: ~/src'$'\n'* ]] ||
  fail "expected a path given to --min-free to show under ~: $err"
# An empty word is echoed as empty, with no other diagnostic.
run_check ''
(( code == 2 )) && [[ $err == "claude-data-disk-check: unknown argument: "$'\n'"Try 'claude-data-disk-check --help'." ]] ||
  fail "expected an empty argument to be reported cleanly: $err"
run_check -- ''
(( code == 2 )) && [[ $err == "claude-data-disk-check: unexpected argument: "$'\n'"Try 'claude-data-disk-check --help'." ]] ||
  fail "expected an empty extra argument to be reported cleanly: $err"
# With HOME not a directory, an absolute word is shown as given.
run_check HOME=/dev/null /dev/null/x
(( code == 2 )) && [[ $err == "claude-data-disk-check: unknown argument: /dev/null/x"$'\n'"Try 'claude-data-disk-check --help'." ]] ||
  fail "expected a word to be shown as given when HOME is not a directory: $err"
# An empty --min-free, in either form, is an error rather than a silent way
# to drop the environment's threshold. An empty environment value is unset.
run_check CLAUDE_DATA_MIN_FREE=2g --min-free ''
(( code == 2 )) || fail "expected exit 2 for an empty --min-free, got $code"
run_check CLAUDE_DATA_MIN_FREE=2g --min-free=
(( code == 2 )) || fail "expected exit 2 for an empty --min-free=, got $code"
run_check CLAUDE_DATA_MIN_FREE=
(( code == 0 )) && [[ $out == *'Warning threshold: not set'* ]] ||
  fail 'expected an empty CLAUDE_DATA_MIN_FREE to mean no threshold'
run_check CLAUDE_DATA_MIN_FREE=lots
(( code == 2 )) && [[ $err == *'CLAUDE_DATA_MIN_FREE must be'* ]] ||
  fail "expected a bad CLAUDE_DATA_MIN_FREE to be named in the error: $err"
# Leading zeros are ignored.
run_check --min-free 0041%
(( code == 1 )) && [[ $out == *'Warning threshold: 41% free'* ]] ||
  fail "expected 0041% to mean 41%: $out"
run_check --min-free 0000000000000000000001G
(( code == 1 )) || fail "expected leading zeros to be ignored in a size, got $code"

# Any failure other than low space is exit 3, never the low-space status.
if [[ -w /dev/full ]]; then
  code=0
  launch_check >/dev/full 2>/dev/null || code=$?
  (( code == 3 )) || fail "expected exit 3 when standard output fails, got $code"
fi
# Output to a pipe whose reader has gone is a write error, exit 3, not a
# signal death. The writer waits so that the reader has exited first. It
# restores the default SIGPIPE action, which the test may have inherited as
# ignored, so that only the check's own trap can turn the signal into exit 3.
{
  trap - PIPE
  sleep 1
  code=0
  launch_check 2>/dev/null || code=$?
  print -r -- $code >$test_dir/pipe-status
} | :
[[ $(<$test_dir/pipe-status) == 3 ]] ||
  fail "expected exit 3 when the output pipe is closed, got $(<$test_dir/pipe-status)"

# A --repo that names the home directory and leaves it by .. does not name
# it; it is shown in its :a form. run_check would reject the scratch path that
# such an error rightly shows.
code=0
err=$(launch_check --repo $home/../missing 2>&1 >/dev/null) || code=$?
(( code == 2 )) && [[ $err == "claude-data-disk-check: --repo is not a directory: $test_dir/missing"$'\n'"Try 'claude-data-disk-check --help'." ]] ||
  fail "expected a --repo that leaves home by .. not to name it: $err"

# Worktrees of another repository.
fabricate $home/src/repo/.claude/worktrees/feature/file.txt 123
run_check --bytes --repo $home/src/repo --repo $home
(( code == 0 )) || fail "expected exit 0 with --repo, got $code: $err"
expect_kind worktrees 5173 3
[[ $out == *'Worktree roots counted: ~/.claude/worktrees, ~/src/repo/.claude/worktrees' ]] ||
  fail "unexpected worktree roots: $out"

# A home directory reached through a link, or written with a trailing slash,
# and --repo naming it: its worktrees are counted once, shown under ~.
ln -s -- $home $test_dir/home-link
for alias in $test_dir/home-link $home/ $test_dir/home-link/; do
  run_check HOME=$alias --bytes --repo $alias --repo $home
  (( code == 0 )) || fail "expected exit 0 for HOME=$alias, got $code: $err"
  expect_kind worktrees 5050 2
  [[ $out == *$'\n''Worktree roots counted: ~/.claude/worktrees' ]] ||
    fail "expected one worktree root for HOME=$alias: $out"
  [[ $out == *'Claude Code data in ~/.claude:'* ]] ||
    fail "expected the data directory under ~ for HOME=$alias: $out"
done
# A --repo whose parent links outside the home directory shows as given.
fabricate $test_dir/elsewhere/app/.claude/worktrees/f/file.txt 77
ln -s -- $test_dir/elsewhere $home/linked-src
run_check --bytes --repo $home/linked-src/app
expect_kind worktrees 5127 3
[[ $out == *'Worktree roots counted: ~/.claude/worktrees, ~/linked-src/app/.claude/worktrees' ]] ||
  fail "expected the linked repository under ~: $out"
# A --repo with .. after a link names the directory the system resolves it
# to, the one the directory check accepted, and shows that one under ~.
fabricate $home/deep/.claude/worktrees/w/file.txt 31
mkdir -p -- $home/deep/app
ln -s -- $home/deep/app $home/to-app
run_check --bytes --repo $home/to-app/..
expect_kind worktrees 5081 3
[[ $out == *'Worktree roots counted: ~/.claude/worktrees, ~/deep/.claude/worktrees' ]] ||
  fail "expected the resolved repository's worktrees: $out"
# A CLAUDE_CONFIG_DIR with .. after a link is read where Claude Code writes:
# it drops .. as text, so the system's target is not counted.
fabricate $home/deep/claude-data/plans/plan.md 43
fabricate $home/claude-data/plans/plan.md 44
run_check CLAUDE_CONFIG_DIR=$home/to-app/../claude-data --bytes
(( code == 0 )) || fail "expected exit 0 for a data directory after a link and .., got $code: $err"
expect_kind plans 44 1
[[ $out == *'Claude Code data in ~/claude-data:'* ]] ||
  fail "expected the data directory Claude Code writes to: $out"
# So is a HOME with .. after a link: its data directory is the one Claude
# Code writes to, beside the link, not the full one the system reaches.
ln -s -- $home/deep $test_dir/via-home
fabricate $test_dir/.claude/plans/plan.md 45
run_check HOME=$test_dir/via-home/.. --bytes
(( code == 0 )) || fail "expected exit 0 for a HOME after a link and .., got $code: $err"
expect_kind plans 45 1
expect_kind transcripts 0 0
[[ $out == *'Claude Code data in ~/.claude:'* ]] ||
  fail "expected the data directory Claude Code writes to: $out"
# A --repo error names the directory the system looked for.
code=0
err=$(launch_check --repo $home/to-app/../missing 2>&1 >/dev/null) || code=$?
(( code == 2 )) && [[ $err == *'--repo is not a directory: ~/deep/missing'$'\n'* ]] ||
  fail "expected the missing repository the system looked for: $err"
rm -rf -- $home/deep $home/to-app $home/claude-data $test_dir/via-home $test_dir/.claude

# A projects directory and a feedback directory that are links are not
# entered, and neither are the skills or plugins directories.
home2=$test_dir/home2
mkdir -p -- $home2/.claude
fabricate $test_dir/outside/projects-real/-p/$session.jsonl 100006
fabricate $test_dir/outside/feedback-real/drafts/d.json 100007
fabricate $test_dir/outside/plugins-real/mcpb/b/f 100008
fabricate $test_dir/outside/skills-real/.trash/s/SKILL.md 100009
ln -s -- $test_dir/outside/projects-real $home2/.claude/projects
ln -s -- $test_dir/outside/feedback-real $home2/.claude/feedback
ln -s -- $test_dir/outside/plugins-real $home2/.claude/plugins
ln -s -- $test_dir/outside/skills-real $home2/.claude/skills
run_check HOME=$home2 --bytes
(( code == 0 )) || fail "expected exit 0 for linked directories, got $code: $err"
expect_kind total 0 0

# A data directory named by CLAUDE_CONFIG_DIR. child-logs stays in
# ~/.claude, so it is counted there and not in the configured directory.
fabricate $home/alt-claude/plans/plan.md 42
fabricate $home/alt-claude/child-logs/ignored.log 99
run_check CLAUDE_CONFIG_DIR=$home/alt-claude --bytes
expect_kind plans 42 1
expect_kind transcripts 0 0
expect_kind other 11 1
[[ $out == *'Claude Code data in ~/alt-claude:'* ]] || fail "expected the configured directory: $out"
# The home repository's worktrees are still counted.
expect_kind worktrees 5050 2

# A path that reaches the home directory by another spelling than HOME, through
# a link or by its resolved form, still shows under ~. run_check fails on any
# scratch path in the output.
run_check HOME=$test_dir/home-link CLAUDE_CONFIG_DIR=$home/alt-claude --bytes
[[ $out == *'Claude Code data in ~/alt-claude:'* ]] ||
  fail "expected the resolved data directory under ~: $out"
run_check CLAUDE_CONFIG_DIR=$test_dir/home-link/alt-claude --bytes
[[ $out == *'Claude Code data in ~/alt-claude:'* ]] ||
  fail "expected the linked data directory under ~: $out"
run_check HOME=$test_dir/home-link --bytes --repo $home/src/repo
[[ $out == *'Worktree roots counted: ~/.claude/worktrees, ~/src/repo/.claude/worktrees' ]] ||
  fail "expected the resolved repository under ~: $out"
# A path that reaches the home directory through a link, and then leaves it
# through another, shows under ~ whichever spelling HOME has.
for alias in $home $test_dir/home-link; do
  run_check HOME=$alias --bytes --repo $test_dir/home-link/linked-src/app
  [[ $out == *'Worktree roots counted: ~/.claude/worktrees, ~/linked-src/app/.claude/worktrees' ]] ||
    fail "expected the linked repository under ~ for HOME=$alias: $out"
done
run_check CLAUDE_CONFIG_DIR=$test_dir/home-link/linked-src --bytes
[[ $out == *'Claude Code data in ~/linked-src:'* ]] ||
  fail "expected the linked data directory under ~: $out"

# A worktree root that is itself a link is read where it resolves.
home3=$test_dir/home3
mkdir -p -- $home3/.claude $home3/src/app/.claude
fabricate $test_dir/worktrees-real/w/file.txt 5
fabricate $test_dir/app-worktrees-real/w/file.txt 7
ln -s -- $test_dir/worktrees-real $home3/.claude/worktrees
ln -s -- $test_dir/app-worktrees-real $home3/src/app/.claude/worktrees
run_check HOME=$home3 --bytes --repo $home3/src/app
expect_kind worktrees 12 2
[[ $out == *'Worktree roots counted: ~/.claude/worktrees, ~/src/app/.claude/worktrees' ]] ||
  fail "expected both linked worktree roots: $out"

# A data directory that links into a repository named by --repo: that
# repository's worktrees are the home root's, counted once.
home4=$test_dir/home4
fabricate $home4/dots/.claude/worktrees/w/file.txt 9
ln -s -- $home4/dots/.claude $home4/.claude
run_check HOME=$home4 --bytes --repo $home4/dots
expect_kind worktrees 9 1
[[ $out == *$'\n''Worktree roots counted: ~/.claude/worktrees' ]] ||
  fail "expected one worktree root for a linked data directory: $out"

# A worktree root that lies inside another is counted with that one.
fabricate $c/worktrees/fixture/one/.claude/worktrees/n/file.txt 3
run_check --bytes --repo $c/worktrees/fixture/one
expect_kind worktrees 5053 3
rm -rf -- $c/worktrees/fixture/one/.claude

# A nested root named before the root it lies in is still counted once.
fabricate $home/src/outer/.claude/worktrees/w/a.txt 5
fabricate $home/src/outer/.claude/worktrees/w/inner/.claude/worktrees/n/b.txt 3
run_check --bytes --repo $home/src/outer/.claude/worktrees/w/inner --repo $home/src/outer
expect_kind worktrees 5058 4
rm -rf -- $home/src/outer

# A directory the check cannot list, or a path it cannot confirm is absent,
# is exit 3 with no report, never a smaller total. Permissions do not bind
# root, so these cases run only for other users.
if (( EUID != 0 )); then
  home5=$test_dir/home5
  for f in projects/-p/$session.jsonl projects/-p/$session/subagents/a.jsonl \
    paste-cache/sub/p.txt plans/sub/plan.md feedback/drafts/d.json \
    skills/.trash/s/SKILL.md plugins/mcpb/b/f; do
    fabricate $home5/.claude/$f 1
  done
  fabricate $home5/src/locked/.claude/worktrees/w/f 1
  run_check HOME=$home5 --bytes --repo $home5/src/locked
  (( code == 0 )) || fail "expected exit 0 before permissions change, got $code: $err"
  expect_kind total 8 8
  for spec in 000:.claude/paste-cache/sub 600:.claude/plans/sub \
    000:.claude/projects 000:.claude/projects/-p 000:.claude/projects/-p/$session \
    600:.claude/feedback 000:.claude/skills 000:.claude/plugins 111:.claude/plugins \
    600:.claude \
    600:src/locked/.claude; do
    locked=$home5/${spec#*:}
    chmod ${spec%%:*} $locked
    run_check HOME=$home5 --bytes --repo $home5/src/locked
    chmod 755 $locked
    (( code == 3 )) && [[ -z $out && $err == "claude-data-disk-check: cannot read ~/${spec#*:}" ]] ||
      fail "expected exit 3 for an unreadable ${spec#*:}, got $code: $out$err"
  done
  # Free space below the threshold is still reported when the data cannot be
  # read: the failure's cause first, then the warning, and still exit 3. Above
  # the threshold, only the cause is printed.
  locked=$home5/.claude/paste-cache/sub
  chmod 000 $locked
  run_check HOME=$home5 --bytes --min-free 409600001
  (( code == 3 )) && [[ -z $out && $err == 'claude-data-disk-check: cannot read ~/.claude/paste-cache/sub'$'\n''claude-data-disk-check: warning: 409600000 free on the home filesystem, below the 409600001 threshold' ]] ||
    fail "expected the low-space warning after an unreadable directory, got $code: $out$err"
  run_check HOME=$home5 --bytes --min-free 409600000
  chmod 755 $locked
  (( code == 3 )) && [[ -z $out && $err == 'claude-data-disk-check: cannot read ~/.claude/paste-cache/sub' ]] ||
    fail "expected no warning at the threshold after an unreadable directory, got $code: $out$err"
  rm -rf -- $home5
fi

# A file whose path is longer than the system accepts cannot be measured;
# that is exit 3, not a file passed over as removed. zsh lists such a tree by
# entering it one directory at a time, which this builds it by too; where the
# shell cannot list it at all, the case does not apply and is skipped.
home6=$test_dir/home6
path_max=$(getconf PATH_MAX / 2>/dev/null) || path_max=4096
[[ $path_max == <-> ]] || path_max=4096
segment=
segment=${(l:200::d:)segment}
mkdir -p -- $home6/.claude/paste-cache
(
  cd -- $home6/.claude/paste-cache
  repeat $(( path_max / 200 + 2 )); do
    mkdir $segment && cd $segment
  done
  print -rn -- x >deep-file
)
deep=($home6/.claude/paste-cache/**/deep-file(ND.))
if (( ${#deep} == 1 && ${#deep[1]} > path_max )); then
  # The first directory whose path is too long is the one named.
  run_check HOME=$home6 --bytes
  (( code == 3 )) && [[ -z $out && $err == 'claude-data-disk-check: cannot read ~/.claude/paste-cache/'* &&
    $err != *deep-file* ]] ||
    fail "expected exit 3 naming a directory whose path is too long, got $code: $out${err[1,200]}"
fi
rm -rf -- $home6
# The same for a file whose own name takes its path past the limit, in a
# directory whose path is within it.
home7=$test_dir/home7
base=$home7/.claude/paste-cache
name=${(l:40::f:)segment}
mkdir -p -- $base
(
  cd -- $base
  left=$(( path_max - 20 - ${#base} ))
  while (( left > 201 )); do
    mkdir $segment && cd $segment
    left=$(( left - 201 ))
  done
  if (( left > 1 )); then
    mkdir ${segment[1,left-1]} && cd ${segment[1,left-1]}
  fi
  print -rn -- x >$name
)
deep=($base/**/$name(ND.))
deep_dir=${deep[1]-}
deep_dir=${deep_dir:h}
if (( ${#deep} == 1 && ${#deep[1]} > path_max && ${#deep_dir} < path_max )); then
  run_check HOME=$home7 --bytes
  (( code == 3 )) && [[ -z $out && $err == 'claude-data-disk-check: cannot read ~/.claude/paste-cache/'*/$name ]] ||
    fail "expected exit 3 naming a file whose path is too long, got $code: $out${err[1,200]}"
fi
rm -rf -- $home7

# A missing data directory reports zeros.
run_check CLAUDE_CONFIG_DIR=$home/no-such-dir --bytes
(( code == 0 )) || fail "expected exit 0 without a data directory, got $code"
[[ $out == *'Claude Code data in ~/no-such-dir: directory not found'* ]] ||
  fail "expected a missing-directory note: $out"
expect_kind paste-cache 0 0

# A df that fails, or prints nothing usable, is exit 3.
print -r -- '#!/bin/sh
exit 1' >$fakebin/df
run_check
(( code == 3 )) || fail "expected exit 3 when df fails, got $code"
print -r -- '#!/bin/sh
echo nonsense' >$fakebin/df
run_check
(( code == 3 )) || fail "expected exit 3 when df output has no numbers, got $code"
# Free space below zero, as df reports it while the blocks reserved for the
# superuser are in use, is reported, and it is below any threshold.
cat >$fakebin/df <<'EOF'
#!/bin/sh
printf '%s\n' 'Filesystem 1024-blocks Used Available Capacity Mounted on'
printf '%s\n' 'fixture 1000000 1000005 -5 101% /mnt/fixture'
EOF
run_check --bytes
(( code == 0 )) && [[ $out == 'Home filesystem: -5120 free of 1024000000 (0%)'$'\n'* ]] ||
  fail "expected negative free space to be reported, got $code: $out$err"
run_check --min-free 0
(( code == 1 )) && [[ $out == 'Home filesystem: -5.0 KiB free of 976.6 MiB (0%)'$'\n'* &&
  $err == 'claude-data-disk-check: warning: -5.0 KiB free on the home filesystem, below the 0 B threshold' ]] ||
  fail "expected negative free space to be below a zero threshold, got $code: $out$err"
rm -f -- $fakebin/df

# The platform's own df, against the scratch home.
run_check --min-free 0
(( code == 0 )) || fail "expected exit 0 with the real df, got $code: $err"
[[ $out == 'Home filesystem: '*' free of '*'%)'$'\n'* ]] || fail "unexpected real df line: $out"

print -r -- 'claude-data-disk-check: all checks passed'
