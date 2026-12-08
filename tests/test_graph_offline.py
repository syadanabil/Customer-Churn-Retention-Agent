"""
tests/test_graph_offline.py - the LangGraph agent tested with a fake LLM (Member 6)

Gemini gives different answers each run, and some situations (a run that
needs more than 5 iterations, a tool crash, the LLM itself failing) are hard
to cause on purpose. Here a FakeLLM replaces Gemini and follows a fixed
script, and fake tools replace the real ones, so the graph's own behaviour is
tested the same way every time:

  - early stop (answer with no tools), one tool then answer
  - several tool calls in one round count as ONE iteration
  - the 5-iteration cap and the wrap-up node (and its fallback)
  - unknown tool, invalid tool input, tool crash, tool error result
  - the LLM failing (no key, quota, network)
  - per-iteration logs and the JSONL log file
  - conversation history (the CLI's memory) and the per-request iteration count

Needs: nothing external (no Gemini key, no Neo4j, no ChromaDB).

Run from the project folder:
    python tests/test_graph_offline.py

Saves its output to logs/test_graph_offline_log.txt.
"""

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402

import agent.graph as G  # noqa: E402
from agent.logger import read_log  # noqa: E402
from agent.prompts import WRAP_UP_PROMPT  # noqa: E402
from agent.state import MAX_ITERATIONS  # noqa: E402

LOG_FILE = ROOT / "logs" / "test_graph_offline_log.txt"
lines, passed, failed = [], 0, 0


def say(text=""):
    print(text)
    lines.append(text)


def check(name, condition):
    global passed, failed
    passed, failed = (passed + 1, failed) if condition else (passed, failed + 1)
    say(f"  {'PASS' if condition else 'FAIL'}  {name}")


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------
class FakeLLM:
    """Stands in for Gemini. `script(messages, n)` decides each reply (n = call number)."""

    def __init__(self, script):
        self.script, self.calls = script, []

    def invoke(self, messages):
        self.calls.append(messages)
        return self.script(messages, len(self.calls))


class FakeTool:
    def __init__(self, name, fn):
        self.name, self.fn = name, fn

    def invoke(self, args):
        return self.fn(args)


def ok_tool(name):
    return FakeTool(name, lambda args: {"status": "ok", "data": {"echo": args}, "message": f"{name} ok"})


def crashing_tool(args):
    raise RuntimeError("something broke inside the tool")


FAKE_TOOLS = {
    "get_customer": ok_tool("get_customer"),
    "predict_churn": ok_tool("predict_churn"),
    "search_policies": ok_tool("search_policies"),
    # Neo4j stopped: the real graph tool returns this error result instead of raising
    "graph_down": FakeTool("graph_down", lambda a: {"status": "error", "data": None,
                                                   "message": "Graph database is not available"}),
    "crashing_tool": FakeTool("crashing_tool", crashing_tool),
    # the REAL wrapper: its argument check rejects bad values before any database call
    "get_eligible_offers": G.TOOLS_BY_NAME["get_eligible_offers"],
}
G.TOOLS_BY_NAME = FAKE_TOOLS  # the tool node looks tools up here


def use(script):
    """Make the agent use a FakeLLM with this script; return it to inspect its calls."""
    fake = FakeLLM(script)
    G.get_llm = lambda: fake
    return fake


def call(name, args=None, n=1):
    return {"name": name, "args": args or {}, "id": f"call_{name}_{n}"}


def tool_calls(*calls):
    return AIMessage(content="", tool_calls=list(calls))


def answer(text="Final answer."):
    return AIMessage(content=text)


def is_wrap_up(messages):
    last = messages[-1]
    return isinstance(last, HumanMessage) and last.content == WRAP_UP_PROMPT


def tool_messages(messages):
    return [m for m in messages if isinstance(m, ToolMessage)]


# ---------------------------------------------------------------------------
say(f"Agent graph tests with a fake LLM - {datetime.now().isoformat(timespec='seconds')}")

# 1 ---------------------------------------------------------------------------
say("\n1. Early stop: the LLM answers without tools")
use(lambda m, n: answer("I can help with retention questions."))
r = G.run_agent("What's the weather?")
check("0 iterations, stop_reason 'answered'", r["iterations"] == 0 and r["stop_reason"] == "answered")
check("no tools used", r["tools_used"] == [])
check("final answer logged", r["logs"][-1]["action"] == "final_answer")

# 2 ---------------------------------------------------------------------------
say("\n2. One tool, then answer")
fake = use(lambda m, n: tool_calls(call("search_policies", {"query": "discounts"})) if n == 1 else answer())
r = G.run_agent("What is the discount policy?")
check("1 iteration, stop_reason 'answered'", r["iterations"] == 1 and r["stop_reason"] == "answered")
check("the tool result was sent back to the LLM",
      len(fake.calls) == 2 and any(m.name == "search_policies" for m in tool_messages(fake.calls[1])))
entry = r["logs"][0]
check("iteration log has number, reasoning, action, tool input, tool output",
      {"iteration", "reasoning", "action", "tool_input", "tool_output"} <= set(entry)
      and entry["iteration"] == 1 and entry["action"] == "search_policies"
      and entry["tool_input"] == {"query": "discounts"} and entry["tool_output"]["status"] == "ok")

# 3 ---------------------------------------------------------------------------
say("\n3. Several tool calls in one round = one iteration")
use(lambda m, n: tool_calls(call("search_policies", {"query": "a"}, 1), call("search_policies", {"query": "b"}, 2),
                            call("get_customer", {"customer_id": "1"}, 3)) if n == 1 else answer())
r = G.run_agent("Look up three things")
check("3 tool calls, 1 iteration", len(r["tools_used"]) == 3 and r["iterations"] == 1)
check("all 3 logged with iteration 1", [e["iteration"] for e in r["logs"][:3]] == [1, 1, 1])

# 4 ---------------------------------------------------------------------------
say(f"\n4. Iteration cap: the LLM keeps asking for tools")
fake = use(lambda m, n: answer("Found / unresolved / next steps.") if is_wrap_up(m)
           else tool_calls(call("get_customer", {"customer_id": str(n)}, n)))
r = G.run_agent("A request that never finishes")
check(f"stops at exactly {MAX_ITERATIONS} iterations", r["iterations"] == MAX_ITERATIONS)
check("stop_reason 'iteration_limit'", r["stop_reason"] == "iteration_limit")
check(f"{MAX_ITERATIONS} tool calls ran, no more", len(r["tools_used"]) == MAX_ITERATIONS)
check("wrap-up node asked the LLM with the wrap-up prompt", is_wrap_up(fake.calls[-1]))
check("answer is the wrap-up text", r["answer"] == "Found / unresolved / next steps.")
check("wrap-up logged", r["logs"][-1]["action"] == "wrap_up")

say("\n5. Wrap-up fallback: the LLM still asks for a tool at the wrap-up")
use(lambda m, n: tool_calls(call("get_customer", {}, n)))
r = G.run_agent("A request that never finishes")
check("still stops at the cap", r["iterations"] == MAX_ITERATIONS and r["stop_reason"] == "iteration_limit")
check("answer is built from the tool results instead",
      r["answer"].startswith("I reached the limit of tool calls") and "get_customer" in r["answer"])

# 6 ---------------------------------------------------------------------------
say("\n6. Tool problems never crash the agent")


def after_one_call(first):
    return lambda m, n: tool_calls(first) if n == 1 else answer("Reported the problem.")


cases = [
    ("unknown tool name", call("delete_database"), "Unknown tool"),
    ("invalid input (risk_level='very_high', real wrapper)",
     call("get_eligible_offers", {"customer_id": "9305-CDSKC", "risk_level": "very_high"}), "Invalid input"),
    ("tool raises an exception", call("crashing_tool"), "Invalid input"),
    ("tool returns an error (Neo4j stopped)", call("graph_down"), "not available"),
]
for label, first, expected_text in cases:
    fake = use(after_one_call(first))
    try:
        r = G.run_agent("test")
        out = r["logs"][0]["tool_output"]
        check(f"{label}: error result, run continues to an answer",
              out["status"] == "error" and expected_text in out["message"]
              and r["stop_reason"] == "answered" and r["answer"] == "Reported the problem.")
        check(f"{label}: the error was shown to the LLM",
              expected_text in tool_messages(fake.calls[1])[0].content)
    except Exception as exc:
        check(f"{label}: no crash (raised {exc!r})", False)

# 7 ---------------------------------------------------------------------------
say("\n7. The LLM itself fails")


def broken(messages, n):
    raise ConnectionError("quota exceeded")


use(broken)
try:
    r = G.run_agent("Customer 9305-CDSKC wants to cancel")
    check("no crash, stop_reason 'llm_error'", r["stop_reason"] == "llm_error")
    check("clear message to the user", "not available" in r["answer"] and "quota exceeded" in r["answer"])
except Exception as exc:
    check(f"no crash (raised {exc!r})", False)

# 8 ---------------------------------------------------------------------------
say("\n8. Conversation history (CLI memory)")
use(lambda m, n: answer("Please give the missing fields."))
first = G.run_agent("Predict churn, tenure 8")
fake = use(lambda m, n: tool_calls(call("predict_churn", {"tenure": 8})) if n == 1 else answer("High risk."))
second = G.run_agent("Female, fiber, ...", history=first["messages"])
sent = fake.calls[0]
check("the first request is still in the conversation",
      any(isinstance(m, HumanMessage) and m.content == "Predict churn, tenure 8" for m in sent))
check("the iteration count starts again at 0 for the new request", second["iterations"] == 1)

# 9 ---------------------------------------------------------------------------
say("\n9. JSONL log file")
use(lambda m, n: tool_calls(call("search_policies", {"query": "x"})) if n == 1 else answer("Done."))
with tempfile.TemporaryDirectory() as tmp:
    log = Path(tmp) / "run.jsonl"
    r = G.run_agent("log me", log_file=log, session="s1", turn=1)
    entries = read_log(log)
    check("one line per log entry (tool call + final answer)", len(entries) == len(r["logs"]) == 2)
    check("each line is valid JSON with time, request, iteration, action",
          all({"time", "request", "iteration", "action"} <= set(e) for e in entries))
    check("tool line has tool_input and tool_output",
          entries[0]["tool_input"] == {"query": "x"} and entries[0]["tool_output"]["status"] == "ok")
    check("final line has the answer and stop_reason",
          entries[-1]["output"] == "Done." and entries[-1]["stop_reason"] == "answered")
    check("session and turn recorded", entries[0]["session"] == "s1" and entries[0]["turn"] == 1)

# ---------------------------------------------------------------------------
say(f"\nResult: {passed} passed, {failed} failed")
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
LOG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"(saved to {LOG_FILE})")
sys.exit(1 if failed else 0)