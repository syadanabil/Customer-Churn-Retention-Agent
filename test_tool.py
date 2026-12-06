"""Customer-mode call through the LangChain tool. Run with Neo4j running,
then again with Neo4j stopped: the second run must print status=error, not crash."""
from graph_db.agent.tools import search_customer_offers

result = search_customer_offers.invoke({
    "customer_id": "7892-POOKP",
    "risk_level": "high",
})

print("\n========== TOOL RESULT ==========")
print("status :", result["status"])
print("message:", result["message"])
print("offers :", [o["offer_id"] for o in result["data"]])
assert result["status"] in ("ok", "error")
assert {"status", "data", "message"} <= set(result)
