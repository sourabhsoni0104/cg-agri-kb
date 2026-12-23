"""Shared agent machinery: the trace every agent writes into.

Each agent records three kinds of event, which is exactly what the
trace view shows (source input -> agent decision -> tool
invocation -> tool result -> output):

  decision     what the agent chose and why, and whether a rule or the model chose it
  tool_call    the tool name and the arguments passed to it
  tool_result  a compact summary of what came back, with duration

The same list is persisted to the agent_step table and converted into the
OpenAI style message trajectory that agentevals' trajectory evaluators read.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Iterator


class Trace:
    def __init__(self, steps: list[dict] | None = None):
        self.steps: list[dict] = steps if steps is not None else []

    def decision(self, agent: str, name: str, *, decided_by: str = "rule", **payload) -> None:
        self.steps.append({"agent": agent, "step_type": "decision", "name": name,
                           "decided_by": decided_by, "payload": payload})

    def output(self, agent: str, name: str, **payload) -> None:
        self.steps.append({"agent": agent, "step_type": "output", "name": name,
                           "payload": payload})

    def error(self, agent: str, name: str, message: str, **payload) -> None:
        self.steps.append({"agent": agent, "step_type": "error", "name": name,
                           "payload": {"message": message, **payload}})

    def retry(self, agent: str, name: str, attempt: int, reason: str) -> None:
        self.steps.append({"agent": agent, "step_type": "retry", "name": name,
                           "payload": {"attempt": attempt, "reason": reason}})

    @contextmanager
    def tool(self, agent: str, tool: str, **args) -> Iterator[dict]:
        """Record a tool call and its result. The body fills `result` with a
        compact summary; the full output stays in agent state, not the trace."""
        self.steps.append({"agent": agent, "step_type": "tool_call", "name": tool,
                           "payload": args})
        result: dict[str, Any] = {}
        t0 = time.perf_counter()
        try:
            yield result
            status = "ok"
        except Exception as e:
            status = "error"
            result.setdefault("error", f"{type(e).__name__}: {e}")
            raise
        finally:
            self.steps.append({"agent": agent, "step_type": "tool_result", "name": tool,
                               "payload": {"status": status, **result},
                               "duration_ms": int((time.perf_counter() - t0) * 1000)})


def to_openai_trajectory(steps: list[dict]) -> list[dict]:
    """Convert a trace into the message format agentevals expects.

    Each tool_call becomes an assistant message carrying a function call;
    each tool_result becomes a tool message. Decisions become assistant text
    so that LLM-as-judge evaluators can read the reasoning in order.
    """
    msgs: list[dict] = []
    call_ids: dict[str, list[str]] = {}
    n = 0
    for s in steps:
        if s["step_type"] == "tool_call":
            n += 1
            cid = f"call_{n}"
            call_ids.setdefault(s["name"], []).append(cid)
            import json
            msgs.append({"role": "assistant", "content": "",
                         "tool_calls": [{"id": cid, "type": "function", "function": {
                             "name": s["name"],
                             "arguments": json.dumps(s.get("payload") or {}, ensure_ascii=False,
                                                     default=str)}}]})
        elif s["step_type"] == "tool_result":
            ids = call_ids.get(s["name"]) or [f"call_{n}"]
            import json
            msgs.append({"role": "tool", "tool_call_id": ids.pop(0),
                         "content": json.dumps(s.get("payload") or {}, ensure_ascii=False,
                                               default=str)[:2000]})
        elif s["step_type"] in ("decision", "output", "error"):
            p = s.get("payload") or {}
            msgs.append({"role": "assistant",
                         "content": f"[{s['agent']}:{s['step_type']}] {s['name']} {p}"[:1500]})
    return msgs
