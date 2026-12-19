# pm2-mcp

[![Built with Claude Code](https://img.shields.io/badge/Built_with-Claude_Code-6B57FF?logo=claude&logoColor=white)](https://claude.ai/code)
[![CI](https://github.com/TadMSTR/pm2-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/TadMSTR/pm2-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

An MCP server that gives agents structured read and limited write access to PM2 services. Built with FastMCP, transport is streamable-http bound to localhost.

I built this because every other approach to PM2 inspection from an agent involves either raw shell access (homelab-ops `run_command`) or scraping human-readable `pm2 status` output. This server speaks directly to `pm2 jlist`, returns typed fields, and validates service names before issuing any write operations.

```mermaid
flowchart LR
    subgraph shell["Shell access"]
        direction LR
        s1["agent"] -->|"run_command\npm2 jlist"| s2["unparsed\nJSON string"]
    end
    subgraph mcp["pm2-mcp"]
        direction LR
        m1["agent"] -->|"list_services"| m2["typed fields\nstatus · uptime_ms\ncpu_pct · memory_mb"]
    end
```

## Tools

### Read

| Tool | Description |
|------|-------------|
| `list_services` | List all PM2 services. Optional `status_filter`: `"online"`, `"stopped"`, or `"errored"`. |
| `get_service` | Full detail for one service by name — script path, cwd, args, log file paths, created_at, plus all summary fields. |
| `get_logs` | Tail recent log output for one registered service. `lines` defaults to 50 (max 500); `include_errors` defaults to `true`. |
| `get_status` | Server metadata and PM2 health summary — the host/port actually bound, the env-allowlist mode (`env_mode`: `shadow` or `enforce`), PM2 version, total service count, and counts by status. `degraded: true` with `errors` when a pm2 call failed or timed out, so 0 services then means "could not read". |

### Write

| Tool | Description |
|------|-------------|
| `restart_service` | Restart a service. Validates the name first — returns `{ok: false}` if not found. |
| `stop_service` | Stop a service. Does not remove it from the PM2 process list. |
| `start_service` | Resume a stopped service already registered in PM2. Does not register new processes. |
| `reload_service` | Gracefully reload a service (zero-downtime). Preferred over `restart_service` for production services. |
| `save` | Persist the current PM2 process list to disk. Call after write operations to survive reboots. |
| `flush_logs` | Clear log files for a service. |

### Response shape — `list_services`

```json
[
  {
    "name": "my-service",
    "pm_id": 12,
    "status": "online",
    "pid": 18432,
    "uptime_ms": 3720000,
    "restarts": 0,
    "cpu_pct": 0.2,
    "memory_mb": 48.5,
    "exec_mode": "fork_mode"
  }
]
```

`get_service` extends this with `script`, `cwd`, `args`, `log_file`, `error_file`, and `created_at`.

---

## Non-goals

Things this server deliberately does not do. Each is a decision, not a gap:

- **It does not register new PM2 processes.** `start_service` resumes a process PM2 already
  knows about; it will not create one. Registering a process means deciding its script,
  interpreter, working directory, log paths and environment — that belongs in a reviewed
  `ecosystem.config.js`, not in an agent tool call.
- **There is no `delete` verb, and there will not be one.** `pm2 delete` discards the
  process definition, and re-creating it re-captures the calling shell's environment — the
  exact mechanism behind vikunja#767. The
  destructive verb with the worst failure mode is the one least worth automating.
- **It has no authentication, by design.** It binds loopback only and is expected to stay
  that way. Adding auth would imply the port could safely be exposed, which is not the
  posture this server is built for. See [docs/threat-model.md](docs/threat-model.md).
- **It does not publish an installable artefact.** No PyPI package, no version badge. It is
  built from a checkout and installed into that checkout's venv from `uv.lock`, then run as a
  PM2 process.
- **It does not manage the PM2 daemon itself** — no `pm2 kill`, no daemon resurrection, no
  startup-script installation. Those are host administration, not process inspection.

## Setup

### Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- PM2 installed and in PATH for the user running the server

Dependencies are locked in `uv.lock`. Install the server into a venv, from the lock and
non-editable, so the running code is the installed package rather than the checkout:

```bash
uv sync --frozen --no-dev --no-editable
```

This puts the `pm2-mcp` entry point at `.venv/bin/pm2-mcp`, which is what development and
[Run directly](#run-directly) use. The shipped `ecosystem.config.js` runs a venv outside the
checkout instead: `/opt/venvs/pm2-mcp/current/bin/pm2-mcp`, where `current` is a symlink to
`releases/<commit>`, a venv built the same way from that commit's lock. On forge,
`forge-deploy pm2-mcp` builds the release and moves `current`
([docs/operations.md](docs/operations.md#deploying)).

### Run as a PM2 process (recommended)

This repository ships the `ecosystem.config.js` it actually deploys with — use that rather
than the sketch this section used to contain:

```bash
env -i HOME="$HOME" PATH=/usr/bin:/bin PM2_HOME="${PM2_HOME:-$HOME/.pm2}" \
  pm2 start ecosystem.config.js --only pm2-mcp
# check what it captured before saving: docs/operations.md, "Starting it cleanly"
pm2 save
```

Three things in it are host-specific: `script` (the venv's `pm2-mcp` entry point, an
absolute path), `cwd`, and the log paths. Leave the rest alone — in particular `env: {}`, which is empty deliberately and
carries a comment explaining why. See [examples/](examples/) and
[docs/operations.md](docs/operations.md).

**Never a bare `pm2 start` from an interactive shell.** `pm2 start` hands the calling
shell's entire environment to the app, and `pm2 save` writes it to disk. That is how a live
credential ended up in a world-readable `dump.pm2` for nine days. `env -i` above is what
prevents it, and [docs/operations.md](docs/operations.md#starting-it-cleanly) has the check
to run before `pm2 save`.

The server manages itself like any other PM2 service — it will appear in its own `list_services` output.

### Run directly

```bash
.venv/bin/pm2-mcp                                   # 127.0.0.1:8486
.venv/bin/pm2-mcp --port 9000                       # override the port only
.venv/bin/pm2-mcp --host 127.0.0.2 --port 9000      # both
.venv/bin/pm2-mcp --help                            # full usage
```

Non-loopback binds are refused; see [Bind address and port](#bind-address-and-port).

---

## Bind address and port

The bind is resolved from three sources, in this order of precedence:

| Precedence | Source | Example |
|---|---|---|
| 1 (highest) | Command-line flags | `--host 127.0.0.1 --port 8486` |
| 2 | Environment variables | `MCP_HOST`, `MCP_PORT` |
| 3 (lowest) | Built-in defaults | `127.0.0.1`, `8486` |

Precedence is per-field, not all-or-nothing: passing only `--host` leaves the port to
`MCP_PORT` or the default.

| Variable | Default | Description |
|----------|---------|-------------|
| `MCP_HOST` | `127.0.0.1` | Bind address. Must be loopback. |
| `MCP_PORT` | `8486` | Port for the MCP server |
| `PM2_MCP_ALLOWED_HOSTS` | unset | Extra `Host` header values to accept, comma-separated, each an exact `name:port`. An entry containing `*` refuses to start. Loopback names and the bound address are always accepted. See [Security](#security). |
| `PM2_MCP_ENV_MODE` | `shadow` | Environment allowlist mode: `shadow` or `enforce`. Any other value refuses to start. See [Security](#security). |
| `PM2_MCP_PM2_TIMEOUT` | `30` | Seconds any one `pm2` CLI call may run before it is killed and the tool returns an error. A number in (0, 600]; any other value refuses to start. |

`.env.example` lists the bind variables. The server does not load a `.env` file — set these in
the process environment (or pass the flags) instead. Blank environment variables are treated
as unset and use the defaults shown above.

### The bind is loopback-only, and that is enforced

`--host` and `MCP_HOST` accept `127.0.0.0/8`, `::1` and `localhost`. **Anything else exits
non-zero instead of starting** — including `0.0.0.0`, a LAN address, and any hostname.

This is deliberate and there is **no override flag**. pm2-mcp has no authentication of any
kind, and its write verbs can stop or restart any PM2 process on the host. A `--host` that
accepted `0.0.0.0` would turn a documented-safe posture into a one-word footgun, so the
refusal is in code rather than in a comment. See [docs/threat-model.md](docs/threat-model.md).

A hostname is refused rather than resolved: a name can point anywhere, and can be repointed
after the check passes without the process restarting, so resolution is not a security
boundary.

> **Note:** these flags were accepted but silently ignored before v0.4.0 — `server.py` had no
> argument parsing and read only `MCP_HOST`/`MCP_PORT`. They are live as of
> vikunja#770.

---

## Wiring to Claude Code

Register it as an HTTP server:

```bash
claude mcp add --transport http pm2 http://127.0.0.1:8486/mcp
```

or, per project, in `.mcp.json`:

```json
{
  "mcpServers": {
    "pm2": {
      "type": "http",
      "url": "http://127.0.0.1:8486/mcp"
    }
  }
}
```

---

## Security

The server binds loopback only, and **that is enforced in code rather than defaulted** — a non-loopback `--host` or `MCP_HOST` exits non-zero instead of starting, with no override flag. See [Bind address and port](#bind-address-and-port). Any client that *can* reach port 8486 can restart or stop services, because there is no authentication. That is intentional for local agent use: keep it loopback-only and don't proxy it externally.

A loopback bind keeps other machines out but not a browser on the same host, which DNS rebinding can point at `127.0.0.1`. So every HTTP request is also checked for its `Host` and `Origin` headers (since v0.5.0): a `Host` that is not `127.0.0.1`, `localhost`, `[::1]` or the bound address, followed by `:` and a port, gets **421**, and a request carrying a non-empty `Origin` gets **403**, because only browsers send one and no browser is a client. The port match is mcp's prefix wildcard, so it accepts anything after the `:`; a browser can only send digits there. `PM2_MCP_ALLOWED_HOSTS` adds exact extra `Host` values; it is unset by default, and a client connecting to `127.0.0.1` or `localhost` does not need it.

The write tools (`restart_service`, `stop_service`, `start_service`, `reload_service`, `flush_logs`) and `get_logs` validate service names against the live PM2 process list before acting. An unrecognized name returns `{ok: false, error: "service '...' not found"}` without touching PM2.

Before invoking the `pm2` CLI the server scrubs its own environment. Today that means a denylist: PM2's IPC variables, and anything matching the `CLAUDE` prefix. `pm2 start` and `pm2 restart --update-env` copy the caller's whole environment into the target app and `pm2 save` persists it, so this is the difference between a credential staying in memory and being written to disk.

A named **allowlist** (vikunja#610) is also implemented and will replace that prefix-match denylist once enabled — but it is not live yet. It runs in **shadow mode** by default: it computes and logs which variables it would withhold, per `pm2` invocation, and changes nothing. `PM2_MCP_ENV_MODE=enforce` turns it on; the decision is tracked in vikunja#771, and since v0.5.0 an integration test runs every write verb against a real pm2 in both modes. `get_status` reports which mode is running. Which environment reaches the `pm2` child, and why, is the most consequential thing about running this server — see [docs/threat-model.md §2](docs/threat-model.md#2-the-environment-handed-to-the-pm2-cli) for the full reasoning rather than re-deriving it here.

Full posture, including the gaps that are accepted rather than fixed: **[docs/threat-model.md](docs/threat-model.md)**.

---

## Testing

```bash
uv sync --frozen --extra dev
uv run pytest -v
```

The default run mocks `_run_pm2`, so no PM2 installation is required. The write verbs are
also tested against a real pm2 CLI and a private, temporary daemon (vikunja#771). That run
needs pm2 on `PATH` and is separate:

```bash
uv run pytest -m integration --no-cov -v
```

Coverage and its floor are configured in `pyproject.toml`, so a bare `pytest` enforces them; there is no separate CI-only flag. Changes to `_clean_env` or `_run_pm2` should also pass the mutation gate:

```bash
rm -rf mutants && PATH="$PWD/.venv/bin:$PATH" ./scripts/mutation-gate.sh
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for what that gate does and, more importantly, what it does not cover.

---

## Documentation

| | |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Request flow, module lifecycle, and the environment boundary |
| [docs/operations.md](docs/operations.md) | Deploying, health checks, recovery |
| [docs/threat-model.md](docs/threat-model.md) | What's protected, what isn't, and why |
| [examples/](examples/) | Real client config and a worked crash-loop diagnosis |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Dev setup, test loop, mutation gate |
| [SECURITY.md](SECURITY.md) | Reporting a vulnerability |

---

## License

MIT — see [LICENSE](LICENSE).
