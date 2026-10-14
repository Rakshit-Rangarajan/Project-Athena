# Task editing and activity timeline

## Scope and behavior
- Edit title, category, owner, due date and evidence/notes from a task detail page; preserve task ID, creation time and status.
- Validate fields and dates atomically; reject oversized input instead of truncating.
- Version-based conflict detection rejects stale edits with HTTP 409; status changes invalidate open edit forms.
- Existing databases gain a version column without losing tasks; initialization remains repeatable.
- Per-task timeline displays creation, status changes and edited field names in the preferred timezone, with escaping of user content.
- If reminder tables are available, include deadline/snooze history; due dates attached to reminder plans must be changed through reminder rescheduling.
- Unchanged edits produce no extra history entry; no external messaging or model calls.

## Files and configuration
app/main.py, tests/test_editing.py, tests/test_http.py. Existing identity file, uncommon port, SQLite volume and timezone preferences are used. No extra dependencies.

## Validation
23 local unittest tests pass: 13 existing and 10 new. Covers atomic validation, migration, preserved identity/status, stale edits, competing writers, escaping, isolated history, reminder guard/history and HTTP validation/CSRF.

## Integration and limitations
Draft waits on release PR #7. Branch was created from master and includes the stage foundation as prerequisites because master is not promoted yet. Rebase after release before integration. This feature is developed independently of reminder PR #8, which also modifies main.py and HTTP tests; resolve and rerun combined tests before either combined release. Reminder rescheduling must participate in version invalidation when integrated. No visual browser QA or actual desktop/Podman run performed here. No full before/after value snapshots or undo. No known product bugs found in this change.

This document belongs only on the feature branch. Save/remove it before merging; verify policy and tests, then restore on the retained branch after merge. Draft document-policy check is intentionally blocked until that step. Do not delete this branch.
