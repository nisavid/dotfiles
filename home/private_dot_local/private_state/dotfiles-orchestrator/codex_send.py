#!/usr/bin/env python3
"""Send one message into an existing Codex thread through `codex app-server`, then wait for that turn to end.

Usage: codex_send.py <thread-id> <message-file> <log-file> <model> <effort>

The model and effort are explicit (Ivan, 2026-10-16). The script writes the final agent message
between FINAL MESSAGE and END FINAL MESSAGE in the log.
"""
import json
import subprocess
import sys

if len(sys.argv) != 6:
    sys.exit(__doc__)
thread_id, message_path, log_path, model, effort = sys.argv[1:6]
text = open(message_path, encoding="utf-8").read()
log = open(log_path, "a", encoding="utf-8", buffering=1)
proc = subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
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
    sys.exit("app-server closed")


wait_for(send("initialize", {"clientInfo": {"name": "dotfiles-orchestrator", "version": "1"}}))
send("initialized", notify=True)
resumed = wait_for(send("thread/resume", {"threadId": thread_id, "model": model,
                                          "config": {"model": model, "model_reasoning_effort": effort}}))
log.write(f"RESUMED {thread_id} model={resumed.get('model', '?')} effort={resumed.get('reasoningEffort', '?')}\n")
wait_for(send("turn/start", {"threadId": thread_id, "input": [{"type": "text", "text": text}]}))
log.write("TURN started\n")
last = ""
for line in proc.stdout:
    message = json.loads(line)
    method = message.get("method", "")
    params = message.get("params") or {}
    if "id" in message and method:
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {"decision": "decline"}}) + "\n")
        proc.stdin.flush()
        continue
    item = params.get("item") or {}
    if method == "item/completed" and item.get("type") == "agentMessage":
        last = item.get("text", "")
    if method == "turn/completed":
        log.write(f"FINAL MESSAGE\n{last}\nEND FINAL MESSAGE\n")
        break
proc.terminate()
