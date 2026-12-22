"""Autonomous Task Planning, Dependency Management, Checkpoints, Retries & Verification."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import threading
from typing import Any, Callable


_DESTRUCTIVE_TOOLS = {
    "delete_file",
    "close_all_tabs",
    "close_app",
}


@dataclass
class TaskStep:
    step_id: str
    description: str
    tool_name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    requires_approval: bool = False
    max_retries: int = 1
    status: str = "pending"  # pending | running | done | failed | skipped | awaiting_approval
    retries: int = 0
    result: dict[str, Any] = field(default_factory=dict)
    error: str = ""


@dataclass
class TaskPlan:
    goal: str
    steps: list[TaskStep] = field(default_factory=list)
    state: str = "planned"  # planned | running | completed | partial | failed | cancelled | awaiting_approval
    checkpoints: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))


class TaskPlanner:
    """Executes multi-step plans with dependency checks, approval gates, retries, and verification."""

    def build_plan(self, goal: str, raw_steps: list[dict[str, Any]]) -> TaskPlan:
        steps: list[TaskStep] = []
        for idx, item in enumerate(raw_steps, start=1):
            t_name = str(item.get("tool_name") or "")
            req_appr = bool(item.get("requires_approval", t_name in _DESTRUCTIVE_TOOLS))
            steps.append(
                TaskStep(
                    step_id=str(item.get("step_id") or f"step_{idx}"),
                    description=str(item.get("description") or t_name),
                    tool_name=t_name,
                    arguments=dict(item.get("arguments") or {}),
                    depends_on=list(item.get("depends_on") or []),
                    requires_approval=req_appr,
                    max_retries=int(item.get("max_retries", 1)),
                )
            )
        return TaskPlan(goal=goal, steps=steps, state="planned")

    def execute_plan(
        self,
        plan: TaskPlan,
        executor: Callable[[str, dict[str, Any]], dict[str, Any]],
        approval_callback: Callable[[TaskStep], bool] | None = None,
        progress_callback: Callable[[TaskStep], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> TaskPlan:
        plan.state = "running"
        step_map = {s.step_id: s for s in plan.steps}

        for step in plan.steps:
            if cancel_event and cancel_event.is_set():
                step.status = "skipped"
                plan.state = "cancelled"
                return plan

            # Dependency check
            unmet = [d for d in step.depends_on if d in step_map and step_map[d].status != "done"]
            if unmet:
                step.status = "skipped"
                step.error = f"Skipped due to unmet dependencies: {', '.join(unmet)}"
                continue

            # Safety approval checkpoint
            if step.requires_approval:
                approved = approval_callback(step) if approval_callback else False
                if not approved:
                    step.status = "awaiting_approval"
                    plan.state = "awaiting_approval"
                    plan.checkpoints.append(f"Approval required for {step.step_id}: {step.description}")
                    return plan

            step.status = "running"
            if progress_callback:
                progress_callback(step)

            attempts = 0
            while attempts <= step.max_retries:
                if cancel_event and cancel_event.is_set():
                    step.status = "skipped"
                    plan.state = "cancelled"
                    return plan
                try:
                    res = executor(step.tool_name, step.arguments)
                    step.result = res if isinstance(res, dict) else {"ok": bool(res)}
                    if step.result.get("ok", True):
                        step.status = "done"
                        step.error = ""
                        plan.checkpoints.append(f"Completed {step.step_id}: {step.description}")
                        break
                    step.error = str(step.result.get("error") or "Step returned ok=False")
                except Exception as exc:
                    step.error = str(exc)
                attempts += 1
                step.retries = attempts

            if step.status != "done":
                step.status = "failed"

        done_cnt = sum(1 for s in plan.steps if s.status == "done")
        fail_cnt = sum(1 for s in plan.steps if s.status == "failed")
        if done_cnt == len(plan.steps):
            plan.state = "completed"
        elif done_cnt > 0 and fail_cnt > 0:
            plan.state = "partial"
        elif fail_cnt > 0:
            plan.state = "failed"
        return plan
