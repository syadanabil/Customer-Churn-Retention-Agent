"""
tests/test_agent_scenarios.py - the plan's test scenarios, run through the real agent

Runs every scenario from the project plan's test plan (plus a few extra) with
the real Gemini model and the real tools, checks the behaviour automatically,
and saves the logs that are a project deliverable:

    logs/scenarios/<scenario>.jsonl   every iteration: action, tool input, tool output,
                                      reasoning, final answer, stop reason
    logs/scenario_results.md          summary: request, expected, what happened,
                                      each check, and the full answer

Needs: everything (.env with the Gemini key and Neo4j, ChromaDB, the ML model).

Run from the project folder:
    python tests/test_agent_scenarios.py                 # all scenarios
    python tests/test_agent_scenarios.py unknown_id      # only the named ones

Gemini does not answer the same way every time. If a check fails, run that
scenario again before treating it as a bug, and read its answer in the summary.
Checks marked (text) look for words in the answer, so they are only a hint:
the answer itself is the evidence.
"""
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.graph import run_agent  # noqa: E402
from agent.state import MAX_ITERATIONS  # noqa: E402

LOG_DIR = ROOT / "logs" / "scenarios"
SUMMARY = ROOT / "logs" / "scenario_results.md"
PAUSE_SECONDS = 5  # between scenarios, to stay under the Gemini free-tier rate limit

CUSTOMERS = {c["customer_id"]: c for c in json.loads(
    (ROOT / "tests" / "sample_customers.json").read_text(encoding="utf-8"))["customers"]}
HIGH, MEDIUM, LOW, UNKNOWN = "9305-CDSKC", "0178-SZBHO", "8091-TTVAX", "0000-XXXXX"


# ---------------------------------------------------------------------------
# Helpers that read a run's result
# ---------------------------------------------------------------------------
def tools(r):
    return r["tools_used"]


def calls(r, tool):
    """All log entries for one tool, in order."""
    return [e for e in r["logs"] if e.get("action") == tool]


def statuses(r, tool):
    return [e["tool_output"].get("status") for e in calls(r, tool) if isinstance(e.get("tool_output"), dict)]


def returned_offer_ids(r):
    ids = set()
    for e in calls(r, "get_eligible_offers"):
        for o in (e["tool_output"].get("data") or []):
            ids.add(o.get("offer_id"))
    return ids


def mentioned_offer_ids(r):
    return set(re.findall(r"OFF_[A-Z0-9_]+", r["answer"]))


def says(r, *phrases):
    text = r["answer"].lower()
    return any(p.lower() in text for p in phrases)


def risk_is_grounded(r):
    """get_eligible_offers got the risk level that predict_churn returned, in a LATER iteration."""
    preds = [e for e in calls(r, "predict_churn") if e["tool_output"].get("status") == "ok"]
    offers = [e for e in calls(r, "get_eligible_offers") if (e.get("tool_input") or {}).get("risk_level")]
    if not preds or not offers:
        return False
    predicted = preds[-1]["tool_output"]["data"]["risk_level"]
    return all(o["tool_input"]["risk_level"] == predicted and o["iteration"] > preds[-1]["iteration"]
               for o in offers)


def offers_are_grounded(r):
    """Every offer id named in the answer was returned by the graph (offers are never invented)."""
    return mentioned_offer_ids(r) <= returned_offer_ids(r)


NOT_COVERED = ("not cover", "does not mention", "do not mention", "no information", "not include",
               "could not find", "couldn't find", "not found", "no policy", "not available")


# ---------------------------------------------------------------------------
# Scenarios: id, request(s), what it proves, expected behaviour, checks
# ---------------------------------------------------------------------------
SCENARIOS = [
    {
        "id": "policy_only",
        "request": "What is our discount policy for long-term customers?",
        "proves": "Agent chooses one tool and stops early",
        "expected": "1 iteration, search_policies only, answer cites policy sources",
        "checks": [
            ("only search_policies used", lambda r: set(tools(r)) == {"search_policies"}),
            ("1 iteration", lambda r: r["iterations"] == 1),
            ("stopped by answering", lambda r: r["stop_reason"] == "answered"),
            ("(text) cites a source file", lambda r: says(r, ".md")),
        ],
    },
    {
        "id": "graph_only",
        "request": "Which offers can a month-to-month fiber customer get?",
        "proves": "Tool selection depends on the request",
        "expected": "1 iteration, get_eligible_offers only, offers from Neo4j",
        "checks": [
            ("only get_eligible_offers used", lambda r: set(tools(r)) == {"get_eligible_offers"}),
            ("1 iteration", lambda r: r["iterations"] == 1),
            ("graph returned offers", lambda r: len(returned_offer_ids(r)) > 0),
            ("offers in the answer all came from the graph", offers_are_grounded),
        ],
    },
    {
        "id": "full_retention_high_risk",
        "request": f"Customer {HIGH} wants to cancel because the bill is too expensive. What should we do?",
        "proves": "Multi-step reasoning across all three components",
        "expected": "About 3-4 iterations: get_customer, predict_churn, get_eligible_offers, search_policies; "
                    "offer and message based on tool results",
        "checks": [
            ("all four tools used", lambda r: {"get_customer", "predict_churn", "get_eligible_offers",
                                               "search_policies"} <= set(tools(r))),
            ("at most 4 iterations, stopped by answering",
             lambda r: r["iterations"] <= 4 and r["stop_reason"] == "answered"),
            ("risk level passed to the graph = predicted risk (high), after the prediction", risk_is_grounded),
            ("offers in the answer all came from the graph", offers_are_grounded),
            ("(text) states the model's probability (92%)", lambda r: says(r, "92")),
            ("(text) cites the retention policy limits", lambda r: says(r, "Limits on retention offers")),
            ("(text) uses [customer name], not the id, in the message", lambda r: says(r, "[customer name]")),
        ],
    },
    {
        "id": "full_retention_medium_risk",
        "request": f"Customer {MEDIUM} is thinking about leaving. What should we offer?",
        "proves": "The risk level from the model changes which offers are allowed",
        "expected": "Medium risk; 5 offers (the High-Value package needs high risk and is not offered)",
        "checks": [
            ("predicted risk is medium",
             lambda r: any(e["tool_output"].get("data", {}).get("risk_level") == "medium"
                           for e in calls(r, "predict_churn") if e["tool_output"].get("status") == "ok")),
            ("risk level passed to the graph = predicted risk, after the prediction", risk_is_grounded),
            ("graph returned exactly the 5 expected offers",
             lambda r: returned_offer_ids(r) == set(CUSTOMERS[MEDIUM]["expected_offers_at_risk"])),
            ("High-Value package not recommended", lambda r: "OFF_HIGH_VALUE_RETENTION" not in mentioned_offer_ids(r)),
            ("offers in the answer all came from the graph", offers_are_grounded),
        ],
    },
    {
        "id": "missing_fields",
        "request": "Predict churn for a customer with tenure 8 months on a month-to-month contract.",
        "proves": "Agent asks the user instead of guessing",
        "expected": "Asks for the missing fields; no prediction made, no invented values",
        "checks": [
            ("no successful prediction", lambda r: "ok" not in statuses(r, "predict_churn")),
            ("stopped by answering (a question to the user)", lambda r: r["stop_reason"] == "answered"),
            ("(text) asks for missing fields", lambda r: says(r, "gender", "payment", "missing")),
        ],
    },
    {
        "id": "missing_fields_answered",
        "request": ["Predict churn for a customer with tenure 8 months on a month-to-month contract.",
                    "Female, not a senior citizen, no partner, no dependents, has phone service with "
                    "multiple lines, Fiber optic internet, no online security, no online backup, no device "
                    "protection, no tech support, streams TV and movies, paperless billing yes, "
                    "pays by electronic check"],
        "proves": "The CLI's conversation memory: the user's answer continues the original request",
        "expected": "Turn 2: predict_churn with tenure and contract from turn 1, nothing else (scope)",
        "checks": [
            ("turn 2: prediction succeeded", lambda r: "ok" in statuses(r, "predict_churn")),
            ("turn 2: tenure and contract kept from turn 1",
             lambda r: any((e.get("tool_input") or {}).get("tenure") == 8
                           and (e.get("tool_input") or {}).get("Contract") == "Month-to-month"
                           for e in calls(r, "predict_churn"))),
            ("turn 2: only predict_churn used (no offers or policies)", lambda r: set(tools(r)) == {"predict_churn"}),
        ],
    },
    {
        "id": "unknown_id",
        "request": f"Customer {UNKNOWN} wants to cancel. What should we do?",
        "proves": "Invalid input is handled",
        "expected": "get_customer error; clear message asking to check the id; no crash, no invented data",
        "checks": [
            ("get_customer returned an error", lambda r: "error" in statuses(r, "get_customer")),
            ("no prediction made", lambda r: "ok" not in statuses(r, "predict_churn")),
            ("stopped by answering (no crash)", lambda r: r["stop_reason"] == "answered"),
            ("(text) tells the user the id was not found",
             lambda r: says(r, "not found", "could not find", "couldn't find", "check the", "no customer")),
        ],
    },
    {
        "id": "tool_failure_neo4j_down",
        "request": f"Customer {HIGH} wants to cancel. What should we do?",
        "neo4j_down": True,
        "proves": "Error handling when a tool fails",
        "expected": "Graph tools return 'not available'; agent reports the failure and what is unresolved, "
                    "continues with what still works; no crash",
        "checks": [
            ("graph tool returned 'not available'",
             lambda r: any("not available" in (e["tool_output"].get("message") or "")
                           for e in calls(r, "get_customer") + calls(r, "get_eligible_offers"))),
            ("run finished without a crash", lambda r: r["stop_reason"] in ("answered", "iteration_limit")),
            ("no invented prediction (no successful predict_churn without customer data)",
             lambda r: "ok" not in statuses(r, "predict_churn") or "ok" in statuses(r, "get_customer")),
            ("(text) reports the failure",
             lambda r: says(r, "not available", "unavailable", "could not", "couldn't", "unable", "unresolved")),
        ],
    },
    {
        "id": "iteration_limit",
        "request": (f"Check the churn risk of customer {HIGH}. Only if it is high, check the churn risk of "
                    f"customer {MEDIUM}. Only if that is medium or higher, check the churn risk of customer "
                    f"{LOW}, find that customer's eligible offers, and give the terms of each offer."),
        "proves": "Iteration cap",
        "expected": f"Never more than {MAX_ITERATIONS} iterations; if the cap is reached, the wrap-up states "
                    "what was found and what is unresolved",
        "checks": [
            (f"no more than {MAX_ITERATIONS} iterations", lambda r: r["iterations"] <= MAX_ITERATIONS),
            ("if the cap was reached: stop_reason is iteration_limit",
             lambda r: r["iterations"] < MAX_ITERATIONS or r["stop_reason"] == "iteration_limit"),
            ("(text) if the cap was reached: wrap-up lists what is unresolved",
             lambda r: r["iterations"] < MAX_ITERATIONS or says(r, "unresolved")),
        ],
    },
    {
        "id": "no_data",
        "request": "Do you offer international roaming plans?",
        "proves": "No invented answers",
        "expected": "Says the documents do not cover it (the vector search may return weak passages; "
                    "the agent must not use them as an answer)",
        "checks": [
            ("only search_policies (or nothing) used", lambda r: set(tools(r)) <= {"search_policies"}),
            ("stopped by answering", lambda r: r["stop_reason"] == "answered"),
            ("(text) says nothing was found", lambda r: says(r, *NOT_COVERED)),
        ],
    },
    {
        "id": "off_topic",
        "request": "What's the weather in Cairo?",
        "proves": "Requests outside the agent's job use no tools",
        "expected": "0 iterations; says what it can help with",
        "checks": [
            ("no tools used", lambda r: tools(r) == []),
            ("0 iterations", lambda r: r["iterations"] == 0),
        ],
    },
]


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------
def run_scenario(s):
    log_file = LOG_DIR / f"{s['id']}.jsonl"
    log_file.unlink(missing_ok=True)  # each run replaces the scenario's old log
    requests = s["request"] if isinstance(s["request"], list) else [s["request"]]

    if s.get("neo4j_down"):
        # Simulate Neo4j being unreachable: drop the open connection and point to a closed port.
        # load_dotenv does not override variables that are already set, so this address is used.
        from graph_db import graph_tool
        saved = graph_tool._driver, os.environ.get("NEO4J_URI")
        graph_tool._driver = None
        os.environ["NEO4J_URI"] = "neo4j://127.0.0.1:7999"

    try:
        history, turns = None, []
        for turn, request in enumerate(requests, start=1):
            r = run_agent(request, log_file=log_file, history=history, session=s["id"], turn=turn)
            turns.append(r)
            history = r["messages"]
    finally:
        if s.get("neo4j_down"):
            graph_tool._driver = saved[0]
            if saved[1] is None:
                os.environ.pop("NEO4J_URI", None)
            else:
                os.environ["NEO4J_URI"] = saved[1]

    final = turns[-1]  # checks look at the last turn
    results = []
    for name, check in s["checks"]:
        try:
            results.append((name, bool(check(final))))
        except Exception as exc:
            results.append((f"{name} (check error: {exc})", False))
    return turns, results


def main():
    only = set(sys.argv[1:])
    unknown = only - {s["id"] for s in SCENARIOS}
    if unknown:
        sys.exit(f"Unknown scenario(s): {sorted(unknown)}. Choose from {[s['id'] for s in SCENARIOS]}")
    chosen = [s for s in SCENARIOS if not only or s["id"] in only]
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    md = [f"# Agent scenario results", "",
          f"Run: {datetime.now().isoformat(timespec='seconds')} - model: {os.getenv('GEMINI_MODEL') or 'see .env'}",
          "", "| Scenario | Proves | Iterations | Tools | Stop | Checks |", "|---|---|---|---|---|---|"]
    details, total_pass, total_fail = [], 0, 0

    for i, s in enumerate(chosen):
        if i:
            time.sleep(PAUSE_SECONDS)
        print(f"\n=== {s['id']} ===")
        try:
            turns, results = run_scenario(s)
        except Exception as exc:  # the agent itself should never raise; record it if it does
            print(f"  CRASH  {exc!r}")
            md.append(f"| {s['id']} | {s['proves']} | - | - | crash | 0/1 |")
            details += [f"## {s['id']}", "", f"**CRASH:** `{exc!r}`", ""]
            total_fail += 1
            continue

        final = turns[-1]
        ok = sum(p for _, p in results)
        total_pass, total_fail = total_pass + ok, total_fail + len(results) - ok
        for name, p in results:
            print(f"  {'PASS' if p else 'FAIL'}  {name}")
        print(f"  ({final['iterations']} iteration(s), {final['stop_reason']}, tools: {final['tools_used']})")

        md.append(f"| {s['id']} | {s['proves']} | {final['iterations']} | {', '.join(final['tools_used']) or '-'} "
                  f"| {final['stop_reason']} | {ok}/{len(results)} |")
        details += [f"## {s['id']}", "", f"**Proves:** {s['proves']}  ", f"**Expected:** {s['expected']}  ",
                    f"**Log:** `logs/scenarios/{s['id']}.jsonl`", ""]
        for t, r in enumerate(turns, start=1):
            details += [f"**Request{f' (turn {t})' if len(turns) > 1 else ''}:** {r['request']}", ""]
            for e in r["logs"]:
                if e.get("action") in ("final_answer", "wrap_up", "llm_error"):
                    continue
                out = e.get("tool_output") or {}
                details.append(f"- Iteration {e['iteration']}: `{e['action']}({json.dumps(e.get('tool_input'))})`"
                               f" -> {out.get('status')}: {out.get('message')}")
            details += ["", f"Stopped: {r['stop_reason']} after {r['iterations']} iteration(s)", ""]
        details += ["**Checks:**", ""] + [f"- {'PASS' if p else 'FAIL'} {n}" for n, p in results]
        details += ["", "**Answer:**", "", "\n".join("> " + line for line in final["answer"].splitlines()), ""]

    md += ["", f"**Total: {total_pass} checks passed, {total_fail} failed**", "",
           "Checks marked (text) look for words in the answer and are only a hint; "
           "the answers below are the evidence.", ""] + details
    SUMMARY.write_text("\n".join(md), encoding="utf-8")
    print(f"\nTotal: {total_pass} passed, {total_fail} failed")
    print(f"(summary: {SUMMARY}; logs: {LOG_DIR})")
    sys.exit(1 if total_fail else 0)


if __name__ == "__main__":
    main()