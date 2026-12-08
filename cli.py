"""
cli.py - command-line chat with the retention agent (Member 5)

Run from the project folder:
    python cli.py                         # chat
    python cli.py "What is our discount policy for long-term customers?"   # one question, then exit

In the chat, the conversation is remembered between turns, so when the agent
asks for missing information (for example the customer fields predict_churn
needs) you can simply answer and it continues from there.

Commands:  /new  start a new conversation   /help  show help   /quit  exit

Every turn is appended to logs/agent_log.jsonl (see agent/logger.py), grouped
by a session id and a turn number.
"""
import os
import sys
import uuid

# Hide the download and symlink warnings from the embedding model (they are harmless).
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

from agent.logger import DEFAULT_LOG, FINAL_ACTIONS, format_iteration  # noqa: E402

HELP = """Ask about a customer, an offer or a policy, for example:
  Customer 9305-CDSKC wants to cancel. What should we do?
  What is our discount policy for long-term customers?
  Which offers can a month-to-month fiber customer get?
Commands: /new (new conversation), /help, /quit"""


def show_result(result):
    """Print the tool calls of one turn, why it stopped, and the answer."""
    for entry in result["logs"]:
        if entry["action"] not in FINAL_ACTIONS:
            print("  " + format_iteration(entry))
    print(f"  (stopped: {result['stop_reason']} after {result['iterations']} iteration(s))\n")
    print(f"Agent:\n{result['answer']}\n")


def ask(request, history, session, turn):
    """Run one turn. Returns the result, or None if something failed (the chat goes on)."""
    from agent.graph import run_agent  # imported here so /help and /quit work instantly
    try:
        return run_agent(request, log_file=DEFAULT_LOG, history=history,
                         session=session, turn=turn)
    except Exception as exc:  # the agent handles tool and LLM errors; this is a last safety net
        print(f"Agent: Sorry, something went wrong: {exc}\n")
        return None


def chat():
    session, turn, history = uuid.uuid4().hex[:8], 0, []
    print("Horizon Telecom retention agent. Type /help for examples, /quit to exit.\n")
    while True:
        try:
            request = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye.")
            return

        if not request:
            continue
        command = request.lower()
        if command in ("/quit", "/exit", "quit", "exit"):
            print("Bye.")
            return
        if command == "/help":
            print(HELP + "\n")
            continue
        if command == "/new":
            session, turn, history = uuid.uuid4().hex[:8], 0, []
            print("(new conversation)\n")
            continue

        turn += 1
        print("  (working...)")
        result = ask(request, history, session, turn)
        if result is None:
            continue
        show_result(result)
        history = result["messages"]


def main():
    try:  # Windows consoles may not print some characters otherwise
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    if len(sys.argv) > 1:  # one question from the command line
        request = " ".join(sys.argv[1:])
        print(f"You: {request}")
        result = ask(request, history=None, session=uuid.uuid4().hex[:8], turn=1)
        if result:
            show_result(result)
        print(f"(Log appended to {DEFAULT_LOG})")
    else:
        chat()


if __name__ == "__main__":
    main()