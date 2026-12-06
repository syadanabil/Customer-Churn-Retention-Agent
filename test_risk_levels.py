from graph_db.graph_tool import get_eligible_offers

customer_id = "7892-POOKP"

for risk in ["low", "medium", "high"]:
    print(f"\n========== {risk.upper()} RISK ==========")
    result = get_eligible_offers(customer_id=customer_id, risk_level=risk)
    assert result["status"] == "ok", result["message"]

    offers = result["data"]
    offer_ids = {o["offer_id"] for o in offers}

    print("Customer Segments:", result["customer_segments"])
    print("Number of Offers:", len(offers))
    for o in offers:
        print(f"- {o['offer_id']} | {o['name']} | {o['status']}")
    print("Suggested combination:", result["suggested_combination"])

    if risk == "low":
        assert offer_ids.issubset({"OFF_FIBER_SPEED", "OFF_AUTOPAY_CREDIT"}), \
            "Low-risk customer received an unauthorized offer!"
    elif risk == "medium":
        assert "OFF_HIGH_VALUE_RETENTION" not in offer_ids, \
            "High Value Retention should not be available for medium risk!"
    else:
        assert "OFF_HIGH_VALUE_RETENTION" in offer_ids, \
            "High-risk eligible customer should receive High Value candidate!"
    print("Risk-level rules: PASSED")

print("\n========== ALL TESTS PASSED ==========")
