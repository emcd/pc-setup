## Context

The host is a DGX Spark (NVIDIA GB10, 128 GB unified memory, ~121 GiB
visible). The Cistella seat fleet and a local inference server share
that memory. Today's local-inference footprint is one ad hoc setup:
a vLLM Docker Compose file for Nemotron-3-Nano at repo top-level
`vllm/`, a custom reasoning-parser plugin, a live copy under
`~/.config/vllm/`, and an OpenCode provider stanza pointing at
`localhost:13080`. Nothing runs by default.

Two candidate models fit this host's purpose (local agentic/coding
use from OpenCode):

- **Muse Glimmer 1.5** (Meta, 30B dense, multimodal, Apache 2.0,
  ungated): full-precision BF16 plus INT4/NVFP4 ExecuTorch
  checkpoints (~22 GiB for weights + 1M-token KV at 4-bit KV),
  DFlash-2 drafters bundled. Meta ships `muse-inference`, an
  OpenAI-shaped HTTP server (port 8000, model id `glimmer_1_5`,
  `reasoning_effort` parameter) with a `serve opencode` launcher.
- **Qwen4-35B-A3B** (Alibaba, MoE multimodal, Apache 2.0, ungated):
  canonical repo is BF16 at 113 GB — too large to co-reside with
  anything. NVIDIA publishes an NVFP4 quant; GGUF quants exist for
  llama.cpp-class runtimes.

## Goals / Non-Goals

**Goals:**

- Serve Glimmer 1.5 and Qwen4-35B-A3B locally, on demand, from
  OpenCode (host-side first; container seats only if the
  reachability spike proves a permitted loopback path, otherwise
  host-only completion).
- Support at least four concurrent activations of the resident
  model, each admitted at a candidate 1,048,576-token allowance
  and proven by test before that limit is published (KV pool
  ~32 GiB is a planning estimate at ~8 KiB/token; the mandatory
  bounds are measured bytes/token, the footprint cap, and the
  16 GiB headroom floor).
- One model resident at a time; no auto-start at login; loopback
  binding only.
- Organize all inference assets under `inference/{engines,systemd,parsers}`
  in the repo, developed live-first and synced back after verification,
  per project workflow.

**Non-Goals:**

- Vision inputs in the first iteration (Deferred, see Decisions).
- SGLang or multi-node serving; Ollama as a primary engine.
- Any change to Cistella images or seat profiles.
- LAN exposure of inference servers.
- Standing (always-on) services.

## Decisions

### Candidates, pilot promotion gates, and fallbacks

No engine is the serving default until it passes the quality and
capacity gates below. Each candidate is qualified separately;
changing engine or parser is a new qualification, never a
precision-only comparison.

Candidates (revisions recorded at pull time in the engine notes):

- **G-A (pilot, revised 2026-12-20):** vLLM dedicated image
  `vllm/vllm-openai:muse-glimmer-15` (digest recorded at pull)
  serving `meta-models/Muse-Glimmer-1.5-30B-NVFP4` (revision
  recorded at pull) with the paired DFlash-2 draft
  (`meta-models/Muse-Glimmer-1.5-30B-NVFP4-assistant`), text-only.
  Vendor basis (accessed 2026-12-20): the official vLLM recipe
  for Muse-Glimmer-1.5-30B
  (`recipes.vllm.ai/meta-models/Muse-Glimmer-1.5-30B`) lists DGX
  Spark as supported for NVFP4 with this dedicated image and its
  paired draft; Meta's Run inference docs
  (`dev.meta.ai/docs/muse-glimmer/deploy`) describe supported
  runtimes generally. An independent DGX Spark writeup
  (Classmethod, 2026-12-19, updated 2026-12-20) ran the same
  image+checkpoint on one GB10. Vendor support is not local
  serving proof on this unit — spike 1.2 decides that, and its
  receipt is retained at `evidence/glimmer-spike-1.1-1.2.md`.
  The original candidate, Meta's `muse-inference`
  engine, is **deferred**: spike 1.1 found no Linux aarch64 wheel
  (PyPI ships x86_64/macOS only, no release wheels; a source build
  needs a CUDA toolkit install plus an unproven ExecuTorch
  arm64-CUDA build). Revisit if Meta ships arm64 packaging.
- **G-B (fallback, separately qualified):** vLLM serving Glimmer BF16
  (`meta-models/Muse-Glimmer-1.5-30B`, revision recorded at pull).
  Requires its own parser spike (custom plugin likely, per the
  Nemotron precedent) and its own capacity proof.
- **Q-A (primary candidate):** vLLM serving `nvidia/Qwen4-35B-A3B-NVFP4`
  (revision recorded at pull) with the `qwen3_coder` tool parser,
  from the existing Compose pattern.
- **Q-B (fallback, separately qualified):** GGUF quant via
  llama.cpp/Ollama, with the exact quant named at pull time
  (Q8-class is in-floor; anything below is sub-floor, see below).
  SGLang is not pursued.

**Quality gate.** One representative check set, identical for every
candidate, binary pass/fail per item:

- QG-1 Tool parsing: four canned prompts (single call, parallel
  calls, enum argument, nested-object argument) — pass iff 4/4
  return structured calls with correct names and schema-valid args.
- QG-2 Coding build: implement a specified small module in a
  scratch directory — pass iff a pre-written test suite passes.
- QG-3 Repair: fix a seeded bug in a scratch repo — pass iff the
  pre-written failing tests pass and only expected files change.

Pass requires QG-1 (4/4), QG-2, and QG-3. Any failure means **no
promotion**: the candidate stays pilot-only and the fallback gets
its own spike and decision.

**Qualification receipt.** Every gate result is recorded in the
engine notes bound to the exact serving identity: container image
digest, main checkpoint revision, draft checkpoint revision
(where applicable), engine version, and parser configuration
(reasoning/tool parser names, generation-config mode, sampling
defaults). A receipt missing any binding field does not count as
qualification evidence for that candidate.

**Precision floor (fleet-wide for this proposal).** The operator
preference is 8-bit minimum, 16-bit preferred, and it applies to
every candidate for either model — Glimmer and Qwen alike.
Sub-floor candidates are pilot-only under an explicit
operator-approved exception: G-A NVFP4 and Q-A NVFP4 both sit
under the floor, as would any sub-Q8 GGUF fallback. Passing the
quality gate does **not** by itself waive the floor. Promoting a
sub-floor candidate to the serving default requires passing both
gates plus re-approval of the exception at promotion time;
otherwise an in-floor candidate (BF16, FP8-class, or Q8-class
GGUF) must pass the same gates. NVFP4 is documented SM120-only;
GB10 is CC 12.1; NVFP4 support on GB10 is covered by the
vLLM recipe's DGX Spark listing for the dedicated image.

Alternative considered: Ollama for both models. Rejected as
primary (GGUF path unverified for Glimmer); retained as Q-B.

### Vision deferred

`muse-inference` documents a one-image-per-conversation constraint
(subsequent images require dropping earlier `image_url` parts),
which conflicts with screenshot-iterate agent workflows, and the
vision variants are INT4/NVFP4-only. Text serving ships first;
vision is re-evaluated after the text pilot with its own spike.

### Capacity proof is per candidate, with headroom as a gate

Capacity is measured separately for every engine+checkpoint
candidate (and again for any promoted fallback); measurements from
one model never size another. Startup KV figures and process RSS
alone do not establish capacity — the acceptance test is combined
behavior:

- **Candidate allowance vs. proven limit:** the candidate
  per-session allowance is 1,048,576 tokens inclusive of prompt
  and generated-token reservation (admission requires
  prompt + reserved output ≤ allowance). Admission at that
  allowance is **not** proof: the proven limit is established
  only by the acceptance test below, and provider
  `limit.context` SHALL be set to the proven limit, never to the
  candidate allowance ahead of proof. A reduced proven limit is
  published only with an operator-approved scope change recorded
  at promotion.
- **Acceptance test (resident-at-limit evidence):** four distinct
  overlapping sessions are each filled to the full candidate
  allowance *inside* the allowance: prompt = allowance − R
  tokens (R = reserved output, e.g. 16,384), then the session
  generates up to R tokens whose final segment is the
  continuation + recall probe. Resident-at-limit is observed at
  peak occupancy (prompt + generated = allowance) — no tokens
  beyond the allowance are needed or permitted. Proof requires
  all of: (a) engine KV residency accounting showing the four
  sessions simultaneously resident at allowance (occupancy
  metrics/logs), (b) zero evictions/preemptions in engine
  logs/metrics during the test, and (c) the in-reserve
  continuation + recall probe answered correctly by each
  session. **Either** mandatory evidence source being
  unavailable — residency accounting **or** eviction/preemption
  counters — leaves the residency claim **unproven** at that
  value. The only fallback claim then available is a
  *behaviorally sustained limit* (completion + recall evidence
  alone), published solely under a recorded operator-approved
  scope decision and never described as resident-at-limit proof.
  Admission arithmetic alone never establishes any limit.
- **How quantities are read:** resident tokens per session from
  engine-reported usage cross-checked against engine KV occupancy
  (mandatory evidence per above, not optional); footprint from
  the unit cgroup's `memory.current`/`MemoryPeak`; headroom from
  the minimum `MemAvailable` in `/proc/meminfo` sampled during
  the test. All readings recorded in the engine notes.
- **Footprint cap (named and bound before the pilot):** total
  inference footprint per resident model (weights + KV + buffers)
  is capped at **64 GiB**, bound by the PC Setup Owner in the unit
  seeds (`MemoryMax=64G` on every model unit, plus engine-side KV
  pool sizing to fit beneath it) before any pilot run; the
  operator approves the cap value when authorizing pilot live
  work. Bytes/token is a measurement feeding pool sizing, not
  itself a cap. Exceeding the cap (including a `MemoryMax` kill)
  is a missed bound. The ~32 GiB KV pool remains a planning
  estimate only.
- **Named load and headroom:** the test runs with the production
  seat fleet at its normal complement (no bundles downed unless
  the operator directs it and the deviation is recorded). During
  the test the system SHALL retain at least 16 GiB available
  memory outside the inference footprint.
- **Missed bound = block.** If the test misses any bound,
  promotion and provider-limit setting stop. Resizing (fewer or
  shorter activations, or explicitly downing named bundles)
  proceeds only as an operator-approved scope change.

### Lifecycle: stop-before-load contract, including legacy Nemotron

`Conflicts=` alone only orders a stop job, and declaring `After=`
in both directions would be a circular ordering dependency. The
serialized handoff is an **admission wrapper**: every model unit's
`ExecStart` runs a shared wrapper script that first takes an
exclusive `flock` on `$XDG_RUNTIME_DIR/inference-admission.lock`
(held on an inherited fd for the engine's lifetime, released only
when the engine exits), then re-checks the release predicates,
then `exec`s the engine. A merely shared predicate script cannot
serialize two overlapping starts (both could poll, pass, and load);
the lock is the admission mechanism, and predicates are
re-evaluated only after lock acquisition.

The wait is bounded **once, where it runs**: the wrapper computes
a single absolute monotonic deadline (120s from wrapper start)
spanning lock acquisition *and* predicate polling — no per-phase
resets, and retries within an attempt do not renew it. On expiry
the wrapper exits `75` (`EX_TEMPFAIL`, typed admission refusal)
**before** exec-ing any engine; the unit declares
`RestartPreventExitStatus=75` so an admission refusal fails
closed instead of auto-restarting into a fresh deadline.
`TimeoutStartSec` is set to `0` (disabled): units are
`Type=simple`, which systemd considers started at spawn, so
systemd's start timer must not be the (misleading) bound — the
wrapper deadline is authoritative. Overlapping starts/restarts
yield exactly one load or a bounded typed refusal, never two
loads. Because the wrapper `exec`s the engine (or the foreground
`podman run` client), the lock fd is inherited for the whole
engine/container lifetime, not just the launcher's; task 4.2
verifies lock contention during serving, release on exit, and
that cgroup `MemoryMax` accounting covers the container's engine
processes.

Release and headroom are **separate predicates** (an earlier draft
conflated them):

1. *Predecessor released* (predecessor-specific signal): every
   other model unit is inactive, its cgroup is gone or empty
   (`memory.current` near zero, no PIDs in `cgroup.procs`), and no
   predecessor engine process or container remains
   (`podman container exists` false). This, not global
   `MemAvailable`, is the evidence its allocation was released.
2. *Headroom* (capacity gate, not release evidence): host
   `MemAvailable` at or above the 16 GiB floor before weights load.

The wrapper polls predicates 1-2 (2s interval) until its single
absolute deadline; on expiry it refuses (exit 75) before loading
rather than loading alongside. Units declare pairwise `Conflicts=` (no
`After=` between them), which makes systemd stop the predecessor
when a new unit starts; admission (lock + predicates) then gates
weights load. Container-based units follow
the `comfyui.service` precedent: `ExecStartPre=-podman rm -f <name>`
clears Created-state wedges and the run uses `--rm`, so a failed
or restarted unit never leaves a stale container behind.
`Restart=on-failure` with `RestartSec=` applies, but a restart
still passes through admission (lock + predicates).

The legacy Nemotron route becomes a third managed unit,
`vllm-nemotron.service` (podman-run style, same admission wrapper
and `Conflicts=` set), so starts are interlocked in **both**
directions through supported routes. The migrated Compose file
remains as seed/reference only, with its port corrected to
`127.0.0.1:13080:8000` (the checked-in legacy `13080:8000` has no
host bind and is **not** loopback evidence). Running legacy
weights by bypassing the unit (raw `podman compose up`) is
outside the supported contract and voids the one-resident
guarantee; that exception is not operator-approved by this
proposal.

Previous sketch ("`Conflicts=` + `After=` between them") is
superseded by this section.

### Storage on XDG paths; no HF token initially

vLLM weights stay in the existing `~/.cache/huggingface` mount.
Glimmer NVFP4 weights and draft download into the same HF cache
(vLLM) — no separate checkpoint tree. (`muse-inference`'s own
cache path is deferred work, tracked in pc-setup:issues/4.) If Ollama is ever introduced,
`OLLAMA_MODELS=%h/.local/share/ollama/models` keeps it XDG-clean.
Both model repos are ungated Apache-2.0 and prior anonymous
downloads worked, so no token ships initially; when one is needed
it follows the existing pattern:
`~/.config/SECRET-VARIABLES/huggingface.env` (0600) loaded via
`EnvironmentFile=` in the unit, never committed.

### OpenCode integration in two steps

Host-side: provider stanza in the existing
`@ai-sdk/openai-compatible` pattern (verify against the installed
OpenCode version's schema — current docs show a newer
`providers`/`package` spelling; do not churn working config
without checking). Per-model `limit.context`/`output` set from
measured engine maxima, `capabilities.tools: true`.

Seat-side: Cistella containers run rootless Podman; host loopback
is not directly reachable from container network namespaces. The
spike is **fail-closed**: it must produce a successful completion
request from an authorized disposable seat-like fixture (a
throwaway container in the supported network mode — no production
seat changes) **and** listener evidence (`ss -ltnp` showing
loopback-only binds). Name resolution alone (`ping`/`getent`)
does not prove reachability of a loopback service. If no
permitted loopback path is proven, this change completes
**host-only**: no seat provider stanza is written, and seat
integration is deferred to a follow-up change. Any live
Podman/systemd spike work requires separate operator
authorization; approving this proposal does not authorize it.

## Risks / Trade-offs

- [KV bytes/token estimates are wrong] → Measure at pilot startup
  (vLLM reports KV pool size and capacity at startup) and resize
  the pool before setting provider limits.
- [NVFP4 Glimmer quality insufficient] → No promotion (quality
  gate binds). vLLM BF16 fallback proceeds only as a separately
  qualified candidate (own parser spike, own capacity proof,
  own decision), accepting the larger memory cost.
- [Capacity bound missed] → Promotion blocks. Operator-approved
  scope change (smaller allowance or named bundles downed) is
  required before provider limits are set; never silently shrink.
- [Seat→host reachability fails] → Fail-closed: change completes
  host-only with no seat stanza; seat integration deferred to a
  follow-up change.
- [Local model starves the seat fleet] → On-demand units,
  stop-before-load mutual exclusion, the ≥16 GiB headroom gate
  under the named fleet load, and an explicit total-footprint
  budget; operator can down bundles to enlarge it.
- [Deep links to vendor tooling churn] → The dedicated
  `muse-glimmer-15` image is new; pin it by digest in configs and
  keep unit `ExecStart` explicit so upgrades are deliberate.
- [Parser gaps for Qwen4-35B reasoning/tool formats] → Reuse the
  Nemotron custom-plugin pattern under `inference/parsers/` if
  stock parsers mis-split reasoning.

## Migration Plan

1. Spikes first, live-only, no repo reorganization yet (each under
   its own operator authorization): record candidate revisions;
   pull the vLLM muse-glimmer-15 image + NVFP4 checkpoint and smoke-test serve; run the
   quality gate (QG-1..3); per-candidate capacity acceptance
   (four overlapping sessions at the candidate allowance driven
   to full resident allowance with residency/eviction evidence,
   under the named fleet load with the headroom gate); seat→host reachability probe
   from a disposable fixture with listener evidence.
2. `git mv vllm/ inference/engines/vllm/` (and reasoning parsers to
   `inference/parsers/`); re-point live copies under
   `~/.config/vllm/`; bind the migrated Nemotron Compose port to
   `127.0.0.1`; verify the Nemotron path still comes up.
3. Add engine configs (Glimmer vLLM NVFP4 compose + unit, Qwen4 vLLM
   compose — sized from Qwen's own capacity spike, never
   Glimmer's), systemd units with the lifecycle guards, and
   OpenCode provider stanzas live-first; sync seeds back after
   each verifies. Seat stanza only if the spike passed.
4. Rollback restores named live files: remove/disable
   `~/.config/systemd/user/muse-glimmer.service`,
   `vllm-qwen4.service`, and `vllm-nemotron.service`; restore the
   prior provider block in `~/.config/opencode/opencode.jsonc`; restore the prior
   `~/.config/vllm/` layout and Compose port binding; rename
   `inference/` back to `vllm/`. Model caches are left in place
   (re-downloadable, ~tens of GB) unless the operator directs
   their removal.

## Open Questions

- GB10 (CC 12.1) vs. NVFP4's documented SM120 target — resolved
  for smoke purposes by the retained local receipt
  (`evidence/glimmer-spike-1.1-1.2.md`, 2026-12-20: NVFP4+draft
  served, chat and structured tool call passed on this unit).
  Capacity (1.3) and quality (1.5) remain unproven.
- Does vLLM serve Qwen4-35B-A3B NVFP4 with the `qwen3_coder` tool
  parser and a stock reasoning parser, or is a custom plugin
  needed?
- How does the Glimmer vLLM image expose per-session KV residency
  and eviction/preemption counters under concurrent sessions
  (needed by the capacity acceptance evidence)?
- Does the installed OpenCode version accept the current docs'
  `providers`/`package` schema, or must the repo's existing
  `provider`/`npm` form be kept?
