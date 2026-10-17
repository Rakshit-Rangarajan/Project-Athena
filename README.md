# Personal commitment assistant — first working build

The display name comes from `assistant_identity.json`. No code or data migrations are needed to rename it.

## Run with owner login

The first login mode is one local owner. Provision credentials interactively before starting the app:

```sh
python -m app.manage_owner --username rakshit
python -m app.main
```

Use Python 3.11+ with timezone data. Open http://127.0.0.1:49173/login. There is no default password. Existing task data remains in `data/tracker.sqlite3`; the owner command adds authentication tables without replacing commitments.

## Podman hosting options

[Owner setup and hosting guide](docs/SELF_HOSTING.md) covers Windows Podman, persistent storage, custom ports, HTTPS-proxy self-hosting, password reset, and Windows companion pairing. Compose templates are in `deploy/compose.yaml` and `deploy/compose.selfhost.yaml`. A running Podman machine and a Compose provider are required on Windows. Target-host/container verification is pending.

## Optional Linux session startup

After building the image, copy the `.volume` and `.container` Quadlet files from `deploy/` into `~/.config/containers/systemd/`, run `systemctl --user daemon-reload`, then `systemctl --user start personal-assistant.service`. Quadlet generates startup units from the included Install section. Manual stop: `systemctl --user stop personal-assistant.service`; it stays stopped until explicit start or the next session. Removing the Quadlet container file and reloading disables session startup. This is a Linux template, pending target-machine verification; Windows/macOS startup needs an OS-specific launcher.

## Working now

- Create local commitments in three categories; store owner, due date, status and notes.
- Today (due today and overdue), All commitments, and Waiting for views.
- Explicit status updates, task editing, activity history and persistent SQLite storage.
- Local owner login, session CSRF protection, password reset, and scoped Windows companion access.
- Phrase commands for today/waiting/all; add or replace aliases in Settings.
- Preferred form of address and configurable timezone.
- Centralized assistant name and responsive dashboard with text-labeled status colors.
- Local binding, request size limits, escaped content, form tokens and restrictive response headers.

## Not implemented yet

Native Action Center notifications, model inference, live MCP service wiring, reply detection, meeting recording/transcription, speech output, wake-word detection, theme switching, bundled fonts, exports and backups. Overdue scheduling, persistent snooze/dismissal, and the Windows companion are implemented; see docs/WINDOWS_ALERTS.md. No microphone is opened; no AI provider or work-service integration is connected. Settings label these capabilities unavailable rather than pretending they work.

## Check

```sh
python -m unittest discover -s tests -v
```

The [MCP setup guide](docs/MCP_SETUP.md) describes explicit stdio discovery and one mapped read-tool batch; live Outlook and HTTP/host-to-container wiring are still pending.

The ordered [implementation queue](docs/IMPLEMENTATION_QUEUE.md) tracks the remaining features.

The project intentionally uses no frontend JavaScript and no external Python packages for its core. Voice will need separate recognition models and a Python desktop companion. Do not enable background audio or transmit enterprise content while those components are unconfigured.

## GitHub version control and CI

`.github/workflows/ci.yml` runs Python tests on pushes and pull requests and builds/tests the Podman image. It does not deploy the app or upload task databases. CI runs on GitHub; inspect the current commit checks before release. Continuous deployment to your PC will need a target OS and a locally configured runner; no hosted deployment is configured.


## Integrated workspace candidate

Briefings, end-of-day summaries, search/saved views, task backup/restore, evidence review/source archives and separate meeting records are implemented in this stack component. See [workspace details](docs/WORKSPACE.md). Native model/MCP/voice execution and the guided setup wizard follow in separate stack components. Earlier “not implemented” notes above describe the previous baseline.
