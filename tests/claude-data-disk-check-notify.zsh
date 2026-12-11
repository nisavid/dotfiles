#!/usr/bin/env zsh
# Check claude-data-disk-check-notify, which the daily user timer runs, and the
# units that run it. A fake check and a fake notify-send stand in for the real
# ones; one case runs the real check against an empty scratch home with a fake
# df. No real home data is read and no real notification is sent.
set -euo pipefail

repo_root=${0:A:h:h}
unset CLAUDE_CONFIG_DIR CLAUDE_DATA_MIN_FREE
notifier=$repo_root/home/private_dot_local/bin/executable_claude-data-disk-check-notify
real_check=$repo_root/home/private_dot_local/bin/executable_claude-data-disk-check
units=$repo_root/home/dot_config/systemd/user
test_dir=$(mktemp -d "${TMPDIR:-/tmp}/claude-data-disk-check-notify.XXXXXX")
test_dir=${test_dir:A}
cleanup() { rm -rf -- "$test_dir" }
trap cleanup EXIT HUP INT TERM

# exit, not return: errexit inside a function skips zsh's EXIT trap.
fail() {
  print -ru2 -- "FAIL: $*"
  exit 1
}

# The notifier runs the check that sits beside it, as both deploy to
# ~/.local/bin.
bindir=$test_dir/bin
fakebin=$test_dir/fakebin
mkdir -p -- $bindir $fakebin
cp -- $notifier $bindir/claude-data-disk-check-notify
chmod +x -- $bindir/claude-data-disk-check-notify
notify_log=$test_dir/notify.log
args_log=$test_dir/args.log

# A fake check: exit $FAKE_RC, print $FAKE_OUT and $FAKE_ERR, record the args.
write_fake_check() {
  cat >$bindir/claude-data-disk-check <<EOF
#!/usr/bin/env zsh
print -rl -- "\$@" >${(q)args_log}
[[ -n \${FAKE_OUT-} ]] && print -r -- "\$FAKE_OUT"
[[ -n \${FAKE_ERR-} ]] && print -ru2 -- "\$FAKE_ERR"
exit \${FAKE_RC:-0}
EOF
  chmod +x -- $bindir/claude-data-disk-check
}

# A fake notify-send that records one argument per line, then exits with
# $NOTIFY_RC.
write_fake_notify() {
  cat >$fakebin/notify-send <<EOF
#!/bin/sh
printf '%s\n' "\$@" >>${(q)notify_log}
exit \${NOTIFY_RC:-0}
EOF
  chmod +x -- $fakebin/notify-send
}

integer code
out= err=
run_notifier() {
  local stdout_file=$test_dir/stdout stderr_file=$test_dir/stderr
  rm -f -- $notify_log $args_log
  code=0
  PATH=$fakebin:$PATH $bindir/claude-data-disk-check-notify "$@" \
    >$stdout_file 2>$stderr_file || code=$?
  out=$(<$stdout_file)
  err=$(<$stderr_file)
}

notified() {
  [[ -f $notify_log ]] && print -r -- "$(<$notify_log)"
}

expect_notification() {
  local title=$1 body=$2 expected
  expected=$(printf '%s\n' '--app-name=Claude Code disk check' --urgency=critical -- "$title" "$body")
  [[ $(notified) == "$expected" ]] ||
    fail "expected notification '$title' / '$body', got: $(notified)"
}

write_fake_check
write_fake_notify

# A passing check: its output passes through, its arguments reach it, and no
# notification is sent.
FAKE_RC=0 FAKE_OUT='Home filesystem: fine' FAKE_ERR= run_notifier --min-free 50000000000
(( code == 0 )) && [[ $out == 'Home filesystem: fine' && -z $err ]] ||
  fail "expected a quiet pass, got $code: $out$err"
[[ $(<$args_log) == $'--min-free\n50000000000' ]] || fail "arguments not passed through: $(<$args_log)"
[[ -z $(notified) ]] || fail "a pass must not notify: $(notified)"

# A low-space warning: exit 1, the warning kept on stderr, and one notification.
warning='claude-data-disk-check: warning: 1.0 GiB free on the home filesystem, below the 46.6 GiB threshold'
FAKE_RC=1 FAKE_OUT='Home filesystem: low' FAKE_ERR=$warning run_notifier
(( code == 1 )) && [[ $out == 'Home filesystem: low' && $err == "$warning" ]] ||
  fail "expected exit 1 with the warning, got $code: $out$err"
expect_notification 'Low disk space for Claude Code data' \
  '1.0 GiB free on the home filesystem, below the 46.6 GiB threshold. Run claude-data-disk-check to see what takes the space.'

# A failed check: its status, and a failure notification naming the cause.
FAKE_RC=3 FAKE_OUT= FAKE_ERR='claude-data-disk-check: cannot read ~/.claude/projects' run_notifier
(( code == 3 )) && [[ $err == 'claude-data-disk-check: cannot read ~/.claude/projects' ]] ||
  fail "expected exit 3, got $code: $err"
expect_notification 'Claude Code disk check failed' \
  'cannot read ~/.claude/projects. See journalctl --user -u claude-data-disk-check.'

# A usage error names its first line, not the help hint after it.
FAKE_RC=2 FAKE_OUT= FAKE_ERR=$'claude-data-disk-check: unknown argument: -x\nTry \'claude-data-disk-check --help\'.' run_notifier
(( code == 2 )) || fail "expected exit 2, got $code"
expect_notification 'Claude Code disk check failed' \
  'unknown argument: -x. See journalctl --user -u claude-data-disk-check.'

# A failure with nothing on stderr still notifies, with the status.
FAKE_RC=3 FAKE_OUT= FAKE_ERR= run_notifier
(( code == 3 )) || fail "expected exit 3, got $code"
expect_notification 'Claude Code disk check failed' \
  'exited with status 3. See journalctl --user -u claude-data-disk-check.'

# A check killed by a signal is a failure too.
cat >$bindir/claude-data-disk-check <<'EOF'
#!/usr/bin/env zsh
kill -TERM $$
EOF
run_notifier
(( code == 128 + 15 )) || fail "expected exit 143 for a killed check, got $code"
[[ $(notified) == *$'\nClaude Code disk check failed\n'* ]] ||
  fail "a killed check must notify: $(notified)"

# A missing check is a failure, not a pass.
rm -f -- $bindir/claude-data-disk-check
run_notifier
(( code != 0 && code != 1 )) || fail "a missing check must fail, got $code"
[[ $(notified) == *$'\nClaude Code disk check failed\n'* ]] ||
  fail "a missing check must notify: $(notified)"
write_fake_check

# A warning that cannot be shown is exit 4, so the unit fails.
NOTIFY_RC=1 FAKE_RC=1 FAKE_OUT= FAKE_ERR=$warning run_notifier
(( code == 4 )) && [[ $err == "$warning"$'\n''claude-data-disk-check-notify: notify-send failed; cannot show: Low disk space for Claude Code data' ]] ||
  fail "expected exit 4 when notify-send fails, got $code: $err"

# A failure that cannot be shown keeps the check's status.
NOTIFY_RC=1 FAKE_RC=3 FAKE_OUT= FAKE_ERR='claude-data-disk-check: cannot read ~/x' run_notifier
(( code == 3 )) || fail "expected exit 3 when notify-send fails on a failure, got $code"

# Without notify-send on PATH, a warning is exit 4. PATH then holds only zsh,
# which the scripts' shebang lines find through env.
nonotify=$test_dir/nonotify
mkdir -p -- $nonotify
ln -s -- ${commands[zsh]} $nonotify/zsh
code=0
FAKE_RC=1 FAKE_ERR=$warning PATH=$nonotify $bindir/claude-data-disk-check-notify \
  >/dev/null 2>$test_dir/stderr || code=$?
(( code == 4 )) && [[ $(<$test_dir/stderr) == *'notify-send not found; cannot show: Low disk space for Claude Code data' ]] ||
  fail "expected exit 4 without notify-send, got $code: $(<$test_dir/stderr)"

# The real check, below the service's 50 GB threshold, as a fake df reports it.
cp -- $real_check $bindir/claude-data-disk-check
chmod +x -- $bindir/claude-data-disk-check
home=$test_dir/home
mkdir -p -- $home/.claude
cat >$fakebin/df <<'EOF'
#!/bin/sh
printf '%s\n' 'Filesystem 1024-blocks Used Available Capacity Mounted on'
printf '%s\n' 'fixture 100000000 99000000 1000000 99% /mnt/fixture'
EOF
chmod +x -- $fakebin/df
HOME=$home run_notifier --min-free 50000000000
(( code == 1 )) || fail "expected the real check to warn, got $code: $err"
expect_notification 'Low disk space for Claude Code data' \
  '976.6 MiB free on the home filesystem, below the 46.6 GiB threshold. Run claude-data-disk-check to see what takes the space.'
rm -f -- $fakebin/df

# The service runs the notifier with the 50 GB threshold in bytes, treats the
# warning as success, and the timer runs it daily and catches up after downtime.
service=$units/claude-data-disk-check.service
timer=$units/claude-data-disk-check.timer
wants=$units/timers.target.wants/symlink_claude-data-disk-check.timer
grep -Fqx -- 'ExecStart="%h/.local/bin/claude-data-disk-check-notify" --min-free 50000000000' $service ||
  fail 'the service must run the notifier with --min-free 50000000000'
grep -Fqx -- 'Type=oneshot' $service || fail 'the service must be oneshot'
grep -Fqx -- 'SuccessExitStatus=1' $service || fail 'the service must treat the warning as success'
grep -Fqx -- 'OnCalendar=daily' $timer || fail 'the timer must run daily'
grep -Fqx -- 'Persistent=true' $timer || fail 'the timer must catch up missed runs'
grep -Fqx -- 'WantedBy=timers.target' $timer || fail 'the timer must be wanted by timers.target'
[[ $(<$wants) == '../claude-data-disk-check.timer' ]] || fail 'the timer must be enabled under timers.target.wants'

print -r -- 'claude-data-disk-check-notify: all checks passed'
