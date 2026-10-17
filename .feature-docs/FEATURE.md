# Owner login and Podman self-hosting

Selected option: one local owner account, confirmed by user. New branch naming feature/<name>. Default remote remains master; this branch incorporates the current tested stage prerequisite before feature development. No stage/master/main update or deployment.

## Implemented
Interactive owner creation/reset without password arguments or a default password; salted scrypt; eight-hour hashed browser sessions with one active session; persistent five-attempt/five-minute login cooldown; cookie/form login CSRF; per-session mutation CSRF; logout and password-reset session revocation; authenticated task/settings/alerts; unauthenticated health only; scoped companion bearer token for alerts/actions; file pairing and rotation; configured canonical origin/Host validation, loopback HTTP or HTTPS self-hosting behind an existing proxy; Secure/HttpOnly/SameSite cookies; local Podman Compose profile, HTTPS configuration override, persistent data volume and loopback publication. Python only, no model/external-identity calls.

Existing foundation features retained: tracker, statuses, editing/history, reminder deadlines/inbox/snooze, scheduler/catch-up, dismiss and configurable repeating Windows companion. MCP evidence ingestion PR #18 is separate and is not claimed as integrated.

## Files/configuration
app/auth.py, app/manage_owner.py, app/main.py, companion/windows_alerts.py; tests/unit and tests/integration plus updated existing runtime/companion fixtures; dynamic nested test/application coverage discovery; Containerfile and compose files; setup, Windows pairing, testing and ordered implementation docs. ASSISTANT_PUBLIC_ORIGIN configures the canonical URL; ASSISTANT_COMPANION_TOKEN_FILE is read by the Windows helper. No real account or secret has been created or committed.

## Validation and review
82 combined automated tests pass, with 100% executable source-line coverage for all four app/companion modules. New unit tests validate actual scrypt, origin rules and cookies. SQLite/HTTP tests validate credential rules, hashed storage, throttling, expiry, revocation, login CSRF, per-session CSRF, unauthenticated privacy, scoped companion access, storage errors and provisioning. Tests are not all pure units. Compose YAML parsed locally; Podman and real Windows execution unavailable. Full browser UI and penetration testing remain unverified. Bug #19 was raised before correction: normalize default public-origin ports; covered by unit/HTTP regressions. Keep issue open until validated stage merge.

## Limits and next work
Single owner, not multi-user tenancy or Microsoft SSO. Eight-hour absolute sessions, no remember-me or email recovery; operator reset supported. No automatic Windows machine/startup registration yet. Existing HTTPS proxy/certificate/domain configuration required for remote self-hosting. Signed-in browser sessions and companion scopes are separate. User selected Outlook/Calendar via existing Claude Code MCP configuration next; actual redacted server entry/tool schema is still required. No claim of continuing execution after this session.

## Integration
Candidate excludes this document to satisfy branch policy. Retain the feature branch and this exact historical document; restore it after an explicitly approved stage merge. Ask before merging previously conflicting drafts. All remaining work is ordered in docs/IMPLEMENTATION_QUEUE.md; backup last.
