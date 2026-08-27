"""Safety utilities — detect blank / FLAG_SECURE / lock screen / notification shade screenshots."""

from __future__ import annotations

import logging
from io import BytesIO

import numpy as np
from PIL import Image

log = logging.getLogger(__name__)

# Pixel-variance threshold below which we consider the image "blank".
VARIANCE_THRESHOLD = 0.5

# A very dark screen (but not blank) might indicate lock screen or AOD.
DARK_MEAN_THRESHOLD = 15  # average pixel brightness (0–255)


def is_blank_screenshot(image_bytes: bytes) -> bool:
    """Return True if the screenshot is solid black / blank.

    Android screens protected with ``FLAG_SECURE`` (banking apps, payment
    flows, DRM content, etc.) produce an entirely black screenshot.  Rather
    than attempting to route around this, the agent loop must hard-stop.
    """
    try:
        img = Image.open(BytesIO(image_bytes)).convert("L")  # greyscale
        arr = np.asarray(img, dtype=np.float32)
        variance = float(arr.var())
        return variance < VARIANCE_THRESHOLD
    except Exception:
        # If we can't even decode the image, treat it as unusable.
        return True


def is_dark_screenshot(image_bytes: bytes) -> bool:
    """Return True if the screenshot is very dark (possible lock screen / AOD).

    This is a softer check than ``is_blank_screenshot`` — the image has some
    variance but the overall brightness is extremely low.
    """
    try:
        img = Image.open(BytesIO(image_bytes)).convert("L")
        arr = np.asarray(img, dtype=np.float32)
        mean_brightness = float(arr.mean())
        variance = float(arr.var())
        # Dark but not blank: some variance but very low brightness.
        return mean_brightness < DARK_MEAN_THRESHOLD and variance > VARIANCE_THRESHOLD
    except Exception:
        return False


def detect_screen_type(image_bytes: bytes) -> str:
    """Classify the screenshot into a high-level screen category.

    Returns one of:
      - "blank"       — FLAG_SECURE or screen off
      - "dark"        — possible lock screen / always-on display
      - "normal"      — standard usable screen
    """
    if is_blank_screenshot(image_bytes):
        return "blank"
    if is_dark_screenshot(image_bytes):
        return "dark"
    return "normal"


def screenshot_diff_ratio(prev_bytes: bytes, curr_bytes: bytes) -> float:
    """Compare two screenshots and return a 0.0–1.0 ratio of changed pixels.

    Useful for detecting whether an action actually changed the screen.
    A ratio near 0.0 means the screen is essentially identical.
    A ratio above ~0.05 means something visible changed.
    """
    try:
        prev = Image.open(BytesIO(prev_bytes)).convert("L").resize((256, 256))
        curr = Image.open(BytesIO(curr_bytes)).convert("L").resize((256, 256))
        prev_arr = np.asarray(prev, dtype=np.float32)
        curr_arr = np.asarray(curr, dtype=np.float32)
        diff = np.abs(prev_arr - curr_arr)
        # Count pixels that changed by more than a small threshold.
        changed = np.sum(diff > 5.0)
        total = diff.size
        return float(changed / total) if total > 0 else 0.0
    except Exception as exc:
        log.warning("screenshot_diff_ratio failed: %s", exc)
        return 1.0  # Assume changed if we can't compare.
