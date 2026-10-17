# Project Athena — native host connector candidate

This second stack component adds the native host-to-Podman connector, explicit Vertex/Claude Code and loopback Ollama interpretation, approved MCP sync, foreground local microphone transcription, bounded wake-keyword filtering and local speech output. It builds on the integrated workspace component. The guided Setup.cmd wizard follows in the next component.

Provision the local owner and start the backend using [SELF_HOSTING.md](docs/SELF_HOSTING.md). Pair a separate host bearer with `python -m app.manage_owner --pair-host` inside the backend environment; copy that token securely to the native user. Do not pass it on a command line or share the companion token. Configure host.json privately using [HOST_CONNECTOR.md](docs/HOST_CONNECTOR.md), and use Host.cmd with an explicit --config path if it is outside the default per-user Athena folder.

Run `Host.cmd sync --profile PATH` for one reviewed MCP read batch, `Host.cmd reason --file PATH` for explicit interpretation, and `Host.cmd import --file PATH` for a local text import. Review incoming evidence before creating tasks. The connector never sends business messages or infers completion. Core code uses Python's standard library; local audio dependencies are optional in requirements-voice.txt. No model or audio package is downloaded automatically.

Claude Code/Google ADC and MCP service authentication remain host-side and separate. Model and MCP access, actual Windows Podman and audio devices are pilot requirements; tests use no live accounts. Full owner database snapshots are available through app.manage_owner --snapshot NAME.sqlite3 as a prerequisite for the upcoming setup wizard.

Run `python tools/test_coverage.py` for the complete 100% app/companion line-coverage gate. Unit, HTTP/SQLite and subprocess integration tests are included. Feature branches and old drafts remain unmerged; no release/PC deployment is implied.
