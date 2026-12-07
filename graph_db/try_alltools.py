"""
try_all_tools.py - chain the three tools by hand, like the agent will

For one customer:
  1. graph:      get_customer(id)                -> the customer's fields
  2. ML model:   predict_churn(fields)           -> probability and risk_level
  3. graph:      get_eligible_offers(id, risk)   -> offers allowed at that risk
  4. vector DB:  search_policies(offer_id=...)   -> the offer's terms

Run from the project folder:
    python graph_db/try_all_tools.py                 # two example customers
    python graph_db/try_all_tools.py 7590-VHVEG      # any customer id
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Folders where the three tools live (ML/src is Member 1's layout)
for folder in ["graph_db", "Vector_Db", "ML/src", "ML"]:
    sys.path.insert(0, str(ROOT / folder))

from graph_tool import get_customer, get_eligible_offers  # noqa: E402

try:
    from ml_tool import predict_churn  # noqa: E402
except Exception as exc:
    raise SystemExit(f"Could not load Member 1's ml_tool.py (looked in ML/src and ML): {exc}")

try:
    from vector_tool import search_policies  # noqa: E402
except Exception as exc:
    search_policies = None
    print(f"(Vector DB tool not loaded, step 4 will be skipped: {exc})")


def run(customer_id):
    print("=" * 70)
    print(f"Customer {customer_id}")

    # 1. Graph: who is this customer?
    customer = get_customer(customer_id)
    print(f"\n1. get_customer        [{customer['status']}] {customer['message']}")
    if customer["status"] != "ok":
        return
    features = customer["data"]["features"]

    # 2. ML model: how risky?
    prediction = predict_churn(features)
    print(f"2. predict_churn       [{prediction['status']}] {prediction['message']}")
    if prediction["status"] != "ok":
        return
    risk = prediction["data"]["risk_level"]
    for f in prediction["data"]["top_factors"]:
        print(f"     - {f['feature']} = {f['value']} ({f['effect'].replace('_', ' ')})")

    # 3. Graph: which offers at that risk?
    offers = get_eligible_offers(customer_id, risk_level=risk)
    print(f"3. get_eligible_offers [{offers['status']}] {offers['message']}")
    for o in offers["data"] or []:
        print(f"     - {o['offer_id']:<26} via {o['matched_segment']}")
    if offers["status"] != "ok" or not offers["data"]:
        return

    # 4. Vector DB: the terms of the most targeted offer (the one needing the highest risk)
    if search_policies is None:
        return
    chosen = offers["data"][-1]["offer_id"]
    terms = search_policies("terms and eligibility", k=1, offer_id=chosen, doc_type="offer_description")
    print(f"4. search_policies     [{terms['status']}] {terms['message']}  (offer {chosen})")
    if terms["data"]:
        text = terms["data"][0]["text"]
        start = text.find("Terms:")
        print("     " + (text[start:start + 220] if start != -1 else text[:220]).replace("\n", " ") + " ...")


if __name__ == "__main__":
    ids = sys.argv[1:] or ["9305-CDSKC", "8091-TTVAX"]
    for cid in ids:
        run(cid)
    print("=" * 70)