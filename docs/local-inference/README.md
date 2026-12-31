# Local inference on the Hatchery

This is the host-wide record of the local-inference options on the Hatchery
(the Strix Halo host, GPU `gfx1151`), the go-to among them and why. It
answers [dotfiles#646](https://github.com/nisavid/dotfiles/issues/646) under
the map [dotfiles#642](https://github.com/nisavid/dotfiles/issues/642).

Reviewed 2026-12-26. The managed harness entries read the go-to from
[`home/.chezmoidata/local-inference.toml`](../../home/.chezmoidata/local-inference.toml);
change that file and this record together.

## The go-to

**Gufo serving Qwen4 35B-A3B.** The maintainer runs the host's Gufo servers
as system services; [Using the go-to](#using-the-go-to) says how to get a turn
on one.

The choice rests on a retired setup, in which a task started its own server:
Gufo 0.42.0, the Unsloth UD-Q4_K_XL weights with their DFlash2 drafter, at
`http://127.0.0.1:8646/v1`, model id `Qwen4-35B-A3B`, with a 131,072-token
context. The Gufo results in this record come from that version and those
weights, at the context each one states, except where one names the
maintainer's server.

The managed entries use the maintainer's stock server, at
`http://127.0.0.1:18084/v1`, model id `qwen4-35b-a3b`. It drafts with MTP and
takes 400,000 tokens per request, prompt and reply together, in each of four
sessions. The per-request limit is from its setup notes; the longest prompt
tested on it was 67,180 tokens, on Gufo 0.44.0. The entries reach only that
server: ask for a turn on it, and use them only if it is the server you were
given. Since 2026-12-26 it runs a local build of Gufo 0.45.0; the account is
under [Harnesses](#harnesses).

An agent that needs a local model uses the go-to. Any other installed runtime
or running service is not a route. In particular, Ollama is not a route for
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
  runs to rank the two. At 131,072 tokens, Gufo took
  16.5 s for that prompt; Radiance was not run at 131,072, so the two are not
  compared there.
- It serves the Responses API, which Codex needs: Codex accepts only
  `wire_api = "responses"` for a custom provider. Real Codex turns ran
  against it (check 6).
- Gufo 0.42.0, the version this choice rests on, is a stock AUR package built
  for `gfx1151` (the stock server now runs a local build of 0.45.0), and its
  model install pins every file by revision and SHA-256.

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
again at 131,072, the context of the retired setup.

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

## Using the go-to

Do not start a model server. The maintainer runs the host's Gufo servers as
system services, and they are the only ones. Until a shared service manages
access, ask the Local Inference stack for a turn before you send requests: one
user at a time. Never stop or restart a server. If a streamed request produces
no first token within five minutes, or no new tokens for two minutes after the
first one, close it, send nothing more, and tell the Local Inference stack. Do
not try again. For a prompt above about 60,000 tokens, ask the stack how long
to wait for the first token. Closing the request should not hide a stall: from
reading the 0.45.0 source, the server still counts the request, so the restart
described below should still come. Nobody has tried this in a real stall.

Stream long requests, so that you can see whether tokens arrive: these limits
cannot catch a stall in a request that is not streamed. A server that answers
`/ready` can still be stalled. If you cannot reach the stack, send nothing and
tell whoever gave you the task.

On trial since 2026-12-24, on the stock server only: the server may restart by
itself. Ask the stack whether the server you were given is that one. It exits
after 20 minutes with no progress or after a crash, and the system starts it
again, at most three starts in two hours, counting starts by hand. A restart
ends any request then running. Treat such a request as having no result, and
tell the Local Inference stack before you send another.

OpenCode resends a failed request by itself, up to ten times. When you use it
on this entry, watch the run: if a request fails or the server restarts, stop
OpenCode at once and tell the Local Inference stack. Do not leave OpenCode
unattended on this entry.

The no-prompt-logging result under [Smoke checks](#smoke-checks) was measured
on the retired setup and has not been shown for the maintainer's servers. Ask
the Local Inference stack before you send private text.

Don't probe the host for a runtime or a server's address: the stack gives you
the address with your turn. Get the model id and context limit with it too. Set
a client's own timeout to at least ten minutes: one request waited 80 seconds
on an idle server. That timeout is only a backstop. The managed Codex and
OpenCode entries do not apply the shorter limits above, so watch the stream and
close the request yourself when one is reached. Thinking is on by default. Send
`"reasoning_effort": "none"` to turn it off. `xhigh` is accepted. Long thinking
stalled this server on Gufo 0.44.0. On the 0.45.0 build now installed, on this
server, it ran for two hours, one request at a time, without a stall. That is
good evidence, not proof, and several long requests at once for hours are not
tested ([Harnesses](#harnesses) has the account). Before you send a
long-thinking request, say that it is one when you ask for your turn. Send
`"response_format": {"type": "json_schema", ...}` for structured answers.

## Harnesses

| Harness | What it gets | Where |
| --- | --- | --- |
| Codex | Ask for a turn on the stock server first. An opt-in profile, `codex --profile local-inference`, which Codex reads from `~/.codex/local-inference.config.toml`: since 0.134.0, `--profile <name>` reads `<name>.config.toml`, not `[profiles.<name>]` in `config.toml` ([Codex docs](https://developers.openai.com/codex/config-advanced#profiles)), and 0.177.3 refuses `--profile local-inference` while `config.toml` holds `[profiles.local-inference]`. It has its own provider, a 400,000-token window, a compaction limit that leaves room for one full reply, a ten-minute stream timeout, and no automatic retries. Codex has no built-in entry for this model id and caps its window at 272,000 tokens whatever the profile says, so it compacts at 244,800. `config.toml` and the default provider are untouched. | [`home/dot_codex/private_local-inference.config.toml.tmpl`](../../home/dot_codex/private_local-inference.config.toml.tmpl) |
| OpenCode | Ask for a turn on the stock server first. Provider `local-inference` with model `qwen4-35b-a3b`: pick `local-inference/qwen4-35b-a3b`. It waits ten minutes for a reply to begin. It resends a failed request by itself and nothing here turns that off, so watch the run and never leave it unattended ([Using the go-to](#using-the-go-to)). The default model is unchanged. Not tested against the maintainer's server. | [`home/run_after_update-opencode-local-inference.sh.tmpl`](../../home/run_after_update-opencode-local-inference.sh.tmpl) |
| Claude Code | Nothing. Its only switch is `ANTHROPIC_BASE_URL`, which moves every session; Gufo serves the Messages API, so a one-off `ANTHROPIC_BASE_URL=<the server's address, without /v1> claude` is possible but untested. | — |
| shell_gpt | Nothing. It has one endpoint; override it per run with `OPENAI_BASE_URL` and `DEFAULT_MODEL`. | — |
| Pi, Open WebUI | Nothing: their model settings are unmanaged host state. | — |
| Gemini CLI, the Antigravity command line, Cursor | Nothing. This repository manages their rules or MCP servers but no model endpoint, and none is set up for a local model. | — |
| Crush, Goose, Hermes, Continue, Zed | Nothing. [#644](https://github.com/nisavid/dotfiles/issues/644) found no provider setting for them on this host. | — |

On listed hosts, the global agent rules
([`home/.chezmoitemplates/global-rules/local-models.md.tmpl`](../../home/.chezmoitemplates/global-rules/local-models.md.tmpl))
also name the go-to and this record to Claude Code, Codex, Antigravity,
Copilot CLI, Pi, and OpenCode. They add no model entry. Cursor, Gemini CLI,
and the other harnesses above get no such rule, because this repository manages
no rule file for them
([#425](https://github.com/nisavid/dotfiles/issues/425) tracks rules for more
harnesses).

Only the go-to is wired into harnesses. Radiance and HRX Loom are recorded but
not wired: the maintainer's Gufo servers are the only ones, and #646's
acceptance asks harnesses to use the go-to.

Calling the go-to through any harness needs a turn from the Local Inference
stack, and no agent starts or restarts a server for it.

On 2026-12-24, on the maintainer's stock server (Gufo 0.44.0, kernel 7.4.0-4),
the checks under [Smoke checks](#smoke-checks) passed, except that the
no-prompt-logging search could not read the server's own folders. Codex 0.180.0
passed a plain turn and a shell turn with a profile that differed from the
retired one only in port and model id; the window, timeout, and retry settings
above were not part of that run. A prompt of 67,180 tokens took 31.3 s with
thinking off, and one of 46,080 tokens took 28.4 s at `xhigh`, with only 169
thinking tokens, so those checks did not exercise long thinking.

Later that day, one long-thinking request (32,806 prompt tokens, about 9,200
written) stalled the server. The stall timer ended it after 20 minutes without
progress, and the server was listening again about 21 minutes after the stall,
with nobody stepping in. The GPU never reported the work done, and no GPU fault
was logged. Stalls of this kind recurred before the build below was installed.

On 2026-12-26 the maintainer installed a local build of Gufo 0.45.0
(`0.45.0+one-stream.1`) that puts all GPU work on one stream, with a patched
ROCr library that only Gufo loads. The cause of the stalls is inferred, not
proven. In two hours of heavy use on the build, one request at a time, 36
long-thinking requests of up to 24,000 tokens each (32 of them above 9,200),
about half with prompts of about 17,000 tokens, ran with no stall and no
restart; 1,036 short requests then ran with no error. Later that day, 1,721
more short requests and four long-thinking requests ran without a stall. The
four had prompts of 23,712 to 51,043 tokens and replies of about 41,000 to
66,000 tokens, and three of the prompts were longer than the one that stalled
on 0.44.0. That is good evidence, not proof. Not tested on this version:
several long requests at once for hours, or prompts above 51,043 tokens, the
longest recorded here on 0.45.0. The longest on 0.44.0 was 67,180. The patched
library must match the installed ROCm version, so a ROCm upgrade needs the
Local Inference stack first. The trial goes on with the same limits.

The same day, on the stock server on that build, with Codex 0.180.0 on the
managed profile as it stands, the checks under [Smoke checks](#smoke-checks)
passed, each on its first attempt, except that the no-prompt-logging search
again could not read the server's own folders. That search covers only the log
level the server had then, which the run did not confirm. The other limits: the
stock server is the maintainer's own and is not the setup the go-to results
come from, so these are not go-to results. A temporary service saves what the
stock server is stuck on when it freezes: GPU queue entries and call stacks
without argument values. It is written to save no prompt or reply text, but it
has not yet saved anything, so no real capture has been checked. Two short
Codex turns do not exercise the profile's window, timeout, or retry settings. A
prompt of 30,605 tokens took 10.2 s with thinking off; the version and the
host's load both differed from the 2026-12-24 run, so the times do not compare.
The run was under three minutes of light use, one request at a time with
thinking off, so it says nothing about long thinking or the stalls.

Both managed entries appear only on hosts listed in the data file. An entry
left on a host that is later removed from the list stays until removed by
hand. On macOS hosts, mlxctl owns its local Codex client; the go-to is the
Hatchery's.

Codex's own prompt is large. Its first request in a fresh session was 8,915
input tokens from an empty Codex home and 18,687 with this host's global
`AGENTS.md`. That leaves out MCP tool schemas, which the measurement did not
include.

Codex reaches out on its own. With its update check, analytics, feedback, and
web search turned off in the test's own `config.toml` (this repository does not
set them) and no login, Codex 0.177.3 running on the retired setup's profile
looked up `github.com`, `api.github.com`, and `chatgpt.com`; the profile does
not change that. In a test where names resolved, it tried to connect to a
GitHub address. In a test where every lookup was refused, it connected nowhere.
A normal run, where names resolve, may contact `chatgpt.com`. OpenCode 2.5.0
looked up nothing and connected nowhere in a run with auto-update, sharing, the
model-list fetch, free models, project config, and Claude Code import off, only
this provider enabled, and its shell and web tools denied. A normal run was not
measured; it may fetch OpenCode's model list.

## Changing the go-to

The go-to changes only on evidence measured on this host and cited here. A
figure that a project publishes about itself can prompt a look. It never
decides.

Every candidate first passes the smoke checks above. Arrange any candidate run
with the Local Inference stack first; the rule against starting a server covers
candidates too. A candidate then replaces the go-to when, measured by the same
protocol on the same host, it fails no check, shows no material loss in answer
quality, and shows at least one meaningful gain in answer quality, time to
answer, or memory left for the rest of the host. The thresholds for "material"
and "meaningful" are fixed before the comparison and recorded with the result.
A measure nobody has taken counts as not shown, never as no loss. A candidate
that gains on one measure and loses on another, or whose answer quality has not
been measured, does not replace the go-to by this rule: that choice goes to
Ivan. The one exception is a repair, and where nothing has been measured a
repair is the only change this rule allows.

A repair is a change made because the go-to has stopped meeting a
requirement: it fails a smoke check, it fails in use with no workaround, or
it keeps failing in use from a known cause that the change removes. The
replacement must pass every check. This record then says what about it has
not been measured, and that is measured as soon as it can be. Until our own
evaluation panel exists (phase 4 of the map), few measurements exist, so
most changes before then will be repairs.

The maintainer sets the servers' serving options. A change of runtime, model,
or quantization, repair or not, also needs Ivan's approval. Nothing switches by
itself: each change is one reviewed edit to the table, the reasons, and the
data file.

Look again when any of these happens: the go-to fails in use; a new version
of the go-to's own runtime is installed; a runtime release that adds
constrained output to HRX Loom; an Ollama result
([#685](https://github.com/nisavid/dotfiles/issues/685)); a Lemonade update
([#686](https://github.com/nisavid/dotfiles/issues/686)); a new Qwen4 package
or quantization from any of the three projects; or a result from our own
evaluations. Apart from those, look for new options every four weeks.
