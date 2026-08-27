"""Swappable AI backend interface.

Define an abstract ``ModelBackend`` and ship concrete implementations
(``ClaudeBackend``, ``GeminiBackend``) that talk to their respective APIs
with vision support.

Each backend receives an ``AppConfig`` at construction time and builds
an app-specific system prompt automatically.
"""

from __future__ import annotations

import base64
import json
import logging
import re
from abc import ABC, abstractmethod
from io import BytesIO

import anthropic
import google.generativeai as genai
from PIL import Image

from . import config
from .apps.base import AppConfig

# Max width for screenshots sent to the model.  Reduces base64 payload
# from ~4 MB to ~200 KB on a 1240x2772 screen, cutting API latency dramatically.
_MAX_SCREENSHOT_WIDTH = 1024


def _compress_screenshot(image_bytes: bytes) -> bytes:
    """Resize and JPEG-compress a PNG screenshot for faster API transfer."""
    img = Image.open(BytesIO(image_bytes))
    w, h = img.size
    if w > _MAX_SCREENSHOT_WIDTH:
        ratio = _MAX_SCREENSHOT_WIDTH / w
        img = img.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
    buf = BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=80)
    return buf.getvalue()


def _extract_json(text: str) -> dict:
    """Aggressively extract a JSON object from model output.

    Handles: markdown fences, trailing commas, leading/trailing text,
    and other common model quirks.
    """
    text = text.strip()

    # Strip markdown code fences.
    text = re.sub(r"^```(?:json)?\s*\n?", "", text)
    text = re.sub(r"\n?```\s*$", "", text)
    text = text.strip()

    # Find the first { and last } to extract the JSON object.
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        text = text[first_brace : last_brace + 1]

    # Try parsing as-is first.
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Fix trailing commas (common model mistake).
    fixed = re.sub(r",\s*([}\]])", r"\1", text)
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        pass

    # Last resort: try to find any {...} block via a lenient regex.
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    raise ValueError(f"Could not extract valid JSON from model output:\n{text[:500]}")


log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# System prompt builder
# ---------------------------------------------------------------------------

_BASE_PROMPT = """\
You are a mobile UI automation agent.  Your environment is EXCLUSIVELY \
the {app_name} application (package: {package}).

Given:
  - A screenshot of the current {app_name} screen (with screen resolution noted).
  - A natural-language task the user wants accomplished.
  - A history of actions you have already taken in this session.

Decide the SINGLE next action to take.

You MUST reply with exactly one JSON object and nothing else (no markdown, \
no explanation outside the JSON).  The shape is always:

{{
  "action": "<one of the actions listed below>",
  "params": {{ ... }},
  "reasoning": "<one-sentence explanation of why this action>"
}}

ACTIONS:
  tap       -> {{"x": <int>, "y": <int>}}                         Tap a point on the screen.
  swipe     -> {{"x1": <int>, "y1": <int>, "x2": <int>, "y2": <int>, "duration_ms": <int>}}   Swipe gesture.
  type      -> {{"text": "<string>"}}                              Type text into the focused input.
  open_app  -> {{"package_name": "<string>"}}                      Launch an app by package name (last resort).
  back      -> {{}}                                                 Press Android back button (dismiss keyboard, go back).
  wait      -> {{}}                                                 Wait and re-screenshot (UI may be loading).
  done      -> {{"message": "<short completion message>"}}          Task is complete.
  blocked   -> {{"reason": "<why the task cannot continue>"}}       Task blocked — cannot proceed.
  ask_user  -> {{"question": "<clarifying question for the user>"}} Need info from the user.

COORDINATES:
  - All coordinates in ACTUAL screen resolution (provided in the prompt). Use the full range.
  - Tap the CENTER of icons/buttons/text, not edges.
  - Minimum touch target ~48dp (~72px on modern screens).
"""

_ACTION_DESCRIPTIONS = {
    "tap": "Tap a specific point on screen",
    "swipe": "Swipe from one point to another",
    "type": "Type text into a focused input field",
    "open_app": "Launch an app (only as last resort)",
    "back": "Press Android back button to go back or dismiss overlays",
    "wait": "Wait for the UI to load or settle, then re-examine",
    "done": "Signal that the task is complete",
    "blocked": "Signal that the task cannot continue",
    "ask_user": "Ask the user for clarification",
}


def build_system_prompt(app_config: AppConfig) -> str:
    """Assemble the full system prompt from the base template + app config."""
    actions_section = "  ".join(
        f"{name}" for name in _ACTION_DESCRIPTIONS
        if name in ("tap", "swipe", "type", "open_app", "back", "wait", "done", "blocked", "ask_user")
    )

    prompt = _BASE_PROMPT.format(
        app_name=app_config.name,
        package=app_config.package,
    )

    parts = [prompt]

    if app_config.ui_description:
        parts.append(app_config.ui_description)
    if app_config.navigation_principles:
        parts.append(app_config.navigation_principles)
    if app_config.safety_rules:
        parts.append(app_config.safety_rules)
    if app_config.known_workflows:
        parts.append(app_config.known_workflows)

    parts.append("""
GENERAL RULES:
  - If the user's task is visibly complete, use "done".
  - If stuck, confused, or cannot safely proceed, use "blocked" or "ask_user".
  - NEVER output anything except the JSON object.
  - When something is not visible, ALWAYS try swiping/exploring first.
  - Use "back" to dismiss keyboards, close menus, go back from sub-screens.
  - Use "wait" if the screen appears to be loading or transitioning.
  - Keep reasoning short (one sentence max).
""")

    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Abstract backend
# ---------------------------------------------------------------------------


class ModelBackend(ABC):
    """Abstract base class for vision-model backends."""

    def __init__(self, app_config: AppConfig | None = None) -> None:
        if app_config is None:
            # Lazy import to avoid circular dependency at module level.
            from .apps import get_app
            app_config = get_app(name=config.ACTIVE_APP)
            if app_config is None:
                from .apps.whatsapp import WhatsAppConfig
                app_config = WhatsAppConfig()
        self._app_config = app_config
        self._system_prompt = build_system_prompt(app_config)

    @abstractmethod
    def decide_action(
        self,
        task: str,
        screenshot: bytes,
        history: list[dict],
    ) -> dict:
        """Return a structured action dict as described by the system prompt."""


# ---------------------------------------------------------------------------
# Claude backend
# ---------------------------------------------------------------------------


class ClaudeBackend(ModelBackend):
    """Anthropic Claude with vision support (base64 image input)."""

    def __init__(self, app_config: AppConfig | None = None) -> None:
        super().__init__(app_config)
        if not config.ANTHROPIC_API_KEY:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set.  Add it to .env or the environment."
            )
        self._client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    def decide_action(
        self,
        task: str,
        screenshot: bytes,
        history: list[dict],
    ) -> dict:
        compressed = _compress_screenshot(screenshot)
        b64 = base64.standard_b64encode(compressed).decode("ascii")

        # Build the conversation messages list.
        messages: list[dict] = []

        # Include prior history as context (assistant + user turns).
        for entry in history:
            role = entry.get("role", "assistant")
            messages.append({
                "role": role,
                "content": entry.get("content", ""),
            })

        # Current turn: screenshot + task instruction.
        history_text = ""
        if history:
            history_text = (
                "\n\nHere is the history of actions taken so far:\n"
                + json.dumps(history, indent=2)
            )

        # Get original screen resolution from the raw PNG.
        try:
            orig = Image.open(BytesIO(screenshot))
            screen_w, screen_h = orig.size
        except Exception:
            screen_w, screen_h = 0, 0

        user_content: list[dict] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": b64,
                },
            },
            {
                "type": "text",
                "text": (
                    f"Task: {task}\n"
                    f"Screen resolution: {screen_w}x{screen_h} (use these coords)\n"
                    f"{history_text}\n\n"
                    "Look at the screenshot above and decide the single next action."
                ),
            },
        ]

        messages.append({"role": "user", "content": user_content})

        response = self._client.messages.create(
            model=config.ANTHROPIC_MODEL,
            max_tokens=1024,
            system=self._system_prompt,
            messages=messages,
        )

        # Guard against truncated responses.
        if response.stop_reason == "max_tokens":
            raise ValueError(
                "Model response was truncated (hit max_tokens). "
                "The model did not return a complete JSON object."
            )

        raw = response.content[0].text.strip()
        log.debug("Model raw output: %s", raw)

        action_dict = _extract_json(raw)

        # Validate required keys.
        if "action" not in action_dict:
            raise ValueError(f"Model response missing 'action' key: {raw[:300]}")

        # Normalize: ensure params exists.
        if "params" not in action_dict:
            action_dict["params"] = {
                k: v for k, v in action_dict.items()
                if k not in ("action", "reasoning")
            }

        return action_dict


# ---------------------------------------------------------------------------
# Gemini backend
# ---------------------------------------------------------------------------


class GeminiBackend(ModelBackend):
    """Google Gemini with vision support (multimodal input)."""

    def __init__(self, app_config: AppConfig | None = None) -> None:
        super().__init__(app_config)
        if not config.GOOGLE_API_KEY:
            raise RuntimeError(
                "GOOGLE_API_KEY is not set.  Add it to .env or the environment."
            )
        genai.configure(api_key=config.GOOGLE_API_KEY)
        self._model = genai.GenerativeModel(
            model_name=config.GOOGLE_MODEL,
            system_instruction=self._system_prompt,
        )

    def decide_action(
        self,
        task: str,
        screenshot: bytes,
        history: list[dict],
    ) -> dict:
        compressed = _compress_screenshot(screenshot)
        b64 = base64.standard_b64encode(compressed).decode("ascii")
        log.info("Compressed screenshot: %d -> %d bytes", len(screenshot), len(compressed))

        # Build conversation history for Gemini.
        contents: list[dict] = []
        for entry in history:
            role = "model" if entry.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [entry.get("content", "")]})

        # Current turn with screenshot.
        history_text = ""
        if history:
            history_text = (
                "\n\nHere is the history of actions taken so far:\n"
                + json.dumps(history, indent=2)
            )

        # Get original screen resolution from the raw PNG.
        try:
            orig = Image.open(BytesIO(screenshot))
            screen_w, screen_h = orig.size
        except Exception:
            screen_w, screen_h = 0, 0

        user_parts = [
            {
                "inline_data": {
                    "mime_type": "image/jpeg",
                    "data": b64,
                },
            },
            (
                f"Task: {task}\n"
                f"Screen resolution: {screen_w}x{screen_h} (use these coords)\n"
                f"{history_text}\n\n"
                "Look at the screenshot above and decide the single next action."
            ),
        ]
        contents.append({"role": "user", "parts": user_parts})

        response = self._model.generate_content(
            contents,
            request_options={"timeout": config.API_TIMEOUT},
        )
        raw = response.text.strip()
        log.debug("Gemini raw output: %s", raw)

        action_dict = _extract_json(raw)

        if "action" not in action_dict or "params" not in action_dict:
            raise ValueError(f"Model response missing required keys: {raw[:300]}")

        return action_dict
