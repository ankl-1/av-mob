"""Core agent loop — screenshot → decide → act → repeat.

This module is app-agnostic: it reads the active app config from the registry
and delegates UI knowledge to the model prompt.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time

from . import adb_controller, config, db, model_adapter, safety
from .apps import get_app
from .apps.base import AppConfig

log = logging.getLogger(__name__)

# Status constants returned to the caller.
STATUS_SUCCESS = "success"
STATUS_AWAITING_HUMAN = "awaiting_human"
STATUS_BLOCKED = "blocked"
STATUS_ASK_USER = "ask_user"
STATUS_STUCK = "stuck"
STATUS_MAX_STEPS = "max_steps_reached"
STATUS_ERROR = "error"

# --- Action executors -------------------------------------------------------


def _build_action_executors() -> dict:
    """Build the action executor map, respecting config toggles."""
    executors: dict = {
        "tap": lambda p: adb_controller.tap(p["x"], p["y"]),
        "swipe": lambda p: adb_controller.swipe(
            p["x1"], p["y1"], p["x2"], p["y2"], p.get("duration_ms", 300)
        ),
        "type": lambda p: adb_controller.type_text(p["text"]),
        "open_app": lambda p: adb_controller.open_app(p["package_name"]),
    }
    if config.BACK_ACTION_ENABLED:
        executors["back"] = lambda p: adb_controller.back()
    if config.WAIT_ACTION_ENABLED:
        executors["wait"] = lambda p: None  # No-op — just re-screenshot.
    return executors


_ACTION_EXECUTORS = _build_action_executors()

# --- Helpers ----------------------------------------------------------------


def _screenshot_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _resolve_active_app() -> AppConfig | None:
    """Resolve the active app config from the registry."""
    # Try by ACTIVE_APP name first.
    app_cfg = get_app(name=config.ACTIVE_APP)
    if app_cfg:
        return app_cfg
    # Fallback: try by WHATSAPP_PACKAGE for backward compat.
    app_cfg = get_app(package=config.WHATSAPP_PACKAGE)
    return app_cfg


def _is_foreground_matching(app_cfg: AppConfig) -> bool:
    """Check if the current foreground app matches the given app config."""
    current_pkg = adb_controller.get_foreground_package()
    if not current_pkg:
        return False
    return current_pkg in app_cfg.foreground_package_variants


def _ensure_foreground(app_cfg: AppConfig) -> bool:
    """Ensure the target app is in the foreground. Returns True if ready."""
    if _is_foreground_matching(app_cfg):
        return True
    current = adb_controller.get_foreground_package()
    log.info(
        "%s not in foreground (current: %s), attempting to launch...",
        app_cfg.name, current,
    )
    adb_controller.open_app(app_cfg.package)
    time.sleep(config.FOREGROUND_RECOVERY_DELAY)
    return _is_foreground_matching(app_cfg)


def _recover_foreground(app_cfg: AppConfig, task_id: int, step_num: int) -> dict | None:
    """Try to recover foreground after a loss.  Returns error dict if unrecoverable."""
    for attempt in range(1, config.FOREGROUND_LOSS_RETRIES + 1):
        log.warning(
            "Foreground recovery attempt %d/%d for %s at step %d",
            attempt, config.FOREGROUND_LOSS_RETRIES, app_cfg.name, step_num,
        )
        adb_controller.open_app(app_cfg.package)
        time.sleep(config.FOREGROUND_RECOVERY_DELAY)
        if _is_foreground_matching(app_cfg):
            log.info("Foreground recovered on attempt %d", attempt)
            return None  # Success — caller should continue.

    # All retries exhausted.
    db.update_task_status(task_id, STATUS_AWAITING_HUMAN)
    return {
        "task_id": task_id,
        "status": STATUS_AWAITING_HUMAN,
        "steps_taken": 0,
        "final_message": (
            f"{app_cfg.name} is not in the foreground and could not be recovered "
            f"after {config.FOREGROUND_LOSS_RETRIES} attempts. Human intervention required."
        ),
    }


# --- Main loop --------------------------------------------------------------


def run_task(
    task: str,
    model: model_adapter.ModelBackend | None = None,
    app_name: str | None = None,
) -> dict:
    """Execute a natural-language task on the connected Android device.

    The task is interpreted within the context of the active app
    (default: WhatsApp, override via *app_name* or ACTIVE_APP env var).

    Returns a dict with at least:
        task_id, status, steps_taken, final_message
    """
    # 0. Ensure DB is ready.
    db.init_db()

    # 1. Device check.
    if not adb_controller.is_device_connected():
        return {
            "task_id": None,
            "status": STATUS_ERROR,
            "steps_taken": 0,
            "final_message": "No Android device connected via ADB.",
        }

    # 1a. Resolve the active app.
    if app_name:
        app_cfg = get_app(name=app_name)
    else:
        app_cfg = _resolve_active_app()

    if app_cfg is None:
        return {
            "task_id": None,
            "status": STATUS_ERROR,
            "steps_taken": 0,
            "final_message": f"No app config found for '{config.ACTIVE_APP}'. Is it registered?",
        }

    log.info("Active app: %s (%s)", app_cfg.name, app_cfg.package)

    # Create task row first (needed for error logging).
    task_id = db.create_task(task)

    # 1b. Ensure app is in foreground before starting.
    if not _ensure_foreground(app_cfg):
        error = _recover_foreground(app_cfg, task_id, step_num=0)
        if error:
            return error

    # Use default backend if none supplied.
    if model is None:
        if config.MODEL_BACKEND == "gemini":
            model = model_adapter.GeminiBackend(app_config=app_cfg)
        else:
            model = model_adapter.ClaudeBackend(app_config=app_cfg)

    history: list[dict] = []
    prev_hash: str | None = None
    prev_screenshot: bytes | None = None
    last_action_sig: str | None = None
    consecutive_same: int = 0
    steps_taken = 0

    for step_num in range(1, config.MAX_STEPS + 1):
        # 2a. Screenshot.
        try:
            shot = adb_controller.screenshot()
        except Exception as exc:
            log.error("Screenshot failed at step %d: %s", step_num, exc)
            db.update_task_status(task_id, STATUS_ERROR)
            return {
                "task_id": task_id,
                "status": STATUS_ERROR,
                "steps_taken": steps_taken,
                "final_message": f"Screenshot failed: {exc}",
            }

        shot_hash = _screenshot_hash(shot)

        # 2b. Safety checks on the screenshot.
        screen_type = safety.detect_screen_type(shot)
        if screen_type == "blank":
            db.log_step(
                task_id, step_num,
                json.dumps({"action": "stop"}),
                "Blank screenshot detected (FLAG_SECURE or screen off)",
                shot_hash,
            )
            db.update_task_status(task_id, STATUS_AWAITING_HUMAN)
            return {
                "task_id": task_id,
                "status": STATUS_AWAITING_HUMAN,
                "steps_taken": steps_taken,
                "final_message": (
                    "Blank/secure screenshot detected — likely a banking, payment, "
                    "or DRM screen. Stopped automated actions; awaiting human."
                ),
            }
        if screen_type == "dark":
            log.warning("Very dark screenshot at step %d — possible lock screen or AOD", step_num)
            # Don't hard-stop, but warn.  The model can decide to block.

        # 2c. Foreground guard — verify the app is still in focus.
        if not _is_foreground_matching(app_cfg):
            log.warning(
                "%s no longer in foreground at step %d (current: %s)",
                app_cfg.name, step_num, adb_controller.get_foreground_package(),
            )
            # Attempt recovery before giving up.
            error = _recover_foreground(app_cfg, task_id, step_num)
            if error:
                return error
            # If recovery succeeded, take a fresh screenshot and continue.
            continue

        # 2d. Ask the model for the next action (with retry on rate-limit).
        action = None
        for attempt in range(4):
            try:
                action = model.decide_action(task, shot, history)
                break
            except Exception as exc:
                err_str = str(exc)
                is_retryable = any(code in err_str for code in ("429", "502", "503", "504"))
                if is_retryable and attempt < 3:
                    wait = min(10 * (attempt + 1), 60)
                    log.warning(
                        "Rate limit / timeout at step %d (attempt %d), retrying in %ds...",
                        step_num, attempt + 1, wait,
                    )
                    time.sleep(wait)
                else:
                    log.error("Model call failed at step %d: %s", step_num, exc)
                    db.update_task_status(task_id, STATUS_ERROR)
                    return {
                        "task_id": task_id,
                        "status": STATUS_ERROR,
                        "steps_taken": steps_taken,
                        "final_message": f"Model call failed: {exc}",
                    }

        action_name = action["action"]
        params = action.get("params", {})
        reasoning = action.get("reasoning", "")

        # 2e. Log the step.
        db.log_step(
            task_id, step_num,
            json.dumps(action, ensure_ascii=False),
            reasoning, shot_hash,
        )
        steps_taken = step_num

        # Append the model's decision to history.
        history.append({
            "role": "assistant",
            "content": json.dumps(action, ensure_ascii=False),
        })

        # 2f. Done?
        if action_name == "done":
            final_msg = params.get("message", "Task completed.")
            db.update_task_status(task_id, STATUS_SUCCESS)
            return {
                "task_id": task_id,
                "status": STATUS_SUCCESS,
                "steps_taken": steps_taken,
                "final_message": final_msg,
            }

        # 2g. Blocked / ask_user?
        if action_name in ("blocked", "ask_user"):
            db.update_task_status(task_id, action_name)
            final_msg = params.get("reason") or params.get("question") or reasoning
            return {
                "task_id": task_id,
                "status": action_name,
                "steps_taken": steps_taken,
                "final_message": final_msg,
            }

        # 2h. Stuck detection — same action + params with no screen change.
        action_sig = json.dumps({"action": action_name, "params": params}, sort_keys=True)
        if action_sig == last_action_sig and shot_hash == prev_hash:
            consecutive_same += 1
        else:
            consecutive_same = 0
        last_action_sig = action_sig
        prev_hash = shot_hash

        if consecutive_same >= config.STUCK_THRESHOLD:
            db.update_task_status(task_id, STATUS_STUCK)
            return {
                "task_id": task_id,
                "status": STATUS_STUCK,
                "steps_taken": steps_taken,
                "final_message": (
                    f"The same action ({action_name}) has been repeated "
                    f"{config.STUCK_THRESHOLD} times with no screen change."
                ),
            }

        # 2i. Execute the action.
        executor = _ACTION_EXECUTORS.get(action_name)
        if executor is None:
            log.warning("Unknown action '%s' — skipping execution", action_name)
            outcome_msg = f"Unknown action '{action_name}' — not executed."
        else:
            try:
                executor(params)
                outcome_msg = "Action executed successfully."
            except Exception as exc:
                log.error("Action execution failed: %s", exc)
                outcome_msg = f"Action execution failed: {exc}"

        # 2j. Screen-change verification — after non-wait actions, verify something changed.
        if action_name != "wait" and prev_screenshot is not None:
            time.sleep(config.POST_ACTION_SETTLE)
            try:
                post_shot = adb_controller.screenshot()
                diff = safety.screenshot_diff_ratio(prev_screenshot, post_shot)
                if diff < 0.005 and consecutive_same == 0:
                    log.info(
                        "Screen barely changed after '%s' (diff=%.4f) at step %d",
                        action_name, diff, step_num,
                    )
            except Exception:
                pass  # Non-critical — don't fail the loop over this.

        # Record the screenshot for next-step comparison.
        prev_screenshot = shot

        # Record the outcome so the model sees it on the next iteration.
        history.append({
            "role": "user",
            "content": outcome_msg,
        })

        # Give the UI time to settle.
        time.sleep(config.STEP_SETTLE_DELAY)

    # 3. MAX_STEPS reached.
    db.update_task_status(task_id, STATUS_MAX_STEPS)
    return {
        "task_id": task_id,
        "status": STATUS_MAX_STEPS,
        "steps_taken": steps_taken,
        "final_message": f"Reached the maximum of {config.MAX_STEPS} steps without completing the task.",
    }
