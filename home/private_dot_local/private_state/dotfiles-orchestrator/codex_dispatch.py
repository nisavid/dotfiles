#!/usr/bin/env python3
"""Start one visible Codex thread through `codex app-server` and keep it running until its turn ends.

Usage: codex_dispatch.py [PROFILE-OPTION] <cwd> <brief-file> <log-file> <model> <effort>

PROFILE-OPTION, opt-in, selects a Codex worker profile through codex-worker-profile:
  --worker-profile <name>                         an installed profile
  --worker-profile-file <file> <expected-sha256>  a reviewed candidate file

Both the model and the effort are required, and the script never lets a thread fall
back to the global Codex default (Ivan, 2026-10-16). Before it starts a thread, it
checks both against the live `model/list` catalog and fails closed on any mismatch.

Without a profile option, it runs `codex app-server` exactly as before. With one, it
passes the converter's launch preflight first, logs the converter's evidence, and
starts `codex <overlay> app-server`; any failure stops it before Codex starts.
See docs/agent-equipment/codex-worker-profile.md in the dotfiles repository.
"""
import json
import subprocess
import sys

arguments = sys.argv[1:]
profile_source = None
if arguments[:1] == ["--worker-profile"] and len(arguments) == 7:
    profile_source, arguments = ["--profile", arguments[1]], arguments[2:]
elif arguments[:1] == ["--worker-profile-file"] and len(arguments) == 8:
    profile_source = ["--profile-file", arguments[1], "--expected-sha256", arguments[2]]
    arguments = arguments[3:]
if len(arguments) != 5:
    sys.exit(__doc__)
cwd, brief_path, log_path, model, effort = arguments
brief = open(brief_path, encoding="utf-8").read()
log = open(log_path, "a", encoding="utf-8", buffering=1)
thread_config = {"model": model, "model_reasoning_effort": effort}
# The driver passes no -c overrides of its own and accepts none from its caller.
# Any it ever sends must also go to the converter as --caller-override, because
# a later plugins override in the same session layer would replace the profile's.
caller_overrides = []

overlay = []
if profile_source is not None:
    # The converter checks the profile, the runtime, this session's config, and
    # the main and project config layers. It never writes config.
    try:
        version = subprocess.run(["codex", "--version"], capture_output=True, text=True)
        if version.returncode != 0:
            log.write(f"REFUSED `codex --version` exited {version.returncode}\n")
            sys.exit(3)
        converter = subprocess.run(
            ["codex-worker-profile", *profile_source, "--format", "evidence-json", "--verify-cwd", cwd,
             "--codex-version", version.stdout.strip(), "--session-config", json.dumps(thread_config),
             *[part for override in caller_overrides for part in ("--caller-override", override)]],
            capture_output=True, text=True)
    except OSError as error:
        log.write(f"REFUSED worker profile: {type(error).__name__}: {error}\n")
        sys.exit(3)
    if converter.returncode != 0:
        log.write(f"REFUSED worker profile: {converter.stderr.strip()}\n")
        sys.exit(3)
    try:
        evidence = json.loads(converter.stdout)
        overlay = evidence["argv"]
    except (ValueError, KeyError, TypeError):
        overlay = None
    if not (isinstance(overlay, list) and len(overlay) == 2 and overlay[0] == "-c"
            and isinstance(overlay[1], str) and overlay[1].startswith("plugins=")):
        log.write("REFUSED worker profile: the converter returned an unexpected argv\n")
        sys.exit(3)
    log.write(f"PROFILE {json.dumps(evidence)}\n")

proc = subprocess.Popen(["codex", *overlay, *[part for override in caller_overrides for part in ("-c", override)],
                         "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        text=True, bufsize=1)
next_id = 0


def send(method, params=None, notify=False):
    global next_id
    message = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        message["params"] = params
    if not notify:
        next_id += 1
        message["id"] = next_id
    proc.stdin.write(json.dumps(message) + "\n")
    proc.stdin.flush()
    return None if notify else next_id


def wait_for(request_id):
    for line in proc.stdout:
        message = json.loads(line)
        if message.get("id") == request_id and ("result" in message or "error" in message):
            if "error" in message:
                log.write(f"ERROR {json.dumps(message['error'])}\n")
                sys.exit(2)
            return message["result"]
        log.write(f"pre {line[:300]}")
    sys.exit("app-server closed")


wait_for(send("initialize", {"clientInfo": {"name": "dotfiles-orchestrator", "version": "1"}}))
send("initialized", notify=True)
catalog = wait_for(send("model/list", {}))
entries = catalog.get("data") or catalog.get("models") or []
entry = next((m for m in entries if model in (m.get("model"), m.get("id"))), None)
if entry is None:
    log.write(f"REFUSED model {model!r} is not in the live catalog: "
              f"{[m.get('model') or m.get('id') for m in entries]}\n")
    sys.exit(3)
efforts = [e.get("reasoningEffort", e) if isinstance(e, dict) else e
           for e in entry.get("supportedReasoningEfforts") or []]
if effort not in efforts:
    log.write(f"REFUSED effort {effort!r} is not supported by {model}: {efforts}\n")
    sys.exit(3)
log.write(f"SELECTED model={model} effort={effort} (live catalog)\n")
thread = wait_for(send("thread/start", {"cwd": cwd, "approvalPolicy": "never", "model": model,
                                        "config": thread_config}))
thread_id = thread["thread"]["id"]
log.write(f"THREAD {thread_id} model={thread.get('model', '?')} "
          f"effort={thread.get('reasoningEffort', '?')}\n")
if thread.get("model") not in (None, model):
    log.write("REFUSED thread reports a different model; not starting a turn\n")
    sys.exit(3)
wait_for(send("turn/start", {"threadId": thread_id, "input": [{"type": "text", "text": brief}]}))
log.write("TURN started\n")
for line in proc.stdout:
    message = json.loads(line)
    method = message.get("method", "")
    params = message.get("params") or {}
    if "id" in message and method:
        # A server request (approval or input): approvalPolicy is never, so decline anything that arrives.
        log.write(f"server-request {method}\n")
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {"decision": "denied"}}) + "\n")
        proc.stdin.flush()
        continue
    if method == "turn/completed" and params.get("threadId") == thread_id:
        log.write(f"TURN completed {json.dumps(params)[:500]}\n")
        for item in (params.get("turn") or {}).get("items") or []:
            if item.get("type") == "agentMessage" and item.get("text"):
                log.write(f"FINAL MESSAGE\n{item['text']}\nEND FINAL MESSAGE\n")
        break
    if method in ("turn/completed", "item/completed", "error"):
        log.write(f"{method} {params.get('threadId', '')}\n")
proc.stdin.close()
proc.wait(timeout=60)
