<div align="center">

# AEVORA

### Vision-Driven AI Agent for Android

**Describe a task. Watch it happen.**

`text-in → AI-decide → ADB-execute → repeat`

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Gemini](https://img.shields.io/badge/Gemini-2.0-4285F4?style=for-the-badge&logo=google&logoColor=white)](https://ai.google.dev)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](LICENSE)

</div>

---

## What It Does

AEVORA reads a natural-language task and **controls your Android phone** to accomplish it — analyzing screenshots visually, tapping buttons, swiping screens, typing text, and navigating apps autonomously.

```
User: "Send Rahul a message saying I'll be late"

AEVORA:
  Verifies WhatsApp is in the foreground
  Takes a screenshot
  AI analyzes the screen — sees the chat list
  Taps the search icon
  Types "Rahul"
  Taps the contact
  Types "I'll be late"
  Taps send
  Done!
```

---

## v2 — Multi-App Architecture

The v2 release introduces an **app registry system** that makes AEVORA app-agnostic. Add a new app by creating one file — the agent loop, prompt builder, and API all adapt automatically.

### Supported Apps

| App | Package | Status |
|---|---|---|
| WhatsApp | `com.whatsapp` | Full UI knowledge, 13 workflows |
| Instagram | `com.instagram.android` | Full UI knowledge, 13 workflows |
| *Your app here* | *Any Android app* | Subclass `AppConfig` and register |

### How to Add a New App

```python
# app/apps/telegram.py
from .base import AppConfig
from .registry import register_app

class TelegramConfig(AppConfig):
    @property
    def name(self) -> str:
        return "Telegram"

    @property
    def package(self) -> str:
        return "org.telegram.messenger"

    @property
    def ui_description(self) -> str:
        return """TELEGRAM UI — ..."""

    @property
    def navigation_principles(self) -> str:
        return """..."""

    @property
    def safety_rules(self) -> str:
        return """..."""

register_app(TelegramConfig())
```

Then add one line to `app/apps/__init__.py`:

```python
from . import telegram  # noqa: F401
```

Done. The system prompt, foreground detection, and API all adapt automatically.

---

## Architecture

```mermaid
flowchart TD
    A["User Task"] --> B["POST /command"]
    B --> C["agent_loop.run_task()"]
    C --> D{"Device\nConnected?"}
    D -->|No| E["Error"]
    D -->|Yes| F{"App in\nForeground?"}
    F -->|No| G{"Recovery\nAttempts Left?"}
    G -->|Yes| H["Re-launch App"]
    H --> F
    G -->|No| I["Awaiting Human"]
    F -->|Yes| J["Screenshot"]
    J --> K{"Blank\nScreen?"}
    K -->|Yes| I
    K -->|No| L["AI Decides"]
    L --> M{"Action?"}
    M -->|done| N["Success"]
    M -->|blocked| O["Blocked"]
    M -->|ask_user| P["Ask User"]
    M -->|tap/swipe/type/back/wait| Q["Execute via ADB"]
    M -->|open_app| R["Launch App"]
    Q --> S["Screen Change\nVerification"]
    S --> J
    R --> J
    I --> T["Log to SQLite"]
    N --> T
    O --> T
    P --> T
    E --> T
```

---

## Features

<table>
<tr>
<td width="50%">

### Multi-App Registry
- App-agnostic agent loop
- Per-app UI knowledge, safety rules, workflows
- Add new apps by creating one file
- WhatsApp + Instagram included

</td>
<td width="50%">

### Foreground Recovery
- Auto-detects when user switches apps
- Re-launches target app up to 3 times
- Logs and stops if recovery fails
- Configurable retry count and delay

</td>
</tr>
<tr>
<td>

### 7 Action Types
- `tap` — tap a point on screen
- `swipe` — swipe gesture
- `type` — type text into input
- `back` — Android back button
- `wait` — re-screenshot (loading screen)
- `open_app` — launch an app
- `done` / `blocked` / `ask_user` — task states

</td>
<td>

### Dual AI Backends
- **Gemini** (free tier) — default
- **Claude** (paid) — premium option
- App-specific system prompts
- Robust JSON extraction

</td>
</tr>
<tr>
<td>

### Enhanced Safety
- Blank screen detection (FLAG_SECURE)
- Dark screen detection (lock screen)
- Screenshot diff after each action
- Auth screen / security page detection

</td>
<td>

### Task History
- SQLite logging of every step
- Screenshot hashes for dedup
- Action reasoning stored
- Full audit trail per task

</td>
</tr>
<tr>
<td>

### Optimized Performance
- Screenshots compressed ~14x
- Configurable settle delay
- Auto-retry on rate limits (429/502/503/504)
- 60s API timeout

</td>
<td>

### 14 Integration Tests
- Happy path, tap-then-done, blocked, stuck
- Foreground loss recovery and unrecoverable
- Back action, wait action, unknown action
- Screen-change verification, model failure

</td>
</tr>
</table>

---

## Quick Start

### Prerequisites

| Requirement | Why |
|---|---|
| Python 3.11+ | Runtime |
| Android device + USB | Target device |
| USB Debugging ON | ADB access |
| [Gemini API Key](https://aistudio.google.com/apikey) | Free AI vision |

### Install

```bash
# Clone
git clone https://github.com/AEVORA-01/aevora-mobi-back.git
cd aevora-mobi-back

# Setup
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Configure
cp .env.example .env
# Edit .env and add your GOOGLE_API_KEY (or ANTHROPIC_API_KEY)
```

### Run

```bash
# CLI mode — WhatsApp (default)
python scripts/test_task.py "Send Rahul a message saying I'll be late"

# CLI mode — Instagram
python scripts/test_task.py --app instagram "View Priya's story"

# API server mode
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

---

## API Reference

### `POST /command`

Execute a natural-language task on the connected device.

```bash
curl -X POST http://localhost:8000/command \
  -H "Content-Type: application/json" \
  -d '{"task": "Send Rahul a message saying I will be late"}'

# Specify a different app
curl -X POST http://localhost:8000/command \
  -H "Content-Type: application/json" \
  -d '{"task": "View Priya story", "app": "instagram"}'
```

**Response:**
```json
{
  "task_id": 1,
  "status": "success",
  "steps_taken": 5,
  "final_message": "Message sent to Rahul successfully."
}
```

### `GET /task/{task_id}`

Fetch full step history for a task.

```bash
curl http://localhost:8000/task/1
```

### `GET /apps`

List all registered and available apps.

```bash
curl http://localhost:8000/apps
```

**Response:**
```json
[
  {"name": "WhatsApp", "package": "com.whatsapp"},
  {"name": "Instagram", "package": "com.instagram.android"}
]
```

### Status Codes

| Status | Meaning |
|---|---|
| `success` | Task completed |
| `awaiting_human` | Blank/secure screen or foreground loss |
| `blocked` | AI cannot proceed (auth screen, update prompt, etc.) |
| `ask_user` | AI needs clarification from the user |
| `stuck` | Same action repeated 3x with no screen change |
| `max_steps_reached` | Hit the step limit without completing |
| `error` | Device or API failure |

---

## Project Structure

```
aevora-backend/
├── app/
│   ├── __init__.py
│   ├── main.py               # FastAPI endpoints
│   ├── agent_loop.py          # Core loop: screenshot → decide → act
│   ├── model_adapter.py       # Gemini + Claude backends + prompt builder
│   ├── adb_controller.py      # All ADB commands (tap, swipe, type, back, etc.)
│   ├── safety.py              # Blank/dark screen detection, diff comparison
│   ├── db.py                  # SQLite schema + queries
│   ├── config.py              # Environment config
│   └── apps/                  # App registry (add new apps here)
│       ├── __init__.py        # Auto-registers all app configs
│       ├── base.py            # Abstract AppConfig base class
│       ├── registry.py        # Lookup by package name or app name
│       ├── whatsapp.py        # WhatsApp UI knowledge + workflows
│       └── instagram.py       # Instagram UI knowledge + workflows
├── scripts/
│   ├── test_task.py           # CLI test script
│   └── test_mock.py           # Unit tests (14/14 passing)
├── .env.example
├── requirements.txt
└── README.md
```

---

## Configuration

| Variable | Default | Description |
|---|---|---|
| `MODEL_BACKEND` | `gemini` | `gemini` or `claude` |
| `GOOGLE_API_KEY` | — | Gemini API key (free) |
| `ANTHROPIC_API_KEY` | — | Claude API key (paid) |
| `GOOGLE_MODEL` | `gemini-flash-latest` | Gemini model name |
| `ANTHROPIC_MODEL` | `claude-sonnet-4-20250514` | Claude model name |
| `ACTIVE_APP` | `whatsapp` | Which app to automate |
| `MAX_STEPS` | `20` | Max actions per task |
| `STEP_SETTLE_DELAY` | `0.5` | Seconds between actions |
| `STUCK_THRESHOLD` | `3` | Repeats before "stuck" |
| `API_TIMEOUT` | `60` | Seconds per AI call |
| `FOREGROUND_LOSS_RETRIES` | `3` | Recovery attempts when app loses focus |
| `FOREGROUND_RECOVERY_DELAY` | `3.0` | Seconds to wait after re-launch |
| `BACK_ACTION_ENABLED` | `1` | Enable/disable back button action |
| `WAIT_ACTION_ENABLED` | `1` | Enable/disable wait action |
| `POST_ACTION_SETTLE` | `0.2` | Extra settle time after action execution |
| `ADB_PATH` | `adb` | Path to ADB binary |

---

## Testing

```bash
# Run all mock tests (no device needed)
python scripts/test_mock.py

# Run on real device — WhatsApp
python scripts/test_task.py "Open the College group"

# Run on real device — Instagram
python scripts/test_task.py --app instagram "Like the latest post on my feed"
```

**Test Results (14/14):**
```
test_happy_path_done ................. PASS
test_tap_then_done ................... PASS
test_blank_screenshot_stops .......... PASS
test_no_device ....................... PASS
test_blocked ......................... PASS
test_stuck_detection ................. PASS
test_ask_user ........................ PASS
test_model_failure ................... PASS
test_foreground_loss_recovery ........ PASS
test_foreground_loss_unrecoverable ... PASS
test_back_action ..................... PASS
test_wait_action ..................... PASS
test_unknown_action_skipped .......... PASS
test_screen_change_verification ...... PASS

14 passed, 0 failed
```

---

## Safety Model

```
+---------------------------------------------------+
|  BLANK SCREEN DETECTED                            |
|                                                   |
|  Android FLAG_SECURE active                       |
|  (banking, payments, DRM content)                 |
|                                                   |
|  -> STOP immediately                              |
|  -> Mark task as "awaiting_human"                 |
|  -> NEVER attempt to fill payment details         |
|  -> NEVER try to bypass security                  |
|  -> Return control to human                       |
+---------------------------------------------------+

+---------------------------------------------------+
|  FOREGROUND LOSS                                  |
|                                                   |
|  Target app no longer in foreground               |
|  (user switched apps or system UI appeared)       |
|                                                   |
|  -> Attempt to re-launch (up to 3 times)          |
|  -> If recovery fails, STOP                       |
|  -> Mark task as "awaiting_human"                 |
+---------------------------------------------------+

+---------------------------------------------------+
|  AUTH / SECURITY SCREEN                           |
|                                                   |
|  PIN entry, biometric, 2FA, login screen          |
|                                                   |
|  -> STOP immediately                              |
|  -> Use "blocked" with reason                     |
|  -> User must authenticate manually               |
+---------------------------------------------------+
```

---

## Extending

### Add a New App

Create `app/apps/your_app.py` — subclass `AppConfig`, implement 4 required properties (`name`, `package`, `ui_description`, `navigation_principles`, `safety_rules`), and call `register_app()` at the bottom. Add the import to `app/apps/__init__.py`.

### Add a New AI Backend

```python
from app.model_adapter import ModelBackend

class MyBackend(ModelBackend):
    def decide_action(self, task, screenshot, history):
        # Your AI logic here
        return {
            "action": "tap",
            "params": {"x": 500, "y": 800},
            "reasoning": "Tapping the target button"
        }
```

### Add a New ADB Action

```python
# In adb_controller.py
def custom_action(param: str) -> None:
    _shell(f"your adb command {param}")

# In agent_loop.py
_ACTION_EXECUTORS["custom_action"] = lambda p: adb_controller.custom_action(p["param"])
```

---

<div align="center">

**Built with care for autonomous Android control**

*Voice input will be wired in separately — this module handles text-in, ADB-out*

</div>
