# MCP evidence ingestion, explicit stdio discovery and mapped read sync

## Scope
Extends existing PR #18 rather than creating another overlapping MCP draft. Incorporates login/self-hosting PR #20 as a prerequisite only; neither branch has been merged to stage. Existing ingestion normalizes namespaced source records, deduplicates/updates, and atomically records checkpoints/audit counts. New local CLI inventories an explicitly selected Claude Code mcpServers scope without starting a process, discovers tools from a chosen stdio server, and performs one explicitly approved mapped read-tool batch. Supports MCP 2025-06-18 handshake only; rejects unknown versions/transports instead of guessing.

Python only; no model calls. Sampling/elicitation/roots are not offered. Tool annotations do not grant permission; operator-approved exact tool names control calls and the operator must review server/tool behavior. The process is launched with shell=False and a minimal environment plus configured env references; no OAuth/plugin/helper inheritance. Config path is explicit and never uploaded. Errors omit raw config, server logs and work data. Server stdout is strict bounded UTF-8 JSON; metadata/tool results are untrusted. Mapping uses explicit object-key paths for IDs, text, offset timestamps, provenance and optional cursors. No promise detection, automatic tasks, message sending or calendar writes are implemented.

## Runtime limits and state
2 MiB per message, 64 JSON nesting levels, bounded input/output queues, ten discovery pages/1000 tools, 1000 evidence records per batch, at most 30 seconds per operation and five minutes per session. Clean close, terminate and kill escalation. One batch per invocation with repeat deduplication; per-provider ten-minute crash-recoverable leases prevent overlap. Tool/mapping/storage failures preserve prior evidence/checkpoints. A null next cursor becomes empty and must match the actual service contract.

## Prerequisites and files
PR #20 adds owner login, sessions, local/HTTPS Podman hosting and scoped Windows alerts; its complete scope is linked in that PR. Existing tracker/editing/reminder/scheduler features are preserved. New app/mcp_{config,stdio,sync,setup}.py, ingestion app/evidence.py and tests from original PR #18, unit/protocol/mapping tests, real subprocess/SQLite/CLI integration tests, a deterministic no-network fixture, MCP setup guide, illustrative profile, queue/testing docs. Application coverage gate is inherited from #20 and includes every app/companion module.

## Validation and bugs
122 combined automated tests pass locally with 100% executable source-line coverage across nine app/companion modules. Unit tests are separate from real subprocess, CLI, SQLite and existing HTTP tests. End-to-end local tests cover discovery -> approved tool -> normalization -> storage/checkpoint -> repeat deduplication. Raised bugs #21 (malformed project container) and #22 (deep/non-finite JSON handling) before their fixes; regression tests included. Keep issues open until validated stage integration.

## Unverified and remaining
No live Outlook/Calendar server configuration or authentication was supplied. HTTP/SSE/WebSocket/OAuth/newer-only protocols, auto-pagination/scheduling, real Windows execution and in-container server packaging are not implemented/verified. CLI sync writes its execution environment's database; a Windows host script does not access a Podman named volume automatically. A reviewed host-to-container bridge or HTTP adapter is still required if the real server is Windows-host-only. Do not claim that Outlook is connected or messages have been checked. The container currently includes Python only, not enterprise server dependencies.

## Integration
PR #18 is stacked on feature/local-login-selfhosting to show only evidence/MCP changes. After #20 is approved and integrated, retarget #18 to stage and rerun combined checks. Candidate excludes this document; retain this exact history and restore it on the retained feature branch after an approved merge. No branch promotion, merge or deployment in this change.
