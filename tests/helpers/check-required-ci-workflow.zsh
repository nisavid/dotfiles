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
[[ $workflow_blob == 94ca7ce6a0a912d60257eb4fbe8c80265ad31642 ]] ||
  fail "the CI entry workflow differs from its reviewed workflow (got $workflow_blob)"
