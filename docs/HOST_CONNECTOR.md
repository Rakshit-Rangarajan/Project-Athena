# Native host connector: Vertex, MCP and local voice

The backend uses no AI for storage, queries, reminders, review, search, briefings, conflict comparisons or backup. `Host.cmd reason` is an explicit interpretation request. `Host.cmd sync` uses a model only when `transport` is `claude`; direct `stdio` uses Python. No periodic sync task or microphone listener is installed automatically.

## Vertex sign-in

Install native Claude Code 2.1.295+ (not a `.cmd`/`.bat` wrapper) and gcloud. Use `gcloud auth application-default login` on the host. Configure Claude Code's Vertex path with `/login` or `/setup-vertex` and inspect `/status` for the selected Google project/region/model. Application Default Credentials, IAM permissions, enabled APIs, model access and quota are user/organization setup requirements. Claude subscription sign-in alone is not proof of Vertex configuration.

The bridge launches a fresh restricted, nonpersistent headless session in a private temporary workspace with an explicit model and environment: `CLAUDE_CODE_USE_VERTEX=1`, `ANTHROPIC_VERTEX_PROJECT_ID`, `CLOUD_ML_REGION`, `ANTHROPIC_MODEL`, and `CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK=1`. Unrelated API keys and alternate-provider environment variables are not inherited. Existing managed enterprise policy remains in force. No arbitrary project/user settings or hooks are loaded by the restricted invocation. Temporary copies contain only the chosen server entry; they are removed after the call.

Plain interpretation has no built-in tools and denies MCP tools. An MCP session loads only the selected entry via strict config. A fail-closed PreToolUse hook checks the exact `mcp__SERVER__TOOL` name and the complete argument object, permits one call, and denies all other/repeated operations. A matching PostToolUse hook captures the actual response for deterministic JSON field mapping. Claude prose is never parsed as source records. The minimum version is enforced because fail-closed `onFailure` hooks require it. Unsupported CLI behavior fails instead of weakening permissions. Calls have a 120-second timeout and process-tree cleanup on interruption/failure; real Windows lifecycle behavior still requires a pilot.

MCP server sign-in is separate from Vertex ADC. Authenticate with the chosen MCP in Claude Code first and confirm it works there. HTTP/OAuth compatibility belongs to the installed Claude Code/server combination; Athena does not implement every transport, refresh flow or enterprise authorization itself. The raw tool response must contain `structuredContent` or one JSON text block matching the reviewed mapping. If a server's response shape differs, sync fails rather than asks a model to invent a shape.

For stdio servers, inspect available tools with `python -m app.mcp_setup discover --config PATH --server NAME`. Inventory is safe JSON inspection and does not launch the server. Discovery and sync launch the explicitly selected trusted server program, so review its command/environment first. The custom direct client supports the 2025-06-18 handshake only. For Claude transport inspect real tool names/schemas in the already configured Claude session. Server/tool names in the guarded bridge support letters, digits, `_` and `-`.

## Host settings and profiles

The wizard writes a local file shaped like:

```json
{
  "url": "http://127.0.0.1:49173",
  "token_file": "C:\\Users\\YOU\\AppData\\Local\\Athena\\host.token",
  "ai": "vertex",
  "vertex": {"project": "YOUR_PROJECT", "region": "YOUR_REGION", "model": "YOUR_PINNED_MODEL"},
  "transport": "claude",
  "mcp_config": "C:\\private\\approved-mcp.json",
  "mcp_project": null,
  "server": "YOUR_SERVER"
}
```

Optional `vertex.claude` selects the native executable path. Ollama uses `ai: "ollama"`, `model: "INSTALLED_MODEL"`, optional loopback-only `ollama_url`; `transport: "stdio"` remains available without any model. `ai: "off"` is the default. `--config PATH` allows separate local connector settings for different servers; share the paired token deliberately and use distinct profile provider namespaces.

Copy `examples/mcp-read-profile.json` privately and replace every placeholder with the actual server read-tool schema. Review both the tool's real behavior and exact arguments. Tool names/annotations are not an authorization or read-only guarantee. Each command processes one batch of at most 1,000 records. No automatic mailbox-wide backfill or server-specific thread correlation is performed. The backend checkpoint is read before a sync and compared atomically when committing; a concurrent stale batch is rejected. Do not run multiple unrelated streams under one provider name. Uploads are bounded, ignore environment proxies, reject redirects and preserve the previous cursor on mapping/storage errors.

Open the Evidence inbox to inspect originals, conservative pattern/date suggestions, and AI output. User confirmation supplies the task title/category/owner/date; unknown values stay unknown. Dismissals and confirmations are version-specific. Updated evidence appears again, while archived originals remain in Review history. A text phrase, Git activity hint or model suggestion never marks work completed or proves a reply was received.

## Local text, IDE metadata and audio

`Host.cmd import --file PATH` imports UTF-8 text for review. `Host.cmd reason --file PATH` sends only that explicitly selected input to the configured provider and stores original input, provider/model label and suggestions. The combined saved text must fit the 100,000-character evidence limit. Never send proprietary content to an unapproved project/model. No source content or credentials are printed by Athena's CLI failure handler.

`Host.cmd git --repository PATH` imports tracked-change count and latest commit ID/time only. It does not transmit filenames, source, commit messages or remote URLs. Metadata is an activity hint, not proof of progress/inactivity.

`requirements-voice.txt` lists optional Vosk/sounddevice/pyttsx3 dependencies. Install approved versions in a host virtual environment if required by policy; Athena does not install them automatically. Supply an existing local Vosk model directory. `record` captures the default microphone into local speech recognition and uploads **text only**; no audio file or cloud speech API is used. A meeting recording additionally consumes one browser-authorized five-minute consent grant before opening the microphone. An error, expired grant, ignored prompt or restart never reuses consent. If the device/model fails after consuming a grant, reauthorize explicitly.

`listen` captures one bounded foreground utterance, optionally filters on `--wake`, then calls the backend's read-only phrase aliases and speaks at most ten returned titles with local pyttsx3. Unknown phrases ask for an alias. It cannot change status or send messages. `speak --file PATH` reads local text aloud. Sessions are at most 600 seconds and release the microphone when they finish, fail or receive Ctrl+C. The assistant name in `assistant_identity.json` supplies the default keyword; `wake_word_override` or local `wake_keyword` can override it. This is transcript keyword filtering after a bounded session, not a continuously running dedicated wake-word detector.

Meetings support manually entered schedules/agenda/minutes and exact interval overlap hints. MCP-derived calendar events are not silently converted into recording appointments. Foreground default-microphone capture does not include system/remote-party audio, diarization or reliable speaker labels. For long meetings use explicit segments; automatic meeting minutes can be requested with `reason` on a local transcript and must be reviewed before saving/creating tasks.
