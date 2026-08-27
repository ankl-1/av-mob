<div align="center">

# 🧠 AEVORA

### Voice-Driven AI Agent for Android

**Speak a task. Watch it happen.**

`text-in → AI-decide → ADB-execute → repeat`

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Gemini](https://img.shields.io/badge/Gemini-2.0-4285F4?style=for-the-badge&logo=google&logoColor=white)](https://ai.google.dev)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](LICENSE)

</div>

---

## 🎯 What It Does

AEVORA listens to a natural-language task and **controls your Android phone** to accomplish it — tapping buttons, swiping screens, typing text, opening apps, all autonomously.

```
You: "Open YouTube and play lofi hip hop"

AEVORA:
  📸 Takes a screenshot
  🧠 AI analyzes the screen
  👆 Taps the YouTube icon
  📸 Takes another screenshot
  🧠 AI sees YouTube is open
  ⌨️  Types "lofi hip hop" in search
  👆 Taps search
  ✅ Done!
```

---

## 🏗️ Architecture

```mermaid
flowchart TD
    A["🎤 User Task"] --> B["POST /command"]
    B --> C["agent_loop.run_task()"]
    C --> D{"📱 Device\nConnected?"}
    D -->|No| E["❌ Error"]
    D -->|Yes| F["📸 Screenshot"]
    F --> G{"🔒 Blank\nScreen?"}
    G -->|Yes| H["🛑 Awaiting Human"]
    G -->|No| I["🧠 AI Decides"]
    I --> J{"Action?"}
    J -->|done| K["✅ Success"]
    J -->|blocked| L["⚠️ Blocked"]
    J -->|ask_user| M["❓ Ask User"]
    J -->|tap/swipe/type| N["⚡ Execute via ADB"]
    N --> O["⏳ Wait 0.3s"]
    O --> F
    H --> P["📋 Log to SQLite"]
    K --> P
    L --> P
    M --> P
    E --> P
```

---

## ✨ Features

<table>
<tr>
<td width="50%">

### 🔁 Smart Agent Loop
- Screenshot → AI decide → Execute → Repeat
- Up to 10 steps per task
- Auto-detects stuck states
- Graceful error handling

</td>
<td width="50%">

### 🔒 Safety First
- Blank screen detection (banking apps)
- Immediate halt on secure content
- Never automates payment/OTP screens
- Human-in-the-loop when needed

</td>
</tr>
<tr>
<td>

### 🧠 Dual AI Backends
- **Gemini** (free tier) — default
- **Claude** (paid) — premium option
- Swappable interface — add your own

</td>
<td>

### 📱 Full ADB Control
- Tap, swipe, type, open apps
- Set alarms via intent
- Screenshot capture
- Device detection

</td>
</tr>
<tr>
<td>

### 🗄️ Task History
- SQLite logging of every step
- Screenshot hashes for dedup
- Action reasoning stored
- Full audit trail

</td>
<td>

### ⚡ Optimized Performance
- Screenshots compressed 14x (3MB → 230KB)
- 0.3s settle delay between actions
- Auto-retry on rate limits
- 60s API timeout

</td>
</tr>
</table>

---

## 🚀 Quick Start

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
git clone https://github.com/Kolavara/aevora-mobi-back.git
cd aevora-backend

# Setup
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Configure
cp .env.example .env
# Edit .env and add your GOOGLE_API_KEY
```

### Run

```bash
# CLI mode (recommended for testing)
python scripts/test_task.py "open Settings"

# API server mode
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

---

## 📡 API Reference

### `POST /command`

Execute a natural-language task on the connected device.

```bash
curl -X POST http://localhost:8000/command \
  -H "Content-Type: application/json" \
  -d '{"task": "open YouTube and play lofi hip hop"}'
```

**Response:**
```json
{
  "task_id": 1,
  "status": "success",
  "steps_taken": 3,
  "final_message": "YouTube is open and playing lofi hip hop"
}
```

### `GET /task/{task_id}`

Fetch full step history for a task.

```bash
curl http://localhost:8000/task/1
```

**Response:**
```json
{
  "id": 1,
  "task_text": "open YouTube and play lofi hip hop",
  "status": "success",
  "created_at": "2026-08-23T04:36:12+00:00",
  "completed_at": "2026-08-23T04:36:45+00:00",
  "steps": [
    {
      "step_number": 1,
      "action_json": "{\"action\": \"open_app\", \"params\": {\"package_name\": \"com.google.android.youtube\"}}",
      "reasoning": "Open YouTube directly via package name",
      "screenshot_hash": "a1b2c3d4e5f6g7h8"
    }
  ]
}
```

### Status Codes

| Status | Meaning |
|---|---|
| `success` | Task completed ✅ |
| `awaiting_human` | Blank/secure screen detected 🔒 |
| `blocked` | AI cannot proceed ⚠️ |
| `ask_user` | AI needs clarification ❓ |
| `stuck` | Same action repeated 3x 🔄 |
| `error` | Device or API failure ❌ |

---

## 🧩 Project Structure

```
aevora-backend/
├── app/
│   ├── main.py              # FastAPI endpoints
│   ├── agent_loop.py        # Core loop: screenshot → decide → act
│   ├── model_adapter.py     # Gemini + Claude backends
│   ├── adb_controller.py    # All ADB commands
│   ├── safety.py            # Blank screen detection
│   ├── db.py                # SQLite schema + queries
│   └── config.py            # Environment config
├── scripts/
│   ├── test_task.py         # CLI test script
│   └── test_mock.py         # Unit tests (8/8 passing)
├── .env.example
├── requirements.txt
└── README.md
```

---

## ⚙️ Configuration

| Variable | Default | Description |
|---|---|---|
| `MODEL_BACKEND` | `gemini` | `gemini` or `claude` |
| `GOOGLE_API_KEY` | — | Gemini API key (free) |
| `ANTHROPIC_API_KEY` | — | Claude API key (paid) |
| `GOOGLE_MODEL` | `gemini-flash-latest` | Gemini model name |
| `MAX_STEPS` | `10` | Max actions per task |
| `STEP_SETTLE_DELAY` | `0.3` | Seconds between actions |
| `STUCK_THRESHOLD` | `3` | Repeats before "stuck" |
| `API_TIMEOUT` | `60` | Seconds per AI call |
| `ADB_PATH` | `adb` | Path to ADB binary |

---

## 🧪 Testing

```bash
# Run mock tests (no device needed)
python scripts/test_mock.py

# Run on real device
python scripts/test_task.py "open Calculator"
```

**Test Results:**
```
test_happy_path_done ........... ✅
test_tap_then_done ............. ✅
test_blank_screenshot_stops .... ✅
test_no_device ................. ✅
test_blocked ................... ✅
test_stuck_detection ........... ✅
test_ask_user .................. ✅
test_model_failure ............. ✅

8 passed, 0 failed
```

---

## 🛡️ Safety Model

```
┌─────────────────────────────────────────────────┐
│  BLANK SCREEN DETECTED                          │
│                                                 │
│  Android FLAG_SECURE active                     │
│  (banking, payments, DRM content)               │
│                                                 │
│  → STOP immediately                             │
│  → Mark task as "awaiting_human"                │
│  → NEVER attempt to fill payment details        │
│  → NEVER try to bypass security                 │
│  → Return control to human                      │
└─────────────────────────────────────────────────┘
```

---

## 🔌 Extending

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

**Built with ❤️ for autonomous Android control**

*Voice will be wired in separately — this module handles text-in, ADB-out*

</div>
