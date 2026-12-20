## 1. Spikes (live-only, before any reorganization)

- [x] 1.1 Pull the vLLM dedicated image `vllm/vllm-openai:muse-glimmer-15` (record digest) and the Glimmer NVFP4 checkpoint plus DFlash-2 draft (`meta-models/Muse-Glimmer-1.5-30B-NVFP4`, `-NVFP4-assistant`; record revisions, sizes, cache paths). (`muse-inference` deferred: no Linux aarch64 wheel exists — spike finding 2026-12-20.) Receipt: `evidence/glimmer-spike-1.1-1.2.md`.
- [x] 1.2 Serve Glimmer locally via the dedicated vLLM image; smoke-test `/v1/chat/completions` (plain chat, `reasoning_effort`, structured tool call); record parser flags used (`muse` vs `muse_glimmer`) and startup KV capacity figures. Receipt: `evidence/glimmer-spike-1.1-1.2.md`.
- [ ] 1.3 Glimmer capacity acceptance: admit four distinct overlapping sessions at the 1,048,576-token candidate allowance; fill each prompt to allowance minus reserved output R, then generate up to R tokens ending with the continuation + recall probe so peak residency equals the allowance with no tokens beyond it; require engine residency accounting, zero evictions/preemptions, and correct in-reserve probes; record KV bytes/token, cgroup footprint against the 64 GiB cap, and minimum sampled `MemAvailable` headroom — absence of either residency or eviction evidence leaves the limit unproven (behaviorally-sustained fallback only, under recorded operator scope decision)
- [ ] 1.4 Seat→host reachability spike (fail-closed): from an authorized disposable seat-like fixture in the supported network mode, prove a successful completion request to a loopback-bound host server plus loopback-only listener evidence (`ss -ltnp`); if unproven, record host-only completion and defer seat integration
- [ ] 1.5 Quality gate under the NVFP4 pilot exception: QG-1 tool parsing 4/4 structured, QG-2 coding build test suite passes, QG-3 seeded-bug repair passes with only expected files changed; any failure means no promotion and the BF16 fallback requires its own spike and decision

## 2. Repository reorganization

- [ ] 2.1 `git mv vllm/ inference/engines/vllm/` and move reasoning parsers under `inference/parsers/`; update in-repo references
- [ ] 2.2 Re-point live copies under `~/.config/vllm/` to the new layout (single-file installs, live first), bind the migrated Nemotron Compose port to `127.0.0.1:13080:8000`, and verify the Nemotron path still comes up loopback-only with its parser loaded

## 3. Engine configurations

- [ ] 3.1 Add the Glimmer vLLM engine definition and checkpoint/image pins under `inference/engines/vllm/`
- [ ] 3.2 Qwen capacity spike: pull `nvidia/Qwen4-35B-A3B-NVFP4` (record revision; sub-floor pilot under the precision exception), serve with vLLM, and run Qwen's own resident-at-limit four-session acceptance (residency accounting, zero evictions/preemptions, continuation + recall per session) under the named fleet load, the 64 GiB footprint cap, and the headroom gate — proven from Qwen measurements only, never Glimmer's
- [ ] 3.3 Add the Qwen4-35B-A3B vLLM Compose file (NVFP4 checkpoint, tool-call parser, context/num-seqs sizing from task 3.2) under `inference/engines/vllm/docker/`
- [ ] 3.4 Add or adapt reasoning/tool parser plugins under `inference/parsers/` if stock parsers mis-split either model

## 4. Systemd user services

- [ ] 4.1 Write `muse-glimmer.service`, `vllm-qwen4.service`, and `vllm-nemotron.service` seeds under `inference/systemd/`: loopback bind, `Restart=on-failure`, no `WantedBy=default.target`, pairwise `Conflicts=` only (no mutual `After=`), `MemoryMax=64G` footprint cap, plus a shared admission wrapper as `ExecStart` that takes an exclusive `flock` held across the engine lifetime, then polls predecessor-specific release (other units inactive, cgroups empty, no process/container) plus the separate 16 GiB `MemAvailable` headroom predicate — all under one absolute monotonic wrapper deadline (no per-phase resets) ending in typed exit 75 on expiry, `RestartPreventExitStatus=75`, `TimeoutStartSec=0` (wrapper deadline authoritative for `Type=simple`); container units clean stale containers pre-start and run `--rm`
- [ ] 4.2 Deploy units live to `~/.config/systemd/user/`, daemon-reload, and verify both directions: stop-before-load with predecessor-release evidence (cgroup empty, process/container gone) for every ordered pair including Nemotron, single-deadline typed refusal (exit 75, no auto-restart renewal) while a predecessor will not die, clean restart recovery, overlapping concurrent starts/restarts yielding exactly one load or a bounded typed refusal — never two concurrent loads — and lock/resource accounting covering the engine/container lifetime (lock held while serving, released on exit; cgroup `MemoryMax` covers container engine processes)

## 5. OpenCode integration

- [ ] 5.1 Verify the installed OpenCode's provider schema (`provider`/`npm` vs `providers`/`package`) and add host-side stanzas for both models with measured limits
- [ ] 5.2 Seat-side provider configuration only if spike 1.4 proved a permitted loopback path; otherwise record host-only completion and defer seat integration to a follow-up change (no seat stanza)
- [ ] 5.3 Run a host OpenCode coding task against each promoted candidate, plus a container-seat task if 5.2 applied, including the four-concurrent-activation acceptance re-check per candidate

## 6. Documentation

- [ ] 6.1 Record measured KV bytes/token, resident-memory figures, and the NVFP4-vs-BF16 decision in `inference/engines/` README notes, with qualification receipts bound to image digest, main + draft checkpoint revisions, engine version, and parser configuration
- [ ] 6.2 Update the root README's local-inference section (engines, units, storage layout, how to start/stop models)
