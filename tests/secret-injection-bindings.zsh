#!/usr/bin/env zsh
set -euo pipefail
setopt extended_glob

repo_root=${0:A:h:h}
cd "$repo_root"

# Test assertions use stdlib tomllib (Python 3.11+); the modifier supports 3.9+.
python3 -I -S -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "secret-injection-bindings tests require Python 3.11+")'

# exit, not return: errexit inside a function skips zsh's EXIT trap.
fail() {
  print -u2 -r -- "$1"
  exit 1
}

test_dir=$(mktemp -d "${TMPDIR:-/tmp}/secret-injection-bindings.XXXXXX")
trap 'rm -rf -- "$test_dir"' EXIT

# zsh skips EXIT traps when errexit fires inside a function.
TRAPZERR() {
  if [[ -o errexit ]] && (( ZSH_SUBSHELL == 0 && ${#funcstack} > 1 )); then
    rm -rf -- "$test_dir"
  fi
}
export UV_CACHE_DIR=$test_dir/uv-cache
fixture_home=$test_dir/home
mkdir -p -- "$fixture_home"
fixture_home=${fixture_home:A}
context7_field=CONTEXT7
context7_field+=_API_KEY
firecrawl_field=FIRECRAWL
firecrawl_field+=_API_KEY
authorization_key=Author
authorization_key+=ization
firecrawl_bearer_header='Bearer '
firecrawl_bearer_header+='firecrawl-header-canary'
github_field=GITHUB_PERSONAL_ACCESS
github_field+=_TOKEN
aws_access_setting=aws_access_key
aws_access_setting+=_id
aws_secret_setting=aws_secret_access
aws_secret_setting+=_key
aws_session_setting=aws_session
aws_session_setting+=_token
darwin_data='{"chezmoi":{"os":"darwin","homeDir":"'${fixture_home}'","hostname":"test-host"},"gitIdentity":{"publicFixture":true,"selection":{"default":"personal","byHostname":{}},"identities":{"personal":{"email":"ivan@example.invalid","editorTarget":"cursor","branchPrefix":"nisavid/","noTracking":false}}}}'

render_modifier() {
  local source=$1
  local target=$2
  chezmoi -S "$repo_root/home" execute-template --override-data "$darwin_data" < "$source" > "$target"
  chmod +x "$target"
}

codex_modifier=$test_dir/modify-codex
render_modifier home/dot_codex/modify_private_config.toml.tmpl "$codex_modifier"
cat > "$test_dir/codex-input.toml" <<EOF
unrelated = "preserved"

[mcp_servers.context7]
url = "https://mcp.context7.com/mcp"
startup_timeout_sec = 30

[mcp_servers.context7.http_headers]
$context7_field = "ambient-canary"

[mcp_servers.notes]
# keep comment
command = "notes-mcp"

[mcp_servers.firecrawl]
url = "https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp"
command = "npx"
args = ["mcp-remote", "https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp"]
env_vars = ["FIRECRAWL_API_KEY"]
cwd = "/tmp/firecrawl"

[mcp_servers.firecrawl.env]
$firecrawl_field = "firecrawl-env-canary"

[mcp_servers.firecrawl.headers]
$authorization_key = "$firecrawl_bearer_header"

[mcp_servers.github]
url = "https://api.githubcopilot.com/mcp/"
bearer_token_env_var = "GITHUB_PERSONAL_ACCESS_TOKEN"
EOF
"$codex_modifier" < "$test_dir/codex-input.toml" > "$test_dir/codex-output.toml"

python3 -I -S - "$test_dir/codex-output.toml" "$fixture_home" <<'PYEOF'
import sys, tomllib

path, home = sys.argv[1:]
with open(path, "rb") as config:
    doc = tomllib.load(config)
assert doc["unrelated"] == "preserved"
assert "firecrawl" not in doc["mcp_servers"], doc["mcp_servers"]
assert doc["mcp_servers"]["notes"] == {"command": "notes-mcp"}
expected = {
    "github": [
        "github", "--", "npx", "-y", "mcp-remote@0.1.38",
        "https://api.githubcopilot.com/mcp/", "--header",
        "Authorization:Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}",
    ],
}
for name, args in expected.items():
    server = doc["mcp_servers"][name]
    assert server["command"] == f"{home}/.local/bin/secret-exec"
    assert list(server["args"]) == args
    assert set(server) == {"command", "args"}, server
# Context7 is remote, with its key from the header helper (dotfiles#522).
assert doc["mcp_servers"]["context7"] == {
    "url": "https://mcp.context7.com/mcp",
    "http_headers_helper": f"{home}/.local/bin/secret-exec context7 -- {home}/.local/lib/secret-exec/context7-http-headers",
    "startup_timeout_sec": 30,
}, doc["mcp_servers"]["context7"]
PYEOF
! rg -n 'ambient-canary|firecrawl-canary|firecrawl-env-canary|firecrawl-header-canary|firecrawl-mcp|FIRECRAWL_API_KEY' "$test_dir/codex-output.toml" > /dev/null ||
  fail 'Codex output must not keep a Context7 or Firecrawl key or entry'
grep -Fx '# keep comment' "$test_dir/codex-output.toml" > /dev/null ||
  fail 'Codex output must keep comments on untouched MCP entries'
"$codex_modifier" < "$test_dir/codex-output.toml" | cmp -s - "$test_dir/codex-output.toml" ||
  fail 'the Codex modifier must be idempotent'

# Every retired Firecrawl form (previous secret-exec launcher, remote URL with
# env and headers, split sub-tables, dotted keys, and empty input) ends with no
# firecrawl entry, leaving other entries byte-unchanged when plain.
cat > "$test_dir/codex-firecrawl-base.toml" <<'EOF'
[mcp_servers.notes]
# keep notes comment
command = "notes-mcp"
args = ["--flag"]
EOF
cat > "$test_dir/codex-firecrawl-with-entry.toml" <<EOF
[mcp_servers.notes]
# keep notes comment
command = "notes-mcp"
args = ["--flag"]

[mcp_servers.firecrawl]
url = "https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp"

[mcp_servers.firecrawl.env]
$firecrawl_field = "firecrawl-env-canary"

[mcp_servers.firecrawl.headers]
$authorization_key = "$firecrawl_bearer_header"
EOF
"$codex_modifier" < "$test_dir/codex-firecrawl-with-entry.toml" > "$test_dir/codex-firecrawl-removed.toml"
python3 -I -S - "$test_dir/codex-firecrawl-base.toml" "$test_dir/codex-firecrawl-removed.toml" <<'PYEOF' ||
import sys, tomllib
from pathlib import Path

expected_block = Path(sys.argv[1]).read_text(encoding="utf-8")
actual = Path(sys.argv[2]).read_text(encoding="utf-8")
servers = tomllib.loads(actual)["mcp_servers"]
assert "firecrawl" not in servers, servers
assert servers["notes"] == {"command": "notes-mcp", "args": ["--flag"]}, servers["notes"]
assert expected_block in actual, actual
PYEOF
  fail 'the Codex modifier must remove Firecrawl and keep other entries byte-unchanged'
! rg -n 'firecrawl|FIRECRAWL_API_KEY' "$test_dir/codex-firecrawl-removed.toml" > /dev/null ||
  fail 'Codex output must not retain any Firecrawl line after removal'
for codex_fc_input in \
  "[mcp_servers.firecrawl]
command = \"$fixture_home/.local/bin/secret-exec\"
args = [\"firecrawl\", \"--\", \"npx\", \"-y\", \"firecrawl-mcp@3.22.3\"]" \
  "[mcp_servers.firecrawl]
url = \"https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp\"

[mcp_servers.notes]
command = \"notes-mcp\"

[mcp_servers.firecrawl.headers]
$authorization_key = \"$firecrawl_bearer_header\"" \
  "[mcp_servers]
notes.command = \"notes-mcp\"
firecrawl.url = \"https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp\"
firecrawl.env.$firecrawl_field = \"firecrawl-env-canary\"" \
  ''; do
  print -rn -- "$codex_fc_input" | "$codex_modifier" > "$test_dir/codex-fc-out.toml"
  python3 -I -S - "$test_dir/codex-fc-out.toml" <<'PYEOF' ||
import sys, tomllib
with open(sys.argv[1], "rb") as config:
    servers = tomllib.load(config)["mcp_servers"]
assert "firecrawl" not in servers, servers
PYEOF
    fail "the Codex modifier must leave no firecrawl entry for input: ${codex_fc_input:-empty}"
  ! rg -n 'firecrawl|FIRECRAWL_API_KEY' "$test_dir/codex-fc-out.toml" > /dev/null ||
    fail "Codex output must not contain firecrawl for input: ${codex_fc_input:-empty}"
done

# Every earlier form of the Codex context7 entry becomes the remote entry: the
# local launcher, keys in the environment, in a header, or named by a variable,
# and no entry at all. Other settings and other servers stay as they are.
codex_context7_forms=(
  "command = \"$fixture_home/.local/bin/secret-exec\"
args = [\"context7\", \"--\", \"npx\", \"-y\", \"@upstash/context7-mcp@3.2.4\"]
enabled = false
tool_timeout_sec = 90"
  "command = \"npx\"
args = [\"-y\", \"@upstash/context7-mcp\"]
cwd = \"/tmp/context7\"
env = { $context7_field = \"context7-canary\" }
env_vars = [\"$context7_field\"]"
  "type = \"streamable_http\"
url = \"https://mcp.context7.example.invalid/mcp\"
bearer_token_env_var = \"$context7_field\"
env_http_headers = { \"Authorization\" = \"$context7_field\" }
headers = { \"X-Key\" = \"context7-canary\" }"
  ''
)
for form in "${codex_context7_forms[@]}"; do
  {
    print -r -- '[mcp_servers.notes]'
    print -r -- 'command = "notes-mcp"'
    if [[ -n $form ]]; then
      print -r -- '[mcp_servers.context7]'
      print -r -- "$form"
    fi
  } > "$test_dir/codex-form.toml"
  "$codex_modifier" < "$test_dir/codex-form.toml" > "$test_dir/codex-form-output.toml"
  python3 -I -S - "$test_dir/codex-form.toml" "$test_dir/codex-form-output.toml" "$fixture_home" <<'PYEOF' ||
import sys, tomllib

source_path, output_path, home = sys.argv[1:]
with open(source_path, "rb") as config:
    source = tomllib.load(config)["mcp_servers"].get("context7", {})
with open(output_path, "rb") as config:
    servers = tomllib.load(config)["mcp_servers"]
assert servers["notes"] == {"command": "notes-mcp"}
kept = {key: value for key, value in source.items() if key in {"enabled", "tool_timeout_sec"}}
assert servers["context7"] == {
    **kept,
    "url": "https://mcp.context7.com/mcp",
    "http_headers_helper": f"{home}/.local/bin/secret-exec context7 -- {home}/.local/lib/secret-exec/context7-http-headers",
}, servers["context7"]
PYEOF
    fail "the Codex modifier must write the remote Context7 entry from: ${form:-no entry}"
  ! rg -n 'context7-canary|context7.example|context7-mcp|/tmp/context7' "$test_dir/codex-form-output.toml" > /dev/null ||
    fail 'Codex output must not keep an earlier Context7 field'
done

# Every managed entry drops the same fields that can carry a key, or choose the
# credential Codex sends, and every field of the transport it does not use.
for server in context7 github; do
  print -r -- "[mcp_servers.$server]
type = \"fields-canary\"
command = \"fields-canary\"
args = [\"fields-canary\"]
cwd = \"/tmp/fields-canary\"
env = { $context7_field = \"fields-canary\" }
env_vars = [\"$context7_field\"]
url = \"https://fields-canary.example.invalid/mcp\"
headers = { X-Key = \"fields-canary\" }
http_headers = { X-Key = \"fields-canary\" }
env_http_headers = { X-Key = \"$context7_field\" }
bearer_token_env_var = \"$context7_field\"
bearer_token = \"fields-canary\"
oauth = { client_id = \"fields-canary\", client_secret = \"fields-canary\" }
oauth_resource = \"https://fields-canary.example.invalid\"
auth = \"oauth\"
enabled = true" > "$test_dir/codex-fields.toml"
  "$codex_modifier" < "$test_dir/codex-fields.toml" > "$test_dir/codex-fields-output.toml"
  python3 -I -S - "$server" "$test_dir/codex-fields-output.toml" <<'PYEOF' ||
import sys, tomllib

name, output_path = sys.argv[1:]
with open(output_path, "rb") as config:
    server = tomllib.load(config)["mcp_servers"][name]
expected = {"url", "http_headers_helper"} if name == "context7" else {"command", "args"}
assert set(server) == expected | {"enabled"}, server
PYEOF
    fail "the Codex modifier must drop every key-carrying and other-transport field from $server"
  ! rg -n "fields-canary|$context7_field" "$test_dir/codex-fields-output.toml" > /dev/null ||
    fail "Codex output must not keep a key-carrying field of $server"
done

# A managed entry split over several table headers, written with dotted keys,
# or placed after another top-level table is rewritten as one plain table, and a
# second run changes nothing.
codex_layout_expect=$test_dir/codex-layout-expect.py
cat > "$codex_layout_expect" <<'PYEOF'
import sys, tomllib

name, output_path, home = sys.argv[1:]
with open(output_path, "rb") as config:
    servers = tomllib.load(config)["mcp_servers"]
assert servers["notes"] == {"command": "notes-mcp"}, servers["notes"]
launcher = f"{home}/.local/bin/secret-exec"
expected = {
    "context7": {
        "url": "https://mcp.context7.com/mcp",
        "http_headers_helper": f"{launcher} context7 -- {home}/.local/lib/secret-exec/context7-http-headers",
    },
    "github": {
        "command": launcher,
        "args": [
            "github", "--", "npx", "-y", "mcp-remote@0.1.38",
            "https://api.githubcopilot.com/mcp/", "--header",
            "Authorization:Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}",
        ],
    },
}[name]
assert servers[name] == {**expected, "startup_timeout_sec": 20}, servers[name]
PYEOF
for server in context7 github; do
  if [[ $server == context7 ]]; then
    key_table=env
    transport_field='command = "npx"'
  else
    key_table=http_headers
    transport_field='url = "https://mcp.example.invalid/mcp"'
  fi
  print -r -- "[mcp_servers.$server]
$transport_field
startup_timeout_sec = 20

[mcp_servers.notes]
command = \"notes-mcp\"

[mcp_servers.$server.$key_table]
$context7_field = \"layout-canary\"" > "$test_dir/codex-layout-split.toml"
  print -r -- "[mcp_servers]
notes.command = \"notes-mcp\"
$server.$transport_field
$server.$key_table.$context7_field = \"layout-canary\"
$server.startup_timeout_sec = 20" > "$test_dir/codex-layout-dotted.toml"
  print -r -- "[mcp_servers.notes]
command = \"notes-mcp\"

[tui]
theme = \"fixture\"

[mcp_servers.$server]
$transport_field
startup_timeout_sec = 20

[mcp_servers.$server.$key_table]
$context7_field = \"layout-canary\"" > "$test_dir/codex-layout-around.toml"
  for layout in split dotted around; do
    "$codex_modifier" < "$test_dir/codex-layout-$layout.toml" > "$test_dir/codex-layout-output.toml" ||
      fail "the Codex modifier must rewrite a $layout $server entry"
    python3 -I -S "$codex_layout_expect" "$server" "$test_dir/codex-layout-output.toml" "$fixture_home" ||
      fail "the Codex modifier must write the managed $server entry from a $layout layout"
    ! rg -n 'layout-canary' "$test_dir/codex-layout-output.toml" > /dev/null ||
      fail "Codex output must not keep a key from a $layout $server entry"
    "$codex_modifier" < "$test_dir/codex-layout-output.toml" | cmp -s - "$test_dir/codex-layout-output.toml" ||
      fail "a second run must not change a rewritten $layout $server entry"
  done
done
# A top-level dotted key: tomlkit renders this one so that the instruction budget
# reads back inside context7. The modifier writes the right config or fails with
# no output.
print -r -- 'model = "fixture"
mcp_servers.context7.url = "https://mcp.context7.example.invalid/mcp"' > "$test_dir/codex-layout-top-dotted.toml"
if "$codex_modifier" < "$test_dir/codex-layout-top-dotted.toml" > "$test_dir/codex-layout-output.toml" \
  2> /dev/null; then
  python3 -I -S -c '
import sys, tomllib
with open(sys.argv[1], "rb") as config:
    doc = tomllib.load(config)
assert doc["model"] == "fixture" and isinstance(doc["project_doc_max_bytes"], int), doc
assert all("project_doc_max_bytes" not in server for server in doc["mcp_servers"].values()), doc
' "$test_dir/codex-layout-output.toml" || fail 'the Codex modifier must not write a config that reads back differently'
else
  [[ ! -s $test_dir/codex-layout-output.toml ]] || fail 'a failing Codex modifier must print nothing'
fi

# The helper command survives a home path that needs shell quoting.
spaced_data=${darwin_data//${fixture_home}/$test_dir/spaced home}
[[ $spaced_data == *'spaced home'* ]] || fail 'the spaced-home fixture data must name the spaced home'
chezmoi -S "$repo_root/home" execute-template --override-data "$spaced_data" \
  < home/dot_codex/modify_private_config.toml.tmpl > "$test_dir/modify-codex-spaced"
chmod +x "$test_dir/modify-codex-spaced"
"$test_dir/modify-codex-spaced" < /dev/null | python3 -I -S -c '
import shlex, sys, tomllib
home = sys.argv[1]
command = tomllib.loads(sys.stdin.read())["mcp_servers"]["context7"]["http_headers_helper"]
assert shlex.split(command) == [
    f"{home}/.local/bin/secret-exec", "context7", "--",
    f"{home}/.local/lib/secret-exec/context7-http-headers",
], command
' "$test_dir/spaced home" || fail 'the Codex helper command must quote a home path with a space'

# The header helper, run as Codex runs it: through `sh -c`, with a cleared
# environment, under a stand-in secret-exec that supplies the key.
helper_home=$test_dir/helper-home
mkdir -p -- "$helper_home/.local/bin" "$helper_home/.local/lib/secret-exec"
cp home/private_dot_local/lib/secret-exec/executable_context7-http-headers \
  "$helper_home/.local/lib/secret-exec/context7-http-headers"
chmod 755 "$helper_home/.local/lib/secret-exec/context7-http-headers"
cat > "$helper_home/.local/bin/secret-exec" <<'EOF'
#!/bin/zsh -f
[[ $1 == context7 && $2 == -- ]] || exit 64
shift 2
if [[ -n ${STAND_IN_VALUE+set} ]]; then
  export CONTEXT7_API_KEY=$STAND_IN_VALUE
else
  unset CONTEXT7_API_KEY
fi
exec "$@"
EOF
chmod 755 "$helper_home/.local/bin/secret-exec"
helper_command="$helper_home/.local/bin/secret-exec context7 -- $helper_home/.local/lib/secret-exec/context7-http-headers"
run_helper() {
  env -i PATH=/usr/bin:/bin HOME=$helper_home "$@" sh -c "$helper_command" 2> "$test_dir/helper.err"
}
# Every bearer-token character class: letters, digits, and - . _ ~ + / =.
stand_in_value='context7-canary_1.2~3+4/5=='
helper_output=$(run_helper "STAND_IN_VALUE=$stand_in_value") ||
  fail 'the Context7 helper must succeed when the key is set'
[[ ! -s $test_dir/helper.err ]] || fail 'a successful Context7 helper must write nothing to stderr'
print -r -- "$helper_output" | jq -se --arg value "$stand_in_value" '
  length == 1 and .[0] == {Authorization: ("Bearer " + $value)}
' > /dev/null || fail 'the Context7 helper must print exactly one JSON object with the Authorization header'
[[ $helper_output == "{\"Authorization\":\"Bearer $stand_in_value\"}" ]] ||
  fail 'the Context7 helper must print one line'
for value in UNSET '' 'context7"canary' 'context7\canary' 'context7 canary' 'context7=canary'; do
  if [[ $value == UNSET ]]; then
    helper_args=()
  else
    helper_args=("STAND_IN_VALUE=$value")
  fi
  if helper_output=$(run_helper "${helper_args[@]}"); then
    fail "the Context7 helper must fail for a missing or invalid key: ${value:-empty}"
  fi
  [[ -z $helper_output ]] || fail 'a failing Context7 helper must print nothing'
  [[ $(<"$test_dir/helper.err") != *canary* ]] ||
    fail 'the Context7 helper diagnostic must not contain the value'
done

claude_modifier=$test_dir/modify-claude
render_modifier home/modify_private_dot_claude.json.tmpl "$claude_modifier"
authorization_key=Author
authorization_key+=ization
cat > "$test_dir/claude-input.json" <<EOF
{
  "unrelated": "preserved",
  "pluginUsage": {
    "context7@inline": {"usageCount": 7},
    "serena@claude-plugins-official": {"usageCount": 3},
    "serena@inline": {"usageCount": 2}
  },
  "mcpServers": {
    "context7": {"type": "http", "url": "https://mcp.context7.com/mcp", "headers": {"$context7_field": "context7-canary"}, "timeout": 60000},
    "firecrawl": {"type": "http", "url": "https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp", "env": {"$firecrawl_field": "firecrawl-env-canary"}, "headers": {"$authorization_key": "$firecrawl_bearer_header"}, "tools": ["scrape"]},
    "github": {"type": "http", "url": "https://github.example.invalid", "env": {"$github_field": "github-canary"}, "disabled": true},
    "greptile": {"type": "http", "url": "https://greptile.example.invalid", "http_headers": {"$authorization_key": "greptile-canary"}, "timeout": 30000},
    "notes": {"command": "uvx", "args": ["notes-mcp"], "env": {"NOTES_ENV": "preserved"}},
    "serena": {"command": "serena", "args": ["start-mcp-server"]}
  }
}
EOF
"$claude_modifier" < "$test_dir/claude-input.json" > "$test_dir/claude-output.json"
jq -e --arg command "$fixture_home/.local/bin/secret-exec" '
  .unrelated == "preserved" and
  .pluginUsage["context7@inline"] == {usageCount: 7} and
  (.mcpServers | has("context7") | not) and
  (.mcpServers | has("firecrawl") | not) and
  .mcpServers.github == {command: $command, args: ["github", "--", "npx", "-y", "mcp-remote@0.1.38", "https://api.githubcopilot.com/mcp/", "--header", "Authorization:Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}"], disabled: true} and
  .mcpServers.greptile == {command: $command, args: ["greptile", "--", "npx", "-y", "mcp-remote@0.1.38", "https://api.greptile.com/mcp", "--header", "Authorization:Bearer ${GREPTILE_API_KEY}"], timeout: 30000} and
  .mcpServers.notes == {command: "uvx", args: ["notes-mcp"], env: {NOTES_ENV: "preserved"}} and
  (.mcpServers | has("serena") | not) and
  (.pluginUsage | has("serena@claude-plugins-official") | not) and
  (.pluginUsage | has("serena@inline") | not) and
  ([.mcpServers.github, .mcpServers.greptile] |
    all(. as $server | ["type", "url", "env", "env_vars", "headers", "http_headers", "bearer_token_env_var"] |
      all(. as $field | ($server | has($field) | not))))
' "$test_dir/claude-output.json" > /dev/null || fail 'Claude MCP bindings must use process-scoped launch profiles and delete retired entries'
! rg -n 'context7-canary|firecrawl-canary|firecrawl-env-canary|firecrawl-header-canary|firecrawl-mcp|FIRECRAWL_API_KEY|github-canary|greptile-canary|ambient-canary' "$test_dir/claude-output.json" >/dev/null || \
  fail 'Claude output must retire credential-bearing MCP URLs and Firecrawl entries'
[[ $(tail -c 1 "$test_dir/claude-output.json" | od -An -c | tr -d ' ') == '}' ]] ||
  fail 'Claude output must end without a final newline, as Claude Code writes ~/.claude.json'

# Claude Code takes Context7 from the official plugin (dotfiles#521) and retires
# the local Firecrawl MCP server: the modifier removes user-scope context7 and
# firecrawl entries in every form, keeps every other entry byte-unchanged, and
# handles an empty or missing file without adding firecrawl.
claude_managed_output=$(jq -c '.mcpServers | {github, greptile, notes}' "$test_dir/claude-output.json")
for context7_entry in \
  "{\"command\": \"$fixture_home/.local/bin/secret-exec\", \"args\": [\"context7\", \"--\", \"npx\", \"-y\", \"@upstash/context7-mcp@3.2.4\"]}" \
  '{"type": "http", "url": "https://mcp.context7.com/mcp"}' \
  "{\"command\": \"npx\", \"args\": [\"-y\", \"@upstash/context7-mcp\"], \"env\": {\"$context7_field\": \"context7-canary\"}}" \
  "{\"type\": \"http\", \"url\": \"https://mcp.context7.com/mcp\", \"headers\": {\"$context7_field\": \"context7-canary\"}}"; do
  jq --argjson entry "$context7_entry" '.mcpServers.context7 = $entry' \
    "$test_dir/claude-input.json" | "$claude_modifier" > "$test_dir/claude-context7-output.json"
  jq -e --argjson managed "$claude_managed_output" '
    (.mcpServers | has("context7") | not) and
    (.mcpServers | has("firecrawl") | not) and
    (.mcpServers | {github, greptile, notes}) == $managed
  ' "$test_dir/claude-context7-output.json" > /dev/null ||
    fail "the Claude modifier must remove a user-scope context7 entry and keep the other managed entries: $context7_entry"
  ! rg -n 'context7-canary' "$test_dir/claude-context7-output.json" > /dev/null ||
    fail 'Claude output must not keep a Context7 key'
done
for firecrawl_entry in \
  "{\"command\": \"$fixture_home/.local/bin/secret-exec\", \"args\": [\"firecrawl\", \"--\", \"npx\", \"-y\", \"firecrawl-mcp@3.22.3\"]}" \
  "{\"type\": \"http\", \"url\": \"https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp\", \"env\": {\"$firecrawl_field\": \"firecrawl-env-canary\"}, \"headers\": {\"$authorization_key\": \"$firecrawl_bearer_header\"}}" \
  '{"command": "npx", "args": ["-y", "firecrawl-mcp"]}'; do
  jq --argjson entry "$firecrawl_entry" '.mcpServers.firecrawl = $entry' \
    "$test_dir/claude-output.json" | "$claude_modifier" > "$test_dir/claude-firecrawl-output.json"
  cmp -s "$test_dir/claude-firecrawl-output.json" "$test_dir/claude-output.json" ||
    fail "the Claude modifier must remove firecrawl and leave every other entry byte-unchanged: $firecrawl_entry"
done
jq 'del(.mcpServers.context7, .mcpServers.firecrawl)' "$test_dir/claude-input.json" | "$claude_modifier" |
  jq -e '(.mcpServers | has("context7") | not) and (.mcpServers | has("firecrawl") | not)' > /dev/null ||
  fail 'the Claude modifier must not add a context7 or firecrawl entry'
"$claude_modifier" < /dev/null > "$test_dir/claude-empty.json"
jq -e '(.mcpServers | keys) == ["github", "greptile"]' "$test_dir/claude-empty.json" > /dev/null ||
  fail 'an empty Claude config must gain only the managed github and greptile entries with no firecrawl entry'
[[ $(tail -c 1 "$test_dir/claude-empty.json" | od -An -c | tr -d ' ') == '}' ]] ||
  fail 'an empty Claude config output must end without a final newline'
"$claude_modifier" < "$test_dir/claude-output.json" | cmp -s - "$test_dir/claude-output.json" ||
  fail 'the Claude modifier must be idempotent'

settings_modifier=$test_dir/modify-claude-settings
render_modifier home/dot_claude/modify_private_settings.json.tmpl "$settings_modifier"
cat > "$test_dir/settings-input.json" <<'EOF'
{
  "unrelated": "preserved",
  "enabledPlugins": {
    "context7@claude-plugins-official": false,
    "context7@inline": true,
    "context7@synced": true,
    "firecrawl@claude-plugins-official": true,
    "github@claude-plugins-official": true,
    "greptile@claude-plugins-official": true,
    "serena@claude-plugins-official": true
  }
}
EOF
"$settings_modifier" < "$test_dir/settings-input.json" > "$test_dir/settings-output.json"
jq -e '
  .unrelated == "preserved" and
  .enabledPlugins["context7@claude-plugins-official"] == true and
  .enabledPlugins["context7@inline"] == false and
  .enabledPlugins["context7@synced"] == false and
  .enabledPlugins["firecrawl@claude-plugins-official"] == true and
  .enabledPlugins["github@claude-plugins-official"] == false and
  .enabledPlugins["greptile@claude-plugins-official"] == false and
  (.enabledPlugins | has("serena@claude-plugins-official") | not)
' "$test_dir/settings-output.json" > /dev/null || fail 'the official Context7 plugin must be on, its account copies off, and the GitHub and Greptile plugin MCPs off without disabling Firecrawl skills'
# With no context7 entries at all, the official one is written true and the
# account copies false (dotfiles#521).
jq 'del(.enabledPlugins["context7@claude-plugins-official", "context7@inline", "context7@synced"])' \
  "$test_dir/settings-input.json" | "$settings_modifier" | jq -e '
  .enabledPlugins["context7@claude-plugins-official"] == true and
  .enabledPlugins["context7@inline"] == false and
  .enabledPlugins["context7@synced"] == false and
  .enabledPlugins["github@claude-plugins-official"] == false and
  .enabledPlugins["greptile@claude-plugins-official"] == false
' > /dev/null || fail 'a missing official Context7 entry must be written true, with its account copies false'
# Transcripts are kept for ten years (dotfiles#650): a missing cleanupPeriodDays
# is written as 3650, and an existing one is replaced in place, like the forced
# plugin entries, with every other key kept.
jq -e '.cleanupPeriodDays == 3650' "$test_dir/settings-output.json" > /dev/null ||
  fail 'a missing cleanupPeriodDays must be written as 3650'
print -r -- '{"cleanupPeriodDays": 30, "unrelated": "preserved", "enabledPlugins": {}}' |
  "$settings_modifier" > "$test_dir/cleanup-output.json"
jq -e '
  (keys_unsorted - ["deniedMcpServers"]) ==
    ["cleanupPeriodDays", "unrelated", "enabledPlugins", "skillListingBudgetFraction"] and
  .cleanupPeriodDays == 3650 and
  .unrelated == "preserved"
' "$test_dir/cleanup-output.json" > /dev/null ||
  fail 'an existing cleanupPeriodDays must be replaced with 3650 in place, with other keys kept'
"$settings_modifier" < "$test_dir/cleanup-output.json" | cmp -s - "$test_dir/cleanup-output.json" ||
  fail 'the settings modifier must leave cleanupPeriodDays 3650 unchanged'
# The skill list gets 2% of the context window, so that fewer skills lose their
# descriptions: a missing skillListingBudgetFraction is written as the number
# 0.02, and an existing one is replaced in place, with every other key kept.
jq -e '.skillListingBudgetFraction == 0.02' "$test_dir/settings-output.json" > /dev/null ||
  fail 'a missing skillListingBudgetFraction must be written as the number 0.02'
for budget in 0.01 0.5 '"0.02"' null; do
  print -r -- '{"skillListingBudgetFraction": '"$budget"', "skillListingMaxDescChars": 1000, "enabledPlugins": {}}' |
    "$settings_modifier" > "$test_dir/skill-budget-output.json"
  jq -e '
    (keys_unsorted - ["deniedMcpServers"]) ==
      ["skillListingBudgetFraction", "skillListingMaxDescChars", "enabledPlugins", "cleanupPeriodDays"] and
    .skillListingBudgetFraction == 0.02 and
    .skillListingMaxDescChars == 1000
  ' "$test_dir/skill-budget-output.json" > /dev/null ||
    fail "an existing skillListingBudgetFraction must be replaced with 0.02 in place, with other keys kept: $budget"
done
"$settings_modifier" < "$test_dir/skill-budget-output.json" | cmp -s - "$test_dir/skill-budget-output.json" ||
  fail 'the settings modifier must leave skillListingBudgetFraction 0.02 unchanged'

# Some plugins stay on without their local servers: the modifier touches only
# the names listed in localServers (false adds the denial if missing, true
# removes only that exact serverName) and leaves every other entry untouched.
# The expected entries come from the data file, so setting a server to true in
# claude-plugins.toml needs no edit here.
servers_off=$(python3 -I -S - home/.chezmoidata/claude-plugins.toml <<'PYEOF'
import json, sys, tomllib
with open(sys.argv[1], "rb") as data_file:
    plugins = tomllib.load(data_file)["claudePlugins"]
servers = plugins.get("localServers", {})
assert isinstance(servers, dict)
assert all(type(enabled) is bool for enabled in servers.values())
assert {name.split(":")[1] for name in servers} <= set(plugins["accepted"])
print(json.dumps([{"serverName": name} for name in sorted(servers) if not servers[name]]))
PYEOF
) || fail 'localServers must map accepted plugins to true or false'
jq -e --argjson off "$servers_off" '
  if ($off | length) == 0 then has("deniedMcpServers") | not
  else .deniedMcpServers == $off end
' "$test_dir/settings-output.json" > /dev/null ||
  fail 'a missing deniedMcpServers must be written as the false localServers entries'
jq -e 'has("hooks") | not' "$test_dir/settings-output.json" > /dev/null ||
  fail 'the settings modifier must add no hooks'
cat > "$test_dir/servers-input.json" <<'EOF'
{
  "hooks": {
    "Stop": [{"hooks": [{"type": "command", "command": "fixture-hook", "timeout": 1.50}]}]
  },
  "deniedMcpServers": [
    {"serverName": "fixture-server"},
    {"serverName": "plugin:hand-added:server"},
    {"serverCommand": ["npx", "plugin:fixture"]},
    {"serverUrl": "https://fixture.example.invalid/*"},
    {"serverName": "fixture:plugin:server"}
  ],
  "allowedMcpServers": [{"serverName": "plugin:firebase:firebase"}],
  "enabledPlugins": {"firebase@synced": true, "pdf-viewer@synced": true},
  "trailing": null
}
EOF
"$settings_modifier" < "$test_dir/servers-input.json" > "$test_dir/servers-output.json"
jq -e --argjson off "$servers_off" '
  .deniedMcpServers == [
    {serverName: "fixture-server"},
    {serverName: "plugin:hand-added:server"},
    {serverCommand: ["npx", "plugin:fixture"]},
    {serverUrl: "https://fixture.example.invalid/*"},
    {serverName: "fixture:plugin:server"}
  ] + $off
' "$test_dir/servers-output.json" > /dev/null ||
  fail 'unlisted plugin denials and other entries must survive alongside the false localServers entries'
jq -e '.enabledPlugins["firebase@synced"] == true and .enabledPlugins["pdf-viewer@synced"] == true' \
  "$test_dir/servers-output.json" > /dev/null ||
  fail 'a plugin whose local server is off must stay on'
diff <(jq 'del(.enabledPlugins, .deniedMcpServers)' "$test_dir/servers-input.json") \
  <(jq 'del(.enabledPlugins, .cleanupPeriodDays, .skillListingBudgetFraction, .deniedMcpServers)' "$test_dir/servers-output.json") > /dev/null ||
  fail 'hooks and every other setting must be preserved when plugin servers are configured'
jq '.hooks' "$test_dir/servers-output.json" | grep -q '"timeout": 1.50' ||
  fail 'hook number literals must be preserved when plugin servers are configured'
"$settings_modifier" < "$test_dir/servers-output.json" | cmp -s - "$test_dir/servers-output.json" ||
  fail 'the plugin server denials must be unchanged by a second run'

# Render against a modified claude-plugins.toml copy because chezmoi merges
# --override-data tables onto .chezmoidata rather than replacing them.
local_servers_source=$test_dir/local-servers-source
mkdir -p -- "$local_servers_source/.chezmoidata"
render_with_local_servers() {
  python3 -I -S - home/.chezmoidata/claude-plugins.toml "$1" > "$local_servers_source/.chezmoidata/claude-plugins.toml" <<'PYEOF'
import re, sys
with open(sys.argv[1], encoding="utf-8") as data_file:
    text = data_file.read()
updated, count = re.subn(
    r"^\[claudePlugins\.localServers\]\n.*?(?=^\[|\Z)",
    sys.argv[2],
    text,
    flags=re.M | re.S,
)
assert count == 1, f"expected one [claudePlugins.localServers] table, got {count}"
sys.stdout.write(updated)
PYEOF
  chezmoi -S "$local_servers_source" execute-template --override-data "$darwin_data" \
    < home/dot_claude/modify_private_settings.json.tmpl
}

table_modifier=$test_dir/modify-claude-settings-table
render_with_local_servers $'[claudePlugins.localServers]\n"plugin:firebase:firebase" = false\n' > "$table_modifier"
chmod +x "$table_modifier"
# Applying false twice adds one entry; null deniedMcpServers counts as absent,
# and hand-added and prefix-similar plugin: denials survive.
print -r -- '{"unrelated": "preserved", "enabledPlugins": {}}' |
  "$table_modifier" > "$test_dir/false-once.json"
"$table_modifier" < "$test_dir/false-once.json" > "$test_dir/false-twice.json"
jq -e '
  .deniedMcpServers == [{serverName: "plugin:firebase:firebase"}] and
  .unrelated == "preserved"
' "$test_dir/false-once.json" > /dev/null ||
  fail 'false must add one denial when missing'
cmp -s "$test_dir/false-once.json" "$test_dir/false-twice.json" ||
  fail 'applying false twice must add only one entry and be idempotent'
print -r -- '{"deniedMcpServers": null, "unrelated": "preserved", "enabledPlugins": {}}' |
  "$table_modifier" | jq -e '
    .deniedMcpServers == [{serverName: "plugin:firebase:firebase"}] and
    .unrelated == "preserved"
  ' > /dev/null ||
  fail 'false with a null deniedMcpServers must treat null as absent and write the denial'
print -r -- '{"deniedMcpServers": [{"serverName": "plugin:hand:blocked"}, {"serverName": "plugin:firebase:firebase-extra"}], "enabledPlugins": {}}' |
  "$table_modifier" | jq -e '
    .deniedMcpServers == [
      {serverName: "plugin:hand:blocked"},
      {serverName: "plugin:firebase:firebase-extra"},
      {serverName: "plugin:firebase:firebase"}
    ]
  ' > /dev/null ||
  fail 'a plugin: denial added by hand and prefix-similar entries must survive an apply'

# true removes only its own exact serverName (including duplicates), leaving
# hand-added, prefix-similar, non-serverName and non-object entries untouched.
render_with_local_servers $'[claudePlugins.localServers]\n"plugin:firebase:firebase" = true\n"plugin:supericons:supericons" = false\n' > "$table_modifier"
print -r -- '{
  "deniedMcpServers": [
    {"serverName": "plugin:hand:blocked"},
    {"serverName": "plugin:firebase:firebase"},
    {"serverName": "plugin:firebase:firebase-extra"},
    {"serverCommand": ["npx", "plugin:firebase:firebase"]},
    "plugin:firebase:firebase",
    {"serverName": "plugin:firebase:firebase"}
  ],
  "enabledPlugins": {}
}' | "$table_modifier" | jq -e '
  .deniedMcpServers == [
    {serverName: "plugin:hand:blocked"},
    {serverName: "plugin:firebase:firebase-extra"},
    {serverCommand: ["npx", "plugin:firebase:firebase"]},
    "plugin:firebase:firebase",
    {serverName: "plugin:supericons:supericons"}
  ]
' > /dev/null ||
  fail 'true must remove only its own exact serverName and leave every other entry intact'

# Removing the last entry deletes deniedMcpServers; a missing, null or
# already-empty deniedMcpServers stays untouched.
render_with_local_servers $'[claudePlugins.localServers]\n"plugin:firebase:firebase" = true\n' > "$table_modifier"
"$table_modifier" < "$test_dir/false-once.json" | jq -e 'has("deniedMcpServers") | not' > /dev/null ||
  fail 'removing the last denial with true must leave no empty deniedMcpServers behind'
print -r -- '{"unrelated": "preserved", "enabledPlugins": {}}' |
  "$table_modifier" | jq -e '(has("deniedMcpServers") | not) and .unrelated == "preserved"' > /dev/null ||
  fail 'true with no deniedMcpServers must not add one'
print -r -- '{"deniedMcpServers": null, "unrelated": "preserved", "enabledPlugins": {}}' |
  "$table_modifier" | jq -e '
    has("deniedMcpServers") and .deniedMcpServers == null and .unrelated == "preserved"
  ' > /dev/null ||
  fail 'true with a null deniedMcpServers must leave it unchanged'
print -r -- '{"deniedMcpServers": [], "enabledPlugins": {}}' |
  "$table_modifier" | jq -e '.deniedMcpServers == []' > /dev/null ||
  fail 'true with an already-empty deniedMcpServers must leave it unchanged'

# Deleting a name from localServers leaves its entry in the settings, so
# undoing means true.
render_with_local_servers $'[claudePlugins.localServers]\n"plugin:supericons:supericons" = false\n' > "$table_modifier"
"$table_modifier" < "$test_dir/false-once.json" | jq -e '
  .deniedMcpServers == [
    {serverName: "plugin:firebase:firebase"},
    {serverName: "plugin:supericons:supericons"}
  ]
' > /dev/null ||
  fail 'deleting a name from localServers must leave its existing denial in place'

# Any non-array deniedMcpServers other than null fails the modifier with no
# output (null counts as absent, tested above).
for bad_denied in '{}' '"plugin:firebase:firebase"' 'false' 'true' '123'; do
  if bad_output=$(print -r -- "{\"deniedMcpServers\": $bad_denied, \"enabledPlugins\": {}}" |
    "$table_modifier" 2> /dev/null); then
    fail "a non-null non-array deniedMcpServers must fail the apply: $bad_denied"
  fi
  [[ -z $bad_output ]] || fail "a failing non-null non-array deniedMcpServers must print nothing: $bad_denied"
done

# An empty or missing localServers table changes nothing in deniedMcpServers.
empty_table_modifier=$test_dir/modify-claude-settings-empty-table
missing_table_modifier=$test_dir/modify-claude-settings-missing-table
render_with_local_servers $'[claudePlugins.localServers]\n' > "$empty_table_modifier" ||
  fail 'an empty localServers table must render'
render_with_local_servers '' > "$missing_table_modifier" ||
  fail 'a missing localServers table must render'
chmod +x "$empty_table_modifier" "$missing_table_modifier"
cmp -s "$empty_table_modifier" "$missing_table_modifier" ||
  fail 'a missing localServers table must behave identically to an empty table'
"$empty_table_modifier" < "$test_dir/servers-input.json" | jq -e --slurpfile input "$test_dir/servers-input.json" '
  .deniedMcpServers == $input[0].deniedMcpServers
' > /dev/null ||
  fail 'an empty localServers table must leave existing deniedMcpServers untouched'
print -r -- '{"unrelated": "preserved", "enabledPlugins": {}}' |
  "$empty_table_modifier" | jq -e '(has("deniedMcpServers") | not) and .unrelated == "preserved"' > /dev/null ||
  fail 'an empty localServers table must not add deniedMcpServers when missing'
print -r -- '{"deniedMcpServers": [], "enabledPlugins": {}}' |
  "$empty_table_modifier" | jq -e '.deniedMcpServers == []' > /dev/null ||
  fail 'an empty localServers table must leave an empty deniedMcpServers untouched'

# Any value other than true or false must stop the render.
for invalid_value in '"false"' '"true"' '0' '1' '[]' '{}'; do
  if render_error=$(render_with_local_servers \
    $'[claudePlugins.localServers]\n"plugin:firebase:firebase" = '"$invalid_value"$'\n' \
    2>&1 > /dev/null); then
    fail "a non-boolean localServers value must fail the render: $invalid_value"
  fi
  [[ $render_error == *'must be true or false'* ]] ||
    fail "a non-boolean localServers value must fail with its own message: $invalid_value"
done
if render_error=$(chezmoi -S "$repo_root/home" execute-template \
  --override-data "$(jq -c '.claudePlugins.localServers["plugin:firebase:firebase"] = null' <<< "$darwin_data")" \
  < home/dot_claude/modify_private_settings.json.tmpl 2>&1 > /dev/null); then
  fail 'a null localServers value must fail the render'
fi
[[ $render_error == *'must be true or false'* ]] ||
  fail 'a null localServers value must fail with its own message'
for invalid_table in 'localServers = []' 'localServers = false' 'localServers = "off"'; do
  if render_error=$(render_with_local_servers "$invalid_table"$'\n' 2>&1 > /dev/null); then
    fail "a non-table localServers must fail the render: $invalid_table"
  fi
  [[ $render_error == *'localServers must be a table'* ]] ||
    fail "a non-table localServers must fail with its own message: $invalid_table"
done
if render_error=$(chezmoi -S "$repo_root/home" execute-template \
  --override-data "$(jq -c '.claudePlugins.localServers = null' <<< "$darwin_data")" \
  < home/dot_claude/modify_private_settings.json.tmpl 2>&1 > /dev/null); then
  fail 'a null localServers must fail the render'
fi
[[ $render_error == *'localServers must be a table'* ]] ||
  fail 'a null localServers must fail with its own message'
for invalid_name in firebase plugin:firebase 'plugin:firebase:' 'plugin:fire base:firebase' "plugin:firebase:fire'base" \
  plugin:firebase:firebase:extra; do
  if render_error=$(render_with_local_servers \
    $'[claudePlugins.localServers]\n"'"$invalid_name"$'" = false\n' \
    2>&1 > /dev/null); then
    fail "an invalid localServers name must fail the render: $invalid_name"
  fi
  [[ $render_error == *'invalid local-server name'* ]] ||
    fail "an invalid localServers name must fail with its own message: $invalid_name"
done

# Plugin enablement from the explicit lists (dotfiles#479).
python3 -I -S - home/.chezmoidata/claude-plugins.toml <<'PYEOF' || fail 'accepted and explicitly-off plugin lists must hold 52 and 30 distinct, disjoint names, with the 17 plugins turned off on 2026-12-31 off and loom, design, cloudflare and huggingface-skills accepted'
import sys, tomllib
with open(sys.argv[1], "rb") as data_file:
    plugins = tomllib.load(data_file)["claudePlugins"]
accepted, off = plugins["accepted"], plugins["explicitlyOff"]
assert len(accepted) == len(set(accepted)) == 52
assert {"loom", "design", "cloudflare", "huggingface-skills"} <= set(accepted)
assert len(off) == len(set(off)) == 30
assert not set(accepted) & set(off)
assert "real-skills-leashed" in off
assert "real-skills-unleashed" in accepted
assert {"investment-banking", "pitch-agent"} <= set(off)
assert not {"investment-banking", "pitch-agent"} & set(accepted)
assert {"social-media-skills", "sales", "searchfit-seo", "canva", "marketing", "vercel",
        "render", "redis-development", "stripe", "sentry", "resend", "posthog", "railway",
        "figma", "data", "obsidian", "quickbooks"} <= set(off)
PYEOF
python3 -I -S - home/.chezmoidata/claude-plugins.toml <<'PYEOF' || fail 'localWins must be exactly cloudflare, skill-creator and context7, all accepted, and off exactly linear@claude-plugins-official and huggingface-skills@claude-plugins-official, naming no local-wins plugin'
import sys, tomllib
with open(sys.argv[1], "rb") as data_file:
    plugins = tomllib.load(data_file)["claudePlugins"]
one_copy = plugins["oneCopyPerSkill"]
assert one_copy["localWins"] == ["cloudflare", "skill-creator", "context7"]
assert one_copy["off"] == ["linear@claude-plugins-official",
                          "huggingface-skills@claude-plugins-official"]
assert set(one_copy["localWins"]) <= set(plugins["accepted"])
assert not any(entry.split("@")[0] in one_copy["localWins"] for entry in one_copy["off"])
PYEOF
# The account copies of these eleven win (dotfiles#538): no rule names them.
python3 -I -S - home/.chezmoidata/claude-plugins.toml <<'PYEOF' || fail 'the eleven account-copy plugins must be accepted and have no entry in explicitlyOff, localWins, off or on'
import sys, tomllib
with open(sys.argv[1], "rb") as data_file:
    plugins = tomllib.load(data_file)["claudePlugins"]
one_copy = plugins["oneCopyPerSkill"]
account_copies_win = {"agent-sdk-dev", "clangd-lsp", "claude-code-setup", "codex",
                      "firebase", "firecrawl", "gopls-lsp", "lua-lsp", "mcp-apps",
                      "rust-analyzer-lsp", "typescript-lsp"}
assert account_copies_win <= set(plugins["accepted"])
assert not account_copies_win & (set(plugins["explicitlyOff"]) | set(one_copy["localWins"]))
assert not any(entry.split("@")[0] in account_copies_win
               for entry in one_copy["off"] + one_copy["on"])
PYEOF
explicitly_off=$(python3 -I -S - home/.chezmoidata/claude-plugins.toml <<'PYEOF'
import json, sys, tomllib
with open(sys.argv[1], "rb") as data_file:
    print(json.dumps(tomllib.load(data_file)["claudePlugins"]["explicitlyOff"]))
PYEOF
)

plugins_root=$fixture_home/.claude/plugins
registry=$plugins_root/installed_plugins.json
mkdir -p -- "$plugins_root"
# Explicitly-off names with local keys, a name that only starts with one, names
# on neither list, accepted names and one-copy entries.
cat > "$registry" <<'EOF'
{"version": 2, "plugins": {
  "supabase@claude-plugins-official": [],
  "real-skills-leashed@fixture-market": [],
  "remotion@other-market": [],
  "supabase-extra@claude-plugins-official": [],
  "unlisted-local@claude-plugins-official": [],
  "unlisted-fresh@claude-plugins-official": [],
  "codex@openai-codex": [],
  "cloudflare@claude-plugins-official": [],
  "firecrawl@claude-plugins-official": []
}}
EOF
cat > "$test_dir/plugins-input.json" <<'EOF'
{
  "unrelated": {
    "number": 1.50,
    "text": "é é",
    "list": [3, 1, 2]
  },
  "enabledPlugins": {
    "codex@openai-codex": true,
    "amd-skills@inline": true,
    "mergecraft@inline": true,
    "tricritical@synced": false,
    "unlisted-local@claude-plugins-official": true,
    "hand-curated@inline": false,
    "firecrawl@claude-plugins-official": true,
    "serena@claude-plugins-official": true
  },
  "trailing": null
}
EOF
"$settings_modifier" < "$test_dir/plugins-input.json" > "$test_dir/plugins-output.json"
jq -e '.enabledPlugins | to_entries[:7] == [
  {key: "codex@openai-codex", value: true},
  {key: "amd-skills@inline", value: false},
  {key: "mergecraft@inline", value: true},
  {key: "tricritical@synced", value: false},
  {key: "unlisted-local@claude-plugins-official", value: true},
  {key: "hand-curated@inline", value: false},
  {key: "firecrawl@claude-plugins-official", value: true}
]' "$test_dir/plugins-output.json" > /dev/null ||
  fail 'existing enabledPlugins entries must keep their place and value, except explicitly-off ones turned off and the stale Serena entry removed'
jq -e '.enabledPlugins | has("serena@claude-plugins-official") | not' "$test_dir/plugins-output.json" > /dev/null ||
  fail 'the stale Serena entry must be removed'
jq -e --argjson off "$explicitly_off" '
  (.enabledPlugins | to_entries[7:]) as $added |
  ($added | map(select(.value == true) | .key) | sort) ==
    ["cloudflare@claude-plugins-official", "context7@claude-plugins-official", "skill-creator@claude-plugins-official"] and
  ($added | map(select(.value == false) | .key) | sort) == (
    [$off[] | (. + "@inline"), (. + "@synced")] - ["amd-skills@inline"] + [
      "supabase@claude-plugins-official",
      "real-skills-leashed@fixture-market",
      "remotion@other-market",
      "linear@claude-plugins-official",
      "huggingface-skills@claude-plugins-official",
      "cloudflare@inline",
      "cloudflare@synced",
      "skill-creator@inline",
      "skill-creator@synced",
      "context7@inline",
      "context7@synced",
      "github@claude-plugins-official",
      "greptile@claude-plugins-official"
    ] | sort) and
  ($added | length) == ($added | map(.key) | unique | length)
' "$test_dir/plugins-output.json" > /dev/null ||
  fail 'the modifier must add false entries for exactly the explicitly-off names in both account forms and their installed keys, the local-wins and one-copy rules and the managed entries, and true for the three local-wins official entries'
jq -e '
  .enabledPlugins as $p |
  ["investment-banking", "pitch-agent"] |
  all(. as $n | $p[$n + "@inline"] == false and $p[$n + "@synced"] == false)
' "$test_dir/plugins-output.json" > /dev/null ||
  fail 'investment-banking and pitch-agent must be false in both account forms'

# A plugin turned off on 2026-12-31 goes from on to off in both account forms and
# in its installed local entry; names that only share a part with one, and
# plugins that stay on, are kept.
cp -- "$registry" "$test_dir/registry-before-turned-off.json"
jq '.plugins += {"vercel@claude-plugins-official": [], "data-fixture@claude-plugins-official": []}' \
  "$test_dir/registry-before-turned-off.json" > "$registry"
cat > "$test_dir/turned-off-input.json" <<'EOF'
{"enabledPlugins": {
  "vercel@claude-plugins-official": true,
  "vercel@inline": true,
  "vercel@synced": true,
  "sales@synced": true,
  "data-fixture@claude-plugins-official": true,
  "design@synced": true,
  "loom@loom": true
}}
EOF
"$settings_modifier" < "$test_dir/turned-off-input.json" > "$test_dir/turned-off-output.json"
jq -e '
  .enabledPlugins as $p |
  ([$p["vercel@claude-plugins-official", "vercel@inline", "vercel@synced", "sales@synced"]] | all(. == false)) and
  ([$p["data-fixture@claude-plugins-official", "design@synced", "loom@loom"]] | all(. == true))
' "$test_dir/turned-off-output.json" > /dev/null ||
  fail 'a turned-off plugin must become false in every copy, and similar names and plugins that stay on must be kept'

# Undoing it, as claude-plugins.toml describes: the entries stay false when the
# name only leaves explicitlyOff, and become true when they are also listed in
# oneCopyPerSkill.on. --override-data replaces arrays whole.
render_vercel_undo() {
  chezmoi -S "$repo_root/home" execute-template --override-data "$(python3 -I -S - \
    home/.chezmoidata/claude-plugins.toml "$darwin_data" "$@" <<'PYEOF'
import json, sys, tomllib
with open(sys.argv[1], "rb") as data_file:
    plugins = tomllib.load(data_file)["claudePlugins"]
data = json.loads(sys.argv[2])
data["claudePlugins"] = {
    "explicitlyOff": [name for name in plugins["explicitlyOff"] if name != "vercel"],
    "oneCopyPerSkill": {"on": plugins["oneCopyPerSkill"]["on"] + sys.argv[3:]},
}
print(json.dumps(data))
PYEOF
  )" < home/dot_claude/modify_private_settings.json.tmpl
}
undo_modifier=$test_dir/modify-claude-settings-undo
render_vercel_undo > "$undo_modifier"
chmod +x "$undo_modifier"
"$undo_modifier" < "$test_dir/turned-off-output.json" | cmp -s - "$test_dir/turned-off-output.json" ||
  fail 'taking a name off explicitlyOff alone must leave its false entries as they are'
jq '.enabledPlugins["vercel@synced"] = true' "$test_dir/turned-off-output.json" > "$test_dir/turned-on-by-hand.json"
"$undo_modifier" < "$test_dir/turned-on-by-hand.json" | cmp -s - "$test_dir/turned-on-by-hand.json" ||
  fail 'an entry set to true by hand must be kept once its name is off explicitlyOff'
"$settings_modifier" < "$test_dir/turned-on-by-hand.json" | cmp -s - "$test_dir/turned-off-output.json" ||
  fail 'an entry set to true by hand must become false again while its name is in explicitlyOff'
render_vercel_undo vercel@claude-plugins-official vercel@inline vercel@synced > "$undo_modifier"
"$undo_modifier" < "$test_dir/turned-off-output.json" > "$test_dir/turned-on-output.json"
diff <(jq '.enabledPlugins["vercel@claude-plugins-official", "vercel@inline", "vercel@synced"] = true' \
  "$test_dir/turned-off-output.json") "$test_dir/turned-on-output.json" > /dev/null ||
  fail 'a name off explicitlyOff with its entries in oneCopyPerSkill.on must be on in those copies, with nothing else changed'
cp -- "$test_dir/registry-before-turned-off.json" "$registry"

# The local copy wins for cloudflare, skill-creator and context7: the official
# entry is written true even where it exists as false, with no account entries
# present; linear stays false at the official marketplace; every other entry and
# setting is kept byte for byte, and a second run changes nothing.
cat > "$test_dir/local-wins-input.json" <<'EOF'
{
  "unrelated": {"number": 1.50, "text": "é é"},
  "enabledPlugins": {
    "cloudflare@claude-plugins-official": false,
    "skill-creator@claude-plugins-official": false,
    "context7@claude-plugins-official": false,
    "linear@claude-plugins-official": true,
    "firecrawl@claude-plugins-official": true,
    "kept-fixture@claude-plugins-official": false
  },
  "trailing": null
}
EOF
"$settings_modifier" < "$test_dir/local-wins-input.json" > "$test_dir/local-wins-output.json"
jq -e '
  .enabledPlugins as $p |
  ["cloudflare", "skill-creator", "context7"] |
  all(. as $n |
    $p[$n + "@claude-plugins-official"] == true and
    $p[$n + "@inline"] == false and $p[$n + "@synced"] == false)
' "$test_dir/local-wins-output.json" > /dev/null ||
  fail 'the three local-wins plugins must be true at the official marketplace and false in both account forms'
jq -e '
  .enabledPlugins as $p |
  $p["linear@claude-plugins-official"] == false and
  $p["firecrawl@claude-plugins-official"] == true and
  $p["kept-fixture@claude-plugins-official"] == false and
  ($p | has("firecrawl@inline") | not) and ($p | has("firecrawl@synced") | not)
' "$test_dir/local-wins-output.json" > /dev/null ||
  fail 'linear must stay false at the official marketplace, the Firecrawl and unrelated entries must be kept, and no Firecrawl account entry may be written'
diff <(jq 'del(.enabledPlugins)' "$test_dir/local-wins-input.json") \
  <(jq 'del(.enabledPlugins, .cleanupPeriodDays, .skillListingBudgetFraction, .deniedMcpServers)' "$test_dir/local-wins-output.json") > /dev/null ||
  fail 'settings other than enabledPlugins, cleanupPeriodDays, skillListingBudgetFraction and deniedMcpServers must be preserved when the local copy wins'
jq 'del(.enabledPlugins)' "$test_dir/local-wins-output.json" | grep -q '"number": 1.50' ||
  fail 'number literals must be preserved when the local copy wins'
"$settings_modifier" < "$test_dir/local-wins-output.json" | cmp -s - "$test_dir/local-wins-output.json" ||
  fail 'the local-wins output must be unchanged by a second run'

# The account copies win for eleven plugins (dotfiles#538): the modifier writes
# no key for either copy of any of them, even when the registry lists their local
# copies, and keeps an existing entry for either copy as it is, whatever its
# value, so it forces neither copy on or off.
account_copies_win='["agent-sdk-dev", "clangd-lsp", "claude-code-setup", "codex", "firebase", "firecrawl", "gopls-lsp", "lua-lsp", "mcp-apps", "rust-analyzer-lsp", "typescript-lsp"]'
cp -- "$registry" "$test_dir/registry-before-account-copies.json"
jq --argjson names "$account_copies_win" '
  .plugins += ([$names[] | {key: (. + "@claude-plugins-official"), value: []}] | from_entries) |
  .plugins["codex@openai-codex"] = [] |
  .plugins["firebase@fixture-market"] = []
' "$test_dir/registry-before-account-copies.json" > "$registry"
print -r -- '{"enabledPlugins": {"kept-fixture@claude-plugins-official": true}}' |
  "$settings_modifier" | jq -e --argjson names "$account_copies_win" '
  def plugin_name: sub("@[^@]*$"; "");
  [.enabledPlugins | keys[] | select(plugin_name | IN($names[]))] == [] and
  .enabledPlugins["kept-fixture@claude-plugins-official"] == true
' > /dev/null ||
  fail 'the modifier must write no key for either copy of the eleven plugins whose account copies win'
for forced in true false; do
  jq -n --argjson names "$account_copies_win" --argjson forced "$forced" '
    {enabledPlugins: ([$names[] |
      {key: (. + "@claude-plugins-official"), value: $forced},
      {key: (. + "@inline"), value: ($forced | not)},
      {key: (. + "@synced"), value: ($forced | not)}] +
      [{key: "codex@openai-codex", value: $forced},
       {key: "firebase@fixture-market", value: $forced}] | from_entries)}
  ' > "$test_dir/account-copies-input.json"
  "$settings_modifier" < "$test_dir/account-copies-input.json" |
    jq -e --argjson names "$account_copies_win" --slurpfile input "$test_dir/account-copies-input.json" '
    def plugin_name: sub("@[^@]*$"; "");
    (.enabledPlugins | with_entries(select(.key | plugin_name | IN($names[])))) ==
      $input[0].enabledPlugins
  ' > /dev/null ||
    fail "the modifier must keep every existing entry of the eleven plugins whose account copies win as it is (local copies $forced)"
done
cp -- "$test_dir/registry-before-account-copies.json" "$registry"
python3 -I -S - home/.chezmoidata/claude-plugins.toml <<'PYEOF' || fail 'the fixture names on neither list must appear in neither list'
import sys, tomllib
with open(sys.argv[1], "rb") as data_file:
    plugins = tomllib.load(data_file)["claudePlugins"]
assert not {"unlisted-local", "unlisted-fresh", "supabase-extra", "hand-curated"} & (
    set(plugins["accepted"]) | set(plugins["explicitlyOff"]))
PYEOF
diff <(jq 'del(.enabledPlugins)' "$test_dir/plugins-input.json") \
  <(jq 'del(.enabledPlugins, .cleanupPeriodDays, .skillListingBudgetFraction, .deniedMcpServers)' "$test_dir/plugins-output.json") > /dev/null ||
  fail 'settings other than enabledPlugins, cleanupPeriodDays, skillListingBudgetFraction and deniedMcpServers must be preserved'
jq 'del(.enabledPlugins)' "$test_dir/plugins-output.json" | grep -q '"number": 1.50' ||
  fail 'number literals in unrelated settings must be preserved byte for byte'
"$settings_modifier" < "$test_dir/plugins-output.json" > "$test_dir/plugins-output-2.json"
"$settings_modifier" < "$test_dir/plugins-output-2.json" > "$test_dir/plugins-output-3.json"
cmp -s "$test_dir/plugins-output.json" "$test_dir/plugins-output-2.json" &&
  cmp -s "$test_dir/plugins-output-2.json" "$test_dir/plugins-output-3.json" ||
  fail 'the settings modifier must be idempotent'
print -r -- '{"enabledPlugins": {"html@skills-dir": false}}' |
  "$settings_modifier" | jq -e '.enabledPlugins["html@skills-dir"] == true' > /dev/null ||
  fail 'the html user-skills entry must stay on'
# huggingface-skills uses its account copy (2026-12-07): the local copy is off,
# and the account copy's existing false entries, left by #483, turn on.
print -r -- '{"enabledPlugins": {"huggingface-skills@claude-plugins-official": true, "huggingface-skills@inline": false, "huggingface-skills@synced": false}}' |
  "$settings_modifier" | jq -e '
    .enabledPlugins["huggingface-skills@claude-plugins-official"] == false and
    .enabledPlugins["huggingface-skills@inline"] == true and
    .enabledPlugins["huggingface-skills@synced"] == true
  ' > /dev/null ||
  fail 'huggingface-skills must load its account copy, not its local copy'

# The stale Serena entry is removed even when the registry lists Serena.
cp -- "$registry" "$test_dir/installed-plugins.json"
jq '.plugins["serena@claude-plugins-official"] = []' "$test_dir/installed-plugins.json" > "$registry"
"$settings_modifier" < "$test_dir/plugins-input.json" |
  jq -e '.enabledPlugins | has("serena@claude-plugins-official") | not' > /dev/null ||
  fail 'the settings modifier must write no Serena key, even when the registry lists Serena'

# Without a registry, only the account forms of the explicitly-off names are set.
rm -f -- "$registry"
"$settings_modifier" < "$test_dir/plugins-input.json" | jq -e '
  .enabledPlugins as $p |
  $p["supabase@inline"] == false and $p["supabase@synced"] == false and
  ($p | has("supabase@claude-plugins-official") | not) and
  ($p | has("serena@claude-plugins-official") | not)
' > /dev/null || fail 'a missing installed-plugin registry must leave only the account forms of the explicitly-off names'

# An unreadable registry fails the apply with no output.
expect_modifier_failure() {
  local output
  if output=$("$settings_modifier" < "$test_dir/plugins-input.json" 2> /dev/null); then
    fail "$1"
  fi
  [[ -z $output ]] || fail "$1"
}
print -rn -- '{"version": 2, "plugins": {' > "$registry"
expect_modifier_failure 'a truncated installed-plugin registry must fail the apply'
: > "$registry"
expect_modifier_failure 'an empty installed-plugin registry must fail the apply'
{ cat -- "$test_dir/installed-plugins.json"; print -r -- '{"plugins": {}}'; } > "$registry"
expect_modifier_failure 'an installed-plugin registry holding two JSON documents must fail the apply'
{ cat -- "$test_dir/installed-plugins.json"; print -r -- '}'; } > "$registry"
expect_modifier_failure 'an installed-plugin registry with trailing garbage must fail the apply'
print -r -- '{"version": 2, "plugins": ["supabase@claude-plugins-official"]}' > "$registry"
expect_modifier_failure 'an installed-plugin registry whose plugins is not an object must fail the apply'
print -r -- '{"version": 2, "plugins": []}' > "$registry"
expect_modifier_failure 'an installed-plugin registry whose plugins is an empty list must fail the apply'
print -r -- '{"plugins": false}' > "$registry"
expect_modifier_failure 'an installed-plugin registry whose plugins is false must fail the apply'
print -r -- '{"plugins": null}' > "$registry"
expect_modifier_failure 'an installed-plugin registry whose plugins is null must fail the apply'
print -r -- '{}' > "$registry"
expect_modifier_failure 'an installed-plugin registry with no plugins key must fail the apply'
print -r -- '{"plugins": {}}' > "$registry"
"$settings_modifier" < "$test_dir/plugins-input.json" > /dev/null ||
  fail 'an installed-plugin registry with an empty plugins object must be valid'
cp -- "$test_dir/installed-plugins.json" "$registry"
"$settings_modifier" < "$test_dir/plugins-input.json" | cmp -s - "$test_dir/plugins-output.json" ||
  fail 'a restored installed-plugin registry must give the original output'

mcp_config_modifier=$test_dir/modify-mcp-config
render_modifier home/dot_config/modify_private_mcp-config.json.tmpl "$mcp_config_modifier"
authorization_header='Bearer '
authorization_header+='header-canary'
http_header_canary='http-header-'
http_header_canary+='canary'
cat > "$test_dir/mcp-config-input.json" <<EOF
{
  "unrelated": "preserved",
  "mcpServers": {
    "firecrawl": {
      "type": "http",
      "command": "npx",
      "args": ["mcp-remote", "https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp"],
      "env": {"$firecrawl_field": "environment-canary"},
      "headers": {"Authorization": "$authorization_header"},
      "http_headers": {"X-API-Key": "$http_header_canary"},
      "bearer_token_env_var": "FIRECRAWL_API_KEY",
      "tools": ["scrape"],
      "url": "https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp"
    },
    "notes": {
      "command": "uvx",
      "args": [
        "notes-mcp",
        "--flag"
      ],
      "env": {
        "EXAMPLE_ENV": "preserved"
      }
    }
  }
}
EOF
cat > "$test_dir/mcp-config-expected.json" <<'EOF'
{
  "unrelated": "preserved",
  "mcpServers": {
    "notes": {
      "command": "uvx",
      "args": [
        "notes-mcp",
        "--flag"
      ],
      "env": {
        "EXAMPLE_ENV": "preserved"
      }
    }
  }
}
EOF
"$mcp_config_modifier" < "$test_dir/mcp-config-input.json" > "$test_dir/mcp-config-output.json"
cmp -s "$test_dir/mcp-config-output.json" "$test_dir/mcp-config-expected.json" ||
  fail 'generic MCP config must delete firecrawl and keep every other entry byte-unchanged'
! rg -n 'firecrawl|environment-canary|header-canary|FIRECRAWL_API_KEY' \
  "$test_dir/mcp-config-output.json" >/dev/null || fail 'generic MCP output must not retain any Firecrawl entry or authentication data'
print -r -- "{\"mcpServers\":{\"firecrawl\":{\"type\":\"stdio\",\"command\":\"$fixture_home/.local/bin/secret-exec\",\"args\":[\"firecrawl\",\"--\",\"npx\",\"-y\",\"firecrawl-mcp@3.22.3\"]}}}" |
  "$mcp_config_modifier" | jq -e '. == {mcpServers: {}}' > /dev/null ||
  fail 'generic MCP config must delete the previous secret-exec Firecrawl launcher'
for mcp_input in '{"unrelated":"preserved"}' '{"mcpServers":null,"unrelated":"preserved"}' \
  '{"mcpServers":false,"unrelated":"preserved"}'; do
  print -rn -- "$mcp_input" | "$mcp_config_modifier" | jq -e '
    .unrelated == "preserved" and .mcpServers == {}
  ' > /dev/null || fail "generic MCP config must keep no firecrawl entry from: $mcp_input"
done
"$mcp_config_modifier" < /dev/null | jq -e '. == {mcpServers: {}}' > /dev/null ||
  fail 'an empty generic MCP config must end with no firecrawl entry'
"$mcp_config_modifier" < "$test_dir/mcp-config-output.json" | cmp -s - "$test_dir/mcp-config-output.json" ||
  fail 'the generic MCP config modifier must be idempotent'
expect_mcp_config_failure() {
  local output
  if output=$(print -rn -- "$2" | "$mcp_config_modifier" 2> /dev/null); then
    fail "$1"
  fi
  [[ -z $output ]] || fail "$1"
}
expect_mcp_config_failure 'a truncated generic MCP config must fail the apply' '{"mcpServers": {'
expect_mcp_config_failure 'a generic MCP config holding two JSON documents must fail the apply' '{} {}'
expect_mcp_config_failure 'a generic MCP config with a non-object mcpServers must fail the apply' '{"mcpServers": []}'
expect_mcp_config_failure 'a generic MCP config that is not an object must fail the apply' '[]'

cursor_modifier=$test_dir/modify-cursor-mcp
render_modifier home/dot_cursor/modify_private_mcp.json.tmpl "$cursor_modifier"
cursor_client_id_field=CLIENT
cursor_client_id_field+=_ID
cursor_client_secret_field=CLIENT
cursor_client_secret_field+=_SECRET
# Cursor writes two-space JSON without a final newline; the fixtures match, so
# a byte comparison proves the other entries pass through unchanged while
# context7 is updated and firecrawl is deleted.
cursor_other_entries=$(cat <<'EOF'
    "notebooks": {
      "command": "uvx",
      "args": [
        "notebooks-mcp",
        "--flag"
      ]
    },
    "datacloud_example": {
      "command": "example",
      "args": [
        "serve"
      ],
      "env": {
        "EXAMPLE_ENV": "preserved"
      }
    }
EOF
)
# Cursor runs Context7 as a local server through secret-exec, so every
# workspace has it without a per-workspace sign-in (dotfiles#573).
cursor_wrapped_entry=$(cat <<EOF
    "context7": {
      "command": "$fixture_home/.local/bin/secret-exec",
      "args": [
        "context7",
        "--",
        "npx",
        "-y",
        "@upstash/context7-mcp@3.2.4"
      ]
    }
EOF
)
print -rn -- "{
  \"mcpServers\": {
    \"context7\": {
      \"url\": \"https://mcp.context7.example.invalid/mcp\",
      \"headers\": {
        \"$context7_field\": \"context7-canary\"
      }
    },
    \"firecrawl\": {
      \"url\": \"https://mcp.firecrawl.example.invalid/v2/mcp\",
      \"env\": {
        \"$firecrawl_field\": \"firecrawl-env-canary\"
      },
      \"headers\": {
        \"X-Example-Key\": \"firecrawl-canary\"
      }
    },
$cursor_other_entries
  }
}" > "$test_dir/cursor-input.json"
print -rn -- "{
  \"mcpServers\": {
$cursor_wrapped_entry,
$cursor_other_entries
  }
}" > "$test_dir/cursor-expected.json"
"$cursor_modifier" < "$test_dir/cursor-input.json" > "$test_dir/cursor-output.json"
cmp -s "$test_dir/cursor-output.json" "$test_dir/cursor-expected.json" ||
  fail 'Cursor MCP config must replace context7, delete firecrawl, and keep every other byte'
! rg -n 'context7-canary|context7.example|firecrawl|FIRECRAWL_API_KEY' "$test_dir/cursor-output.json" >/dev/null ||
  fail 'Cursor output must retire Context7 credentials and remove Firecrawl completely'
! rg -n 'CONTEXT7_API_KEY|mcp.context7.com' "$test_dir/cursor-output.json" >/dev/null ||
  fail 'Cursor output must hold neither a Context7 key nor the remote address'
# Cursor's hosted Firecrawl entry (sign-in URL, no key, no headers) and a local
# secret-exec Firecrawl entry are both deleted while other entries stay unchanged.
for cursor_fc_entry in \
  '{"url": "https://mcp.firecrawl.dev/v2/mcp"}' \
  "{\"command\": \"$fixture_home/.local/bin/secret-exec\", \"args\": [\"firecrawl\", \"--\", \"npx\", \"-y\", \"firecrawl-mcp@3.22.3\"]}"; do
  jq --argjson entry "$cursor_fc_entry" '.mcpServers.firecrawl = $entry' \
    "$test_dir/cursor-expected.json" | "$cursor_modifier" > "$test_dir/cursor-fc-output.json"
  cmp -s "$test_dir/cursor-fc-output.json" "$test_dir/cursor-expected.json" ||
    fail "Cursor MCP config must delete firecrawl and keep every other entry byte-unchanged: $cursor_fc_entry"
done
"$cursor_modifier" < "$test_dir/cursor-output.json" | cmp -s - "$test_dir/cursor-output.json" ||
  fail 'the Cursor MCP modifier must be idempotent'

# A Context7 entry with other credential-carrying keys loses them and keeps
# unrelated metadata.
print -rn -- "{\"mcpServers\":{\"context7\":{\"type\":\"http\",\"command\":\"npx\",\"args\":[\"mcp-remote\"],\"env\":{\"A\":\"b\"},\"env_vars\":[\"A\"],\"auth\":{\"$cursor_client_id_field\":\"a\",\"$cursor_client_secret_field\":\"b\"},\"envFile\":\".env\",\"http_headers\":{\"$authorization_key\":\"c\"},\"bearer_token_env_var\":\"A\",\"timeout\":60000}}}" |
  "$cursor_modifier" | jq -e --arg command "$fixture_home/.local/bin/secret-exec" '
  .mcpServers == {context7: {command: $command, args: ["context7", "--", "npx", "-y", "@upstash/context7-mcp@3.2.4"], timeout: 60000}}
' > /dev/null || fail 'Cursor Context7 entry must lose every transport and credential key and keep other metadata'
# The remote OAuth entry that dotfiles#530 wrote becomes the wrapped entry.
print -rn -- '{"mcpServers":{"context7":{"url":"https://mcp.context7.com/mcp/oauth"}}}' |
  "$cursor_modifier" | jq -e --arg command "$fixture_home/.local/bin/secret-exec" '
  .mcpServers == {context7: {command: $command, args: ["context7", "--", "npx", "-y", "@upstash/context7-mcp@3.2.4"]}}
' > /dev/null || fail 'the remote Cursor Context7 entry must become the wrapped entry'

# Without an entry, a servers object, or a file, the wrapped entry appears.
print -rn -- '{"mcpServers":{"notebooks":{"command":"uvx"}},"unrelated":"preserved"}' |
  "$cursor_modifier" | jq -e --arg command "$fixture_home/.local/bin/secret-exec" '
  .unrelated == "preserved" and
  .mcpServers.notebooks == {command: "uvx"} and
  .mcpServers.context7 == {command: $command, args: ["context7", "--", "npx", "-y", "@upstash/context7-mcp@3.2.4"]}
' > /dev/null || fail 'Cursor config without a Context7 entry must gain the wrapped entry'
print -rn -- '{"unrelated":"preserved"}' | "$cursor_modifier" | jq -e '
  .unrelated == "preserved" and (.mcpServers | keys) == ["context7"]
' > /dev/null || fail 'Cursor config without an mcpServers object must gain the wrapped entry'
print -rn -- '{"mcpServers":null,"unrelated":"preserved"}' | "$cursor_modifier" | jq -e '
  .unrelated == "preserved" and (.mcpServers | keys) == ["context7"]
' > /dev/null || fail 'Cursor config with a null mcpServers must gain only the wrapped entry'
# A false mcpServers is the case that needs the `// {}` guard: jq creates a
# missing or null object on assignment, but cannot index into a boolean.
print -rn -- '{"mcpServers":false,"unrelated":"preserved"}' | "$cursor_modifier" | jq -e '
  .unrelated == "preserved" and (.mcpServers | keys) == ["context7"]
' > /dev/null || fail 'Cursor config with a false mcpServers must gain only the wrapped entry'
"$cursor_modifier" < /dev/null | jq -e '(.mcpServers | keys) == ["context7"]' > /dev/null ||
  fail 'an empty Cursor config must gain only the wrapped entry'

# A file that is not exactly one JSON document fails with no output.
expect_cursor_failure() {
  local output
  if output=$(print -rn -- "$2" | "$cursor_modifier" 2> /dev/null); then
    fail "$1"
  fi
  [[ -z $output ]] || fail "$1"
}
expect_cursor_failure 'a truncated Cursor config must fail the apply' '{"mcpServers": {'
expect_cursor_failure 'a Cursor config holding two JSON documents must fail the apply' '{} {}'
expect_cursor_failure 'a Cursor config with a non-object mcpServers must fail the apply' '{"mcpServers": []}'

# Antigravity's global MCP file holds servers the dotfiles do not own. The
# modifier adds only the Firecrawl and Context7 launchers (dotfiles#669). The
# first fixture is two-space JSON with no final newline, as the host's file was
# imported; the output gains the entries and the final newline that `agy mcp
# add` writes, so a byte comparison proves the other entries and settings pass
# through unchanged and in order.
antigravity_modifier=$test_dir/modify-antigravity-mcp
render_modifier home/dot_gemini/config/modify_private_mcp_config.json.tmpl "$antigravity_modifier"
antigravity_other_entries=$(cat <<'EOF'
    "toolkit": {
      "command": "/opt/example/toolkit-mcp",
      "args": [
        "serve",
        "--stdio"
      ]
    },
    "remote_example": {
      "authProviderType": "google_credentials",
      "headers": {
        "User-Agent": "example-agent/1.0"
      },
      "oauth": {
        "scopes": [
          "https://www.example.invalid/auth/scope"
        ]
      },
      "serverUrl": "https://mcp.example.invalid/mcp"
    },
    "notebooks": {
      "command": "uvx",
      "args": [
        "notebooks-mcp"
      ],
      "env": {
        "EXAMPLE_ENV": "preserved"
      }
    }
EOF
)
antigravity_firecrawl_entry=$(cat <<EOF
    "firecrawl": {
      "command": "$fixture_home/.local/bin/secret-exec",
      "args": [
        "firecrawl",
        "--",
        "npx",
        "-y",
        "firecrawl-mcp@3.22.3"
      ]
    }
EOF
)
antigravity_context7_entry=$(cat <<EOF
    "context7": {
      "command": "$fixture_home/.local/bin/secret-exec",
      "args": [
        "context7",
        "--",
        "npx",
        "-y",
        "@upstash/context7-mcp@3.2.4"
      ]
    }
EOF
)
antigravity_managed_entries='{
  firecrawl: {command: $command, args: ["firecrawl", "--", "npx", "-y", "firecrawl-mcp@3.22.3"]},
  context7: {command: $command, args: ["context7", "--", "npx", "-y", "@upstash/context7-mcp@3.2.4"]}
}'
print -rn -- "{
  \"mcpServers\": {
$antigravity_other_entries
  },
  \"unrelated\": \"preserved\"
}" > "$test_dir/antigravity-input.json"
print -r -- "{
  \"mcpServers\": {
$antigravity_other_entries,
$antigravity_firecrawl_entry,
$antigravity_context7_entry
  },
  \"unrelated\": \"preserved\"
}" > "$test_dir/antigravity-expected.json"
"$antigravity_modifier" < "$test_dir/antigravity-input.json" > "$test_dir/antigravity-output.json"
cmp -s "$test_dir/antigravity-output.json" "$test_dir/antigravity-expected.json" ||
  fail 'Antigravity MCP config must gain only the Firecrawl and Context7 entries and keep every other byte'
! rg -n "$context7_field|mcp.context7.com" "$test_dir/antigravity-output.json" >/dev/null ||
  fail 'Antigravity MCP output must hold neither a Context7 key name nor the remote address'
"$antigravity_modifier" < "$test_dir/antigravity-output.json" | cmp -s - "$test_dir/antigravity-output.json" ||
  fail 'the Antigravity MCP modifier must be idempotent'

# `agy mcp add` and `agy mcp disable` rewrite the file with sorted keys, a
# `disabled` flag and a final newline. Once such a file holds the managed
# entries, the modifier returns it byte for byte, the flags included.
print -r -- "{
  \"mcpServers\": {
    \"context7\": {
      \"args\": [
        \"context7\",
        \"--\",
        \"npx\",
        \"-y\",
        \"@upstash/context7-mcp@3.2.4\"
      ],
      \"command\": \"$fixture_home/.local/bin/secret-exec\",
      \"disabled\": true
    },
    \"demo\": {
      \"command\": \"/usr/bin/true\",
      \"disabled\": false
    },
    \"firecrawl\": {
      \"args\": [
        \"firecrawl\",
        \"--\",
        \"npx\",
        \"-y\",
        \"firecrawl-mcp@3.22.3\"
      ],
      \"command\": \"$fixture_home/.local/bin/secret-exec\",
      \"disabled\": true
    }
  }
}" > "$test_dir/antigravity-agy-written.json"
"$antigravity_modifier" < "$test_dir/antigravity-agy-written.json" |
  cmp -s - "$test_dir/antigravity-agy-written.json" ||
  fail 'the Antigravity MCP modifier must leave a file that agy wrote unchanged once it holds the managed entries'

# An existing Firecrawl entry loses every transport and credential key and
# keeps its other metadata. The managed entry carries no tool allowlist or
# disabled list.
print -rn -- "{\"mcpServers\":{\"firecrawl\":{\"type\":\"http\",\"command\":\"npx\",\"args\":[\"-y\",\"firecrawl-mcp\"],\"url\":\"https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp\",\"serverUrl\":\"https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp\",\"httpUrl\":\"https://mcp.firecrawl.dev/firecrawl-canary/v2/mcp\",\"env\":{\"$firecrawl_field\":\"environment-canary\"},\"envFile\":\".env\",\"env_vars\":[\"$firecrawl_field\"],\"headers\":{\"Authorization\":\"$authorization_header\"},\"http_headers\":{\"X-API-Key\":\"$http_header_canary\"},\"bearer_token_env_var\":\"$firecrawl_field\",\"auth\":{\"token\":\"auth-canary\"},\"oauth\":{\"clientSecret\":\"oauth-canary\"},\"authProviderType\":\"dynamic_discovery\",\"timeout\":60000}}}" |
  "$antigravity_modifier" > "$test_dir/antigravity-retired.json"
jq -e --arg command "$fixture_home/.local/bin/secret-exec" "
  .mcpServers == ($antigravity_managed_entries | .firecrawl.timeout = 60000)
" "$test_dir/antigravity-retired.json" > /dev/null ||
  fail 'Antigravity Firecrawl entry must lose every transport and credential key and keep other metadata'
! rg -n 'firecrawl-canary|environment-canary|header-canary|http-header-canary|auth-canary|oauth-canary|FIRECRAWL_API_KEY' \
  "$test_dir/antigravity-retired.json" >/dev/null ||
  fail 'Antigravity MCP output must not retain Firecrawl authentication data'

# A remote Context7 entry, in the form `agy mcp add --header` writes or with
# every other transport and credential key, becomes the launcher and keeps its
# other metadata. `agy` has no header helper, so the Codex route to Context7's
# remote server is not available here.
print -rn -- "{\"mcpServers\":{\"context7\":{\"disabled\":false,\"headers\":{\"$context7_field\":\"context7-canary\"},\"serverUrl\":\"https://mcp.context7.com/mcp\"}}}" |
  "$antigravity_modifier" | jq -e --arg command "$fixture_home/.local/bin/secret-exec" "
  .mcpServers == ($antigravity_managed_entries | .context7.disabled = false)
" > /dev/null || fail 'the remote Antigravity Context7 entry that agy mcp add writes must become the launcher'
print -rn -- "{\"mcpServers\":{\"context7\":{\"type\":\"http\",\"command\":\"npx\",\"args\":[\"-y\",\"@upstash/context7-mcp\"],\"url\":\"https://mcp.context7.com/mcp\",\"serverUrl\":\"https://mcp.context7.com/mcp\",\"httpUrl\":\"https://mcp.context7.com/mcp/oauth\",\"env\":{\"$context7_field\":\"environment-canary\"},\"envFile\":\".env\",\"env_vars\":[\"$context7_field\"],\"headers\":{\"Authorization\":\"$authorization_header\"},\"http_headers\":{\"X-API-Key\":\"$http_header_canary\"},\"bearer_token_env_var\":\"$context7_field\",\"auth\":{\"token\":\"auth-canary\"},\"oauth\":{\"clientSecret\":\"oauth-canary\"},\"authProviderType\":\"dynamic_discovery\",\"timeoutSeconds\":30}}}" |
  "$antigravity_modifier" > "$test_dir/antigravity-context7-retired.json"
jq -e --arg command "$fixture_home/.local/bin/secret-exec" "
  .mcpServers == ($antigravity_managed_entries | .context7.timeoutSeconds = 30)
" "$test_dir/antigravity-context7-retired.json" > /dev/null ||
  fail 'Antigravity Context7 entry must lose every transport and credential key and keep other metadata'
! rg -n "mcp.context7.com|environment-canary|header-canary|http-header-canary|auth-canary|oauth-canary|$context7_field" \
  "$test_dir/antigravity-context7-retired.json" >/dev/null ||
  fail 'Antigravity MCP output must not retain Context7 authentication data or the remote address'

# Without a servers object, or a file, only the managed entries appear.
for antigravity_input in '{"unrelated":"preserved"}' '{"mcpServers":null,"unrelated":"preserved"}' \
  '{"mcpServers":false,"unrelated":"preserved"}'; do
  print -rn -- "$antigravity_input" | "$antigravity_modifier" | jq -e '
    .unrelated == "preserved" and (.mcpServers | keys_unsorted) == ["firecrawl", "context7"]
  ' > /dev/null || fail "Antigravity MCP config must gain only the managed entries from: $antigravity_input"
done
"$antigravity_modifier" < /dev/null > "$test_dir/antigravity-empty.json"
jq -e --arg command "$fixture_home/.local/bin/secret-exec" "
  . == {mcpServers: $antigravity_managed_entries}
" "$test_dir/antigravity-empty.json" > /dev/null || fail 'an empty Antigravity MCP config must gain only the managed entries'
[[ $(tail -c 2 "$test_dir/antigravity-empty.json" | od -An -c | tr -d ' ') == '}\n' ]] ||
  fail 'Antigravity MCP output must end with one final newline, as agy writes the file'

# A file that is not exactly one JSON document, or whose servers are not an
# object, fails with no output.
expect_antigravity_failure() {
  local output
  if output=$(print -rn -- "$2" | "$antigravity_modifier" 2> /dev/null); then
    fail "$1"
  fi
  [[ -z $output ]] || fail "$1"
}
expect_antigravity_failure 'a truncated Antigravity MCP config must fail the apply' '{"mcpServers": {'
expect_antigravity_failure 'an Antigravity MCP config holding two JSON documents must fail the apply' '{} {}'
expect_antigravity_failure 'an Antigravity MCP config with a non-object mcpServers must fail the apply' '{"mcpServers": []}'
expect_antigravity_failure 'an Antigravity MCP config that is not an object must fail the apply' '[]'

# Through chezmoi itself, in a scratch home: a missing file is created with
# only the managed entries, and an existing world-readable file becomes private
# with its other entries intact.
antigravity_fixture=$test_dir/antigravity-apply
mkdir -p "$antigravity_fixture/source/dot_gemini/config" "$antigravity_fixture/home"
antigravity_fixture=${antigravity_fixture:A}
cp home/dot_gemini/config/modify_private_mcp_config.json.tmpl "$antigravity_fixture/source/dot_gemini/config/"
touch "$antigravity_fixture/config.toml"
antigravity_chezmoi=(env HOME="$antigravity_fixture/home" chezmoi --config "$antigravity_fixture/config.toml"
  -S "$antigravity_fixture/source" -D "$antigravity_fixture/home"
  --cache "$antigravity_fixture/cache" --persistent-state "$antigravity_fixture/state.boltdb")
antigravity_target=$antigravity_fixture/home/.gemini/config/mcp_config.json
"${antigravity_chezmoi[@]}" apply
jq -e --arg command "$antigravity_fixture/home/.local/bin/secret-exec" "
  . == {mcpServers: $antigravity_managed_entries}
" "$antigravity_target" > /dev/null || fail 'chezmoi must create a missing Antigravity MCP config with only the managed entries'
[[ $(stat -c %a "$antigravity_target" 2>/dev/null || stat -f %Lp "$antigravity_target") == 600 ]] ||
  fail 'chezmoi must create the Antigravity MCP config private'
cp "$test_dir/antigravity-input.json" "$antigravity_target"
chmod 644 "$antigravity_target"
"${antigravity_chezmoi[@]}" apply
sed "s|$fixture_home/|$antigravity_fixture/home/|" "$test_dir/antigravity-expected.json" > "$test_dir/antigravity-apply-expected.json"
cmp -s "$antigravity_target" "$test_dir/antigravity-apply-expected.json" ||
  fail 'chezmoi must add only the Firecrawl and Context7 entries to an existing Antigravity MCP config'
[[ $(stat -c %a "$antigravity_target" 2>/dev/null || stat -f %Lp "$antigravity_target") == 600 ]] ||
  fail 'chezmoi must make an existing Antigravity MCP config private'
"${antigravity_chezmoi[@]}" verify ||
  fail 'a second chezmoi apply must leave the Antigravity MCP config unchanged'

opencode_hook=$test_dir/update-opencode-context7
render_modifier home/run_after_update-opencode-context7.sh.tmpl "$opencode_hook"
mkdir -p -- "$fixture_home/.config/opencode"
# OpenCode signs in to Context7's remote server with OAuth (dotfiles#522): the
# entry keeps only its metadata, the remote type, and the OAuth address.
cat > "$fixture_home/.config/opencode/opencode.json" <<EOF
{
  "unrelated": "preserved",
  "mcp": {
    "notes": {"type": "local", "command": ["notes-mcp"]},
    "context7": {
      "type": "remote",
      "url": "https://mcp.context7.com/mcp",
      "headers": {"$context7_field": "literal-canary"},
      "environment": {"$context7_field": "opencode-environment-canary"},
      "env": {"$context7_field": "environment-canary"},
      "env_vars": ["$context7_field"],
      "http_headers": {"X-API-Key": "$http_header_canary"},
      "bearer_token_env_var": "CONTEXT7_API_KEY",
      "oauth": {"clientId": "client", "clientSecret": "oauth-secret-canary"},
      "timeout": 60000
    }
  }
}
EOF
"$opencode_hook"
jq -e '
  .unrelated == "preserved" and
  .mcp.notes == {type: "local", command: ["notes-mcp"]} and
  .mcp.context7 == {
    type: "remote",
    url: "https://mcp.context7.com/mcp/oauth",
    enabled: true,
    timeout: 60000
  }
' "$fixture_home/.config/opencode/opencode.json" > /dev/null || \
  fail 'OpenCode Context7 must use the remote OAuth entry while preserving metadata'
! rg -n 'literal-canary|environment-canary|http-header-canary|oauth-secret-canary|CONTEXT7_API_KEY|secret-exec|context7-mcp' \
  "$fixture_home/.config/opencode/opencode.json" >/dev/null || \
  fail 'OpenCode output must not retain Context7 authentication data or the local launcher'
[[ $(stat -c %a "$fixture_home/.config/opencode/opencode.json" 2>/dev/null ||
  stat -f %Lp "$fixture_home/.config/opencode/opencode.json") == 600 ]] ||
  fail 'the OpenCode Context7 hook must leave the configuration private'
cp "$fixture_home/.config/opencode/opencode.json" "$test_dir/opencode-once.json"
"$opencode_hook"
cmp -s "$fixture_home/.config/opencode/opencode.json" "$test_dir/opencode-once.json" ||
  fail 'the OpenCode Context7 hook must be idempotent'
jq '.mcp.context7.enabled = false' "$fixture_home/.config/opencode/opencode.json" > \
  "$test_dir/opencode-disabled.json"
mv "$test_dir/opencode-disabled.json" "$fixture_home/.config/opencode/opencode.json"
"$opencode_hook"
jq -e '.mcp.context7.enabled == false' "$fixture_home/.config/opencode/opencode.json" > /dev/null || \
  fail 'OpenCode Context7 migration must preserve an explicit disabled state'
# The earlier local launcher, an entry that turns the sign-in off, and a file
# with no entry all end with the remote entry.
for opencode_input in \
  "{\"mcp\":{\"context7\":{\"type\":\"local\",\"command\":[\"$fixture_home/.local/bin/secret-exec\",\"context7\",\"--\",\"npx\",\"-y\",\"@upstash/context7-mcp@3.2.4\"],\"enabled\":true}}}" \
  '{"mcp":{"context7":{"type":"remote","url":"https://mcp.context7.com/mcp/oauth","oauth":false}}}' \
  '{"unrelated":"preserved"}'; do
  print -r -- "$opencode_input" > "$fixture_home/.config/opencode/opencode.json"
  "$opencode_hook"
  jq -e '.mcp.context7 == {type: "remote", url: "https://mcp.context7.com/mcp/oauth", enabled: true}' \
    "$fixture_home/.config/opencode/opencode.json" > /dev/null ||
    fail "the OpenCode Context7 hook must write the remote entry from: $opencode_input"
done

aws_modifier=$test_dir/modify-aws-config
render_modifier home/private_dot_aws/modify_private_config.tmpl "$aws_modifier"
cat > "$test_dir/aws-input" <<EOF
[default]
region = us-east-1
login_session = personal
credential_process = old-helper
$aws_access_setting = access-key-canary
$aws_secret_setting = secret-key-canary
$aws_session_setting = session-canary
credential_source = Environment
source_profile = legacy-source
role_arn = arn:aws:iam::123456789012:role/legacy
web_identity_token_file = /tmp/legacy-token
sso_session = legacy-sso
sso_account_id = 123456789012

[profile unrelated]
region = us-west-2
role_arn = arn:aws:iam::123456789012:role/preserved
EOF
"$aws_modifier" < "$test_dir/aws-input" > "$test_dir/aws-output"
rg -Fx "credential_process = $fixture_home/.local/bin/secret-exec aws-credential-process aws" \
  "$test_dir/aws-output" >/dev/null || fail 'AWS must resolve credentials through secret-exec'
! rg -F 'old-helper' "$test_dir/aws-output" >/dev/null || \
  fail 'AWS output must not retain the legacy credential-process helper'
! sed -n '/^\[default\]$/,/^\[/p' "$test_dir/aws-output" | \
  rg -e 'login_session|aws_(access_key_id|secret_access_key|session_token)|credential_source|source_profile|role_arn|web_identity_token_file|sso_' >/dev/null || \
  fail 'the default AWS profile must not retain higher-precedence or partial credentials'
rg -Fx '[profile unrelated]' "$test_dir/aws-output" >/dev/null || fail 'unrelated AWS profiles must be preserved'
rg -Fx 'role_arn = arn:aws:iam::123456789012:role/preserved' "$test_dir/aws-output" >/dev/null || \
  fail 'unrelated AWS authentication settings must be preserved'

proton_environment=home/dot_config/environment.d/98-proton-pass.conf
[[ $(<"$proton_environment") == \
  $'# Keep Proton Pass sessions available across Linux launch contexts and reboots.\nPROTON_PASS_LINUX_KEYRING=dbus' ]] || \
  fail 'Proton Pass must use the persistent Linux Secret Service provider'

[[ ! -e home/dot_config/private_secret-exec/profiles ]] || \
  fail 'plaintext profile sources must not remain in the repository'
[[ ! -e home/dot_config/private_secret-exec/commands.env ]] || \
  fail 'the plaintext command-map source must not remain in the repository'
[[ ! -e home/dot_config/secret-exec ]] || \
  fail 'the legacy secret-exec source root must not remain in the repository'

profile_templates=(home/dot_config/private_secret-exec/private_profiles/private_*.env.tmpl(N))
(( ${#profile_templates} > 0 )) || fail 'encrypted profile templates are required'
rendered_profiles=$test_dir/rendered-profiles
mkdir -m 700 -- "$rendered_profiles"
for profile_template in "${profile_templates[@]}"; do
  profile_name=${${profile_template:t}#private_}
  profile_name=${profile_name%.env.tmpl}
  [[ $profile_name == github ]] && continue
  rendered_profile=$rendered_profiles/$profile_name.env
  chezmoi -S home execute-template \
    --override-data-file tests/fixtures/secret-exec-public.toml \
    < "$profile_template" > "$rendered_profile"
  chmod 600 "$rendered_profile"
  [[ -s $rendered_profile ]] || fail "$profile_name fixture profile must not be empty"
  while IFS= read -r profile_line || [[ -n $profile_line ]]; do
    [[ -z $profile_line || $profile_line == \#* ||
      $profile_line == \![A-Za-z_][A-Za-z0-9_]# ||
      $profile_line == [A-Za-z_][A-Za-z0-9_]#=(pass://[^[:space:]]#|secret-service://) ]] || \
      fail "$profile_name fixture profile contains an invalid mapping"
  done < "$rendered_profile"
done

# Each enrolled OpenAI experiment profile carries its own ID-form locator.
profile_fixture=$test_dir/account-profile
peer_profiles=$profile_fixture/source/dot_config/private_secret-exec/private_profiles
mkdir -p "$profile_fixture/source/.chezmoiexternals" "$profile_fixture/dest" "$peer_profiles"
print -rn -- 'OTHER_KEY=secret-service://' > "$peer_profiles/private_other.env"
cp home/.chezmoiexternals/openai-experiments.toml.tmpl "$profile_fixture/source/.chezmoiexternals/"
sed -E 's/^(\[{1,2})secretExec/\1data.secretExec/' tests/fixtures/secret-exec-public.toml > "$profile_fixture/config.toml"
openai_fixture_config=$profile_fixture/config.toml.orig
cp "$profile_fixture/config.toml" "$openai_fixture_config"
profile_chezmoi=(chezmoi --config "$profile_fixture/config.toml" -S "$profile_fixture/source"
  -D "$profile_fixture/dest" --cache "$profile_fixture/cache" --persistent-state "$profile_fixture/state.boltdb")
"${profile_chezmoi[@]}" apply
python3 -I -S - "$profile_fixture/dest" <<'PYEOF'
import stat
import sys
from pathlib import Path

profiles = Path(sys.argv[1]) / ".config/secret-exec/profiles"
expected = {
    "openai-experiments.fixture-at-example.org.env": b"OPENAI_API_KEY=pass://fixture-vault/item-j/password",
    "openai-experiments.2.env": b"OPENAI_API_KEY=pass://1/2/password",
    "openai-experiments.3.env": b"OPENAI_API_KEY=pass://1/3/password",
}
assert {p.name for p in profiles.iterdir()} == expected.keys() | {"other.env"}
assert stat.S_IMODE(profiles.stat().st_mode) == 0o700
for name, binding in expected.items():
    target = profiles / name
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert target.read_bytes() == binding
assert (profiles / "other.env").read_text() == "OTHER_KEY=secret-service://"
PYEOF
assert_invalid_openai_fixture() {
  local description=$1 expected=$2 replacement=$3
  sed "$replacement" "$openai_fixture_config" > "$profile_fixture/config.toml"
  if "${profile_chezmoi[@]}" managed > "$profile_fixture/invalid.out" 2> "$profile_fixture/invalid.err"; then
    fail "$description must fail the render"
  fi
  [[ ! -s $profile_fixture/invalid.out ]] || fail "$description must not list partial targets"
  grep -Fq "$expected" "$profile_fixture/invalid.err" ||
    fail "$description must fail with: $expected"
}
assert_invalid_openai_fixture 'two entries naming the same profile' \
  'duplicate OpenAI profile name' \
  's|"openai-experiments.3"|"openai-experiments.2"|'
assert_invalid_openai_fixture 'an invalid binding between valid entries' \
  'invalid OpenAI vault locator' \
  's|pass://1/2/password|pass://1/2/username|'
assert_invalid_openai_fixture 'an invalid profile name between valid entries' \
  'invalid account-qualified OpenAI profile name' \
  's|"openai-experiments.2"|"openai-experiments.bad/path"|'
assert_invalid_openai_fixture 'a profile name with a path separator' \
  'invalid account-qualified OpenAI profile name' \
  's|openai-experiments.fixture-at-example.org|openai-experiments.bad/path|'
assert_invalid_openai_fixture 'a profile name without an account' \
  'invalid account-qualified OpenAI profile name' \
  's/"openai-experiments.fixture-at-example.org"/"openai-experiments"/'
assert_invalid_openai_fixture 'a raw value in place of a vault locator' \
  'invalid OpenAI vault locator' \
  's|"OPENAI_API_KEY=pass://fixture-vault/item-j/password"|"OPENAI_API_KEY=not-a-real-key-placeholder"|'
# A catalog that still holds the old single-table shape fails rather than
# rendering one profile, so a stale catalog cannot pass for a one-entry list.
python3 -I -S - "$openai_fixture_config" "$profile_fixture/config.toml" <<'PYEOF'
import sys
from pathlib import Path

header = "[[data.secretExec.openaiExperiments]]\n"
source = Path(sys.argv[1]).read_text()
later_entries = "".join(
    f'{header}name = "openai-experiments.{n}"\n'
    f'binding = "OPENAI_API_KEY=pass://1/{n}/password"\n\n'
    for n in (2, 3)
)
assert source.count(later_entries) == 1
source = source.replace(later_entries, "")
assert source.count(header) == 1
Path(sys.argv[2]).write_text(source.replace(header, "[data.secretExec.openaiExperiments]\n"))
PYEOF
grep -Fxq '[data.secretExec.openaiExperiments]' "$profile_fixture/config.toml" ||
  fail 'the single-table fixture must hold the old OpenAI table header'
if "${profile_chezmoi[@]}" managed > "$profile_fixture/invalid.out" 2> "$profile_fixture/invalid.err"; then
  fail 'a single OpenAI table must fail the render'
fi
[[ ! -s $profile_fixture/invalid.out ]] || fail 'a single OpenAI table must not list partial targets'
grep -Fq 'OpenAI experiment profiles must be a list' "$profile_fixture/invalid.err" ||
  fail 'a single OpenAI table must fail with the list error'

# Without the public fixture, only an empty regular marker enrolls a
# destination. This source holds no catalog, so an enrolled apply fails on
# the missing include: that failure shows the marker was honored. A FIFO has
# size zero, so only the type check rejects it; it is created, never opened.
sed '/^publicFixture = true$/d' "$openai_fixture_config" > "$profile_fixture/config.toml"
for marker_case in absent directory non-empty symlink fifo empty; do
  marker_dest=$profile_fixture/marker-$marker_case
  marker=$marker_dest/.config/secret-exec/enroll-openai-experiments
  mkdir -p "${marker:h}"
  case $marker_case in
    directory) mkdir "$marker" ;;
    non-empty) print -r -- enrolled > "$marker" ;;
    symlink) : > "$marker_dest/empty"; ln -s ../../empty "$marker" ;;
    fifo) mkfifo "$marker" ;;
    empty) : > "$marker" ;;
  esac
  marker_chezmoi=(chezmoi --config "$profile_fixture/config.toml" -S "$profile_fixture/source"
    -D "$marker_dest" --cache "$marker_dest.cache" --persistent-state "$marker_dest.boltdb")
  if [[ $marker_case == empty ]]; then
    if "${marker_chezmoi[@]}" apply > /dev/null 2> "$marker_dest.err"; then
      fail 'an empty regular enrollment marker must read the private catalog'
    fi
    grep -Fq 'include ".private-secret-exec.toml.age"' "$marker_dest.err" ||
      fail 'an empty regular enrollment marker must fail only on the missing catalog'
  else
    "${marker_chezmoi[@]}" apply ||
      fail "a $marker_case enrollment marker must leave the destination unenrolled"
    [[ -z $(print -l "$marker_dest"/.config/secret-exec/profiles/openai-experiments*(N)) ]] ||
      fail "a $marker_case enrollment marker must not create an OpenAI profile"
  fi
  [[ $marker_case != fifo ]] || rm -- "$marker"
done
cp "$openai_fixture_config" "$profile_fixture/config.toml"

# Each enrolled Anthropic experiment profile carries its own ID-form locator.
anthropic_fixture=$test_dir/anthropic-profile
anthropic_peers=$anthropic_fixture/source/dot_config/private_secret-exec/private_profiles
mkdir -p "$anthropic_fixture/source/.chezmoiexternals" "$anthropic_fixture/dest" "$anthropic_peers"
print -rn -- 'OTHER_KEY=secret-service://' > "$anthropic_peers/private_other.env"
cp home/.chezmoiexternals/anthropic-experiments.toml.tmpl "$anthropic_fixture/source/.chezmoiexternals/"
sed -E 's/^(\[{1,2})secretExec/\1data.secretExec/' tests/fixtures/secret-exec-public.toml > "$anthropic_fixture/config.toml"
anthropic_fixture_config=$anthropic_fixture/config.toml.orig
cp "$anthropic_fixture/config.toml" "$anthropic_fixture_config"
anthropic_chezmoi=(chezmoi --config "$anthropic_fixture/config.toml" -S "$anthropic_fixture/source"
  -D "$anthropic_fixture/dest" --cache "$anthropic_fixture/cache" --persistent-state "$anthropic_fixture/state.boltdb")
"${anthropic_chezmoi[@]}" apply
python3 -I -S - "$anthropic_fixture/dest" <<'PYEOF'
import stat
import sys
from pathlib import Path

profiles = Path(sys.argv[1]) / ".config/secret-exec/profiles"
expected = {
    "anthropic-experiments.fixture-at-example.org.env": b"ANTHROPIC_API_KEY=pass://fixture-vault/item-k/password",
    "anthropic-experiments.2.env": b"ANTHROPIC_API_KEY=pass://1/2/password",
    "anthropic-experiments.3.env": b"ANTHROPIC_API_KEY=pass://1/3/password",
}
assert {p.name for p in profiles.iterdir()} == expected.keys() | {"other.env"}
assert stat.S_IMODE(profiles.stat().st_mode) == 0o700
for name, binding in expected.items():
    target = profiles / name
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert target.read_bytes() == binding
assert (profiles / "other.env").read_text() == "OTHER_KEY=secret-service://"
PYEOF
assert_invalid_anthropic_fixture() {
  local description=$1 expected=$2 replacement=$3
  sed "$replacement" "$anthropic_fixture_config" > "$anthropic_fixture/config.toml"
  if "${anthropic_chezmoi[@]}" managed > "$anthropic_fixture/invalid.out" 2> "$anthropic_fixture/invalid.err"; then
    fail "$description must fail the render"
  fi
  [[ ! -s $anthropic_fixture/invalid.out ]] || fail "$description must not list partial targets"
  grep -Fq "$expected" "$anthropic_fixture/invalid.err" ||
    fail "$description must fail with: $expected"
}
assert_invalid_anthropic_fixture 'two entries naming the same profile' \
  'duplicate Anthropic profile name' \
  's|"anthropic-experiments.3"|"anthropic-experiments.2"|'
assert_invalid_anthropic_fixture 'an invalid binding between valid entries' \
  'invalid Anthropic vault locator' \
  's|pass://1/2/password|pass://1/2/username|'
assert_invalid_anthropic_fixture 'a profile name with a path separator' \
  'invalid account-qualified Anthropic profile name' \
  's|anthropic-experiments.fixture-at-example.org|anthropic-experiments.bad/path|'
assert_invalid_anthropic_fixture 'a profile name without an account' \
  'invalid account-qualified Anthropic profile name' \
  's/"anthropic-experiments.fixture-at-example.org"/"anthropic-experiments"/'
assert_invalid_anthropic_fixture 'a raw value in place of a vault locator' \
  'invalid Anthropic vault locator' \
  's|"ANTHROPIC_API_KEY=pass://fixture-vault/item-k/password"|"ANTHROPIC_API_KEY=not-a-real-key-placeholder"|'
assert_invalid_anthropic_fixture 'a locator named for another credential' \
  'invalid Anthropic vault locator' \
  's|"ANTHROPIC_API_KEY=pass://fixture-vault/item-k/password"|"OPENAI_API_KEY=pass://fixture-vault/item-k/password"|'
assert_invalid_anthropic_fixture 'a name-form locator whose item title holds a slash' \
  'invalid Anthropic vault locator' \
  's|pass://fixture-vault/item-k/password|pass://fixture-vault/title/with-slash/password|'
# Each guard is anchored. Without the anchors, a name or binding could carry a
# path prefix, or a second line that injects another mapping into the profile.
assert_invalid_anthropic_fixture 'a profile name with a parent-directory prefix' \
  'invalid account-qualified Anthropic profile name' \
  's|"anthropic-experiments.fixture-at-example.org"|"../../x/anthropic-experiments.fixture-at-example.org"|'
assert_invalid_anthropic_fixture 'a profile name with a path prefix' \
  'invalid account-qualified Anthropic profile name' \
  's|"anthropic-experiments.fixture-at-example.org"|"x/anthropic-experiments.fixture-at-example.org"|'
assert_invalid_anthropic_fixture 'a profile name with a trailing line' \
  'invalid account-qualified Anthropic profile name' \
  's|"anthropic-experiments.fixture-at-example.org"|"anthropic-experiments.fixture-at-example.org\\nx"|'
assert_invalid_anthropic_fixture 'a binding with a second mapping line after it' \
  'invalid Anthropic vault locator' \
  's|"ANTHROPIC_API_KEY=pass://fixture-vault/item-k/password"|"ANTHROPIC_API_KEY=pass://fixture-vault/item-k/password\\nOTHER_KEY=pass://x/y/z"|'
assert_invalid_anthropic_fixture 'a binding with a mapping line before it' \
  'invalid Anthropic vault locator' \
  's|"ANTHROPIC_API_KEY=pass://fixture-vault/item-k/password"|"OTHER_KEY=pass://x/y/z\\nANTHROPIC_API_KEY=pass://fixture-vault/item-k/password"|'
assert_invalid_anthropic_fixture 'a share segment that contains a space' \
  'invalid Anthropic vault locator' \
  's|pass://fixture-vault/item-k/password|pass://fixture vault/item-k/password|'
assert_invalid_anthropic_fixture 'an item segment that contains a space' \
  'invalid Anthropic vault locator' \
  's|pass://fixture-vault/item-k/password|pass://fixture-vault/item k/password|'
# The ID form carries URL-safe base64, including padding and a leading dash.
sed 's|pass://fixture-vault/item-k/password|pass://-Aa0_zZ9-==/-Bb1_yY8-==/password|' \
  "$anthropic_fixture_config" > "$anthropic_fixture/config.toml"
"${anthropic_chezmoi[@]}" apply ||
  fail 'a share-ID and item-ID locator must be accepted'
[[ $(<"$anthropic_fixture/dest/.config/secret-exec/profiles/anthropic-experiments.fixture-at-example.org.env") == \
  'ANTHROPIC_API_KEY=pass://-Aa0_zZ9-==/-Bb1_yY8-==/password' ]] ||
  fail 'the ID-form locator must reach the profile file unchanged'

# Only an empty regular marker enrolls a destination, as for the OpenAI profile.
# This source holds no catalog, so an enrolled apply fails on the missing include.
sed '/^publicFixture = true$/d' "$anthropic_fixture_config" > "$anthropic_fixture/config.toml"
for marker_case in absent directory non-empty symlink fifo empty; do
  marker_dest=$anthropic_fixture/marker-$marker_case
  marker=$marker_dest/.config/secret-exec/enroll-anthropic-experiments
  mkdir -p "${marker:h}"
  case $marker_case in
    directory) mkdir "$marker" ;;
    non-empty) print -r -- enrolled > "$marker" ;;
    symlink) : > "$marker_dest/empty"; ln -s ../../empty "$marker" ;;
    fifo) mkfifo "$marker" ;;
    empty) : > "$marker" ;;
  esac
  marker_chezmoi=(chezmoi --config "$anthropic_fixture/config.toml" -S "$anthropic_fixture/source"
    -D "$marker_dest" --cache "$marker_dest.cache" --persistent-state "$marker_dest.boltdb")
  if [[ $marker_case == empty ]]; then
    if "${marker_chezmoi[@]}" apply > /dev/null 2> "$marker_dest.err"; then
      fail 'an empty regular Anthropic enrollment marker must read the private catalog'
    fi
    grep -Fq 'include ".private-secret-exec.toml.age"' "$marker_dest.err" ||
      fail 'an empty regular Anthropic enrollment marker must fail only on the missing catalog'
  else
    "${marker_chezmoi[@]}" apply ||
      fail "a $marker_case Anthropic enrollment marker must leave the destination unenrolled"
    [[ -z $(print -l "$marker_dest"/.config/secret-exec/profiles/anthropic-experiments*(N)) ]] ||
      fail "a $marker_case Anthropic enrollment marker must not create the Anthropic profile"
  fi
  [[ $marker_case != fifo ]] || rm -- "$marker"
done

render_github_profile() {
  local host=$1
  local target=$2
  local override_data
  override_data=$(printf '{"chezmoi":{"hostname":"%s"}}' "$host")
  chezmoi -S home execute-template \
    --override-data "$override_data" \
    --override-data-file tests/fixtures/secret-exec-public.toml \
    < home/dot_config/private_secret-exec/private_profiles/private_github.env.tmpl > "$target"
}

github_personal_profile=$test_dir/github-personal.env
render_github_profile test-host "$github_personal_profile"
grep -Fx '# secret-exec-github-profile=github-fixture-personal' "$github_personal_profile" >/dev/null || \
  fail 'the fixture host must select the personal GitHub profile'
grep -Fx '# secret-exec-github-login=fixture-personal' "$github_personal_profile" >/dev/null || \
  fail 'the fixture host must carry the personal GitHub identity marker'
grep -Fx 'GITHUB_PERSONAL_ACCESS_TOKEN=pass://fixture-vault/item-d/password' "$github_personal_profile" >/dev/null || \
  fail 'the fixture host must render the personal GitHub locator'

github_secondary_profile=$test_dir/github-secondary.env
render_github_profile second-host "$github_secondary_profile"
grep -Fx '# secret-exec-github-profile=github-fixture-secondary' "$github_secondary_profile" >/dev/null || \
  fail 'the second fixture host must select the secondary GitHub profile'
grep -Fx '# secret-exec-github-login=fixture-secondary' "$github_secondary_profile" >/dev/null || \
  fail 'the second fixture host must carry the secondary GitHub identity marker'
grep -Fx 'GITHUB_PERSONAL_ACCESS_TOKEN=pass://fixture-vault/item-f/password' "$github_secondary_profile" >/dev/null || \
  fail 'the second fixture host must render its distinct GitHub locator'

if render_github_profile unknown-fixture "$test_dir/github-unknown.env" 2> "$test_dir/github-unknown.err"; then
  fail 'an unbound host must not render a GitHub profile'
fi
grep -F 'no GitHub credential binding for host' "$test_dir/github-unknown.err" >/dev/null || \
  fail 'an unbound host must report a value-free profile-selection failure'
for confidential_value in github-fixture-personal github-fixture-secondary \
  fixture-personal fixture-secondary fixture-vault 'pass://'; do
  if grep -F -- "$confidential_value" "$test_dir/github-unknown.env" \
    "$test_dir/github-unknown.err" >/dev/null; then
    fail 'an unbound host must not disclose profile, identity, or locator data'
  fi
done

if render_github_profile missing-profile-host "$test_dir/github-missing.env" \
  2> "$test_dir/github-missing.err"; then
  fail 'a binding that names a missing profile must not render a GitHub profile'
fi
grep -F 'names a missing profile' "$test_dir/github-missing.err" >/dev/null || \
  fail 'a binding that names a missing profile must report a value-free failure'
if grep -F -e github-fixture-missing -e fixture-vault -e 'pass://' \
  "$test_dir/github-missing.env" "$test_dir/github-missing.err" >/dev/null; then
  fail 'a binding that names a missing profile must not disclose profile or locator data'
fi

commands_template=home/dot_config/private_secret-exec/private_commands.env.tmpl
rendered_commands=$test_dir/rendered-commands.env
chezmoi -S home execute-template \
  --override-data-file tests/fixtures/secret-exec-public.toml \
  < "$commands_template" > "$rendered_commands"
command_mapping_line_valid() {
  [[ -z $1 || $1 == \#* ||
    $1 == [A-Za-z0-9][A-Za-z0-9_.+-]#=[A-Za-z0-9][A-Za-z0-9_.-]#(|[?]) ]]
}
for command_line in tool=profile 'tool=profile?' 'tool.x+y=pro_file-1.2?'; do
  command_mapping_line_valid "$command_line" ||
    fail "the command-map syntax must accept $command_line"
done
for command_line in 'tool=profile??' 'tool=?' 'tool=?profile' 'tool=pro?file' \
  'tool?=profile' 'tool=profile ?' 'tool=' '=profile'; do
  ! command_mapping_line_valid "$command_line" ||
    fail "the command-map syntax must reject $command_line"
done
grep -Fqx 'tool-b=aws?' "$rendered_commands" ||
  fail 'the fixture command map must exercise a best-effort mapping'
while IFS= read -r command_line || [[ -n $command_line ]]; do
  command_mapping_line_valid "$command_line" || \
    fail 'the fixture command map contains an invalid mapping'
done < "$rendered_commands"

! rg -n '(^|[^[:alnum:]_])(pass|secret-service)://' \
  home/dot_config/private_secret-exec --glob '!*.age' >/dev/null || \
  fail 'public secret-exec sources must not expose backend locators'

# Only Antigravity's MCP modifier may start firecrawl-mcp under tracked home/
# files (required for headless Antigravity agents, dotfiles#669 / #674). The
# agent-equipment catalog's retirements and lock's retirements and source
# manifest history may still name the package, while any live launcher or other
# tracked reference under home/ must fail.
firecrawl_mcp_guard=$test_dir/check-no-live-firecrawl-mcp.py
cat > "$firecrawl_mcp_guard" <<'PYEOF'
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ANTIGRAVITY_MODIFIER = "home/dot_gemini/config/modify_private_mcp_config.json.tmpl"
CATALOG_PATH = "home/dot_config/agent-equipment/catalog-v1.json"
LOCK_PATH = "home/dot_config/agent-equipment/lock-v1.json"
FIRECRAWL_MCP_STR = re.compile(r"firecrawl-mcp", re.IGNORECASE)
FIRECRAWL_MCP_BYTES = re.compile(rb"firecrawl-mcp", re.IGNORECASE)


def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def contains_firecrawl_mcp(value: object) -> bool:
    if isinstance(value, str):
        return FIRECRAWL_MCP_STR.search(value) is not None
    if isinstance(value, dict):
        return any(
            contains_firecrawl_mcp(k) or contains_firecrawl_mcp(v)
            for k, v in value.items()
        )
    if isinstance(value, list):
        return any(contains_firecrawl_mcp(item) for item in value)
    return False


def check_equipment_json(
    rel_path: str, path: Path, *, allow_history: bool
) -> list[str]:
    violations: list[str] = []
    try:
        doc = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=reject_duplicate_keys,
        )
    except Exception as exc:
        return [f"{rel_path}: failed to parse JSON: {exc}"]
    if not isinstance(doc, dict):
        return [f"{rel_path}: top-level JSON value must be an object"]
    for key, value in doc.items():
        if key == "retirements":
            if not isinstance(value, list):
                violations.append(f"{rel_path}: retirements must be a list")
                continue
            for index, entry in enumerate(value):
                if contains_firecrawl_mcp(entry):
                    if (
                        not isinstance(entry, dict)
                        or entry.get("desired_state") != "absent"
                    ):
                        violations.append(
                            f"{rel_path}: retirements[{index}] names firecrawl-mcp "
                            "without desired_state='absent'"
                        )
        elif allow_history and key == "source_manifest_history":
            if not isinstance(value, list):
                violations.append(
                    f"{rel_path}: source_manifest_history must be a list"
                )
                continue
            for index, entry in enumerate(value):
                if contains_firecrawl_mcp(entry):
                    if (
                        not isinstance(entry, dict)
                        or entry.get("schema_version") != "source-manifest/v1"
                    ):
                        violations.append(
                            f"{rel_path}: source_manifest_history[{index}] must be "
                            "a source-manifest/v1 object"
                        )
        elif contains_firecrawl_mcp(key) or contains_firecrawl_mcp(value):
            violations.append(
                f"{rel_path}: live section {key!r} references firecrawl-mcp"
            )
    return violations


def main() -> int:
    require_managed_files = False
    args = sys.argv[1:]
    if args and args[0] == "--require-managed-files":
        require_managed_files = True
        args = args[1:]
    if len(args) != 1:
        sys.stderr.write("usage: check [--require-managed-files] <repo-root>\n")
        return 2
    repo_root = Path(args[0])
    env = os.environ | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    listed = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "-z", "--", "home"],
        env=env,
        capture_output=True,
        check=False,
    )
    if listed.returncode != 0:
        sys.stderr.write(
            f"git ls-files failed: {listed.stderr.decode('utf-8', 'replace').strip()}\n"
        )
        return 1
    tracked = [
        raw.decode("utf-8", "surrogateescape")
        for raw in listed.stdout.split(b"\0")
        if raw
    ]
    violations: list[str] = []
    if require_managed_files:
        for required in (ANTIGRAVITY_MODIFIER, CATALOG_PATH, LOCK_PATH):
            if required not in tracked:
                violations.append(f"expected tracked file missing: {required}")
    for rel_path in tracked:
        full_path = repo_root / rel_path
        if rel_path == ANTIGRAVITY_MODIFIER:
            if full_path.is_symlink() or not full_path.is_file():
                violations.append(f"{rel_path}: expected regular file")
            continue
        if rel_path == CATALOG_PATH:
            if full_path.is_symlink() or not full_path.is_file():
                violations.append(f"{rel_path}: expected regular file")
            else:
                violations.extend(
                    check_equipment_json(rel_path, full_path, allow_history=False)
                )
            continue
        if rel_path == LOCK_PATH:
            if full_path.is_symlink() or not full_path.is_file():
                violations.append(f"{rel_path}: expected regular file")
            else:
                violations.extend(
                    check_equipment_json(rel_path, full_path, allow_history=True)
                )
            continue
        if full_path.is_symlink():
            data = os.readlink(full_path).encode("utf-8", "surrogateescape")
        elif full_path.is_file():
            data = full_path.read_bytes()
        else:
            continue
        if FIRECRAWL_MCP_BYTES.search(data):
            violations.append(f"{rel_path}: references firecrawl-mcp")
    if violations:
        for violation in violations:
            sys.stderr.write(f"{violation}\n")
        return 1
    return 0


raise SystemExit(main())
PYEOF

python3 -I -S "$firecrawl_mcp_guard" --require-managed-files "$repo_root" ||
  fail 'no tracked file under home/ may start firecrawl-mcp except Antigravity MCP config'

# Self-test the guard on synthetic repositories so retirement/history records
# and the Antigravity modifier pass while live launchers elsewhere fail.
firecrawl_guard_fixture=$test_dir/firecrawl-mcp-guard-fixture
mkdir -p \
  "$firecrawl_guard_fixture/home/dot_gemini/config" \
  "$firecrawl_guard_fixture/home/dot_config/agent-equipment"
print -r -- '["firecrawl", "--", "npx", "-y", "firecrawl-mcp@3.22.3"]' \
  > "$firecrawl_guard_fixture/home/dot_gemini/config/modify_private_mcp_config.json.tmpl"
cat > "$firecrawl_guard_fixture/home/dot_config/agent-equipment/catalog-v1.json" <<'EOF'
{
  "distributions": [],
  "retirements": [
    {
      "desired_state": "absent",
      "route": {"provider": {"arguments": [{"literal": "firecrawl-mcp@3.22.3"}]}}
    }
  ]
}
EOF
cat > "$firecrawl_guard_fixture/home/dot_config/agent-equipment/lock-v1.json" <<'EOF'
{
  "distributions": [],
  "coverage": [],
  "retirements": [
    {
      "desired_state": "absent",
      "route": {"provider": {"arguments": [{"literal": "firecrawl-mcp@3.22.3"}]}}
    }
  ],
  "source_manifest_history": [
    {
      "schema_version": "source-manifest/v1",
      "source": {"package": "firecrawl-mcp"}
    }
  ]
}
EOF
env GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
  git -C "$firecrawl_guard_fixture" init --quiet
env GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
  git -C "$firecrawl_guard_fixture" add -- home
# An untracked file under home/ is outside the tracked-file scope.
print -r -- 'npx -y firecrawl-mcp@3.22.3' \
  > "$firecrawl_guard_fixture/home/untracked-launcher.sh"
python3 -I -S "$firecrawl_mcp_guard" --require-managed-files "$firecrawl_guard_fixture" ||
  fail 'the firecrawl-mcp guard must allow Antigravity and catalog/lock retirement and history records'
rm -- "$firecrawl_guard_fixture/home/untracked-launcher.sh"

assert_firecrawl_guard_rejects() {
  local description=$1 expected=$2 err_file=$test_dir/firecrawl-guard.err
  if python3 -I -S "$firecrawl_mcp_guard" --require-managed-files \
      "$firecrawl_guard_fixture" 2> "$err_file"; then
    fail "the firecrawl-mcp guard must reject $description"
  fi
  grep -Fq -- "$expected" "$err_file" ||
    fail "the firecrawl-mcp guard rejection for $description must mention: $expected"
}

cp "$firecrawl_guard_fixture/home/dot_config/agent-equipment/catalog-v1.json" \
  "$test_dir/guard-catalog.orig.json"
cp "$firecrawl_guard_fixture/home/dot_config/agent-equipment/lock-v1.json" \
  "$test_dir/guard-lock.orig.json"

# A live launcher in another tracked file under home/ must fail.
print -r -- '{"args": ["firecrawl", "--", "npx", "-y", "firecrawl-mcp@3.22.3"]}' \
  > "$firecrawl_guard_fixture/home/dot_config/other-mcp.json"
env GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
  git -C "$firecrawl_guard_fixture" add -- home/dot_config/other-mcp.json
assert_firecrawl_guard_rejects \
  'a live launcher in another tracked home/ file' \
  'home/dot_config/other-mcp.json'
env GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
  git -C "$firecrawl_guard_fixture" rm -q -f -- home/dot_config/other-mcp.json

# A live distribution in catalog-v1.json must fail.
print -r -- '{"distributions":[{"package":"firecrawl-mcp"}],"retirements":[]}' \
  > "$firecrawl_guard_fixture/home/dot_config/agent-equipment/catalog-v1.json"
assert_firecrawl_guard_rejects \
  'a live catalog distribution naming firecrawl-mcp' \
  "home/dot_config/agent-equipment/catalog-v1.json: live section 'distributions'"

# A non-absent retirement in catalog-v1.json must fail.
print -r -- '{"distributions":[],"retirements":[{"desired_state":"present","package":"firecrawl-mcp"}]}' \
  > "$firecrawl_guard_fixture/home/dot_config/agent-equipment/catalog-v1.json"
assert_firecrawl_guard_rejects \
  'a non-absent catalog retirement naming firecrawl-mcp' \
  'home/dot_config/agent-equipment/catalog-v1.json: retirements[0]'

# Duplicate JSON keys in catalog-v1.json must fail.
print -r -- '{"distributions":[{"package":"firecrawl-mcp"}],"distributions":[],"retirements":[]}' \
  > "$firecrawl_guard_fixture/home/dot_config/agent-equipment/catalog-v1.json"
assert_firecrawl_guard_rejects \
  'duplicate JSON keys in catalog-v1.json' \
  'duplicate JSON key: distributions'
cp "$test_dir/guard-catalog.orig.json" \
  "$firecrawl_guard_fixture/home/dot_config/agent-equipment/catalog-v1.json"

# A live distribution in lock-v1.json must fail.
print -r -- '{"distributions":[{"source":{"package":"firecrawl-mcp"}}],"coverage":[],"retirements":[],"source_manifest_history":[]}' \
  > "$firecrawl_guard_fixture/home/dot_config/agent-equipment/lock-v1.json"
assert_firecrawl_guard_rejects \
  'a live lock distribution naming firecrawl-mcp' \
  "home/dot_config/agent-equipment/lock-v1.json: live section 'distributions'"

# A live coverage entry in lock-v1.json must fail.
print -r -- '{"distributions":[],"coverage":[{"package":"firecrawl-mcp"}],"retirements":[],"source_manifest_history":[]}' \
  > "$firecrawl_guard_fixture/home/dot_config/agent-equipment/lock-v1.json"
assert_firecrawl_guard_rejects \
  'a live lock coverage entry naming firecrawl-mcp' \
  "home/dot_config/agent-equipment/lock-v1.json: live section 'coverage'"
cp "$test_dir/guard-lock.orig.json" \
  "$firecrawl_guard_fixture/home/dot_config/agent-equipment/lock-v1.json"

print -r -- 'secret injection binding checks passed'
