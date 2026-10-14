# Task search and saved views

## New feature scope
Literal case-insensitive Unicode search across task titles, owners and evidence/notes. Combine owner substring, status, category and due-date filters. Default Active excludes completed tasks; All or a specific status is explicit. Due scopes: overdue (incomplete tasks due before local today), today, undated and next 7 days (tomorrow through day seven). Search results preserve existing task ordering and never modify task records or history. Create/update up to 20 named saved views; save stores filters, not cached results. Reopening reflects current task state. Names are exact/case-sensitive; saving an existing name updates its filters. Delete removes only the saved view, preserving tasks. Search and saved views are accessible in dashboard navigation.

## Existing foundation prerequisites
Manual commitment capture; persistent SQLite tasks/events/preferences/phrases; statuses; Today/All/Waiting views; query command aliases; centralized identity, preferred user address/timezone; host/CSRF checks; uncommon port; Podman packaging/startup examples and CI. Foundation release PR #7 is pending. Branch originates at master with stage foundation prerequisites; rebase after promotion before integration.

## Files/configuration
app/main.py, tests/test_search.py, tests/test_http.py. Adds saved_searches table with name/filter JSON. Existing identity, data directory and timezone retained. No dependency or model/service call. Limits: search text 240 characters, owner 200, saved view name 80, saved view count 20. Existing-name updates are allowed at the limit.

## Validation
26 local unittest tests pass (13 existing + 13 new): active/all/completed statuses, literal Unicode search and SQL-like text, combined filters, due-date boundaries, invalid filters, persistence/current results, updates/deletes and count limits, escaping, read-only task/history behavior, local-day changes, HTTP/CSRF and encoded saved-view names. No known product bugs found during implementation.

## Limits and integration
Search scans local task records; no semantic/vector search, pagination, service search, shared views or saved-view backup support. Saved views do not trigger reminders or external messages. No visual browser QA, desktop deployment or merges performed. Reconcile shared app/main.py and test_http.py changes with PRs #8–#10 and #12 and rerun combined tests before integration.

Feature-only document must remain on retained feature branch only. Save/remove before integration, verify policy/tests, then restore after merge without deleting this branch. Draft policy remains intentionally blocked until document removal. Nothing merged to stage/master.
