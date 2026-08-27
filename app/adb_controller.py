"""Low-level ADB interaction — every command sent to the phone lives here."""

from __future__ import annotations

import logging
import subprocess
import shlex

from . import config

log = logging.getLogger(__name__)

ADB = config.ADB_PATH

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run(args: list[str], *, check: bool = False, capture: bool = True) -> subprocess.CompletedProcess:
    """Run an ADB command, returning the CompletedProcess."""
    log.debug("adb %s", " ".join(args))
    return subprocess.run(
        [ADB, *args],
        check=check,
        capture_output=capture,
        timeout=30,
    )


def _shell(cmd: str, *, check: bool = False) -> subprocess.CompletedProcess:
    try:
        return _run(["shell", cmd], check=check)
    except FileNotFoundError as exc:
        raise RuntimeError(f"adb binary not found on PATH: {exc}") from exc


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_device_connected() -> bool:
    """Return True if at least one ADB device is attached and online."""
    try:
        result = _run(["devices"])
    except FileNotFoundError:
        log.error("adb binary not found on PATH")
        return False
    lines = result.stdout.decode(errors="replace").strip().splitlines()
    # First line is "List of devices attached"; real entries follow.
    device_lines = [l for l in lines[1:] if l.strip() and "device" in l]
    return len(device_lines) > 0


def screenshot() -> bytes:
    """Capture a PNG screenshot and return the raw bytes."""
    try:
        result = _run(["exec-out", "screencap", "-p"], capture=True)
    except FileNotFoundError as exc:
        raise RuntimeError(f"adb binary not found on PATH: {exc}") from exc
    if result.returncode != 0:
        raise RuntimeError(
            f"screencap failed (rc={result.returncode}): {result.stderr.decode(errors='replace')}"
        )
    return result.stdout


def get_foreground_package() -> str | None:
    """Return the package name of the currently foreground app, or None if unknown."""
    try:
        # dumpsys window windows | grep -E 'mCurrentFocus|mFocusedApp' | head -1
        result = _run(["shell", "dumpsys", "window", "windows"], capture=True)
        output = result.stdout.decode(errors="replace")
        for line in output.splitlines():
            if "mCurrentFocus" in line or "mFocusedApp" in line:
                # Format: mCurrentFocus=Window{... u0 com.whatsapp/com.whatsapp.Main ...}
                import re
                match = re.search(r'([a-zA-Z0-9_.]+)/[a-zA-Z0-9_.]+', line)
                if match:
                    return match.group(1)
        return None
    except Exception as exc:
        log.warning("Failed to get foreground package: %s", exc)
        return None


def is_whatsapp_foreground() -> bool:
    """Return True if WhatsApp is currently the foreground app."""
    pkg = get_foreground_package()
    return pkg == config.WHATSAPP_PACKAGE


def open_whatsapp() -> None:
    """Launch WhatsApp by package name."""
    open_app(config.WHATSAPP_PACKAGE)


def tap(x: int, y: int) -> None:
    _shell(f"input tap {x} {y}")


def swipe(x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
    _shell(f"input swipe {x1} {y1} {x2} {y2} {duration_ms}")


def type_text(text: str) -> None:
    """Type *text* on the device.

    ``adb shell input text`` requires spaces to be encoded as ``%s`` and
    shell-special characters to be percent-encoded (``%HH``).  We encode
    everything that isn't alphanumeric or a handful of safe characters.
    """
    safe = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
               "-_.~!*'();:@&=+$,/?#[]")
    encoded_chars: list[str] = []
    for ch in text:
        if ch in safe:
            encoded_chars.append(ch)
        elif ch == " ":
            encoded_chars.append("%s")
        else:
            encoded_chars.append(f"%{ord(ch):02X}")
    encoded = "".join(encoded_chars)
    _shell(f"input text '{encoded}'")


def back() -> None:
    """Press the Android back button (KEYCODE_BACK)."""
    _shell("input keyevent KEYCODE_BACK")


def home() -> None:
    """Press the Android home button (KEYCODE_HOME)."""
    _shell("input keyevent KEYCODE_HOME")


def open_app(package_name: str) -> None:
    """Launch an app by package name using monkey (no activity resolution needed)."""
    _shell(f"monkey -p {shlex.quote(package_name)} -c android.intent.category.LAUNCHER 1")


def set_alarm(hour: int, minute: int) -> None:
    """Set an alarm via Android intent — fully deterministic, no vision needed."""
    _shell(
        f"am start -a android.intent.action.SET_ALARM "
        f"--ei android.intent.extra.alarm.HOUR {hour} "
        f"--ei android.intent.extra.alarm.MINUTES {minute} "
        f"--ez android.intent.extra.alarm.SKIP_UI true"
    )
