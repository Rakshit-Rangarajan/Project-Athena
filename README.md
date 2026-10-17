# Project Athena

A local-first personal commitment assistant: owner login, tasks, reminders, briefings, evidence review and optional local voice. Python performs deterministic work. Language interpretation uses only an explicitly selected Vertex AI/Claude Code or local Ollama configuration.

## Download and set up on Windows

Download the source ZIP from the **guided Podman setup feature branch** (or the matching CI source artifact), extract it to a permanent folder, then double-click **Setup.cmd**. Private repository downloads require GitHub access. Do not run from inside the ZIP.

Prerequisites: **Python 3.11+**, **Podman Desktop** with a working Podman machine, and an interactive terminal. The wizard checks Podman, initializes/starts its machine if needed, builds the image, creates a persistent named volume, prompts for your local owner account, pairs the native host connector, and opens **http://127.0.0.1:49173**. There is no default password. A Compose provider is not required by the wizard. Downloads/builds need network access to your approved registries.

Choose `off`, `vertex`, or `ollama` in the wizard. AI is off by default. The database and dashboard run inside Podman; Claude Code, Google credentials, MCP processes and microphone stay on your PC. Nothing signs into your work accounts automatically.

```bat
Setup.cmd doctor
Setup.cmd configure
Setup.cmd start
Setup.cmd stop
Setup.cmd backup
Setup.cmd upgrade
Setup.cmd startup-on
Setup.cmd startup-off
```

`upgrade` snapshots the existing database before replacing its managed container. The named volume is preserved. `startup-on` is optional Windows sign-in startup; keep the extracted source folder in place. See [setup and recovery](docs/QUICK_SETUP.md) before changing hosting methods or restoring a full backup.

## Claude Code through Vertex AI and MCPs

Install the **native Claude Code executable** and Google Cloud CLI on your host. Athena's guarded bridge requires Claude Code **2.1.295+**. Authenticate with `gcloud auth application-default login`; configure Vertex using Claude Code `/login` or `/setup-vertex`, then verify `/status`. Supply your approved project, region and exact pinned Vertex model ID in the wizard. Your organization must grant project/model access and quotas. Google sign-in does not authorize Outlook, Jira, Azure DevOps or another MCP service.

Authenticate the chosen MCP separately in Claude Code. In the wizard, select the existing Claude MCP JSON file, exact project scope if needed, server name, and `stdio` or `claude` transport. Review a mapping based on the server's actual read-tool schema; [examples/mcp-read-profile.json](examples/mcp-read-profile.json) is a placeholder, not an Outlook schema.

```bat
Host.cmd sync --profile C:\private\outlook-read-profile.json
Host.cmd import --file C:\private\notes.txt
Host.cmd reason --file C:\private\notes.txt
```

`sync` reads one mapped batch per invocation, continues the backend checkpoint, deduplicates results and rejects stale concurrent cursors. Direct stdio uses deterministic Python without a model. Claude transport lets the installed Claude Code client handle its supported MCP transports/authentication. It allows one exact operator-selected tool/argument pair using fail-closed hooks, with built-in tools disabled. Raw captured tool output is mapped; model prose cannot become a fake MCP result. The selected tool must really be read-only; a name alone does not establish that.

`reason` is an explicit model call. Vertex mode sends the selected text to your configured Google project; local Ollama mode uses loopback HTTP. Neither falls back automatically to a different provider. Original input, provider/model label and suggestions are saved for review. Review the **Evidence inbox** before creating a task. Full details: [host/Vertex/MCP guide](docs/HOST_CONNECTOR.md).

## Working features

- Single local owner, password hashing, sessions, logout, CSRF protection, local/HTTPS hosting options.
- Commitments, editing, status/check-ins, source notes, timelines, timezone-aware reminders, snooze/dismiss, Windows alert companion.
- Daily briefing, end-of-day completion summary, literal search and saved views, task JSON backup/preview/restore.
- Host-to-Podman evidence ingestion, source version archives, checkpointed MCP sync, explicit review and decision history.
- Conservative promise/request/date suggestions with unknown ownership left for confirmation; meeting interval overlap detection.
- Separate meeting records, agendas/minutes, single-use recording consent and linked local transcripts; confirmed tasks retain provenance.
- Optional foreground microphone transcription, spoken local task queries, bounded wake-keyword sessions and local text-to-speech.
- Setup/configuration wizard, private host settings/token, diagnostics, lifecycle commands, optional Windows startup and full SQLite snapshots.

## Optional local audio

Install approved local dependencies on the **host**, not in the container:

```bat
py -3 -m pip install -r requirements-voice.txt
Host.cmd record --seconds 30 --vosk-model C:\models\vosk-local-model
Host.cmd listen --seconds 10 --vosk-model C:\models\vosk-local-model
Host.cmd listen --wake --seconds 10 --vosk-model C:\models\vosk-local-model
Host.cmd speak --file C:\private\response.txt
```

Obtain a Vosk model separately from an approved source and supply its existing local directory. Athena does not download a model or send audio to a cloud recognizer. Foreground sessions last at most 600 seconds; Ctrl+C closes the stream. `--wake` filters a bounded session using the configured assistant name/override; it is not an always-on low-latency wake-word daemon. In Meetings, authorize one recording and run the displayed `Host.cmd record --meeting ID ...` command within five minutes. Ignored prompts never record. Microphone input only: system/Teams audio, diarization and speaker attribution are not implemented. Obtain participant consent before capture.

## Verification and remaining pilot work

```sh
python tools/test_coverage.py
```

The gate requires **100% executable source-line coverage across every app and companion Python module**, with unit and HTTP/SQLite/subprocess integration tests. CI checks Python 3.11–3.13, a container build/test, and a Windows host-runtime smoke test. Coverage does not prove live account access or actual sound/device behavior.

Still needed: live tenant MCP schemas/authentication, actual Vertex/Ollama calls and a Windows/Podman/audio pilot. Reliable automatic reply/progress inference needs real service/thread semantics and remains unimplemented. Native Action Center delivery, system-audio meeting capture/diarization, continuous wake listening, bundled fonts and manual theme switching remain separate enhancements. No PC deployment or release-branch promotion is implied by a PR.

[Implementation status](docs/IMPLEMENTATION_QUEUE.md) · [hosting options](docs/SELF_HOSTING.md) · [Windows alerts](docs/WINDOWS_ALERTS.md) · [contributing](docs/CONTRIBUTING.md)
