"""
agent/logger.py - writes every agent iteration to a JSONL log file (Member 5)

JSONL = one JSON object per line. Each line is one step of one run:

    {"time": ..., "session": ..., "turn": 1, "request": "...",
     "iteration": 2, "reasoning": "...", "action": "predict_churn",
     "tool_input": {...}, "tool_output": {"status": "ok", "data": ..., "message": ...}}

The last line of every run has action "final_answer", "wrap_up" or
"llm_error", the answer in "output", and the run's "stop_reason".

Why JSONL: each line can be read on its own, a crash never corrupts earlier
lines, and the file can be appended to without reading it first.

Used by agent/graph.py (run_agent) and cli.py. Member 6's tests read the logs
back with read_log().
"""
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
DEFAULT_LOG = LOG_DIR / "agent_log.jsonl"

# Actions that end a run (they hold the answer, not a tool call)
FINAL_ACTIONS = ("final_answer", "wrap_up", "llm_error")


def write_run(result, log_file=DEFAULT_LOG, session=None, turn=None):
    """Append one run's log entries to the log file, one JSON line per entry.

    result: the dict returned by run_agent (needs "request", "logs", "stop_reason").
    session, turn: optional, used by the CLI to group the turns of one conversation.
    Logging must never stop the agent, so a write error is only printed.
    """
    path = Path(log_file)
    stamp = datetime.now().isoformat(timespec="seconds")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            for entry in result["logs"]:
                line = {"time": stamp, "session": session, "turn": turn,
                        "request": result["request"], **entry}
                if entry.get("action") in FINAL_ACTIONS:
                    line["stop_reason"] = result.get("stop_reason")
                f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
    except OSError as exc:
        print(f"(could not write the log file {path}: {exc})")
    return path


def read_log(log_file=DEFAULT_LOG):
    """Read a log file back as a list of dicts (skips damaged lines)."""
    path = Path(log_file)
    if not path.exists():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


def format_iteration(entry):
    """One short console line for a tool call, e.g.
    'Iteration 2: predict_churn(tenure=8, Contract=...) -> ok: Churn probability 92.0% (high risk).'"""
    output = entry.get("tool_output")
    status = output.get("status", "") if isinstance(output, dict) else ""
    message = output.get("message", "") if isinstance(output, dict) else ""
    args = ", ".join(f"{k}={v!r}" for k, v in (entry.get("tool_input") or {}).items()if v is not None)  # Gemini sends unused fields as None: hide them
    if len(args) > 120:
        args = args[:117] + "..."
    return f"Iteration {entry['iteration']}: {entry['action']}({args}) -> {status}: {message}"