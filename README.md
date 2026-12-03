# Athena Office

Athena is a local Windows office workspace for commitments, goals, calendar, and focus time. It can suggest a plan around meetings, answer questions using a local model, and ask for missing details.

## Start on Windows

The [Windows x64 installer build from December 3, 2026](https://github.com/Rakshit-Rangarajan/Project-Athena/actions/runs/47033870314/artifacts/15686325362) was built from `master` at `2696249`. Sign in to GitHub with repository access, download the 2.55 GB archive, and extract it before running Setup. The Actions artifact expires March 3, 2027. The build and upload succeeded. Windows installation and feature testing are pending.

For newer builds, open the latest successful `master` run on the [Windows installer workflow](https://github.com/Rakshit-Rangarajan/Project-Athena/actions/workflows/windows-installer.yml) and download the Windows x64 artifact.

For the simplest install, double-click `Athena-Office-Setup-Windows-x64.exe` and follow the setup wizard. It installs everything offline for your Windows account and creates Start menu entries for Athena and its desktop companion.

For the portable ZIP or the source checkout, extract the ZIP if applicable, then run these commands in PowerShell from that folder.

```powershell
.\Install-Athena.ps1
.\Start-Athena.cmd
```

Open [Athena](http://127.0.0.1:49173). Run `Start-Athena-Companion.cmd` for global shortcuts and desktop reminders. Athena stores data in `data/tracker.sqlite3` relative to the app. To use a data folder from an earlier install, set `ASSISTANT_DATA_DIR` before starting Athena.

If port 49173 is in use, set `$env:ASSISTANT_PORT = '49174'` before starting the app and companion from the same PowerShell session.

The [office guide](docs/OFFICE.md) covers preference learning, Microsoft 365, voice, activity, and release contents. See the [original enhancement plan](docs/ATHENA_ENHANCEMENT_PLAN.md) and the [autonomy backlog](docs/AUTONOMY_BACKLOG.md) for product direction.

## Run the web workspace in Podman

```sh
podman build --format docker -t localhost/personal-assistant:latest -f Containerfile .
podman volume create personal-assistant-data
podman run -d --name personal-assistant -p 127.0.0.1:49173:49173 -v personal-assistant-data:/data localhost/personal-assistant:latest
```

The container includes the web workspace, calendar-file import, and rule-based planning. Use the native Windows package for the bundled model, voice, Windows activity sampling, and encrypted Microsoft calendar connection.

## Develop

```sh
python -m pip install -r requirements-web.txt
python -m app.web
python tools/test_coverage.py --output coverage-report
```

The API schema is at `/api/openapi.json`. `python app/main.py` still runs the original tracker entry point for existing scripts. On Windows x64 with Python 3.12, run `python tools/package_windows.py --fetch` to download the verified model files and build the offline ZIP. Add `--installer "C:\Path\To\ISCC.exe"` to also build the setup executable with Inno Setup 7.
