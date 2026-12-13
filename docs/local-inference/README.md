# Local inference on the Hatchery

This is the host-wide record of the local-inference options on the Hatchery
(the Strix Halo host, GPU `gfx1151`), the go-to among them and why. It
answers [dotfiles#646](https://github.com/nisavid/dotfiles/issues/646) under
the map [dotfiles#642](https://github.com/nisavid/dotfiles/issues/642).

Reviewed 2026-12-13. The managed harness entries read the go-to from
[`home/.chezmoidata/local-inference.toml`](../../home/.chezmoidata/local-inference.toml);
change that file and this record together.

## The go-to

**Gufo 0.42.0 serving Qwen4 35B-A3B (Unsloth UD-Q4_K_XL), with its DFlash2
drafter, at `http://127.0.0.1:8646/v1`, model id `Qwen4-35B-A3B`.**

Why Gufo:

- It passed every smoke check below. Radiance passed them too; HRX Loom did
  not.
- It constrains output to a JSON schema (`response_format` with
  `json_schema`), which the first consumer, a local transcript scanner, needs.
  HRX Loom ignores `response_format` and a forced `tool_choice`.
- It never writes request or reply text to its log at any log level; only the
  opt-in `--trace` flag records bodies. Radiance keeps prompt text out of its
  log only at level `info` or quieter: at `debug` it logs each request's last
  user message, and at `trace` the whole prompt.
- It was the quicker of the two that passed: a 30,425-token prompt in 10.0 s
  against Radiance's 13.0 s, and 64- to 80-token replies at about 65 to 70
  tokens per second against about 60, in about 29 GiB of GPU memory against
  35.6 GiB.
- It serves the Responses API as well as Chat Completions, so Codex can use
  it. Codex accepts only `wire_api = "responses"` for a custom provider.
  Radiance serves the Responses API too; HRX Loom serves Chat Completions
  only.
- It is a stock AUR package built for `gfx1151`, and its model install pins
  every file by revision and SHA-256.

Quality did not enter into it. Radiance ran Ivan's named checkpoint, an 8-bit
quantization, against Gufo's 4-bit one; whether that buys better answers is
for the evaluations in phase 4 of the map. The projects' own published speed
comparisons disagree with each other and are not independent
([dotfiles#643](https://github.com/nisavid/dotfiles/issues/643#issuecomment-7481903409)).

## Options

| Runtime | Version on the host | Qwen4 checkpoint | State |
| --- | --- | --- | --- |
| **Gufo** | `gufo` 0.42.0-1 (AUR) | `unsloth/Qwen4-35B-A3B-GGUF` UD-Q4_K_XL at `400b9113`, `gufo-org/Qwen4-35B-A3B-DFlash2-GGUF` Q4_K_M at `66d7eb47` | **Go-to.** Every check passed. |
| **HRX Loom** | `hrx-loom` 0.3.0-1 (AUR) | `loom-fun/Qwen4-35B-A3B-UD-Q4_K_XL-loom` at `da364845` (same UD-Q4_K_XL shards, plus Unsloth MTP and `loom-fun` DFlash2 Q8_0) | Runs and is repeatable, but has **no constrained output**: not usable for the scanner. |
| **Radiance** | `radiance-inference` 2.9.0-1 (AUR) | `StillDeadcode/qwen4-35b-a3b-iq8r-rtn` at `7e3f4bfd`: `qwen4-35b-a3b-iq8r-df2.rad`, 8-bit with a merged DFlash2 drafter, 58.2 GB | **Passes**, as an alternative. The installed build carries `gfx1151` code objects (earlier builds were `gfx1201`-only). Slower than Gufo here, and safe for private text only at log level `info` or quieter. |
| **Lemonade** (our fork) | `lemonade-server` 11.9.0-1 | none | **Not yet.** Its llama.cpp backends are b9442, which predates Qwen4 support in llama.cpp ([PR 33626](https://github.com/ggml-org/llama.cpp/pull/33626), merged 2026-12-03, first in a release thousands of builds later). Not smoke-tested. |
| **Ollama** | `ollama`/`ollama-rocm` 0.40.21-1.1 (CachyOS) | Ollama's own `qwen4` library entry | **Not tested here.** 0.40.21 vendors llama.cpp b12973, which includes PR 33626, and its release notes announce Qwen4-35B-A3B. A follow-up can smoke it. |

HRX Loom's other Qwen4 packages were not tried: `loom-fun/Qwen-Qwen4-35B-A3B-loom`
(Q4_K_M) is greedy-only by its own card, and the UD-Q6_K_XL package would not
change the missing constrained output, which is a property of the server.

## Smoke checks

Each runtime that could run got the same checks, one server at a time, bound
to `127.0.0.1`, one request slot, a 32,768-token context, thinking off:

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
   journal, the model and state folders, the GPU code-object cache and `/tmp`
   are searched for it; the search must find nothing, and the same search on
   the file holding the canary must find it.

| Check | Gufo | HRX Loom | Radiance |
| --- | --- | --- | --- |
| One prompt | pass | pass | pass |
| Constrained output | pass with `json_schema`; `json_object` gives free-form JSON | **fail**: `response_format` and forced `tool_choice` ignored | pass with `json_schema`; `json_object` gives free-form JSON |
| Repeatability with a seed | pass | pass | pass |
| 30,425-token prompt | pass, 10.0 s | pass, 10.3 s | pass, 13.0 s |
| No prompt logging (canary) | pass, at `--log-level debug` | pass | pass at `log: info`; **fail** at `trace` (prompt text in the journal) |
| Load to ready | 32 s | 17 s | 29 to 64 s |

Native context: all three serve at least 262,144 tokens (HRX Loom's card
allows 1,048,576); 32,768 is the tested setting.

Radiance ran as an ordinary user with its own configuration file, so it needs
no change to the package's system service. That file bound it to
`127.0.0.1:8648`, served one sequence at 32,768 tokens, and set `log: info`.

## Run the go-to

The model lives in one folder (`GUFO_MODELS_DIR`). Download it with no Hugging
Face token in reach: Gufo reads `$HF_HOME/token` and ignores
`HF_TOKEN_PATH`, so point `HF_HOME` at an empty folder.

```sh
export GUFO_MODELS_DIR=/srv/models/gufo
mkdir -p "$GUFO_MODELS_DIR/.hf-home"
env -u HF_TOKEN HF_HOME="$GUFO_MODELS_DIR/.hf-home" gufo model install qwen4-35b-a3b-q4
```

The download is 37.4 GB. Start the server as a transient user unit, and stop
it when done:

```sh
systemd-run --user --unit=local-inference-go-to --collect \
  -E GUFO_MODELS_DIR=/srv/models/gufo -E HF_HOME=/srv/models/gufo/.hf-home -E HF_TOKEN= \
  /usr/bin/gufo serve llm --model qwen4-35b-a3b-q4 \
    --host 127.0.0.1 --port 8646 --sessions 1 --context 32768 \
    --speculative dflash2 \
    --dflash-model /srv/models/gufo/qwen4-35b-a3b-q4/Qwen4-35B-A3B-DFlash2-Q4_K_M.gguf \
    --log-level info
curl -s http://127.0.0.1:8646/ready
systemctl --user stop local-inference-go-to
```

It loads in about 32 s and holds about 29 GiB of GPU memory while idle. Check
that no other model server holds the GPU first (`amd-smi process`): two 35B
servers may not fit.

Keep request text off disk: never pass `--trace` (it writes request and reply
bodies) or `--cache-disk` (it writes prompt state). Gufo's journal lines carry
only metadata: path, status, token counts, and timings.

Thinking is on by default. Send `"reasoning_effort": "none"` to turn it off,
and `"response_format": {"type": "json_schema", ...}` for structured answers.

### Root step

`/srv/models` is root-owned. Creating the Gufo folder there is the one step
that needs root:

```sh
sudo install -d -o "$USER" -g "$(id -gn)" -m 0755 /srv/models/gufo
```

## Harnesses

| Harness | What it gets | Where |
| --- | --- | --- |
| Codex | Provider `local-inference` and an opt-in profile: `codex --profile local-inference`. The default provider is unchanged. | [`home/dot_codex/modify_private_config.toml.tmpl`](../../home/dot_codex/modify_private_config.toml.tmpl) |
| OpenCode | Provider `local-inference` with model `Qwen4-35B-A3B`: pick `local-inference/Qwen4-35B-A3B`. The default model is unchanged. | [`home/run_after_update-opencode-local-inference.sh.tmpl`](../../home/run_after_update-opencode-local-inference.sh.tmpl) |
| Claude Code | Nothing. Its only switch is `ANTHROPIC_BASE_URL`, which moves every session; Gufo serves the Messages API, so a one-off `ANTHROPIC_BASE_URL=http://127.0.0.1:8646 claude` is possible but untested. | — |
| shell_gpt | Nothing. It has one endpoint; override it per run with `OPENAI_BASE_URL=http://127.0.0.1:8646/v1 DEFAULT_MODEL=Qwen4-35B-A3B sgpt …`. | — |
| Pi, Open WebUI | Nothing: their model settings are unmanaged host state. Add the go-to's URL by hand there if wanted. | — |
| Lemonade, Ollama | Not wired: they are runtimes in their own right (see the options table). | — |

Both managed entries appear only on hosts listed in the data file. An entry
left on a host that is later removed from the list stays until removed by
hand.

## Revisit

Look again when any of these changes: a runtime release that adds
constrained output to HRX Loom, an Ollama result here, a new Qwen4 package or
quantization from any of the three projects, or our own evaluations (phase 4
of the map), which may favour Radiance's 8-bit checkpoint. Update the table,
the reasons, and the data file in one change.
