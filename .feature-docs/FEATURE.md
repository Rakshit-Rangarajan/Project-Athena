# Reminder inbox

Scope: explicit offset-aware deadlines, normal/urgent check-in windows, due-soon and overdue escalation, persistent snooze (1–1440 minutes), rescheduling, completion suppression and audit records. All existing foundation features are included as prerequisites because release PR #7 is pending. Branch was created from master; this draft must wait for release promotion and rebase before integration.

Files: app/main.py, tests/test_reminders.py, tests/test_http.py. No external dependencies or model calls. Existing port and identity configuration retained.

Validation: 22 local unittest cases passed (13 existing, 9 new). Covers escalation boundaries, urgency, restart persistence, completion, invalid dates, offset normalization, audit, escaping and HTTP/CSRF validation.

Limits: dashboard reminders recompute on page load; no background notifications, context inference, IDE monitoring, automated replies or response assessment. Dates require an ISO timestamp with UTC offset. Default lead times are explicit baseline policy, not inferred task durations. Actual PC/Podman and visual browser QA not performed in this environment.

Integration: retain this branch. Save/remove this document before merging, then restore on the retained feature branch. It must not enter final stage/master trees. Draft PR will intentionally fail document-policy until integration preparation. No known product bugs found during this change; initial failed test was corrected test-fixture inheritance.
