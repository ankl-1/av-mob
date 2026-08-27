"""Central configuration — loads secrets from .env and exposes typed settings."""

import os
from dotenv import load_dotenv

load_dotenv()

# ---- Model keys ----
ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")

GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY", "")
GOOGLE_MODEL: str = os.getenv("GOOGLE_MODEL", "gemini-2.0-flash")

# ---- ADB ----
ADB_PATH: str = os.getenv("ADB_PATH", "adb")

# ---- Backend selection ----
# Which backend to use: "claude" or "gemini"
MODEL_BACKEND: str = os.getenv("MODEL_BACKEND", "gemini")

# ---- Active app ----
# Which app to automate.  Must match a registered AppConfig name (case-insensitive).
# Set via env; defaults to WhatsApp.
ACTIVE_APP: str = os.getenv("ACTIVE_APP", "whatsapp")

# Legacy constant — kept so existing code doesn't break.
# Prefer reading from the active app config instead.
WHATSAPP_PACKAGE: str = "com.whatsapp"


# ---- Agent loop defaults ----
def _int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except (ValueError, TypeError):
        return default


def _float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except (ValueError, TypeError):
        return default


# Max actions the agent can take before giving up.
MAX_STEPS: int = _int("MAX_STEPS", 20)

# Seconds to wait after each action for the UI to settle.
STEP_SETTLE_DELAY: float = _float("STEP_SETTLE_DELAY", 0.5)

# How many times the same action can repeat with no screen change before declaring stuck.
STUCK_THRESHOLD: int = _int("STUCK_THRESHOLD", 3)

# Seconds per model API call before timeout.
API_TIMEOUT: int = _int("API_TIMEOUT", 60)

# ---- Foreground-loss recovery ----
# How many times to try re-launching the app when it leaves foreground.
FOREGROUND_LOSS_RETRIES: int = _int("FOREGROUND_LOSS_RETRIES", 3)

# Seconds to wait after re-launching the app before checking foreground again.
FOREGROUND_RECOVERY_DELAY: float = _float("FOREGROUND_RECOVERY_DELAY", 3.0)

# ---- Action safety ----
# Seconds to wait after an action executes (extra settle time on top of STEP_SETTLE_DELAY).
POST_ACTION_SETTLE: float = _float("POST_ACTION_SETTLE", 0.2)

# Whether the "back" action (Android back button) is enabled.
BACK_ACTION_ENABLED: bool = os.getenv("BACK_ACTION_ENABLED", "1").strip() not in ("0", "false", "no")

# Whether the "wait" action (do nothing, just re-screenshot) is enabled.
WAIT_ACTION_ENABLED: bool = os.getenv("WAIT_ACTION_ENABLED", "1").strip() not in ("0", "false", "no")
