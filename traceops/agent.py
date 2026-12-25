"""Bounded agent state machine.

    PLAN ──► GUARD ──► EXECUTE ──► VALIDATE ──► PLAN ...
      │        │          │            │
      │        └──────────┴────────────┴──► RECOVER ──► PLAN | FAILED (retries > n)
      ├──► DONE                │
      └──► HALTED_BUDGET     GUARD ──► HALTED_LOOP

Every transition is checked against TRANSITIONS; every state visit is a span.
The planner is any callable (LLM adapter or scripted fake). It sees tool *names + one line* and a
history summary capped at `history_token_cap` tokens. It never sees raw schemas unless it asks.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from .config import Limits
from .errors import BadPlanError, TraceOpsError
from .tokens import estimate_tokens, summarize_history
from .tools import Executor
from .tracing import TraceStore


class State(StrEnum):
    PLAN = "PLAN"
    GUARD = "GUARD"
    EXECUTE = "EXECUTE"
    VALIDATE = "VALIDATE"
    RECOVER = "RECOVER"
    DONE = "DONE"
    FAILED = "FAILED"
    HALTED_LOOP = "HALTED_LOOP"
    HALTED_BUDGET = "HALTED_BUDGET"


TERMINAL = {State.DONE, State.FAILED, State.HALTED_LOOP, State.HALTED_BUDGET}
TRANSITIONS: dict[State, set[State]] = {
    State.PLAN: {State.GUARD, State.DONE, State.RECOVER, State.HALTED_BUDGET, State.FAILED},
    State.GUARD: {State.EXECUTE, State.RECOVER, State.HALTED_LOOP, State.FAILED},
    State.EXECUTE: {State.VALIDATE, State.RECOVER, State.FAILED},
    State.VALIDATE: {State.PLAN, State.RECOVER},
    State.RECOVER: {State.PLAN, State.FAILED},
}


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["call_tool", "respond"]
    tool: str | None = None
    args: dict[str, Any] = {}
    text: str | None = None


@dataclass
class PlannerReply:
    step: dict  # raw: validated by the agent, never trusted
    tokens_in: int
    tokens_out: int


@dataclass
class PlannerContext:
    goal: str
    tools: list[dict[str, str]]
    history: str
    last_observation: dict | None
    last_error: str | None
    attempt: int


class Planner(Protocol):
    def __call__(self, ctx: PlannerContext) -> PlannerReply: ...


@dataclass
class RunResult:
    trace_id: str
    state: State
    answer: str | None
    tokens_used: int
    steps: int
    retries_used: int
    path: list[State] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    injection_findings: list[str] = field(default_factory=list)


def _fingerprint(tool: str, args: dict) -> str:
    """Whitespace/case-insensitive so trivially re-spelled repeats still count as a loop."""
    canon = {k: " ".join(v.split()).casefold().rstrip(";").strip() if isinstance(v, str) else v for k, v in args.items()}
    return hashlib.sha256(f"{tool}|{json.dumps(canon, sort_keys=True, default=str)}".encode()).hexdigest()[:16]


class Agent:
    def __init__(self, executor: Executor, planner: Planner, store: TraceStore, limits: Limits | None = None):
        self.ex, self.planner, self.store = executor, planner, store
        self.limits = limits or Limits()

    def run(self, goal: str) -> RunResult:
        L = self.limits
        tid = self.store.start_trace(goal, L.token_budget)
        r = RunResult(tid, State.PLAN, None, 0, 0, 0, [State.PLAN])
        history: list[dict] = [{"role": "user", "content": goal}]
        seen: dict[str, int] = {}
        consecutive_fail = 0
        step: Step | None = None
        obs: dict | None = None
        last_err: str | None = None

        def go(nxt: State) -> None:
            assert nxt in TRANSITIONS[r.state], f"illegal {r.state}->{nxt}"
            r.state = nxt
            r.path.append(nxt)

        with self.store.span(tid, "agent.run") as root:
            while r.state not in TERMINAL:
                s = r.state
                with self.store.span(tid, s.lower(), root.span_id, s) as sp:
                    try:
                        if s is State.PLAN:
                            if r.tokens_used >= L.token_budget or r.steps >= L.max_steps:
                                sp.error_type = "budget"
                                go(State.HALTED_BUDGET)
                                continue
                            ctx = PlannerContext(goal, self.ex.registry.catalog(),
                                                 summarize_history(history, L.history_token_cap),
                                                 obs, last_err, consecutive_fail)
                            reply = self.planner(ctx)
                            r.steps += 1
                            sp.tokens_in, sp.tokens_out = reply.tokens_in, reply.tokens_out
                            r.tokens_used += reply.tokens_in + reply.tokens_out
                            sp.attrs["history_tokens"] = estimate_tokens(ctx.history)
                            if r.tokens_used > L.token_budget:
                                sp.error_type = "budget"
                                go(State.HALTED_BUDGET)
                                continue
                            try:
                                step = Step.model_validate(reply.step)
                            except ValidationError as e:
                                raise BadPlanError("planner emitted invalid step") from e
                            if step.action == "respond":
                                r.answer = (step.text or "")[:2000]
                                go(State.DONE)
                            else:
                                go(State.GUARD)

                        elif s is State.GUARD:
                            assert step and step.tool
                            sp.attrs["tool"] = step.tool
                            # Loop = re-issuing a call that already *succeeded* (no new information).
                            # Failed retries are bounded separately by max_retries.
                            fp = _fingerprint(step.tool, step.args)
                            if seen.get(fp, 0) >= L.loop_threshold - 1:
                                sp.error_type = "loop"
                                go(State.HALTED_LOOP)
                                continue
                            self.ex.registry.get(step.tool)  # existence + manifest integrity
                            go(State.EXECUTE)

                        elif s is State.EXECUTE:
                            assert step and step.tool
                            sp.attrs["tool"] = step.tool
                            obs, findings = self.ex.call(step.tool, step.args)
                            if findings:
                                sp.error_type = "injection_detected"  # recorded, non-fatal
                                sp.attrs["findings"] = findings[:5]
                                r.injection_findings += findings
                            go(State.VALIDATE)

                        elif s is State.VALIDATE:
                            fp = _fingerprint(step.tool, step.args)
                            seen[fp] = seen.get(fp, 0) + 1
                            content = json.dumps(obs, default=str)
                            history.append({"role": "tool", "tool": step.tool, "content": content})
                            consecutive_fail, last_err = 0, None
                            go(State.PLAN)

                        elif s is State.RECOVER:
                            consecutive_fail += 1
                            if consecutive_fail > L.max_retries:
                                go(State.FAILED)
                            else:
                                r.retries_used += 1
                                go(State.PLAN)

                    except TraceOpsError as e:
                        sp.error_type = e.error_type
                        r.errors.append(e.error_type)
                        last_err = f"{e.error_type}: {str(e)[:200]}"
                        history.append({"role": "tool", "tool": getattr(step, "tool", None),
                                        "error_type": e.error_type, "content": last_err})
                        go(State.RECOVER if e.recoverable else State.FAILED)
            root.attrs.update(final=r.state.value, steps=r.steps, retries=r.retries_used)
        self.store.end_trace(tid, r.state.value)
        return r
