# Glimmer spike 1.1 + 1.2 smoke receipt (2026-12-20)

Operator-authorized spike on the DGX Spark (GB10, aarch64) for
change `add-local-inference-services`. This receipt supports tasks
1.1 and 1.2 only. It is **not** capacity acceptance (task 1.3),
not the quality gate (task 1.5), and establishes no provider
limit.

## Task 1.1 — image and checkpoints pulled

| Item | Value |
|---|---|
| Image | `docker.io/vllm/vllm-openai:muse-glimmer-15` |
| Image digest | `sha256:e5c866733ceff0dfd0a6860ccd0571220814c7c47e90f745484c11ffc00e62c6` |
| Architecture | arm64 |
| Image size | 26,953,123,782 bytes |
| Main checkpoint | `meta-models/Muse-Glimmer-1.5-30B-NVFP4` @ `10be8b0abc62ea899ac715f7d9ad29517b203604` |
| Main checkpoint size | 17G on disk (16.21 GiB per vLLM load log) |
| Main cache path | `~/.cache/huggingface/hub/models--meta-models--Muse-Glimmer-1.5-30B-NVFP4/snapshots/10be8b0abc62ea899ac715f7d9ad29517b203604/` |
| Draft checkpoint | `meta-models/Muse-Glimmer-1.5-30B-NVFP4-assistant` @ `29586efd3008f8df8f0c6fd573ec283e3cd85e43` |
| Draft size | 1.8G on disk (1.74 GiB per vLLM load log) |
| Draft cache path | `~/.cache/huggingface/hub/models--meta-models--Muse-Glimmer-1.5-30B-NVFP4-assistant/snapshots/29586efd3008f8df8f0c6fd573ec283e3cd85e43/` |

Engine identity from startup log: `vLLM 0.36.0rc1.dev265+g07131eeac`,
architecture `MuseGlimmerForConditionalGeneration`, quantization
`modelopt_mixed`. Superseded candidate note: `muse-inference` has
no Linux aarch64 wheel (PyPI x86_64/macOS only); revisit tracked
in `pc-setup:issues/4`.

## Task 1.2 — serve and smoke tests

### Exact launch (podman, loopback bind)

```
podman run --rm --name glimmer-spike \
  --device nvidia.com/gpu=all --security-opt=label=disable --ipc=host \
  -p 127.0.0.1:8100:8100 \
  -v $HOME/.cache/huggingface:/root/.cache/huggingface \
  docker.io/vllm/vllm-openai:muse-glimmer-15 \
  meta-models/Muse-Glimmer-1.5-30B-NVFP4 \
  --host 0.0.0.0 --port 8100 \
  --max-model-len 65536 --max-num-seqs 8 \
  --gpu-memory-utilization 0.4 --enable-prefix-caching \
  --enable-auto-tool-choice \
  --tool-call-parser muse --reasoning-parser muse \
  --generation-config auto \
  --limit-mm-per-prompt '{"image":0,"video":0}' \
  --speculative-config '{"method":"dflash","num_speculative_tokens":15,"model":"meta-models/Muse-Glimmer-1.5-30B-NVFP4-assistant"}'
```

Parser configuration receipt: reasoning parser `muse`, tool-call
parser `muse`, generation-config `auto` (server log confirms
sampling defaults temperature 1.0 / top_p 0.95 / top_k 64 taken
from the checkpoint). One warning at startup: reasoning token-ID
auto-initialization unavailable (parser exposes no
`reasoning_start_str`/`reasoning_end_str`) — reasoning separation
still observed in both responses below.

Startup facts (this configuration only): weights + draft loaded
16.84 GiB; available KV cache memory 38.55 GiB at 0.4 utilization;
GPU KV cache size 1,717,073 tokens at max-model-len 65,536
(≈23.5 KiB/token, BF16 KV, draft resident). This count is a
startup allocation figure, **not** a capacity acceptance result
and **not** a provider limit.

Draft activity confirmed in engine metrics during the requests
(`SpecDecoding metrics`: drafted/accepted tokens logged, mean
acceptance length 4.6–8.3 across the two requests).

### Request A — plain chat with explicit reasoning effort

Request: `POST /v1/chat/completions`, model
`meta-models/Muse-Glimmer-1.5-30B-NVFP4`, messages
`[{"role":"user","content":"What is 17 * 23? Answer with the number only."}]`,
`reasoning_effort: "low"`, `max_tokens: 512`, `stream: false`.

Result: HTTP 200. `content` = `"391"`. Reasoning separated into
`message.reasoning` (19 reasoning tokens of 30 completion tokens;
prompt 166). `finish_reason: "stop"`. **Pass.**

### Request B — structured tool call

Request: same model; user asks weather in Paris in celsius and
instructs tool use; one function tool `get_weather` with
parameters `{city: string (required), units: enum[celsius,
fahrenheit]}`; `tool_choice: "auto"`, `reasoning_effort: "low"`,
`max_tokens: 1024`.

Result: HTTP 200. `finish_reason: "tool_calls"`.
`tool_calls[0].function.name` = `get_weather`, arguments
`{"city": "Paris", "units": "celsius"}` (JSON string, schema-valid).
Reasoning separated into `message.reasoning`. **Pass.**

Environment note: an earlier malformed-schema attempt (client
error, HTTP 400) was discarded; the receipt above is the
corrected-schema request.

## Explicit non-claims

- No capacity acceptance (task 1.3 not run): the 65,536-token
  startup figure establishes neither the 1,048,576 candidate
  allowance nor any provider limit.
- No quality gate (task 1.5 not run): QG-1/QG-2/QG-3 unscored.
- Text-only serving (`--limit-mm-per-prompt` image/video 0);
  no vision claim.
- Server was stopped (`podman rm -f glimmer-spike`) after the
  tests; nothing left resident.
