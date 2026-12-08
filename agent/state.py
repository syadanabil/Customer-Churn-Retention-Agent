"""
agent/state.py - what the agent remembers while it works on one request

LangGraph passes this state from node to node. Each node returns only the
fields it changes, and LangGraph merges them into the state:

  - fields marked with a "reducer" (add_messages, operator.add) are APPENDED to
  - all other fields are REPLACED
"""

import operator
from typing import Annotated, Optional, TypedDict

from langgraph.graph.message import add_messages

# The plan: at most 5 iterations per request. One iteration = one round in.
# which the LLM asks for tools and the tool node runs them.
MAX_ITERATIONS = 5


class AgentState(TypedDict):
    # The conversation: the user's request, Gemini's replies and tool calls,
    # and the tool results. add_messages appends new messages to the list.
    messages: Annotated[list, add_messages]

    # Every tool call with its input and output, in order (appended).
    tool_results: Annotated[list, operator.add]

    # How many tool rounds have run so far (replaced each round).
    iterations: int

    # One entry per iteration for the log file (appended).
    logs: Annotated[list, operator.add]

    # Why the run ended: "answered" or "iteration_limit" (replaced).
    stop_reason: Optional[str]