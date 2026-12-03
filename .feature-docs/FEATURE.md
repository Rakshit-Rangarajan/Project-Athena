# Athena Office

This branch adds the Windows office workspace, local assistant, durable preference feedback, Microsoft Graph calendar integration, goals, activity, voice, desktop shortcuts, and Windows setup packaging.

## Delivered behavior

- The FastAPI dashboard preserves the existing tracker entry point and SQLite data. Day plans work around calendar events and use task estimates, focus budgets, and priority feedback.
- Phi-3 runs on the Windows device. Clarification threads retain their context, offer a best-effort answer, and expire. Users can inspect and clear their planning memory.
- Calendar pages support read-only Outlook with DPAPI-backed credentials, recurring iCalendar imports, private event masking, and meeting-aware planning. Live consent needs an Entra app registration.
- The Windows companion supports configurable global shortcuts, quiet hours, four speech profiles, Piper and SAPI, and optional Porcupine detection. The wake-word key and keyword file are supplied by the user.
- Goals support daily or weekly targets and linked commitments. Activity supports opt-in idle or app sampling, manual logs, and automatic retention. The workspace adds local-time deadlines, search, and JSON export.
- The portable ZIP and Inno Setup wizard include an offline x64 runtime. The source, runtime build instructions, and autonomy backlog are documented in `docs/OFFICE.md` and `docs/AUTONOMY_BACKLOG.md`.

## Verification

`tests/test_office.py` covers office routes, model clarification and feedback, calendar planning, goals, activity, export, notification state, and compatibility. Local Windows and Podman test suites passed. The browser smoke check exercised a real follow-up with the bundled model and Piper. The Athena Setup EXE is unsigned.
