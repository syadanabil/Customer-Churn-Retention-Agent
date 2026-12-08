"""
agent/graph.py - the LangGraph agent

    START -> llm --(tool calls)--> tools --(iterations < 5)--> llm ...
              |                      |
              |                      +--(iterations = 5)--> wrap_up -> END
              +--(no tool calls: final answer)--> END

- llm:      Gemini reads the conversation and either asks for tools or answers.
- tools:    runs every tool Gemini asked for, adds the results to the
            conversation, counts one iteration and logs it.
- wrap_up:  after 5 iterations, Gemini writes a final answer without tools,
            stating what was found and what is unresolved.

Usage:
    from agent.graph import run_agent
    result = run_agent("What is our discount policy for long-term customers?")
    print(result["answer"])

Or from the project folder:
    python agent/graph.py "Customer 9305-CDSKC wants to cancel. What should we do?"
"""

import json
import os
import sys
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from agent.logger import DEFAULT_LOG, format_iteration, write_run  # noqa: E402
from agent.prompts import SYSTEM_PROMPT, WRAP_UP_PROMPT  # noqa: E402
from agent.state import MAX_ITERATIONS, AgentState  # noqa: E402
from agent.tools import TOOLS  # noqa: E402

TOOLS_BY_NAME = {t.name: t for t in TOOLS}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def text_of(message):
    """Gemini sometimes returns a list of content blocks instead of a string."""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return str(content)


@lru_cache(maxsize=1)
def get_llm():
    """Gemini with the four tools attached (created once)."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    load_dotenv(ROOT / ".env")
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError(f"GOOGLE_API_KEY is missing in {ROOT / '.env'}")
    llm = ChatGoogleGenerativeAI(model=os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite",
                                 google_api_key=api_key)
    return llm.bind_tools(TOOLS)


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------
def llm_node(state: AgentState):
    """Gemini decides: call tools, or give the final answer."""
    try:
        response = get_llm().invoke([SystemMessage(SYSTEM_PROMPT)] + state["messages"])
    except Exception as exc:
        # The LLM itself failed (no key, quota, network): end with a clear message.
        message = AIMessage(f"Sorry, the language model is not available right now: {exc}")
        return {"messages": [message], "stop_reason": "llm_error",
                "logs": [{"iteration": state["iterations"], "action": "llm_error", "output": str(exc)}]}

    if response.tool_calls:
        return {"messages": [response]}

    answer = text_of(response)
    return {"messages": [response], "stop_reason": "answered",
            "logs": [{"iteration": state["iterations"], "action": "final_answer", "output": answer}]}


def tool_node(state: AgentState):
    """Run every tool Gemini asked for in its last message. One call = one iteration."""
    last = state["messages"][-1]
    iteration = state["iterations"] + 1
    reasoning = text_of(last).strip()  # any text Gemini wrote alongside its tool calls

    messages, results, logs = [], [], []
    for call in last.tool_calls:
        tool = TOOLS_BY_NAME.get(call["name"])
        if tool is None:
            output = {"status": "error", "data": None, "message": f"Unknown tool '{call['name']}'."}
        else:
            try:
                output = tool.invoke(call["args"])
            except Exception as exc:  # e.g. an argument with a wrong type or value
                output = {"status": "error", "data": None,
                          "message": f"Invalid input for {call['name']}: {exc}"}

        messages.append(ToolMessage(content=json.dumps(output, default=str),
                                    tool_call_id=call["id"], name=call["name"]))
        results.append({"iteration": iteration, "tool": call["name"],
                        "input": call["args"], "output": output})
        logs.append({"iteration": iteration, "reasoning": reasoning, "action": call["name"],
                     "tool_input": call["args"], "tool_output": output})

    return {"messages": messages, "tool_results": results, "logs": logs, "iterations": iteration}


def wrap_up_node(state: AgentState):
    """After the last allowed iteration: final answer from what was found, no more tools."""
    try:
        response = get_llm().invoke([SystemMessage(SYSTEM_PROMPT)] + state["messages"]
                                    + [HumanMessage(WRAP_UP_PROMPT)])
        answer = text_of(response).strip()
    except Exception as exc:
        answer = ""
        print(f"(wrap-up LLM call failed: {exc})")

    if not answer:  # Gemini tried to call a tool anyway, or failed: summarise the tool results
        lines = [f"- {r['tool']}: [{r['output'].get('status')}] {r['output'].get('message')}"
                 for r in state["tool_results"]]
        answer = ("I reached the limit of tool calls before finishing. What was found:\n"
                  + "\n".join(lines) + "\nPlease review the unresolved points above.")

    return {"messages": [AIMessage(answer)], "stop_reason": "iteration_limit",
            "logs": [{"iteration": state["iterations"], "action": "wrap_up", "output": answer}]}


# ---------------------------------------------------------------------------
# Conditional edges
# ---------------------------------------------------------------------------
def route_after_llm(state: AgentState):
    """Tool calls -> run them. Otherwise the run is finished."""
    last = state["messages"][-1]
    return "tools" if getattr(last, "tool_calls", None) else END


def route_after_tools(state: AgentState):
    """Back to Gemini, unless the iteration limit is reached."""
    return "wrap_up" if state["iterations"] >= MAX_ITERATIONS else "llm"


# ---------------------------------------------------------------------------
# The graph
# ---------------------------------------------------------------------------
def build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("llm", llm_node)
    graph.add_node("tools", tool_node)
    graph.add_node("wrap_up", wrap_up_node)

    graph.add_edge(START, "llm")
    graph.add_conditional_edges("llm", route_after_llm, {"tools": "tools", END: END})
    graph.add_conditional_edges("tools", route_after_tools, {"llm": "llm", "wrap_up": "wrap_up"})
    graph.add_edge("wrap_up", END)
    return graph.compile()


agent = build_graph()


def run_agent(request, log_file=None, history=None, session=None, turn=None):
    """Run the agent on one request. Optionally append the run to a JSONL log file.

    history: the "messages" of the previous result, to continue a conversation
    (the CLI uses this so the user can answer the agent's questions, e.g. give
    missing customer fields). The 5-iteration limit counts per request.
    """
    initial = {"messages": list(history or []) + [HumanMessage(request)], "tool_results": [],
               "iterations": 0, "logs": [], "stop_reason": None}
    final = agent.invoke(initial)
    result = {
        "request": request,
        "answer": text_of(final["messages"][-1]).strip(),
        "iterations": final["iterations"],
        "stop_reason": final["stop_reason"],
        "tools_used": [r["tool"] for r in final["tool_results"]],
        "logs": final["logs"],
        "messages": final["messages"],
    }
    if log_file:
        write_run(result, log_file, session=session, turn=turn)
    return result


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "What is our discount policy for long-term customers?"
    print(f"Request: {question}\n")
    out = run_agent(question, log_file=ROOT / "logs" / "agent_log.jsonl")
    for entry in out["logs"]:
        if entry["action"] in ("final_answer", "wrap_up", "llm_error"):
            continue
        status = entry["tool_output"].get("status") if isinstance(entry.get("tool_output"), dict) else ""
        print(f"Iteration {entry['iteration']}: {entry['action']}({entry['tool_input']}) -> {status}")
    print(f"\nStopped: {out['stop_reason']} after {out['iterations']} iteration(s)")
    print(f"\nAnswer:\n{out['answer']}")
    print(f"\n(Log appended to {ROOT / 'logs' / 'agent_log.jsonl'})")