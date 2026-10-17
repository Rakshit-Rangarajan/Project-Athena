# Implementation and pilot status

Built in the guided-setup feature stack, pending review/merge:

1. Owner login and hardened Podman hosting (existing PR #20 prerequisite).
2. MCP ingestion/stdIO mapping (existing PR #18 prerequisite), native host-to-container bridge and guarded Claude Code/Vertex transport.
3. Explicit Vertex AI and loopback Ollama interpretation, no automatic provider fallback.
4. Evidence inbox with conservative promise/request/date suggestions, explicit confirmation, unknown-owner/deadline questions, manual progress statuses and meeting interval overlap hints.
5. Integrated daily briefing draft plus event-based end-of-day summary.
6. Source version archive, provenance-linked task confirmation and review/correction history.
7. Guided setup, diagnostics, optional Windows sign-in container startup, full backup and upgrade recovery.
8. Bounded foreground local transcription, spoken local task queries, optional transcript wake-keyword filtering, local text-to-speech.
9. Separate meeting schedules/agenda/minutes, explicit single-use recording consent and linked local microphone transcripts.
10. Integrated search/saved-view and task backup/restore draft implementations.

Still requires accounts/devices: real Outlook/Calendar, Jira, Azure DevOps and optional Teams tool schemas/authorization; actual Vertex/Ollama access; Windows Podman/login/startup, alert and audio checks. No actual account connection or PC deployment is claimed.

Unimplemented enhancements: reliable automatic reply/thread/progress interpretation and calendar-to-meeting scheduling, service-specific automatic sync scheduling/backfill, native Action Center delivery, system/remote-party audio capture and diarization, continuous wake listening, bundled licensed fonts and manual theme switching. The current voice wake mode is a bounded foreground filter. Meeting minutes can be entered manually or generated as review-required suggestions from an explicitly selected transcript.

Python handles deterministic work. AI is only invoked explicitly. Every app/companion module remains subject to 100% executable source-line coverage; that is not branch coverage or hardware validation. New feature PRs are stacked for review. Existing conflicting drafts are not merged implicitly. Retain feature branches and their historical feature documents; do not promote `stage` to the release branch without approval.
