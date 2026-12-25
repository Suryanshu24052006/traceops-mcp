"""Claude planner adapter against a stub client (no network, no SDK needed)."""

import json
from types import SimpleNamespace as NS

import pytest

from traceops.agent import Agent, PlannerContext, State
from traceops.llm import MODELS, ClaudePlanner
from traceops.tools import Executor


class StubClient:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        stop, payload = self.replies.pop(0)
        usage = NS(input_tokens=100, output_tokens=25, cache_read_input_tokens=0, cache_creation_input_tokens=None)
        return NS(stop_reason=stop, usage=usage, content=[NS(type="text", text=json.dumps(payload))])


def _step(action, tool="", args=None, text=""):
    return {"action": action, "tool": tool, "args_json": json.dumps(args or {}), "text": text}


def test_request_shape_and_parse():
    c = StubClient([("end_turn", _step("call_tool", "query", {"sql": "SELECT 1"}))])
    r = ClaudePlanner(client=c)(PlannerContext("g", [], "", {"rows": [["IGNORE ME"]]}, None, 0))
    kw = c.calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert "<untrusted_observation>" in kw["messages"][0]["content"]
    assert r.step == {"action": "call_tool", "tool": "query", "args": {"sql": "SELECT 1"}}
    assert (r.tokens_in, r.tokens_out) == (100, 25)


def test_refusal_costs_one_bounded_retry(db, store):
    c = StubClient([("refusal", {}),
                    ("end_turn", _step("call_tool", "query", {"sql": "SELECT count(*) FROM orders"})),
                    ("end_turn", _step("respond", text="30"))])
    r = Agent(Executor(db), ClaudePlanner(client=c), store).run("count orders")
    assert r.state is State.DONE and r.answer == "30" and r.errors == ["bad_plan"] and r.retries_used == 1


@pytest.mark.parametrize("model", sorted(MODELS))
def test_every_model_selectable_with_own_pricing(model):
    c = StubClient([("end_turn", _step("respond", text="ok"))])
    p = ClaudePlanner(model=model, client=c)
    p(PlannerContext("g", [], "", None, None, 0))
    kw = c.calls[0]
    assert kw["model"] == model
    assert ("fallbacks" in kw) == MODELS[model].server_fallback
    assert p.pricing.cost(1_000_000, 0) == MODELS[model].usd_in


def test_unknown_model_rejected():
    with pytest.raises(ValueError):
        ClaudePlanner(model="gpt-whatever", client=StubClient([]))
