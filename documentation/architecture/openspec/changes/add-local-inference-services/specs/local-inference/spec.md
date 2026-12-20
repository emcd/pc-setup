## ADDED Requirements

### Requirement: On-demand local inference services
The host SHALL provide systemd user services that serve local models
on demand. No inference service SHALL start automatically at login,
and at most one model SHALL be resident at a time.

#### Scenario: Start a model service manually
- **WHEN** the operator starts a model unit (e.g. `muse-glimmer.service`)
- **THEN** the engine starts, binds loopback only, and serves its model over an OpenAI-shaped HTTP API

#### Scenario: Mutual exclusion of resident models
- **WHEN** a second model unit is started while another is active
- **THEN** the first is stopped and confirmed terminated (see the lifecycle requirement) before the second loads weights

### Requirement: Glimmer serving candidates and promotion gate
Muse Glimmer 1.5 SHALL be piloted on the vLLM dedicated
`muse-glimmer-15` image serving the NVFP4 checkpoint
(`meta-models/Muse-Glimmer-1.5-30B-NVFP4`, revision recorded at
pull), text-only with DFlash-2. (Meta's `muse-inference` engine
is deferred: it ships no Linux aarch64 packaging.) NVFP4 is a
bounded feasibility pilot
under an operator-approved exception to the 8-bit precision floor;
promotion to the serving default SHALL require passing the quality
gate (structured tool parsing 4/4, coding build, bug repair — all
binary criteria) and the capacity gate, plus re-approval of the
NVFP4 exception. On gate failure there SHALL be no promotion. A
fallback engine (e.g. vLLM BF16) SHALL be qualified separately
against the same gates and SHALL NOT be treated as a
precision-only variation of the pilot candidate.

#### Scenario: Chat and tool-call smoke test
- **WHEN** a chat completion with a tool definition is sent to the running Glimmer server
- **THEN** the response is a well-formed assistant message and tool calls parse into structured function calls

#### Scenario: Failed gate blocks promotion
- **WHEN** the pilot candidate fails any quality-gate item
- **THEN** it remains pilot-only and no serving default or provider limits are set from it

### Requirement: Qwen serving via vLLM
Qwen4-35B-A3B SHALL be servable via vLLM from a quantized
checkpoint using the repository Compose pattern, with tool calling
enabled through the appropriate tool-call parser. The NVFP4
candidate is sub-floor and pilot-only under the precision-floor
requirement. Qwen capacity
and quality SHALL be proven by Qwen's own measurements, never
derived from another model's spike. A GGUF/llama.cpp fallback, if
used, SHALL be qualified separately against the same gates.

#### Scenario: Qwen tool-call smoke test
- **WHEN** a chat completion with a tool definition is sent to the running Qwen server
- **THEN** tool calls are returned as structured function calls, not raw text

### Requirement: Context and activation budget
Each promoted candidate SHALL admit sessions against a candidate
per-session allowance of 1,048,576 tokens inclusive of prompt and
generated-token reservation. The proven per-session limit SHALL be
established only by resident-at-limit evidence: four distinct
overlapping sessions driven to the full candidate allowance of
resident tokens concurrently (prompt = allowance minus reserved
output R; each session then generates up to R tokens ending with
its continuation + recall probe, so peak residency equals the
allowance with no tokens beyond it), with engine residency
accounting shown, zero evictions/preemptions in engine logs or
metrics, and the in-reserve probe answered correctly. Absence of
either mandatory evidence source (residency accounting or
eviction/preemption counters) SHALL leave the residency claim
unproven at that value; any lower published limit from
completion-plus-recall evidence alone SHALL be recorded as a
behaviorally sustained limit under an operator-approved scope
decision, never as resident-at-limit proof. Admission arithmetic
alone SHALL NOT establish a proven limit. Provider context limits
SHALL be set to the proven limit. Total inference footprint per
resident model SHALL be capped at 64 GiB, bound in the unit seeds
(`MemoryMax=` plus engine KV sizing) by the PC Setup Owner before
any pilot run and approved by the operator when pilot live work
is authorized. The acceptance test SHALL run with the production
seat fleet at its normal complement, read resident tokens from
engine usage cross-checked against KV occupancy, read footprint
from unit cgroup memory, and retain at least 16 GiB host headroom
(minimum sampled `MemAvailable`) throughout. A missed bound SHALL
block promotion and provider-limit setting. The ~32 GiB KV pool
is a planning estimate, not a normative cap.

#### Scenario: Concurrent long-context activations
- **WHEN** four concurrent sessions each sustain the full 1,048,576-token allowance resident concurrently with zero evictions/preemptions
- **THEN** the proven limit of 1,048,576 is established, footprint stays under the 64 GiB cap, and the headroom floor holds

#### Scenario: Unproven limit falls back explicitly
- **WHEN** the engine cannot expose either residency accounting or eviction/preemption counters at the candidate allowance
- **THEN** the candidate limit is recorded unproven and any published limit is a behaviorally sustained limit under a recorded operator scope decision, not resident-at-limit proof

#### Scenario: Missed capacity bound blocks
- **WHEN** the four-session test breaches the memory bound or the headroom floor
- **THEN** promotion stops and no provider limits are published from that candidate

### Requirement: Repository and live storage layout
Inference assets SHALL live under `inference/{engines,systemd,parsers}`
in the repository. Live weights and checkpoints SHALL reside under
XDG/Hugging Face locations (`~/.cache/huggingface`,
`~/.local/share/…`), never in the repository tree.

#### Scenario: Legacy vLLM assets migrated
- **WHEN** the change lands
- **THEN** the former top-level `vllm/` tree exists only under `inference/engines/vllm/`, and the live Nemotron configuration still loads its reasoning parser from the migrated path

### Requirement: Secrets handling
No credentials SHALL be committed. If a Hugging Face token becomes
necessary, it SHALL be stored under `~/.config/SECRET-VARIABLES/`
(0600) and injected via systemd `EnvironmentFile=`.

#### Scenario: Token introduced later
- **WHEN** a gated download or rate limit makes a token necessary
- **THEN** the token is added to a `SECRET-VARIABLES` env file and referenced by the unit, with no repository change carrying the secret

### Requirement: Lifecycle stop-before-load contract
Starting any model unit SHALL serialize through a single
admission mechanism (an exclusive lock held across the engine's
lifetime by a shared wrapper) and SHALL first stop the previously
resident model and confirm predecessor-specific release —
predecessor unit inactive, its cgroup gone or empty, and no
engine process or container remaining — before loading weights.
The wait SHALL be bounded by a single absolute deadline inside
the admission wrapper spanning lock acquisition and predicate
checks (no per-phase resets, no renewal within an attempt);
expiry SHALL refuse the start (exit 75) before any load, and
admission refusals SHALL NOT auto-restart into a fresh deadline.
Host available memory SHALL be a separate headroom predicate and
SHALL NOT by itself claim predecessor release. A bounded wait
SHALL abort the start (typed refusal) rather than load alongside,
so overlapping starts/restarts yield exactly one load or a
bounded refusal, never two concurrent loads. Ordering SHALL be
acyclic: pairwise `Conflicts=` plus the admission wrapper, never
mutual `After=`. The legacy Nemotron route SHALL participate as a
managed unit under the same admission in both directions; its
Compose file remains seed/reference only, with the port bound to
loopback. Container units SHALL clean stale containers on start
so failed or restarted units leave no wedged container behind.

#### Scenario: Switch resident model
- **WHEN** the operator starts the second model unit while the first is running
- **THEN** the first unit is inactive with cgroup empty and no process/container remaining before the second loads weights

#### Scenario: Overlapping starts serialize
- **WHEN** two model units are started (or one restarted) concurrently
- **THEN** exactly one engine load proceeds under the admission lock and the other waits for release or receives a bounded typed refusal — never two concurrent loads

#### Scenario: Legacy route interlocked both ways
- **WHEN** any managed route (including Nemotron) is started while another is resident
- **THEN** the resident route is stopped and confirmed released first, or the start aborts on guard timeout without loading alongside

### Requirement: Precision floor (fleet-wide)
The 8-bit minimum weight-precision floor SHALL apply to every
candidate for either model. Sub-floor candidates (INT4, NVFP4,
sub-Q8 GGUF) SHALL be pilot-only under an explicit
operator-approved exception; passing quality or capacity gates
SHALL NOT by itself waive the floor. Promotion of a sub-floor
candidate SHALL require re-approval of the exception at promotion
time; otherwise an in-floor candidate (BF16, FP8-class, Q8-class)
must pass the same gates.

#### Scenario: Quality pass does not waive the floor
- **WHEN** a sub-floor pilot candidate passes every quality and capacity gate
- **THEN** it remains pilot-only until the operator re-approves the precision exception for promotion

### Requirement: OpenCode integration
OpenCode SHALL be able to select each promoted local model through
a provider stanza whose context/output limits reflect measured
engine maxima. Host-side use SHALL work over loopback. Seat-side
(container) use SHALL be added only when a disposable seat-like
fixture proves a successful request over the supported network
mode with loopback-only listeners; otherwise the change SHALL
complete host-only with no seat stanza written.

#### Scenario: Host OpenCode session on a local model
- **WHEN** OpenCode is launched with a local model selected on the host
- **THEN** a coding task completes tool calls against the local server

#### Scenario: Container seat reaches the host server
- **WHEN** the reachability spike passes with a disposable fixture
- **THEN** a completion request from inside the fixture succeeds via the supported gateway path, and host listeners verify as loopback-only

#### Scenario: Spike fails closed to host-only
- **WHEN** no permitted loopback path is proven
- **THEN** the change completes host-side only and seat integration is deferred to a follow-up change
