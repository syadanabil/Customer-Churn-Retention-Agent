"""
graph_tool.py - Graph DB tool (Neo4j)

Functions the agent calls (see graph_db/schema.md):

    get_customer(customer_id)
        -> the customer's stored fields (ready for predict_churn), plan and segments

    get_eligible_offers(customer_id=None, contract=None, internet_service=None,
                        segment_id=None, risk_level=None)
        -> offers and their requirements, in one of three modes:
           customer mode: customer_id            (all eligibility rules checked)
           plan mode:     contract + internet_service
           segment mode:  segment_id
           risk_level ("low"/"medium"/"high", from predict_churn) is optional:
           when given, only offers allowed at that risk are returned.

Every function returns {"status": "ok" | "error", "data": ..., "message": ...}
and never raises, so the agent can recover (for example when Neo4j is down).
"""

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"

RISK_RANK = {"low": 1, "medium": 2, "high": 3}
CONTRACTS = ["Month-to-month", "One year", "Two year"]
INTERNET_SERVICES = ["DSL", "Fiber optic", "No"]

_driver = None
_database = None


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
def _ok(data, message):
    return {"status": "ok", "data": data, "message": message}


def _error(message, data=None):
    return {"status": "error", "data": data, "message": message}


# ---------------------------------------------------------------------------
# Connection (opened once, on first use)
# ---------------------------------------------------------------------------
def _connect():
    global _driver, _database
    if _driver is not None:
        return
    from dotenv import load_dotenv
    from neo4j import GraphDatabase

    load_dotenv(ENV_FILE)
    uri, user, password = (os.getenv("NEO4J_URI"), os.getenv("NEO4J_USERNAME"),
                           os.getenv("NEO4J_PASSWORD"))
    if not (uri and user and password):
        raise RuntimeError(f"NEO4J_URI, NEO4J_USERNAME and NEO4J_PASSWORD must be set in {ENV_FILE}")
    driver = GraphDatabase.driver(uri, auth=(user, password), connection_timeout=10)
    driver.verify_connectivity()
    _driver, _database = driver, os.getenv("NEO4J_DATABASE") or "neo4j"


def _run(query, **params):
    """Run a read query and return a list of plain dicts."""
    _connect()
    records, _, _ = _driver.execute_query(query, params, database_=_database)
    return [r.data() for r in records]


# ---------------------------------------------------------------------------
# Input checks (no database needed)
# ---------------------------------------------------------------------------
def _check_customer_id(customer_id):
    if not isinstance(customer_id, str) or not customer_id.strip():
        return "customer_id must be a non-empty string, e.g. '7590-VHVEG'."
    return None


def _check_offer_args(customer_id, contract, internet_service, segment_id, risk_level):
    if risk_level is not None and risk_level not in RISK_RANK:
        return f"risk_level must be one of {list(RISK_RANK)} (from predict_churn), or left out."
    if customer_id is not None:
        return _check_customer_id(customer_id)
    if contract is not None or internet_service is not None:
        missing = [n for n, v in [("contract", contract), ("internet_service", internet_service)] if v is None]
        if missing:
            return (f"Plan mode needs both contract and internet_service; missing: {', '.join(missing)}. "
                    "Ask the user for it.")
        if contract not in CONTRACTS:
            return f"contract must be one of {CONTRACTS}."
        if internet_service not in INTERNET_SERVICES:
            return f"internet_service must be one of {INTERNET_SERVICES}."
        return None
    if segment_id is not None:
        if not isinstance(segment_id, str) or not segment_id.strip():
            return "segment_id must be a non-empty string, e.g. 'SEG_FIBER'."
        return None
    return "Give a customer_id, or a contract and internet_service, or a segment_id."


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------
OFFER_FIELDS = """
    o.offer_id AS offer_id, o.name AS name, o.type AS type, o.value AS value,
    {target_segment: t.name, segment_rule: t.rule,
     min_tenure_months: e.min_tenure_months, min_monthly_charges: e.min_monthly_charges,
     contracts: e.contracts, internet_services: e.internet_services,
     payment_methods: e.payment_methods, min_churn_risk: e.min_churn_risk} AS requirements
"""
# Every query below matches the offer's target segment as `t`, so the
# requirements also say who the offer is for (e.g. TechSupport == 'No').
TARGET = "(o)-[:TARGETS]->(t:Segment)"

RISK_FILTER = "($risk_rank IS NULL OR $risk_rank >= e.min_risk_rank)"

CUSTOMER_OFFERS = f"""
MATCH (c:Customer {{customerID: $customer_id}})-[:IN_SEGMENT]->(t:Segment)<-[:TARGETS]-(o:Offer),
      (c)-[:ON_PLAN]->(:Plan)<-[:AVAILABLE_FOR]-(o),
      (o)-[:REQUIRES]->(e:Eligibility)
WHERE c.tenure >= e.min_tenure_months
  AND c.MonthlyCharges >= e.min_monthly_charges
  AND (size(e.payment_methods) = 0 OR c.PaymentMethod IN e.payment_methods)
  AND {RISK_FILTER}
RETURN {OFFER_FIELDS}, t.name AS matched_segment
ORDER BY e.min_risk_rank, o.offer_id
"""

PLAN_OFFERS = f"""
MATCH (p:Plan {{contract: $contract, internet_service: $internet_service}})<-[:AVAILABLE_FOR]-(o:Offer),
      (o)-[:REQUIRES]->(e:Eligibility), {TARGET}
WHERE {RISK_FILTER}
RETURN {OFFER_FIELDS}
ORDER BY e.min_risk_rank, o.offer_id
"""

SEGMENT_OFFERS = f"""
MATCH (t:Segment {{segment_id: $segment_id}})<-[:TARGETS]-(o:Offer)-[:REQUIRES]->(e:Eligibility)
WHERE {RISK_FILTER}
RETURN {OFFER_FIELDS}
ORDER BY e.min_risk_rank, o.offer_id
"""

GET_CUSTOMER = """
MATCH (c:Customer {customerID: $customer_id})
OPTIONAL MATCH (c)-[:ON_PLAN]->(p:Plan)
OPTIONAL MATCH (c)-[:IN_SEGMENT]->(s:Segment)
RETURN properties(c) AS features, p.plan_id AS plan,
       collect({segment_id: s.segment_id, name: s.name}) AS segments
"""


def _customer_exists(customer_id):
    return bool(_run("MATCH (c:Customer {customerID: $customer_id}) RETURN 1 AS found LIMIT 1",
                     customer_id=customer_id))


# ---------------------------------------------------------------------------
# The tools
# ---------------------------------------------------------------------------
def get_customer(customer_id):
    """Return a customer's stored fields, plan and segments.

    data = {"customerID", "features": {...CSV fields...}, "plan", "segments": [...]}
    The features use the CSV column names, so they can be passed to predict_churn.
    """
    problem = _check_customer_id(customer_id)
    if problem:
        return _error(problem)
    customer_id = customer_id.strip()
    try:
        rows = _run(GET_CUSTOMER, customer_id=customer_id)
    except Exception as exc:
        return _error(f"Graph database is not available: {exc}")
    if not rows:
        return _error(f"Customer '{customer_id}' was not found. Check the customer id with the user.")
    row = rows[0]
    features = dict(row["features"])
    features.pop("customerID", None)
    segments = [s for s in row["segments"] if s["segment_id"] is not None]
    data = {"customerID": customer_id, "features": features, "plan": row["plan"], "segments": segments}
    return _ok(data, f"Found customer {customer_id} ({row['plan']}, {len(segments)} segment(s)).")


def get_eligible_offers(customer_id=None, contract=None, internet_service=None,
                        segment_id=None, risk_level=None):
    """Return the offers for a customer, a plan or a segment.

    data = [{"offer_id", "name", "type", "value", "requirements": {...}}]
    Customer mode also adds "matched_segment" (why the offer applies).
    """
    problem = _check_offer_args(customer_id, contract, internet_service, segment_id, risk_level)
    if problem:
        return _error(problem)
    risk_rank = RISK_RANK.get(risk_level)

    try:
        if customer_id is not None:
            customer_id = customer_id.strip()
            if not _customer_exists(customer_id):
                return _error(f"Customer '{customer_id}' was not found. Check the customer id with the user.")
            rows = _run(CUSTOMER_OFFERS, customer_id=customer_id, risk_rank=risk_rank)
            target = f"customer {customer_id}"
        elif contract is not None:
            rows = _run(PLAN_OFFERS, contract=contract, internet_service=internet_service,
                        risk_rank=risk_rank)
            target = f"plan '{contract} / {internet_service}'"
        else:
            if not _run("MATCH (s:Segment {segment_id: $segment_id}) RETURN 1 AS found",
                        segment_id=segment_id):
                known = [r["id"] for r in _run("MATCH (s:Segment) RETURN s.segment_id AS id ORDER BY id")]
                return _error(f"Unknown segment_id '{segment_id}'. Known segments: {known}.")
            rows = _run(SEGMENT_OFFERS, segment_id=segment_id, risk_rank=risk_rank)
            target = f"segment {segment_id}"
    except Exception as exc:
        return _error(f"Graph database is not available: {exc}")

    risk_note = (f" at {risk_level} churn risk" if risk_level
                 else " (risk not checked: compare each offer's min_churn_risk with predict_churn's risk_level)")
    if not rows:
        return _ok([], f"No eligible offers for {target}{risk_note}.")
    if customer_id is None:
        risk_note += ". Tenure, charges and payment method were not checked; see each offer's requirements"
    return _ok(rows, f"Found {len(rows)} offer(s) for {target}{risk_note}.")


# ---------------------------------------------------------------------------
# Try it from the command line
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Try the graph tool from the command line.")
    sub = parser.add_subparsers(dest="command")  # no command -> short demo

    p_customer = sub.add_parser("customer", help="get_customer")
    p_customer.add_argument("customer_id")

    p_offers = sub.add_parser("offers", help="get_eligible_offers")
    p_offers.add_argument("--customer-id")
    p_offers.add_argument("--contract", choices=CONTRACTS)
    p_offers.add_argument("--internet-service", choices=INTERNET_SERVICES)
    p_offers.add_argument("--segment-id")
    p_offers.add_argument("--risk-level", choices=list(RISK_RANK))

    args = parser.parse_args()
    if args.command is None:
        # Run with no arguments (e.g. the VS Code Run button): short demo
        demo = [
            ("get_customer('8091-TTVAX')", lambda: get_customer("8091-TTVAX")),
            ("offers for 8091-TTVAX at high risk", lambda: get_eligible_offers("8091-TTVAX", risk_level="high")),
            ("offers for 8091-TTVAX at medium risk", lambda: get_eligible_offers("8091-TTVAX", risk_level="medium")),
            ("offers for 8091-TTVAX at low risk", lambda: get_eligible_offers("8091-TTVAX", risk_level="low")),
            ("offers for plan Month-to-month / Fiber optic",
             lambda: get_eligible_offers(contract="Month-to-month", internet_service="Fiber optic")),
            ("get_customer('FAKE-123')", lambda: get_customer("FAKE-123")),
        ]
        for title, call in demo:
            result = call()
            print(f"\n{title}\n  [{result['status']}] {result['message']}")
            if isinstance(result["data"], list):
                for offer in result["data"]:
                    print(f"    {offer['offer_id']:<26} needs {offer['requirements']['min_churn_risk']} risk")
        print("\nFor full JSON output, run e.g.: python graph_db/graph_tool.py customer 8091-TTVAX")
        raise SystemExit
    if args.command == "customer":
        result = get_customer(args.customer_id)
    else:
        result = get_eligible_offers(customer_id=args.customer_id, contract=args.contract,
                                     internet_service=args.internet_service,
                                     segment_id=args.segment_id, risk_level=args.risk_level)
    print(json.dumps(result, indent=2, default=str))