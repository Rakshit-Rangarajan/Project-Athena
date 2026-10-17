# Sequential implementation queue

Python performs deterministic work. Use an approved local Ollama or Vertex AI adapter only when language interpretation adds value. No fallback to unapproved external models. Every new feature needs behavior-focused unit tests, relevant integration tests, 100% application source-line coverage, code review and a separate feature PR. Ask before merging a previously conflicting draft. Do not deploy to the PC or promote the release implicitly.

1. **Owner login and Podman self-hosting** — selected local owner account; secure password storage, sessions, logout, scoped companion access, local and HTTPS-proxy configuration. Current change; target-host validation pending.
2. **Live MCP evidence sync** — extend ingestion PR #18 with explicit stdio discovery/mapped batch sync; live service configuration and transport/host-to-container wiring are still needed; connect one existing approved MCP server, then Outlook/calendar, Jira and Azure DevOps; resolve Teams separately. Needs first service plus server transport, tool schema and local authentication configuration. No credentials in GitHub or chat.
3. **Approved AI runtime adapters** — Ollama and Vertex AI with explicit provider/model configuration, no silent fallback; deterministic Python routing first.
4. **Context-aware assistance** — evidence-linked promises/requests, follow-up timing, uncertain-case questions, progress/check-in handling and conflicts. Suggestions must not assert unobserved work or replies.
5. **Briefings and end-of-day summaries** — revisit existing PR #10; integrate current stage and evidence rather than rebuilding its feature.
6. **Full trust log** — decision provenance, source links, confidence and correction history.
7. **Windows startup/recovery** — reliable Podman-machine/container/companion startup and PC validation; current alert catch-up remains in place.
8. **Voice** — push-to-talk, speech-to-text/text-to-speech through local Python components, optional configurable wake word, microphone release when disabled.
9. **Meetings** — scheduled opt-in prompts plus manual capture, local transcription, separate meeting records/minutes, linked tasks/reminders. Ignored prompts never record.
10. **Additional drafts** — integrate search/saved views PR #13 when appropriate; task backup/restore PR #12 is last per user priority. PR #8 was redundant with #14 and is not a new feature.

Status is per component: built is not merged, merged is not deployed, and mocked desktop tests do not validate actual Windows sound or rendering. Work does not continue autonomously after an inactive session ends.
