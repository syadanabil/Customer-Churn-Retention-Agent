"""
test_llm.py - Agent step 1 check

Checks that Python can reach Gemini with the key in .env, and that Gemini can
ask for a tool (the core skill of an agent).

Run from the project folder:
    python agent/test_llm.py
"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

api_key = os.getenv("GOOGLE_API_KEY")
model_name = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
if not api_key:
    raise SystemExit(f"GOOGLE_API_KEY is missing in {ROOT / '.env'}")


def text_of(message):
    """Gemini sometimes returns a list of blocks instead of a plain string."""
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)


llm = ChatGoogleGenerativeAI(model=model_name, google_api_key=api_key)
print(f"Model: {model_name}")

# Test 1: a plain answer
print("\nTest 1: plain answer")
reply = llm.invoke("Reply with exactly this sentence: Gemini is connected.")
print("  Gemini says:", text_of(reply).strip())


# Test 2: asking for a tool.
# A tiny tool that reads offers.json. Gemini only sees its name, description.
# and arguments, and decides by itself whether to call it.
@tool
def get_offer_name(offer_id: str) -> str:
    """Return the official name of a Horizon Telecom retention offer, given its offer_id."""
    offers = json.loads((ROOT / "offers.json").read_text(encoding="utf-8"))["offers"]
    for offer in offers:
        if offer["offer_id"] == offer_id:
            return offer["name"]
    return f"Unknown offer_id {offer_id}"

#print.
print("\nTest 2: asking for a tool")
llm_with_tools = llm.bind_tools([get_offer_name])
reply = llm_with_tools.invoke("What is the official name of offer OFF_LOYALTY_15?")
if reply.tool_calls:
    for call in reply.tool_calls:
        print(f"  Gemini asked for tool: {call['name']}({call['args']})")
        print(f"  The tool returns: {get_offer_name.invoke(call['args'])}")
    print("\nBoth checks passed: Gemini answers and can request tools.")
else:
    print("  Gemini answered without a tool:", text_of(reply).strip())
    print("  Tool calling did not happen. Try another GEMINI_MODEL in .env.")