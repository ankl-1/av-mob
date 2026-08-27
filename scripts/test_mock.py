#!/usr/bin/env python3
"""Integration test — mocks ADB + model backend, runs agent_loop end-to-end.

Covers: normal completion, blank-screenshot stop, stuck detection, blocked status,
        foreground-loss recovery, back/wait actions, ask_user, model failure.

Run with: python scripts/test_mock.py
"""

import sys
import os
import io
import json
import hashlib
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image
import numpy as np


def _make_screenshot(color=(100, 150, 200)) -> bytes:
    """Create a small valid PNG screenshot with enough pixel variance."""
    rng = np.random.RandomState(42)
    arr = rng.randint(0, 256, (64, 64, 3), dtype=np.uint8)
    offset = np.array(color, dtype=np.int16)
    arr = ((arr.astype(np.int16) + offset) % 256).astype(np.uint8)
    img = Image.fromarray(arr)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_blank_screenshot() -> bytes:
    img = Image.new("RGB", (64, 64), (0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class MockModelBackend:
    """A model backend whose responses are queued up."""

    def __init__(self, responses):
        self._responses = list(responses)
        self._calls = []

    def decide_action(self, task, screenshot, history):
        self._calls.append({"task": task, "history_len": len(history)})
        if not self._responses:
            return {"action": "done", "params": {"message": "auto-done"}, "reasoning": "fallback"}
        return self._responses.pop(0)


class TestAgentLoop(unittest.TestCase):

    # ---------------------------------------------------------------
    # Test 1: happy path — model says "done" on first step
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    def test_happy_path_done(self, mock_adb):
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_screenshot()
        mock_adb.get_foreground_package.return_value = "com.whatsapp"

        model = MockModelBackend([
            {"action": "done", "params": {"message": "Task complete!"}, "reasoning": "saw success"},
        ])

        from app.agent_loop import run_task
        result = run_task("open calculator", model=model)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["steps_taken"], 1)
        self.assertEqual(result["final_message"], "Task complete!")
        self.assertIsNotNone(result["task_id"])
        print("  [PASS] happy path done")

    # ---------------------------------------------------------------
    # Test 2: tap -> done
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    def test_tap_then_done(self, mock_adb):
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_screenshot()
        mock_adb.get_foreground_package.return_value = "com.whatsapp"
        mock_adb.tap.return_value = None

        model = MockModelBackend([
            {"action": "tap", "params": {"x": 100, "y": 200}, "reasoning": "tapping icon"},
            {"action": "done", "params": {"message": "opened"}, "reasoning": "app opened"},
        ])

        from app.agent_loop import run_task
        result = run_task("open youtube", model=model)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["steps_taken"], 2)
        mock_adb.tap.assert_called_once_with(100, 200)
        self.assertEqual(len(model._calls), 2)
        self.assertEqual(model._calls[1]["history_len"], 2)
        print("  [PASS] tap then done")

    # ---------------------------------------------------------------
    # Test 3: blank screenshot -> awaiting_human
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    def test_blank_screenshot_stops(self, mock_adb):
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_blank_screenshot()
        mock_adb.get_foreground_package.return_value = "com.whatsapp"

        model = MockModelBackend([])

        from app.agent_loop import run_task
        result = run_task("check bank balance", model=model)

        self.assertEqual(result["status"], "awaiting_human")
        self.assertIn("Blank", result["final_message"])
        self.assertEqual(len(model._calls), 0)
        print("  [PASS] blank screenshot stops")

    # ---------------------------------------------------------------
    # Test 4: no device -> error
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    def test_no_device(self, mock_adb):
        mock_adb.is_device_connected.return_value = False

        from app.agent_loop import run_task
        result = run_task("anything")

        self.assertEqual(result["status"], "error")
        self.assertEqual(result["steps_taken"], 0)
        self.assertIn("No Android device", result["final_message"])
        print("  [PASS] no device error")

    # ---------------------------------------------------------------
    # Test 5: blocked -> returns blocked
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    def test_blocked(self, mock_adb):
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_screenshot()
        mock_adb.get_foreground_package.return_value = "com.whatsapp"

        model = MockModelBackend([
            {"action": "blocked", "params": {"reason": "Cannot find the button"}, "reasoning": "confusing screen"},
        ])

        from app.agent_loop import run_task
        result = run_task("do something impossible", model=model)

        self.assertEqual(result["status"], "blocked")
        self.assertIn("Cannot find", result["final_message"])
        print("  [PASS] blocked status")

    # ---------------------------------------------------------------
    # Test 6: stuck detection — same action 3x with no screen change
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    @patch("app.agent_loop.time.sleep")
    def test_stuck_detection(self, mock_sleep, mock_adb):
        mock_adb.is_device_connected.return_value = True
        same_screen = _make_screenshot(color=(50, 50, 50))
        mock_adb.screenshot.return_value = same_screen
        mock_adb.get_foreground_package.return_value = "com.whatsapp"
        mock_adb.tap.return_value = None

        model = MockModelBackend([
            {"action": "tap", "params": {"x": 100, "y": 200}, "reasoning": "try 1"},
            {"action": "tap", "params": {"x": 100, "y": 200}, "reasoning": "try 2"},
            {"action": "tap", "params": {"x": 100, "y": 200}, "reasoning": "try 3"},
            {"action": "tap", "params": {"x": 100, "y": 200}, "reasoning": "try 4"},
        ])

        from app.agent_loop import run_task
        result = run_task("tap something", model=model)

        self.assertEqual(result["status"], "stuck")
        self.assertIn("repeated", result["final_message"])
        self.assertEqual(mock_adb.tap.call_count, 3)
        print("  [PASS] stuck detection")

    # ---------------------------------------------------------------
    # Test 7: ask_user -> returns ask_user
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    def test_ask_user(self, mock_adb):
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_screenshot()
        mock_adb.get_foreground_package.return_value = "com.whatsapp"

        model = MockModelBackend([
            {"action": "ask_user", "params": {"question": "Which flavor?"}, "reasoning": "need info"},
        ])

        from app.agent_loop import run_task
        result = run_task("order ice cream", model=model)

        self.assertEqual(result["status"], "ask_user")
        self.assertIn("Which flavor", result["final_message"])
        print("  [PASS] ask_user status")

    # ---------------------------------------------------------------
    # Test 8: model failure -> error
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    def test_model_failure(self, mock_adb):
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_screenshot()
        mock_adb.get_foreground_package.return_value = "com.whatsapp"

        class FailingModel:
            def decide_action(self, task, screenshot, history):
                raise RuntimeError("API is down")

        from app.agent_loop import run_task
        result = run_task("anything", model=FailingModel())

        self.assertEqual(result["status"], "error")
        self.assertIn("Model call failed", result["final_message"])
        print("  [PASS] model failure")

    # ---------------------------------------------------------------
    # Test 9: foreground loss -> recovery succeeds
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    @patch("app.agent_loop.time.sleep")
    def test_foreground_loss_recovery(self, mock_sleep, mock_adb):
        """App leaves foreground on step 1, then recovers on step 2."""
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_screenshot()
        mock_adb.get_foreground_package.return_value = "com.whatsapp"
        mock_adb.open_app.return_value = None

        # Simulate: foreground is lost at step 2, then recovered.
        call_count = [0]
        def fg_side_effect():
            call_count[0] += 1
            if call_count[0] <= 3:
                return "com.whatsapp"  # steps 1-3 (init + step 1 + recovery check)
            return "com.other.app"  # step 2 foreground check fails

        mock_adb.get_foreground_package.side_effect = fg_side_effect

        model = MockModelBackend([
            {"action": "tap", "params": {"x": 100, "y": 200}, "reasoning": "tapping"},
            {"action": "done", "params": {"message": "recovered and done"}, "reasoning": "success"},
        ])

        from app.agent_loop import run_task
        result = run_task("do something", model=model)

        # Should succeed because foreground was recovered.
        self.assertEqual(result["status"], "success")
        print("  [PASS] foreground loss recovery")

    # ---------------------------------------------------------------
    # Test 10: foreground loss -> unrecoverable -> awaiting_human
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    @patch("app.agent_loop.time.sleep")
    def test_foreground_loss_unrecoverable(self, mock_sleep, mock_adb):
        """App never returns to foreground."""
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_screenshot()
        mock_adb.get_foreground_package.return_value = "com.other.app"
        mock_adb.open_app.return_value = None

        model = MockModelBackend([])

        from app.agent_loop import run_task
        result = run_task("do something", model=model)

        self.assertEqual(result["status"], "awaiting_human")
        self.assertIn("could not be recovered", result["final_message"])
        # Initial _ensure_foreground + FOREGROUND_LOSS_RETRIES recovery attempts = 4
        self.assertEqual(mock_adb.open_app.call_count, 4)
        print("  [PASS] foreground loss unrecoverable")

    # ---------------------------------------------------------------
    # Test 11: back action executes correctly
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    def test_back_action(self, mock_adb):
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_screenshot()
        mock_adb.get_foreground_package.return_value = "com.whatsapp"
        mock_adb.back.return_value = None

        model = MockModelBackend([
            {"action": "back", "params": {}, "reasoning": "dismiss keyboard"},
            {"action": "done", "params": {"message": "done"}, "reasoning": "complete"},
        ])

        from app.agent_loop import run_task
        result = run_task("go back", model=model)

        self.assertEqual(result["status"], "success")
        mock_adb.back.assert_called_once()
        print("  [PASS] back action")

    # ---------------------------------------------------------------
    # Test 12: wait action executes correctly
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    def test_wait_action(self, mock_adb):
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_screenshot()
        mock_adb.get_foreground_package.return_value = "com.whatsapp"

        model = MockModelBackend([
            {"action": "wait", "params": {}, "reasoning": "loading"},
            {"action": "done", "params": {"message": "loaded"}, "reasoning": "ready"},
        ])

        from app.agent_loop import run_task
        result = run_task("wait for load", model=model)

        self.assertEqual(result["status"], "success")
        # back should NOT be called for wait.
        mock_adb.back.assert_not_called()
        print("  [PASS] wait action")

    # ---------------------------------------------------------------
    # Test 13: unknown action is skipped safely
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    def test_unknown_action(self, mock_adb):
        mock_adb.is_device_connected.return_value = True
        mock_adb.screenshot.return_value = _make_screenshot()
        mock_adb.get_foreground_package.return_value = "com.whatsapp"

        model = MockModelBackend([
            {"action": "fly_to_moon", "params": {}, "reasoning": "nonsense"},
            {"action": "done", "params": {"message": "ok"}, "reasoning": "recovery"},
        ])

        from app.agent_loop import run_task
        result = run_task("nonsense", model=model)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["steps_taken"], 2)
        print("  [PASS] unknown action skipped safely")

    # ---------------------------------------------------------------
    # Test 14: screen-change verification logs low diff
    # ---------------------------------------------------------------
    @patch("app.agent_loop.adb_controller")
    @patch("app.agent_loop.time.sleep")
    def test_screen_change_verification(self, mock_sleep, mock_adb):
        """After an action, if screen barely changes, it should be logged (not fatal)."""
        mock_adb.is_device_connected.return_value = True
        same_screen = _make_screenshot(color=(50, 50, 50))
        mock_adb.screenshot.return_value = same_screen
        mock_adb.get_foreground_package.return_value = "com.whatsapp"
        mock_adb.tap.return_value = None

        model = MockModelBackend([
            {"action": "tap", "params": {"x": 100, "y": 200}, "reasoning": "tap"},
            {"action": "done", "params": {"message": "done"}, "reasoning": "ok"},
        ])

        from app.agent_loop import run_task
        result = run_task("tap", model=model)

        # Should still succeed — low diff is logged, not fatal.
        self.assertEqual(result["status"], "success")
        print("  [PASS] screen-change verification (non-fatal)")


if __name__ == "__main__":
    print("\n=== AEVORA Agent Loop Integration Tests ===\n")
    unittest.main(verbosity=0)
