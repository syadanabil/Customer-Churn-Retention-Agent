"""
test_graph_tool.py - Graph DB tool tests

Run from the project folder (after load_graph.py):
    python graph_db/test_graph_tool.py

Part 1  input validation              (no database needed)
Part 2  what is stored in Neo4j       (node and relationship counts)
Part 3  the tool on known customers   (results checked by hand)
Part 4  the whole graph vs the rules  (every customer, recalculated in Python)
Part 5  Neo4j unreachable             (the tool must return an error, not crash)
"""

import json
import os
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import graph_tool as gt  # noqa: E402
from load_graph import load_customers  # noqa: E402

ROOT = HERE.parent
OFFERS = json.loads((ROOT / "offers.json").read_text(encoding="utf-8"))
OFFER_IDS = {o["offer_id"] for o in OFFERS["offers"]}
MODEL_FIELDS = ["gender", "SeniorCitizen", "Partner", "Dependents", "tenure", "PhoneService",
                "MultipleLines", "InternetService", "OnlineSecurity", "OnlineBackup",
                "DeviceProtection", "TechSupport", "StreamingTV", "StreamingMovies", "Contract",
                "PaperlessBilling", "PaymentMethod"]

passed = failed = 0


def check(name, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}  {detail}")


def ids(result):
    return sorted(o["offer_id"] for o in (result["data"] or []))


# ---------------------------------------------------------------------------
def part1_validation():
    print("\nPart 1: input validation")
    cases = [
        ("get_customer: empty id", gt.get_customer("")),
        ("get_customer: id not a string", gt.get_customer(123)),
        ("offers: nothing given", gt.get_eligible_offers()),
        ("offers: unknown risk level", gt.get_eligible_offers(customer_id="8091-TTVAX", risk_level="very high")),
        ("offers: plan without internet_service", gt.get_eligible_offers(contract="Month-to-month")),
        ("offers: unknown contract", gt.get_eligible_offers(contract="Three year", internet_service="DSL")),
        ("offers: unknown internet service", gt.get_eligible_offers(contract="One year", internet_service="5G")),
    ]
    for name, result in cases:
        check(name, result["status"] == "error", result["message"])
    missing = gt.get_eligible_offers(contract="Month-to-month")
    check("missing-field message tells the agent to ask the user", "Ask the user" in missing["message"])


# ---------------------------------------------------------------------------
def part2_counts():
    print("\nPart 2: what is stored in Neo4j")
    nodes = {r["label"]: r["n"] for r in gt._run(
        "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n")}
    rels = {r["rel"]: r["n"] for r in gt._run(
        "MATCH ()-[x]->() RETURN type(x) AS rel, count(*) AS n")}
    expected_nodes = {"Customer": 7043, "Plan": 9, "Segment": 6, "Offer": 6, "Eligibility": 6}
    for label, n in expected_nodes.items():
        check(f"{label} nodes = {n}", nodes.get(label) == n, f"got {nodes.get(label)}")
    for rel, n in {"ON_PLAN": 7043, "TARGETS": 6, "REQUIRES": 6, "AVAILABLE_FOR": 36}.items():
        check(f"{rel} relationships = {n}", rels.get(rel) == n, f"got {rels.get(rel)}")
    check("IN_SEGMENT relationships > 0", rels.get("IN_SEGMENT", 0) > 0)
    stored = {r["id"] for r in gt._run("MATCH (o:Offer) RETURN o.offer_id AS id")}
    check("offer ids match offers.json (same ids as the vector DB)", stored == OFFER_IDS,
          f"graph {sorted(stored)} vs offers.json {sorted(OFFER_IDS)}")
    churn = gt._run("MATCH (c:Customer) WHERE c.Churn IS NOT NULL RETURN count(c) AS n")[0]["n"]
    check("Churn label is not stored", churn == 0, f"{churn} customers have it")


# ---------------------------------------------------------------------------
def part3_known_customers():
    print("\nPart 3: the tool on known customers")

    c = gt.get_customer("8091-TTVAX")
    check("get_customer finds 8091-TTVAX", c["status"] == "ok", c["message"])
    if c["status"] == "ok":
        f = c["data"]["features"]
        check("features contain all 17 fields predict_churn needs",
              all(k in f for k in MODEL_FIELDS), f"missing {[k for k in MODEL_FIELDS if k not in f]}")
        check("plan is 'One year / Fiber optic'", c["data"]["plan"] == "One year / Fiber optic")
        segs = sorted(s["segment_id"] for s in c["data"]["segments"])
        check("4 segments", segs == ["SEG_FIBER", "SEG_HIGH_VALUE", "SEG_LONG_TENURE", "SEG_NO_SUPPORT"], segs)

    unknown = gt.get_customer("FAKE-123")
    check("unknown customer -> error", unknown["status"] == "error", unknown["message"])
    check("unknown customer in offers -> error",
          gt.get_eligible_offers(customer_id="FAKE-123")["status"] == "error")

    # 8091-TTVAX: the risk filter narrows the offers
    expected = {
        None: ["OFF_FIBER_SPEED", "OFF_HIGH_VALUE_RETENTION", "OFF_LOYALTY_15", "OFF_TECH_SUPPORT_FREE"],
        "high": ["OFF_FIBER_SPEED", "OFF_HIGH_VALUE_RETENTION", "OFF_LOYALTY_15", "OFF_TECH_SUPPORT_FREE"],
        "medium": ["OFF_FIBER_SPEED", "OFF_LOYALTY_15", "OFF_TECH_SUPPORT_FREE"],
        "low": ["OFF_FIBER_SPEED"],
    }
    for risk, want in expected.items():
        got = ids(gt.get_eligible_offers(customer_id="8091-TTVAX", risk_level=risk))
        check(f"8091-TTVAX at risk={risk}: {len(want)} offer(s)", got == want, f"got {got}")

    # 9305-CDSKC: 8 months tenure -> no loyalty or high-value offer
    got = ids(gt.get_eligible_offers(customer_id="9305-CDSKC", risk_level="high"))
    check("9305-CDSKC at high risk: 4 offers, no loyalty or high-value",
          got == ["OFF_AUTOPAY_CREDIT", "OFF_CONTRACT_UPGRADE", "OFF_FIBER_SPEED", "OFF_TECH_SUPPORT_FREE"],
          f"got {got}")

    # Plan mode and segment mode
    got = ids(gt.get_eligible_offers(contract="Month-to-month", internet_service="Fiber optic"))
    check("plan Month-to-month / Fiber optic: all 6 offers", got == sorted(OFFER_IDS), f"got {got}")
    got = ids(gt.get_eligible_offers(contract="Two year", internet_service="No"))
    check("plan Two year / No internet: loyalty and autopay only",
          got == ["OFF_AUTOPAY_CREDIT", "OFF_LOYALTY_15"], f"got {got}")
    got = ids(gt.get_eligible_offers(segment_id="SEG_FIBER"))
    check("segment SEG_FIBER: fiber speed offer", got == ["OFF_FIBER_SPEED"], f"got {got}")
    check("unknown segment -> error", gt.get_eligible_offers(segment_id="SEG_FAKE")["status"] == "error")

    r = gt.get_eligible_offers(customer_id="8091-TTVAX")
    check("output format {status, data, message}", set(r) == {"status", "data", "message"})
    check("each offer has offer_id, name, type, value, requirements",
          all({"offer_id", "name", "type", "value", "requirements"} <= set(o) for o in r["data"]))


# ---------------------------------------------------------------------------
def part4_all_customers():
    """Recalculate eligibility for every customer in pandas, straight from
    offers.json and the CSV, and compare with what the graph returns."""
    print("\nPart 4: the whole graph vs the rules (all customers, no risk filter)")
    df = load_customers()
    segments = {s["segment_id"]: s["rule"] for s in OFFERS["segments"]}
    expected = set()
    for offer in OFFERS["offers"]:
        e = offer["eligibility"]
        ok = df.query(segments[offer["target_segment"]])
        ok = ok[ok["Contract"].isin(e["contract"]) & ok["InternetService"].isin(e["internet_service"])]
        ok = ok[(ok["tenure"] >= e.get("min_tenure_months", 0))
                & (ok["MonthlyCharges"] >= e.get("min_monthly_charges", 0))]
        if e.get("payment_method"):
            ok = ok[ok["PaymentMethod"].isin(e["payment_method"])]
        expected |= {(cid, offer["offer_id"]) for cid in ok["customerID"]}

    # The same eligibility query the tool uses, for all customers at once
    rows = gt._run("""
        MATCH (c:Customer)-[:IN_SEGMENT]->(:Segment)<-[:TARGETS]-(o:Offer),
              (c)-[:ON_PLAN]->(:Plan)<-[:AVAILABLE_FOR]-(o),
              (o)-[:REQUIRES]->(e:Eligibility)
        WHERE c.tenure >= e.min_tenure_months
          AND c.MonthlyCharges >= e.min_monthly_charges
          AND (size(e.payment_methods) = 0 OR c.PaymentMethod IN e.payment_methods)
        RETURN c.customerID AS cid, o.offer_id AS offer""")
    graph = {(r["cid"], r["offer"]) for r in rows}

    check(f"graph and pandas agree on all customer-offer pairs ({len(expected)} expected)",
          graph == expected,
          f"only in graph: {len(graph - expected)}, only in pandas: {len(expected - graph)}")
    per_offer = pd.Series([o for _, o in graph]).value_counts()
    print("  eligible customers per offer (before the risk filter):")
    for offer_id in sorted(OFFER_IDS):
        print(f"    {offer_id:<26} {int(per_offer.get(offer_id, 0)):>5}")


# ---------------------------------------------------------------------------
def part5_offline():
    print("\nPart 5: Neo4j unreachable (takes a few seconds)")
    saved_driver, saved_uri = gt._driver, os.environ.get("NEO4J_URI")
    gt._driver = None
    os.environ["NEO4J_URI"] = "neo4j+s://does-not-exist.databases.neo4j.io"  # .env does not override this
    try:
        r1 = gt.get_customer("8091-TTVAX")
        r2 = gt.get_eligible_offers(customer_id="8091-TTVAX")
        check("get_customer returns an error, no crash", r1["status"] == "error", r1["message"])
        check("get_eligible_offers returns an error, no crash", r2["status"] == "error", r2["message"])
        check("message says the database is not available", "not available" in r1["message"])
    finally:
        gt._driver = saved_driver
        if saved_uri is None:
            os.environ.pop("NEO4J_URI", None)
        else:
            os.environ["NEO4J_URI"] = saved_uri


if __name__ == "__main__":
    part1_validation()
    try:
        part2_counts()
        part3_known_customers()
        part4_all_customers()
    except Exception as exc:
        failed += 1
        print(f"  FAIL  could not query Neo4j: {exc}")
    part5_offline()
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)