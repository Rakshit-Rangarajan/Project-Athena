# Original Athena plan: current implementation priority

This order reflects the user's request to prioritize the original plan, rather than additional convenience features. Core task tracking, deadline-driven reminders, editing/history and automated test coverage are already in stage. Backup/restore remains lowest priority in the separate convenience backlog.

1. **Connected work evidence through MCP.** Inventory the user's existing Outlook/calendar, Jira and Azure DevOps MCP configuration; implement read-only acquisition, source provenance, persistent evidence, deduplication and sync checkpoints. Diagnose Teams separately; its integration was optional. Start with deterministic Python ingestion. Live MCP access requires confirmed server configuration and authentication; no configuration is assumed.
2. **Approved selective AI interpretation.** Explicit Vertex AI or local Ollama adapters. Python handles deterministic work; models are invoked only where interpretation adds value. Proprietary data must not go to ChatGPT or free external models; no automatic model fallback.
3. **Context-aware commitments and assistance.** Derive proposed promises/requests and reply/progress evidence from connected sources, link calendar/ticket context, detect conflicting commitments and escalate reminders based on evidence. Preserve clear distinction between observed facts and inferred conclusions.
4. **Daily and end-of-day briefings.** Integrate the existing local briefing draft, then enrich summaries with connected evidence. Avoid claiming replies were checked without evidence.
5. **Conversational voice/text interaction.** Local speech recognition, spoken responses, optional wake keyword and push-to-talk; retain custom command phrases and centralized assistant naming. Microphone capture is opt-in and disabling releases it.
6. **Opt-in meeting assistance.** Local capture/transcription, separate meeting records, minutes and proposed tasks. Do not capture ignored prompts or create silent recording behavior.
7. **Always-on startup and real-PC pilot.** Configure Windows/Podman startup, reconnection and operational validation. Manual native sound/window checks are deferred and do not block feasible headless validation.

**Trust log is part of steps 1–6**, starting with source references and sync audit records and expanding to reasons for interpretations and actions. It is not postponed until after inferred automation.

Every implementation includes relevant unit tests, explicitly separated from integration tests, and a 100% application source-line coverage gate. Code review and required CI must pass. Ask the user before stage merges; no release promotion or PC deployment is implied.

## Started: deterministic evidence ingestion

`app/evidence.py` stores normalized records with source references, namespaces identities per provider, updates changed records, deduplicates repeated imports and commits evidence, checkpoint and sync audit counts atomically. Source timestamps require offsets and normalize to UTC. Invalid batches and storage failures preserve prior records/checkpoints. No model calls, network access, credentials or automatic task creation are included.

This is the first building block of MCP evidence sync, not a working live connector. The first service and MCP configuration still need confirmation. No existing user task database was modified by development tests.

For the updated sequence including owner login/self-hosting, use IMPLEMENTATION_QUEUE.md. This document preserves the original-plan prioritization history.

