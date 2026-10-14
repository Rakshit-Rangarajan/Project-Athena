# Daily briefing

## Feature scope
Local read-only daily briefing, accessible through the dashboard and /briefing.json. Groups saved active commitments into overdue, due today, upcoming, undated, blocked and waiting. Date-based groups partition active work; blocked/waiting may overlap, but total active count counts unique tasks. Each item gives a reason grounded in its saved date/category/status. Completed count means currently marked completed, not completed today. No prioritization or progress inference is claimed. A reply has not been checked unless a future service integration supplies that evidence.

## Existing prerequisites
This branch includes the stage foundation: manual commitment capture, explicit statuses, persistent SQLite tasks/preferences/events/aliases, Today/Waiting/All views, command aliases, configurable identity and user address, host/CSRF checks, uncommon port 49173, Podman packaging/startup examples and CI. Release PR #7 has not promoted these prerequisites to master. This branch was created from master and must be rebased after promotion before integration.

## Files and configuration
app/main.py, tests/test_briefing.py, tests/test_http.py. Existing identity, data directory and timezone settings retained. No dependencies, database migration, model calls, external writes or notifications added. JSON exposes a minimized local briefing without task notes.

## Validation
23 local unittest tests passed (13 existing, 10 new): empty data, date/status grouping, unique totals, timezone midnight boundaries, naive-time rejection, honest waiting explanations, read-only behavior, completion refresh, HTML escaping, deadline order and HTTP/JSON/host checks.

## Limits and integration
Briefing is generated on request, not scheduled delivery. No calendar/Jira/IDE sync, capacity prediction, real-time reply detection, end-of-day historical completion report or browser visual QA. Integration with pending PRs #8 and #9 requires resolving app/main.py and tests/test_http.py overlap and running the combined suite. No known product bug found during this feature.

This feature-only document must remain on the retained feature branch. Save/remove before integration and restore after merging. Do not delete the branch. Draft document-policy CI remains intentionally blocked until the document is removed for integration. No stage/master merge or PC deployment performed.
