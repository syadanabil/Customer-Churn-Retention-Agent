"""
test_tools.py - Agent step 2 check

Calls each of the four agent tools directly (no LLM), the way the tool node
will call them, and prints what Gemini will see.

Run from the project folder:
   (python agent/test_tools.py)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent.tools import TOOLS, get_customer, get_eligible_offers, predict_churn, search_policies  # noqa: E402


def show(title, result):
    print(f"\n{title}\n  [{result['status']}] {result['message']}")
    return result


print("Tools Gemini will see:")
for t in TOOLS:
    args = ", ".join(t.args)
    first_line = t.description.strip().splitlines()[0]
    print(f"  - {t.name}({args})\n      {first_line}")

# The agent's main flow, one tool at a time.
customer = show("1. get_customer", get_customer.invoke({"customer_id": "9305-CDSKC"}))

if customer["status"] == "ok":
    prediction = show("2. predict_churn", predict_churn.invoke(customer["data"]["features"]))

    if prediction["status"] == "ok":
        risk = prediction["data"]["risk_level"]
        offers = show("3. get_eligible_offers",
                      get_eligible_offers.invoke({"customer_id": "9305-CDSKC", "risk_level": risk}))
        for o in offers["data"] or []:
            print(f"     - {o['offer_id']}")

show("4. search_policies", search_policies.invoke(
    {"query": "What is our discount policy for long-term customers?"}))

# Missing fields: predict_churn must say which ones, so the agent can ask the user.
show("5. predict_churn with missing fields", predict_churn.invoke({"tenure": 5, "Contract": "Month-to-month"}))

# A plan question, no customer needed.
show("6. get_eligible_offers for a plan",
     get_eligible_offers.invoke({"contract": "Month-to-month", "internet_service": "Fiber optic"}))