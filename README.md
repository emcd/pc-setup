# pc-setup

Configuration and maintenance workspace for PC installations.

## Bootstrap

- Full workstation bootstrap (Ubuntu): `bash ~/src/pc-setup/ubuntu.bash`
- Canonical agent harness/CLI installer: `bash ./scripts/install-agent-harnesses`
- Terminal font and glyph fallback installer: `bash ./scripts/deploy-terminal-font-config`
- Agentmux host config backup and deploy: `bash ./scripts/deploy-agentmux-host-config`
- Ghostty terminal emulator installation: `bash ./scripts/install-ghostty`
- Antigravity CLI status line (other hosts): `bash ./scripts/install-antigravity-statusline`
- Rootless Podman prerequisite validation: `bash ./scripts/validate-rootless-podman`
- Cistella profile mount sources: `bash ./scripts/provision-cistella-mount-sources`
- Cistella profile backup and deploy: `bash ./scripts/deploy-cistella-profiles`
- Cistella images: `bash ./scripts/build-image [base|opencode|codex|muse|opencode-pandoc|opencode-litrpg|opencode-aiwb|antigravity]` then
  `bash ./scripts/validate-image [base|opencode|codex|muse|opencode-pandoc|opencode-litrpg|opencode-aiwb|antigravity]`. No argument builds the
  shared base from cache, then the OpenCode image. `--no-cache` applies only
  to the named image. After a shared pin change, rebuild `base`, then each
  harness. Tags: `cistella/base:local`, `cistella/opencode:local`,
  `cistella/codex:local`, `cistella/muse:local`,
  `cistella/opencode-pandoc:local`, `cistella/opencode-litrpg:local`,
  `cistella/opencode-aiwb:local`, `cistella/antigravity:local`. Composed finals build `FROM` base plus
  declared source fragments: pandoc carries documents, litrpg adds
  browser-runtime and comfy tools, aiwb carries browser-runtime libraries
  for headless Chromium (playwright MCP) with no documents payload,
  antigravity carries the verified `agy` binary with no documents payload. A new
  final needs a first standalone build plus validation before refresh
  manages its lane; rollout is manual (seat recreation through the
  coordinator).

## Image Refresh

`scripts/refresh-images` owns the refresh policy (`todos/images/1`):
auto-tracked pins are the OpenCode npm channel (the `latest` dist-tag of
`@opencode/cli`, with each platform tarball resolved from the npm
registry and hashed), Codex GitHub releases, the Muse
`muse-stable` channel (version plus manifest checksums; nothing is
pulled to check), Debian/Rust base digests (remote manifest lookup;
nothing is pulled to check), PyPI distributions (`emcd-agents`,
`hatch`, `pre-commit`, `copier`), and crates.io crates (`agentmux`,
`nbspec`, `nb-mcp-server`, `linecheck`).
PyPI stable tracks the highest eligible stable proven from the release
list (non-dev, non-yanked with files), never bare `info.version`;
`emcd-agents` tracks the highest non-dev, non-yanked release by PEP 440
ordering. Crates use SemVer-correct numeric ranking with prereleases
excluded (PEP 440 misreads tags like `1.2.3-1`). `PRE_COMMIT_VERSION` and
the lane image's `PANDOC_VERSION` are on the notify-only HOLD list
(reported every run, never bumped): pre-commit bumps must coordinate
`.pre-commit-config.yaml` updates across projects, and the pandoc pin
follows the 3.1 series by explicit both-teams decision.
`OPENCODE_VERSION` is likewise held at 2.6.7 (notify-only, never
bumped) pending the fix release for the 2.7.0 drain-session SQLite
insert failures; lifting the hold is a deliberate policy change.

- `refresh-images check` — report drift. Exit `0` clean and converged,
  `1` completed check that found work to do or state unknown (upstream
  drift, stale images, skipped tracks, or any combination), `2`
  operational error (network, parse, registry, lock refusal). `1` is
  reserved for completed checks; failures never masquerade as drift. The
  flaky Codex endpoint gets two retries, then its track is skipped with a
  visible notice (pins untouched) instead of failing the run. Check is
  strictly read-only: it never writes pins, tags, builds, or runs,
  even when images are stale — that is what `--apply` is for.
- `refresh-images --apply` — snapshot pins, bump them, preserve `:previous`
  tags, rebuild stale images `--no-cache` in dependency order (base,
  then independent finals; no lane builds FROM another lane), validate
  each. Staleness comes from a `pc-setup.refresh-pins` label stamped at
  build time covering each image's pins *and* Containerfile plus every
  consumed fragment source file, so recipe-only changes mark consumers
  and their image descendants stale (never unrelated siblings) and
  retry after a failure (or apply after a rollback)
  converges instead of exiting clean. Shared pins are duplicated into
  every consuming final's `pins.sh`; discovery rewrites all owners
  atomically before any build. Any build/validate failure restores
  exact pin bytes plus tags (the affected closure) and exits `2`. Concurrent runs are serialized
  with a lock file; a second mutator is refused, never queued.
- `refresh-images --rollback [target]` — re-tag `:previous` over `:local`
  (images only; revert pins with `git`). Preflights every selected
  `:previous` before changing any tag.

Rollout is always manual: after `:local` moves, recreate seats through the
coordinator. `scripts/test-refresh-images` covers the failure paths with
stubbed `curl`/`podman` (exit contract, pin/tag restoration, retry
convergence, lock contention, rollback preflight).

### Daily refresh timer

`refresh-cistella-images.service` runs `refresh-images --apply` once a
day (`refresh-cistella-images.timer`, `OnCalendar=daily`,
`Persistent=true`); both ship in `configuration/systemd/user/` and
deploy with `scripts/deploy-agentmux-host-config`, but enabling the
timer is an explicit operator action
(`systemctl --user enable --now refresh-cistella-images.timer`).
The policy needs no timer-specific logic: `--apply` auto-applies
everything except the notify-only HOLD list, and anything held still
needs operator approval before it moves. Two obligations stay manual:
committing the applied pin changes (`git diff`, review, commit — the
timer never commits) and recreating seats through the coordinator.
Inspect runs with `journalctl --user -u refresh-cistella-images.service`.

The canonical installer is the shared target for global agent CLI installation
and is intended to avoid duplicated installer logic across repositories.

## Rootless Podman

`ubuntu.bash` installs Podman with the `uidmap`, `slirp4netns`, and
`fuse-overlayfs` helpers required for rootless containers, then validates the
subordinate UID/GID ranges, rootless mode, cgroup v2, overlay storage, and
netavark networking. It creates and validates `~/.config/containers/systemd/`
for future rootless Quadlet units. It also installs `crun` beside `runc` and
pins the rootless default runtime to `runc`. Select crun with
`--runtime crun`.

Use `--userns=keep-id` for agent containers that bind-mount host worktrees.
Ubuntu uses AppArmor; do not apply SELinux-specific `:z` or `:Z` volume labels.
The Cistella project owns container driver profiles and transport validation.

Cistella fail-closes when a profile `host-source` is missing. Until Cistella
grows an opt-in create flag, PC Setup pre-creates those directories.
Container-owned state follows the in-container taxonomy: host
`<type>/cistella/in-container` maps wholesale to guest `<type>`, so seat
state never shadows same-named host state and per-tool directories land
inside the tree without new mounts. Home-level tool state (`~/.cargo`,
`~/.npm`, `~/.rustup`) is shared with the host directly. The dirs are
user-owned, persist
across reboots, and are not backed up. Seat GitHub CLI config:
`~/.config/cistella/in-container/gh` (`0700`, not human `~/.config/gh`).
Do not copy that directory into git. After
`provision-cistella-mount-sources`, hydrate the PAT interactively from
the password database:

```bash
GH_CONFIG_DIR="${HOME}/.config/cistella/in-container/gh" \
  gh auth login --hostname github.com --git-protocol ssh \
  --skip-ssh-key --insecure-storage --with-token
```

Then `chmod 600 "${HOME}/.config/cistella/in-container/gh/hosts.yml"`.

## OpenCode Service Topology

OpenCode 2 runs a shared background server that binds loopback and
registers itself in `~/.local/state/opencode/service.json`. Clients
discover it there and connect.

The host's own `opencode` coder runs `opencode --standalone`, so a host
session owns its server too. That server inherits the pane's environment,
which matters because it launches each project's MCP servers as child
processes and needs node, npx, python3, `agentmux` and `nb-mcp` on its
PATH.

The Cistella seats do **not** use the host's server. A seat that
attaches to a shared server runs its tools on the host, outside the
container's podman and landlock confinement, and gets no MCP servers of
its own inside the container: the server owns tool execution and spawns
the MCP servers as its own children. The containerized coder commands
therefore run `opencode --standalone`, so the seat's session owns a
server inside the container (`serve --stdio --port 0`, which registers
nothing and binds no port). The seat's MCP servers become children of
the seat's session, its tools run inside the container, and the host's
service is never displaced. The seat still shares the session database,
credentials and configuration through the profile's mounts.

The profile default command carries `--standalone` as well
(`command = ['opencode', '--standalone']`), because
`cistella conduct --profile <name>` with no explicit harness argv runs
the profile default -- and a bare `opencode` there would discover the
host's shared service again. An explicit caller argv after `--` still
overrides the default intentionally, so the default secures the default
path, not every possible invocation.
`scripts/validate-standalone-topology` checks both the profile defaults
and every coder initial/resume command; its `--live` mode launches a
disposable seat through the default path and receipts the private
server, the teardown, and the undisplaced host service.

### The seat file watcher is disabled

The seat profiles set `OPENCODE_DISABLE_FILEWATCHER = '1'`. The projects
symlink `.opencode` to a tracked directory, so OpenCode's inotify
subscription fails with `ENOTDIR`, the server retries the location, and
every retry re-initializes the MCP servers. OpenCode does not reap MCP
servers across a reload, so a seat accumulates duplicate sets (about
150 MiB each) and the log fills with failed subscriptions.

With the watcher off, **a configuration change needs an explicit
`opencode reload`** to take effect. That is a deliberate trade: the real
fix belongs upstream (reap MCP servers across a reload, and watch
through symlinked directories).

The variable belongs in the Cistella profile's `[environment-assignments]`,
not in the coder command's argv: Cistella execs the harness argv
verbatim (`execvp(argv[0], ...)`), and podman has no `KEY=VALUE command`
prefix form, so an argv prefix would be resolved as a program name and
the harness would not start. A tmux-run host command has no such
problem, because tmux runs it through a shell.

## Terminal Fonts

`scripts/deploy-terminal-font-config` installs `FiraMono Nerd Font Mono` into
`~/.local/share/fonts` and deploys a user-level fontconfig fallback in
`~/.config/fontconfig/conf.d/`. This lets `Ubuntu Sans Mono` remain the primary
monospace font while Neovim statusline glyphs fall back to the Nerd Font before
CJK fonts.

If GNOME Terminal still shows CJK glyphs for Neovim statusline symbols, either
open a new terminal after deployment or configure the profile to use
`FiraMono Nerd Font Mono` directly. To return to distro defaults, remove
`~/.config/fontconfig/conf.d/10-pc-setup-terminal-fonts.conf` and run
`fc-cache --force`.

## Agentmux Config Backup

- Portable production config: `configuration/agentmux/` (`coders.toml`,
  `policies.toml`, `relay.toml`, `ui.toml`, `users.toml`)
- Portable production bundles: `configuration/agentmux/bundles/`
- Agentmux project bundle source: `~/src/agentmux/.auxiliary/configuration/agentmux/bundles/`
- Agentmux QA bundle backup: `configuration/agentmux-qa/bundles/` (from
  `~/src/agentmux/.auxiliary/configuration/agentmux-qa/bundles/`)
- Portable user unit backup location: `configuration/systemd/user/`
- Host deployment command: `bash ./scripts/deploy-agentmux-host-config`
- `example.toml` is intentionally not backed up.
- Live `coder-session-id` fields are stripped from captured bundles.

The deploy script copies production `*.toml` files to `~/.config/agentmux`,
production bundles to `~/.config/agentmux/bundles`, and unit files to
`~/.config/systemd/user`, then attempts `systemctl --user daemon-reload`.
It does not deploy the QA bundle.

## Cistella Config Backup

- Portable seat profiles: `configuration/cistella/profiles/`
  (`opencode.toml`, `coordinator.toml`, `cistella-maintainer.toml`,
  `muse.toml`)
- Host deployment command: `bash ./scripts/deploy-cistella-profiles`
- `default.toml` is Cistella's baked example and is not backed up.
- Seat `gh` state under `~/.config/cistella/auxiliary/gh` is not backed
  up. Rehydrate with the one-liner in Rootless Podman above.

### Seat SSH preflight

The fleet profiles declare the `ssh` extension, which reads the
invoker's ambient `SSH_AUTH_SOCK`. A seat launched without it refuses
to start (declared-but-unprovidable) rather than silently running
without agent forwarding. Before launching seats, check the actual
launcher environment:

`test -n "${SSH_AUTH_SOCK:-}" && test -S "$SSH_AUTH_SOCK"`

If it fails, launch from the intended agent-enabled environment, or
intentionally select an agentless profile. Do not paper it over with a
dummy socket or a stale fixed value.
