#!/usr/bin/env zsh
emulate -L zsh
setopt errexit nounset pipefail

repo_root=${0:A:h:h}
ignore_template=$repo_root/home/.chezmoiignore
workflow=$repo_root/.github/workflows/platform-portability.yml
# The workflow runs these test groups; they hold the test commands.
test_groups=$repo_root/scripts/ci-test-group
test_root=$(mktemp -d "${TMPDIR:-/tmp}/platform-portability.XXXXXX")
trap 'rm -rf -- "$test_root"' EXIT HUP INT TERM

# zsh skips EXIT traps when errexit fires inside a function.
TRAPZERR() {
  if [[ -o errexit ]] && (( ZSH_SUBSHELL == 0 && ${#funcstack} > 1 )); then
    rm -rf -- "$test_root"
  fi
}

# exit, not return: errexit inside a function skips zsh's EXIT trap.
fail() {
  print -u2 -r -- "FAIL: $*"
  exit 1
}

mode_of() {
  case "$(uname -s)" in
    Darwin) stat -f '%Lp' "$1" ;;
    Linux) stat -c '%a' -- "$1" ;;
    *) fail "unsupported test platform: $(uname -s)" ;;
  esac
}

assert_line() {
  local line=$1 file=$2
  grep -Fqx -- "$line" "$file" || fail "missing ignore entry: $line"
}

# Print one top-level block of a workflow, without blank lines.
workflow_block() {
  awk -v block="$2:" '
    $0 == block { in_block = 1; next }
    in_block && /^[^[:space:]]/ { exit }
    in_block && NF { print }
  ' "$1"
}

# Print one step's `run: |` script with its YAML indentation removed.
workflow_step_run() {
  awk -v step="- name: $2" -v job="${3:-}" '
    function indent(s) { match(s, /^ */); return RLENGTH }
    job && /^  [[:alnum:]_-]+:$/ { in_job = ($0 == "  " job ":") }
    job && !in_job { next }
    !in_step && substr($0, indent($0) + 1) == step {
      in_step = 1; step_indent = indent($0); next
    }
    in_step && !in_run && /^ *run: \|$/ { in_run = 1; run_indent = indent($0); next }
    in_step && !in_run && /^ *- name: / && indent($0) == step_indent { exit }
    in_run {
      if ($0 ~ /^ *$/) next
      if (indent($0) <= run_indent) exit
      sub(/^ +/, ""); print
    }
  ' "$1"
}

zsh -f "$repo_root/tests/helpers/check-required-ci-workflow.zsh" "$workflow"

# Dispatch skips both checkout and Cocogitto. Its no-op needs a truthful check name.
manual_commit_name="\${{ github.event_name == 'workflow_dispatch' && 'Conventional commit check omitted' || 'check conventional commit compliance' }}"
grep -Fxq -- "    name: $manual_commit_name" "$workflow" ||
  fail 'manual dispatch must identify the omitted commit check'

# Branch protection matches the two required checks by job name. Those names
# belong to the entry workflow alone. The conventional gate has a separate
# display name on a portability-only dispatch.
other_workflows=("$repo_root"/.github/workflows/*.(yml|yaml)(N))
other_workflows=(${other_workflows:#$workflow})
for gate_name in 'Conventional commits gate' 'Platform portability gate' 'All gates'; do
  display_name=$gate_name
  if [[ $gate_name == 'Conventional commits gate' ]]; then
    display_name="\${{ github.event_name == 'workflow_dispatch' && 'Portability-only dispatch' || 'Conventional commits gate' }}"
  fi
  (( $(grep -cFx -- "    name: $display_name" "$workflow" || true) == 1 )) ||
    fail "the entry workflow must name one '$gate_name' job"
done
# Reserve each branch-required name even when a second job quotes it or
# embeds it in a display-name expression.
for gate_name in 'Conventional commits gate' 'Platform portability gate'; do
  (( $(grep -cF -- "$gate_name" "$workflow") == 1 )) ||
    fail "the entry workflow must use '$gate_name' exactly once"
  if grep -Fn -- "$gate_name" "${other_workflows[@]}" /dev/null; then
    fail "only the entry workflow may use the check name '$gate_name'"
  fi
done
if grep -En '^[[:space:]]+gate-passed:' "${other_workflows[@]}" /dev/null; then
  fail 'only the entry workflow may post the gate-passed comment'
fi

# Exercise each gate's shell step with the dependency results Actions supplies.
for gate_job in conventional-commits portability required; do
  gate_command=$(workflow_step_run "$workflow" 'Check required job results' "$gate_job")
  [[ -n $gate_command ]] || fail "$gate_job has no gate step"
  for results in success success,success; do
    NEEDS_RESULTS=$results sh -e -c "$gate_command" >/dev/null ||
      fail "$gate_job rejects successful dependencies"
  done
  for result in failure cancelled skipped ''; do
    for results in "$result" "success,$result" "$result,success"; do
      if NEEDS_RESULTS=$results sh -e -c "$gate_command" >/dev/null; then
        fail "$gate_job accepts dependency results '$results'"
      fi
    done
  done
done

# Linux uses the workflow's pinned downloads and normal runner user.
linux_install=$(workflow_step_run "$workflow" 'Install Linux dependencies')
linux_packages=$(
  awk '
    /apt-get -qq install -y/ { installing = 1 }
    installing { more = /\\$/; sub(/\\$/, ""); print; if (!more) exit }
  ' <<<"$linux_install"
)
linux_install_words=(${=linux_packages})
for package in acl bat ca-certificates curl dbus-daemon dbus-tests gcc git jq libc6-dev libglib2.0-bin openssh-client procps psmisc python3 ripgrep systemd util-linux zsh; do
  (( ${linux_install_words[(Ie)$package]} )) ||
    fail "Actions does not install the Linux runtime dependency $package"
done
for linux_pin in \
  'archive=chezmoi_${CHEZMOI_VERSION}_linux_amd64.tar.gz' \
  'age_archive=age-v${AGE_VERSION}-linux-amd64.tar.gz' \
  'age_digest=bdc69c09cbdd6cf8b1f333d372a1f58247b3a33146406333e30c0f26e8f51377' \
  '6ea2040ecc0e82d3dac604289e100b0157afefcd94ebb818e5f6e31655156d34' \
  'aab924fd522efd06f1c5f3b93a243864fc453132c94b2dc49f1371b528a4b967' \
  'https://github.com/astral-sh/uv/releases/download/0.11.32/$uv_archive' \
  'AGE_TOOLING_ARCHIVE=%s' \
  'AGE_TOOLING_ARCHIVE_SHA256=%s' \
  '"$RUNNER_TEMP/age/age-inspect"' \
  'rclone_version=1.75.2' \
  'rclone_archive=rclone-v${rclone_version}-linux-amd64.zip' \
  'https://downloads.rclone.org/v${rclone_version}/$rclone_archive' \
  '349ac8fba6ff65d6247043f1750cdcb518ec5d500ef91463a10d37c0ccdf3702' \
  '"$rclone_package" | sha256sum --check' \
  'python3 -m zipfile -e "$rclone_package" "$RUNNER_TEMP/rclone"' \
  'sudo install -m 0755' \
  '"$RUNNER_TEMP/rclone/rclone-v${rclone_version}-linux-amd64/rclone" /usr/bin/rclone' \
  'rclone_output=$(/usr/bin/rclone version)' \
  'test "${rclone_output%%$'"'"'\n'"'"'*}" = "rclone v1.75.2"'
do
  [[ $linux_install == *$linux_pin* ]] ||
    fail "Actions is missing the pinned Linux tooling contract: $linux_pin"
done
grep -Fq \
  "python3 -m unittest discover -s tests/agent_equipment -t . -p 'test_*.py'" \
  "$test_groups" ||
  fail 'platform test groups do not discover production agent-equipment tests'
grep -Fqx \
  '  python3 -m unittest tests.test_proton_drive_desktop tests.test_proton_drive_desktop_deployment' \
  "$test_groups" || \
  fail 'platform test groups do not run both desktop suites'
expected_pyrefly_type_gate=$(
  print -rl -- \
    '  uvx --from pyrefly==1.2.0 pyrefly check \' \
    '    --preset strict \' \
    '    --min-severity warn \' \
    '    --search-path home/private_dot_local/lib/agent-equipment \' \
    '    --progress-bar no \' \
    '    --summary=full \' \
    '    home/private_dot_local/lib/agent-equipment/agent_equipment \' \
    '    home/private_dot_local/bin/executable_agent-equipment'
)
workflow_type_gate=$(
  awk '
    /uvx --from (mypy|pyrefly)==/ { in_gate = 1 }
    in_gate { print }
    in_gate && /home\/private_dot_local\/bin\/executable_agent-equipment/ { exit }
  ' "$test_groups"
)
[[ $workflow_type_gate == "$expected_pyrefly_type_gate" ]] ||
  fail 'platform test groups do not run the exact pinned Pyrefly gate'
! grep -Fq 'mypy' "$workflow" "$test_groups" ||
  fail 'platform CI still runs the superseded Mypy gate'
grep -Fq \
  'home/private_dot_local/bin/executable_agent-equipment' \
  "$test_groups" ||
  fail 'platform test groups do not statically type-check the installed launcher'
workflow_path_filter_pattern='^[[:space:]]+paths(-ignore)?:'
! grep -Eq "$workflow_path_filter_pattern" "$workflow" ||
  fail 'platform workflow does not run the privacy gate for every change'
for filtered_trigger in '    paths:' '    paths-ignore:'; do
  print -r -- "$filtered_trigger" | grep -Eq "$workflow_path_filter_pattern" ||
    fail "platform workflow path-filter guard missed: $filtered_trigger"
done
grep -Fq \
  'python3 scripts/privacy-scan --root . --require-age-manifest' \
  "$test_groups" ||
  fail 'platform test groups do not enforce the age-envelope manifest'
required_age_modules=$(
  awk '
    /REQUIRE_AGE_TOOLING=1/ { required = 1; next }
    required && /python3 -m unittest/ { print; required = 0 }
  ' "$test_groups"
)
[[ $required_age_modules == *'tests/test_agent_equipment_public_data.py'* ]] ||
  fail 'platform test groups may skip public-data age-inspect coverage'
[[ $required_age_modules == *'tests/test_privacy_age_envelopes.py'* ]] ||
  fail 'platform test groups may skip age-envelope tooling coverage'
grep -Fq -- \
  '--base-uri "file://$PWD/docs/agent-equipment/adapter-contract-v1.schema.json"' \
  "$test_groups" ||
  fail 'platform test groups do not anchor adapter schema references to the local file'

age_boundary_workflow=$repo_root/.github/workflows/privacy-age-integrity.yml
# The privacy scan also reads ignored files, and bytecode embeds this checkout's
# absolute path, so the imports below must not cache bytecode in the tree.
# Isolated mode ignores PYTHONDONTWRITEBYTECODE; -B still applies.
bytecode_caches() {
  print -rl -- "$repo_root"/**/__pycache__(N/)
}
bytecode_caches_before=$(bytecode_caches)
admission_activation_marker=$(
  cd "$repo_root"
  python3 -I -B -c 'import sys
sys.path.insert(0, ".")
from scripts.privacy_age_integrity_gate import ADMISSION_ACTIVATION_MARKER
sys.stdout.buffer.write(ADMISSION_ACTIVATION_MARKER.rstrip(b"\r\n"))'
) || fail 'cannot derive the age admission activation marker'
grep -Fxq -- "$admission_activation_marker" \
  "$age_boundary_workflow" ||
  fail 'age boundary is missing the admission activation sentinel'
untrusted_head_execution_pattern='^[[:space:]]*((uses|working-directory):[[:space:]]*(\./)?untrusted-head(/|$)|(run:[[:space:]]*)?(\./)?untrusted-head/|(run:[[:space:]]*)?.*((cd|source)[[:space:]]+|\.[[:space:]]+)([^[:space:]]*/)?untrusted-head(/|[[:space:]]|$)|(run:[[:space:]]*)?.*(^|[^[:alnum:]_])(python[0-9.]*|bash|sh|zsh|ruby|perl|node|npm|npx|make)([[:space:]]|$).*untrusted-head/|(run:[[:space:]]*)?.*(&&|\|\||;)[[:space:]]*(\./)?untrusted-head/)'
grep -Fq '  pull_request_target:' "$age_boundary_workflow" ||
  fail 'age boundary does not execute from the trusted base event'
grep -Fq '          path: trusted-base' "$age_boundary_workflow" ||
  fail 'age boundary does not isolate the trusted base checkout'
grep -Fq '          path: untrusted-head' "$age_boundary_workflow" ||
  fail 'age boundary does not isolate the candidate data checkout'
grep -Fq 'python3 -I trusted-base/scripts/privacy_age_integrity_gate.py' \
  "$age_boundary_workflow" ||
  fail 'age boundary does not execute the trusted transition verifier'
grep -Fq 'require_trusted_executable' "$age_boundary_workflow" ||
  fail 'age boundary does not validate trusted verifier file kinds and modes'
grep -Fq 'PRIVACY_REPOSITORY: ${{ github.repository }}' \
  "$age_boundary_workflow" ||
  fail 'age boundary does not bind the repository identity'
grep -Fq 'python3 -I - "$GITHUB_EVENT_PATH"' "$age_boundary_workflow" ||
  fail 'age boundary does not extract the pull-request body from the trusted event'
grep -Fq -- '--admission-body "$RUNNER_TEMP/privacy-age-admission-body"' \
  "$age_boundary_workflow" ||
  fail 'age boundary does not pass the bounded admission body'
grep -Fq -- \
  '--allowed-signers trusted-base/.github/age-admission/allowed_signers' \
  "$age_boundary_workflow" ||
  fail 'age boundary does not use the trusted signer configuration'
grep -Fq -- '--repository "$PRIVACY_REPOSITORY"' "$age_boundary_workflow" ||
  fail 'age boundary does not bind admission to the repository'
grep -Fq 'python3 -I trusted-base/scripts/privacy-scan' "$age_boundary_workflow" ||
  fail 'age boundary does not execute the trusted privacy scanner'
grep -Fq 'REVIEWED_BOOTSTRAP_MANIFEST' "$repo_root/docs/ENCRYPTION.md" ||
  fail 'bootstrap runbook does not require a detached reviewed manifest'
grep -Fq 'test "$tree_digest" = "$manifest_tree_digest"' \
  "$repo_root/docs/ENCRYPTION.md" ||
  fail 'bootstrap runbook does not enforce the reviewed tree digest'
grep -Fq 'AGE_TOOLING_DIRECTORY: ${{ runner.temp }}/age-bin' "$age_boundary_workflow" ||
  fail 'age boundary does not bind scanning to the checksum-verified parser directory'
! grep -Eq \
  "$untrusted_head_execution_pattern" \
  "$age_boundary_workflow" ||
  fail 'age boundary executes candidate code'
for unsafe_line in \
  'run: cd untrusted-head && ./scripts/privacy-scan' \
  'run: cd /tmp/work/untrusted-head && ./scripts/privacy-scan' \
  'run: source untrusted-head/scripts/privacy-scan' \
  'run: . untrusted-head/scripts/privacy-scan' \
  'run: python3 untrusted-head/scripts/privacy-scan' \
  'run: /usr/bin/python3.12 untrusted-head/scripts/privacy-scan' \
  'run: printf ready && untrusted-head/scripts/privacy-scan'; do
  print -r -- "$unsafe_line" | grep -Eq "$untrusted_head_execution_pattern" ||
    fail "age boundary execution guard missed: $unsafe_line"
done
for safe_line in \
  'run: echo cpython3 untrusted-head/data' \
  'run: echo shell untrusted-head/data'; do
  ! print -r -- "$safe_line" | grep -Eq "$untrusted_head_execution_pattern" ||
    fail "age boundary execution guard overmatched: $safe_line"
done
[[ -x "$repo_root/scripts/create-age-admission-receipt" ]] ||
  fail 'age admission receipt command is not executable'
[[ -x "$repo_root/scripts/run-trusted-age-admission" ]] ||
  fail 'trusted age admission wrapper is not executable'
[[ -f "$repo_root/.github/age-admission/allowed_signers" ]] ||
  fail 'age admission allowed-signers configuration is missing'
admission_signer_pattern=$(
  cd "$repo_root"
  python3 -I -B -c 'import re, sys
sys.path.insert(0, ".")
from scripts.privacy_age_admission import ADMISSION_NAMESPACE, ADMISSION_PRINCIPAL
# Escape only the extended-regex metacharacters: re.escape also escapes "-",
# which GNU grep 3.8 or newer warns about as a stray backslash.
def ere_escape(text):
    return re.sub(r"([][\\.^$*+?(){}|])", r"\\\1", text)
print(
    "^"
    + ere_escape(ADMISSION_PRINCIPAL)
    + " namespaces=\""
    + ere_escape(ADMISSION_NAMESPACE)
    + "\" ssh-[a-z0-9-]+ [A-Za-z0-9+/=]+( .*)?$"
)'
) || fail 'cannot derive the age admission signer pattern'
[[ $(bytecode_caches) == "$bytecode_caches_before" ]] ||
  fail 'age admission derivations cached bytecode in the checkout'
grep -Eq -- "$admission_signer_pattern" \
  "$repo_root/.github/age-admission/allowed_signers" ||
  fail 'age admission allowed-signers configuration lacks the owner principal'

runbook_workflow=$repo_root/.github/workflows/hindsight-cutover-runbook.yml
expected_runbook_triggers=$(
  print -rl -- \
    '  pull_request:' \
    '    paths:' \
    '      - .github/workflows/hindsight-cutover-runbook.yml' \
    '      - home/.chezmoidata/hindsight.toml' \
    '      - scripts/hindsight-control-plane-cutover.zsh' \
    '      - tests/hindsight-cutover-runbook.zsh' \
    '  push:' \
    '    branches:' \
    '      - main'
)
[[ $(workflow_block "$runbook_workflow" on) == "$expected_runbook_triggers" ]] ||
  fail 'runbook workflow does not run for its inputs on pull requests and on main'
[[ $(workflow_block "$runbook_workflow" permissions) == '  contents: read' ]] ||
  fail 'runbook workflow does not restrict its token to reading contents'
grep -Fq 'runs-on: macos-15' "$runbook_workflow" ||
  fail 'runbook workflow does not run on macos-15'
grep -Fq 'repository: nisavid/agents' "$runbook_workflow" ||
  fail 'runbook workflow does not check out the public agents repository'
grep -Fq 'ref: ${{ steps.pin.outputs.release-commit }}' "$runbook_workflow" ||
  fail 'runbook workflow does not check out agents at the validated pin'
[[ $(grep -c 'uses: actions/checkout@' "$runbook_workflow") == \
  $(grep -c 'persist-credentials: false' "$runbook_workflow") ]] ||
  fail 'runbook workflow persists checkout credentials'
grep -Fq 'HINDSIGHT_AGENTS_ROOT: ${{ github.workspace }}/agents' "$runbook_workflow" ||
  fail 'runbook workflow does not point the suite at the pinned agents checkout'
grep -Fq 'run: zsh tests/hindsight-cutover-runbook.zsh' "$runbook_workflow" ||
  fail 'runbook workflow does not run the cutover runbook suite'

runbook_pin_step=$test_root/runbook-pin-step.bash
workflow_step_run "$runbook_workflow" 'Read the Hindsight release pin' \
  >"$runbook_pin_step"
grep -Fq 'home/.chezmoidata/hindsight.toml' "$runbook_pin_step" ||
  fail 'runbook workflow does not read the Hindsight release pin'

# Run the extracted pin step against a hindsight.toml with the given body.
runbook_pin() {
  local case_root=$test_root/runbook-pin/$1 body=$2
  mkdir -p -- "$case_root/home/.chezmoidata"
  print -r -- "$body" >"$case_root/home/.chezmoidata/hindsight.toml"
  : >"$case_root/output"
  (cd -- "$case_root" && GITHUB_OUTPUT=$case_root/output bash "$runbook_pin_step") \
    >/dev/null 2>&1
}

fixture_pin=0123456789abcdef0123456789abcdef01234567
runbook_pin valid $'[hindsight]\nreleaseCommit = "'$fixture_pin$'"' ||
  fail 'runbook workflow rejected a 40-character release pin'
[[ $(<"$test_root/runbook-pin/valid/output") == "release-commit=$fixture_pin" ]] ||
  fail 'runbook workflow did not publish the validated release pin'
typeset -A invalid_runbook_pins=(
  short 'releaseCommit = "0123456789abcdef0123456789abcdef0123456"'
  long 'releaseCommit = "0123456789abcdef0123456789abcdef012345678"'
  uppercase 'releaseCommit = "0123456789ABCDEF0123456789abcdef01234567"'
  branch 'releaseCommit = "main"'
  missing 'releaseVersion = "2026.07.23+0123456"'
  duplicate "releaseCommit = \"$fixture_pin\""$'\n'"releaseCommit = \"$fixture_pin\""
)
for invalid_name invalid_body in "${(@kv)invalid_runbook_pins}"; do
  if runbook_pin "$invalid_name" "$invalid_body"; then
    fail "runbook workflow accepted an invalid release pin: $invalid_name"
  fi
  [[ ! -s $test_root/runbook-pin/$invalid_name/output ]] ||
    fail "runbook workflow published an invalid release pin: $invalid_name"
done
(cd -- "$repo_root" &&
  GITHUB_OUTPUT=$test_root/runbook-pin/repository.output bash "$runbook_pin_step") \
  >/dev/null 2>&1 ||
  fail 'the Hindsight release pin is not a 40-character commit SHA'

runbook_verify_step=$test_root/runbook-verify-step.bash
workflow_step_run "$runbook_workflow" 'Verify the agents checkout matches the pin' \
  >"$runbook_verify_step"
runbook_verify_root=$test_root/runbook-verify
mkdir -p -- "$runbook_verify_root/agents"

# Keep the agents fixture independent of the caller's Git configuration.
runbook_git() {
  GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
    git -C "$runbook_verify_root/agents" "$@"
}

# Run the extracted verification step against the fixture for one pin.
runbook_verify() {
  (cd -- "$runbook_verify_root" &&
    GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 RELEASE_COMMIT=$1 \
      bash "$runbook_verify_step") >/dev/null 2>&1
}

runbook_git -c init.defaultBranch=main init -q
print -r -- fixture >"$runbook_verify_root/agents/README"
runbook_git add README
runbook_git -c user.name=fixture -c user.email=fixture@example.invalid \
  commit -q -m fixture
runbook_head=$(runbook_git rev-parse HEAD)
runbook_verify "$runbook_head" ||
  fail 'runbook workflow rejected a clean agents checkout at the pin'
if runbook_verify "${runbook_head//?/0}"; then
  fail 'runbook workflow accepted an agents checkout away from the pin'
fi
print -r -- untracked >"$runbook_verify_root/agents/untracked"
if runbook_verify "$runbook_head"; then
  fail 'runbook workflow accepted a dirty agents checkout'
fi
rm -- "$runbook_verify_root/agents/untracked"
print -r -- 'not an index' >"$runbook_verify_root/agents/.git/index"
[[ $(runbook_git rev-parse HEAD) == "$runbook_head" ]] ||
  fail 'agents fixture lost HEAD with a corrupt index'
if runbook_verify "$runbook_head"; then
  fail 'runbook workflow treated a failed status check as clean'
fi

daybreak_binding_template=$repo_root/home/dot_agents/private_daybreak-account-bindings.md.tmpl
daybreak_encryption_doc=$repo_root/docs/ENCRYPTION.md
grep -Fq '{{ include ".private-daybreak-account-bindings.md.age" | decrypt -}}' \
  "$daybreak_binding_template" ||
  fail 'private Daybreak account bindings do not render from the encrypted catalog'
[[ "$(chezmoi -S "$repo_root/home" target-path "$daybreak_binding_template")" == \
  "$HOME/.agents/daybreak-account-bindings.md" ]] ||
  fail 'private Daybreak account bindings do not target the shared agent home'
grep -Fq 'home/.private-daybreak-account-bindings.md.age' "$daybreak_encryption_doc" ||
  fail 'encryption policy does not register the private Daybreak catalog'
grep -Fq 'mode-`0600` `~/.agents/daybreak-account-bindings.md` target' "$daybreak_encryption_doc" ||
  fail 'encryption policy does not authorize the private Daybreak target and mode'
grep -Fq \
  'Catalogs with an explicit target listed above may render only to that documented mode-restricted path.' \
  "$daybreak_encryption_doc" ||
  fail 'encryption policy does not bound the persistent catalog exception'
grep -Fq '`chezmoi apply` does not prune a private target' "$daybreak_encryption_doc" ||
  fail 'encryption policy does not document stale-target rollback'
grep -Fq 'set -eu' "$daybreak_encryption_doc" ||
  fail 'encryption policy does not fail closed before exact-target cleanup'
grep -Fq 'refusing exact-target cleanup' "$daybreak_encryption_doc" ||
  fail 'encryption policy does not reject an unsafe exact-target precondition'
grep -Fq 'parent="${target:h}"' "$daybreak_encryption_doc" ||
  fail 'encryption policy does not bind cleanup to the expected parent'
grep -Fq 'unexpected owner or mode' "$daybreak_encryption_doc" ||
  fail 'encryption policy does not reject an unexpected owner or mode'
grep -Fq 'Perform that exact-target cleanup before removing or reverting the encrypted' \
  "$daybreak_encryption_doc" ||
  fail 'encryption policy does not order target cleanup before source rollback'

daybreak_mode_root=$test_root/daybreak-bindings
daybreak_mode_home=$daybreak_mode_root/home
daybreak_mode_source=$daybreak_mode_root/source
daybreak_mode_target=$daybreak_mode_home/.agents/daybreak-account-bindings.md
mkdir -p -- \
  "$daybreak_mode_root/cache" \
  "$daybreak_mode_root/config" \
  "$daybreak_mode_home" \
  "$daybreak_mode_source/dot_agents" \
  "$daybreak_mode_root/state"
print -r -- 'private binding fixture' > \
  "$daybreak_mode_source/dot_agents/private_daybreak-account-bindings.md.tmpl"
HOME="$daybreak_mode_home" \
  XDG_CACHE_HOME="$daybreak_mode_root/cache" \
  XDG_CONFIG_HOME="$daybreak_mode_root/config" \
  XDG_STATE_HOME="$daybreak_mode_root/state" \
  chezmoi --source "$daybreak_mode_source" --destination "$daybreak_mode_home" \
    apply --parent-dirs "$daybreak_mode_target"
[[ "$(mode_of "$daybreak_mode_target")" == 600 ]] ||
  fail 'rendered private Daybreak account bindings do not have mode 0600'
rm -- "$daybreak_mode_source/dot_agents/private_daybreak-account-bindings.md.tmpl"
if HOME="$daybreak_mode_home" \
  XDG_CACHE_HOME="$daybreak_mode_root/cache" \
  XDG_CONFIG_HOME="$daybreak_mode_root/config" \
  XDG_STATE_HOME="$daybreak_mode_root/state" \
  chezmoi --source "$daybreak_mode_source" --destination "$daybreak_mode_home" \
    apply --parent-dirs "$daybreak_mode_target" >/dev/null 2>&1; then
  fail 'source removal unexpectedly made stale Daybreak target apply cleanly'
fi
[[ -f "$daybreak_mode_target" && ! -L "$daybreak_mode_target" ]] ||
  fail 'source removal unexpectedly pruned or replaced stale Daybreak target'
[[ "$(mode_of "$daybreak_mode_target")" == 600 ]] ||
  fail 'stale Daybreak target mode changed before authorized cleanup'
rm -- "$daybreak_mode_target"
mv -- "$daybreak_mode_home/.agents" "$daybreak_mode_root/agents-real"
ln -s -- "$daybreak_mode_root/agents-real" "$daybreak_mode_home/.agents"
if [[ -d "${daybreak_mode_target:h}" && ! -L "${daybreak_mode_target:h}" ]]; then
  fail 'exact-target Daybreak rollback guard accepted a symlinked parent'
fi
rm -- "$daybreak_mode_home/.agents"
mv -- "$daybreak_mode_root/agents-real" "$daybreak_mode_home/.agents"
[[ ! -e "$daybreak_mode_target" && ! -L "$daybreak_mode_target" ]] ||
  fail 'exact-target Daybreak rollback did not remove the stale target'
print -r -- 'sentinel' > "$daybreak_mode_root/sentinel"
ln -s -- "$daybreak_mode_root/sentinel" "$daybreak_mode_target"
if [[ -f "$daybreak_mode_target" && ! -L "$daybreak_mode_target" ]]; then
  rm -- "$daybreak_mode_target"
  fail 'exact-target Daybreak rollback guard accepted a symlink'
fi
[[ -L "$daybreak_mode_target" ]] ||
  fail 'symlink precondition fixture was not created'
rm -- "$daybreak_mode_target"

chezmoi -S "$repo_root/home" execute-template \
  --override-data '{"chezmoi":{"os":"linux"}}' \
  <"$ignore_template" >"$test_root/linux-ignore"
chezmoi -S "$repo_root/home" execute-template \
  --override-data '{"chezmoi":{"os":"darwin"}}' \
  <"$ignore_template" >"$test_root/darwin-ignore"

typeset -a retired_patterns=(
  '.agents/skills/hindsight-*'
  '.config/hindsight-*'
  '.hindsight*'
  '.local/bin/hindsight-*'
  '.local/lib/hindsight-*'
)

for pattern in $retired_patterns; do
  assert_line "$pattern" "$test_root/linux-ignore"
  assert_line "$pattern" "$test_root/darwin-ignore"
done

typeset -a linux_only_patterns=(
  '.docker'
  '.local/libexec'
  'Library'
)

for pattern in $linux_only_patterns; do
  assert_line "$pattern" "$test_root/linux-ignore"
  ! grep -Fqx -- "$pattern" "$test_root/darwin-ignore" ||
    fail "Darwin unexpectedly ignores $pattern"
done

typeset -a darwin_only_patterns=(
  '.config/claude-display2-sway'
  '.config/environment.d/98-proton-pass.conf'
  '.config/pacman/build-bin'
  '.config/pacman/makepkg.conf'
  '.config/systemd'
  '.local/bin/claude-data-disk-check-notify'
  '.local/bin/claude-display2-link'
  '.local/bin/cmake'
  '.local/bin/github-rate-limit'
  '.local/bin/makepkg'
  '.local/bin/memory-telemetry'
  '.local/bin/ninja'
  '.local/bin/proton-drive-desktop'
  '.local/bin/standing-resource-admission'
  '.local/lib/builds-slice'
  'enable-claude-display2-sway.sh'
  'start-claude-data-disk-check.sh'
)

for pattern in $darwin_only_patterns; do
  assert_line "$pattern" "$test_root/darwin-ignore"
  ! grep -Fqx -- "$pattern" "$test_root/linux-ignore" ||
    fail "Linux unexpectedly ignores $pattern"
done

# The build-tool shims deploy only on Linux, but their behavior test runs them
# against fake systemd and build-tool binaries, so it runs on every platform.
zsh -f "$repo_root/tests/build-memory-guards.zsh" ||
  fail 'build-tool shim behavior test failed'

# makepkg.conf prepends pacman/build-bin when the bun link exists, so builds
# and children that inherit PATH use Arch's Bun without bypassing the cmake and
# ninja guards. Children started by zsh, fish, or a login bash rebuild PATH and
# can still get the Vite+ copy.
makepkg_conf=$repo_root/home/dot_config/pacman/makepkg.conf
for makepkg_tool in bun bunx; do
  makepkg_link=$repo_root/home/dot_config/pacman/build-bin/symlink_$makepkg_tool
  [[ -f $makepkg_link && ! -L $makepkg_link && $(<"$makepkg_link") == "/usr/bin/$makepkg_tool" ]] ||
    fail "pacman/build-bin/symlink_$makepkg_tool must hold /usr/bin/$makepkg_tool"
done

makepkg_root=$test_root/makepkg-bun
makepkg_config=$makepkg_root/config
makepkg_build_bin=$makepkg_config/pacman/build-bin
makepkg_home_build_bin=$makepkg_root/home/.config/pacman/build-bin
makepkg_colon_config=$makepkg_root/config:colon
makepkg_colon_build_bin=$makepkg_colon_config/pacman/build-bin
makepkg_rel_config=rel-config
makepkg_rel_build_bin=$makepkg_root/$makepkg_rel_config/pacman/build-bin
makepkg_guards=$makepkg_root/guards
makepkg_user_bin=$makepkg_root/user-bin
makepkg_sys_bin=$makepkg_root/sys-bin
mkdir -p -- "$makepkg_build_bin" "$makepkg_home_build_bin" \
  "$makepkg_colon_build_bin" "$makepkg_rel_build_bin" \
  "$makepkg_guards" "$makepkg_user_bin" "$makepkg_sys_bin"
for makepkg_fake in \
  "$makepkg_guards/cmake" "$makepkg_guards/ninja" \
  "$makepkg_user_bin/bun" "$makepkg_user_bin/bunx" \
  "$makepkg_sys_bin/bun" "$makepkg_sys_bin/bunx" \
  "$makepkg_sys_bin/cmake" "$makepkg_sys_bin/ninja"; do
  print -r -- '#!/bin/sh' >"$makepkg_fake"
  chmod 700 "$makepkg_fake"
done
ln -s -- "$makepkg_sys_bin/bun" "$makepkg_build_bin/bun"
ln -s -- "$makepkg_sys_bin/bunx" "$makepkg_build_bin/bunx"
ln -s -- "$makepkg_sys_bin/bun" "$makepkg_home_build_bin/bun"
ln -s -- "$makepkg_sys_bin/bunx" "$makepkg_home_build_bin/bunx"
ln -s -- "$makepkg_sys_bin/bun" "$makepkg_colon_build_bin/bun"
ln -s -- "$makepkg_sys_bin/bunx" "$makepkg_colon_build_bin/bunx"
ln -s -- "$makepkg_sys_bin/bun" "$makepkg_rel_build_bin/bun"
ln -s -- "$makepkg_sys_bin/bunx" "$makepkg_rel_build_bin/bunx"

bash_bin=${commands[bash]}
chmod_bin=${commands[chmod]}
makepkg_path=$makepkg_guards:$makepkg_user_bin:$makepkg_sys_bin
check_makepkg_bun() {
  local desc=$1 want_bun=$2 want_bunx=$3 want_path=$4 xdg_mode=${5:-set}
  local actual expected
  actual=$(
    unset BASH_ENV XDG_CONFIG_HOME
    case $xdg_mode in
      set) export XDG_CONFIG_HOME=$makepkg_config ;;
      unset) ;;
      colon) export XDG_CONFIG_HOME=$makepkg_colon_config ;;
      relative)
        cd -- "$makepkg_root" >/dev/null || exit 10
        export XDG_CONFIG_HOME=$makepkg_rel_config
        ;;
      *) exit 8 ;;
    esac
    HOME=$makepkg_root/home PATH=$makepkg_path \
      "$bash_bin" --noprofile --norc -c '
        source "$1" || exit 9
        printf "%s\n" \
          "$(command -v bun)" \
          "$("$BASH" --noprofile --norc -c "command -v bun")" \
          "$(command -v bunx)" \
          "$("$BASH" --noprofile --norc -c "command -v bunx")" \
          "$(command -v cmake)" \
          "$(command -v ninja)" \
          "$PATH"
      ' _ "$makepkg_conf"
  ) || fail "makepkg.conf failed to source ($desc)"
  expected=$(
    print -rl -- \
      "$want_bun" "$want_bun" \
      "$want_bunx" "$want_bunx" \
      "$makepkg_guards/cmake" "$makepkg_guards/ninja" \
      "$want_path"
  )
  [[ $actual == "$expected" ]] ||
    fail "makepkg.conf PATH resolution mismatch ($desc)"
}

check_makepkg_bun 'with build-bin/bun' \
  "$makepkg_build_bin/bun" "$makepkg_build_bin/bunx" "$makepkg_build_bin:$makepkg_path"
check_makepkg_bun 'with XDG_CONFIG_HOME unset' \
  "$makepkg_home_build_bin/bun" "$makepkg_home_build_bin/bunx" \
  "$makepkg_home_build_bin:$makepkg_path" unset
check_makepkg_bun 'with colon in XDG_CONFIG_HOME' \
  "$makepkg_user_bin/bun" "$makepkg_user_bin/bunx" "$makepkg_path" colon
check_makepkg_bun 'with relative XDG_CONFIG_HOME' \
  "$makepkg_user_bin/bun" "$makepkg_user_bin/bunx" "$makepkg_path" relative
rm -- "$makepkg_sys_bin/bunx"
[[ -L $makepkg_build_bin/bunx && ! -e $makepkg_build_bin/bunx ]] ||
  fail 'dangling bunx fixture was not created'
check_makepkg_bun 'with dangling build-bin/bunx' \
  "$makepkg_build_bin/bun" "$makepkg_user_bin/bunx" "$makepkg_build_bin:$makepkg_path"
rm -- "$makepkg_sys_bin/bun"
[[ -L $makepkg_build_bin/bun && ! -e $makepkg_build_bin/bun ]] ||
  fail 'dangling bun fixture was not created'
check_makepkg_bun 'with dangling build-bin/bun' \
  "$makepkg_user_bin/bun" "$makepkg_user_bin/bunx" "$makepkg_build_bin:$makepkg_path"

makepkg_late_actual=$(
  unset BASH_ENV
  HOME=$makepkg_root/home XDG_CONFIG_HOME=$makepkg_config PATH=$makepkg_path \
    "$bash_bin" --noprofile --norc -c '
      source "$1" || exit 9
      command -v bun || exit 10
      "$BASH" --noprofile --norc -c "command -v bun" || exit 11
      command -v bunx || exit 12
      "$BASH" --noprofile --norc -c "command -v bunx" || exit 13
      printf "%s\n" "$PATH"
      for tool in bun bunx; do
        printf "%s\n" "#!/bin/sh" >"$2/$tool" || exit 14
        "$3" 700 "$2/$tool" || exit 15
      done
      command -v bun || exit 16
      "$BASH" --noprofile --norc -c "command -v bun" || exit 17
      command -v bunx || exit 18
      "$BASH" --noprofile --norc -c "command -v bunx" || exit 19
      command -v cmake || exit 20
      command -v ninja || exit 21
      printf "%s\n" "$PATH"
    ' _ "$makepkg_conf" "$makepkg_sys_bin" "$chmod_bin"
) || fail 'makepkg.conf late-target check failed'
makepkg_late_expected=$(
  print -rl -- \
    "$makepkg_user_bin/bun" "$makepkg_user_bin/bun" \
    "$makepkg_user_bin/bunx" "$makepkg_user_bin/bunx" \
    "$makepkg_build_bin:$makepkg_path" \
    "$makepkg_build_bin/bun" "$makepkg_build_bin/bun" \
    "$makepkg_build_bin/bunx" "$makepkg_build_bin/bunx" \
    "$makepkg_guards/cmake" "$makepkg_guards/ninja" \
    "$makepkg_build_bin:$makepkg_path"
)
[[ $makepkg_late_actual == "$makepkg_late_expected" ]] ||
  fail 'makepkg.conf PATH resolution mismatch (target installed after load)'

rm -- "$makepkg_build_bin/bun"
check_makepkg_bun 'without build-bin/bun' \
  "$makepkg_user_bin/bun" "$makepkg_user_bin/bunx" "$makepkg_path"

gui_source_inventory=$(
  find \
    "$repo_root/home/private_Library" \
    "$repo_root/home/private_dot_local/libexec" \
    -type f -print |
    sed "s#^$repo_root/home/##" |
    LC_ALL=C sort
)
expected_gui_source_inventory=$(
  printf '%s\n' \
    'private_Library/private_LaunchAgents/io.nisavid.secret-exec-provider-ready.plist.tmpl' \
    'private_Library/private_LaunchAgents/io.nisavid.zsh-gui-path.plist.tmpl' \
    'private_dot_local/libexec/nisavid/executable_zsh-gui-path.tmpl'
)
[[ $gui_source_inventory == $expected_gui_source_inventory ]] ||
  fail 'Darwin-only GUI source inventory changed without updating the Linux gate'

assert_line '.local/share/applications' "$test_root/darwin-ignore"
assert_line '.config/autostart' "$test_root/darwin-ignore"
! grep -Fqx -- '.config/autostart' "$test_root/linux-ignore" ||
  fail 'Linux unexpectedly ignores .config/autostart'

linux_source_inventory=$(
  find \
    "$repo_root/home/dot_config/autostart" \
    "$repo_root/home/dot_config/claude-display2-sway" \
    "$repo_root/home/dot_config/systemd" \
    "$repo_root/home/private_dot_local/private_share/applications" \
    -type f -print |
    sed "s#^$repo_root/home/##" |
    LC_ALL=C sort
)
expected_linux_source_inventory=$(
  printf '%s\n' \
    'dot_config/autostart/private_claude-desktop.desktop' \
    'dot_config/autostart/private_claude.desktop' \
    'dot_config/claude-display2-sway/config' \
    'dot_config/systemd/user/app-com.anthropic.Claude-.scope.d/50-oom-continue.conf' \
    'dot_config/systemd/user/builds.slice' \
    'dot_config/systemd/user/claude-data-disk-check.service' \
    'dot_config/systemd/user/claude-data-disk-check.timer' \
    'dot_config/systemd/user/claude-display2-sway.service' \
    'dot_config/systemd/user/codex-usage-safeguard.service.tmpl' \
    'dot_config/systemd/user/default.target.wants/symlink_memory-telemetry.service' \
    'dot_config/systemd/user/drkonqi-coredump-cleanup.timer.d/10-ordering.conf' \
    'dot_config/systemd/user/drkonqi-sentry-postman.path.d/10-ordering.conf' \
    'dot_config/systemd/user/github-rate-limit.service' \
    'dot_config/systemd/user/github-rate-limit.timer' \
    'dot_config/systemd/user/graphical-session.target.wants/symlink_claude-data-disk-check.timer' \
    'dot_config/systemd/user/graphical-session.target.wants/symlink_ydotool.service' \
    'dot_config/systemd/user/kde-baloo.service.d/10-display-ready.conf' \
    'dot_config/systemd/user/memory-telemetry.service' \
    'dot_config/systemd/user/open-terminal.service.d/10-clean-stop.conf' \
    'dot_config/systemd/user/plasma-workspace.target.wants/symlink_proton-pass-ensure-ready.service' \
    'dot_config/systemd/user/proton-drive-desktop.service' \
    'dot_config/systemd/user/proton-pass-ensure-ready.service' \
    'dot_config/systemd/user/standing-resource-admission.service' \
    'dot_config/systemd/user/timers.target.wants/symlink_github-rate-limit.timer' \
    'dot_config/systemd/user/ydotool.service.d/50-graphical-session.conf' \
    'private_dot_local/private_share/applications/claude-code-url-handler.desktop' \
    'private_dot_local/private_share/applications/proton-drive.desktop.tmpl' \
    'private_dot_local/private_share/applications/proton-pass-url-handler.desktop'
)
[[ $linux_source_inventory == $expected_linux_source_inventory ]] ||
  fail 'Linux-only source inventory changed without updating the non-Linux gate'

python3 -B -m unittest discover -s "$repo_root/tests" -p test_baloo_startup.py

python3 -B -m unittest discover -s "$repo_root/tests" -p test_github_rate_limit.py

fixture_source=$test_root/source
fixture_home=$test_root/home
fixture_config=$test_root/chezmoi.toml
open_terminal_dropin=systemd/user/open-terminal.service.d/10-clean-stop.conf
mkdir -p \
  "$fixture_source/dot_config/${open_terminal_dropin:h}" \
  "$fixture_source/private_dot_docker" \
  "$fixture_source/private_dot_local/libexec/fixture" \
  "$fixture_source/private_Library/private_LaunchAgents" \
  "$fixture_source/dot_config/claude-display2-sway" \
  "$fixture_source/private_dot_local/bin" \
  "$fixture_source/private_dot_local/private_share/applications" \
  "$fixture_home"
cp "$test_root/linux-ignore" "$fixture_source/.chezmoiignore"
cp "$repo_root/home/dot_config/$open_terminal_dropin" "$fixture_source/dot_config/$open_terminal_dropin"

typeset -a drkonqi_targets=()
for unit in drkonqi-coredump-cleanup.timer drkonqi-sentry-postman.path; do
  drop_in=systemd/user/$unit.d/10-ordering.conf
  mkdir -p "$fixture_source/dot_config/${drop_in:h}"
  cp "$repo_root/home/dot_config/$drop_in" "$fixture_source/dot_config/$drop_in"
  drkonqi_targets+=(".config/$drop_in")
done

while IFS= read -r source_path; do
  relative_source=${source_path#"$repo_root/home/"}
  fixture_path=$fixture_source/$relative_source
  if [[ -d $source_path ]]; then
    mkdir -p "$fixture_path"
  elif [[ -f $source_path ]]; then
    mkdir -p "${fixture_path:h}"
    touch "$fixture_path"
  fi
done < <(find "$repo_root/home" -mindepth 1 -path '*hindsight*' -print)

touch \
  "$fixture_source/private_dot_docker/private_config.json" \
  "$fixture_source/private_dot_local/libexec/fixture/executable_zsh-gui-path" \
  "$fixture_source/private_Library/private_LaunchAgents/io.fixture.zsh-gui-path.plist" \
  "$fixture_source/private_dot_local/private_share/applications/proton-pass-url-handler.desktop" \
  "$fixture_source/run_onchange_after_register-proton-pass-url-handler.zsh.tmpl" \
  "$fixture_source/dot_config/claude-display2-sway/config" \
  "$fixture_source/private_dot_local/bin/executable_claude-display2-link" \
  "$fixture_source/run_onchange_after_enable-claude-display2-sway.sh.tmpl"
mkdir -p "$fixture_source/private_dot_local/lib"
cp "$repo_root/home/private_dot_local/bin/executable_plugin-sync" "$fixture_source/private_dot_local/bin/"
cp -R "$repo_root/home/private_dot_local/lib/plugin-sync" "$fixture_source/private_dot_local/lib/"
touch "$fixture_config"

managed=$(
  HOME=$fixture_home chezmoi -S "$fixture_source" -D "$fixture_home" \
    --config "$fixture_config" managed
)
print -r -- "$managed" | grep -Fqx -- ".config/$open_terminal_dropin" ||
  fail 'Linux does not manage the open-terminal service drop-in'
open_terminal_policy=$(
  HOME=$fixture_home chezmoi -S "$fixture_source" -D "$fixture_home" \
    --config "$fixture_config" cat "$fixture_home/.config/$open_terminal_dropin" |
    awk '!/^[[:space:]]*([#;]|$)/'
)
[[ $open_terminal_policy == $'[Service]\nSuccessExitStatus=143' ]] ||
  fail 'the open-terminal service drop-in must accept only exit status 143 in addition to the defaults'
[[ $managed != *hindsight* ]] ||
  fail 'Linux manages a Hindsight fixture'
[[ $managed != *'.docker'* ]] ||
  fail 'Linux manages the OrbStack Docker fixture'
for held_target in \
  '.local/libexec' \
  '.local/libexec/fixture/zsh-gui-path' \
  'Library' \
  'Library/LaunchAgents/io.fixture.zsh-gui-path.plist'; do
  [[ $managed != *"$held_target"* ]] ||
    fail "Linux manages the zsh GUI fixture: $held_target"
done
print -r -- "$managed" |
  grep -Fqx -- '.local/share/applications/proton-pass-url-handler.desktop' ||
  fail 'Linux does not manage the protonpass:// handler desktop entry'
print -r -- "$managed" |
  grep -Fqx -- 'register-proton-pass-url-handler.zsh' ||
  fail 'Linux does not run the protonpass:// registration'
# The headless sway display for Claude Desktop computer use: its unit sits
# under .config/systemd, checked above; its sway config, link helper, and
# enabling script deploy on Linux only.
typeset -a display2_targets=(
  '.config/claude-display2-sway/config'
  '.local/bin/claude-display2-link'
  'enable-claude-display2-sway.sh'
)
for target in $display2_targets $drkonqi_targets; do
  print -r -- "$managed" | grep -Fqx -- "$target" ||
    fail "Linux does not manage $target"
done
for target in $drkonqi_targets; do
  drkonqi_policy=$(
    HOME=$fixture_home chezmoi -S "$fixture_source" -D "$fixture_home" \
      --config "$fixture_config" cat "$fixture_home/$target" |
      awk '!/^[[:space:]]*([#;]|$)/'
  )
  [[ $drkonqi_policy == $'[Unit]\nDefaultDependencies=no\nConflicts=shutdown.target\nBefore=shutdown.target' ]] ||
    fail "$target must set only DefaultDependencies=no, Conflicts=shutdown.target and Before=shutdown.target under [Unit]"
done
cp "$test_root/darwin-ignore" "$fixture_source/.chezmoiignore"
darwin_managed=$(
  HOME=$fixture_home chezmoi -S "$fixture_source" -D "$fixture_home" \
    --config "$fixture_config" managed
)
for plugin_target in .local/bin/plugin-sync .local/lib/plugin-sync/{archive_compare,inventory,output,probe,record}.py; do
  for listing in "$managed" "$darwin_managed"; do
    grep -Fqx -- "$plugin_target" <<<"$listing" ||
      fail "plugin-sync target missing from a portable install: $plugin_target"
  done
done
! print -r -- "$darwin_managed" | grep -Fqx -- ".config/$open_terminal_dropin" ||
  fail 'Darwin manages the open-terminal service drop-in'
for target in $display2_targets $drkonqi_targets; do
  ! print -r -- "$darwin_managed" | grep -Fqx -- "$target" ||
    fail "Darwin manages $target"
done
cp "$test_root/linux-ignore" "$fixture_source/.chezmoiignore"

handler_registration_template=$repo_root/home/run_onchange_after_register-proton-pass-url-handler.zsh.tmpl
darwin_handler_registration=$(
  chezmoi -S "$repo_root/home" execute-template \
    --override-data '{"chezmoi":{"os":"darwin"}}' \
    <"$handler_registration_template"
)
[[ $darwin_handler_registration == $'#!/bin/sh\nexit 0' ]] ||
  fail 'the protonpass:// registration must be inert outside Linux'

zsh_bin=${commands[zsh]}
chezmoi_bin=${commands[chezmoi]}
# lookPath reports a cleaned path; normalize the fixture to match it.
handler_bin=${test_root:A}/handler-bin
mkdir -p "$handler_bin" "$test_root/empty-bin"
print -r -- '#!/bin/sh
printf "%s\n" "$@" >"$XDG_MIME_ARGS"' >"$handler_bin/xdg-mime"
chmod 700 "$handler_bin/xdg-mime"

handler_registration=$test_root/register-proton-pass-url-handler
PATH="$handler_bin:$PATH" "$chezmoi_bin" -S "$repo_root/home" execute-template \
  --override-data '{"chezmoi":{"os":"linux"}}' \
  <"$handler_registration_template" >"$handler_registration"
handler_entry_digest=$(
  chezmoi -S "$repo_root/home" execute-template \
    '{{ include "private_dot_local/private_share/applications/proton-pass-url-handler.desktop" | sha256sum }}'
)
grep -Fq -- "$handler_entry_digest" "$handler_registration" ||
  fail 'the protonpass:// registration must rerun when the handler entry changes'
grep -Fqx -- "# xdg-mime: $handler_bin/xdg-mime" "$handler_registration" ||
  fail 'the protonpass:// registration must rerun when xdg-mime appears'
PATH="$test_root/empty-bin" "$chezmoi_bin" -S "$repo_root/home" execute-template \
  --override-data '{"chezmoi":{"os":"linux"}}' \
  <"$handler_registration_template" |
  grep -Fqx -- '# xdg-mime: ' ||
  fail 'the protonpass:// registration must record a missing xdg-mime'

XDG_MIME_ARGS=$test_root/xdg-mime.args PATH="$handler_bin" \
  "$zsh_bin" -f "$handler_registration"
[[ $(<"$test_root/xdg-mime.args") == $'default\nproton-pass-url-handler.desktop\nx-scheme-handler/protonpass' ]] ||
  fail 'the protonpass:// registration did not set the handler as the scheme default'

PATH="$test_root/empty-bin" "$zsh_bin" -f "$handler_registration" \
  2>"$test_root/handler-registration.err" ||
  fail 'the protonpass:// registration failed without xdg-mime'
grep -Fq 'xdg-mime is unavailable' "$test_root/handler-registration.err" ||
  fail 'the protonpass:// registration did not report a missing xdg-mime'

if [[ $(uname -s) == Linux ]]; then
  acl_home=$test_root/acl-home
  acl_state=$test_root/acl-state
  acl_bin=$test_root/acl-bin
  mkdir -m 700 -p "$acl_home" "$acl_bin"
  mkdir -m 755 -p "$acl_state/chezmoi"
  print -r -- '#!/bin/sh
printf "managed\n"' >"$acl_bin/chezmoi"
  print -r -- '#!/bin/sh
printf "%s\n" "$@" >"$SETFACL_ARGS"
exec /usr/bin/setfacl "$@"' >"$acl_bin/setfacl"
  chmod 700 "$acl_bin/chezmoi" "$acl_bin/setfacl"
  print -r -- managed >"$acl_home/managed"
  chmod 640 "$acl_home/managed"
  HOME=$acl_home XDG_STATE_HOME=$acl_state \
    PATH="$acl_bin:/usr/bin:/bin" \
    /bin/sh "$repo_root/home/run_before_save-acl.sh"
  [[ $(stat -c '%a' -- "$acl_state/chezmoi") == 700 ]] ||
    fail 'ACL state directory is not mode 0700'
  [[ $(stat -c '%a' -- "$acl_state/chezmoi/acl") == 600 ]] ||
    fail 'ACL snapshot is not mode 0600'
  grep -Fqx '# file: managed' "$acl_state/chezmoi/acl" ||
    fail 'ACL snapshot did not capture the managed path'

  truncate_acl_state=$test_root/truncate-acl-state
  mkdir -m 700 -p "$truncate_acl_state/chezmoi/acl"
  if HOME=$acl_home XDG_STATE_HOME=$truncate_acl_state \
    PATH="$acl_bin:/usr/bin:/bin" \
    /bin/sh "$repo_root/home/run_before_save-acl.sh" \
    >"$test_root/truncate-acl.out" 2>"$test_root/truncate-acl.err"; then
    fail 'ACL save masked a state-file truncation failure'
  fi

  missing_acl_bin=$test_root/missing-acl-bin
  missing_acl_home=$test_root/missing-acl-home
  missing_acl_state=$test_root/missing-acl-state
  mkdir -m 700 "$missing_acl_bin" "$missing_acl_home"
  print -r -- '#!/bin/sh
printf "Linux\n"' >"$missing_acl_bin/uname"
  chmod 700 "$missing_acl_bin/uname"
  if HOME=$missing_acl_home XDG_STATE_HOME=$missing_acl_state PATH=$missing_acl_bin \
    /bin/sh "$repo_root/home/run_before_save-acl.sh" \
    >"$test_root/missing-acl.out" 2>"$test_root/missing-acl.err"; then
    fail 'ACL save accepted missing Linux ACL primitives'
  fi
  grep -Fq 'getfacl is unavailable' "$test_root/missing-acl.err" ||
    fail 'ACL save did not report the missing getfacl primitive'

  failed_acl_bin=$test_root/failed-acl-bin
  failed_acl_home=$test_root/failed-acl-home
  failed_acl_state=$test_root/failed-acl-state
  mkdir -m 700 "$failed_acl_bin" "$failed_acl_home"
  print -r -- managed >"$failed_acl_home/managed"
  print -r -- '#!/bin/sh
printf "managed\n"' >"$failed_acl_bin/chezmoi"
  print -r -- '#!/bin/sh
exit 42' >"$failed_acl_bin/getfacl"
  chmod 700 "$failed_acl_bin/chezmoi" "$failed_acl_bin/getfacl"
  if HOME=$failed_acl_home XDG_STATE_HOME=$failed_acl_state \
    PATH="$failed_acl_bin:/usr/bin:/bin" \
    /bin/sh "$repo_root/home/run_before_save-acl.sh" \
    >"$test_root/failed-acl.out" 2>"$test_root/failed-acl.err"; then
    fail 'ACL save masked a per-path getfacl failure'
  fi
  grep -Fq 'failed to capture ACL for managed' "$test_root/failed-acl.err" ||
    fail 'ACL save did not report the per-path capture failure'

  metadata_acl_bin=$test_root/metadata-acl-bin
  metadata_acl_home=$test_root/metadata-acl-home
  metadata_acl_state=$test_root/metadata-acl-state
  mkdir -m 700 "$metadata_acl_bin" "$metadata_acl_home"
  print -r -- managed >"$metadata_acl_home/managed"
  print -r -- '#!/bin/sh
printf "managed\n"' >"$metadata_acl_bin/chezmoi"
  print -r -- '#!/bin/sh
cat <<EOF
# file: managed
# owner: unexpected-owner
# group: unexpected-group
# flags: s--
user::rw-
user:12345:r--
group::---
mask::r--
other::---
EOF' >"$metadata_acl_bin/getfacl"
  chmod 700 "$metadata_acl_bin/chezmoi" "$metadata_acl_bin/getfacl"
  HOME=$metadata_acl_home XDG_STATE_HOME=$metadata_acl_state \
    PATH="$metadata_acl_bin:/usr/bin:/bin" \
    /bin/sh "$repo_root/home/run_before_save-acl.sh"
  metadata_acl=$metadata_acl_state/chezmoi/acl
  ! grep -Eq '^# (owner|group):' "$metadata_acl" ||
    fail 'ACL snapshot retained ownership metadata'
  grep -Fqx '# flags: s--' "$metadata_acl" ||
    fail 'ACL snapshot discarded special mode metadata'

  HOME=$acl_home XDG_STATE_HOME=$acl_state SETFACL_ARGS=$test_root/setfacl.args \
    PATH="$acl_bin:/usr/bin:/bin" \
    /bin/sh "$repo_root/home/run_after_restore-acl.sh"
  [[ ! -e $acl_state/chezmoi/acl ]] ||
    fail 'ACL snapshot was not removed after restoration'
  [[ $(stat -c '%a' -- "$acl_home/managed") == 640 ]] ||
    fail 'ACL restoration did not preserve the managed mode'
  grep -Fqx -- '-P' "$test_root/setfacl.args" ||
    fail 'ACL restoration did not disable symlink traversal'
fi

legacy_git_home=$test_root/legacy-git-home
legacy_git_guard=$repo_root/home/run_before_refuse-legacy-gitconfig.sh
mkdir -p "$legacy_git_home"
CHEZMOI_DEST_DIR=$legacy_git_home /bin/sh "$legacy_git_guard" ||
  fail 'Legacy Git config guard refused a home without ~/.gitconfig'
touch "$legacy_git_home/.gitconfig"
if CHEZMOI_DEST_DIR=$legacy_git_home /bin/sh "$legacy_git_guard" 2>/dev/null; then
  fail 'Legacy Git config guard accepted ~/.gitconfig'
fi
print -r -- $'[coderabbit]\n\tmachineId = cli/fixture-id' > "$legacy_git_home/.gitconfig"
if legacy_git_message=$(
  CHEZMOI_DEST_DIR=$legacy_git_home /bin/sh "$legacy_git_guard" 2>&1
); then
  fail 'Legacy Git config guard accepted ~/.gitconfig with a CodeRabbit ID'
fi
[[ ${${(f)legacy_git_message}[-1]} == *'git config --file'*coderabbit.machineId* ]] ||
  fail 'Legacy Git config guard did not print a CodeRabbit ID copy command'
/bin/sh -c "${${(f)legacy_git_message}[-1]}"
[[ $(git config --file "$legacy_git_home/.config/git/config" coderabbit.machineId) == cli/fixture-id ]] ||
  fail 'Legacy Git config guard did not print a working CodeRabbit ID copy command'
rm -- "$legacy_git_home/.gitconfig"
ln -s missing "$legacy_git_home/.gitconfig"
if CHEZMOI_DEST_DIR=$legacy_git_home /bin/sh "$legacy_git_guard" 2>/dev/null; then
  fail 'Legacy Git config guard accepted a dangling ~/.gitconfig symlink'
fi

print -r -- 'platform portability: PASS'
