#!/usr/bin/env zsh
set -euo pipefail
umask 022

repo_root=${0:A:h:h}
exec env PYTHONDONTWRITEBYTECODE=1 python3 -B "$repo_root/tests/test_global_agent_rules.py" "$@"
