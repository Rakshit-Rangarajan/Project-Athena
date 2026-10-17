# Owner login and Podman self-hosting

For the current easy setup, use [QUICK_SETUP.md](QUICK_SETUP.md). The Compose commands below are the advanced alternative and use a different volume/container name. Do not mix them with the wizard instance.

The first login option is one local owner account, as requested. There is no public signup, shared default password, external identity provider or AI authentication call. Tasks belong to that owner; this is not multi-user tenancy. New app startup requires an owner. Existing tracker data is preserved in the same volume. Stop other containers using that volume before running setup or upgrade commands.

## Windows / local Podman

Install Podman with a Compose provider and start its machine. From the repository root:

```powershell
podman compose -f deploy/compose.yaml build
podman compose -f deploy/compose.yaml run --rm --no-deps assistant python -m app.manage_owner --username rakshit
podman compose -f deploy/compose.yaml up -d
```

The setup command prompts interactively for a passphrase twice (at least 14 characters). Use a terminal that supports interactive Compose input. Open `http://127.0.0.1:49173/login`. Sign out using the dashboard button. The container runs as UID 10001, with a read-only root filesystem, a persistent `/data` volume, a loopback-published port, and no new privileges. Compose restart policy is provided; The wizard now offers optional Windows sign-in startup; these Compose templates still require a separately managed launcher. A stopped Podman VM cannot run the container.

For a different host port, set both configuration values before `up -d`:

```powershell
$env:ATHENA_HOST_PORT = '49174'
$env:ATHENA_PUBLIC_ORIGIN = 'http://127.0.0.1:49174'
```

The container stays on 49173; Host validation accepts the configured external origin. No common application port is claimed or stopped.

## Self-hosting behind your HTTPS proxy

Set `ATHENA_PUBLIC_ORIGIN` to the exact browser origin, for example `https://athena.example.com`, and run:

```powershell
$env:ATHENA_PUBLIC_ORIGIN = 'https://athena.example.com'
podman compose -f deploy/compose.yaml -f deploy/compose.selfhost.yaml up -d --build
```

The app remains published only on `127.0.0.1:49173`. Configure your host HTTPS reverse proxy to forward that address and preserve the configured public Host header. The app does not trust X-Forwarded-Host/Proto or arbitrary hosts. Secure cookies are enabled when the configured origin is HTTPS. Plain HTTP origins are accepted only for localhost/loopback. Your proxy must terminate TLS; this change does not provision a domain, certificate, tunnel or proxy service. A proxy running in a different container requires separate network configuration; do not change the app publication to all interfaces as a shortcut.

Always browse using the configured canonical origin. Do not change public origin while users are signing in. `/health` stays unauthenticated and reveals only `status: ok`; task, settings and alert data require a browser session or the specifically scoped companion token.

## Password reset and sessions

```powershell
podman compose -f deploy/compose.yaml stop assistant
podman compose -f deploy/compose.yaml run --rm --no-deps assistant python -m app.manage_owner --username rakshit --reset
podman compose -f deploy/compose.yaml up -d
```

Reset revokes browser sessions. Passphrases are salted with random bytes and hashed using scrypt (`n=131072,r=8,p=1`), not stored as plaintext. Sessions expire after eight hours and are stored as token hashes; one active browser session is supported, so signing in again revokes the previous session. Cookies are HttpOnly/SameSite=Strict, and application mutations require the session's own CSRF token. Login uses a separate anti-CSRF cookie/form token. Five failed attempts cause a five-minute account-wide cooldown that persists across restarts. Protect the data volume and host access: anyone able to edit the database or run the owner-management command controls the account. Passphrase recovery is an explicit host-admin reset, not an email workflow.

## Pair the Windows notification companion

Generate the scoped token inside the persistent volume, then copy it to a private folder on the Windows host. This token permits only reading alerts and performing snooze/dismiss; it cannot create tasks or access the dashboard.

```powershell
podman compose -f deploy/compose.yaml run --rm --no-deps assistant python -m app.manage_owner --pair-companion
podman compose -f deploy/compose.yaml up -d
podman compose -f deploy/compose.yaml restart assistant
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\Athena" | Out-Null
$containerId = podman compose -f deploy/compose.yaml ps -q assistant
podman cp "${containerId}:/data/companion.token" "$env:LOCALAPPDATA\Athena\companion.token"
$env:ASSISTANT_COMPANION_TOKEN_FILE = "$env:LOCALAPPDATA\Athena\companion.token"
python companion/windows_alerts.py
```

Restrict that host file's Windows permissions to your login account. Do not paste its contents into chats or commit it. Re-pairing rotates the token when the app restarts; copy the new file to the host again. For a different loopback publication, use the companion's `--port`. The Windows companion intentionally talks to the local Podman publication, not a remote domain; remote Windows alert pairing is not part of this release.

## Validation and limits

Run `python tools/test_coverage.py`. Auth unit tests live in `tests/unit/`; SQLite/HTTP behavior tests live in `tests/integration/`. Existing component tests remain in their current folders. The gate discovers every Python module under `app/` and `companion/` and requires 100% executable source-line coverage. This does not mean branch coverage, a penetration test, real Windows audio verification or proof of safe public exposure. Podman and target-host execution require platform verification before deployment.

References: [Python scrypt](https://docs.python.org/3/library/hashlib.html#hashlib.scrypt), [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html), [OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html), [Podman Compose](https://docs.podman.io/en/stable/markdown/podman-compose.1.html).
