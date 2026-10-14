# Feature/commitment-tracker

## Scope and features
- Local Python dashboard: Today, All commitments, Waiting for, Settings; responsive layout and labeled status colors.
- Three commitment categories: my promise, promise to me, request.
- Manual creation: title, owner, due date, status and source/context notes; canonical date storage.
- Status changes: open, in progress, waiting, blocked, completed; explicit completion only.
- Persistent SQLite records and audit events; atomic transactions, rollback and explicit connection cleanup.
- Today includes overdue and due-today tasks; undated items remain in All commitments.
- Waiting for includes uncompleted requests/promises to you and explicitly waiting tasks.
- Command aliases: today, waiting, all; editable aliases cannot grant service permissions.
- Personalization: preferred name and timezone; assistant_identity.json centralizes assistant display name.
- HTTP controls: local host allowlist, CSRF tokens, content escaping, size limits, invalid-input handling, restrictive headers and request timeout.
- Podman image: unprivileged user, persistent data directory, health check and uncommon localhost port 49173.
- Linux Quadlet session-start template; actual OS startup validation pending.

## Files and configuration
app/main.py; assistant_identity.json; Containerfile; deploy/*; tests/test_tracker.py; tests/test_http.py; README.md; docs/NEXT_STEPS.md.
ASSISTANT_DATA_DIR, ASSISTANT_BIND, ASSISTANT_PORT. Default timezone Asia/Kolkata.

## Tests and bugs
13 unit/HTTP regression cases. Issues #3 (Python 3.11), #4 (date normalization), #5 (malformed forms), #6 (connection cleanup). PR #1 targets stage. Integrated CI on PR #2 tests Python 3.11–3.13 and Podman.

## Limitations
No microphone, wake word, speech, AI inference, work-platform synchronization, scheduled reminders, task editing/snooze, exports, theme switch, bundled fonts or desktop notifications. No remote/multi-user authentication. Font and browser visual QA and PC startup remain unverified.

## Branch-only record
This document remains on the retained feature branch and must be removed before any later merge to stage/master; restore after that merge. Never interpret observed activity as completion.
