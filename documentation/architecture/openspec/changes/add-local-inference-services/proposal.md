## Why

Muse Glimmer 1.5 (30B dense, agentic/coding) and Qwen4-35B-A3B (MoE) are
now locally deployable at useful precision and context, but this host's
only local-inference setup is the ad hoc Nemotron vLLM experiment under
a top-level `vllm/` directory. We want first-class, on-demand local
model serving on the DGX Spark (GB10, 128 GB unified memory) that
OpenCode seats — host-side and inside Cistella containers — can use,
without a standing memory reservation against the seat fleet.

## What Changes

- Reorganize the repository's inference assets from top-level `vllm/`
  into `inference/{engines,systemd,parsers}` (vLLM compose files under
  `inference/engines/vllm/`), migrating the live copies deployed under
  `~/.config/vllm/` in the same change.
- Add a Muse Glimmer 1.5 serving path via the dedicated vLLM
  `muse-glimmer-15` image serving the NVFP4 checkpoint with the
  DFlash-2 draft (Meta's `muse-inference` engine deferred: it
  ships no Linux aarch64 packaging), piloted before committing
  to it.
- Add a Qwen4-35B-A3B serving path via vLLM using a quantized
  checkpoint (the canonical BF16 repo is 113 GB and cannot co-reside
  with anything else on this host).
- Add on-demand systemd user services, one per engine+model, with
  one-model-resident-at-a-time exclusion and no auto-start at login.
- Standardize live model storage on XDG/HF locations
  (`~/.cache/huggingface`, `~/.local/share/…`) and reuse the existing
  `~/.config/SECRET-VARIABLES` pattern if a Hugging Face token is
  needed later (not required initially: both model repos are ungated).
- Integrate with OpenCode: provider stanzas for host-side use;
  seat-side (container) integration only if the reachability
  spike proves a permitted loopback path — otherwise this change
  completes host-only and seat integration is deferred.
- Budget KV cache for at least four concurrent activations at a
  candidate 1,048,576-token allowance each (proven limit set by
  test, not assumed; ~32 GiB pool is the planning estimate,
  mandatory bounds are measured bytes/token and host headroom).
- Vision inputs for Glimmer are explicitly deferred: the
  `muse-inference` vision path carries a one-image-per-conversation
  constraint that needs its own evaluation, and the precision
  preference (8-bit minimum, 16-bit preferred) conflicts with the
  INT4/NVFP4 vision variants. Text serving comes first.

## Capabilities

### New Capabilities
- `local-inference`: On-demand local LLM serving on this host —
  engine configuration, model storage, systemd user services,
  memory/context budgeting, and OpenCode integration for host and
  container seats.

### Modified Capabilities
- (none)

## Impact

- Repository: `vllm/` tree moves under `inference/`; new engine,
  systemd, and parser assets; OpenCode provider configuration seeds.
- Live host state: `~/.config/vllm/` deployed copies re-pointed;
  new systemd user units; model downloads into HF/XDG caches
  (tens of GB).
- Memory: a resident local model competes with the Cistella seat
  fleet for the GB10's unified memory; services are therefore
  on-demand and mutually exclusive. No changes to Cistella images
  or seat profiles are required for host-side use; seat-side use
  depends on the reachability spike outcome.
- No network exposure change by default: servers bind loopback;
  container reachability goes through Podman's host gateway, not
  LAN interfaces.
