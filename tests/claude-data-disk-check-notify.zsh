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
chmod -- +x $bindir/claude-data-disk-check-notify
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
  chmod -- +x $bindir/claude-data-disk-check
}

# A fake notify-send. A call that succeeds records one argument per line. Each
# call is counted; the first $NOTIFY_FAILS calls fail, and so does every call
# when NOTIFY_RC is non-zero.
calls_log=$test_dir/calls.log
write_fake_notify() {
  cat >$fakebin/notify-send <<EOF
#!/bin/sh
echo call >>${(q)calls_log}
calls=\$(wc -l <${(q)calls_log})
[ "\$calls" -le "\${NOTIFY_FAILS:-0}" ] && exit 1
[ "\${NOTIFY_RC:-0}" -eq 0 ] || exit "\$NOTIFY_RC"
printf '%s\n' "\$@" >>${(q)notify_log}
EOF
  chmod -- +x $fakebin/notify-send
}
# Retries wait no time in tests.
export CLAUDE_DATA_NOTIFY_INTERVAL=0

integer code calls
out= err=
run_notifier() {
  local stdout_file=$test_dir/stdout stderr_file=$test_dir/stderr
  rm -f -- $notify_log $args_log $calls_log
  code=0
  PATH=$fakebin:$PATH $bindir/claude-data-disk-check-notify "$@" \
    >$stdout_file 2>$stderr_file || code=$?
  out=$(<$stdout_file)
  err=$(<$stderr_file)
  calls=0
  if [[ -f $calls_log ]]; then calls=$(wc -l <$calls_log); fi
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

# A failed check that still found free space below the threshold: its status,
# and the low-space notification, naming the failure too, retried like any
# warning; exit 4 when it cannot be shown.
both=$'claude-data-disk-check: cannot read ~/.claude/projects\nclaude-data-disk-check: warning: 1.0 GiB free on the home filesystem, below the 46.6 GiB threshold'
NOTIFY_FAILS=1 FAKE_RC=3 FAKE_OUT= FAKE_ERR=$both run_notifier
(( code == 3 && calls == 2 )) &&
  [[ $err == "$both"$'\nclaude-data-disk-check-notify: notify-send failed; cannot show: Low disk space for Claude Code data' ]] ||
  fail "expected exit 3 after a retried warning, got $code, $calls calls: $err"
expect_notification 'Low disk space for Claude Code data' \
  '1.0 GiB free on the home filesystem, below the 46.6 GiB threshold. The check also failed: cannot read ~/.claude/projects. See journalctl --user -u claude-data-disk-check.'
CLAUDE_DATA_NOTIFY_ATTEMPTS=2 NOTIFY_RC=1 FAKE_RC=3 FAKE_OUT= FAKE_ERR=$both run_notifier
(( code == 4 && calls == 2 )) || fail "expected exit 4 for an unshown warning after a failure, got $code, $calls calls"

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

# A warning whose notification fails at first, as before the desktop's
# notification service is up, is retried and shown once.
NOTIFY_FAILS=2 FAKE_RC=1 FAKE_OUT= FAKE_ERR=$warning run_notifier
(( code == 1 && calls == 3 )) ||
  fail "expected the warning shown on the third try, got $code after $calls calls"
expect_notification 'Low disk space for Claude Code data' \
  '1.0 GiB free on the home filesystem, below the 46.6 GiB threshold. Run claude-data-disk-check to see what takes the space.'

# A warning that cannot be shown after every attempt is exit 4, so the unit
# fails.
failed_line='claude-data-disk-check-notify: notify-send failed; cannot show: Low disk space for Claude Code data'
CLAUDE_DATA_NOTIFY_ATTEMPTS=3 NOTIFY_RC=1 FAKE_RC=1 FAKE_OUT= FAKE_ERR=$warning run_notifier
(( code == 4 && calls == 3 )) &&
  [[ $err == "$warning"$'\n'"$failed_line"$'\n'"$failed_line"$'\n'"$failed_line" ]] ||
  fail "expected exit 4 after three tries, got $code after $calls calls: $err"
[[ -z $(notified) ]] || fail "a failed notification must not be recorded: $(notified)"

# The default is ten attempts.
NOTIFY_RC=1 FAKE_RC=1 FAKE_OUT= FAKE_ERR=$warning run_notifier
(( code == 4 && calls == 10 )) || fail "expected ten tries by default, got $code after $calls calls"

# A failure is shown once, not retried, and keeps the check's status when it
# cannot be shown.
NOTIFY_RC=1 FAKE_RC=3 FAKE_OUT= FAKE_ERR='claude-data-disk-check: cannot read ~/x' run_notifier
(( code == 3 && calls == 1 )) || fail "expected exit 3 after one try, got $code after $calls calls"

# A notifier reached by a path with .. after a link runs the check beside
# the file the system reaches, not the one that dropping .. as text would name.
mkdir -p -- $test_dir/far/deep $test_dir/far/bin
cp -- $notifier $test_dir/far/bin/claude-data-disk-check-notify
chmod -- +x $test_dir/far/bin/claude-data-disk-check-notify
print -r -- '#!/bin/sh
echo the check beside the notifier' >$test_dir/far/bin/claude-data-disk-check
chmod -- +x $test_dir/far/bin/claude-data-disk-check
ln -s -- $test_dir/far/deep $test_dir/via
code=0
out=$(FAKE_RC=0 FAKE_OUT='the check the text names' PATH=$fakebin:$PATH \
  $test_dir/via/../bin/claude-data-disk-check-notify 2>&1) || code=$?
(( code == 0 )) && [[ $out == 'the check beside the notifier' ]] ||
  fail "expected the check beside the notifier the system reaches, got $code: $out"
rm -rf -- $test_dir/far $test_dir/via

# Without notify-send on PATH, a warning is exit 4. PATH then holds only zsh,
# which the scripts' shebang lines find through env.
nonotify=$test_dir/nonotify
mkdir -p -- $nonotify
ln -s -- ${commands[zsh]} $nonotify/zsh
code=0
FAKE_RC=1 FAKE_ERR=$warning PATH=$nonotify $bindir/claude-data-disk-check-notify \
  >/dev/null 2>$test_dir/stderr || code=$?
(( code == 4 )) && [[ $(<$test_dir/stderr) == "$warning"$'\n''claude-data-disk-check-notify: notify-send not found; cannot show: Low disk space for Claude Code data' ]] ||
  fail "expected one try and exit 4 without notify-send, got $code: $(<$test_dir/stderr)"

# The real check, below the service's 50 GB threshold, as a fake df reports it.
cp -- $real_check $bindir/claude-data-disk-check
chmod -- +x $bindir/claude-data-disk-check
home=$test_dir/home
mkdir -p -- $home/.claude
cat >$fakebin/df <<'EOF'
#!/bin/sh
printf '%s\n' 'Filesystem 1024-blocks Used Available Capacity Mounted on'
printf '%s\n' 'fixture 100000000 99000000 1000000 99% /mnt/fixture'
EOF
chmod -- +x $fakebin/df
HOME=$home run_notifier --min-free 50000000000
(( code == 1 )) || fail "expected the real check to warn, got $code: $err"
expect_notification 'Low disk space for Claude Code data' \
  '976.6 MiB free on the home filesystem, below the 46.6 GiB threshold. Run claude-data-disk-check to see what takes the space.'
rm -f -- $fakebin/df

# The service runs the notifier with the 50 GB threshold in bytes, treats the
# warning as success, and the timer runs it daily with the desktop session and
# catches up missed runs at the next login.
service=$units/claude-data-disk-check.service
timer=$units/claude-data-disk-check.timer
wants=$units/graphical-session.target.wants/symlink_claude-data-disk-check.timer
grep -Fqx -- 'ExecStart="%h/.local/bin/claude-data-disk-check-notify" --min-free 50000000000' $service ||
  fail 'the service must run the notifier with --min-free 50000000000'
grep -Fqx -- 'Type=oneshot' $service || fail 'the service must be oneshot'
grep -Fqx -- 'SuccessExitStatus=1' $service || fail 'the service must treat the warning as success'
grep -Fqx -- 'OnCalendar=daily' $timer || fail 'the timer must run daily'
grep -Fqx -- 'Persistent=true' $timer || fail 'the timer must catch up missed runs'
grep -Fqx -- 'PartOf=graphical-session.target' $timer || fail 'the timer must stop with the desktop session'
# A timer is ordered before timers.target by default, so ordering it after
# the session target can close a cycle when both start together.
! grep -q '^After=' $timer || fail 'the timer must not order itself after another unit'
grep -Fqx -- 'WantedBy=graphical-session.target' $timer ||
  fail 'the timer must be wanted by graphical-session.target'
[[ $(<$wants) == '../claude-data-disk-check.timer' ]] ||
  fail 'the timer must be enabled under graphical-session.target.wants'
[[ ! -e $units/timers.target.wants/symlink_claude-data-disk-check.timer ]] ||
  fail 'the timer must not start with timers.target, which a lingering manager reaches at boot'

# The script chezmoi runs after an apply: inert outside Linux. On Linux it
# reruns when either unit changes, reloads the units, and starts the timer
# while the desktop session runs.
start_template=$repo_root/home/run_onchange_after_start-claude-data-disk-check.sh.tmpl
render_start() {
  chezmoi -S "$repo_root/home" execute-template \
    --override-data "{\"chezmoi\":{\"os\":\"$1\"}}" <$start_template
}
[[ $(render_start darwin) == $'#!/bin/sh\nexit 0' ]] || fail 'the start script must be inert outside Linux'
sysbin=$test_dir/sysbin
mkdir -p -- $sysbin
print -r -- '#!/bin/sh
printf "%s\n" "$*" >>"$SYSTEMCTL_LOG"
case "$*" in
  "--user show-environment") [ -z "${MANAGER_DOWN:-}" ] ;;
  "--user is-active --quiet graphical-session.target")
    [ -z "${NO_DESKTOP:-}" ] || exit 1
    if [ "${STOP_QUEUED:-}" = completes ] && grep -q "^--user start " "$SYSTEMCTL_LOG"; then
      [ -e "$SYSTEMCTL_LOG.seen" ] && exit 1
      : >"$SYSTEMCTL_LOG.seen"
      exit 0
    fi
    # DESKTOP_ENDS: the session is up for the first check and gone after it.
    [ -z "${DESKTOP_ENDS:-}" ] && exit 0
    [ -e "$SYSTEMCTL_LOG.ended" ] && exit 1
    : >"$SYSTEMCTL_LOG.ended" ;;
  "--user list-jobs --no-legend graphical-session.target")
    # STOP_QUEUED: a job on the session target, as systemctl lists it, queued
    # from the start (now), only once the timer has started (after-start), or
    # a job that is not a stop (verify). With completes, a stop queued before
    # the start completes between the first and second query after it: the
    # first sees it queued and the target active, later ones see neither.
    case "${STOP_QUEUED:-}" in
      completes) grep -q "^--user start " "$SYSTEMCTL_LOG" && [ ! -e "$SYSTEMCTL_LOG.seen" ] &&
        : >"$SYSTEMCTL_LOG.seen" && echo "44 graphical-session.target stop waiting" ;;
      now) echo "41 graphical-session.target stop waiting" ;;
      after-start) grep -q "^--user start " "$SYSTEMCTL_LOG" &&
        echo "42 graphical-session.target stop waiting" ;;
      verify) echo "43 graphical-session.target verify-active waiting" ;;
    esac
    exit 0 ;;
esac' >$sysbin/systemctl
chmod -- +x $sysbin/systemctl
start_script=$test_dir/start.sh
PATH=$sysbin:$PATH XDG_RUNTIME_DIR= render_start linux >$start_script
for unit in claude-data-disk-check.service claude-data-disk-check.timer; do
  digest=$(chezmoi -S "$repo_root/home" execute-template \
    "{{ include \"dot_config/systemd/user/$unit\" | sha256sum }}")
  grep -Fq -- $digest $start_script || fail "the start script must rerun when $unit changes"
done
grep -Fqx -- '# user manager: unreachable' $start_script ||
  fail 'the start script must record an unreachable user manager'
/bin/sh -n $start_script || fail 'the rendered start script does not parse'
syslog=$test_dir/systemctl.log
run_start() {
  : >$syslog
  rm -f -- $syslog.ended $syslog.seen
  code=0
  SYSTEMCTL_LOG=$syslog PATH=$sysbin:/usr/bin:/bin /bin/sh "$@" 2>$test_dir/start.err || code=$?
}
run_start $start_script
(( code == 0 )) && [[ $(<$syslog) == $'--user show-environment\n--user daemon-reload\n--user list-jobs --no-legend graphical-session.target\n--user is-active --quiet graphical-session.target\n--user start claude-data-disk-check.timer\n--user list-jobs --no-legend graphical-session.target\n--user is-active --quiet graphical-session.target' ]] ||
  fail "the start script did not reload the units and start the timer: $code $(<$syslog)"
# A session that ends between the check and the start: the timer is stopped
# again, since PartOf acts only on a session stop queued after the start.
rm -f -- $syslog.ended
DESKTOP_ENDS=1 run_start $start_script
(( code == 0 )) && [[ $(<$syslog) == *$'--user start claude-data-disk-check.timer\n--user list-jobs --no-legend graphical-session.target\n--user is-active --quiet graphical-session.target\n--user stop claude-data-disk-check.timer' &&
  $(<$test_dir/start.err) == 'claude-data-disk-check: the desktop session ended as the timer started; this run did not start claude-data-disk-check.timer, and the next login starts it' ]] ||
  fail "the start script must stop a timer started as the session ended: $code $(<$syslog) $(<$test_dir/start.err)"
# A session whose stop is queued is still active until the units ordered after
# it stop. A stop queued before the check: the timer is not started. One queued
# after the check and before the start: the timer is stopped again. A queued
# job that is not a stop does not count.
STOP_QUEUED=now run_start $start_script
(( code == 0 )) && [[ $(<$syslog) != *'start claude-data-disk-check.timer'* &&
  $(<$test_dir/start.err) == 'claude-data-disk-check: the desktop session is not running; this run did not start claude-data-disk-check.timer, and the next login starts it' ]] ||
  fail "the start script must not start the timer while a session stop is queued: $code $(<$syslog) $(<$test_dir/start.err)"
STOP_QUEUED=after-start run_start $start_script
(( code == 0 )) && [[ $(<$syslog) == *$'--user start claude-data-disk-check.timer\n--user list-jobs --no-legend graphical-session.target\n--user stop claude-data-disk-check.timer' &&
  $(<$test_dir/start.err) == 'claude-data-disk-check: the desktop session ended as the timer started; this run did not start claude-data-disk-check.timer, and the next login starts it' ]] ||
  fail "the start script must stop a timer started as a session stop was queued: $code $(<$syslog) $(<$test_dir/start.err)"
# A stop queued before the start that completes between the two reads after
# it: the jobs are read first, so the stop is seen, and the timer is stopped.
STOP_QUEUED=completes run_start $start_script
(( code == 0 )) && [[ $(<$syslog) == *$'--user start claude-data-disk-check.timer\n--user list-jobs --no-legend graphical-session.target\n--user stop claude-data-disk-check.timer' &&
  $(<$test_dir/start.err) == 'claude-data-disk-check: the desktop session ended as the timer started; this run did not start claude-data-disk-check.timer, and the next login starts it' ]] ||
  fail "the start script must stop a timer whose session stop completes between the reads: $code $(<$syslog) $(<$test_dir/start.err)"
STOP_QUEUED=verify run_start $start_script
(( code == 0 )) && [[ $(<$syslog) == *'start claude-data-disk-check.timer'* &&
  $(<$syslog) != *'stop claude-data-disk-check.timer'* && -z $(<$test_dir/start.err) ]] ||
  fail "a queued job that is not a stop must not count as the session ending: $code $(<$syslog) $(<$test_dir/start.err)"
# Each skip names what starts the timer instead: after the reload, the next
# login; before it, only a later apply, because the manager has not read the
# units or the link that enables the timer.
NO_DESKTOP=1 run_start $start_script
(( code == 0 )) && [[ $(<$syslog) != *'start claude-data-disk-check.timer'* &&
  $(<$test_dir/start.err) == 'claude-data-disk-check: the desktop session is not running; this run did not start claude-data-disk-check.timer, and the next login starts it' ]] ||
  fail "the start script must not start the timer without a desktop session: $code $(<$syslog) $(<$test_dir/start.err)"
MANAGER_DOWN=1 run_start $start_script
(( code == 0 )) && [[ $(<$syslog) == '--user show-environment' &&
  $(<$test_dir/start.err) == 'claude-data-disk-check: the user service manager is unreachable; this run did not start claude-data-disk-check.timer, and the next apply that reaches the user manager starts it' ]] ||
  fail "the start script must skip when the user manager is unreachable: $code $(<$syslog) $(<$test_dir/start.err)"
mkdir -p -- $test_dir/no-systemctl
code=0
PATH=$test_dir/no-systemctl /bin/sh $start_script 2>$test_dir/start.err || code=$?
(( code == 0 )) &&
  [[ $(<$test_dir/start.err) == 'claude-data-disk-check: systemctl is unavailable on PATH; this run did not start claude-data-disk-check.timer, and the next apply that reaches the user manager starts it' ]] ||
  fail "the start script must skip without systemctl: $code $(<$test_dir/start.err)"
runtime_dir=$test_dir/runtime
mkdir -p -- $runtime_dir/systemd
: >$runtime_dir/systemd/private
reachable=$test_dir/start-reachable.sh
PATH=$sysbin:$PATH XDG_RUNTIME_DIR=$runtime_dir render_start linux >$reachable
grep -Fqx -- '# user manager: reachable' $reachable ||
  fail 'the start script must record a reachable user manager'
MANAGER_DOWN=1 run_start $reachable
(( code != 0 )) && grep -Fq 'the next apply will retry' $test_dir/start.err ||
  fail "the start script must fail when the expected user manager does not answer: $code"

print -r -- 'claude-data-disk-check-notify: all checks passed'
