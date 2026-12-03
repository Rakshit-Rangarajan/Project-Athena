# Project Athena — Enhanced Plan
**Local SLM + Decision Model + Voice + Teams/Outlook + Global Hotkey + Full-Day Intelligence**

---

## 1. High-Level Architecture (Local-First)

```
┌─────────────────────────────────────────────────────────────────────┐
│                         PROJECT ATHENA (v2)                         │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐             │
│  │  HTTP API    │  │  Background  │  │  Global      │             │
│  │  Server      │  │  Workers     │  │  Hotkey      │             │
│  │  (FastAPI)   │  │  (APScheduler)│  │  Listener    │             │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘             │
│         │                 │                 │                      │
│         ▼                 ▼                 ▼                      │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │                    CORE SERVICES LAYER                        │   │
│  │  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌────────┐  │   │
│  │  │ Commitment  │ │ Calendar    │ │ SLM/Decision│ │ Voice  │  │   │
│  │  │ Tracker     │ │ Sync        │ │ Engine      │ │ TTS    │  │   │
│  │  └─────────────┘ └─────────────┘ └─────────────┘ └────────┘  │   │
│  │  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌────────┐  │   │
│  │  │ Goal        │ │ Activity    │ │ Notification│ │ Config │  │   │
│  │  │ Manager     │ │ Monitor     │ │ Dispatcher  │ │ Store  │  │   │
│  │  └─────────────┘ └─────────────┘ └─────────────┘ └────────┘  │   │
│  └─────────────────────────────────────────────────────────────┘   │
│         │                 │                 │                      │
│         ▼                 ▼                 ▼                      │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │                    DATA LAYER (SQLite + Encrypted)            │   │
│  │  tracker.sqlite3  │  goals.sqlite3  │  calendar_cache.sqlite3 │  │
│  │  voice_prefs.json │  oauth_tokens.enc │  activity_log.sqlite3  │  │
│  └─────────────────────────────────────────────────────────────┘   │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 2. UI Design & Pages

### 2.1 Page Map

| Route | Purpose | Key Components |
|-------|---------|----------------|
| `/` | **Dashboard** (default) | Today's commitments, Goals progress, Next meeting, Voice status, Quick-add |
| `/today` | Today view | Commitments due today + overdue, time-blocked view |
| `/goals` | Daily/Weekly Goals | Goal CRUD, progress bars, completion history |
| `/calendar` | Calendar Sync | OAuth status, Today's events (Outlook/Teams), Sync controls |
| `/activity` | Full-Day Intelligence | Work hours, Idle timeline, Meeting classification, Offline logs |
| `/settings` | Configuration | Assistant name, Timezone, Voice (TTS), Hotkey, SLM model, OAuth |
| `/voice` | Voice Playground | Test TTS, Record wake-word, Reminder voice profiles |

### 2.2 Dashboard Layout (Single-Page, Server-Rendered)

```
┌────────────────────────────────────────────────────────────────────┐
│  ATHENA  ◢  [Global Hotkey: Ctrl+Alt+A]  [🔊 Voice: ON]  [⚙]      │
├──────────────────┬─────────────────────────────────────────────────┤
│                  │                                                 │
│  TODAY'S FOCUS   │  ┌─ NEXT MEETING ──────────────────────────┐   │
│  ┌────────────┐  │  │  📅 10:00 - 11:00  Team Standup         │   │
│  │ 1. Finish  │  │  │  📍 Teams  •  15 min prep needed       │   │
│  │    PR #234 │  │  └──────────────────────────────────────────┘   │
│  │ 2. Review  │  │                                                 │
│  │    specs   │  │  ┌─ GOALS PROGRESS ────────────────────────┐   │
│  │ 3. 1:1 w/  │  │  │  🎯 Deep Work:  ████████░░  80% (4/5h) │   │
│  │    Sarah   │  │  │  🎯 Inbox Zero:  ██████░░░░  60% (12/20) │   │
│  └────────────┘  │  └──────────────────────────────────────────┘   │
│                  │                                                 │
│  QUICK ADD       │  ┌─ COMMITMENTS DUE TODAY ──────────────────┐   │
│  ┌────────────┐  │  │ ☐ 09:00  Submit expense report      [W] │   │
│  │ Title: ___ │  │  │ ☑ 10:30  Code review PR #234        [D] │   │
│  │ Due:  [📅] │  │  │ ☐ 14:00  1:1 with Sarah             [P] │   │
│  │ Type: [▼]  │  │  │ ☐ 16:00  Write weekly update        [W] │   │
│  │ [Add]      │  │  └──────────────────────────────────────────┘   │
│  └────────────┘  │                                                 │
│                  │  ┌─ VOICE REMINDERS ─────────────────────────┐   │
│  IDLE TRACKER    │  │  🔊 Next: "Expense report due in 15 min" │   │
│  ████████░░ 82%  │  │  🎤 Wake word: "Hey Athena"              │   │
│  Active: 4h 23m  │  │  🔇 Snoozed: 2 reminders                  │   │
│  Idle: 1h 07m    │  └──────────────────────────────────────────┘   │
│                  │                                                 │
└──────────────────┴─────────────────────────────────────────────────┘
```

### 2.3 Responsive Breakpoints
- **≥1200px**: Three-column (Focus | Main | Side)
- **768-1199px**: Two-column (Focus+Main | Side)
- **<768px**: Single-column stack

---

## 3. Keyboard Shortcut System (Global Hotkey)

### 3.1 Hotkey Specification
| Action | Default Shortcut | Customizable |
|--------|------------------|--------------|
| **Open Command Palette** | `Ctrl+Alt+A` | Yes (Settings) |
| **Quick Capture** | `Ctrl+Alt+Q` | Yes |
| **Snooze Current Reminder** | `Ctrl+Alt+S` | Yes |
| **Complete Top Commitment** | `Ctrl+Alt+Enter` | Yes |
| **Toggle Voice** | `Ctrl+Alt+V` | Yes |

### 3.2 Command Palette (HEx-Style)
```
┌────────────────────────────────────────┐
│  > Athena Command Palette              │
│  ────────────────────────────────────  │
│  🎯  Set today's focus                 │
│  📝  Add commitment                    │
│  🎤  Voice: "What's my day?"           │
│  📅  Show calendar                     │
│  ⏸  Snooze all 15 min                 │
│  📊  Show activity report              │
│  ⚙  Settings                           │
│  ────────────────────────────────────  │
│  Type to filter...                     │
└────────────────────────────────────────┘
```
- **Trigger**: Global hotkey (`Ctrl+Alt+A` default)
- **Behavior**: Overlay window, fuzzy search, Enter to execute, Esc to dismiss
- **Implementation**: `pynput`/`keyboard` listener + `tkinter`/`webview` overlay (no Electron)

### 3.3 Voice Activation (Wake Word)
- **Wake phrase**: "Hey Athena" (configurable)
- **Engine**: `porcupine` (Picovoice) — offline, lightweight, Windows/macOS/Linux
- **Fallback**: Hotkey + "Voice command" palette option

---

## 4. Core Features & Data Models

### 4.1 Commitment Tracker (Extended)
```python
# tracker/models.py
class Commitment(BaseModel):
    id: str                    # UUID
    title: str
    description: str
    commitment_type: Literal["work", "personal", "waiting", "habit"]
    status: Literal["pending", "in_progress", "done", "snoozed", "cancelled"]
    owner: str                 # user alias
    due_at: datetime | None    # timezone-aware
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    reminder_at: datetime | None
    snooze_until: datetime | None
    goal_id: str | None        # link to daily goal
    calendar_event_id: str | None  # sync anchor
    tags: list[str]
    priority: int              # 1-5 (SLM-assigned)
    estimated_minutes: int | None
    actual_minutes: int | None
```

### 4.2 Goal Manager (New)
```python
# goals/models.py
class DailyGoal(BaseModel):
    id: str
    date: date
    title: str
    description: str
    target_metric: Literal["count", "minutes", "completions"]
    target_value: int
    current_value: int = 0
    commitment_ids: list[str]  # linked commitments
    created_at: datetime
    completed_at: datetime | None
    status: Literal["active", "completed", "failed", "archived"]

class WeeklyGoal(BaseModel):
    id: str
    week_start: date
    title: str
    daily_goal_ids: list[str]
    progress: float  # 0.0-1.0
```

### 4.3 Calendar Sync (New)
```python
# calendar/models.py
class CalendarEvent(BaseModel):
    id: str                    # Graph/Outlook ID
    source: Literal["outlook", "teams", "manual"]
    subject: str
    start: datetime
    end: datetime
    location: str | None
    is_online: bool
    meeting_type: Literal["scheduled", "impromptu", "offline", "focus"]
    attendees: list[str]
    organizer: str
    categories: list[str]      # Outlook categories
    sensitivity: Literal["normal", "private"]
    last_synced: datetime

class CalendarAccount(BaseModel):
    id: str
    email: str
    provider: Literal["microsoft", "google"]
    access_token_enc: str      # encrypted
    refresh_token_enc: str
    token_expires_at: datetime
    scopes: list[str]
    is_active: bool
```

### 4.4 Activity Monitor (New)
```python
# activity/models.py
class ActivitySegment(BaseModel):
    id: str
    date: date
    start: datetime
    end: datetime
    activity_type: Literal["active", "idle", "meeting", "offline", "focus", "break"]
    source: Literal["calendar", "system_idle", "manual", "window_tracking"]
    window_title: str | None
    process_name: str | None
    meeting_id: str | None     # link to CalendarEvent
    confidence: float          # 0.0-1.0

class DailySummary(BaseModel):
    date: date
    work_hours: float
    idle_hours: float
    meeting_hours: float
    offline_hours: float
    focus_hours: float
    commitment_completion_rate: float
    goal_completion_rate: float
    top_distractions: list[tuple[str, float]]  # (process, minutes)
```

### 4.5 SLM / Decision Engine (New)
```python
# slm/engine.py
class SLMEngine:
    model_path: str                    # GGUF file
    context_window: int = 4096

    def prioritize_today(self, commitments, calendar_events, goals) -> list[Commitment]:
        """Return top 3-5 commitments with reasoning."""

    def suggest_daily_plan(self, commitments, calendar_events, goals, prefs) -> DailyPlan:
        """Time-blocked schedule with buffers."""

    def evaluate_tradeoff(self, option_a, option_b, context) -> Decision:
        """Binary decision support with reasoning."""

    def summarize_day(self, activity_log, commitments, goals) -> str:
        """End-of-day narrative summary."""

class DailyPlan(BaseModel):
    date: date
    time_blocks: list[TimeBlock]
    focus_windows: list[TimeWindow]
    buffer_minutes: int
    reasoning: str

class TimeBlock(BaseModel):
    start: datetime
    end: datetime
    commitment_id: str | None
    event_id: str | None
    type: Literal["commitment", "meeting", "focus", "buffer", "break"]
    label: str
```

---

## 5. Voice / TTS System

### 5.1 TTS Engines (Priority Order)
| Engine | Pros | Cons | Use Case |
|--------|------|------|----------|
| **Windows SAPI** (`win32com.client`) | Zero deps, native voices | Windows-only, robotic | Default on Windows |
| **Piper TTS** | High quality, offline, multi-lang | ~50MB model, CPU | Cross-platform quality |
| **espeak-ng** | Tiny, fast, offline | Robotic | Fallback / low-resource |
| **Coqui TTS** | Best quality | Heavy (~500MB), GPU preferred | Optional upgrade |

### 5.2 Voice Reminder Pipeline
```python
# voice/dispatcher.py
class VoiceDispatcher:
    def __init__(self, engine: TTSEngine, prefs: VoicePrefs):
        self.engine = engine
        self.prefs = prefs
        self.queue: asyncio.Queue[VoiceReminder] = asyncio.Queue()

    async def schedule(self, reminder: VoiceReminder):
        """Add to queue, respect quiet hours, snooze state."""

    async def speak(self, text: str, priority: int = 1):
        """Immediate TTS with interrupt handling."""

    def test_voice(self, text: str = "Hello, this is Athena."):
        """Settings page test button."""
```

### 5.3 Reminder Voice Profiles
| Profile | Trigger | Template |
|---------|---------|----------|
| **Gentle** | 15 min before | "Hey, just a heads up — {title} in 15 minutes." |
| **Firm** | At due time | "{title} is due now." |
| **Urgent** | Overdue | "You're late on {title}. It was due {time}." |
| **Completion** | On complete | "Nice work finishing {title}." |

---

## 6. Teams / Outlook Integration (No Admin Rights)

### 6.1 OAuth 2.0 Flow (Delegated Permissions)
```
User clicks "Connect Outlook"
       │
       ▼
┌──────────────────┐
│  PKCE Auth Code  │  ←  Generate code_verifier, code_challenge
│  Flow (MSAL)     │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│  Microsoft Login │  ←  User signs in with THEIR account
│  Consent Screen  │     Scopes: Calendars.Read, Mail.Read,
└────────┬─────────┘     OnlineMeetings.Read, User.Read
         │
         ▼
┌──────────────────┐
│  Token Exchange  │  ←  Store access_token + refresh_token
│  (Backend)       │     ENCRYPTED in SQLite (Fernet/AES-GCM)
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│  Background Sync │  ←  APScheduler job every 5 min
│  (CalendarEvents)│
└──────────────────┘
```

### 6.2 Required Scopes (Minimal)
```python
SCOPES = [
    "https://graph.microsoft.com/Calendars.Read",
    "https://graph.microsoft.com/Mail.Read",
    "https://graph.microsoft.com/OnlineMeetings.Read",
    "https://graph.microsoft.com/User.Read",
    "offline_access"  # refresh token
]
```

### 6.3 Sync Logic
```python
# calendar/sync.py
class CalendarSync:
    def sync_today(self, account: CalendarAccount) -> list[CalendarEvent]:
        """Fetch today's events + next 7 days."""

    def classify_meeting(self, event: CalendarEvent) -> MeetingType:
        """Heuristics: duration, attendees, categories, is_online."""

    def detect_impromptu(self, events: list) -> list[CalendarEvent]:
        """Events created <2h before start, or 'impromptu' category."""

    def merge_with_commitments(self, events, commitments) -> UnifiedView:
        """Link calendar events to commitments by title/time overlap."""
```

### 6.4 Token Storage (Encrypted)
```python
# security/tokens.py
from cryptography.fernet import Fernet

class TokenStore:
    def __init__(self, master_key: bytes):
        self.cipher = Fernet(master_key)

    def encrypt(self, token: str) -> str:
        return self.cipher.encrypt(token.encode()).decode()

    def decrypt(self, encrypted: str) -> str:
        return self.cipher.decrypt(encrypted.encode()).decode()
```
- **Master key**: Derived from user passphrase + machine ID (DPAPI on Windows)

---

## 7. Activity Monitor (Full-Day Intelligence)

### 7.1 Data Sources
| Source | What It Captures | Method |
|--------|------------------|--------|
| **Calendar** | Scheduled meetings, focus time | Graph API sync |
| **System Idle** | AFK time, breaks | `GetLastInputInfo` (Windows) / `xprintidle` (Linux) |
| **Window Tracking** | Active app, window title | `GetForegroundWindow` + polling (10s) |
| **Manual Log** | Offline meetings, deep work | Quick-capture hotkey / palette |
| **Commitment Tracker** | Task start/complete | Existing API |

### 7.2 Classification Rules
```python
# activity/classifier.py
def classify_segment(window_title, process, calendar_events, idle_seconds):
    if idle_seconds > 300:  # 5 min
        return "idle"

    if any(e.contains_now() for e in calendar_events):
        if "teams" in process.lower() or "zoom" in process.lower():
            return "meeting"
        return "focus"

    if process in ["code.exe", "pycharm64.exe", "devenv.exe"]:
        return "focus"

    if process in ["chrome.exe", "msedge.exe", "firefox.exe"]:
        return "active"  # could be research or distraction

    return "active"
```

### 7.3 Daily Summary Computation
```python
# activity/summary.py
def compute_daily_summary(date: date, segments: list[ActivitySegment]) -> DailySummary:
    work = sum(s.duration for s in segments if s.type in ["active", "focus", "meeting"])
    idle = sum(s.duration for s in segments if s.type == "idle")
    meeting = sum(s.duration for s in segments if s.type == "meeting")
    offline = sum(s.duration for s in segments if s.type == "offline")
    focus = sum(s.duration for s in segments if s.type == "focus")

    # Distraction analysis
    distractions = Counter()
    for s in segments:
        if s.type == "active" and s.process_name:
            distractions[s.process_name] += s.duration_minutes

    return DailySummary(
        date=date,
        work_hours=work/3600,
        idle_hours=idle/3600,
        meeting_hours=meeting/3600,
        offline_hours=offline/3600,
        focus_hours=focus/3600,
        top_distractions=distractions.most_common(5),
        ...
    )
```

---

## 8. Dependencies

### 8.1 Python Runtime Dependencies (`requirements.txt`)
```txt
# Core Framework
fastapi==0.111.0
uvicorn[standard]==0.30.1
pydantic==2.7.4
pydantic-settings==2.3.3
sqlalchemy==2.0.30
alembic==1.12.1

# Auth & Calendar
msal==1.28.0
httpx==0.27.0
python-jose[cryptography]==3.3.0

# Scheduling & Background
apscheduler==3.10.4

# Security
cryptography==42.0.5
python-dotenv==1.0.1

# SLM / LLM
llama-cpp-python==0.2.90  # CPU-only wheels available
# OR: ctransformers==0.2.27

# Voice / TTS
piper-tts==1.2.0          # High-quality offline TTS
# Windows fallback: pywin32==306 (for SAPI)

# Wake Word
pvporcupine==3.0.2        # Picovoice Porcupine (free tier)

# Global Hotkey & Overlay
pynput==1.7.6             # Cross-platform keyboard listener
# Overlay: pywebview==5.0  (lightweight webview) OR tkinter

# System Monitoring (Windows)
pywin32==306              # GetLastInputInfo, GetForegroundWindow
# Linux: python-xlib==0.33

# Utilities
python-dateutil==2.9.0
tzdata==2024.1
rich==13.7.1              # CLI pretty output
typer==0.12.3             # CLI commands

# Testing
pytest==8.2.2
pytest-asyncio==0.23.3
pytest-mock==3.14.0
httpx==0.27.0
```

### 8.2 System Dependencies (OS-Level)
| OS | Dependencies |
|----|--------------|
| **Windows** | Python 3.11+, Visual C++ Redistributable, Windows 10/11 |
| **Linux** | Python 3.11+, `libasound2` (Piper), `libx11-6` (X11), `libxcb1` |
| **macOS** | Python 3.11+, `portaudio` (if using mic) |

### 8.3 Model Files (Downloaded at Setup)
| Model | Size | Source | Purpose |
|-------|------|--------|---------|
| `phi-3-mini-4k-instruct.Q4_K_M.gguf` | ~2.3 GB | HuggingFace (Microsoft) | SLM reasoning |
| `piper-voices/en_US-lessac-medium.onnx` | ~45 MB | Piper GitHub Releases | TTS voice |
| `porcupine_params_windows.pv` | ~2 MB | Picovoice Console | Wake word |

---

## 9. Configuration (`config.yaml`)

```yaml
app:
  name: "Athena"
  port: 49173
  bind: "127.0.0.1"
  data_dir: "data"
  log_level: "INFO"

hotkeys:
  command_palette: "ctrl+alt+a"
  quick_capture: "ctrl+alt+q"
  snooze: "ctrl+alt+s"
  complete_top: "ctrl+alt+enter"
  toggle_voice: "ctrl+alt+v"

voice:
  enabled: true
  engine: "piper"          # piper | sapi | espeak
  voice_model: "en_US-lessac-medium"
  rate: 1.0
  volume: 0.8
  wake_word: "hey athena"
  quiet_hours:
    start: "22:00"
    end: "07:00"
  profiles:
    gentle: "Just a heads up — {title} in {minutes} minutes."
    firm: "{title} is due now."
    urgent: "You're late on {title}. It was due {time_ago}."
    completion: "Nice work finishing {title}."

slm:
  enabled: true
  model_path: "models/phi-3-mini-4k-instruct.Q4_K_M.gguf"
  context_window: 4096
  n_threads: 4
  n_gpu_layers: 0
  temperature: 0.3
  top_p: 0.9
  max_tokens: 512
  prompt_template: |
    You are Athena, a personal productivity assistant.
    Today's date: {date}
    Commitments: {commitments}
    Calendar: {calendar_events}
    Goals: {goals}
    Preferences: {prefs}

    Suggest the top 3 priorities for today with brief reasoning.
    Format as JSON: [{"id": "...", "reason": "..."}, ...]

calendar:
  enabled: true
  sync_interval_minutes: 5
  lookahead_days: 7
  providers:
    - microsoft
  scopes:
    - "https://graph.microsoft.com/Calendars.Read"
    - "https://graph.microsoft.com/Mail.Read"
    - "https://graph.microsoft.com/OnlineMeetings.Read"
    - "https://graph.microsoft.com/User.Read"
    - "offline_access"

activity_monitor:
  enabled: true
  idle_threshold_seconds: 300
  poll_interval_seconds: 10
  track_window_titles: true
  ignored_processes:
    - "explorer.exe"
    - "dwm.exe"
    - "System"
```

---

## 10. Project Structure (Extended)

```
Project-Athena/
├── app/
│   ├── main.py                 # FastAPI entry point
│   ├── config.py               # Pydantic Settings
│   ├── database.py             # SQLAlchemy engine/session
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── dashboard.py        # /, /today, /goals, /calendar, /activity
│   │   ├── commitments.py      # CRUD + status
│   │   ├── goals.py            # Daily/Weekly goals
│   │   ├── calendar.py         # OAuth, sync, events
│   │   ├── voice.py            # TTS test, wake word status
│   │   ├── activity.py         # Summary, segments
│   │   ├── slm.py              # Prioritize, plan, decide
│   │   └── settings.py         # Config CRUD
│   ├── services/
│   │   ├── __init__.py
│   │   ├── commitment_tracker.py
│   │   ├── goal_manager.py
│   │   ├── calendar_sync.py
│   │   ├── slm_engine.py
│   │   ├── voice_dispatcher.py
│   │   ├── activity_monitor.py
│   │   ├── notification_dispatcher.py
│   │   └── token_store.py
│   ├── models/
│   │   ├── __init__.py
│   │   ├── commitment.py
│   │   ├── goal.py
│   │   ├── calendar.py
│   │   ├── activity.py
│   │   └── slm.py
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── commitment.py
│   │   ├── goal.py
│   │   ├── calendar.py
│   │   ├── activity.py
│   │   └── slm.py
│   ├── templates/
│   │   ├── base.html
│   │   ├── dashboard.html
│   │   ├── today.html
│   │   ├── goals.html
│   │   ├── calendar.html
│   │   ├── activity.html
│   │   ├── settings.html
│   │   ├── voice.html
│   │   └── partials/
│   │       ├── commitment_card.html
│   │       ├── goal_progress.html
│   │       ├── meeting_card.html
│   │       ├── voice_controls.html
│   │       └── command_palette.html
│   ├── static/
│   │   ├── css/
│   │   │   ├── main.css
│   │   │   ├── dashboard.css
│   │   │   └── palette.css
│   │   └── js/
│   │       ├── palette.js      # Command palette logic
│   │       ├── voice.js        # TTS playback, wake word UI
│   │       └── charts.js       # Activity charts (lightweight)
│   └── utils/
│       ├── timezone.py
│       ├── encryption.py
│       └── date_helpers.py
├── companion/                  # Windows tray companion (existing)
├── deploy/
├── tests/
├── models/                     # GGUF, ONNX models (gitignored)
├── data/                       # SQLite, encrypted tokens (gitignored)
├── config.yaml                 # User config (gitignored, copy from config.yaml.example)
├── requirements.txt
├── Containerfile
├── README.md
└── pyproject.toml
```

---

## 11. Implementation Phases

### Phase 1: Foundation (Week 1-2)
- [ ] FastAPI migration from raw HTTP server
- [ ] SQLAlchemy + Alembic migrations for new models
- [ ] Configuration system (YAML + Pydantic Settings)
- [ ] Base templates + static assets (CSS/JS)
- [ ] Command palette frontend + global hotkey listener (`pynput`)
- [ ] Test infrastructure updates

### Phase 2: Calendar + Goals (Week 2-3)
- [ ] MSAL OAuth flow (PKCE) for Microsoft Graph
- [ ] Encrypted token storage (Fernet + DPAPI)
- [ ] Background sync job (APScheduler)
- [ ] Calendar event models + classification
- [ ] Daily/Weekly Goal CRUD + progress tracking
- [ ] Dashboard integration

### Phase 3: Voice + SLM (Week 3-4)
- [ ] Piper TTS integration + voice profiles
- [ ] Porcupine wake word listener (background thread)
- [ ] Voice dispatcher with queue + quiet hours
- [ ] SLM engine wrapper (`llama-cpp-python`)
- [ ] Prompt templates for prioritize/plan/summarize
- [ ] SLM API endpoints

### Phase 4: Activity Intelligence (Week 4-5)
- [ ] System idle detection (Windows API)
- [ ] Window title tracking (polling)
- [ ] Activity segment classification
- [ ] Daily summary computation
- [ ] Activity dashboard page + charts
- [ ] Offline meeting manual entry (palette command)

### Phase 5: Polish & Integration (Week 5-6)
- [ ] End-to-end "Plan My Day" flow (palette → SLM → commitments + calendar)
- [ ] Notification dispatcher unification (voice + toast + web)
- [ ] Settings page for all new features
- [ ] Migration script for existing `tracker.sqlite3`
- [ ] Documentation + README updates
- [ ] Containerfile updates for new deps
- [ ] Full test coverage

---

## 12. Security Considerations

| Area | Mitigation |
|------|------------|
| **OAuth Tokens** | Encrypted at rest (Fernet), DPAPI-backed master key on Windows, never logged |
| **Local SLM** | Runs entirely offline, no telemetry, model file integrity check (SHA256) |
| **Voice** | Wake word processed locally (Porcupine), no audio uploaded |
| **Hotkey Listener** | Runs in same user session, no kernel hooks |
| **Database** | SQLite with WAL mode, file permissions 600 |
| **Network** | Binds to 127.0.0.1 only, no external exposure |

---

## 13. "Everyday Problems" → Solutions Mapping

| Everyday Problem | Athena Solution |
|------------------|-----------------|
| "I forget what I committed to today" | Dashboard + voice reminders + global hotkey capture |
| "I don't know what to work on first" | SLM prioritization (Eisenhower + calendar-aware) |
| "Meetings eat my focus time" | Calendar sync → focus blocks auto-scheduled around meetings |
| "I lose track of offline conversations" | Quick-capture hotkey → "Log offline meeting" → activity timeline |
| "I work late but don't know where time went" | Activity monitor → daily summary with distraction breakdown |
| "I snooze reminders and forget" | Escalating voice profiles (gentle → firm → urgent) + visual dashboard |
| "Goals feel abstract, not actionable" | Daily goals linked to commitments → progress bars on dashboard |
| "Context switching kills momentum" | SLM suggests time-blocked plan with buffers |
| "I need hands-free while cooking/walking" | Wake word + voice commands ("What's next?" "Snooze 10 min") |
| "Corporate IT blocks admin installs" | Pure user-space: portable Python, no admin, OAuth user-consent only |

---

## 14. Quick-Start for User

```bash
# 1. Clone & enter
git clone --branch stage https://github.com/Rakshit-Rangarajan/Project-Athena.git
cd Project-Athena

# 2. Create venv & install
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 3. Download models (one-time)
python -m app.scripts.download_models

# 4. Copy config & edit
cp config.yaml.example config.yaml
# Edit config.yaml: set hotkeys, voice, calendar OAuth

# 5. Run
python app/main.py
# Open http://127.0.0.1:49173

# 6. Connect Calendar (Settings → Calendar → "Connect Microsoft")
# 7. Set global hotkey (default Ctrl+Alt+A) → try command palette
# 8. Test voice (Settings → Voice → "Test")
```

---

## 15. Open Questions for You

1. **SLM Model Preference**: `phi-3-mini` (2.3GB, strong reasoning) vs `mistral-7b-instruct` (4GB, better coding) vs `llama-3.2-3b` (2GB, latest)? Phi-3 recommended for CPU.

2. **Voice Engine**: Piper (best quality, ~50MB) or Windows SAPI (zero deps, robotic)? Recommend Piper + SAPI fallback.

3. **Calendar Provider**: Microsoft 365 (Outlook/Teams) only, or also Google Calendar? Plan assumes Microsoft Graph.

4. **Wake Word**: "Hey Athena" OK, or prefer "Athena" / "Computer" / custom? Porcupine supports custom keywords (free tier: 3).

5. **Hotkey Conflicts**: `Ctrl+Alt+A` free on your system? Common conflicts: VS Code, OneNote, Discord.

6. **Activity Tracking Depth**: Window-title polling (10s) OK for privacy, or want opt-in only?

7. **Container/Deploy**: Keep Podman support? Need model files baked into image or volume-mounted?

8. **Companion App**: Extend existing Windows companion (`companion/`) with tray icon + hotkey, or keep separate?

---

**Next Step**: Confirm priorities + answer open questions → I'll generate the implementation task breakdown with file-level changes.