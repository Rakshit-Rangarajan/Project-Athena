# Automated behavior checks and line coverage

Run `python tools/test_coverage.py` from the repository root. Python standard-library unittest and trace are used; no runtime dependencies or AI calls are added. The command fails if tests fail or either `app/main.py` or `companion/windows_alerts.py` falls below 100% executable-line coverage. The same gate runs on Python 3.11–3.13 and in Podman. Annotated reports are written to `coverage-report/` (ignored by git). Thread tracing includes HTTP request-handler and concurrent edit tests.

For the original 42-test baseline, run `python tools/test_coverage.py --baseline --fail-under 0 --output baseline-report`. The baseline omits companion, scheduler-worker and runtime tests added by this feature. Local Python 3.12 baseline: 92% app line coverage, companion not exercised.

New behavior checks cover alert callbacks, fresh action tokens, network failures/reconnection, repeat interval boundaries, snooze setting updates, removal/replacement of alert windows, request transport, proxy bypass, scheduler stop/retry behavior, startup shutdown cleanup, port errors, CLI validation and command/unknown HTTP routes. Desktop, HTTP transport and worker objects are mocked only where necessary to test logic without an actual Windows session or long-lived server.

100% line coverage is not 100% branch coverage, proof of correctness or native UI/audio validation. The report does not measure branches. Windows rendering and audible sound remain unverified and do not block these headless checks. Browser end-to-end automation remains deferred. Existing tests exercise real temporary SQLite databases and local HTTP servers for persistence, concurrency and request validation.
