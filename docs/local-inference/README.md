# Local inference on the Hatchery

This is the host-wide record of the local-inference options on the Hatchery
(the Strix Halo host, GPU `gfx1151`), the go-to among them and why. It
answers [dotfiles#646](https://github.com/nisavid/dotfiles/issues/646) under
the map [dotfiles#642](https://github.com/nisavid/dotfiles/issues/642).

Reviewed 2026-12-13. The managed harness entries read the go-to from
[`home/.chezmoidata/local-inference.toml`](../../home/.chezmoidata/local-inference.toml);
change that file and this record together.

## The go-to

**Gufo serving Qwen4 35B-A3B (Unsloth UD-Q4_K_XL), with its DFlash2
drafter, at `http://127.0.0.1:8646/v1`, model id `Qwen4-35B-A3B`, with a
131,072-token context.** Tested on Gufo 0.42.0.

An agent that needs a local model uses the go-to. An installed runtime or a
running service is not a route. In particular, Ollama is not a route for
agents, although an Ollama service runs on the host; it stays in the backlog as
one more runtime to compare
([#685](https://github.com/nisavid/dotfiles/issues/685)). Ivan's global agent
rules say the same to the harnesses that receive them.

Why Gufo:

- It passed every smoke check below. Radiance passed the scanner checks too;
  HRX Loom did not.
- It constrains output to a JSON schema (`response_format` with
  `json_schema`), which the first consumer, a local transcript scanner, needs.
  HRX Loom ignores `response_format` and a forced `tool_choice`.
- It never writes request or reply text to its log at any log level; only the
  opt-in `--trace` flag records bodies. Radiance keeps prompt text out of its
  log only at level `info` or quieter.
- At the 32,768-token smoke setting it was the quicker of the two that
  passed on the long prompt: 30,425 tokens in 10.0 s against Radiance's
  13.0 s. Short-reply decode rates swung too much between first and later
  runs to rank the two. At the 131,072 tokens it now serves, Gufo took
  16.5 s for that prompt; Radiance was not run at 131,072, so the two are not
  compared there.
- It serves the Responses API, which Codex needs: Codex accepts only
  `wire_api = "responses"` for a custom provider. Real Codex turns ran
  against it (check 6).
- It is a stock AUR package built for `gfx1151`, and its model install pins
  every file by revision and SHA-256.

Quality did not enter into it. Radiance ran Ivan's named checkpoint, an 8-bit
quantization, against Gufo's 4-bit one; whether that buys better answers is
for the evaluations in phase 4 of the map. The projects' own published speed
comparisons disagree with each other and are not independent
([dotfiles#643](https://github.com/nisavid/dotfiles/issues/643#issuecomment-7481903409)).

## Options

| Runtime | Version | Qwen4 checkpoint | State |
| --- | --- | --- | --- |
| **Gufo** | tested on `gufo` 0.42.0-1 (AUR) | `unsloth/Qwen4-35B-A3B-GGUF` UD-Q4_K_XL at `400b9113`, `gufo-org/Qwen4-35B-A3B-DFlash2-GGUF` Q4_K_M at `66d7eb47` | **Go-to.** Every check passed. |
| **HRX Loom** | `hrx-loom` 0.3.0-1 (AUR) | `loom-fun/Qwen4-35B-A3B-UD-Q4_K_XL-loom` at `da364845` (same UD-Q4_K_XL shards, plus Unsloth MTP and `loom-fun` DFlash2 Q8_0) | Runs and is repeatable, but has **no constrained output**: not usable for the scanner. Not wired; its model files are not kept. |
| **Radiance** | tested on `radiance-inference` 2.9.0-1 (AUR) | `StillDeadcode/qwen4-35b-a3b-iq8r-rtn` at `7e3f4bfd`: `qwen4-35b-a3b-iq8r-df2.rad`, 8-bit with a merged DFlash2 drafter, 58.2 GB | **Passes** the scanner checks, as an alternative. The tested build carries `gfx1151` code objects (earlier builds were `gfx1201`-only). Slower than Gufo here, and safe for private text only at log level `info` or quieter. Not wired; its model files are not kept. |
| **Lemonade** (our fork) | `lemonade-server` 11.9.0-1 | none | **Not yet.** Its llama.cpp backends are b9442, which predates Qwen4 support in llama.cpp ([PR 33626](https://github.com/ggml-org/llama.cpp/pull/33626), merged 2026-12-03, first in a release thousands of builds later). Not smoke-tested. Tracked in [#686](https://github.com/nisavid/dotfiles/issues/686). |
| **Ollama** | `ollama`/`ollama-rocm` 0.40.21-1.1 (CachyOS) when written; not tested | Ollama's own `qwen4` library entry | **Not a route for agents; not tested here.** 0.40.21 vendors llama.cpp b12973, which includes PR 33626, and its release notes announce Qwen4-35B-A3B. Not among #646's three runtimes; to be compared under [#685](https://github.com/nisavid/dotfiles/issues/685). |

HRX Loom's other Qwen4 packages were not tried: `loom-fun/Qwen-Qwen4-35B-A3B-loom`
(Q4_K_M) is greedy-only by its own card, and the UD-Q6_K_XL package would not
change the missing constrained output, which is a property of the server.

## Smoke checks

Each runtime that could run got the same checks, one server at a time, bound
to `127.0.0.1`, thinking off. Gufo and Radiance ran checks 1 to 5 at a
32,768-token context with one request slot; HRX Loom's server takes no
context or slot setting, so it ran at its package's own. Gufo passed them
again at 131,072, the context it now serves.

1. **One prompt.** The reply is correct.
2. **Constrained output.** A request with `response_format` `json_schema`
   (strict) for `{"credential": boolean}` must return exactly that shape, on a
   negative and a positive example. `json_object` is the fallback.
3. **Repeatability.** Temperature 0 with a fixed seed, three runs, identical
   replies; temperature 0.8 with a fixed seed, three runs, identical; another
   seed gives a different reply, so the seed is honoured.
4. **Long prompt.** A 30,425-token prompt answered correctly.
5. **No prompt logging.** One request carries a random made-up canary string.
   Afterwards the user journal, the system journal, the server's unit
   journal, the model and state folders, the GPU code-object cache, `/var/tmp`,
   and `/tmp` are searched for it; the search must find nothing, and the same
   search on a file holding the canary must find it.
6. **Responses API.** A plain reply, a forced function call, a function
   result sent back, and a streamed reply through `/v1/responses`; then real
   Codex turns through the managed profile: a plain reply, and a shell command
   whose output comes back as the answer.

| Check | Gufo | HRX Loom | Radiance |
| --- | --- | --- | --- |
| One prompt | pass | pass | pass |
| Constrained output | pass with `json_schema`; `json_object` gives free-form JSON | **fail**: `response_format` and forced `tool_choice` ignored | pass with `json_schema`; `json_object` gives free-form JSON |
| Repeatability with a seed | pass | pass | pass |
| 30,425-token prompt | pass, 10.0 s (16.5 s at 131,072) | pass, 10.3 s | pass, 13.0 s |
| No prompt logging (canary) | pass, at `--log-level debug` and at `info` | pass | pass at `log: info`; **fail** at `trace`. The journal held the canary in `debug`-tagged lines (each request's last user message) as well as `trace`-tagged ones (the whole prompt), so `debug` fails too. |
| Responses API | pass, with Codex 0.177.3 | not served | plain reply only, which passed |
| Load to ready | 9 to 32 s | 17 s | 29 to 64 s |

Native context: all three serve at least 262,144 tokens (HRX Loom's card
allows 1,048,576).

Radiance ran as an ordinary user with its own configuration file, so it needs
no change to the package's system service. That file bound it to
`127.0.0.1:8648`, served one sequence at 32,768 tokens, and set `log: info`.

## Run the go-to

The model lives in one folder, `GUFO_MODELS_DIR`: a folder outside `/home` on
a filesystem with at least 40 GB free. Export it in the shell you run these
steps from (`export GUFO_MODELS_DIR=<that folder>`); each block below stops at
once if it is unset. Gufo has no folder option: without the variable,
`gufo model install` writes under your home folder.

An agent that has not been given this folder asks Ivan for it. It doesn't pick
or search for one, and it doesn't download the model. A server that is already
running can be called without the folder.

### Root step

If that folder's parent is root-owned, create the folder first:

```sh
(
: "${GUFO_MODELS_DIR:?set GUFO_MODELS_DIR to a folder outside /home first}"
sudo install -d -o "$USER" -g "$(id -gn)" -m 0755 "$GUFO_MODELS_DIR"
)
```

### Download and serve

Download only when the folder has no model yet.

Download the model with no Hugging Face token in reach: Gufo reads
`$HF_HOME/token` and ignores `HF_TOKEN_PATH`, so point `HF_HOME` at an empty
folder.

```sh
(
: "${GUFO_MODELS_DIR:?set GUFO_MODELS_DIR to a folder outside /home first}"
mkdir -p "$GUFO_MODELS_DIR/.hf-home"
env -u HF_TOKEN GUFO_MODELS_DIR="$GUFO_MODELS_DIR" HF_HOME="$GUFO_MODELS_DIR/.hf-home" \
  gufo model install qwen4-35b-a3b-q4
)
```

The download is 37.4 GB. Start the server as a transient user unit and wait
until it is ready:

```sh
(
: "${GUFO_MODELS_DIR:?set GUFO_MODELS_DIR to a folder outside /home first}"
systemd-run --user --unit=local-inference-go-to --collect \
  -E GUFO_MODELS_DIR="$GUFO_MODELS_DIR" -E HF_HOME="$GUFO_MODELS_DIR/.hf-home" -E HF_TOKEN= \
  /usr/bin/gufo serve llm --model qwen4-35b-a3b-q4 \
    --host 127.0.0.1 --port 8646 --sessions 1 --context 131072 \
    --speculative dflash2 \
    --dflash-model "$GUFO_MODELS_DIR/qwen4-35b-a3b-q4/Qwen4-35B-A3B-DFlash2-Q4_K_M.gguf" \
    --log-level info
curl -fsS --retry 30 --retry-connrefused --retry-delay 2 http://127.0.0.1:8646/ready
)
```

Stop it when done, and only if this task started it. A server you found
running belongs to whoever started it; leave it running.

```sh
systemctl --user stop local-inference-go-to
```

It loads in 9 to 32 s and leaves about 30 GiB of device memory in use at this
context. Check that no other model server holds the GPU first
(`amd-smi process`): two 35B servers may not fit.

Keep request text off disk: never pass `--trace` (it writes request and reply
bodies) or `--cache-disk` (it writes prompt state). Gufo's log lines carry
only metadata: path, status, token counts, and timings.

Thinking is on by default. Send `"reasoning_effort": "none"` to turn it off,
and `"response_format": {"type": "json_schema", ...}` for structured answers.

### If a request wedges

A request can stop making progress while the server still looks healthy:
`/ready` answers, there is no device loss, and the GPU sits at full load. This
is a known issue and has happened more than once. In one case a 42,879-token
request, well inside the context, stalled:
`llamacpp:requests_processing` stayed at 1, `llamacpp:requests_deferred` at 2,
and `llamacpp:tokens_predicted_total` did not move for over an hour.

`/ready` cannot tell a wedge from work, so while a long request runs, read
`http://127.0.0.1:8646/metrics` (on by default; the serve command above sets no
flag for it), and have the client stream so that it sees tokens arrive. It is a
wedge when `llamacpp:requests_processing` is 1 or more in two readings five
minutes apart and `llamacpp:tokens_predicted_total`, which counts generated
tokens, is unchanged between them. The counter rises while a reply streams
(checked on 2026-12-17), so if any client still sees streamed output, it is
not a wedge: do not restart. Reading a prompt does not move
`llamacpp:tokens_predicted_total`, but a 30,425-token prompt was answered in
16.5 s at this context, so five minutes is far longer than a healthy pause.

A wedged server serves no one, so a task may restart it even when it did not
start it. That is the exception to the stop rule above, and a restart does not
change who owns the server: if this task did not start the original, the
restarted one stays up when the task is done. Before touching it, confirm the
wedge from `/metrics`, that the server on that port is the
`local-inference-go-to` unit (if not, do not kill it), and that
`GUFO_MODELS_DIR` is set to the folder the running server loaded its model
from; if it is unset, names another folder, or you cannot tell, report the
wedge to Ivan and do not search for the folder. Then stop the unit, check with
`amd-smi process` that the GPU memory is free, and run the serve block above
again. Requests in flight or queued are lost. Afterwards tell whoever started
the server, if known.

## Harnesses

| Harness | What it gets | Where |
| --- | --- | --- |
| Codex | An opt-in profile, `codex --profile local-inference`, which Codex 0.177.3 reads from `~/.codex/local-inference.config.toml`: since 0.134.0, `--profile <name>` reads `<name>.config.toml`, not `[profiles.<name>]` in `config.toml` ([Codex docs](https://developers.openai.com/codex/config-advanced#profiles)), and 0.177.3 refuses `--profile local-inference` while `config.toml` holds `[profiles.local-inference]`, with its own provider, a 131,072-token window, and a compaction limit that leaves room for one full reply. `config.toml` and the default provider are untouched. | [`home/dot_codex/private_local-inference.config.toml.tmpl`](../../home/dot_codex/private_local-inference.config.toml.tmpl) |
| OpenCode | Provider `local-inference` with model `Qwen4-35B-A3B`: pick `local-inference/Qwen4-35B-A3B`. The default model is unchanged. | [`home/run_after_update-opencode-local-inference.sh.tmpl`](../../home/run_after_update-opencode-local-inference.sh.tmpl) |
| Claude Code | Nothing. Its only switch is `ANTHROPIC_BASE_URL`, which moves every session; Gufo serves the Messages API, so a one-off `ANTHROPIC_BASE_URL=http://127.0.0.1:8646 claude` is possible but untested. | — |
| shell_gpt | Nothing. It has one endpoint; override it per run with `OPENAI_BASE_URL=http://127.0.0.1:8646/v1 DEFAULT_MODEL=Qwen4-35B-A3B sgpt …`. | — |
| Pi, Open WebUI | Nothing: their model settings are unmanaged host state. Add the go-to's URL by hand there if wanted. | — |
| Gemini CLI, the Antigravity command line, Cursor | Nothing. This repository manages their rules or MCP servers but no model endpoint, and none is set up for a local model. | — |
| Crush, Goose, Hermes, Continue, Zed | Nothing. [#644](https://github.com/nisavid/dotfiles/issues/644) found no provider setting for them on this host. | — |

On listed hosts, the global agent rules
([`home/.chezmoitemplates/local-models.tmpl`](../../home/.chezmoitemplates/local-models.tmpl))
also name the go-to and this record to Claude Code, Codex, the Antigravity
command line, and Gemini CLI. They add no model entry. OpenCode, Cursor, and
the other harnesses above get no such rule, because this repository manages no
rule file for them
([#425](https://github.com/nisavid/dotfiles/issues/425) tracks rules for more
harnesses).

Only the go-to is wired into harnesses. Radiance and HRX Loom are recorded
but not wired: neither has a lasting install or serve command here, two 35B
servers may not fit together, and #646's acceptance asks harnesses to use the
go-to. Point a harness at either by hand if wanted.

Both managed entries appear only on hosts listed in the data file. An entry
left on a host that is later removed from the list stays until removed by
hand. On macOS hosts, mlxctl owns its local Codex client; the go-to is the
Hatchery's.

Codex's own prompt is large. Its first request in a fresh session was 8,915
input tokens from an empty Codex home and 18,687 with this host's global
`AGENTS.md`. That leaves out MCP tool schemas, which the measurement did not
include. The 131,072-token context leaves room for that and for history.

Codex reaches out on its own. With its update check, analytics, feedback,
and web search turned off in the test's own `config.toml` (this repository
does not set them) and no login, Codex 0.177.3 running on this profile looked
up `github.com`, `api.github.com`, and `chatgpt.com`; the profile does not
change that. In a test where names resolved, it tried to connect to a
GitHub address. In a test where every lookup was refused, it connected
nowhere. A normal run, where names resolve, may contact `chatgpt.com`.
OpenCode 2.5.0 looked up nothing and connected nowhere in a run with
auto-update, sharing, the model-list fetch, free models, project config, and
Claude Code import off, only this provider enabled, and its shell and web
tools denied. A normal run was not measured; it may fetch OpenCode's model
list.

## Changing the go-to

The go-to changes only on evidence measured on this host and cited here. A
figure that a project publishes about itself can prompt a look. It never
decides.

Every candidate first passes the smoke checks above. A candidate then
replaces the go-to when, measured by the same protocol on the same host, it
fails no check, shows no material loss in answer quality, and shows at least
one meaningful gain in answer quality, time to answer, or memory left for the
rest of the host. The thresholds for "material" and "meaningful" are fixed
before the comparison and recorded with the result. A measure nobody has
taken counts as not shown, never as no loss. A candidate that gains on one
measure and loses on another, or whose answer quality has not been measured,
does not replace the go-to by this rule: that choice goes to Ivan. The one
exception is a repair, and where nothing has been measured a repair is the
only change this rule allows.

A repair is a change made because the go-to has stopped meeting a
requirement: it fails a smoke check, it fails in use with no workaround, or
it keeps failing in use from a known cause that the change removes. The
replacement must pass every check. This record then says what about it has
not been measured, and that is measured as soon as it can be. Until our own
evaluation panel exists (phase 4 of the map), few measurements exist, so
most changes before then will be repairs.

A change of serving options for the same runtime and checkpoint (drafting
mode, context, or sessions) follows these rules and needs no further
approval. A change of runtime, model, or quantization, repair or not, also
needs Ivan's approval. Nothing switches by itself: each change is one
reviewed edit to the table, the reasons, and the data file.

Look again when any of these happens: the go-to fails in use; a new version
of the go-to's own runtime is installed; a runtime release that adds
constrained output to HRX Loom; an Ollama result
([#685](https://github.com/nisavid/dotfiles/issues/685)); a Lemonade update
([#686](https://github.com/nisavid/dotfiles/issues/686)); a new Qwen4 package
or quantization from any of the three projects; or a result from our own
evaluations. Apart from those, look for new options every four weeks.
