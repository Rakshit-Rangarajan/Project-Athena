# Athena Office setup

## Planning and learning

Add commitments using Quick capture. Open **Office**, enter the focus time you have available, and select **Build plan**. Athena schedules between 09:00 and 18:00 in your configured timezone and avoids busy calendar blocks. Give a commitment an estimate to replace its 25-minute default. Waiting and blocked commitments appear in a follow-up list.

**Ask Athena** uses Microsoft’s Phi-3 Mini on your device. It sees a limited set of task titles, deadlines, calendar entries, active goals, activity totals, and your saved planning preferences. When a material detail is missing it can ask a focused follow-up. Choose **Answer with what you know** to get an answer using the details already provided. Pending conversations expire after an hour. The app discards the dialogue when it gives a final answer. Use **Summarize my day** for a recap based on your recorded work.

Use **Higher priority** and **Lower priority** to adjust similar commitments on future plans. Each commitment has one editable feedback vote. Deadline bands still apply. Save working preferences and a default focus budget if you want Athena to reuse them. **Clear learning** removes those preferences and feedback. Athena uses these records at inference time and keeps the downloaded model weights fixed.

## Calendar

- **Calendar → Import calendar file** accepts Outlook or other iCalendar feeds exported as `.ics` files. Import replaces the preceding file import. Recurring events are expanded for the current import window.
- For live sync, use a Microsoft Entra public-client app registered for your organization. Add `http://127.0.0.1:49173/calendar/callback` as a mobile and desktop redirect URI, using your actual port if different. If the portal requires an IPv4 loopback redirect to be added via the manifest, follow the [Microsoft loopback guidance](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url#localhost-exceptions). Configure delegated Microsoft Graph `Calendars.ReadBasic`. Your tenant controls consent.
- Set `ATHENA_MICROSOFT_CLIENT_ID` to the application ID and `ATHENA_MICROSOFT_TENANT_ID` to the tenant ID before launching the Windows server. Choose **Calendar → Connect Outlook** and finish sign-in. Athena syncs today and the next seven days every five minutes. Existing events remain visible after a failed sync. **Disconnect** removes the local token cache and Outlook events. Athena stores the cache using Windows DPAPI for the current user and masks private event titles.

## Windows companion

Run `Start-Athena-Companion.cmd` while Athena is running. The configured port must match the server.

| Shortcut | Action | Override variable |
|---|---|---|
| Ctrl+Alt+A | Open the searchable command palette | `ATHENA_HOTKEY_PALETTE` |
| Ctrl+Alt+Q | Focus Quick capture | `ATHENA_HOTKEY_CAPTURE` |
| Ctrl+Alt+S | Snooze the earliest due desktop reminder | `ATHENA_HOTKEY_SNOOZE` |
| Ctrl+Alt+Enter | Confirm completion of the top actionable commitment | `ATHENA_HOTKEY_COMPLETE` |
| Ctrl+Alt+V | Toggle spoken reminders | `ATHENA_HOTKEY_VOICE` |

The companion reports shortcuts already in use. To change one, set its environment variable before launch, for example `$env:ATHENA_HOTKEY_PALETTE = 'Ctrl+Shift+A'`. Use **Commands** or Ctrl+K inside Athena to open the palette without the companion.

Open **Voice** to preview Piper and enable spoken reminders. Speaking titles is optional. The companion uses Windows SAPI when Piper playback is unavailable. Quiet hours suppress reminder audio while keeping alerts visible. Equal quiet-hours start and end times allow audio all day.

Use **Listen for a command** in the companion for local speech recognition. Supported phrases include “plan my day,” “show calendar,” “show goals,” “show commitments,” “show reminders,” and “show activity.” This uses the Windows desktop speech recognizer and an installed speech language. For hands-free use, create or download a Windows keyword file for “Hey Athena” using the [Picovoice Console](https://console.picovoice.ai/), then set `ATHENA_PICOVOICE_KEY` and `ATHENA_WAKE_KEYWORD` to your access key and the keyword’s absolute path. Run `Start-Athena-Companion.cmd --wake`. The Porcupine runtime is bundled. A personal access key and Windows keyword file come from your Picovoice account.

## Goals, activity and export

Goals support daily or Monday-start weekly buckets, manual progress, and linked commitments. A minutes goal uses estimates from linked tasks completed during its period. In **Activity**, log offline work, meetings, focus or breaks manually. Optional Windows collection can measure idle time and app time. Turning on titles is a separate choice. Automatic samples expire after 14 days. Clear samples or remove manual entries from Activity.

**Settings → Download workspace JSON** exports commitments, plans, goals, calendar events, activity and preference data. OAuth tokens and pending conversations are excluded. Keep the export with your office data.

## Offline release contents

Double-click `Athena-Office-Setup-Windows-x64.exe`, complete the wizard, and open **Athena Office** from Start. The Inno Setup wizard installs for the current Windows user, uses an existing Python 3.12 x64 runtime when available, and offers an optional desktop shortcut. It stores office data in `%LOCALAPPDATA%\AthenaOffice\data` and keeps it when you uninstall. The Start shortcut opens your current session if Athena is already running on that port. To reuse data from a portable install, set `ASSISTANT_DATA_DIR` to that install's data folder before launching.

The Setup EXE and portable ZIP include the app, signed Python 3.12.10 installer, signed Microsoft Visual C++ runtime installer, dependency wheels, Phi-3 Mini Q4, and the two Piper voice files. The portable ZIP also contains a SHA-256 manifest. If your PC needs the Visual C++ runtime, open `runtime/vc_redist.x64.exe` from the application folder. The model and speech engines work locally after installation. Microsoft calendar sync requires internet access. The Athena Setup EXE is unsigned.

- [Microsoft Phi-3 Mini Q4 model and license](https://huggingface.co/microsoft/Phi-3-mini-4k-instruct-gguf)
- [Piper 1.8.0 source and license](https://github.com/OHF-Voice/piper1-gpl/tree/v1.8.0)
- [Cori Samuel voice model card and Hi-Fi TTS attribution](https://huggingface.co/rhasspy/piper-voices/blob/670c4b326e8dfbdbbe6c14a9c5f56d4bb93dcd05/en/en_US/hifi_tts_92/medium/MODEL_CARD)

## Unscheduled Teams calls

To enable call capture on Windows, add delegated Microsoft Graph `Presence.Read` to the same Entra app, set `ATHENA_TEAMS_PRESENCE=1` before launching Athena, and reconnect Microsoft 365. Tenant consent may be required. Athena checks your own presence about every 30 seconds. After an observed call, open **Activity → Teams calls to review** to adjust or dismiss the estimated interval. Confirming adds a local meeting time entry. Call audio and chat content are not collected. Unconfirmed estimates expire after 14 days. A call missed between samples or during a connectivity interruption can be entered under **Log time**.

## Unexplained time

In **Activity → Tracking preferences**, choose **Idle only** or **Apps**. When you return after roughly 15 minutes to two hours without input, Athena asks what you were doing under **Unexplained time**. The Windows companion shows a **What were you doing?** button for recent gaps. Select it to dictate locally, then review or type your answer before saving.

Athena uses your description to choose an activity category and links an open commitment if its title is the only match. In Activity you can choose a category yourself, skip commitment matching, or dismiss the gap. Athena skips intervals that overlap a busy calendar event and hides gaps already covered by a Teams call draft or a manual entry. Pending gaps expire after 14 days.

## Jira work logging

During Windows installation, open Jira Quick Connect or skip it and use the Start menu entry later. For Jira Cloud, enter the site URL, Atlassian email, and a Jira API token for site URL authentication. For Jira Data Center, enter the HTTPS base URL and a personal access token. Windows protects the saved settings for the current user.

In the Windows companion, choose **Listen for a command** and say **log my work**. Describe the activity when prompted, review the transcription, and select a Jira issue if several match. Enter the time spent in minutes. Athena suggests a start time by subtracting that duration from the current local time and shows it before submitting. Verify the issue and time, then confirm. If Athena cannot confirm the result, check the issue in Jira before retrying.
