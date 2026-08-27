#!/usr/bin/env python3
"""CLI helper — run a task on the connected device and print each step.

Usage:
    python scripts/test_task.py "Send Rahul a message saying I'll be late"
    python scripts/test_task.py --app whatsapp "Open the College group"
"""

import sys
import os
import json
import logging

# Ensure the aevora-backend package is importable when running from repo root.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
log = logging.getLogger("test_task")


class _PrintingBackend:
    """Minimal wrapper around ClaudeBackend that prints every decision."""

    def __init__(self, app_config=None):
        from app.model_adapter import ClaudeBackend
        self._inner = ClaudeBackend(app_config=app_config)

    def decide_action(self, task, screenshot, history):
        action = self._inner.decide_action(task, screenshot, history)
        step = len(history) + 1
        print(f"\n{'─'*60}")
        print(f"  Step {step}")
        print(f"  Action   : {action['action']}")
        print(f"  Params   : {json.dumps(action.get('params', {}))}")
        print(f"  Reasoning: {action.get('reasoning', '')}")
        print(f"{'─'*60}")
        return action


def main():
    # Parse args.
    app_name = None
    args = sys.argv[1:]
    if "--app" in args:
        idx = args.index("--app")
        if idx + 1 < len(args):
            app_name = args[idx + 1]
            args = args[:idx] + args[idx + 2:]

    if not args:
        print(f"Usage: python {sys.argv[0]} [--app <name>] <task description>")
        print(f"Example: python {sys.argv[0]} \"Send Rahul a message saying I'll be late\"")
        print(f"Example: python {sys.argv[0]} --app whatsapp \"Open the College group\"")
        sys.exit(1)

    task = " ".join(args).strip()
    if not task:
        print("Error: task description is empty.")
        sys.exit(1)

    from app import config
    from app.apps import get_app, list_apps

    # Resolve app.
    if app_name:
        app_cfg = get_app(name=app_name)
    else:
        app_cfg = get_app(name=config.ACTIVE_APP)

    if app_cfg is None:
        print(f"Error: no app config found for '{app_name or config.ACTIVE_APP}'.")
        print("Available apps:", ", ".join(a.name for a in list_apps()))
        sys.exit(1)

    print(f"\n📱 App   : {app_cfg.name} ({app_cfg.package})")
    print(f"🔧 Task  : {task}\n")
    print(f"   MAX_STEPS        = {config.MAX_STEPS}")
    print(f"   STUCK_LIMIT      = {config.STUCK_THRESHOLD}")
    print(f"   FG_LOSS_RETRIES  = {config.FOREGROUND_LOSS_RETRIES}")
    print(f"   BACK_ACTION      = {config.BACK_ACTION_ENABLED}")
    print(f"   WAIT_ACTION      = {config.WAIT_ACTION_ENABLED}\n")

    if not config.ANTHROPIC_API_KEY:
        print("Error: ANTHROPIC_API_KEY is not set.")
        print("  Copy .env.example to .env and add your key.")
        sys.exit(1)

    try:
        backend = _PrintingBackend(app_config=app_cfg)
    except Exception as exc:
        print(f"Error: could not initialise model backend: {exc}")
        sys.exit(1)

    from app.agent_loop import run_task

    result = run_task(task, model=backend, app_name=app_cfg.name)

    print(f"\n{'═'*60}")
    print(f"  RESULT")
    print(f"  Status        : {result['status']}")
    print(f"  Steps taken   : {result['steps_taken']}")
    print(f"  Final message : {result['final_message']}")
    print(f"  Task ID       : {result.get('task_id')}")
    print(f"{'═'*60}\n")


if __name__ == "__main__":
    main()
