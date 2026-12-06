"""Quick manual check of the graph tool (needs Neo4j running).
Run from the project root:  python graph_db/test_graph.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from graph_db.graph_tool import get_eligible_offers

result = get_eligible_offers("7892-POOKP", "low")

print("\n========== GRAPH TOOL RESULT ==========\n")
print("Status:", result["status"])
print("Message:", result["message"])
print("Customer:", result.get("customer_id"))
print("Risk Level:", result.get("risk_level"))

print("\nCustomer Segments:")
for segment in result.get("customer_segments", []):
    print("-", segment)

print("\nOffer Candidates:")
for offer in result["data"]:
    print("\nOffer ID:", offer["offer_id"])
    print("Name:", offer["name"])
    print("Requirements:", "; ".join(offer["requirements"]))
    print("Status:", offer["status"])
    print("Pending Checks:")
    for check in offer["pending_checks"]:
        print("-", check)
