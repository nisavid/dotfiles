#!/usr/bin/env zsh
set -eu
workflow=$1
fail() {
  print -ru2 -- "FAIL: $*"
  exit 1
}

# Pin the complete workflow so an untested Actions setting cannot skip or soften
# a required check. Review the workflow diff before updating its Git blob ID.
[[ -f $workflow && ! -L $workflow ]] || fail 'the CI entry workflow must be a regular file'
workflow_blob=$(git -C "${workflow:h}" hash-object --no-filters -- "$workflow")
[[ $workflow_blob == 96cc6d82cdedefc9456c1fd39a853a896e370a23 ]] ||
  fail "the CI entry workflow differs from its reviewed workflow (got $workflow_blob)"
