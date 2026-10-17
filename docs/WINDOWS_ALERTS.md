# Windows + Podman overdue alerts

Pair the companion with the local owner deployment using [SELF_HOSTING.md](SELF_HOSTING.md) and set `ASSISTANT_COMPANION_TOKEN_FILE` before starting it. The old unauthenticated companion flow is no longer available in a running app. Run the main app in Podman using the README commands, publishing only 127.0.0.1:49173 and retaining the data volume. Start the Podman machine first. Run a single companion in your logged-in Windows session using Python 3.11+ with tkinter:

```powershell
python companion/windows_alerts.py
```

For a custom published port use `--port`. The container and host port should match the app port for the existing Host validation. Keep both the container and companion running. No startup registration is performed. The companion communicates only with the loopback endpoint, bypasses proxy configuration, and reads a process form token before each action. No model calls or microphone access.

Set explicit offset-aware reminder deadlines in the dashboard. Overdue tasks produce persistent alert windows with Dismiss and Snooze. Dismiss does not complete the task; changing its deadline makes it eligible again. Closing an alert window performs Dismiss. Snooze minutes and sound repeat minutes are configurable in Settings (defaults 10 and 5). Missed overdue tasks return after startup; dismissed tasks remain dismissed, and snoozes remain in effect until their saved expiry. Completed tasks disappear. Sound uses Windows SystemExclamation and respects OS sound settings. This feature does not guarantee an audible alert when the session is locked, muted, asleep, or signed out.

Validate on Windows before release: volume persistence, host port forwarding, dismiss/snooze controls, sound repeats, restart catch-up, completion suppression, deadline changes, container interruption and reconnection. Windows native execution has not been verified in the development environment. The companion uses Tk application windows, not Action Center notifications.

