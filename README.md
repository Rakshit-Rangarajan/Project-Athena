# Personal commitment assistant — first working build

The display name comes from `assistant_identity.json`. No code or data migrations are needed to rename it.

## Run locally

Python 3.11+ with timezone data (tzdata on systems without an OS timezone database):

```sh
python app/main.py
```

Open http://127.0.0.1:49173. Stop with Ctrl+C. Data lives in `data/tracker.sqlite3`. Set `ASSISTANT_PORT` to change the port. If occupied, startup fails clearly without stopping another application.

## Run in Podman

```sh
podman build -t localhost/personal-assistant:latest -f Containerfile .
podman volume create personal-assistant-data
podman run -d --name personal-assistant -p 127.0.0.1:49173:49173 -v personal-assistant-data:/data localhost/personal-assistant:latest
podman stop personal-assistant
podman start personal-assistant
```

These commands have been prepared, not executed in this environment. No restart policy is enabled for manual runs. Windows/macOS require a running Podman machine first. Do not expose the host port to a network: this first build has no multi-user authentication.

## Optional Linux session startup

After building the image, copy both files from `deploy/` into `~/.config/containers/systemd/`, run `systemctl --user daemon-reload`, then `systemctl --user start personal-assistant.service`. Quadlet generates startup units from the included Install section. Manual stop: `systemctl --user stop personal-assistant.service`; it stays stopped until explicit start or the next session. Removing the Quadlet container file and reloading disables session startup. This is a Linux template, pending target-machine verification; Windows/macOS startup needs an OS-specific launcher.

## Working now

- Create local commitments in three categories; store owner, due date, status and notes.
- Today (due today and overdue), All commitments, and Waiting for views.
- Explicit status updates, including completion; persistent SQLite storage and audit events.
- Phrase commands for today/waiting/all; add or replace aliases in Settings.
- Preferred form of address and configurable timezone.
- Centralized assistant name and responsive dashboard with text-labeled status colors.
- Local binding, request size limits, escaped content, form tokens and restrictive response headers.

## Not implemented yet

Native Action Center notifications, task editing, model inference, MCP synchronization, reply detection, meeting recording/transcription, speech output, wake-word detection, theme switching, bundled fonts, exports and backups. Overdue scheduling, persistent snooze/dismissal, and the Windows companion are implemented; see docs/WINDOWS_ALERTS.md. No microphone is opened; no AI provider or work-service integration is connected. Settings label these capabilities unavailable rather than pretending they work.

## Check

```sh
python -m unittest discover -s tests -v
```

The project intentionally uses no frontend JavaScript and no external Python packages for its core. Voice will need separate recognition models and a Python desktop companion. Do not enable background audio or transmit enterprise content while those components are unconfigured.

## GitHub version control and CI

`.github/workflows/ci.yml` runs Python tests on pushes and pull requests and builds/tests the Podman image. It does not deploy the app or upload task databases. CI runs on GitHub; inspect the current commit checks before release. Continuous deployment to your PC will need a target OS and a locally configured runner; no hosted deployment is configured.
