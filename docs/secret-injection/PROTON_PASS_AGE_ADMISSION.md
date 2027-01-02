# Sign age admissions and recover a lost signer

Use this procedure to create an owner admission receipt with the dedicated
passphraseless SSH Ed25519 key held in Proton Pass, or to replace that key when
the private half of the signer already trusted by `main` is unavailable.

The key delegates the trusted user session's signing authority to an agent on
an authorized personal host. Its signature does not prove that the owner
personally reviewed the change, and it does not independently force validation
to run. Review, the trusted-base receipt creator, hosted checks, conversation
resolution, and branch protection remain separate gates.

This is a post-bootstrap procedure. A candidate cannot authorize its own key,
ordinary rotation requires the current private signer, and the initial
bootstrap exception is not a lost-key mechanism. Do not restore the retired
admission App or transition-bundle design.

## Bind the procedure to reviewed source

Issue [#286](https://github.com/nisavid/dotfiles/issues/286) owns this
procedure and its implementation. Before production use, a reviewed-source
record must state all of these value-free facts:

- the immutable, reviewed source commit published by the coordinator;
- the SHA-256 of
  `home/private_dot_local/bin/executable_proton-pass-age-admission` at that
  commit;
- the SHA-256 of `scripts/run-trusted-age-admission` used by that revision;
- the SHA-256 of `scripts/create-age-admission-receipt` used by that revision;
- the SHA-256 of the canonical `issue286-reviewed-source-manifest/v1` for that
  commit, whose entries bind the staged provisioning helper and recovery
  collector;
- the accepted public signer fingerprint and the source/test results; and
- the admission-specific live-provider qualification result.

The latest reviewed-source record is the one published on the pull request that
last changed any of the 14 manifest paths on `main`. Each record states those
facts for a complete `issue286-reviewed-source-manifest/v1` manifest at its
reviewed commit, so the latest record is self-contained. When several pull
requests that change manifest paths merge back to back, one record on the last
of them covers all of them, and no receipt is signed in between.

The 14 manifest entries (path, Git mode, and raw-blob SHA-256 from the latest
record, without its commit ID) are committed beside this procedure in
`docs/secret-injection/age-admission-reviewed-source-entries.json`. A test in
the `age-admission` group checks the working tree and the provisioning helper's
path set against that file, so changing a manifest path without updating it
fails the suite and signals that a fresh reviewed-source record is owed.

With `origin/main` up to date, find the pull request that owns the latest
record (reading the path list from `origin/main`, not from the working tree).
The lookup needs a full (non-shallow) history:

```zsh
if ! is_shallow=$(git rev-parse --is-shallow-repository) ||
  [[ "$is_shallow" != false ]]; then
  print -u2 -- 'reviewed-source lookup needs a full (non-shallow) history'
  return 1
else
  manifest_paths=("${(@f)$(
    git cat-file blob \
      origin/main:docs/secret-injection/age-admission-reviewed-source-entries.json |
      jq -er '.entries[].path'
  )}")
  test -n "${manifest_paths[1]:-}"
  last_manifest_commit=$(
    git log -n 1 --format=%H origin/main -- "${manifest_paths[@]}"
  )
  test -n "$last_manifest_commit"
  gh api "repos/nisavid/dotfiles/commits/$last_manifest_commit/pulls" \
    --jq '.[] | {number, html_url, merge_commit_sha}'
fi
```

On that pull request, the reviewed-source record is the comment headed
`## Reviewed source for routine owner admission` that names the reviewed source
commit (and its merge commit), includes the canonical 14-entry
`issue286-reviewed-source-manifest/v1` JSON block and its SHA-256, states the
accepted signer fingerprint and source/test results, and gives or carries
forward the admission-specific live-provider qualification. Updating the "As of
this revision" link below is part of publishing a record. Any later live
requalification for a newer `pass-cli` build (when no manifest path changed) is
published as a reply comment under that record on the same pull request;
merging the update to
`docs/secret-injection/age-admission-qualified-pass-cli.json` to `main` is part
of finishing that qualification.

As of this revision, the current record is
[the #584 record](https://github.com/nisavid/dotfiles/pull/584#issuecomment-7183256634);
the lookup command above is authoritative and wins if a newer pull request has
changed any of the 14 manifest paths on `main`.
If the lookup command returns more than one pull request, take the one whose
merge commit (`merge_commit_sha`) is `$last_manifest_commit` (the commit the
lookup found). If the command returns no pull request (or none with that merge
commit), or the pull request it returns has no reviewed-source record yet,
there is no current record and routine signing stops until one is published.
Take every reviewed operating input below from the latest record and the latest
live qualification published under it.

A consumer must use that published source revision, not a mutable branch or a
locally edited copy, and must require its reviewed adapter blob to equal the
blob in the current trusted base. This remains valid across a squash merge,
which publishes the reviewed bytes under a different commit topology. A change
to any of the 14 manifest paths, provider behavior, or the accepted signer
makes the affected review and evidence stale; changing any manifest path
requires updating `docs/secret-injection/age-admission-reviewed-source-entries.json`,
publishing a fresh reviewed-source record on that pull request (or on the last
pull request of a back-to-back series, with no receipt signed in between), and
updating the "As of this revision" link above. Stable
Proton Pass share and item IDs are private operation inputs; do not put them in
this document, a pull request, or a public issue comment.

The provider-free classifier is part of both the trusted wrapper and receipt
creator. Any revision that adds or changes it requires fresh wrapper and
creator digests; a reviewed-source record from before that revision is
stale.

The adapter supports one input shape:

- Linux or macOS in an authorized trusted user session;
- a custom item selected by stable share ID and item ID, each exactly 86
  URL-safe base64 characters (`[A-Za-z0-9_-]`) followed by `==`, the
  88-character shape pass-cli's `is_id` accepts; because an ID may begin with
  `-`, each is passed attached, as `--share-id=<id>` and `--item-id=<id>`;
- one hidden field `private_key` in the custom section `SSH`, selected as
  `SSH.private_key`, and no other field;
- one unencrypted OpenSSH Ed25519 private key no larger than 64 KiB;
- a pinned `SHA256:...` SSH public fingerprint;
- lowercase 40-character base and head commit IDs; and
- an unused receipt-output path outside both checkouts.

It calls `pass-cli item view --share-id=<id> --item-id=<id>` for only that
field with human output, using the same `proton-pass-ensure-ready` route as
`secret-exec`. It reads through the provider session in the profile root that
the caller's environment selects: `PROTON_PASS_SESSION_DIR`, or pass-cli's
default root when that is unset. It removes an inherited Proton bootstrap
token before starting provider or receipt children. Current source selects the
D-Bus keyring on Linux and the platform default on macOS. It gives readiness
45 seconds, provider retrieval 30 seconds, key validation 15 seconds, and
receipt creation 180 seconds by default with a 300-second maximum.
Real-provider qualification must confirm that the selected CLI returns only
the field bytes and its final line terminator for this item shape.

Before readiness or provider access, the adapter invokes the trusted launcher's
`--operation preflight` branch with only the exact base/head checkouts and
commits. The trusted creator loads its integrity classifier from raw trusted-
base blobs and emits exactly one of three results: exit `0` with `required`,
exit `10` with `not-required`, or exit `11` with `indeterminate`. The adapter
accepts only the exact bytes `required\n` with exit `0`; all three classified
results have empty standard error. Every other status, output, or diagnostic
stops before readiness and `pass-cli`.

After preflight, the adapter reads both installed `proton-pass-ensure-ready`
and `secret-exec-native-store` through non-symlink regular-file descriptors,
checks their executable ownership/modes and exact SHA-256 values against the
manifest embedded in the reviewed adapter, and stages those same bytes in its
private operation directory. Readiness executes there with the verified
native-store helper beside it. Missing or changed bytes fail before either
helper or the provider runs, even when an existing session needs no bootstrap.
Helper updates require new adapter pins and a fresh reviewed-source record.

## Entry conditions for routine signing

Before the provider-free preflight:

1. The task names one pull request and authorizes transition classification
   plus receipt creation if required. Routine signing on a qualified trusted
   host does not require a key passphrase, owner confirmation, or YubiKey touch.
2. The latest reviewed-source record (found by the rule above; if there is no
   current record, stop) identifies the reviewed published source revision
   (`PROCEDURE_REVISION`) and the current adapter, trusted-wrapper, and creator
   digests. After a squash merge, that reviewed commit is not part of `main`,
   so every trusted base checkout needs it in its object database before the
   preflight—not only a standalone clone (a linked `git worktree` checkout has
   the commit only if its main repository happened to fetch it). Fetch it into
   `TRUSTED_MAIN_CHECKOUT` (the dedicated clean trusted base checkout from
   entry condition 3) by its full 40-character lowercase commit ID
   (`PROCEDURE_REVISION`, from the latest reviewed-source record—never a
   shortened ID) without touching `HEAD`, the index, or the working tree so the
   checkout stays clean, and verify that the commit is present. If GitHub
   refuses a fetch by commit ID, fetch `refs/pull/$RECORD_PR_NUMBER/head`
   (where `RECORD_PR_NUMBER` is the pull request `number` returned by the
   lookup command in "Bind the procedure to reviewed source", not the candidate
   `PR_NUMBER`) and run the same check on `PROCEDURE_REVISION`. A failed check
   stops the run before the preflight:

   ```zsh
   set -euo pipefail
   : "${TRUSTED_MAIN_CHECKOUT:?set the trusted main checkout}"
   : "${PROCEDURE_REVISION:?set the full 40-character commit ID from the latest reviewed-source record}"
   : "${RECORD_PR_NUMBER:?set the pull request number returned by the reviewed-source lookup}"

   [[ ${#PROCEDURE_REVISION} -eq 40 && $PROCEDURE_REVISION != *[^0-9a-f]* ]]
   [[ $RECORD_PR_NUMBER == [1-9]* && $RECORD_PR_NUMBER != *[^0-9]* ]]

   if ! git -C "$TRUSTED_MAIN_CHECKOUT" cat-file -e \
     "${PROCEDURE_REVISION}^{commit}" 2>/dev/null; then
     if ! git -C "$TRUSTED_MAIN_CHECKOUT" fetch --no-tags origin \
       "$PROCEDURE_REVISION"; then
       git -C "$TRUSTED_MAIN_CHECKOUT" fetch --no-tags origin \
         "refs/pull/$RECORD_PR_NUMBER/head"
     fi
   fi
   git -C "$TRUSTED_MAIN_CHECKOUT" cat-file -e \
     "${PROCEDURE_REVISION}^{commit}"
   ```

3. The pull request is open against `main`; its current base and head commits
   are frozen for this run. Base and head are each a dedicated clean checkout
   at the frozen commit; the primary checkout is never used. Both a linked
   `git worktree` checkout and a standalone clone are accepted: on 2027-01-01
   the provider-free preflight, run at base `386d4cae` with a protected change,
   answered `required` both ways. A standalone candidate clone must have the
   candidate pull request's head fetched
   (`git -C "$CANDIDATE_CHECKOUT" fetch --no-tags origin
   "refs/pull/$PR_NUMBER/head"`) before checking out the frozen head commit
   (`HEAD_COMMIT`) cleanly. Create both checkouts with ordinary file modes
   (`umask 022`): the wrapper requires its live launcher
   (`scripts/create-age-admission-receipt`) to be mode `0755`, and with
   checkouts made under `umask 077` it rejected both kinds before classifying
   anything. The trusted creator checks tracked, untracked, and ignored entries
   itself.
4. The trusted base contains the activation sentinel, reviewed trusted wrapper,
   creator, integrity classifier, and existing v1 verifier.
5. A new mode-`0700` operation directory can be kept outside both checkouts.

Exit `10` with exact output `not-required\n` and empty standard error is a
successful routine no-op: remove the operation directory and stop without
loading provider inputs. Exit `11` with `indeterminate\n` and empty standard
error, any malformed result, or any wrapper, argument, or trust failure is a
hard stop with provider access untouched.

Only the exact pair exit `0` and `required\n` permits the provider phase. Before
that phase:

1. Admission-specific live-provider qualification has passed on the current
   enrollment and on the installed `pass-cli` executable. Source fixtures alone
   are not production qualification. Run
   `python3 -I -B -S "$TRUSTED_MAIN_CHECKOUT/scripts/check-age-admission-pass-cli"`
   from the trusted base checkout (using `-I -B -S` so no `__pycache__` or
   other file is written into that checkout). The script reads
   `docs/secret-injection/age-admission-qualified-pass-cli.json` from that
   trusted base checkout (which must remain clean, at the frozen base commit,
   and equal to `main`) and compares the resolved `pass-cli` executable's
   SHA-256 and `pass-cli --version` output against its `routine` entry. If it
   exits nonzero (mismatch, missing client, unreadable data, or timeout),
   routine signing is blocked. To unblock routine signing when the installed
   `pass-cli` differs from the recorded build: repeat the admission-specific
   live qualification on it, publish the result as a reply under the latest
   reviewed-source record, merge the update to
   `docs/secret-injection/age-admission-qualified-pass-cli.json` to `main`,
   bring the pull request onto the new `main`, freeze the base and head commits
   again in clean checkouts, and restart from the preflight.
2. The trusted base contains the accepted public key and the reviewed adapter
   source in addition to the preflight paths and the `PROCEDURE_REVISION`
   commit verified in entry condition 2 above.
3. The machine-local age identity is a mode-`0600` regular file outside both
   checkouts, and `AGE_TOOLING_DIRECTORY` selects checksum-verified age v1.3.1
   tools outside both checkouts.
4. The installed adapter, readiness helper, and native-store helper are regular,
   non-symlinked executables under `$HOME/.local/bin`. The adapter bytes equal the reviewed
   source bytes; both helper digests match its embedded manifest.
5. The operation-directory filesystem permits execution of the private staged
   runtime helpers on Linux and macOS and the creator's staged `ssh-keygen`
   copy on Linux.

## Create a receipt

### Freeze and verify the exact transition

Set only the inputs needed to classify the transition from the latest
reviewed-source record and fresh pull-request state. `TRUSTED_MAIN_CHECKOUT`
and `CANDIDATE_CHECKOUT` are the dedicated clean checkouts prepared under the
entry conditions above (with `PROCEDURE_REVISION` already fetched into
`TRUSTED_MAIN_CHECKOUT` per entry condition 2):

```zsh
set -euo pipefail
: "${PR_NUMBER:?set the pull request number}"
: "${TRUSTED_MAIN_CHECKOUT:?set the trusted main checkout}"
: "${CANDIDATE_CHECKOUT:?set the candidate checkout}"
: "${BASE_COMMIT:?set the pull request's current base commit}"
: "${HEAD_COMMIT:?set the pull request's current head commit}"
: "${REVIEWED_WRAPPER_SHA256:?set the reviewed wrapper SHA-256}"
: "${ADMISSION_PRIVATE_PARENT:?set an external private temporary parent}"

REPOSITORY=nisavid/dotfiles
```

Read the pull request once, bind both local checkouts and both public refs to
that snapshot, and require a linear candidate:

```zsh
pr_snapshot=$(gh api "repos/$REPOSITORY/pulls/$PR_NUMBER")
test "$(jq -r .state <<<"$pr_snapshot")" = open
test "$(jq -r .base.ref <<<"$pr_snapshot")" = main
test "$(jq -r .base.sha <<<"$pr_snapshot")" = "$BASE_COMMIT"
test "$(jq -r .head.repo.full_name <<<"$pr_snapshot")" = "$REPOSITORY"
test "$(jq -r .head.sha <<<"$pr_snapshot")" = "$HEAD_COMMIT"

test "$(git -C "$TRUSTED_MAIN_CHECKOUT" rev-parse --verify HEAD)" = \
  "$BASE_COMMIT"
test "$(git -C "$CANDIDATE_CHECKOUT" rev-parse --verify HEAD)" = \
  "$HEAD_COMMIT"
test "$(git -C "$TRUSTED_MAIN_CHECKOUT" ls-remote --exit-code origin \
  refs/heads/main | awk 'NR == 1 { print $1 }')" = "$BASE_COMMIT"
test "$(git -C "$TRUSTED_MAIN_CHECKOUT" ls-remote --exit-code origin \
  "refs/pull/$PR_NUMBER/head" | awk 'NR == 1 { print $1 }')" = "$HEAD_COMMIT"
git -C "$CANDIDATE_CHECKOUT" merge-base --is-ancestor \
  "$BASE_COMMIT" "$HEAD_COMMIT"

test -z "$(git -C "$TRUSTED_MAIN_CHECKOUT" status --porcelain=v1 \
  --untracked-files=all --ignored=matching)"
test -z "$(git -C "$CANDIDATE_CHECKOUT" status --porcelain=v1 \
  --untracked-files=all --ignored=matching)"
```

The status checks above are an operator preflight. The trusted creator still
performs its own raw Git-object, index, worktree, and ignored-entry validation;
do not weaken or replace that check.

### Prepare the bounded external phase

Create one private operation directory. Keep the shell open through receipt
publication so the exit trap can remove the receipt, wrapper, public-key copy,
and any failed private staging:

```zsh
file_mode() {
  stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"
}
file_uid() {
  stat -c '%u' "$1" 2>/dev/null || stat -f '%u' "$1"
}
file_sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk 'NR == 1 { print $1 }'
  else
    sha256sum "$1" | awk 'NR == 1 { print $1 }'
  fi
}

private_parent=$(cd -P -- "$ADMISSION_PRIVATE_PARENT" && pwd)
test -d "$private_parent"
test ! -L "$ADMISSION_PRIVATE_PARENT"
test "$(file_mode "$private_parent")" = 700
test "$(file_uid "$private_parent")" = "$EUID"

trusted_root=$(cd -P -- "$TRUSTED_MAIN_CHECKOUT" && pwd)
candidate_root=$(cd -P -- "$CANDIDATE_CHECKOUT" && pwd)
case "$private_parent/" in
  "$trusted_root/"*|"$candidate_root/"*)
    print -u2 -- 'private temporary parent is inside a checkout'
    exit 1
    ;;
esac

operation_dir=$(mktemp -d "$private_parent/proton-pass-age-admission.XXXXXX")
chmod 0700 "$operation_dir"
test ! -L "$operation_dir"
test "$(file_mode "$operation_dir")" = 700
test "$(file_uid "$operation_dir")" = "$EUID"

cleanup_operation() {
  if [[ -n ${operation_dir:-} ]]; then
    case "$operation_dir" in
      "$private_parent"/proton-pass-age-admission.*)
        if [[ -d "$operation_dir" && ! -L "$operation_dir" ]]; then
          rm -rf -- "$operation_dir"
        fi
        ;;
      *) print -u2 -- 'refusing unexpected operation-directory cleanup' ;;
    esac
  fi
}
trap cleanup_operation EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
```

Materialize the trusted wrapper from the exact base, rather than either live
checkout's pathname, and compare it with its reviewed digest:

```zsh
wrapper_source=scripts/run-trusted-age-admission
wrapper_record=$(git -C "$TRUSTED_MAIN_CHECKOUT" ls-tree \
  "$BASE_COMMIT" -- "$wrapper_source")
test -n "$wrapper_record"
test "${wrapper_record%% *}" = 100755
wrapper_object=${${wrapper_record#* }#* }
wrapper_object=${wrapper_object%%$'\t'*}
trusted_wrapper=$operation_dir/run-trusted-age-admission
git -C "$TRUSTED_MAIN_CHECKOUT" cat-file blob "$wrapper_object" \
  >"$trusted_wrapper"
chmod 0755 "$trusted_wrapper"
test "$(file_sha256 "$trusted_wrapper")" = "$REVIEWED_WRAPPER_SHA256"
```

Run the trusted provider-free classifier and compare both its status and exact
output. The successful no-op branch removes the private operation directory
without loading any Proton Pass or signer inputs:

```zsh
preflight_output=$operation_dir/preflight.out
preflight_error=$operation_dir/preflight.err
preflight_rc=0
if TMPDIR="$operation_dir" \
  python3 -I -B -S "$trusted_wrapper" \
    --base-repository "$TRUSTED_MAIN_CHECKOUT" \
    --base-commit "$BASE_COMMIT" -- \
    --operation preflight \
    --base-repository "$TRUSTED_MAIN_CHECKOUT" \
    --base-commit "$BASE_COMMIT" \
    --head-repository "$CANDIDATE_CHECKOUT" \
    --head-commit "$HEAD_COMMIT" \
    >"$preflight_output" 2>"$preflight_error"; then
  preflight_rc=0
else
  preflight_rc=$?
fi

if (( preflight_rc == 0 )) && [[ ! -s "$preflight_error" ]] &&
  printf 'required\n' | cmp -s - "$preflight_output"; then
  :
elif (( preflight_rc == 10 )) && [[ ! -s "$preflight_error" ]] &&
  printf 'not-required\n' | cmp -s - "$preflight_output"; then
  cleanup_operation
  operation_dir=
  trap - EXIT HUP INT TERM
  print -r -- 'age admission is not required for this transition'
  exit 0
else
  print -u2 -- 'age-admission preflight is indeterminate'
  exit 1
fi
```

Only after the exact `required` result, check that the installed `pass-cli`
matches the routine qualification recorded in the trusted base checkout
without writing bytecode or any other file into that checkout, load the
private provider binding and signing inputs, bind the installed adapter to the
reviewed published bytes at `PROCEDURE_REVISION` (fetched in entry condition
2), and require the trusted base to carry the same source blob:

```zsh
python3 -I -B -S \
  "$TRUSTED_MAIN_CHECKOUT/scripts/check-age-admission-pass-cli"

: "${PROCEDURE_REVISION:?set the revision from the latest reviewed-source record}"
: "${REVIEWED_ADAPTER_SHA256:?set the reviewed adapter SHA-256}"
: "${PROTON_PASS_SHARE_ID:?set the private stable share ID}"
: "${PROTON_PASS_ITEM_ID:?set the private stable item ID}"
: "${EXPECTED_SIGNER_FINGERPRINT:?set the pinned public fingerprint}"
: "${AGE_IDENTITY:?set the external mode-0600 age identity}"
: "${AGE_TOOLING_DIRECTORY:?set the verified external age-tool directory}"

ADMISSION_ADAPTER=$HOME/.local/bin/proton-pass-age-admission
ADMISSION_READINESS=$HOME/.local/bin/proton-pass-ensure-ready
adapter_source=home/private_dot_local/bin/executable_proton-pass-age-admission
git -C "$TRUSTED_MAIN_CHECKOUT" cat-file -e \
  "${PROCEDURE_REVISION}^{commit}"
reviewed_adapter=$(git -C "$TRUSTED_MAIN_CHECKOUT" ls-tree \
  "$PROCEDURE_REVISION" -- "$adapter_source")
base_adapter=$(git -C "$TRUSTED_MAIN_CHECKOUT" ls-tree \
  "$BASE_COMMIT" -- "$adapter_source")
test -n "$reviewed_adapter"
test "$reviewed_adapter" = "$base_adapter"
test "${reviewed_adapter%% *}" = 100644
adapter_object=${${reviewed_adapter#* }#* }
adapter_object=${adapter_object%%$'\t'*}
git -C "$TRUSTED_MAIN_CHECKOUT" cat-file blob "$adapter_object" \
  >"$operation_dir/reviewed-adapter"
test "$(file_sha256 "$operation_dir/reviewed-adapter")" = \
  "$REVIEWED_ADAPTER_SHA256"
test -f "$ADMISSION_ADAPTER"
test ! -L "$ADMISSION_ADAPTER"
test -x "$ADMISSION_ADAPTER"
test "$(file_mode "$ADMISSION_ADAPTER")" = 755
test "$(file_uid "$ADMISSION_ADAPTER")" = "$EUID"
cmp -s "$operation_dir/reviewed-adapter" "$ADMISSION_ADAPTER"
test -f "$ADMISSION_READINESS"
test ! -L "$ADMISSION_READINESS"
test -x "$ADMISSION_READINESS"
test "$(file_mode "$ADMISSION_READINESS")" = 755
test "$(file_uid "$ADMISSION_READINESS")" = "$EUID"
```

Extract only the public key from the trusted base's one allowed-signer record
and compare its fingerprint with the independently pinned value:

```zsh
git -C "$TRUSTED_MAIN_CHECKOUT" cat-file blob \
  "$BASE_COMMIT:.github/age-admission/allowed_signers" \
  >"$operation_dir/allowed_signers"
awk '
  /^[[:space:]]*(#|$)/ { next }
  {
    count++
    if (NF < 4 || $1 != "repository-owner" ||
        $2 != "namespaces=\"nisavid/dotfiles/age-admission/v1\"" ||
        $3 != "ssh-ed25519") exit 2
    print $3, $4
  }
  END { if (count != 1) exit 1 }
' "$operation_dir/allowed_signers" >"$operation_dir/allowed_signer.pub"
actual_fingerprint=$(ssh-keygen -lf "$operation_dir/allowed_signer.pub" \
  -E sha256 | awk 'NR == 1 { print $2 }')
test "$actual_fingerprint" = "$EXPECTED_SIGNER_FINGERPRINT"
```

### Retrieve, validate, and sign

Invoke the adapter with identifiers, paths, and public values only. The private
key travels from the selected provider field into the adapter's exclusive
mode-`0600` file. It is never placed in an argument, environment variable,
checkout file, log, or output. Pass both IDs in attached `--option=<id>` form;
the adapter's argument parser, like pass-cli's, reads a separate value that
begins with `-` as an option. The adapter reruns the same trusted preflight
immediately before readiness and permits provider access only for its exact
`required` result:

```zsh
receipt=$operation_dir/receipt.marker
TMPDIR="$operation_dir" \
AGE_TOOLING_DIRECTORY="$AGE_TOOLING_DIRECTORY" \
python3 -I -B -S "$ADMISSION_ADAPTER" \
  --share-id="$PROTON_PASS_SHARE_ID" \
  --item-id="$PROTON_PASS_ITEM_ID" \
  --expected-fingerprint "$EXPECTED_SIGNER_FINGERPRINT" \
  --trusted-launcher "$trusted_wrapper" \
  --base-repository "$TRUSTED_MAIN_CHECKOUT" \
  --base-commit "$BASE_COMMIT" \
  --head-repository "$CANDIDATE_CHECKOUT" \
  --head-commit "$HEAD_COMMIT" \
  --repository "$REPOSITORY" \
  --identity "$AGE_IDENTITY" \
  --trusted-admitter "$TRUSTED_MAIN_CHECKOUT/scripts/admit-age-envelopes" \
  --output "$receipt"
```

The trusted wrapper checks its raw base blob and the live base copy, then runs
only the verified creator blob. The creator independently checks both clean
checkouts, materializes the trusted and candidate trees, performs identity-
backed `--check-only` age admission, preserves the
`privacy-age-admission/v1` namespace, principal, payload, expiry, and exact
base/head path binding, and signs only after validation succeeds.

Require the secret-free receipt and the complete removal of the adapter's
retrieved-key directory and the creator's nested tree, signer, key, and payload
staging before using the result:

```zsh
test -f "$receipt"
test ! -L "$receipt"
test "$(file_mode "$receipt")" = 600
test "$(file_uid "$receipt")" = "$EUID"
test "$(wc -l <"$receipt")" -eq 1
test "$(wc -c <"$receipt")" -le 65537
test -z "$(find "$operation_dir" -mindepth 1 -maxdepth 1 \
  -type d -print -quit)"
test ! -e "$operation_dir/signing-key"
test ! -L "$operation_dir/signing-key"
```

Use `publishing-reviewable-prs` for the separately authorized pull-request body
edit. Replace any earlier `privacy-age-admission/v1` marker with the one exact
line in `receipt`; never add a second marker. Editing the body triggers the
trusted hosted check. Confirm that the check used the same base and head, then
trigger and observe a fresh run immediately before merge. A changed base or
head invalidates the receipt. Wall-clock expiry does not retract a previously
successful GitHub check.

After the marker is published and staging absence is verified, remove the
operation directory in the same shell:

```zsh
cleanup_operation
operation_dir=
trap - EXIT HUP INT TERM
```

### Failure and interruption branches

- Provider unreadiness, unavailable/empty data, malformed or encrypted key
  data, a mismatched fingerprint, truncation, more than 64 KiB, invalid inputs,
  a dirty checkout, failed age validation, signing failure, timeout, an
  existing output path, or a missing, empty, loose-mode, multi-link, or
  oversized receipt fails closed. The adapter emits only
  `proton-pass age admission failed` and creates no usable receipt. It uses the
  same failure result when child retirement, output removal, or private-root
  cleanup is incomplete or cannot be verified; any surviving root or output
  remains non-authoritative evidence.
- `HUP`, `INT`, and `TERM` are catchable. The first signal fixes the eventual
  `128 + signal` status; later signals only latch and cannot replace that
  status, re-enter cleanup, or extend a cleanup deadline. The adapter sends
  `TERM` and, when needed, `KILL` to the registered child process group even if
  its leader already exited. It emits only
  `proton-pass age admission interrupted` and returns the fixed signal status
  after proving that the leader was reaped, the entire group is absent, the
  failed receipt is absent, and both private staging layers are removed. A
  non-`ESRCH` group probe error remains uncertain and is retried only within
  the current fixed retirement deadline. Only a later `ESRCH` proves absence;
  uncertainty at the deadline uses the failure result.
- `SIGKILL`, kernel failure, and power loss are not catchable. Cleanup does not
  run; after `SIGKILL`, a detached child process group may also continue. A
  descendant that escapes the registered process group is likewise outside
  the retirement guarantee. Keep the operation blocked, identify and terminate
  any surviving owned child, inspect only the exact mode-`0700` operation
  directory, remove that bounded directory and any ambiguous receipt, and
  rerun from fresh base/head state. Deletion is cleanup, not a secure-erasure
  guarantee for the backing storage.
- If source bytes, the trusted public fingerprint, public refs, or the pull-
  request snapshot do not match, do not retrieve the key. Reconcile the review
  or refresh the transition first.

Immediately before publishing the receipt, the adapter checks the signal latch
and blocks catchable termination only for the no-child filesystem commit. A
signal before commit entry prevents publication; a completed commit wins over a
signal deferred after entry. A failed commit restores signal delivery, removes
any caller-owned partial output when its identity still matches, and returns
the failure result. No child, provider call, or cleanup wait runs under that
mask.

## Build the offline synthetic fixture

`scripts/build-age-admission-provider-fixture` prepares the provider-free
qualification boundary. It accepts only a reviewed local Git object database,
one reviewed commit and checksum-bound manifest, one signer public key, and a
checksum-bound age 1.3.1 archive. It accepts no provider, session, credential,
private-key, GitHub, base/head, remote, or real-transition input.

The canonical `issue286-reviewed-source-manifest/v1` contains exactly these 14
sorted paths and each path's Git mode and raw-blob SHA-256 (committed without
the commit ID in
`docs/secret-injection/age-admission-reviewed-source-entries.json`):

```text
home/private_dot_local/bin/executable_proton-pass-age-admission
home/private_dot_local/bin/executable_proton-pass-ensure-ready
home/private_dot_local/bin/executable_secret-exec-native-store
scripts/admit-age-envelopes
scripts/agent_equipment_public_data.py
scripts/build-age-admission-provider-fixture
scripts/create-age-admission-receipt
scripts/prepare-age-admission-recovery-preimage
scripts/privacy-scan
scripts/privacy_age_admission.py
scripts/privacy_age_envelopes.py
scripts/privacy_age_integrity_gate.py
scripts/provision-age-admission-signer
scripts/run-trusted-age-admission
```

Stage the builder itself from its raw blob at that commit. The builder disables
implicit fetch, alternates, replacement objects, hooks, filters, prompts,
protocols, and ambient Git configuration before verifying every manifest
entry. Candidate and worktree modules are not source inputs.

A standalone builder request has this exact closed shape. The values below are
synthetic examples; replace the illustrative absolute paths and digests inside
the private mode-`0600` request file.

```json
{
  "age_tooling": {
    "archive": "/private-operation/input/age-v1.3.1-platform-architecture.tar.gz",
    "sha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"
  },
  "reviewed_source": {
    "commit": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "manifest": {
      "path": "/private-operation/input/reviewed-source-manifest.json",
      "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    },
    "repository": "/private-operation/input/reviewed-object-database"
  },
  "schema": "issue286-provider-fixture/v1",
  "signer_public_key": "/private-operation/input/disposable-signer.pub"
}
```

The request, manifest, and public-key file are canonical JSON or public-key
bytes in caller-owned, nonsymlink, single-link mode-`0600` files under
caller-owned mode-`0700` directories. The archive is a nonsymlink regular file
with the platform-specific pinned SHA-256. Create every private file
exclusively at mode `0600` before writing its first byte.
JSON inputs use UTF-8, sorted keys, two-space indentation, ASCII escaping,
standard comma/colon separators, and one final newline; reject duplicate
members, non-finite numbers, unknown members, and any other byte encoding.

Invoke only the reviewed command shape, from the private staging root that
contains the raw verified `scripts/` blob:

```zsh
python3 -I -B -S scripts/build-age-admission-provider-fixture \
  --request REQUEST.json \
  --operation-directory NEW_DIR
```

`NEW_DIR` must not exist. Success is status 0, exact standard output
`fixture-ready\n`, empty standard error, and a mode-`0600`
`NEW_DIR/fixture.json` created last. The binding fixes
`fixture.invalid/issue286-age-admission-provider`, records
`real_transition_authority=false` and `publication_permitted=false`, and binds
the synthetic repositories, signer public key, generated age identity, staged
tools, and exact `0|required\n|empty stderr` preflight. Its randomized synthetic
commits never become production evidence. The builder latches the first caught
signal, retires the full registered child process group, and removes its
uncommitted operation root before returning `128 + signal`. Later signals do
not replace the first status, re-enter cleanup, or extend either retirement
deadline. A non-`ESRCH` group probe error remains uncertain and is retried only
within the current fixed deadline; only a later `ESRCH` proves absence. A
surviving or persistently unverifiable group, operation-root identity drift,
or incomplete cleanup uses the existing failure result, retains any surviving
root as non-authoritative evidence, and creates no success marker.

Before publishing `fixture.json`, the builder checks the signal latch and
blocks catchable termination only for the no-child filesystem commit after
every child group is absent. A signal before commit entry prevents publication;
a completed commit wins over a signal deferred after entry. A failed commit
restores signal delivery and returns the failure result. No child or cleanup
wait runs under that mask. These results grant no real-transition authority.

## Qualify provider behavior and provision the signer

Issue [#136](https://github.com/nisavid/dotfiles/issues/136) remains the
discovery source for ID-based selected-field access, OS-keyring behavior,
private staging, and multiline limits. It is not admission-specific live
acceptance. Issue [#150](https://github.com/nisavid/dotfiles/issues/150) still
owns broader OpenPGP and two-host provider work; this procedure requires no
second physical host.

`scripts/provision-age-admission-signer` owns the provider-only transition. It
generates a new passphraseless Ed25519 private key inside its new private state,
stages the verified raw fixture builder, and calls that builder with only the
generated public key. It accepts no prebuilt fixture and no external private
key. It has no GitHub repository, pull-request, real base/head, merge, or
protection input or effect.

These are prepared interfaces, not authorization to run them. The owner must
separately authorize every disposable or production item, vault/share,
enrollment, provider write, revocation, deletion, and retained resource. That
live-operation boundary must also name the routine reader (`sessions.primary`),
the exact owner profile root and, for a token-backed reader, its separate
profile root and token name. It must cover the keyring backend, ordinary startup
maintenance and invalidation, the shared legacy keyring credential deletion
described below, timeouts, and preservation or incident handling. A timeout does
not roll back a provider startup effect. The later protection exception,
recovery merge, restoration, and consumer receipts for PRs #285, #287, #302,
#303, and #323 remain separate owner-held effects outside this helper.

Every pass-cli logout route deletes two keyring credentials under service
`ProtonPassCLI`. One is the profile root's own scoped credential,
`cli-local-key:` followed by the SHA-256 of the canonical `.session` path. The
other is the host-wide legacy credential `cli-local-key`, which no single
profile root owns. Both ordinary `logout` and `logout --force` do this. That
includes this helper's recovery-profile `logout --force` in qualification
cleanup and rollback, and the readiness helper's `logout --force` before it
repairs an invalidated provider session. A profile root whose scoped
credential is missing reads and copies the legacy credential when it exists,
including a new task-created root. If neither credential exists and the root
holds local data, pass-cli forces a logout that deletes its `.session` data.
A separate profile root therefore does not isolate the legacy credential.
Pinned pass-cli 2.3.3 never writes the legacy name, so an absence observed at
discovery persists while that version binding holds.

The concrete operation plan must disclose that `pass-cli agent create --vault`
resolves the supplied vault by name and upstream selects the first successfully
opened match; it cannot claim global name uniqueness. Before approval,
discovery must enumerate the provider's full returned private vault metadata
set under hard byte and time bounds, capture both streams, reject truncation
and nonempty standard error, expose only the selected projection, and have the
operator confirm the owner and routine reader's separate share IDs against
the same vault ID. Successful selected-field readback by each session's own
share ID is the final positive binding. An ambiguous or wrong name-resolved
grant is an incident and cannot produce a success marker. If the
operator does not accept that bounded risk, an exact-share-ID grant sequence is
a separate source-design decision before live qualification.

The same effect-bearing discovery also observes the existing profile root and
the keyring before any provisioning request is written:

1. Before any pass-cli child starts against that root, run a metadata-only
   check in the keyring backend the helper selects. It must not retrieve or
   print a secret, which rules out `secret-tool search` and
   `secret-tool lookup`. Before approval, match its attribute mapping to the
   store crate pinned by pass-cli's `Cargo.lock`; for D-Bus that is
   `zbus-secret-service-keyring-store` 1.0.0, whose source is outside the
   bound tree. Report only whether the root's scoped credential exists and
   whether the legacy `cli-local-key` credential exists. Stop if the scoped
   credential is missing, and delete nothing.
2. Run `pass-cli info --output json` once on that root and classify the
   provider session without assuming its role. An owner-account session
   reports an ID other than `N/A`, a username, and an email, with no token
   name. A token session reports ID `N/A` and its token name; an Agent name
   begins with `[Agent] `. A regular PAT name is accepted for routine reads.
   Any unrecognized or malformed result stops.

Proceed to qualification only if the legacy credential is absent, or if the
owner explicitly accepts its deletion after confirming that every pass-cli
profile root on the host has its own scoped credential.

Stage the provisioning helper from its raw reviewed blob and retain the same
reviewed object database, commit, manifest, and age archive bindings used by
the fixture contract. The helper refuses to run unless its own file is exactly
mode `0755` and byte-equal to its manifest entry, but that check runs inside
the staged bytes, so it cannot vouch for them. Take the manifest SHA-256 from
the latest reviewed-source record and the expected blob digest from that
manifest, never from the staged file. The block verifies the blob under a
temporary name and moves it to the run path only after it matches, so a failed
staging leaves nothing there for the run commands below to execute:

```zsh
set -euo pipefail
umask 077
: "${REVIEWED_SOURCE_REPOSITORY:?set the reviewed object database}"
: "${REVIEWED_SOURCE_COMMIT:?set the commit from the latest reviewed-source record}"
: "${REVIEWED_SOURCE_MANIFEST:?set the private reviewed source manifest}"
: "${REVIEWED_SOURCE_MANIFEST_SHA256:?set the manifest SHA-256 from the latest reviewed-source record}"
: "${PROVISIONING_STAGING_ROOT:?set a new private staging root}"

file_mode() {
  stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"
}
file_uid() {
  stat -c '%u' "$1" 2>/dev/null || stat -f '%u' "$1"
}
file_sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk 'NR == 1 { print $1 }'
  else
    sha256sum "$1" | awk 'NR == 1 { print $1 }'
  fi
}
reviewed_manifest_entry() {
  python3 -I -B -S - "$REVIEWED_SOURCE_MANIFEST" "$1" "$2" <<'PY'
import json
import re
import sys

path, commit, name = sys.argv[1:]
with open(path, encoding="ascii") as stream:
    document = json.load(stream)
entries = document.get("entries") if isinstance(document, dict) else None
if (
    not isinstance(entries, list)
    or set(document) != {"commit", "entries", "schema"}
    or document["schema"] != "issue286-reviewed-source-manifest/v1"
    or document["commit"] != commit
):
    raise SystemExit("reviewed source manifest binding is invalid")
matches = [
    entry
    for entry in entries
    if isinstance(entry, dict) and entry.get("path") == name
]
if (
    len(matches) != 1
    or set(matches[0]) != {"mode", "path", "sha256"}
    or matches[0]["mode"] not in {"100644", "100755"}
    or not isinstance(matches[0]["sha256"], str)
    or re.fullmatch(r"[0-9a-f]{64}", matches[0]["sha256"], re.ASCII) is None
):
    raise SystemExit("reviewed source manifest entry is invalid")
print(matches[0]["mode"], matches[0]["sha256"])
PY
}

test "$(file_sha256 "$REVIEWED_SOURCE_MANIFEST")" = \
  "$REVIEWED_SOURCE_MANIFEST_SHA256"
provisioner_source=scripts/provision-age-admission-signer
provisioner_entry=$(reviewed_manifest_entry "$REVIEWED_SOURCE_COMMIT" \
  "$provisioner_source")
provisioner_record=$(git -C "$REVIEWED_SOURCE_REPOSITORY" ls-tree \
  "$REVIEWED_SOURCE_COMMIT" -- "$provisioner_source")
test -n "$provisioner_record"
test "${provisioner_record%% *}" = "${provisioner_entry%% *}"
provisioner_object=${${provisioner_record#* }#* }
provisioner_object=${provisioner_object%%$'\t'*}

staging_parent=$(cd -P -- "${PROVISIONING_STAGING_ROOT:h}" && pwd -P)
PROVISIONING_STAGING_ROOT=$staging_parent/${PROVISIONING_STAGING_ROOT:t}
test ! -e "$PROVISIONING_STAGING_ROOT"
test ! -L "$PROVISIONING_STAGING_ROOT"
mkdir -m 0700 -- "$PROVISIONING_STAGING_ROOT"
mkdir -m 0700 -- "$PROVISIONING_STAGING_ROOT/scripts"
staged_provisioner=$PROVISIONING_STAGING_ROOT/$provisioner_source
unverified_provisioner=$staged_provisioner.unverified
(
  set -C
  git -C "$REVIEWED_SOURCE_REPOSITORY" cat-file blob "$provisioner_object" \
    >"$unverified_provisioner"
)
test "$(file_sha256 "$unverified_provisioner")" = "${provisioner_entry#* }"
chmod 0755 "$unverified_provisioner"
mv -- "$unverified_provisioner" "$staged_provisioner"
test -f "$staged_provisioner"
test ! -L "$staged_provisioner"
test "$(file_mode "$staged_provisioner")" = 755
test "$(file_uid "$staged_provisioner")" = "$EUID"
test "$(file_sha256 "$staged_provisioner")" = "${provisioner_entry#* }"
```

A canonical `issue286-provisioning/v4` source-test request has this exact
closed shape:

```json
{
  "age_tooling": {
    "archive": "/private-operation/input/age-v1.3.1-platform-architecture.tar.gz",
    "sha256": "1111111111111111111111111111111111111111111111111111111111111111"
  },
  "mode": "qualification",
  "pass_cli": {
    "build_sha256": "5555555555555555555555555555555555555555555555555555555555555555",
    "version_stdout": "Proton Pass CLI 2.3.3 (abcdef0)\n"
  },
  "private_parent": "/private-operation/provisioning",
  "provider": {
    "expiration": "1h",
    "item_title": "issue286-synthetic-item",
    "primary_share_id": "-BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB==",
    "recovery_agent_name": "issue286-synthetic-recovery",
    "share_id": "-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA==",
    "vault_id": "-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC==",
    "vault_name": "Synthetic Vault"
  },
  "provider_schema": {
    "command_schema": "issue286-pass-cli-2.3.3-provider-commands/v4",
    "source_commit": "51a4c9b110a0ffe6e81f4f5d3877b9e5a0c24112",
    "source_manifest_sha256": "95c0f8d872b308adb741cc21541a090ca4842cb894ece48370938955cb42ae6b"
  },
  "qualification": "source-test",
  "qualified_clean": null,
  "reviewed_source": {
    "commit": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "manifest": {
      "path": "/private-operation/input/reviewed-source-manifest.json",
      "sha256": "6666666666666666666666666666666666666666666666666666666666666666"
    },
    "repository": "/private-operation/input/reviewed-object-database"
  },
  "schema": "issue286-provisioning/v4",
  "sessions": {
    "owner": "/private-operation/profiles/owner",
    "primary": "existing-pat",
    "primary_reader_profile": "/private-operation/profiles/primary",
    "primary_reader_name": "issue286-synthetic-primary"
  }
}
```

Private share and item IDs, vault and agent names, enrollment names, and
profile-root paths stay only in the mode-`0600` request and private state.
`sessions.primary` explicitly names the routine reader and closes the rest of
`sessions`. `"owner"` allows exactly `owner` and `primary`. `"existing-agent"`
requires exactly `owner`, `primary`, `primary_enrollment`, and
`primary_enrollment_name`. `"existing-pat"` requires exactly `owner`,
`primary`, `primary_reader_profile`, and `primary_reader_name`. An existing
Agent enrollment uses the other token-backed shape:

```json
{
  "owner": "/private-operation/profiles/owner",
  "primary": "existing-agent",
  "primary_enrollment": "/private-operation/profiles/primary",
  "primary_enrollment_name": "issue286-synthetic-primary"
}
```

A missing or unknown selector, or any extra or missing key, is rejected. The
helper never infers the reader from paths: a request for either token-backed
mode with matching owner and primary roots is rejected. Every named root is an
existing Proton profile root, not its `.session` child; each root and its
`.session` child must already be caller-owned, nonsymlink, mode-`0700`
directories. A malformed root is rejected before `pass-cli` is resolved or
started.

Every role acts under the owner's single Proton account; no second account is
needed. A profile root holds at most one provider session. An owner-account
session is logged in to that account directly. Both regular PAT and Agent
sessions authenticate with a token created under that account. `info` reports
the token name; an Agent session uses `[Agent] <name>`. The selected token opens
Proton Pass access to the vault item. The separate private key in that item
signs the receipt.

`sessions.owner` names a profile root with an owner-account session. It runs
the version and `info` checks, item creation and listing, agent creation and
listing, the audit read, and every deletion. With `"owner"`, both routine
readbacks use that same root, which must be the profile routine signing uses.
The first owner `info` must report a user login with a present ID other than
`N/A`. The helper stores that ID as `state.json` `bindings.owner_id` before its
first provider mutation. Before each routine readback, it runs `info` on the
owner root again and requires a user login with the same ID. A different
answer fails before readiness or the adapter and takes the ordinary rollback.
Routine signing in this mode uses the owner account's full authority.

With `"existing-agent"` or `"existing-pat"`, both routine readbacks use
the selected token session in a different profile root. `info` must report
`[Agent] <primary_enrollment_name>` for the Agent mode, or exactly
`<primary_reader_name>` for the PAT mode. The PAT mode checks the name before
readiness, after readiness, and after the adapter readback because readiness can
repair the session. The token must actually retrieve the designated item field;
its name alone does not prove access. `provider.share_id` is the owner's share
for item creation, listing, deletion, and reconciliation.
`provider.primary_share_id` is the selected routine reader's share; it equals
the owner share in owner mode. `provider.vault_id` identifies the one target
vault across those sessions. Before item creation, `vault list --output json`
must return exactly one named vault with that ID and each session's supplied
share ID. Item listing must confirm that same vault ID. In every mode, the
recovery Agent is a new enrollment in the task-created
`private/recovery-session` root. After its login, a bounded vault listing must
return one same-name, same-vault record; the provisioner retains that Agent's
own share ID for recovery readback and the revoked-access probe. Its share ID
is not assumed to equal either existing session's share. Resume rejects a
state whose `bindings.owner_id` is absent, null, or `N/A`.
Terminal markers and commit records do not carry that ID. The routine
readbacks stand in for routine signing and demonstrate access through the
selected reader. Discovery identifies the existing root's login; use the
matching mode and provide a separate owner root for either token-backed mode.

The request carries no executable path: each child resolves `pass-cli` through
its ordinary runtime `PATH`. The helper binds the observed path, exact version
output, executable SHA-256, platform, and provider command schema for that one
operation. The observed path is not a package-location policy and need not be
equal across hosts.

The closed
`issue286-pass-cli-2.3.3-provider-commands/v4` provider schema binds pass-cli
source commit `51a4c9b110a0ffe6e81f4f5d3877b9e5a0c24112` to the maintained,
revision-wide
`docs/secret-injection/pass-cli-2.3.3-source-manifest.json`. Its SHA-256 is
`95c0f8d872b308adb741cc21541a090ca4842cb894ece48370938955cb42ae6b`.
The manifest covers all 406 files at tree
`f932a4aee404d1b45c522a8a6d39d33b7a9e50a3` and records each path, Git
mode, Git object type and ID, byte count, and raw-byte SHA-256. The recovered
six-command `pass-cli-reconciliation-source-manifest.json`, whose SHA-256 is
`1bab100ede30e745b674a5f961c1a1d7347875454685876da5e923248a330bcb`,
remains valid historical v1 schema evidence. It is not missing, and it is not
the v4 provider-source binding.

The v4 command contract uses each session's own share ID and binds returned
vault-list records to one expected vault ID. Every provider ID is attached to
its option (`--share-id=<id>`, `--item-id=<id>`, `--pat-id=<id>`) and must be
exactly 86 URL-safe base64 characters followed by `==`. The same rule covers
IDs read from provider output. Pinned source rejects other shapes outright
only for PAT deletion; live-disposable qualification must confirm the other
returned ID fields, and the helper fails closed if they differ. The source
manifest and terminal marker shapes remain unchanged. Requests, states, and
qualified-clean evidence bound to an earlier provider command schema cannot
qualify a v4 run.

All trace paths below are relative to the
[bound public source tree](https://github.com/ProtonPass/pass-cli/tree/51a4c9b110a0ffe6e81f4f5d3877b9e5a0c24112).
The map is limited to claims this procedure consumes:

| Claim | Required source trace | Bound source fact |
| --- | --- | --- |
| Applicable command routing | `pass-cli/src/main.rs`; `pass-cli/src/commands/item/mod.rs`; `pass-cli/src/commands/agent/mod.rs`; `pass-cli/src/commands/personal_access_token/mod.rs` | The top-level parser routes `item`, `agent`, `info`, `logout`, and `personal-access-token` (alias `pat`) into these handlers. The PAT delete form requires an ID through `--personal-access-token-id` or its `--pat-id` alias; the helper passes it as `--pat-id=<id>`. pass-cli uses clap 4.5 (`pass-cli/Cargo.toml`) without `allow_hyphen_values`, so a separate value beginning with `-` would parse as a flag, not as the ID. That parser behavior is general clap knowledge; clap's source is outside the bound tree. |
| Create acknowledgment | `pass-cli/src/commands/item/create/custom.rs`; `pass/src/item/create/custom.rs`; `pass/src/item/create/common.rs`; `pass-cli/src/commands/agent/create.rs`; `pass/src/personal_access_token/create.rs` | Custom-item creation prints the returned item ID after the create response. Agent creation prints token and instruction JSON only after PAT creation and Viewer grants return; it does not print the returned PAT ID. |
| Session-specific vault listing | `pass-cli/src/commands/vault/list.rs`; `pass/src/vault/list.rs` | JSON output includes each opened vault's name, stable vault ID, and the share ID visible to the selected session. Shares that cannot be opened are skipped, so a returned unique match is positive evidence; absence alone does not prove a remote vault is absent. |
| Selected-field addressing | `pass-cli/src/commands/item/create/custom.rs`; `pass/src/item/create/custom.rs`; `pass-domain/src/models/item/field.rs`; `pass-cli/src/commands/item/view.rs` | The template's section and field names pass through unchanged to create, which only trims them and trims each text, hidden, or TOTP value. A custom field is exposed as `<section>.<field>`. `get_field` first compares the whole requested name case-insensitively, then compares it with the part of each exposed name after its last `.`. A field `private_key` in section `SSH` is therefore selected by `SSH.private_key`; a field named `SSH.private_key` in that section is exposed as `SSH.SSH.private_key` and matches neither rule. A miss fails the view with a nonzero status; human output prints the selected value followed by one LF. |
| Agent token shape | `pass-cli/src/commands/agent/create.rs`; `pass/src/personal_access_token/create.rs`; `pass-auth/src/personal_access_token.rs`; `pass-domain/src/crypto.rs`; `docs/public/docs/commands/agent.md` | Pinned create generates a 32-byte key and prints the `token` member as `<pat token>::<key>`, with the key encoded as URL-safe base64 without padding; the code adds no prefix. Login requires `pst_` followed by 64 bytes, exactly one `::`, and that key encoding. The public command docs show a `PROTON_PASS_PERSONAL_ACCESS_TOKEN=` prefix. The live shape is therefore a qualification observation. The helper accepts exactly two shapes: `pst_`, 64 printable non-space ASCII characters other than `:`, `::`, and 43 URL-safe characters that decode canonically to 32 bytes; or that value preceded by exactly `PROTON_PASS_PERSONAL_ACCESS_TOKEN=`. Any other shape returns 20 with a live Viewer PAT and needs an owner incident. |
| Positive-only listing and skipped records | `pass-cli/src/commands/item/list.rs`; `pass/src/item/list.rs`; `pass/src/item/open.rs`; `pass-cli/src/commands/agent/list.rs`; `pass/src/personal_access_token/list.rs` | Item listing emits successfully opened item summaries and can skip records that fail state, key, content, or payload opening. PAT listing skips records it cannot open, and agent listing filters the remaining records to the agent flag. A returned exact match is positive evidence; zero matches do not prove absence or completeness. |
| Exact-ID PAT deletion acknowledgment | `pass-cli/src/main.rs`; `pass-cli/src/commands/personal_access_token/mod.rs`; `pass-cli/src/commands/personal_access_token/delete.rs`; `pass/src/utils.rs`; `pass/src/personal_access_token/delete.rs` | `pass-cli pat delete --pat-id=<retained_pat_id>` requires an 88-character ID ending in `==` (`is_id`), then passes that ID to the client. The client sends DELETE for that ID and applies the response success guard before the command prints `Personal access token deleted successfully`. No name lookup occurs. |
| Exact-ID item deletion acknowledgment | `pass-cli/src/commands/item/mod.rs`; `pass-cli/src/commands/item/delete.rs`; `pass/src/item/delete.rs` | The command passes the supplied `--share-id=<id>` and `--item-id=<id>` values to the client and prints `Item <item-id> deleted successfully` only after the delete response succeeds and returns. |
| Local logout and keyring cleanup | `pass-cli/src/main.rs`; `pass-cli/src/commands/logout.rs`; `pass-cli/src/features/mod.rs`; `pass-cli/src/features/keyring.rs`; `pass/src/logout.rs` | Both logout routes use the keyring provider's key removal, which deletes the profile root's scoped `ProtonPassCLI` credential and then the host-wide legacy `cli-local-key` credential that other profile roots may still use. `logout --force` takes the pre-session force route, attempts that cleanup for all key providers, removes local data, and then prints its success transcript. The ordinary logout route awaits remote session logout, then attempts the same key removal and removes local data. A root without its scoped credential copies the legacy credential when present; if neither exists and local data does, startup forces that logout. |
| Profile-root and startup behavior | `pass-cli/src/utils.rs`; `pass-cli/src/features/mod.rs`; `pass-cli/src/features/keyring.rs`; `pass-cli/src/main.rs`; `pass-cli/src/commands/info.rs`; `pass-auth/src/store.rs` | `PROTON_PASS_SESSION_DIR` is a profile root; pass-cli appends `.session`. Provider startup may maintain or invalidate profile, keyring, database, and authentication state, and may process core events, telemetry, or refreshed authentication before the requested command completes. |
| Session-info and audit schemas | `pass-cli/src/commands/info.rs`; `pass-cli/src/commands/agent/monitor.rs`; `pass/src/monitor.rs` | JSON info distinguishes user and agent/PAT sessions through its closed optional fields. Agent monitor serializes record, vault, object, action, payload, and time fields after resolving the named agent to a PAT ID. |

The v4 cleanup target is the exact retained PAT ID. The agent name remains a
diagnostic handle. Agent-create acknowledgment establishes that the remote PAT
exists but does not establish its ID. Before arming deletion, one listing must
return exactly one same-name record with a syntactically valid PAT ID and the
expected expiration interval. If the listing returns zero or multiple
same-name records, or one same-name record whose expiration is not an integer
inside the create interval, durably retain the name, token artifact, every
returned candidate PAT ID and expiration, item handle, and private state
directory. Keep the acknowledged agent resource present without asserting an
exact ID, set remote cleanup incomplete, make no delete or other provider call,
skip local cleanup, and return status 21 with the cleanup-incomplete
diagnostic.

Deletion uses only
`pass-cli pat delete --pat-id=<retained_pat_id>`. Acknowledgment requires
verified normal retirement, status 0, exact standard output
`Personal access token deleted successfully\n`, and empty standard error. Any
nonzero status, signal, timeout, malformed output, unverified retirement, or
other ambiguous result retains the PAT ID, pending request, captures, and
other handles; classifies the resource as `unknown` or `removing` under the
existing transition contract; returns status 21; and permits no second
mutation on resume.

These source-order facts establish parser and control-flow behavior for the
exact transcripts. The complete source manifest does not establish that the
observed executable was built from those bytes or that a live provider durably
applied a request. Executable binding and separately owner-authorized
live-disposable-provider qualification remain required.

From `$PROVISIONING_STAGING_ROOT`, the two exact commands are:

```zsh
python3 -I -B -S scripts/provision-age-admission-signer start \
  --request REQUEST.json \
  --state-directory NEW_DIR

python3 -I -B -S scripts/provision-age-admission-signer resume \
  --state-directory STATE_DIR
```

`start` requires a new state directory whose lexical parent equals
`request.private_parent`. Its ordered positive phases are `validated`,
`fixture-ready`, `item-present`, `primary-readback-verified` (the
routine-reader readback), `agent-present`,
`session-existing`, `recovery-readback-verified`, and then one terminal phase.
Before every provider mutation it persists the exact pending request, target,
captures, prior resource state, and `requesting` or `removing` state with file
and directory synchronization. A spawn failure restores the prior local state;
once a child is created, an unacknowledged effect is never treated as absent.
Recovery Agent login requires status zero, empty standard error, and exactly
two success lines: `Personal access token session created successfully`, then
`Successfully logged in as personal access token: <agent-name>`. An unmatched
transcript remains subject to the read-only session-info reconciliation path.

A source-test run may use only disposable fakes and ends with a value-free
`qualified-clean.json` marker, exact output `qualified-clean\n`, and
`production_eligible=false`. It proves source behavior, not live-provider
acceptance. The provisioner puts the fixture's checksum-verified `age`,
`age-keygen`, and `age-inspect` ahead of ambient tools on `PATH` for provider
readback and synthetic receipt creation; the local admitter rejects different
ambient bytes. A separately owner-authorized run against disposable real
provider resources uses `qualification="live-disposable-provider"`. Only its
schema-valid, value-free, fully cleaned result may set
`production_eligible=true`; the label alone does not prove the provider was
live.

Terminal disposition uses these closed successors and fixed relative names:

| Producer artifact | Closed schema | Fixed relative name |
| --- | --- | --- |
| Provisioning request | `issue286-provisioning/v4` | Owner-selected mode-`0600` request path |
| Producer state | `issue286-provisioning-state/v4` | `state.json` |
| Qualified-clean marker | `issue286-qualified-clean/v2` | `qualified-clean.json` |
| Ready-for-recovery marker | `issue286-ready-for-recovery/v2` | `ready-for-recovery.json` |
| Prepared commit record | `issue286-terminal-commit/v1` | `.terminal-commit.prepared` |
| Final commit record | `issue286-terminal-commit/v1` | `terminal-commit.json` |

Before creating either marker, the producer computes the canonical marker and
commit-record bytes in memory. It durably adds `terminal_plan` to
`state.json`. That object has exactly `bindings`, `commit_record`,
`marker`, and `outcome`. `commit_record` has exactly
`final_name="terminal-commit.json"` and `sha256`. `marker` has exactly
`relative_path` and `sha256`. The plan's `bindings`, `marker`, and
`outcome` equal the corresponding commit-record values. The qualified-clean
commit record has this exact closed shape:

```json
{
  "bindings": {
    "pass_cli": {
      "build_sha256": "5555555555555555555555555555555555555555555555555555555555555555",
      "version_stdout": "Proton Pass CLI 2.3.3 (abcdef0)\n"
    },
    "platform": "linux",
    "provider_schema": {
      "command_schema": "issue286-pass-cli-2.3.3-provider-commands/v4",
      "source_commit": "51a4c9b110a0ffe6e81f4f5d3877b9e5a0c24112",
      "source_manifest_sha256": "95c0f8d872b308adb741cc21541a090ca4842cb894ece48370938955cb42ae6b"
    },
    "reviewed_source": {
      "commit": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "manifest_sha256": "6666666666666666666666666666666666666666666666666666666666666666"
    }
  },
  "marker": {
    "relative_path": "qualified-clean.json",
    "sha256": "7777777777777777777777777777777777777777777777777777777777777777"
  },
  "outcome": "qualified-clean",
  "schema": "issue286-terminal-commit/v1"
}
```

The ready-for-recovery form changes only `marker.relative_path` to
`ready-for-recovery.json` and `outcome` to `ready-for-recovery`; its
marker digest and bindings come from that production operation. Canonical JSON
uses ASCII with escaped non-ASCII characters, two-space indentation,
lexicographically sorted keys, and one final newline. The marker SHA-256 is
over the exact canonical marker bytes. The commit-record SHA-256 in
`terminal_plan` is over the exact canonical commit-record bytes. The record
does not contain its own digest, the producer-state digest, or the prepared or
final filename. The production request binds the complete producer-state bytes
separately, so no digest relation is circular.

Production changes the same request only as follows:

```json
{
  "mode": "production",
  "qualification": null,
  "qualified_clean": {
    "commit_record": {
      "path": "/private-operation/evidence/terminal-commit.json",
      "sha256": "8888888888888888888888888888888888888888888888888888888888888888"
    },
    "marker": {
      "path": "/private-operation/evidence/qualified-clean.json",
      "sha256": "7777777777777777777777777777777777777777777777777777777777777777"
    },
    "producer_state": {
      "path": "/private-operation/evidence/state.json",
      "sha256": "9999999999999999999999999999999999999999999999999999999999999999"
    }
  }
}
```

Those three values replace their qualification counterparts; every other
required member remains. Before starting a provider child, production
canonicalizes and validates all three bound files. They must be owner-private
regular files in one operation directory. The producer state must carry the
qualified-clean outcome and prepared terminal plan; the marker and final
commit-record names and digests must match that plan; the commit record must
have the exact closed shape above; and its bindings must match the marker,
producer state, and current request. Missing, prepared-only, noncanonical,
mismatched, cross-operation, or non-committed combinations are rejected.
Production also requires prior live-disposable evidence whose reviewed source,
`pass-cli` version/build, platform, provider schema, cleanup checks, and
remote-resource disposition match. The producer request's `sessions` must
equal the production request's `sessions`, so evidence qualified through one
routine reader, profile root, or enrollment cannot open production through
another. The producer state must carry a valid `bindings.owner_id`. Requests
and states under `issue286-provisioning/v2` or
`issue286-provisioning-state/v2` are rejected, so earlier qualified-clean
evidence cannot be reused; run a fresh qualification. Production then creates
a fresh internal synthetic fixture, whose randomized commits may differ from
the qualification fixture. No synthetic commit is a production binding. A successful production run
removes the signer private key, item template, agent token, receipts, builder
inputs, and fixture bytes. It retains bounded private lifecycle handles and one
public artifact: the mode-`0600` `private/admission-ed25519.pub` named by
`state.json` `artifacts.signer_public`. Before commit it verifies that file's
SHA-256 and SSH fingerprint against
`bindings.fixture.document.signer.public_key_sha256` and `.fingerprint`. It
then commits `ready-for-recovery.json`, emits exact `ready-for-recovery\n`, and
still grants no GitHub mutation authority. Qualification and rollback also
remove the public key, and no private-key bytes are retained locally.

The item template has exactly one custom section `SSH` with exactly one hidden
field `private_key` holding the signer text. The adapter and the revoked probe
select it as `SSH.private_key`. Pinned create trims the section and field names
and the hidden value, and human `item view` prints the value followed by one
LF. Readback is therefore byte-identical only for a key that ends in exactly
one LF; `ssh-keygen` output does, and the adapter's fingerprint check remains
the guard.

The helper gives signer private bytes only to mode-`0600` signer/template files
and provider storage; they never enter argv, any environment, state JSON,
terminal evidence, standard output, or standard error. The agent token remains
in its private file and enters only the single `pass-cli login` child
environment with any exact `PROTON_PASS_PERSONAL_ACCESS_TOKEN=` prefix
removed. Neither state, argv, nor terminal output records which accepted
shape the provider printed. Other child environments,
including Git, remove the token and reason first. Only selected-field
readback/probe children receive
`PROTON_PASS_AGENT_REASON=age-admission signing-key retrieval`.

Provider-required IDs and names may occur in the exact private child argv and
state. Linux forces the D-Bus keyring; Darwin removes that override. The
owner root and the selected primary Agent or PAT root are existing Proton
profile roots; pass-cli appends `.session` to each root. The recovery
enrollment uses its own task-created profile root,
which does not isolate the shared legacy keyring credential. All use the OS
keyring, update checks disabled, and the verified staged age directory. Every
provider observation may maintain or invalidate profile,
keyring, database, and authentication state, process core events and telemetry,
or persist refreshed authentication. Independent authorization therefore
requires an approved effect-bearing observation of the existing routine-reader
profile, exact recovery readback, one exact audit event, revocation, a direct
post-revocation selected-field failure without readiness, and a
still-successful routine-reader readback. A separate directory alone is not
proof; another authorized enrollment may be on the same host.

The terminal results are closed and byte-exact:

| Result | Status and terminal bytes | Meaning |
| --- | --- | --- |
| Qualified clean | 0; `qualified-clean\n`; empty stderr | Disposable item and exact retained recovery PAT removed, revoked probe failed, routine-reader readback still passed, local evidence cleaned, and every child group absent |
| Ready for recovery | 0; `ready-for-recovery\n`; empty stderr | Production resources verified, retained only by private handles and the bound signer public key, and every child group absent; separate recovery authorization still required |
| Failed or rolled back | 1; empty stdout; `age-admission signer provisioning failed\n` | No success evidence; provider failure, rollback, local finalization, or durable classification failed |
| Reconciliation required | 20; empty stdout; `age-admission signer provisioning requires reconciliation\n` | A create or login effect or its process-group retirement is unknown; stop as an incident |
| Cleanup incomplete | 21; empty stdout; `age-admission signer provisioning cleanup incomplete\n` | A delete or logout effect, local cleanup, or local/read-only process-group retirement is unknown; stop as an incident |
| Interrupted | `128 + signal`; empty stdout; `age-admission signer provisioning interrupted\n` | Every child group is absent and the provider state and retained evidence are durable |

A local Git child whose retirement is unverified before a validated state
exists also returns 21 with the cleanup-incomplete diagnostic, but without a
state record. `start` has not yet created its state directory and creates
none. `resume` leaves `state.json` and its captures byte-identical, so an
existing state keeps its prior classification and pending request; status 21
is then the only report that a local Git group may survive. Unverified
retirement takes precedence over a latched signal.

Qualified clean is limited to task-created disposable provider resources, the
task-created recovery enrollment, and task-local sensitive artifacts. It does not
claim that preexisting owner or selected routine-reader profiles were
unchanged. An unchanged owner ID shows only that the same user login answered
each owner check. An unverified
or damaged existing profile is an incident and cannot produce qualification
success. Ordinary startup maintenance already named in the approved
live-operation boundary is not an unknown item, agent, or login effect.

The first `HUP`, `INT`, or `TERM` fixes the signal status. Later signals only
latch: they cannot replace that status, re-enter finalization, extend either
retirement deadline, or authorize another provider effect. A non-`ESRCH`
group probe error remains uncertain and is retried only within the current
fixed deadline; only a later `ESRCH` proves absence. Every child leader must be
reaped and its process group proved absent before interruption or success is
reported.

A signal latched after durable mutation arming but before process creation
restores the prior resource state without a provider call and retains the local
evidence. After process creation, only accepted source-ordered item-create or
agent-create output may settle that resource as present; every other ambiguous
provider mutation remains `unknown` with its pending request, captures,
handles, and artifacts retained. Interruption adds no retry, read, logout,
revocation, deletion, or cleanup provider call.

A signal that arrives while a failed run is rolling back is handled the same
way. If it arrives after a rollback deletion is durably armed and before that
process exists, the helper restores the resource, records
`remote-cleanup-incomplete`, and makes no provider call. If it arrives after a
rollback deletion or logout is acknowledged and durably recorded, the helper
takes no further rollback step, local cleanup, or provider call, and keeps the
resources, handles, and pending request as recorded. It records
`remote-cleanup-incomplete` when the agent, item, or session is in any state
other than absent or removed, and `local-cleanup-incomplete` otherwise; an
outcome that is already classified is left unchanged. If it arrives during
rollback's local cleanup, that cleanup finishes and records `rolled-back`.
Once the rollback classification is durable, the helper returns
`128 + first signal` with the interrupted diagnostic. If it cannot write the
classification durably, it returns 1.

Only normal retirement with status 0, bounded command-specific stdout, and
empty stderr acknowledges a provider request. The two pinned create commands
may also be settled by a complete source-ordered schema-valid stdout capture
with empty stderr after lost final status; a known nonzero status never settles.
Otherwise the resource becomes `unknown`. A metadata listing proves only a
positive returned record. Zero matches never prove absence, deletion,
ownership, or completeness.

`resume` converts durable `requesting` or `removing` state to `unknown` before
interpretation and performs at most one appropriate item, agent, or session
observation. It never polls, retries the ambiguous business mutation, logs in
or out, repairs readiness, deletes evidence, or continues to the next phase.
The observation still has the provider startup effects covered by the approved
live-operation boundary. Preserve the state directory and all candidate or
known handles for a separately owner-authorized incident disposition; this
helper deliberately exposes no incident-mutation interface.

Qualification cleanup is ordered: acknowledged exact retained-PAT-ID deletion,
direct revoked-session probe failure without readiness, successful
routine-reader readback (for `owner`, after the owner-ID check) and receipt
verification, acknowledged exact-ID item deletion,
acknowledged local logout, then bounded local cleanup and terminal disposition.
Do not advance past an unknown state.

For either successful outcome, the producer first checks the signal latch and
blocks catchable termination for the no-child filesystem commit. While signals
remain blocked, it durably writes the prepared state plan, writes and fsyncs the
marker and its directory, writes the canonical commit record exclusively as
`.terminal-commit.prepared`, fsyncs that file, and syncs the directory while
the record is still non-authoritative. It then performs exactly one atomic
rename from `.terminal-commit.prepared` to `terminal-commit.json`. That
rename is the publication commit point. The final name must be absent before
entry. No cleanup, state write, directory sync, or other fallible filesystem
work occurs after a successful rename; signals remain blocked through the
fixed terminal bytes and process exit. A later terminal-output failure does not
revoke or relabel the committed disposition.

Any failure before the rename leaves no final commit record. The producer
restores signal delivery, reports failure, and, when state can still be
durably updated, records `local-cleanup-incomplete`. A complete marker or
prepared record that survives failed cleanup remains non-authoritative
diagnostic evidence. Production rejects it because the final commit record is
absent or does not match the bound prepared plan. A signal before commit entry
prevents publication; a signal deferred after entry cannot replace a completed
commit. No spawn, provider call, or cleanup wait occurs under the mask. The
existing SIGKILL and host-loss limits remain: recovery trusts a final record
only when all bound files are present and validate, and absence fails closed.

Once production succeeds, keep its item, authorized enrollments, and state
directory until a separately authorized replacement is accepted; the recovery
steps below read the retained public key from that directory. Never update the
stored signer in place.

## Recover trust when the current private signer is lost

The recovery pull request is the reviewed issue #286 integration plus the
single replacement of `.github/age-admission/allowed_signers`. It contains no
unrelated work. The allowed-signers file must contain exactly one record with
principal `repository-owner`, namespace
`nisavid/dotfiles/age-admission/v1`, key type `ssh-ed25519`, and the public half
whose fingerprint is `NEW_SIGNER_FINGERPRINT`.

Derive that record from the public key retained by the production run, and
require the candidate file to be byte-equal to it. The record uses the fixture
builder's canonical allowed-signers format. The block first requires the
committed production `ready-for-recovery` disposition: the final commit record
and marker must match the `terminal_plan` in `state.json`, and the marker's
listing, readback, and audit checks must all be true.

```zsh
set -euo pipefail
umask 077
: "${PROVISIONING_STATE_DIR:?set the production provisioning state directory}"
: "${NEW_SIGNER_FINGERPRINT:?set the accepted new signer fingerprint}"
: "${RECOVERY_CHECKOUT:?set a checkout containing the recovery head}"
: "${RECOVERY_HEAD:?set the reviewed recovery pull request head commit}"

file_mode() {
  stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"
}
file_uid() {
  stat -c '%u' "$1" 2>/dev/null || stat -f '%u' "$1"
}
file_sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk 'NR == 1 { print $1 }'
  else
    sha256sum "$1" | awk 'NR == 1 { print $1 }'
  fi
}

test -d "$PROVISIONING_STATE_DIR"
test ! -L "$PROVISIONING_STATE_DIR"
test "$(file_mode "$PROVISIONING_STATE_DIR")" = 700
test "$(file_uid "$PROVISIONING_STATE_DIR")" = "$EUID"
for name in state.json terminal-commit.json ready-for-recovery.json; do
  test -f "$PROVISIONING_STATE_DIR/$name"
  test ! -L "$PROVISIONING_STATE_DIR/$name"
  test "$(file_mode "$PROVISIONING_STATE_DIR/$name")" = 600
  test "$(file_uid "$PROVISIONING_STATE_DIR/$name")" = "$EUID"
done
production_signer_binding() {
  python3 -I -B -S - "$PROVISIONING_STATE_DIR" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

state_directory = Path(sys.argv[1])


def load(name):
    data = (state_directory / name).read_bytes()
    return data, json.loads(data.decode("ascii"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


_state_bytes, state = load("state.json")
commit_bytes, commit = load("terminal-commit.json")
marker_bytes, marker = load("ready-for-recovery.json")
plan = state["terminal_plan"]
required_checks = (
    "agent_listing",
    "audit",
    "item_listing",
    "primary_readback",
    "recovery_readback",
)
if (
    state["mode"] != "production"
    or state["outcome"] != "ready-for-recovery"
    or state["artifacts"]["signer_public"] != "private/admission-ed25519.pub"
    or plan["outcome"] != "ready-for-recovery"
    or plan["commit_record"]
    != {"final_name": "terminal-commit.json", "sha256": digest(commit_bytes)}
    or plan["marker"]
    != {"relative_path": "ready-for-recovery.json", "sha256": digest(marker_bytes)}
    or commit["schema"] != "issue286-terminal-commit/v1"
    or commit["outcome"] != "ready-for-recovery"
    or commit["marker"] != plan["marker"]
    or commit["bindings"] != plan["bindings"]
    or marker["schema"] != "issue286-ready-for-recovery/v2"
    or marker["outcome"] != "ready-for-recovery"
    or marker["checks"] != state["checks"]
    or any(marker["checks"][name] is not True for name in required_checks)
):
    raise SystemExit("production ready-for-recovery disposition is invalid")
signer = state["bindings"]["fixture"]["document"]["signer"]
print(signer["fingerprint"], signer["public_key_sha256"])
PY
}
provisioning_signer=$(production_signer_binding)

signer_public=$PROVISIONING_STATE_DIR/private/admission-ed25519.pub
test -f "$signer_public"
test ! -L "$signer_public"
test "$(file_mode "$signer_public")" = 600
test "$(file_uid "$signer_public")" = "$EUID"
test "$(file_sha256 "$signer_public")" = "${provisioning_signer#* }"
actual_fingerprint=$(ssh-keygen -lf "$signer_public" -E sha256 |
  awk 'NR == 1 { print $2 }')
test "$actual_fingerprint" = "${provisioning_signer%% *}"
test "$actual_fingerprint" = "$NEW_SIGNER_FINGERPRINT"
read -r key_type key_blob key_comment <"$signer_public"
test "$key_type" = ssh-ed25519

signers_path=.github/age-admission/allowed_signers
signers_record=$(git -C "$RECOVERY_CHECKOUT" ls-tree "$RECOVERY_HEAD" -- \
  "$signers_path")
expected_object=$(printf \
  'repository-owner namespaces="nisavid/dotfiles/age-admission/v1" %s %s\n' \
  "$key_type" "$key_blob" | git -C "$RECOVERY_CHECKOUT" hash-object --stdin)
test "$signers_record" = "100644 blob $expected_object"$'\t'"$signers_path"
```

Git computes the expected object ID from standard input without writing an
object or applying filters, so an equal tree record means the candidate file
is exactly that one record, stored with mode `100644`. The integrity gate
requires that mode of the trusted base's allowed-signers entry, so any other
mode would block every admission after the merge.

Before requesting an exception:

1. Refresh `main` and the recovery pull request. Record the exact base and head,
   public pull ref, reviewed changed-path allowlist, tree/object IDs, source
   digests, new signer fingerprint, and all test/review results.
2. Do not extract the private key. The block above requires the committed
   production disposition with true primary and recovery readbacks. Each
   readback retrieved the stored key through the reviewed adapter, signed in
   the existing namespace for `repository-owner`, and verified the signature
   against an allowed-signers record built from the public key bytes bound by
   `bindings.fixture.document.signer.public_key_sha256`. With the byte
   equality above, this shows that the candidate allowed-signers file accepts
   the stored private key.
3. Require every unrelated hosted check to pass at the recovery head, at least
   one current approving review, resolved conversations, and a linear merge.
   The trusted age check is expected to reject the candidate because the base
   still trusts only the unavailable signer.
4. Verify that the activation sentinel and existing admission paths are already
   present on live `main`. That proves the one-time bootstrap path is
   inapplicable.

### Stage the reviewed recovery collector

Stage `scripts/prepare-age-admission-recovery-preimage` from its raw blob at
the reviewed source commit in the verified source manifest. Do not invoke the
candidate or worktree pathname, and do not fetch implicitly. Take the manifest
SHA-256 from the latest reviewed-source record. The collector's expected
SHA-256 is its manifest entry, never a hash of the staged file. The staged copy
stays mode `0600` in a new mode-`0700` directory, and `python3` runs it. Run
the preimage launcher below in the same shell, or carry both collector
variables into it unchanged.

```zsh
set -euo pipefail
umask 077
: "${REVIEWED_SOURCE_REPOSITORY:?set the reviewed object database}"
: "${RECOVERY_REVIEWED_SOURCE:?set the reviewed source commit}"
: "${REVIEWED_SOURCE_MANIFEST:?set the private reviewed source manifest}"
: "${REVIEWED_SOURCE_MANIFEST_SHA256:?set the manifest SHA-256 from the latest reviewed-source record}"
: "${RECOVERY_COLLECTOR_STAGING:?set a new private collector directory}"

file_mode() {
  stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"
}
file_sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk 'NR == 1 { print $1 }'
  else
    sha256sum "$1" | awk 'NR == 1 { print $1 }'
  fi
}
reviewed_manifest_entry() {
  python3 -I -B -S - "$REVIEWED_SOURCE_MANIFEST" "$1" "$2" <<'PY'
import json
import re
import sys

path, commit, name = sys.argv[1:]
with open(path, encoding="ascii") as stream:
    document = json.load(stream)
entries = document.get("entries") if isinstance(document, dict) else None
if (
    not isinstance(entries, list)
    or set(document) != {"commit", "entries", "schema"}
    or document["schema"] != "issue286-reviewed-source-manifest/v1"
    or document["commit"] != commit
):
    raise SystemExit("reviewed source manifest binding is invalid")
matches = [
    entry
    for entry in entries
    if isinstance(entry, dict) and entry.get("path") == name
]
if (
    len(matches) != 1
    or set(matches[0]) != {"mode", "path", "sha256"}
    or matches[0]["mode"] not in {"100644", "100755"}
    or not isinstance(matches[0]["sha256"], str)
    or re.fullmatch(r"[0-9a-f]{64}", matches[0]["sha256"], re.ASCII) is None
):
    raise SystemExit("reviewed source manifest entry is invalid")
print(matches[0]["mode"], matches[0]["sha256"])
PY
}

test "$(file_sha256 "$REVIEWED_SOURCE_MANIFEST")" = \
  "$REVIEWED_SOURCE_MANIFEST_SHA256"
collector_source=scripts/prepare-age-admission-recovery-preimage
collector_entry=$(reviewed_manifest_entry "$RECOVERY_REVIEWED_SOURCE" \
  "$collector_source")
collector_record=$(git -C "$REVIEWED_SOURCE_REPOSITORY" ls-tree \
  "$RECOVERY_REVIEWED_SOURCE" -- "$collector_source")
test -n "$collector_record"
test "${collector_record%% *}" = "${collector_entry%% *}"
collector_object=${${collector_record#* }#* }
collector_object=${collector_object%%$'\t'*}

staging_parent=$(cd -P -- "${RECOVERY_COLLECTOR_STAGING:h}" && pwd -P)
RECOVERY_COLLECTOR_STAGING=$staging_parent/${RECOVERY_COLLECTOR_STAGING:t}
test ! -e "$RECOVERY_COLLECTOR_STAGING"
test ! -L "$RECOVERY_COLLECTOR_STAGING"
mkdir -m 0700 -- "$RECOVERY_COLLECTOR_STAGING"
RECOVERY_PREIMAGE_COLLECTOR=$RECOVERY_COLLECTOR_STAGING/${collector_source:t}
RECOVERY_PREIMAGE_COLLECTOR_SHA256=${collector_entry#* }
unverified_collector=$RECOVERY_PREIMAGE_COLLECTOR.unverified
(
  set -C
  git -C "$REVIEWED_SOURCE_REPOSITORY" cat-file blob "$collector_object" \
    >"$unverified_collector"
)
chmod 0600 "$unverified_collector"
test "$(file_sha256 "$unverified_collector")" = \
  "$RECOVERY_PREIMAGE_COLLECTOR_SHA256"
mv -- "$unverified_collector" "$RECOVERY_PREIMAGE_COLLECTOR"
test "$(file_mode "$RECOVERY_COLLECTOR_STAGING")" = 700
test "$(file_mode "$RECOVERY_PREIMAGE_COLLECTOR")" = 600
test "$(file_sha256 "$RECOVERY_PREIMAGE_COLLECTOR")" = \
  "$RECOVERY_PREIMAGE_COLLECTOR_SHA256"
```

A collector whose bytes differ from the reviewed blob fails here, before it
runs, and never reaches `RECOVERY_PREIMAGE_COLLECTOR`. The launcher and entry
gate below repeat that comparison against the same manifest digest.

### Revalidate the administrative preimage

Prepare the recovery input with
`scripts/prepare-age-admission-recovery-preimage`. The helper is GitHub
read-only: it uses explicit REST `GET` requests plus one source-owned GraphQL
query over `POST` to check current approval and paginate review-thread
resolution. It cannot accept a caller query, send a GraphQL mutation, call a
REST mutation, merge, enable
auto-merge, or change protection.

Use the collector staged above. `RECOVERY_PREIMAGE_COLLECTOR_SHA256` is its
reviewed manifest digest, not a hash taken from the staged file; the entry gate
checks both that digest and the digest embedded in `ready.json`.

The frozen planning input observed these classic `main` protections. Its
required-check rows are an example: they show the set that protection required
at that snapshot.

| Setting | Observed value |
| --- | --- |
| Required checks (example: snapshot set) | `check conventional commit compliance` (`15368`), `CodeRabbit` (`347564`), `zsh deployment portability` (`15368`), and `Verify trusted base against candidate data` (`15368`) |
| Required-check sources (example: snapshot set) | `CodeRabbit` reports a commit status created by `coderabbitai[bot]` (`136622811`); the other checks report check runs from app `15368` |
| Strict checks | enabled |
| Pull-request review | one approval; stale reviews dismissed |
| Administrator enforcement | enabled |
| Linear history | required |
| Conversation resolution | required |
| Force pushes and deletions | disabled |
| Required signatures, branch lock, and fork syncing | disabled |
| Effective rules and rulesets | none observed |

The collector fixes no exact count and no check name other than the
trusted-base check. Live protection must require exactly the required checks
recorded in the request, each with the app ID recorded there. The collector
accepts 1 to 64 recorded checks with unique contexts, and they must include
`Verify trusted base against candidate data`, the only check the exception
removes. Every recorded check must name a positive app ID. Classic protection
reports a check that any source may satisfy with `"app_id": null`, and the
collector rejects that record, so pin each required check to its app before
collection. With only the trusted-base check required, the exception PATCH
body is `{"strict": true, "checks": []}`. GitHub's handling of an empty
`checks` list is assumed, not verified against GitHub; if the observed
exception state differs, the procedure fails closed: it refuses the merge and
attempts verified restoration, exiting 125 if restoration cannot be verified.

This snapshot is only a planning precondition. Establish the merge freeze
described below before this collection. Build
the canonical request in a caller-owned mode-`0700` private parent outside both
checkouts. The request contains only public repository evidence, but its mode
and path rules are the same as the bounded recovery evidence.
`RECOVERY_REVIEWED_SOURCE` is the reviewed source commit that must occur in the
pull request's complete commit list; it is not a candidate-supplied authority.
The `checks` and `sources` lists below hold the example snapshot set. Before
building the request, replace both lists with live protection's required checks
and their sources as the reviewed planning input records them, one source per
check.

```zsh
set -euo pipefail
umask 077

file_mode() {
  stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"
}
file_uid() {
  stat -c '%u' "$1" 2>/dev/null || stat -f '%u' "$1"
}
file_nlink() {
  stat -c '%h' "$1" 2>/dev/null || stat -f '%l' "$1"
}
file_sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk 'NR == 1 { print $1 }'
  else
    sha256sum "$1" | awk 'NR == 1 { print $1 }'
  fi
}

: "${RECOVERY_PR_NUMBER:?set the reviewed recovery pull request number}"
: "${RECOVERY_BASE:?set the recovery pull request's current base commit}"
: "${RECOVERY_HEAD:?set the reviewed recovery pull request head commit}"
: "${RECOVERY_REVIEWED_SOURCE:?set the reviewed source commit}"
: "${RECOVERY_PREIMAGE_PRIVATE_PARENT:?set an external mode-0700 directory}"
: "${RECOVERY_PREIMAGE_COLLECTOR:?set the staged reviewed raw helper path}"
: "${RECOVERY_PREIMAGE_COLLECTOR_SHA256:?set its reviewed SHA-256}"
REPOSITORY=nisavid/dotfiles
test "$REPOSITORY" = nisavid/dotfiles
test ! -L "$RECOVERY_PREIMAGE_PRIVATE_PARENT"
RECOVERY_PREIMAGE_PRIVATE_PARENT=$(
  cd -P -- "$RECOVERY_PREIMAGE_PRIVATE_PARENT" && pwd -P
)
test -d "$RECOVERY_PREIMAGE_PRIVATE_PARENT"
test "$(file_mode "$RECOVERY_PREIMAGE_PRIVATE_PARENT")" = 700
test "$(file_uid "$RECOVERY_PREIMAGE_PRIVATE_PARENT")" = "$EUID"

collector_parent=$(
  cd -P -- "${RECOVERY_PREIMAGE_COLLECTOR:h}" && pwd -P
)
RECOVERY_PREIMAGE_COLLECTOR=$collector_parent/${RECOVERY_PREIMAGE_COLLECTOR:t}
test "$(file_mode "$collector_parent")" = 700
test "$(file_uid "$collector_parent")" = "$EUID"
test -f "$RECOVERY_PREIMAGE_COLLECTOR"
test ! -L "$RECOVERY_PREIMAGE_COLLECTOR"
test "$(file_mode "$RECOVERY_PREIMAGE_COLLECTOR")" = 600
test "$(file_uid "$RECOVERY_PREIMAGE_COLLECTOR")" = "$EUID"
test "$(file_nlink "$RECOVERY_PREIMAGE_COLLECTOR")" = 1
test "${#RECOVERY_PREIMAGE_COLLECTOR_SHA256}" = 64
case "$RECOVERY_PREIMAGE_COLLECTOR_SHA256" in
  *[!0-9a-f]*) print -u2 -- 'invalid reviewed collector SHA-256'; exit 1 ;;
esac
test "$(file_sha256 "$RECOVERY_PREIMAGE_COLLECTOR")" = \
  "$RECOVERY_PREIMAGE_COLLECTOR_SHA256"

RECOVERY_PREIMAGE_REQUEST=$RECOVERY_PREIMAGE_PRIVATE_PARENT/request.json
python3 -I -B -S - "$RECOVERY_PREIMAGE_REQUEST" "$RECOVERY_PR_NUMBER" \
  "$RECOVERY_BASE" "$RECOVERY_HEAD" "$RECOVERY_REVIEWED_SOURCE" <<'PY'
import json
import os
import stat
import sys

path, number, base, head, source = sys.argv[1:]
root = "https://api.github.com/repos/nisavid/dotfiles/branches/main/protection"
# Example: the snapshot set. Record the reviewed required checks and sources.
checks = [
    {"context": "check conventional commit compliance", "app_id": 15368},
    {"context": "CodeRabbit", "app_id": 347564},
    {"context": "zsh deployment portability", "app_id": 15368},
    {
        "context": "Verify trusted base against candidate data",
        "app_id": 15368,
    },
]
sources = [
    {
        "context": "check conventional commit compliance",
        "source": "check-run",
        "app_id": 15368,
    },
    {
        "context": "CodeRabbit",
        "source": "commit-status",
        "creator_id": 136622811,
        "creator_login": "coderabbitai[bot]",
    },
    {
        "context": "zsh deployment portability",
        "source": "check-run",
        "app_id": 15368,
    },
    {
        "context": "Verify trusted base against candidate data",
        "source": "check-run",
        "app_id": 15368,
    },
]
reviewers = [{"id": 136622811, "login": "coderabbitai[bot]"}]
protection = {
    "url": root,
    "required_status_checks": {
        "url": root + "/required_status_checks",
        "strict": True,
        "contexts": [record["context"] for record in checks],
        "contexts_url": root + "/required_status_checks/contexts",
        "checks": checks,
    },
    "required_pull_request_reviews": {
        "url": root + "/required_pull_request_reviews",
        "dismiss_stale_reviews": True,
        "require_code_owner_reviews": False,
        "require_last_push_approval": False,
        "required_approving_review_count": 1,
    },
    "required_signatures": {
        "url": root + "/required_signatures",
        "enabled": False,
    },
    "enforce_admins": {"url": root + "/enforce_admins", "enabled": True},
    "required_linear_history": {"enabled": True},
    "allow_force_pushes": {"enabled": False},
    "allow_deletions": {"enabled": False},
    "block_creations": {"enabled": False},
    "required_conversation_resolution": {"enabled": True},
    "lock_branch": {"enabled": False},
    "allow_fork_syncing": {"enabled": False},
}
request = {
    "schema": "issue286-recovery-preimage-request/v2",
    "repository": "nisavid/dotfiles",
    "branch": "main",
    "pull_request_number": int(number),
    "base_commit": base,
    "head_commit": head,
    "reviewed_source_commit": source,
    "required_checks": checks,
    "required_check_sources": sources,
    "trusted_reviewers": reviewers,
    "expected_protection": protection,
    "expected_effective_rules": [],
    "expected_rulesets": [],
}
data = (
    json.dumps(request, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    + "\n"
).encode("ascii")
fd = os.open(
    path,
    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
    0o600,
)
try:
    info = os.fstat(fd)
    if (
        not stat.S_ISREG(info.st_mode)
        or stat.S_IMODE(info.st_mode) != 0o600
        or info.st_uid != os.geteuid()
        or info.st_nlink != 1
    ):
        raise SystemExit("request was not created as mode 0600")
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise SystemExit("request write failed")
        view = view[written:]
    os.fsync(fd)
finally:
    os.close(fd)
PY
test -f "$RECOVERY_PREIMAGE_REQUEST"
test ! -L "$RECOVERY_PREIMAGE_REQUEST"
test "$(file_mode "$RECOVERY_PREIMAGE_REQUEST")" = 600
test "$(file_uid "$RECOVERY_PREIMAGE_REQUEST")" = "$EUID"
test "$(file_nlink "$RECOVERY_PREIMAGE_REQUEST")" = 1

RECOVERY_STATE_DIRECTORY=$RECOVERY_PREIMAGE_PRIVATE_PARENT/initial
preimage_stdout=$RECOVERY_PREIMAGE_PRIVATE_PARENT/initial.stdout
preimage_stderr=$RECOVERY_PREIMAGE_PRIVATE_PARENT/initial.stderr
test ! -e "$RECOVERY_STATE_DIRECTORY"
test ! -L "$RECOVERY_STATE_DIRECTORY"
test ! -e "$preimage_stdout"
test ! -L "$preimage_stdout"
test ! -e "$preimage_stderr"
test ! -L "$preimage_stderr"
test "$(file_sha256 "$RECOVERY_PREIMAGE_COLLECTOR")" = \
  "$RECOVERY_PREIMAGE_COLLECTOR_SHA256"
(
  set -C
  python3 -I -B -S "$RECOVERY_PREIMAGE_COLLECTOR" \
    --request "$RECOVERY_PREIMAGE_REQUEST" \
    --state-directory "$RECOVERY_STATE_DIRECTORY" \
    >"$preimage_stdout" 2>"$preimage_stderr"
)
test -f "$preimage_stdout"
test ! -L "$preimage_stdout"
test "$(file_mode "$preimage_stdout")" = 600
test "$(file_uid "$preimage_stdout")" = "$EUID"
test "$(file_nlink "$preimage_stdout")" = 1
test -f "$preimage_stderr"
test ! -L "$preimage_stderr"
test "$(file_mode "$preimage_stderr")" = 600
test "$(file_uid "$preimage_stderr")" = "$EUID"
test "$(file_nlink "$preimage_stderr")" = 1
test ! -s "$preimage_stderr"
printf 'recovery preimage ready\n' | cmp -s - "$preimage_stdout"
test -d "$RECOVERY_STATE_DIRECTORY"
test ! -L "$RECOVERY_STATE_DIRECTORY"
test "$(file_mode "$RECOVERY_STATE_DIRECTORY")" = 700
test "$(file_uid "$RECOVERY_STATE_DIRECTORY")" = "$EUID"
test -f "$RECOVERY_STATE_DIRECTORY/ready.json"
test ! -L "$RECOVERY_STATE_DIRECTORY/ready.json"
test "$(file_mode "$RECOVERY_STATE_DIRECTORY/ready.json")" = 600
test "$(file_uid "$RECOVERY_STATE_DIRECTORY/ready.json")" = "$EUID"
test "$(file_nlink "$RECOVERY_STATE_DIRECTORY/ready.json")" = 1
RECOVERY_PREIMAGE_READY_SHA256=$(file_sha256 \
  "$RECOVERY_STATE_DIRECTORY/ready.json")
```

The launcher invokes the only supported collector command with a new
state-directory path. The helper resolves `gh` through ordinary runtime
`PATH`, bounds every capture and page, records status and standard error for
each request, performs two complete observations, requires their relevant
state to agree, and writes `ready.json` last. Each canonical payload artifact has one shared producer-and-consumer
supported-input limit of 4 MiB (4,194,304 bytes). The collector rejects a
larger combined payload before creating its artifact or publishing readiness;
the entry gate below rejects an artifact above the same limit. Capture and
aggregate capture limits remain separate.

The expected failure of `Verify trusted base against candidate data` is the
sole prepared exception; an old-key receipt is neither required nor valid for
this recovery candidate. The request declares one source for each required
context. A check-run context is pinned by `app_id`, which must equal the
protection's app ID for that context. A commit-status context is pinned by its
creator's ID and login. The protection app ID and the status creator are
separate GitHub identities and are never compared. The exception context must
be a check run.

Both observations read check runs and commit statuses. The check-run read
explicitly requests GitHub's API-defined `filter=latest`. For each check-run
context, it retains the complete nonempty set and accepts repeated runs only
when every member is complete for the exact head with the required conclusion.
It never selects a newest ID or infers workflow lineage. The status read pages
through `commits/{head}/statuses` under the same page bounds and keeps the
full list in GitHub's order. Every status must name the exact head in its
`url`, and every status for a status-sourced context must carry the pinned
creator ID and login. The first status listed for a context is its latest only
when it is also strictly newest by `created_at` and by ID, and its
`updated_at` equals its `created_at`; any tie or disagreement fails. The
latest status of every context, required or unrelated, must be `success`;
superseded statuses may have any state. If CodeRabbit posts pending and success
within the same second, collection fails until a newer status appears. A
required context reported by the other source, a missing required result,
mixed or pending results, a foreign app or creator, a change between
observations, duplicate IDs, incomplete pagination, and any unrelated
non-success all fail closed.

The request's `trusted_reviewers` list pins App bot reviewers by exact ID and
login, and `ready.json` binds it. Each login must end in `[bot]`, because a
person with write access always has a repository association. A final-commit
`APPROVED` review with a submission time counts only when it is not from the
pull request's author and either GitHub reports its association as `OWNER`,
`MEMBER`, or `COLLABORATOR`, or its reviewer ID and login exactly match a
pinned bot. Only `coderabbitai[bot]` (`136622811`) is pinned. GitHub reports
its association as `NONE`, and no other `NONE`-association reviewer or bot is
trusted. Any other final-commit approval fails collection, so an unpinned bot's
approval of the head blocks readiness while it stands. GitHub's current
`reviewDecision` must be `APPROVED` on every review-thread page in both
observations, bound to the requested base and head commits. Historical
`CHANGES_REQUESTED` records remain in the evidence and do not veto a current
approval: GitHub retains an earlier change request even after the same reviewer
approves. The REST history must agree: each reviewer's latest approval, change
request, or dismissal is selected by submission time, independent of response
order. A comment does not replace that opinion. A current change request from
any reviewer blocks collection; a dismissed latest opinion does not count as
approval. Invalid timestamps or tied latest opinions fail closed. Another
reviewer's approval cannot clear a change request. The collector still requires
at least one qualifying latest opinion approving the final commit.

A current `CHANGES_REQUESTED` or `REVIEW_REQUIRED` decision, an absent or unknown
decision, any `PENDING` review, approvals of earlier commits only, and any
unresolved thread all fail collection.

Record the request, helper, and ready-file digests in the reviewed operational
handoff. The collector latches the first `HUP`, `INT`, or `TERM`; later signals
cannot replace its status, re-enter finalization, or extend either retirement
window. Retirement sends `TERM` to each registered process group, waits one
fixed grace window, sends `KILL`, and waits one more. Only `ESRCH` observed
after the leader is reaped proves a group absent. `EPERM`, which macOS returns
while a group holds only exiting or unreaped members, proves neither presence
nor absence, so retirement keeps waiting within those windows. The collector
reports interruption only after reaping every child leader, proving every
registered process group absent, and withholding `ready.json`. Once its state
directory exists, it also durably writes the mode-`0600` record
`interrupted.json` before returning `128 + first signal`:
`{"caught_signal":N,"outcome":"interrupted","schema":"issue286-recovery-preimage-interrupted/v1"}`.
The collector writes it through a synced temporary file and a rename, then
syncs the directory. If it cannot make the record durable, it removes the
record and exits 1. A leader that exits while a descendant remains forces
retirement and makes a normal collection fail. A group not proven absent after
the second window, or any signal-delivery error other than `EPERM` or `ESRCH`,
records `unverified-retirement`. That outcome writes no interruption record,
exits 1, retains the bounded state as diagnostic evidence, and cannot publish
readiness. A signal deferred after a completed `ready.json` commit leaves that
success in place and writes no record.

Malformed, noisy, incomplete, stale, or policy-drifted evidence likewise leaves
no ready file and grants no mutation authority. Start each later collection in
a new path. Immediately before the no-child `ready.json` commit, the collector
checks the signal latch; a signal before entry prevents publication, a
completed commit wins over a signal deferred after entry, and a failed commit
restores signal delivery before finalization. The entry gate below validates
every recorded artifact, repeats all reads in a fresh collection, and
compares the validated relevant state before it can arm restoration.

The minimal named exception request is:

> For issue #286 recovery PR `RECOVERY_PR_NUMBER` at exact head
> `RECOVERY_HEAD`, temporarily remove only the app-pinned required check
> `Verify trusted base against candidate data` from `main`, permit one squash
> merge after all unrelated protections pass, then restore and verify the exact
> required-check preimage before releasing the merge freeze.

GitHub applies this rule change to the branch, not only to the named pull
request. Before the owner approves it, pause auto-merge and merge queues, freeze
all other `main` merges, identify the sole operator, and verify no bot or person
will merge concurrently. Re-read live `main`, the protection digest, recovery
PR base/head, public pull ref, reviews, conversations, and unrelated checks
after the freeze. The merge freeze is a gate, not an assumption. It holds
merges into `main`; it does not hold unrelated repository activity.

The replay does not require repository-wide quiescence. `ready.json` binds the
raw digest of every capture for audit, and those captures embed repository and
App metadata that unrelated pushes and discussion change. Each collection
therefore compares its two observations, and writes as its observations
payload, only the validated relevant state: each complete observation with
exactly these documented incidental fields removed:

- `pushed_at`, `updated_at`, `size`, `open_issues`, `open_issues_count`,
  `stargazers_count`, `watchers`, `watchers_count`, `forks`, and `forks_count`
  in the pull request's embedded `base.repo` and `head.repo` records; and
- `updated_at` in each check run's embedded `app` record.

Each removed value must still be a well-formed GitHub timestamp or null, or a
nonnegative integer. No other field is removed, and no other timestamp is
ignored. The recovery pull request's own title, body, state, counters, and
timestamps; every other field of its `repo` records; its commits, reviews,
review threads, and requested reviewers; `main` and the pull head ref; every
check run and status with its app or creator identity and outcome; classic
protection; and rules all stay bound. A push to another branch or discussion
on another issue or pull request may proceed. A comment or edit on the
recovery pull request, a new check run or status for its head, a review, or a
change to protection, rules, or those recorded repository settings fails the
comparison.

The entry gate validates the original `ready.json` against the
owner-approved digest. It then runs a fresh collection in a new path, takes
that `ready.json`'s own digest as `RECOVERY_FRESH_READY_SHA256`, and validates
it independently, including every raw artifact. Both validated manifests must
agree on the request, collector, binding, and every payload digest, including
the relevant-state observations; their raw capture lists may differ. The gate
then validates the original bundle against its owner-approved digest again,
including every artifact, before selecting the mutation payloads. Drift in
the target pull request, `main`, head, reviewed source, protection, rules,
reviewer, approval, thread, check, or status identity or outcome, and any
malformed, incomplete, or tampered evidence, stop the gate before the
exception request. Then discard both collections. Take a new initial
collection in a new path, record its new ready-file digest in the handoff, and
obtain a fresh owner approval bound to that digest before arming the
exception.

This comparison does not make GitHub atomic. A change after the fresh
collection is not detected by the replay. Before its one merge attempt, the
state machine re-reads only the pull request's state, base, and head and live
`main`, and GitHub still enforces the remaining protections. Keep the merge
freeze through restoration.

Only the required-status-check subresource changes. Administrator enforcement,
the current approving review and stale-review rule, conversation resolution,
linear history, and the force-push and deletion bans remain enforced by GitHub
throughout the exception.

### Apply one exception, merge, and restore

These mutation commands are proposed and unrun. They require the explicit
owner authorization above.

Run the exception, one merge attempt, and restoration in one shell. The shell
arms restoration before the exception request because a failed request can
still have changed the server. One re-entrant-safe EXIT finalizer owns
restoration after any later `set -e` failure, failed comparison, or catchable
interruption. The first HUP, INT, or TERM fixes the eventual signal status.
The shell's handlers only latch later signals and never re-enter restoration,
but a terminal-generated INT or HUP also reaches the foreground `gh` child and
can kill an in-flight restoration or verification request; see the limits
after the script. A nonzero
exception PATCH never permits the merge, even if a subsequent read shows the
requested exception. A nonzero merge command is adjudicated only after
restoration by fresh pull-request and `main` reads; it is never retried.

```zsh
set -euo pipefail
: "${REPOSITORY:?set the repository}"
: "${RECOVERY_PR_NUMBER:?set the reviewed recovery pull request number}"
: "${RECOVERY_BASE:?set the recovery pull request base commit}"
: "${RECOVERY_HEAD:?set the reviewed recovery pull request head commit}"
: "${RECOVERY_STATE_DIRECTORY:?set the private recovery-state directory}"
: "${RECOVERY_PREIMAGE_REQUEST:?set the canonical preimage request path}"
: "${RECOVERY_PREIMAGE_READY_SHA256:?set the reviewed ready-file SHA-256}"
: "${RECOVERY_PREIMAGE_COLLECTOR:?set the staged reviewed raw helper path}"
: "${RECOVERY_PREIMAGE_COLLECTOR_SHA256:?set its reviewed SHA-256}"
: "${RECOVERY_FRESH_STATE_DIRECTORY:?set a new sibling state-directory path}"
: "${RECOVERY_REVIEWED_SOURCE:?set the reviewed source commit}"

test "$REPOSITORY" = nisavid/dotfiles
test "$RECOVERY_FRESH_STATE_DIRECTORY" != "$RECOVERY_STATE_DIRECTORY"
umask 077

file_sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk 'NR == 1 { print $1 }'
  else
    sha256sum "$1" | awk 'NR == 1 { print $1 }'
  fi
}

validate_recovery_ready() {
  python3 -I -B -S - "$1" "$RECOVERY_PREIMAGE_REQUEST" \
    "$RECOVERY_PREIMAGE_COLLECTOR" "$RECOVERY_PREIMAGE_COLLECTOR_SHA256" \
    "$2" "$REPOSITORY" "$RECOVERY_PR_NUMBER" "$RECOVERY_BASE" \
    "$RECOVERY_HEAD" "$RECOVERY_REVIEWED_SOURCE" <<'PY'
import copy
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

state = Path(sys.argv[1])
request_path = Path(sys.argv[2])
collector_path = Path(sys.argv[3])
collector_sha, ready_sha = sys.argv[4:6]
repository, pull_text, base, head, source = sys.argv[6:11]
uid = os.getuid()
sha_pattern = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
commit_pattern = re.compile(r"[0-9a-f]{40}\Z", re.ASCII)
login_pattern = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}(?:\[bot\])?\Z", re.ASCII)
artifact_pattern = re.compile(
    r"(?:captures|payloads)/[A-Za-z0-9._-]{1,160}\Z", re.ASCII
)
exception_context = "Verify trusted base against candidate data"
expected_limits = {
    "capture_stderr_bytes": 65536,
    "capture_stdout_bytes": 4194304,
    "capture_timeout_seconds": 30,
    "capture_total_bytes": 67108864,
    "max_artifacts": 256,
    "max_pages": 5,
    "page_size": 100,
    "ready_bytes": 1048576,
    "request_bytes": 1048576,
    "terminate_grace_seconds": 2,
    "total_timeout_seconds": 180,
}


def stop(message):
    raise ValueError(message)


def canonical(value):
    return (
        json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("ascii")


def no_duplicates(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            stop("duplicate JSON member")
        value[key] = item
    return value


def load_canonical(data):
    value = json.loads(
        data.decode("utf-8", "strict"),
        object_pairs_hook=no_duplicates,
        parse_constant=lambda _value: stop("non-finite JSON number"),
    )
    if canonical(value) != data:
        stop("noncanonical JSON")
    return value


def require_path(path):
    text = os.fspath(path)
    if not text.startswith("/") or os.path.normpath(text) != text:
        stop("path is not absolute and normalized")
    current = Path("/")
    for part in path.parts[1:]:
        current /= part
        if stat.S_ISLNK(os.lstat(current).st_mode):
            stop("symlink traversal")


def require_directory(path, mode=0o700):
    require_path(path)
    info = os.lstat(path)
    if (
        not stat.S_ISDIR(info.st_mode)
        or stat.S_IMODE(info.st_mode) != mode
        or info.st_uid != uid
    ):
        stop("private directory metadata")


def read_file(path, limit, *, allow_empty=False):
    require_path(path)
    descriptor = os.open(
        path,
        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0),
    )
    try:
        info = os.fstat(descriptor)
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_uid != uid
            or info.st_nlink != 1
            or info.st_size > limit
            or (not allow_empty and info.st_size == 0)
        ):
            stop("private file metadata")
        chunks = []
        remaining = limit + 1
        while remaining:
            chunk = os.read(descriptor, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > limit:
            stop("private file size")
        return data
    finally:
        os.close(descriptor)


def digest(data):
    return hashlib.sha256(data).hexdigest()


try:
    for value in (collector_sha, ready_sha):
        if sha_pattern.fullmatch(value) is None:
            stop("invalid expected digest")
    if repository != "nisavid/dotfiles" or not pull_text.isascii():
        stop("invalid recovery binding")
    pull_number = int(pull_text)
    if pull_number <= 0 or str(pull_number) != pull_text:
        stop("invalid pull number")
    if any(commit_pattern.fullmatch(value) is None for value in (base, head, source)):
        stop("invalid commit binding")

    require_directory(state.parent)
    require_directory(state)
    require_directory(request_path.parent)
    require_directory(collector_path.parent)
    require_directory(state / "captures")
    require_directory(state / "payloads")
    if set(os.listdir(state)) != {"captures", "payloads", "ready.json"}:
        stop("unexpected state entry")

    collector_data = read_file(collector_path, 1048576)
    if digest(collector_data) != collector_sha:
        stop("collector digest mismatch")
    request_data = read_file(request_path, 1048576)
    request = load_canonical(request_data)
    request_keys = {
        "base_commit", "branch", "expected_effective_rules", "expected_protection",
        "expected_rulesets", "head_commit", "pull_request_number", "repository",
        "required_check_sources", "required_checks", "reviewed_source_commit",
        "schema", "trusted_reviewers",
    }
    if not isinstance(request, dict) or set(request) != request_keys:
        stop("request schema")
    if (
        request["schema"] != "issue286-recovery-preimage-request/v2"
        or request["repository"] != repository
        or request["branch"] != "main"
        or request["pull_request_number"] != pull_number
        or request["base_commit"] != base
        or request["head_commit"] != head
        or request["reviewed_source_commit"] != source
        or request["expected_effective_rules"] != []
        or request["expected_rulesets"] != []
    ):
        stop("request binding")
    checks = request["required_checks"]
    if not isinstance(checks, list):
        stop("required checks")
    contexts = set()
    for record in checks:
        if not isinstance(record, dict) or set(record) != {"context", "app_id"}:
            stop("required-check schema")
        context, app_id = record["context"], record["app_id"]
        if (
            not isinstance(context, str)
            or not context
            or context in contexts
            or not isinstance(app_id, int)
            or isinstance(app_id, bool)
            or app_id <= 0
        ):
            stop("required-check value")
        contexts.add(context)
    if sum(record["context"] == exception_context for record in checks) != 1:
        stop("recovery exception")
    sorted_checks = sorted(checks, key=lambda record: (record["context"], record["app_id"]))
    app_ids = {record["context"]: record["app_id"] for record in checks}
    sources = request["required_check_sources"]
    if not isinstance(sources, list) or len(sources) != len(checks):
        stop("required-check sources")
    source_contexts = set()
    for record in sources:
        if not isinstance(record, dict):
            stop("required-check source schema")
        kind = record.get("source")
        if kind == "check-run":
            source_keys = {"app_id", "context", "source"}
        elif kind == "commit-status":
            source_keys = {"context", "creator_id", "creator_login", "source"}
        else:
            stop("required-check source kind")
        if set(record) != source_keys:
            stop("required-check source schema")
        context = record["context"]
        if not isinstance(context, str) or context not in app_ids or context in source_contexts:
            stop("required-check source context")
        source_contexts.add(context)
        if kind == "check-run":
            if (
                not isinstance(record["app_id"], int)
                or isinstance(record["app_id"], bool)
                or record["app_id"] != app_ids[context]
            ):
                stop("required-check source app")
        elif (
            context == exception_context
            or not isinstance(record["creator_id"], int)
            or isinstance(record["creator_id"], bool)
            or record["creator_id"] <= 0
            or not isinstance(record["creator_login"], str)
            or login_pattern.fullmatch(record["creator_login"]) is None
        ):
            stop("required-check source creator")
    sorted_sources = sorted(sources, key=lambda record: record["context"])
    reviewers = request["trusted_reviewers"]
    if not isinstance(reviewers, list):
        stop("trusted reviewers")
    reviewer_ids = set()
    reviewer_logins = set()
    for record in reviewers:
        if not isinstance(record, dict) or set(record) != {"id", "login"}:
            stop("trusted-reviewer schema")
        reviewer_id, login = record["id"], record["login"]
        if (
            not isinstance(reviewer_id, int)
            or isinstance(reviewer_id, bool)
            or reviewer_id <= 0
            or reviewer_id in reviewer_ids
            or not isinstance(login, str)
            or login_pattern.fullmatch(login) is None
            or not login.endswith("[bot]")
            or login in reviewer_logins
        ):
            stop("trusted-reviewer identity")
        reviewer_ids.add(reviewer_id)
        reviewer_logins.add(login)
    sorted_reviewers = sorted(reviewers, key=lambda record: record["id"])

    ready_data = read_file(state / "ready.json", 1048576)
    if digest(ready_data) != ready_sha:
        stop("ready digest mismatch")
    ready = load_canonical(ready_data)
    ready_keys = {
        "artifacts", "binding", "collector_sha256", "graphql_query_sha256",
        "limits", "observations_sha256", "outcome", "payloads",
        "request_sha256", "schema",
    }
    if not isinstance(ready, dict) or set(ready) != ready_keys:
        stop("ready schema")
    if (
        ready["schema"] != "issue286-recovery-preimage-ready/v2"
        or ready["outcome"] != "ready"
        or ready["collector_sha256"] != collector_sha
        or ready["graphql_query_sha256"]
        != "4ce24d04bdcdf3b7fdf792cc2156d113acaa52250e469728b2d87a8991a87e36"
        or ready["request_sha256"] != digest(request_data)
        or ready["limits"] != expected_limits
    ):
        stop("ready binding")
    expected_binding = {
        "repository": repository,
        "branch": "main",
        "pull_request_number": pull_number,
        "base_commit": base,
        "head_commit": head,
        "reviewed_source_commit": source,
        "required_checks": sorted_checks,
        "required_check_sources": sorted_sources,
        "trusted_reviewers": sorted_reviewers,
    }
    if ready["binding"] != expected_binding:
        stop("ready request binding")

    artifacts = ready["artifacts"]
    if (
        not isinstance(artifacts, list)
        or not 1 <= len(artifacts) <= 256
        or not all(isinstance(record, dict) for record in artifacts)
    ):
        stop("artifact count")
    if [record.get("path") for record in artifacts] != sorted(
        record.get("path") for record in artifacts
    ):
        stop("artifact order")
    artifact_map = {}
    total_bytes = 0
    allowed_kinds = {
        "capture-stdout", "capture-stderr", "capture-status", "graphql-input",
        "observations", "protection-preimage", "restore-payload", "exception-payload",
    }
    for record in artifacts:
        if not isinstance(record, dict) or set(record) != {"bytes", "kind", "path", "sha256"}:
            stop("artifact schema")
        relative = record["path"]
        size = record["bytes"]
        if (
            not isinstance(relative, str)
            or artifact_pattern.fullmatch(relative) is None
            or relative in artifact_map
            or record["kind"] not in allowed_kinds
            or not isinstance(size, int)
            or isinstance(size, bool)
            or size < 0
            or size > 4194304
            or not isinstance(record["sha256"], str)
            or sha_pattern.fullmatch(record["sha256"]) is None
        ):
            stop("artifact value")
        prefix = relative.split("/", 1)[0]
        if (prefix == "captures") != record["kind"].startswith(("capture-", "graphql-")):
            stop("artifact location")
        data = read_file(state / relative, 4194304, allow_empty=True)
        if len(data) != size or digest(data) != record["sha256"]:
            stop("artifact digest")
        artifact_map[relative] = record
        total_bytes += size
    if total_bytes > 67108864:
        stop("artifact total")
    actual_paths = {
        f"{directory}/{name}"
        for directory in ("captures", "payloads")
        for name in os.listdir(state / directory)
    }
    if actual_paths != set(artifact_map):
        stop("artifact completeness")

    payloads = ready["payloads"]
    payload_kinds = {
        "observations": "observations",
        "protection_preimage": "protection-preimage",
        "restore_checks": "restore-payload",
        "exception_checks": "exception-payload",
    }
    if not isinstance(payloads, dict) or set(payloads) != set(payload_kinds):
        stop("payload schema")
    payload_values = {}
    for name, kind in payload_kinds.items():
        reference = payloads[name]
        if not isinstance(reference, dict) or set(reference) != {"path", "sha256"}:
            stop("payload reference")
        record = artifact_map.get(reference["path"])
        if record is None or record["kind"] != kind or record["sha256"] != reference["sha256"]:
            stop("payload artifact binding")
        payload_values[name] = load_canonical(read_file(state / reference["path"], 4194304))
    if ready["observations_sha256"] != payloads["observations"]["sha256"]:
        stop("observation digest")

    expected_protection = copy.deepcopy(request["expected_protection"])
    expected_protection["required_status_checks"]["contexts"].sort()
    expected_protection["required_status_checks"]["checks"].sort(
        key=lambda record: (record["context"], record["app_id"])
    )
    if payload_values["protection_preimage"] != expected_protection:
        stop("protection payload")
    if payload_values["restore_checks"] != {"strict": True, "checks": sorted_checks}:
        stop("restore payload")
    exception_checks = [
        record for record in sorted_checks if record["context"] != exception_context
    ]
    if payload_values["exception_checks"] != {"strict": True, "checks": exception_checks}:
        stop("exception payload")
    observations = payload_values["observations"]
    observation_keys = {
        "check_runs", "commits", "effective_rules", "main_ref", "protection",
        "pull", "pull_head_ref", "requested_reviewers", "review_threads",
        "reviews", "rulesets", "statuses",
    }
    if (
        not isinstance(observations, dict)
        or set(observations) != observation_keys
        or observations["pull"]["number"] != pull_number
        or observations["pull"]["base"]["sha"] != base
        or observations["pull"]["head"]["sha"] != head
        or observations["main_ref"]["object"]["sha"] != base
        or observations["pull_head_ref"]["object"]["sha"] != head
        or observations["protection"] != expected_protection
        or observations["effective_rules"] != []
        or observations["rulesets"] != []
    ):
        stop("observation binding")
    # The replay compares this record; every digest in it was recomputed above.
    sys.stdout.write(
        canonical(
            {
                "binding": ready["binding"],
                "collector_sha256": ready["collector_sha256"],
                "payload_sha256": {
                    name: reference["sha256"] for name, reference in payloads.items()
                },
                "request_sha256": ready["request_sha256"],
            }
        ).decode("ascii")
    )
except (
    AttributeError,
    IndexError,
    KeyError,
    OSError,
    TypeError,
    UnicodeError,
    ValueError,
):
    print("recovery preimage ready gate failed", file=sys.stderr)
    raise SystemExit(1)
PY
}

original_relevant_state=$(validate_recovery_ready \
  "$RECOVERY_STATE_DIRECTORY" "$RECOVERY_PREIMAGE_READY_SHA256")
test -n "$original_relevant_state"
test ! -e "$RECOVERY_FRESH_STATE_DIRECTORY"
fresh_stdout=$RECOVERY_FRESH_STATE_DIRECTORY.stdout
fresh_stderr=$RECOVERY_FRESH_STATE_DIRECTORY.stderr
(
  set -C
  python3 -I -B -S "$RECOVERY_PREIMAGE_COLLECTOR" \
    --request "$RECOVERY_PREIMAGE_REQUEST" \
    --state-directory "$RECOVERY_FRESH_STATE_DIRECTORY" \
    >"$fresh_stdout" 2>"$fresh_stderr"
)
test ! -s "$fresh_stderr"
printf 'recovery preimage ready\n' | cmp -s - "$fresh_stdout"
RECOVERY_FRESH_READY_SHA256=$(file_sha256 \
  "$RECOVERY_FRESH_STATE_DIRECTORY/ready.json")
fresh_relevant_state=$(validate_recovery_ready \
  "$RECOVERY_FRESH_STATE_DIRECTORY" "$RECOVERY_FRESH_READY_SHA256")
test "$fresh_relevant_state" = "$original_relevant_state"
test "$(validate_recovery_ready "$RECOVERY_STATE_DIRECTORY" \
  "$RECOVERY_PREIMAGE_READY_SHA256")" = "$original_relevant_state"

ready=$RECOVERY_STATE_DIRECTORY/ready.json
protection_preimage=$RECOVERY_STATE_DIRECTORY/$(jq -er \
  '.payloads.protection_preimage.path' "$ready")
restore_checks=$RECOVERY_STATE_DIRECTORY/$(jq -er \
  '.payloads.restore_checks.path' "$ready")
exception_checks=$RECOVERY_STATE_DIRECTORY/$(jq -er \
  '.payloads.exception_checks.path' "$ready")
test -f "$protection_preimage"
test -f "$restore_checks"
test -f "$exception_checks"

protection_endpoint="repos/$REPOSITORY/branches/main/protection"
checks_endpoint="$protection_endpoint/required_status_checks"
pull_endpoint="repos/$REPOSITORY/pulls/$RECOVERY_PR_NUMBER"
merge_endpoint="$pull_endpoint/merge"
main_ref_endpoint="repos/$REPOSITORY/git/ref/heads/main"
exception_expected=$RECOVERY_STATE_DIRECTORY/main-protection.exception.expected.json
preimage_canonical=$RECOVERY_STATE_DIRECTORY/main-protection.preimage.canonical.json
restore_state=unarmed
finalizer_state=idle
restore_attempt=0
first_signal_status=0
recovery_exit_status=0
finalizer_entry_state=idle

canonicalize_protection() {
  jq -S '
    .required_status_checks.contexts |= sort
    | .required_status_checks.checks |=
        sort_by(.context, .app_id)
  ' "$1"
}

recovery_github_api() {
  gh api --hostname github.com \
    --header 'Accept: application/vnd.github+json' \
    --header 'X-GitHub-Api-Version: 2022-11-28' \
    "$@"
}

jq --arg omitted 'Verify trusted base against candidate data' '
  .required_status_checks.contexts |= map(select(. != $omitted))
  | .required_status_checks.checks |=
      map(select(.context != $omitted))
' "$protection_preimage" >"$exception_expected"
canonicalize_protection "$protection_preimage" >"$preimage_canonical"

restore_and_verify() {
  case "$restore_state" in
    armed|failed) ;;
    *) print -u2 -- 'restoration entered from an invalid state'; return 1 ;;
  esac
  restore_state=restoring
  restore_attempt=$((restore_attempt + 1))
  local suffix=$restore_attempt
  local response=$RECOVERY_STATE_DIRECTORY/required-checks.restore.response.$suffix.json
  local observed=$RECOVERY_STATE_DIRECTORY/main-protection.restored.$suffix.json
  local observed_canonical=$RECOVERY_STATE_DIRECTORY/main-protection.restored.$suffix.canonical.json
  local patch_status=0

  if recovery_github_api --method PATCH "$checks_endpoint" \
    --input "$restore_checks" >"$response"; then
    patch_status=0
  else
    patch_status=$?
  fi

  if recovery_github_api "$protection_endpoint" >"$observed" &&
    canonicalize_protection "$observed" >"$observed_canonical" &&
    cmp -s "$preimage_canonical" "$observed_canonical"; then
    if (( patch_status != 0 )); then
      print -u2 -- 'restore PATCH was ambiguous; fresh full protection matches the preimage'
    fi
    restore_state=verified
    return 0
  fi

  restore_state=failed
  print -u2 -- 'required-check restoration is not verified'
  return 1
}

latch_recovery_signal() {
  local requested_status=$1
  if (( first_signal_status == 0 )); then
    first_signal_status=$requested_status
  fi
  if [[ $restore_state == restoring || $finalizer_state == running ]]; then
    return 0
  fi
  exit "$first_signal_status"
}

finish_recovery() {
  local incoming_status=$1
  local final_status=$incoming_status
  trap - EXIT

  if [[ $restore_state == armed || $restore_state == failed ]]; then
    if ! restore_and_verify; then
      final_status=125
    fi
  elif [[ $restore_state == restoring ]]; then
    restore_state=failed
    final_status=125
  fi

  if [[ $restore_state == failed ]]; then
    print -u2 -- 'recovery exited with the required check potentially absent'
    final_status=125
  elif (( first_signal_status != 0 )); then
    final_status=$first_signal_status
  fi
  finalizer_state=done
  exit "$final_status"
}

recovery_exit_trap() {
  recovery_exit_status=$? finalizer_entry_state=$finalizer_state \
    finalizer_state=${finalizer_state/idle/running}
  if [[ $finalizer_entry_state != idle ]]; then
    return 0
  fi
  finish_recovery "$recovery_exit_status"
}

trap recovery_exit_trap EXIT
trap 'latch_recovery_signal 129' HUP
trap 'latch_recovery_signal 130' INT
trap 'latch_recovery_signal 143' TERM

exception_response=$RECOVERY_STATE_DIRECTORY/required-checks.exception.response.json
exception_observed=$RECOVERY_STATE_DIRECTORY/main-protection.exception.json
exception_expected_canonical=$RECOVERY_STATE_DIRECTORY/main-protection.exception.expected.canonical.json
exception_observed_canonical=$RECOVERY_STATE_DIRECTORY/main-protection.exception.canonical.json

restore_state=armed
exception_patch_status=0
if recovery_github_api --method PATCH "$checks_endpoint" \
  --input "$exception_checks" >"$exception_response"; then
  exception_patch_status=0
else
  exception_patch_status=$?
fi
if (( exception_patch_status != 0 )); then
  print -u2 -- 'exception PATCH was ambiguous; refusing the merge'
  exit 1
fi

recovery_github_api "$protection_endpoint" >"$exception_observed"
canonicalize_protection "$exception_expected" \
  >"$exception_expected_canonical"
canonicalize_protection "$exception_observed" \
  >"$exception_observed_canonical"
cmp -s "$exception_expected_canonical" "$exception_observed_canonical"

pull_before=$RECOVERY_STATE_DIRECTORY/recovery-pr.before-merge.json
main_before=$RECOVERY_STATE_DIRECTORY/main-ref.before-merge.json
recovery_github_api "$pull_endpoint" >"$pull_before"
recovery_github_api "$main_ref_endpoint" >"$main_before"
jq -e --arg base "$RECOVERY_BASE" --arg head "$RECOVERY_HEAD" '
  .state == "open" and .merged == false and
  .base.ref == "main" and .base.sha == $base and .head.sha == $head
' "$pull_before" >/dev/null
test "$(jq -r .object.sha "$main_before")" = "$RECOVERY_BASE"

merge_request=$RECOVERY_STATE_DIRECTORY/recovery-merge.request.json
merge_response=$RECOVERY_STATE_DIRECTORY/recovery-merge.response.json
merge_stderr=$RECOVERY_STATE_DIRECTORY/recovery-merge.stderr
jq -n --arg sha "$RECOVERY_HEAD" '{
  sha: $sha,
  merge_method: "squash"
}' >"$merge_request"
merge_command_status=0
if recovery_github_api --method PUT "$merge_endpoint" --input "$merge_request" \
  >"$merge_response" 2>"$merge_stderr"; then
  merge_command_status=0
else
  merge_command_status=$?
fi

explicit_restore_status=0
if restore_and_verify; then
  explicit_restore_status=0
else
  explicit_restore_status=$?
fi
if (( first_signal_status != 0 )); then
  exit "$first_signal_status"
fi
if (( explicit_restore_status != 0 )); then
  print -u2 -- 'the immediate restore attempt failed; the EXIT trap will retry once'
  exit 125
fi

pull_after=$RECOVERY_STATE_DIRECTORY/recovery-pr.after-restore.json
main_after=$RECOVERY_STATE_DIRECTORY/main-ref.after-restore.json
recovery_github_api "$pull_endpoint" >"$pull_after"
recovery_github_api "$main_ref_endpoint" >"$main_after"
main_after_sha=$(jq -er .object.sha "$main_after")

if jq -e '.merged == true' "$pull_after" >/dev/null; then
  jq -e --arg head "$RECOVERY_HEAD" --arg main "$main_after_sha" '
    .head.sha == $head and .merge_commit_sha == $main
  ' "$pull_after" >/dev/null
  if (( merge_command_status == 0 )); then
    jq -e --arg main "$main_after_sha" '
      .merged == true and .sha == $main
    ' "$merge_response" >/dev/null
  fi
  print -r -- 'recovery merge observed and required checks restored'
  exit 0
fi

jq -e '.merged == false' "$pull_after" >/dev/null
test "$main_after_sha" = "$RECOVERY_BASE"
if (( merge_command_status == 0 )); then
  jq -e '.merged == false' "$merge_response" >/dev/null
  print -u2 -- 'merge API left the recovery pull request unmerged'
  exit 1
fi
print -u2 -- 'recovery pull request remains unmerged; required checks restored'
exit "$merge_command_status"
```

Canonicalize and compare the fresh full response with the saved preimage,
including every app-pinned required check recorded in the request and every
unrelated protection. Repeat the
effective-rule and ruleset reads. Keep the merge freeze until the comparison
passes and live `main` is shown to contain the reviewed recovery tree and the
single new allowed-signer fingerprint.

The state machine prevents its own merge attempt after an ambiguous exception
PATCH or failed exception comparison. Restoration stays armed until a fresh
full protection response exactly matches the saved preimage. The first caught
signal fixes the eventual status. While restoration or the EXIT finalizer runs,
the shell's handlers only latch later signals and do not re-enter
finalization; they do not stop a signal from ending a foreground `gh` request.
Exit
or a signal after arming but before an explicit restore causes one EXIT restore
attempt. An explicit restore that succeeds or observes the exact preimage uses
one restore PATCH. A failed explicit restore receives one EXIT retry, for two
total; a failed EXIT-initiated attempt is not recursively retried.

These controls cannot make the GitHub operations atomic, survive `SIGKILL`,
power loss, host loss, or a sustained GitHub API or network outage, or stop
another authorized actor from merging while the required check is absent.
They also cannot shield the `gh` children from terminal signals. A
terminal-generated INT or HUP goes to the whole foreground process group, so
it can kill an in-flight restoration PATCH or verification read even though
the shell handler only latches it. Restoration is then unverified, the script
exits 125, and the exception may still be in place. Run the script in a
hangup-resistant detached session, and send it no further signals once
restoration starts.

No supported enforceable recovery-only hold is present in the recorded policy.
During the exception window, repository protection does not technically block
other changes that satisfy the remaining requirements. The merge freeze is a
human coordination control, not repository admission enforcement. Before any
production operation, the owner must explicitly choose either to accept that
residual window for this named recovery under the verified merge freeze, or
to defer
recovery until an enforceable hold is separately designed and authorized. No
acceptance is recorded by this prepared proposal. If restoration cannot be
verified, declare an incident and maintain the human freeze; do not claim that
GitHub has technically blocked admission, and do not create or publish an age
receipt until an authorized operator restores and verifies protection.

### Recovery failure and rollback

- Before merge, rollback is exact: restore the required-check preimage, verify
  the full protection response and live `main`, and leave the recovery PR
  unmerged. The unavailable old signer means admission remains blocked.
- If the provider item or recovery enrollment fails qualification before merge,
  do not change repository trust. Remove or revoke only the explicitly
  authorized failed provider resources and prepare a new item; do not update
  failed key material in place.
- If the exception is active but the merge has not occurred, restore first.
  If GitHub cannot confirm restoration, maintain the human merge freeze; the
  remaining repository policy may still admit another eligible change. Do not
  assume the failed merge restored policy.
- If the recovery merge occurred but protection restoration fails, the new key
  may be present while the merge boundary is degraded. Do not use that key or
  merge again until protection is restored and verified.
- If the merged public key and retained private key do not work, there is no
  implemented automatic rollback and the unavailable signer cannot authorize a
  revert. Withhold receipts and operator approval. If the required check is
  still absent, that withholding is not a technical repository block.
  Replacing the bad key requires a new, separately authorized named
  administrative recovery; bootstrap remains unavailable.

Automation may prepare snapshots, payloads, hashes, tree comparisons, tests,
and post-change reads. The owner retains authorization of the provider writes,
new recovery enrollment, temporary protection patch, exact recovery merge,
restoration, incident decisions, and any second recovery. Never let a script
infer or broaden that authority.

## Use the recovered signer for consumers

Issue [#286](https://github.com/nisavid/dotfiles/issues/286) records the completed
recovery and its [operational acceptance](https://github.com/nisavid/dotfiles/issues/286#issuecomment-5882596788).
Rebase any open PR whose head predates the new adapter onto current `main` before
expecting the privacy-age integrity check to pass.
The active-boundary check requires the adapter in every head, even for PRs that
change only unprotected files.

PR [#285](https://github.com/nisavid/dotfiles/pull/285),
PR [#287](https://github.com/nisavid/dotfiles/pull/287),
PR [#302](https://github.com/nisavid/dotfiles/pull/302),
PR [#303](https://github.com/nisavid/dotfiles/pull/303), and
PR [#323](https://github.com/nisavid/dotfiles/pull/323) were registered as
consumers of the reviewed procedure under their separate owning tasks.
PR #323's registration is recorded
in [issue #286](https://github.com/nisavid/dotfiles/issues/286#issuecomment-5822092645).
An earlier base or head observed for any consumer is not a reusable operating
input. Before any later operation, each
consumer must independently load the reviewed published revision named by the
latest reviewed-source record, record that revision plus the refreshed
adapter, trusted-wrapper, and creator digests, and refresh its own
then-current base and head. A local candidate, an earlier digest handoff, or
another consumer's transition is not an operating input.

Each owning task may, under its separate authority, create a new receipt
through the routine path, replace that PR's prior marker, and require a fresh
hosted `Verify trusted base against candidate data` run for that exact
then-current transition. Each owner retains its source, review, publication,
and integration work.

[PR #253](https://github.com/nisavid/dotfiles/pull/253) is the public retired-key
control. Bind later verification to these exact public bytes:

- receipt marker SHA-256
  `c47e43df68c63b8883bb9386d986d8f991e0725631a5ea5dce9f7b1fdc0dd16e`;
- canonical payload SHA-256
  `5d4fedd9d13eba26fbf52af0a4452c666468588ac9156d1ac43fbddf6cbdf348`;
- signature SHA-256
  `177e3c135117044fdcf0b44d1f7f3412ec223f78c67b3c02c7ba99284f0f2d33`;
- base `e5c0987ce647917c4f434b43ebdfc13a579e63f6`, head
  `ae1396f7ef211892600df76dfecaf49f379f4493`, and explicit historical
  validation time `2026-09-02T20:37:30Z`; and
- the successful GitHub Actions
  [trusted-base check](https://github.com/nisavid/dotfiles/actions/runs/33679503445/job/100415257548)
  for that head.

Unmodified verifier modules from trusted revision
`d2ba32e7ab8c9d9abb815533e6b4f96dc6c242ea` validated the canonical payload at
that historical time and verified its SSH signature against the pre-recovery
allowed-signers blob. This establishes a formerly valid signed control. The
receipt expired at `2026-09-03T19:03:24Z`; current-time receipt extraction
rejects it for expiry and proves nothing about signer retirement.

The recovered-signer comparison and hosted fresh-transition control are
complete. The historical signature verifies against the pre-recovery signer
and fails against the signer on recovered `main`. The exact #253 marker was
rejected on [#287's final protected transition](https://github.com/nisavid/dotfiles/actions/runs/36363624992/job/108745569332)
with `privacy age integrity gate failed: admission receipt is invalid`, then
removed before the new receipt was published. That hosted rejection is an
expiry-stage result; the direct signature comparison establishes signer
retirement separately. Neither control requires the retired private key.

The [#286 acceptance record](https://github.com/nisavid/dotfiles/issues/286#issuecomment-5882596788)
retains value-free evidence of:

- the reviewed published source revision, adapter/wrapper digests, and clean
  fixture tests;
- successful admission-specific provider qualification and recovery through
  the second authorized enrollment;
- live `main` containing exactly the accepted new signer;
- the PR #253 canonical signature rejected by the recovered signer blob, while
  its historical validation against the pre-recovery blob remains reproducible,
  and the retired receipt rejected on a new transition;
- the full restored protection response matching its preimage, including the
  app-pinned trusted-base check;
- a new-key receipt and [fresh hosted success](https://github.com/nisavid/dotfiles/actions/runs/36377281173/job/108785878711)
  for PR #285 at its independently refreshed base/head transition; and
- absence of adapter and receipt-creator private staging plus the operational
  handoff.

PRs #302, #303, and #323 retain their own fresh-revision and fresh-transition
requirements. Their owners determine each PR's current state before operating.
