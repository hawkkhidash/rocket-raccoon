from __future__ import annotations

import threading
import unittest

from core.platform_bridge import AndroidPlatformAdapter, WindowsPlatformAdapter
from core.task_planner import TaskPlanner


class TestPhase4Planner(unittest.TestCase):
    def test_planner_dependencies_retries_and_approval_gate(self) -> None:
        planner = TaskPlanner()
        plan = planner.build_plan(
            "Clean up temp file",
            [
                {"step_id": "s1", "description": "Scan folder", "tool_name": "list_directory", "max_retries": 1},
                {"step_id": "s2", "description": "Delete old file", "tool_name": "delete_file", "depends_on": ["s1"]},
            ],
        )
        self.assertEqual(plan.state, "planned")
        self.assertTrue(plan.steps[1].requires_approval)

        attempts = {"s1": 0}

        def fake_exec(name: str, args: dict) -> dict:
            if name == "list_directory":
                attempts["s1"] += 1
                if attempts["s1"] == 1:
                    return {"ok": False, "error": "Transient error"}
                return {"ok": True, "files": ["a.tmp"]}
            return {"ok": True}

        # Without approval, stops at s2 awaiting_approval
        res1 = planner.execute_plan(plan, fake_exec, approval_callback=lambda _s: False)
        self.assertEqual(res1.steps[0].status, "done")
        self.assertEqual(res1.steps[0].retries, 1)
        self.assertEqual(res1.state, "awaiting_approval")

        # With approval, completes
        plan2 = planner.build_plan(
            "Clean up temp file",
            [
                {"step_id": "s1", "description": "Scan folder", "tool_name": "list_directory"},
                {"step_id": "s2", "description": "Delete old file", "tool_name": "delete_file", "depends_on": ["s1"]},
            ],
        )
        res2 = planner.execute_plan(plan2, lambda _n, _a: {"ok": True}, approval_callback=lambda _s: True)
        self.assertEqual(res2.state, "completed")

    def test_planner_cancellation(self) -> None:
        planner = TaskPlanner()
        plan = planner.build_plan("Test cancel", [{"step_id": "s1", "tool_name": "noop"}])
        ev = threading.Event()
        ev.set()
        res = planner.execute_plan(plan, lambda _n, _a: {"ok": True}, cancel_event=ev)
        self.assertEqual(res.state, "cancelled")

    def test_platform_adapters_isolation(self) -> None:
        win = WindowsPlatformAdapter(None)
        self.assertTrue(win.supports_desktop_automation())
        self.assertFalse(win.supports_android_accessibility())
        r_win = win.execute_action("android_tap", {})
        self.assertFalse(r_win["ok"])

        and_ad = AndroidPlatformAdapter()
        self.assertFalse(and_ad.supports_desktop_automation())
        self.assertTrue(and_ad.supports_android_accessibility())
        r_and = and_ad.execute_action("desktop_click", {})
        self.assertFalse(r_and["ok"])


if __name__ == "__main__":
    unittest.main()
