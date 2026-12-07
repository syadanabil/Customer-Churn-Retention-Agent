"""
load_graph.py - Graph DB tool

Builds the Neo4j graph described in graph_db/schema.md from:
  - data/Telco-Customer-Churn.csv   (customers, same file as the ML model)
  - offers.json                     (offers, segments, eligibility rules)

Usage (from the project folder):
    python graph_db/load_graph.py --dry-run   # calculate and print counts, no database needed
    python graph_db/load_graph.py             # wipe the database and load everything

Running it again rebuilds the graph from scratch, so it is safe to re-run
after changing offers.json or the CSV.
"""

import argparse
import json
import os
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CSV_FILE = ROOT /"ML"/ "data" / "Telco-Customer-Churn.csv"
OFFERS_FILE = ROOT / "offers.json"
ENV_FILE = ROOT / ".env"

BATCH_SIZE = 1000  # rows sent to Neo4j per query
RISK_RANK = {"low": 1, "medium": 2, "high": 3}


# ---------------------------------------------------------------------------
# 1. Read and prepare the data (plain Python, no database)
# ---------------------------------------------------------------------------
def load_customers(path=CSV_FILE):
    """Read the CSV and clean it the same way as ML/data_prep.py."""
    df = pd.read_csv(path)
    # 11 blank TotalCharges belong to new customers (tenure 0) -> 0.0
    df["TotalCharges"] = pd.to_numeric(df["TotalCharges"], errors="coerce").fillna(0.0)
    df["SeniorCitizen"] = df["SeniorCitizen"].astype(int)
    df["tenure"] = df["tenure"].astype(int)
    df["MonthlyCharges"] = df["MonthlyCharges"].astype(float)
    # Churn is the historical answer the model predicts: not stored in the graph
    return df.drop(columns=["Churn"])


def plan_id(contract, internet_service):
    return f"{contract} / {internet_service}"


def prepare(df, offers_data):
    """Calculate every node and relationship as plain Python lists."""
    offers = offers_data["offers"]
    segments = offers_data["segments"]

    # Plans: the contract + internet combinations that appear in the data
    combos = df[["Contract", "InternetService"]].drop_duplicates()
    plans = [{"plan_id": plan_id(r.Contract, r.InternetService),
              "contract": r.Contract, "internet_service": r.InternetService}
             for r in combos.itertuples()]

    # Customers: every column as a property, plus the plan they are on
    customers = []
    for row in df.to_dict(orient="records"):
        # numpy numbers -> plain Python numbers (the Neo4j driver rejects numpy types)
        row = {k: (v.item() if hasattr(v, "item") else v) for k, v in row.items()}
        customers.append({"customerID": row["customerID"],
                          "props": row,
                          "plan_id": plan_id(row["Contract"], row["InternetService"])})

    # IN_SEGMENT: test each segment rule on all customers at once.
    # The rules in offers.json are pandas expressions, e.g. "tenure >= 12".
    in_segment = []
    segment_sizes = {}
    for seg in segments:
        ids = df.query(seg["rule"])["customerID"].tolist()
        segment_sizes[seg["segment_id"]] = len(ids)
        in_segment += [{"customerID": cid, "segment_id": seg["segment_id"]} for cid in ids]

    # Offers and their Eligibility nodes
    offer_rows, eligibility_rows, targets, available_for = [], [], [], []
    for offer in offers:
        e = offer["eligibility"]
        eligibility_rows.append({
            "offer_id": offer["offer_id"],
            "eligibility_id": f"{offer['offer_id']}_REQ",
            "min_tenure_months": int(e.get("min_tenure_months", 0)),
            "min_monthly_charges": float(e.get("min_monthly_charges", 0)),
            "contracts": e["contract"],
            "internet_services": e["internet_service"],
            "payment_methods": e.get("payment_method", []),  # empty list = any
            "min_churn_risk": e["min_churn_risk"],
            "min_risk_rank": RISK_RANK[e["min_churn_risk"]],
        })
        offer_rows.append({"offer_id": offer["offer_id"], "name": offer["name"],
                           "type": offer["type"], "value": offer["value"]})
        targets.append({"offer_id": offer["offer_id"], "segment_id": offer["target_segment"]})
        # AVAILABLE_FOR: the plan's contract AND internet service are both allowed
        for p in plans:
            if p["contract"] in e["contract"] and p["internet_service"] in e["internet_service"]:
                available_for.append({"offer_id": offer["offer_id"], "plan_id": p["plan_id"]})

    return {
        "plans": plans, "customers": customers, "segments": segments,
        "offers": offer_rows, "eligibility": eligibility_rows,
        "in_segment": in_segment, "targets": targets, "available_for": available_for,
        "segment_sizes": segment_sizes,
    }


def print_summary(g):
    print("Nodes to create:")
    print(f"  Customer     {len(g['customers']):>6}")
    print(f"  Plan         {len(g['plans']):>6}")
    print(f"  Segment      {len(g['segments']):>6}")
    print(f"  Offer        {len(g['offers']):>6}")
    print(f"  Eligibility  {len(g['eligibility']):>6}")
    print("Relationships to create:")
    print(f"  ON_PLAN        {len(g['customers']):>6}")
    print(f"  IN_SEGMENT     {len(g['in_segment']):>6}")
    print(f"  TARGETS        {len(g['targets']):>6}")
    print(f"  REQUIRES       {len(g['eligibility']):>6}")
    print(f"  AVAILABLE_FOR  {len(g['available_for']):>6}")
    print("Customers per segment:")
    for seg_id, size in g["segment_sizes"].items():
        print(f"  {seg_id:<20} {size:>6}")
    print("Plans each offer is available for:")
    for offer in g["offers"]:
        n = sum(1 for a in g["available_for"] if a["offer_id"] == offer["offer_id"])
        print(f"  {offer['offer_id']:<26} {n} of {len(g['plans'])}")


# ---------------------------------------------------------------------------
# 2. Write to Neo4j
# ---------------------------------------------------------------------------
CONSTRAINTS = [
    "CREATE CONSTRAINT customer_id IF NOT EXISTS FOR (n:Customer) REQUIRE n.customerID IS UNIQUE",
    "CREATE CONSTRAINT plan_id IF NOT EXISTS FOR (n:Plan) REQUIRE n.plan_id IS UNIQUE",
    "CREATE CONSTRAINT segment_id IF NOT EXISTS FOR (n:Segment) REQUIRE n.segment_id IS UNIQUE",
    "CREATE CONSTRAINT offer_id IF NOT EXISTS FOR (n:Offer) REQUIRE n.offer_id IS UNIQUE",
    "CREATE CONSTRAINT eligibility_id IF NOT EXISTS FOR (n:Eligibility) REQUIRE n.eligibility_id IS UNIQUE",
]


def batches(rows, size=BATCH_SIZE):
    for i in range(0, len(rows), size):
        yield rows[i:i + size]


def write_graph(g):
    from dotenv import load_dotenv
    from neo4j import GraphDatabase

    load_dotenv(ENV_FILE)
    uri, user, password = (os.getenv("NEO4J_URI"), os.getenv("NEO4J_USERNAME"),
                           os.getenv("NEO4J_PASSWORD"))
    database = os.getenv("NEO4J_DATABASE") or "neo4j"
    if not (uri and user and password):
        raise SystemExit(f"NEO4J_URI, NEO4J_USERNAME and NEO4J_PASSWORD must be set in {ENV_FILE}")

    with GraphDatabase.driver(uri, auth=(user, password)) as driver:
        driver.verify_connectivity()

        def run(query, **params):
            return driver.execute_query(query, params, database_=database)

        print("\nWiping the existing graph ...")
        while True:  # delete in chunks so one transaction never gets too big
            records, _, _ = run("MATCH (n) WITH n LIMIT 5000 DETACH DELETE n RETURN count(*) AS deleted")
            if records[0]["deleted"] == 0:
                break

        print("Creating constraints ...")
        for c in CONSTRAINTS:
            run(c)

        print("Creating offers, segments, eligibility and plans ...")
        run("UNWIND $rows AS r MERGE (s:Segment {segment_id: r.segment_id}) "
            "SET s.name = r.name, s.rule = r.rule", rows=g["segments"])
        run("UNWIND $rows AS r MERGE (o:Offer {offer_id: r.offer_id}) "
            "SET o.name = r.name, o.type = r.type, o.value = r.value", rows=g["offers"])
        run("UNWIND $rows AS r MATCH (o:Offer {offer_id: r.offer_id}) "
            "MERGE (e:Eligibility {eligibility_id: r.eligibility_id}) "
            "SET e.min_tenure_months = r.min_tenure_months, e.min_monthly_charges = r.min_monthly_charges, "
            "    e.contracts = r.contracts, e.internet_services = r.internet_services, "
            "    e.payment_methods = r.payment_methods, e.min_churn_risk = r.min_churn_risk, "
            "    e.min_risk_rank = r.min_risk_rank "
            "MERGE (o)-[:REQUIRES]->(e)", rows=g["eligibility"])
        run("UNWIND $rows AS r MERGE (p:Plan {plan_id: r.plan_id}) "
            "SET p.contract = r.contract, p.internet_service = r.internet_service", rows=g["plans"])
        run("UNWIND $rows AS r MATCH (o:Offer {offer_id: r.offer_id}) "
            "MATCH (s:Segment {segment_id: r.segment_id}) MERGE (o)-[:TARGETS]->(s)", rows=g["targets"])
        run("UNWIND $rows AS r MATCH (o:Offer {offer_id: r.offer_id}) "
            "MATCH (p:Plan {plan_id: r.plan_id}) MERGE (o)-[:AVAILABLE_FOR]->(p)", rows=g["available_for"])

        print(f"Creating {len(g['customers'])} customers in batches of {BATCH_SIZE} ...")
        for chunk in batches(g["customers"]):
            run("UNWIND $rows AS r MERGE (c:Customer {customerID: r.customerID}) SET c += r.props "
                "WITH c, r MATCH (p:Plan {plan_id: r.plan_id}) MERGE (c)-[:ON_PLAN]->(p)", rows=chunk)

        print(f"Linking customers to segments ({len(g['in_segment'])} links) ...")
        for chunk in batches(g["in_segment"]):
            run("UNWIND $rows AS r MATCH (c:Customer {customerID: r.customerID}) "
                "MATCH (s:Segment {segment_id: r.segment_id}) MERGE (c)-[:IN_SEGMENT]->(s)", rows=chunk)

        print("\nWhat is now in Neo4j:")
        records, _, _ = run("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label")
        for r in records:
            print(f"  {r['label']:<14} {r['n']:>6}")
        records, _, _ = run("MATCH ()-[x]->() RETURN type(x) AS rel, count(*) AS n ORDER BY rel")
        for r in records:
            print(f"  {r['rel']:<14} {r['n']:>6}")


def main():
    parser = argparse.ArgumentParser(description="Load customers and offers into Neo4j")
    parser.add_argument("--dry-run", action="store_true",
                        help="only calculate and print the counts, do not touch the database")
    args = parser.parse_args()

    for path in (CSV_FILE, OFFERS_FILE):
        if not path.exists():
            raise SystemExit(f"File not found: {path}")

    df = load_customers()
    offers_data = json.loads(OFFERS_FILE.read_text(encoding="utf-8"))
    graph = prepare(df, offers_data)
    print_summary(graph)

    if args.dry_run:
        print("\nDry run: nothing was written to Neo4j.")
    else:
        write_graph(graph)
        print("\nDone.")


if __name__ == "__main__":
    main()