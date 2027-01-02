#!/usr/bin/env zsh
# Check disk-space-warning's systemd user units, ConditionPathExists guard,
# start script, example settings, and chezmoi deployment/platform boundaries.
# Everything runs against scratch directories and a fake systemctl, so this
# test runs on every platform and touches no real unit or home directory.
set -euo pipefail

repo_root=${0:A:h:h}
script=$repo_root/home/private_dot_local/bin/executable_disk-space-warning
units=$repo_root/home/dot_config/systemd/user
service=$units/disk-space-warning.service
timer=$units/disk-space-warning.timer
wants=$units/graphical-session.target.wants/symlink_disk-space-warning.timer
start_template=$repo_root/home/run_onchange_after_start-disk-space-warning.sh.tmpl
example_config=$repo_root/docs/disk-space-warning/config.example.toml
py_tests=$repo_root/tests/test_disk_space_warning.py

test_dir=$(mktemp -d "${TMPDIR:-/tmp}/disk-space-warning.XXXXXX")
test_dir=${test_dir:A}
cleanup() { rm -rf -- "$test_dir" }
trap cleanup EXIT HUP INT TERM

# zsh skips EXIT traps when errexit fires inside a function.
TRAPZERR() {
  if [[ -o errexit ]] && (( ZSH_SUBSHELL == 0 && ${#funcstack} > 1 )); then
    rm -rf -- "$test_dir"
  fi
}

# exit, not return: errexit inside a function skips zsh's EXIT trap.
fail() {
  print -ru2 -- "FAIL: $*"
  exit 1
}

assert_line() {
  local line=$1 file=$2
  grep -Fqx -- "$line" "$file" || fail "missing line in ${file:t}: $line"
}

# The script and example settings parse cleanly, and every example disk passes
# the script's own Disk validation (without writing bytecode into the checkout).
[[ -f $script ]] || fail 'executable_disk-space-warning must exist'
[[ -f $example_config ]] || fail 'docs/disk-space-warning/config.example.toml must exist'
python3 -I -B - "$script" "$example_config" <<'PY'
import ast
import importlib.machinery
import importlib.util
import sys
import tomllib
from pathlib import Path

script_path, example_path = Path(sys.argv[1]), Path(sys.argv[2])
ast.parse(script_path.read_text(encoding="utf-8"), filename=str(script_path))

loader = importlib.machinery.SourceFileLoader("disk_space_warning_mod", str(script_path))
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
loader.exec_module(mod)

example_text = example_path.read_text(encoding="utf-8")
assert "example" in example_text.lower(), "example config must state that values are examples"
settings = tomllib.loads(example_text)
disks = [mod.Disk(table) for table in settings.get("disk", [])]
assert len(disks) >= 2, f"expected at least two example disks, got {len(disks)}"
assert len({disk.name for disk in disks}) == len(disks), "example disk names must be unique"
assert any(disk.percent for disk in disks), "example config must include a percent-used disk"
assert any(not disk.percent for disk in disks), "example config must include a free-space disk"
assert float(settings.get("look_seconds", 60)) > 0, "look_seconds must be positive"
assert 0 < mod.TOTAL_LOOK_LIMIT <= 240, (
    f"TOTAL_LOOK_LIMIT ({mod.TOTAL_LOOK_LIMIT}) must stay well inside TimeoutStartSec=5min"
)
PY

# Systemd service and timer contracts. Both units carry ConditionPathExists= so
# neither runs on a machine without ~/.config/disk-space-warning/config.toml.
expected_condition='ConditionPathExists=%h/.config/disk-space-warning/config.toml'
for line in \
  "$expected_condition" \
  'Type=oneshot' \
  'ExecStart=/usr/bin/python3 -I "%h/.local/bin/disk-space-warning"' \
  'Nice=19' \
  'IOSchedulingClass=idle' \
  'MemoryMax=512M' \
  'TimeoutStartSec=5min' \
  'LogLevelMax=warning'
do
  assert_line "$line" "$service"
done

for line in \
  'PartOf=graphical-session.target' \
  "$expected_condition" \
  'OnCalendar=minutely' \
  'AccuracySec=10s' \
  'WantedBy=graphical-session.target'
do
  assert_line "$line" "$timer"
done

# ConditionPathExists= must sit inside [Unit], before [Service] or [Timer].
for unit in "$service" "$timer"; do
  section=$(awk -v target="$expected_condition" '
    /^\[.*\]$/ { sec = $0; next }
    $0 == target { print sec; exit }
  ' "$unit")
  [[ $section == '[Unit]' ]] || fail "${unit:t} must place ConditionPathExists= in [Unit], found in '${section:-none}'"
done

# A timer is ordered before timers.target by default, so ordering it after
# graphical-session.target can close a cycle when both start together.
! grep -q '^After=' "$timer" || fail 'the timer must not order itself after another unit'
[[ $(<"$wants") == '../disk-space-warning.timer' ]] ||
  fail 'the timer must be enabled under graphical-session.target.wants'
[[ ! -e $units/timers.target.wants/symlink_disk-space-warning.timer ]] ||
  fail 'the timer must not start with timers.target, which a lingering manager reaches at boot'

# Evaluate the extracted ConditionPathExists= directive with real systemd-analyze
# on Linux, using a scratch home so the host home directory is never touched.
if [[ $(uname -s) == Linux ]] && (( $+commands[systemd-analyze] )); then
  cond_home=$test_dir/condition-home
  mkdir -p -- "$cond_home/.config/disk-space-warning"
  for unit in "$service" "$timer"; do
    unit_cond=$(grep -Fx -- "$expected_condition" "$unit")
    expanded=${unit_cond//\%h/$cond_home}
    cond_target=$cond_home/.config/disk-space-warning/config.toml
    rm -f -- "$cond_target"
    if systemd-analyze condition "$expanded" >/dev/null 2>&1; then
      fail "${unit:t}: ConditionPathExists passed without config.toml"
    fi
    ln -s -- "$cond_home/missing-target" "$cond_target"
    if systemd-analyze condition "$expanded" >/dev/null 2>&1; then
      fail "${unit:t}: ConditionPathExists passed for a dangling symlink"
    fi
    rm -f -- "$cond_target"
    print -r -- '# fixture' >"$cond_target"
    systemd-analyze condition "$expanded" >/dev/null 2>&1 ||
      fail "${unit:t}: ConditionPathExists failed after config.toml appeared"
    rm -f -- "$cond_target"
    if systemd-analyze condition "$expanded" >/dev/null 2>&1; then
      fail "${unit:t}: ConditionPathExists passed after config.toml was removed"
    fi
  done
fi

# Start script tests. Inert outside Linux; on Linux it reruns when either unit,
# systemctl, user manager reachability, or config.toml presence changes.
chezmoi_bin=${commands[chezmoi]}
[[ -n $chezmoi_bin ]] || fail 'chezmoi is unavailable on PATH'
scratch_home=$test_dir/home
mkdir -p -- "$scratch_home"
render_start() {
  local os=$1 dest=${2:-$scratch_home}
  HOME=$dest "$chezmoi_bin" -S "$repo_root/home" -D "$dest" execute-template \
    --override-data "{\"chezmoi\":{\"os\":\"$os\"}}" <"$start_template"
}
[[ $(render_start darwin) == $'#!/bin/sh\nexit 0' ]] ||
  fail 'the start script must be inert outside Linux'

sysbin=$test_dir/sysbin
mkdir -p -- "$sysbin"
print -r -- '#!/bin/sh
printf "%s\n" "$*" >>"$SYSTEMCTL_LOG"
case "$*" in
  "--user show-environment") [ -z "${MANAGER_DOWN:-}" ] ;;
  "--user is-active --quiet disk-space-warning.timer") [ -n "${TIMER_ACTIVE:-}" ] ;;
  "--user is-active --quiet graphical-session.target")
    [ -z "${NO_DESKTOP:-}" ] || exit 1
    if [ "${STOP_QUEUED:-}" = completes ] && grep -q "^--user start " "$SYSTEMCTL_LOG"; then
      [ -e "$SYSTEMCTL_LOG.seen" ] && exit 1
      : >"$SYSTEMCTL_LOG.seen"
      exit 0
    fi
    [ -z "${DESKTOP_ENDS:-}" ] && exit 0
    [ -e "$SYSTEMCTL_LOG.ended" ] && exit 1
    : >"$SYSTEMCTL_LOG.ended" ;;
  "--user list-jobs --no-legend graphical-session.target")
    case "${STOP_QUEUED:-}" in
      completes) grep -q "^--user start " "$SYSTEMCTL_LOG" && [ ! -e "$SYSTEMCTL_LOG.seen" ] &&
        : >"$SYSTEMCTL_LOG.seen" && echo "44 graphical-session.target stop waiting" ;;
      now) echo "41 graphical-session.target stop waiting" ;;
      after-start) grep -q "^--user start " "$SYSTEMCTL_LOG" &&
        echo "42 graphical-session.target stop waiting" ;;
      verify) echo "43 graphical-session.target verify-active waiting" ;;
    esac
    exit 0 ;;
esac' >"$sysbin/systemctl"
chmod -- +x "$sysbin/systemctl"
# Shadow chezmoi in sysbin so any invocation under a narrowed PATH must use
# "$chezmoi_bin" (in CI, chezmoi lives only in a private directory outside
# /usr/bin and /bin).
print -r -- '#!/bin/sh
echo "chezmoi must be invoked via its resolved path, not PATH" >&2
exit 127' >"$sysbin/chezmoi"
chmod -- +x "$sysbin/chezmoi"

start_absent=$test_dir/start-absent.sh
PATH=$sysbin:$PATH XDG_RUNTIME_DIR= render_start linux "$scratch_home" >"$start_absent"
for unit in disk-space-warning.service disk-space-warning.timer; do
  digest=$(HOME=$scratch_home "$chezmoi_bin" -S "$repo_root/home" execute-template \
    "{{ include \"dot_config/systemd/user/$unit\" | sha256sum }}")
  grep -Fq -- "$digest" "$start_absent" || fail "the start script must rerun when $unit changes"
done
grep -Fqx -- '# user manager: unreachable' "$start_absent" ||
  fail 'the start script must record an unreachable user manager'
grep -Fqx -- '# config: absent' "$start_absent" ||
  fail 'the start script must record an absent settings file'
/bin/sh -n "$start_absent" || fail 'the rendered start script (absent config) does not parse'

syslog=$test_dir/systemctl.log
integer code=0
run_start() {
  local script_path=$1 dest=$2
  : >"$syslog"
  rm -f -- "$syslog.ended" "$syslog.seen"
  code=0
  HOME=$dest CHEZMOI_DEST_DIR=$dest SYSTEMCTL_LOG=$syslog PATH=$sysbin:/usr/bin:/bin \
    /bin/sh "$script_path" 2>"$test_dir/start.err" || code=$?
}

# Without config.toml: reload units, check timer active state, do not start.
run_start "$start_absent" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") == $'--user show-environment\n--user daemon-reload\n--user is-active --quiet disk-space-warning.timer' &&
     $(<"$test_dir/start.err") == 'disk-space-warning: ~/.config/disk-space-warning/config.toml does not exist; this run did not start disk-space-warning.timer, and creating it and running systemctl --user start disk-space-warning.timer (or the next apply or login) starts it' ]] ||
  fail "start script without config.toml behaved unexpectedly: $code $(<"$syslog") $(<"$test_dir/start.err")"

# Without config.toml when the timer was previously active: reload and stop it.
TIMER_ACTIVE=1 run_start "$start_absent" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") == $'--user show-environment\n--user daemon-reload\n--user is-active --quiet disk-space-warning.timer\n--user stop disk-space-warning.timer' ]] ||
  fail "start script must stop an active timer after config.toml is removed: $code $(<"$syslog")"

# Without config.toml and manager unreachable: skip before reload, noting config.
MANAGER_DOWN=1 run_start "$start_absent" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") == '--user show-environment' &&
     $(<"$test_dir/start.err") == 'disk-space-warning: the user service manager is unreachable; this run did not start disk-space-warning.timer, and the next apply that reaches the user manager once ~/.config/disk-space-warning/config.toml exists starts it' ]] ||
  fail "start script without config and unreachable manager behaved unexpectedly: $code $(<"$test_dir/start.err")"

# Once config.toml appears later: template changes from absent to present so
# chezmoi reruns the script, and running it reloads and starts the timer.
mkdir -p -- "$scratch_home/.config/disk-space-warning"
print -r -- '# machine config' >"$scratch_home/.config/disk-space-warning/config.toml"
start_present=$test_dir/start-present.sh
PATH=$sysbin:$PATH XDG_RUNTIME_DIR= render_start linux "$scratch_home" >"$start_present"
grep -Fqx -- '# config: present' "$start_present" ||
  fail 'the start script must rerun when config.toml appears'
/bin/sh -n "$start_present" || fail 'the rendered start script (present config) does not parse'

run_start "$start_present" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") == $'--user show-environment\n--user daemon-reload\n--user list-jobs --no-legend graphical-session.target\n--user is-active --quiet graphical-session.target\n--user start disk-space-warning.timer\n--user list-jobs --no-legend graphical-session.target\n--user is-active --quiet graphical-session.target' &&
     -z $(<"$test_dir/start.err") ]] ||
  fail "start script with config.toml did not reload and start the timer: $code $(<"$syslog") $(<"$test_dir/start.err")"

DESKTOP_ENDS=1 run_start "$start_present" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") == *$'--user start disk-space-warning.timer\n--user list-jobs --no-legend graphical-session.target\n--user is-active --quiet graphical-session.target\n--user stop disk-space-warning.timer' &&
     $(<"$test_dir/start.err") == 'disk-space-warning: the desktop session ended as the timer started; this run did not start disk-space-warning.timer, and the next login starts it' ]] ||
  fail "start script must stop a timer started as the session ended: $code $(<"$syslog")"

STOP_QUEUED=now run_start "$start_present" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") != *'start disk-space-warning.timer'* &&
     $(<"$test_dir/start.err") == 'disk-space-warning: the desktop session is not running; this run did not start disk-space-warning.timer, and the next login starts it' ]] ||
  fail "start script must not start the timer while a session stop is queued: $code $(<"$syslog")"

STOP_QUEUED=after-start run_start "$start_present" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") == *$'--user start disk-space-warning.timer\n--user list-jobs --no-legend graphical-session.target\n--user stop disk-space-warning.timer' ]] ||
  fail "start script must stop a timer started as a session stop was queued: $code $(<"$syslog")"

STOP_QUEUED=completes run_start "$start_present" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") == *$'--user start disk-space-warning.timer\n--user list-jobs --no-legend graphical-session.target\n--user stop disk-space-warning.timer' ]] ||
  fail "start script must stop a timer whose session stop completes between reads: $code $(<"$syslog")"

STOP_QUEUED=verify run_start "$start_present" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") == *'start disk-space-warning.timer'* &&
     $(<"$syslog") != *'stop disk-space-warning.timer'* && -z $(<"$test_dir/start.err") ]] ||
  fail "non-stop queued job must not stop the timer: $code $(<"$syslog")"

NO_DESKTOP=1 run_start "$start_present" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") != *'start disk-space-warning.timer'* &&
     $(<"$test_dir/start.err") == 'disk-space-warning: the desktop session is not running; this run did not start disk-space-warning.timer, and the next login starts it' ]] ||
  fail "start script must not start the timer without a desktop session: $code $(<"$syslog")"

MANAGER_DOWN=1 run_start "$start_present" "$scratch_home"
(( code == 0 )) &&
  [[ $(<"$syslog") == '--user show-environment' &&
     $(<"$test_dir/start.err") == 'disk-space-warning: the user service manager is unreachable; this run did not start disk-space-warning.timer, and the next apply that reaches the user manager starts it' ]] ||
  fail "start script must skip when the user manager is unreachable: $code $(<"$test_dir/start.err")"

mkdir -p -- "$test_dir/no-systemctl"
code=0
HOME=$scratch_home CHEZMOI_DEST_DIR=$scratch_home PATH=$test_dir/no-systemctl \
  /bin/sh "$start_present" 2>"$test_dir/start.err" || code=$?
(( code == 0 )) &&
  [[ $(<"$test_dir/start.err") == 'disk-space-warning: systemctl is unavailable on PATH; this run did not start disk-space-warning.timer, and the next apply that reaches the user manager starts it' ]] ||
  fail "start script must skip without systemctl: $code $(<"$test_dir/start.err")"

runtime_dir=$test_dir/runtime
mkdir -p -- "$runtime_dir/systemd"
: >"$runtime_dir/systemd/private"
reachable=$test_dir/start-reachable.sh
PATH=$sysbin:$PATH XDG_RUNTIME_DIR=$runtime_dir render_start linux "$scratch_home" >"$reachable"
grep -Fqx -- '# user manager: reachable' "$reachable" ||
  fail 'the start script must record a reachable user manager'
MANAGER_DOWN=1 run_start "$reachable" "$scratch_home"
(( code != 0 )) && grep -Fq 'the next apply will retry' "$test_dir/start.err" ||
  fail "start script must fail when an expected reachable user manager does not answer: $code"

# Chezmoi deployment boundary: Linux deploys the executable, units, wants link,
# and start script; macOS deploys none of them; and ~/.config/disk-space-warning/config.toml
# is never managed on either platform.
deploy_source=$test_dir/deploy-source
deploy_home=$test_dir/deploy-home
deploy_config=$test_dir/chezmoi.toml
mkdir -p -- \
  "$deploy_source/private_dot_local/bin" \
  "$deploy_source/dot_config/systemd/user/graphical-session.target.wants" \
  "$deploy_source/dot_config/disk-space-warning" \
  "$deploy_home/.config/disk-space-warning"
cp -- "$script" "$deploy_source/private_dot_local/bin/"
cp -- "$service" "$timer" "$deploy_source/dot_config/systemd/user/"
cp -- "$wants" "$deploy_source/dot_config/systemd/user/graphical-session.target.wants/"
cp -- "$start_template" "$deploy_source/"
print -r -- '# would-be managed config must be ignored' \
  >"$deploy_source/dot_config/disk-space-warning/config.toml"
print -r -- '# machine-local unmanaged config' \
  >"$deploy_home/.config/disk-space-warning/config.toml"
: >"$deploy_config"

for os in linux darwin; do
  HOME=$deploy_home "$chezmoi_bin" -S "$repo_root/home" execute-template \
    --override-data "{\"chezmoi\":{\"os\":\"$os\"}}" \
    <"$repo_root/home/.chezmoiignore" >"$deploy_source/.chezmoiignore"
  managed=$(
    HOME=$deploy_home "$chezmoi_bin" -S "$deploy_source" -D "$deploy_home" \
      --config "$deploy_config" --override-data "{\"chezmoi\":{\"os\":\"$os\"}}" managed
  )
  ! print -r -- "$managed" | grep -Fqx -- '.config/disk-space-warning/config.toml' ||
    fail "$os must never manage .config/disk-space-warning/config.toml"
  for target in \
    '.local/bin/disk-space-warning' \
    '.config/systemd/user/disk-space-warning.service' \
    '.config/systemd/user/disk-space-warning.timer' \
    '.config/systemd/user/graphical-session.target.wants/disk-space-warning.timer' \
    'start-disk-space-warning.sh'
  do
    if [[ $os == linux ]]; then
      print -r -- "$managed" | grep -Fqx -- "$target" ||
        fail "Linux must manage $target"
    else
      ! print -r -- "$managed" | grep -Fqx -- "$target" ||
        fail "macOS must not manage $target"
    fi
  done
done

# Apply on Linux (with a stub systemctl that records no error) and confirm the
# installed executable mode, wants symlink, and untouched machine-local config.
HOME=$deploy_home "$chezmoi_bin" -S "$repo_root/home" execute-template \
  --override-data '{"chezmoi":{"os":"linux"}}' \
  <"$repo_root/home/.chezmoiignore" >"$deploy_source/.chezmoiignore"
: >"$syslog"
HOME=$deploy_home XDG_CACHE_HOME=$test_dir/cache XDG_CONFIG_HOME=$deploy_home/.config \
  XDG_STATE_HOME=$test_dir/state XDG_RUNTIME_DIR= SYSTEMCTL_LOG=$syslog \
  PATH=$sysbin:/usr/bin:/bin \
  "$chezmoi_bin" -S "$deploy_source" -D "$deploy_home" --config "$deploy_config" \
    --cache "$test_dir/cache" --persistent-state "$test_dir/state.boltdb" \
    --no-tty --override-data '{"chezmoi":{"os":"linux"}}' apply --force
[[ -x $deploy_home/.local/bin/disk-space-warning ]] ||
  fail 'chezmoi did not install executable ~/.local/bin/disk-space-warning'
[[ -L $deploy_home/.config/systemd/user/graphical-session.target.wants/disk-space-warning.timer &&
   $(readlink -- "$deploy_home/.config/systemd/user/graphical-session.target.wants/disk-space-warning.timer") == '../disk-space-warning.timer' ]] ||
  fail 'chezmoi did not install graphical-session.target.wants/disk-space-warning.timer symlink'
[[ $(<"$deploy_home/.config/disk-space-warning/config.toml") == '# machine-local unmanaged config' ]] ||
  fail 'chezmoi modified the unmanaged ~/.config/disk-space-warning/config.toml'

# Verify that when unshare fails, test_disk_space_warning.py skips namespace
# tests visibly and exits 0 (tested with a failing unshare stub so this holds
# on every host, including when run as root without the suite's own marker).
fail_unshare_bin=$test_dir/fail-unshare
mkdir -p -- "$fail_unshare_bin"
print -r -- '#!/bin/sh
echo "unshare: unshare failed: Operation not permitted" >&2
exit 1' >"$fail_unshare_bin/unshare"
chmod -- +x "$fail_unshare_bin/unshare"
code=0
skip_out=$(cd -- "$repo_root" && env -u _DISK_SPACE_WARNING_IN_USERNS \
  PATH="$fail_unshare_bin:$PATH" \
  python3 -B -m unittest -v tests.test_disk_space_warning 2>&1) || code=$?
(( code == 0 )) || fail "test_disk_space_warning.py must exit 0 when unshare fails (got $code): $skip_out"
grep -Fq 'SKIP: disk-space-warning namespace tests skipped:' <<<"$skip_out" ||
  fail "test_disk_space_warning.py did not print a clear skip notice: $skip_out"

print -r -- 'disk-space-warning: all checks passed'
