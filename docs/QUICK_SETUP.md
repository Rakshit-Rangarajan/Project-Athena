# Guided setup and recovery

Run `Setup.cmd` from an extracted permanent source folder on Windows, or `python -m app.setup` on Linux/macOS. Python 3.11+ and timezone data are required. Install Podman Desktop/Podman first; Windows/macOS also need the Podman VM prerequisites. Setup starts/initializes the default machine when no machine is running. If multiple machines/connections exist, select the intended connection yourself before setup; the wizard does not guess which unrelated environment to alter.

The guided instance uses container `athena`, image `localhost/athena:local`, volume `athena-data`, and loopback port 49173. These names differ from the older Compose templates. Do not mix their volumes or start two instances on the same port. Existing containers must carry Athena's managed label or the wizard refuses to replace them. Setup never removes a volume, stops an unrelated service or resets an existing owner. If port 49173 is occupied, resolve that conflict or use the separately documented custom-port Compose setup.

First setup builds the local image, creates the named volume, runs interactive owner provisioning (passphrase twice, at least 14 characters), rotates the scoped host token, copies it to the native user's Athena directory, starts the hardened container and waits for health. The wizard then offers optional host configuration. Passwords are not command arguments. Google/MCP credentials are not mounted into Podman.

Host configuration lives at `%LOCALAPPDATA%\Athena\host.json` on Windows (`~/.config/Athena/host.json` elsewhere). The host bearer is in `host.token` next to it. POSIX files use mode 0600; Windows uses a per-user ACL. Do not share that directory or commit those files. The token can upload evidence, read sync checkpoints/local task-query results and consume meeting recording consent; it cannot log in, change tasks/settings, grant recording consent or obtain the companion token. Treat it as access to your work data. Rotate with `podman exec athena python -m app.manage_owner --pair-host`, securely recopy `/data/host.token` and update the host file. Server revocation takes effect on the next request. It is distinct from the alert companion token.

## Everyday commands

- `Setup.cmd doctor`: reports installed executables, config/token presence and container state. It never prints secrets or claims a live auth check.
- `Setup.cmd configure`: replace host settings explicitly; keeps the database and token.
- `Setup.cmd start` / `stop`: managed container lifecycle, starting the Podman machine as needed.
- `Setup.cmd startup-on` / `startup-off`: opt-in Windows user sign-in launcher. It starts the VM/container; it does not turn on microphones, AI, MCP polling or the alert companion. Keep the source folder and Python path stable. `unless-stopped` alone does not start a stopped Windows VM.
- `Setup.cmd backup`: consistent full SQLite snapshot inside `/data`, then a protected copy in the user's Athena directory. It includes owner password hashes, sessions and work data. Protect it like the live database.
- `Setup.cmd upgrade`: build the new image, snapshot the live database, stop/remove only the labeled container, provision only if no owner exists, re-pair host access and recreate the container on the same persistent volume.

An interrupted upgrade leaves the volume and pre-upgrade snapshot intact. Rerun setup after fixing the reported dependency/port issue. If a temporary `athena-pair` container was left by an abrupt system shutdown, inspect it and remove that temporary container before rerunning; never remove the data volume. A normal failed copy cleans up its temporary container. The wizard does not silently delete unknown containers.

## Full recovery

The web Backup page exports tasks/history only, with a preview and duplicate-import protection; it excludes auth, reminders, evidence and meeting records. The CLI snapshot is the full database. These formats are intentionally different.

For full recovery, stop Athena, make another backup if possible, copy the chosen consistent `.sqlite3` snapshot into the volume as `/data/tracker.sqlite3`, and preserve ownership for UID 10001. Use a temporary `podman create -v athena-data:/data localhost/athena:local` container and `podman cp` if the VM volume is not directly accessible. Do not overwrite a live database or combine it with stale `-wal`/`-shm` files. Prefer a fresh named volume and a manually recreated container when restoring an uncertain/damaged store; retain the old volume until verified. Never use volume deletion as a repair step.

Revoke restored browser sessions/reset the owner with interactive `app.manage_owner --username NAME --reset`, and rotate host/companion tokens. Restart and verify tasks, evidence history, reminders and login. Schema downgrade/rollback across arbitrary future versions is not automatic; retain the previous source/image alongside backups.

Remote self-hosting requires an HTTPS reverse proxy and the exact public origin from [SELF_HOSTING.md](SELF_HOSTING.md); the simple wizard intentionally publishes only loopback. Do not expose port 49173 on every interface as a shortcut.
