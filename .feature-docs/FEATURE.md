# Local task backup and restore

## New feature behavior
Download a versioned JSON task backup with source IDs, titles, categories, owners, due dates, status, evidence/notes, creation timestamps and per-task events. Upload a JSON file to preview its count and first 20 task summaries. Only a signed preview can be confirmed. Confirmation adds tasks with fresh IDs and remaps event references; existing work is preserved. Restore records an audit event on each new task. All insertions and the duplicate marker are one transaction. Invalid backups, altered/expired previews and repeat imports of the identical normalized backup are rejected. Concurrent attempts to import the same backup only succeed once. No uploaded filename is used as a filesystem path. Import limit: 1 MiB, 1,000 tasks, 10,000 history entries. Export also validates these limits so a downloaded backup can be imported.

## Prerequisite features included
Stage foundation: manual commitment tracker with Today/All/Waiting views, statuses, SQLite persistence, preferences and command aliases, centralized identity/user address, uncommon port, host/CSRF checks, Podman packaging and CI. Foundation release PR #7 is still pending. Branch was created from master with foundation prerequisites, and needs rebasing after promotion before integration.

## Files/configuration
app/main.py, tests/test_backup.py, tests/test_http.py. New local restored_backups table stores import fingerprints and timestamps. Existing data directory and identity configuration used. No external dependencies, service writes or model calls.

## Validation and bugs
28 local unittest tests passed: 13 existing + 15 new. Covers round-trip fidelity, ID/history remapping, preservation, durable duplicate rejection, concurrent duplicate imports, signed previews, invalid formats/content/history/limits, timestamp normalization, atomic storage rollback, escaping, upload/preview/confirm/attachment and HTTP validation/errors. Bug #11 was raised before its fix: a non-ASCII signature caused compare_digest TypeError and disconnected HTTP requests. Fix validates a 64-character lowercase hexadecimal signature before comparison. HTTP regression retained; issue stays open until stage merge.

## Limits and integration
This is a task backup, not a complete installation backup. It excludes preferences, assistant identity, credentials, reminder plans and reminder history. Backups are plaintext and contain task notes. Duplicate protection applies only to identical normalized backups; different/overlapping backups may duplicate tasks. Preview signatures expire on app restart. No background backup schedule, encryption or visual browser/PC deployment verification. Integrate overlap with PRs #8–#10 and rerun the combined suite before release.

Feature-only document must not be present in final stage/master trees. Save/remove before merge, verify checks, then restore on this retained feature branch. Draft document-policy check intentionally remains blocked until integration preparation. No branch merge or deployment performed.
