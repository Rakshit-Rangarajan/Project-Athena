# Direct stdio adapter reference

For native host-to-Podman uploads and Claude Code/Vertex transport, use [HOST_CONNECTOR.md](HOST_CONNECTOR.md). This document describes the lower-level direct stdio CLI, which writes its own configured local SQLite database.

# Local MCP setup and one-batch sync

This increment extends evidence ingestion with a Python stdio client and setup CLI. It supports an explicitly selected Claude Code `mcpServers` entry using the **2025-06-18 handshake protocol over stdio**. It does not claim compatibility with every MCP server. HTTP, SSE, WebSocket, browser OAuth, plugin expansion, credential helpers and newer-only protocol versions are not implemented. A server that negotiates another version is rejected. The actual Outlook/Calendar configuration has not been supplied or tested.

No model is called by this client. Server requests for sampling/elicitation/roots are rejected; ping is answered. Tool annotations do not grant permission. Only exact names listed by the operator in a reviewed read-tool profile may be called. The operator must verify the selected server and tool semantics; this is a client allowlist, not an OS sandbox or proof that a server is read-only.

## Inventory without executing a server

From the checked-out repository in the environment holding your Claude Code configuration:

```powershell
python -m app.mcp_setup inventory --config "$env:USERPROFILE\.claude.json"
```

For a project `.mcp.json`, pass that exact path instead. A project entry nested under `.claude.json` needs `--project` with its exact stored projects key. No scopes are guessed or merged. Inventory prints server names and transport types, never commands, environment values or credentials. It does not launch a process.

## Discover a selected stdio server

```powershell
python -m app.mcp_setup discover --config "$env:USERPROFILE\.claude.json" --server YOUR_SERVER_NAME
```

This command launches only the selected configured program, performs the handshake, lists its tools/schemas and shuts it down. It does not call an advertised business tool. Inspect the actual name, input/output schema and behavior of the Outlook or Calendar read tool before creating a sync profile. Tool metadata is untrusted source data. Discovery prints it locally as JSON; do not automatically upload that output.

The process uses an argument list with `shell=False`. Only a minimal host environment plus the entry's explicit `env` is passed. `${NAME}` and `${NAME:-default}` references are resolved locally; missing/empty references fail. The adapter does not inherit Claude Code's OAuth cache or plugin/helper runtime, install packages, open browser login, or guess a credential. The configured executable and its dependencies must already be installed in the execution environment. Server stderr is discarded; errors are reported without raw configuration, server output or work content.

## Explicit result mapping

Copy `examples/mcp-read-profile.json` to a private path outside git, then replace every illustrative tool/key with the selected server's actual schema. A profile maps a list of records into the four evidence fields: stable external ID, text, offset-aware occurrence timestamp and source reference. Structured MCP output is preferred; otherwise exactly one text block containing JSON is accepted. Rich text, timestamps and links are not invented or inferred. Arrays within field paths, arbitrary conversion scripts and non-JSON tool output are not supported.

`cursor_argument` and `next_cursor_path` must either both be configured or both omitted. If configured, the saved cursor is sent as that tool argument and the returned next cursor is committed with the batch. A null next cursor becomes the empty cursor; its meaning must match your service. Without cursor mapping, a repeat full read is deduplicated and its prior cursor is preserved. One invocation processes **one batch**, not the entire mailbox or calendar. Schedule/pagination policy is future work. Up to 1,000 records fit a batch; larger batches fail without truncation.

```powershell
python -m app.mcp_setup sync --config "$env:USERPROFILE\.claude.json" --server YOUR_SERVER_NAME --profile C:\Private\outlook-read-profile.json
```

Sync prints only added/changed/unchanged counts. It stores evidence and source references, not inferred tasks. Records, sync cursor and audit counts commit together. Tool errors, timeouts, invalid mappings and storage failures do not partially commit a batch. Per-provider leases prevent overlapping syncs; a crashed process's lease expires after ten minutes. One client session has a five-minute overall limit, a configurable per-operation timeout no greater than 30 seconds, 2 MiB per message, 64 JSON nesting levels, bounded queues, at most ten discovery pages and 1,000 tools. The process is closed, terminated and then killed if necessary; no background client is left intentionally running.

## Podman and Windows boundary

The sync CLI writes the database selected by `ASSISTANT_DATA_DIR` in **its own execution environment**. Running the Windows command against a host directory does not magically access the app's named Podman volume. For an in-container sync, run the command inside the app container with the selected MCP config mounted read-only, its approved executable/dependencies available in that image, and `/data` as the app data directory. A Windows executable path cannot run in the Linux container. A secure host-to-container evidence bridge or an approved HTTP MCP adapter is still needed if your MCP server must run on the Windows host. This increment does not silently share credentials, change volume mounts or claim that live Outlook is connected.

The current container has Python only. No Node/npm, Outlook server, enterprise credential or external MCP is installed by this PR. Decide the runtime/transport from the real local configuration before deployment. Keep config/profile files containing credentials outside the repository; only redacted server entries or schemas are needed for implementation review.

## Validation

Unit tests cover configuration validation, protocol envelopes, tool approval, mapping, framing, timeouts, partial writes, message bounds and cleanup. Integration tests use a deterministic **real local subprocess**, temporary SQLite databases and the actual CLI; they never contact Outlook or another service. They exercise discovery → approved call → normalization → checkpointed storage and repeat deduplication. All application modules remain under the 100% source-line coverage gate. Actual Windows stdio behavior, live Outlook/Calendar auth, HTTP transports and container/server packaging are unverified.

References: [MCP stdio transport](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports), [handshake/lifecycle](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle), [Claude Code MCP configuration](https://code.claude.com/docs/en/mcp).
