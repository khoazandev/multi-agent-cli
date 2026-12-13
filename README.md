# Multi Agent CLI

Run multiple Google Antigravity CLI (`agy`) agents side by side across repositories with isolated project profiles, Herdr multi-pane terminal orchestration on Ubuntu WSL, and a native Rust (`egui`) desktop manager on Windows — safe by default with explicit opt-in for auto-approve.

[![Workbench checks](https://github.com/khoazandev/multi-agent-cli/actions/workflows/checks.yml/badge.svg)](https://github.com/khoazandev/multi-agent-cli/actions/workflows/checks.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
![Rust 1.88+ (egui)](https://img.shields.io/badge/Rust-1.88%2B%20%7C%20egui-orange.svg)
![Python 3 stdlib](https://img.shields.io/badge/Python-3%20stdlib-3776AB.svg)
![Platform: Windows + Ubuntu WSL](https://img.shields.io/badge/Platform-Windows%20%2B%20Ubuntu%20WSL-0078D6.svg)

<!-- TODO: add demo link or short walkthrough video/GIF -->

<!-- TODO: add screenshots of the Rust desktop app (desktop/) and the Herdr multi-pane workspace in Windows Terminal -->

---

## Key Features

- **Native Rust Desktop Manager (`desktop/`)**: Built with `eframe`/`egui` for Windows; shows locally signed-in account counts, live project running state, Explorer folder drag-and-drop registration, drag-to-reassign accounts (with confirmation before closing active panes), conversation history browsing, and one-click Windows Terminal focusing.
- **Multi-Pane WSL Orchestration (`scripts/`)**: Runs up to 4 Antigravity CLI agents per Herdr tab via direct UNIX-socket JSON-RPC, appending new project tabs without restarting or disturbing live agent panes.
- **Per-Project Isolation with Shared Account Login**: A single Google account alias can run multiple repositories concurrently while each `(project, account)` pair keeps its own isolated profile slot, brain directory, settings, and conversation history.
- **Safe by Default (Opt-In Auto-Approve)**: Interactive permission prompts stay enabled by default; Always Accept (`--dangerously-skip-permissions`) is strictly opt-in per launch or via environment variable, and can always be forced back to interactive mode.
- **Strict Conversation History & Resume**: Reads each project's `history.jsonl` and transcripts, verifies repository ownership before resuming, supports reopening any past conversation or starting fresh from the desktop UI or CLI, and automatically falls back to a fresh session if a saved pointer becomes stale.
- **Shared Skills & Workspace Folders**: Automatically registers `~/.local/share/agy-shared/skills` in every profile's `skills.json` (preserving user entries) and supports shared `--add-dir` workspace folders across sessions.

---

## Architecture

```mermaid
flowchart LR
    subgraph WIN["Windows Host"]
        CMD["Open Workbench.cmd"]
        APP["Rust Desktop App<br/>desktop/ (eframe / egui)<br/>Drag & drop, Win32 WT focus"]
        WT["Windows Terminal (wt.exe)"]
    end

    subgraph WSL["Ubuntu WSL — Original Code (scripts/ & install.sh)"]
        API["desktop_api.py<br/>JSON snapshot & path conversion"]
        CLI["agy-herdr-projects.py<br/>Profile slots, locks, OAuth seed,<br/>session history & CLI"]
        RPC["herdr_layout.py<br/>UNIX-socket JSON-RPC client"]
        STATE[("State & Profiles<br/>~/.local/state/agy-herdr-projects<br/>~/.agys/profiles (0700/0600)")]
    end

    subgraph VENDOR["Runtime & Vendored Binaries (upstream/)"]
        HERDR["Herdr v0.9.5<br/>Terminal multiplexer daemon"]
        AGYS["Patched agys v0.2.40<br/>Profile runner (Go)"]
        AGY["Google Antigravity CLI (agy)<br/>Per-project agent panes"]
    end

    CMD --> APP
    CMD -. "fallback if binary absent" .-> WT
    APP -- "wsl.exe --exec (JSON over stdout)" --> API
    APP -- "focus / attach tab" --> WT
    API --> CLI
    CLI --> STATE
    CLI --> RPC
    RPC -- "AF_UNIX JSON-RPC<br/>(layout.apply, pane.focus)" --> HERDR
    WT -- "herdr attach" --> HERDR
    HERDR -- "direct argv per pane" --> CLI
    CLI -- "execve + isolated env" --> AGYS
    AGYS --> AGY
```

### Repository Scope: Original Code vs. Vendored `upstream/`

This repository keeps its own code strictly separated from vendored upstream dependencies:

| Path | Ownership | Purpose | License |
| --- | --- | --- | --- |
| [`desktop/`](desktop/) | **Original (this repo)** | Native Windows GUI manager in Rust (`eframe`/`egui`, `rfd`, Win32 window focus) | [Apache-2.0](LICENSE) |
| [`scripts/`](scripts/) | **Original (this repo)** | Workbench orchestrator (`agy-herdr-projects.py`), desktop JSON bridge (`desktop_api.py`), Herdr UNIX-socket RPC client (`herdr_layout.py`) | [Apache-2.0](LICENSE) |
| [`install.sh`](install.sh), [`Open Workbench.cmd`](Open%20Workbench.cmd) | **Original (this repo)** | Checksum-verified WSL installer and Windows launcher | [Apache-2.0](LICENSE) |
| [`tests/`](tests/), [`.github/workflows/checks.yml`](.github/workflows/checks.yml) | **Original (this repo)** | Python unit, security, and live Herdr integration tests + dual-OS CI | [Apache-2.0](LICENSE) |
| [`upstream/herdr/`](upstream/herdr/) | **Vendored upstream (not authored here)** | Snapshot of [Herdr `v0.9.5`](https://github.com/herdrdev/herdr/tree/v0.9.5) (`2ecf19a92fc3a7fff75b6ce3655ef04f4625ec01`) | [Apache-2.0](upstream/herdr/LICENSE) |
| [`upstream/agys/`](upstream/agys/) | **Vendored upstream + targeted patches** | Based on [`agys v0.2.40`](https://github.com/quaywin/agys/tree/v0.2.40) (`0b7041420839316938e30480575a8c1c91848689`), with workbench isolation hooks in `pkg/profile/workbench.go` and `cmd/run.go` | [MIT](upstream/agys/LICENSE) |

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| Desktop UI (Windows) | Rust (Edition 2024, MSRV 1.88), `eframe` / `egui` `0.33.3`, `rfd` `0.16.0`, `serde` / `serde_json`, `windows-sys` `0.61` |
| WSL Orchestration & IPC | Python 3 standard library only (zero third-party `pip` packages): `argparse`, `fcntl`, `socket` (`AF_UNIX`), `subprocess`, `pathlib` |
| Installer & Launchers | Bash (`install.sh`), Windows Batch (`Open Workbench.cmd`), Windows Terminal (`wt.exe`), WSL2 (`Ubuntu`) |
| Vendored Runtime | Herdr `v0.9.5` (SHA-256 verified binary), patched `agys` `v0.2.40` (Go `1.26.8`, `CGO_ENABLED=0`), Google Antigravity CLI (`agy`) |
| CI / Verification | GitHub Actions (`ubuntu-latest` + `windows-latest`), `unittest`, `cargo test`, `go test`, `go vet` |

---

## Engineering Highlights & Trade-offs

1. **Safe-by-default agent permissions (opt-in auto-approve)**: `agy-herdr-projects.py` forces `MULTI_AGENT_CLI_ASK_PERMISSIONS=1` unless the user explicitly passes `--dangerously-skip-permissions` or sets `MULTI_AGENT_CLI_DANGEROUSLY_SKIP_PERMISSIONS=1`, and `--sandbox` / `MULTI_AGENT_CLI_ASK_PERMISSIONS=1` always overrides opt-in. This protects local files and credentials against prompt injection from untrusted repos or tool outputs, trading away one-click unattended execution by default.
2. **Isolated profile slots with leak-free credential reuse & `0700`/`0600` hardening**: Sharing an account alias across multiple repos assigns deterministic hashed storage slots (`mac-<sha256[:24]>`) so brain/history never collide, seeds only the OAuth credential atomically (`0600`, rejecting symlinks) without overwriting independent logins, and strips secrets from desktop JSON snapshots. Trade-off: profiles under the same Linux user still share OS user privileges.
3. **Direct UNIX-socket JSON-RPC & argv execution (no shell interpolation)**: `scripts/herdr_layout.py` opens Herdr's per-user `0700` UNIX socket directly (`layout.apply`, `pane.focus`) with raw `argv` lists, and `desktop/src/workbench.rs` passes `--` separators and `OsString` arguments to `wsl.exe` without spawning a shell. This prevents command injection and quoting bugs on Windows paths containing spaces or `&`.
4. **Checksum-verified installer with explicit external-script consent**: `install.sh` verifies Herdr `v0.9.5` and Go `1.26.8` against pinned SHA-256 digests over TLS 1.2+ with atomic replacements (`mktemp` + `mv -fT`). Because Google's `agy` installer cannot be locally hash-pinned, `install.sh` refuses silent `curl | bash` execution—it prints the URL and requires interactive confirmation (or `--yes`).
5. **Lock-coordinated pane lifecycle & live client detection**: Exclusive `flock` locks (`setup.lock`, `<project>.lock`, `client.lock`) coordinate concurrent desktop/CLI calls and pane-close handoffs, while live Herdr client detection checks both `client.lock` and `/proc` socket ownership so **Mở CLI** focuses an existing Windows Terminal window (via Win32 `EnumWindows` / `SetForegroundWindow`) instead of opening duplicates.

---

## Run Locally

### Prerequisites

- **Ubuntu on WSL (x86_64)** with `curl`, `git`, `python3`, `sha256sum`, and `tar` (default launcher expects a distro named `Ubuntu`, configurable via `MULTI_AGENT_CLI_WSL_DISTRO`).
- **Windows Terminal** (`wt.exe`).
- **Rust toolchain (`1.88+`)** with a compatible Windows linker (only required to build the native desktop app).

### 1. Install the WSL Workbench

```bash
git clone https://github.com/khoazandev/multi-agent-cli.git
cd multi-agent-cli
bash install.sh
```

- Verifies and installs Herdr `v0.9.5` and builds patched `agys` from `upstream/agys` into `~/.local/lib/multi-agent-cli`, symlinking `~/.local/bin/agy-herdr-projects`.
- If `agy` is not yet installed, `install.sh` prints Google's installer URL (`https://antigravity.google/cli/install.sh`) and asks for confirmation before downloading and running it (pass `bash install.sh --yes` for non-interactive setups).

To upgrade an existing installation, run `git pull --ff-only && bash install.sh` (existing projects and profiles are preserved).

### 2. Build & Run the Windows Desktop App

```powershell
cargo build --release --locked --manifest-path desktop/Cargo.toml
.\desktop\target\release\multi-agent-cli-desktop.exe
```

You can also double-click [Open Workbench.cmd](Open%20Workbench.cmd) — it launches the compiled desktop app when present, or falls back to opening the terminal manager in Windows Terminal.

### 3. Common CLI Workflows (Ubuntu WSL)

```bash
# Open the interactive Accounts & Projects tab in Herdr
~/.local/bin/agy-herdr-projects --manage

# Register an existing repo under an account alias (reuses saved OAuth login across repos)
agy-herdr-projects --add api --repo ~/src/api --profile acc-a --prepare

# Add a project with primary + backup accounts and list configured projects
agy-herdr-projects --add payments --name Payments --repo ~/src/payments \
  --profile payments-main --profile payments-backup --prepare
agy-herdr-projects --list

# Switch accounts (after closing pane), inspect history, or reopen a specific conversation
agy-herdr-projects --use payments payments-backup --prepare
agy-herdr-projects --history payments
agy-herdr-projects --open payments --conversation <conv-id> --close-current-pane

# Share an extra folder with all future agent sessions, or stop the Herdr server
agy-herdr-projects --share-dir /mnt/c
agy-herdr-projects --stop
```

- Put shared skills under `~/.local/share/agy-shared/skills/<skill-name>/SKILL.md`.
- Project state is stored in `~/.local/state/agy-herdr-projects/projects.json`.

### Environment Variables

No `.env` file or API keys are required (Google OAuth sign-in is handled interactively by `agy` inside each profile). Optional runtime overrides:

| Variable | Scope | Description |
| --- | --- | --- |
| `MULTI_AGENT_CLI_WSL_DISTRO` | Windows desktop app | Override the target WSL distro name (default: auto-detects `Ubuntu` / `Ubuntu*`). |
| `MULTI_AGENT_CLI_WSL_USER` | Windows desktop app | Override the Linux username inside WSL (default: distro default or `agycli` fallback). |
| `MULTI_AGENT_CLI_DANGEROUSLY_SKIP_PERMISSIONS` | WSL launcher | Set to `1` to opt in to `--dangerously-skip-permissions` for newly opened panes (default: off). |
| `MULTI_AGENT_CLI_ASK_PERMISSIONS` | WSL launcher | Set to `1` to force interactive permission prompts, overriding any opt-in. |
| `AGYS_DIR` | WSL launcher | Override the absolute path to the profile storage root (default: `~/.agys`). |
| `HERDR_TEST_BIN` | Test suite | Path to a `herdr` binary used by Herdr layout and workbench integration tests. |

> **Security warning (opt-in auto-approve)**: Enabling `--dangerously-skip-permissions` allows agents to run shell commands, modify/delete files, and make network calls without confirmation. Prompt injection in untrusted repositories, git history, or tool outputs could execute arbitrary commands or exfiltrate local secrets under the same Linux user account. Only opt in inside trusted or disposable environments.

---

## Testing & Quality

CI runs automatically on push and pull request via [`.github/workflows/checks.yml`](.github/workflows/checks.yml) (SHA-pinned actions, `contents: read`, Ubuntu + Windows jobs).

**Windows desktop tests & build:**

```powershell
cargo test --locked --manifest-path desktop/Cargo.toml
cargo build --locked --manifest-path desktop/Cargo.toml
```

**WSL / Linux installer, Python unit, security & live Herdr integration tests:**

```bash
bash -n install.sh
HERDR_TEST_BIN="$HOME/.local/lib/multi-agent-cli/herdr" python3 -B -m unittest discover -s tests
```

*(Running `python3 -B -m unittest discover -s tests` without `HERDR_TEST_BIN` runs all unit and security tests and cleanly skips Herdr-daemon integration tests.)*

**Patched `agys` Go tests & static checks:**

```bash
cd upstream/agys
go test -count=1 ./...
go vet ./...
```

Test coverage includes `0700`/`0600` profile and credential permission enforcement, opt-in auto-approve flags/env precedence, installer confirmation guards (no `curl | bash`), WSL UNC/drive path conversion and non-leakage of OAuth tokens in desktop snapshots, UTF-16LE `wsl.exe` error decoding, and real Herdr pane/layout/resume integration tests.

---

## License & Author

- **Original code & documentation**: [Apache-2.0](LICENSE)
- **Vendored upstream**: [`upstream/herdr`](upstream/herdr/LICENSE) (Apache-2.0) and [`upstream/agys`](upstream/agys/LICENSE) (MIT) keep their original licenses and notices.

Built by **Lê Văn Khoa** ([@khoazandev](https://github.com/khoazandev)) — Frontend / Full-Stack Developer.
