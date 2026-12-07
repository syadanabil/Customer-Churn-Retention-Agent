"""Offline tests: no Neo4j needed. A fake session serves the same data the loaders
put in the graph (CSV + offers.json), so the Python logic can be checked anywhere.
Run:  python test_offline.py
"""
import json
from pathlib import Path

import pandas as pd

import graph_db.graph_tool as gt


PROJECT_ROOT = Path(__file__).resolve().parent
DATASET_PATH = (
    PROJECT_ROOT
    / "ML"
    / "data"
    / "Telco-Customer-Churn.csv"
)
# Read the same Shared Contract used by the Neo4j loader.
CONTRACT = json.loads(
    (PROJECT_ROOT / "offers.json").read_text(encoding="utf-8")
)

# Normalize offers using the same logic as load_offers.py.
from graph_db.load_offers import normalize_offer

OFFERS = [
    normalize_offer(offer)
    for offer in CONTRACT["offers"]
]

DF = pd.read_csv(DATASET_PATH)
DF["tenure"] = pd.to_numeric(DF["tenure"])
DF["MonthlyCharges"] = pd.to_numeric(DF["MonthlyCharges"])
DF["TotalCharges"] = pd.to_numeric(DF["TotalCharges"], errors="coerce")




def segments_of(r):
    s = []

    if r["tenure"] >= 12:
        s.append("SEG_LONG_TENURE")

    if r["tenure"] >= 24 and r["MonthlyCharges"] >= 80:
        s.append("SEG_HIGH_VALUE")

    if r["Contract"] == "Month-to-month":
        s.append("SEG_MONTH_TO_MONTH")

    if r["InternetService"] == "Fiber optic":
        s.append("SEG_FIBER")

    # Match the Shared Contract definition.
    if r["TechSupport"] == "No":
        s.append("SEG_NO_SUPPORT")

    if r["PaymentMethod"] in ("Electronic check", "Mailed check"):
        s.append("SEG_MANUAL_PAY")

    return s



class _Res:
    def __init__(self, rows): self.rows = rows
    def single(self): return self.rows[0] if self.rows else None
    def __iter__(self): return iter(self.rows)


class FakeSession:
    def __enter__(self): return self
    def __exit__(self, *a): return False

    def run(self, query, **p):
        if "collect(s.segment_id)" in query:
            m = DF[DF.customerID == p["customer_id"]]
            if m.empty:
                return _Res([])
            row = m.iloc[0].to_dict()
            row = {k: (None if pd.isna(v) else v) for k, v in row.items()}
            return _Res([{"customer": row, "segments": segments_of(row)}])
        if "TARGETS" in query:
            return _Res([{"offer": o} for o in OFFERS if o["target_segment"] in p["segments"]])
        raise AssertionError("unexpected query")


class FakeDriver:
    def close(self): pass


gt._open_session = lambda: (FakeDriver(), FakeSession())


def ids(r): return {o["offer_id"] for o in r["data"]}


def test_contract_shape():
    r = gt.get_eligible_offers("7892-POOKP", "high")
    assert {"status", "data", "message"} <= set(r) and r["status"] == "ok"
    assert all({"offer_id", "name", "requirements"} <= set(o) for o in r["data"])


def test_risk_levels():
    assert ids(gt.get_eligible_offers("7892-POOKP", "low")) == {"OFF_FIBER_SPEED", "OFF_AUTOPAY_CREDIT"}
    assert "OFF_HIGH_VALUE_RETENTION" not in ids(gt.get_eligible_offers("7892-POOKP", "medium"))
    assert "OFF_HIGH_VALUE_RETENTION" in ids(gt.get_eligible_offers("7892-POOKP", "high"))


def test_unknown_customer():
    r = gt.get_eligible_offers("NOPE", "high")
    assert r["status"] == "error" and r["error_type"] == "customer_not_found"


def test_customer_without_segments():
    row = next(r for _, r in DF.iterrows() if not segments_of(r.to_dict()))
    r = gt.get_eligible_offers(row["customerID"], "high")
    assert r["status"] == "ok" and r["data"] == [] and r["customer_segments"] == []
    assert "no retention segment" in r["message"]


def test_all_customers_never_crash_and_respect_rules():
    for cid in DF.customerID.sample(400, random_state=1):
        for risk in ("low", "medium", "high"):
            r = gt.get_eligible_offers(cid, risk)
            assert r["status"] == "ok"
            if risk == "low":
                assert ids(r) <= {"OFF_FIBER_SPEED", "OFF_AUTOPAY_CREDIT"}
            if risk != "high":
                assert "OFF_HIGH_VALUE_RETENTION" not in ids(r)


def test_suggested_combination_has_no_conflicts():
    r = gt.get_eligible_offers("7892-POOKP", "high")
    types = {o["offer_id"]: o["offer_type"] for o in r["data"]}
    chosen = [types[i] for i in r["suggested_combination"]]
    assert sum(t in ("discount", "bundle") for t in chosen) <= 1
    assert "OFF_HIGH_VALUE_RETENTION" in r["suggested_combination"]
    assert "OFF_LOYALTY_15" not in r["suggested_combination"]


def test_plan_month_to_month_fiber():
    r = gt.get_eligible_offers(contract="Month-to-month", internet_service="Fiber optic")
    assert r["status"] == "ok" and r["segments"] == ["SEG_FIBER", "SEG_MONTH_TO_MONTH"]
    assert {"OFF_FIBER_SPEED", "OFF_CONTRACT_UPGRADE"} <= ids(r)


def test_plan_mismatch_is_filtered():
    r = gt.get_eligible_offers(contract="Two year", segments=["SEG_MONTH_TO_MONTH"])
    assert "OFF_CONTRACT_UPGRADE" not in ids(r)


def test_plan_unknown_fields_become_pending_checks():
    r = gt.get_eligible_offers(segments=["SEG_HIGH_VALUE"])
    o = r["data"][0]
    assert any("tenure" in c.lower() for c in o["pending_checks"])


def test_input_errors_are_returned_not_raised():
    for kwargs in [{}, {"customer_id": ""}, {"customer_id": "x"}, {"customer_id": "x", "risk_level": 5},
                   {"contract": "Weekly"}, {"segments": ["BAD"]},
                   {"customer_id": "x", "risk_level": "high", "contract": "Two year"}]:
        r = gt.get_eligible_offers(**kwargs)
        assert r["status"] == "error" and r["message"], kwargs


def test_missing_config_and_db_failure_do_not_raise():
    saved = gt._open_session
    def boom(): raise ConnectionError("Neo4j is down")
    gt._open_session = boom
    try:
        r = gt.get_eligible_offers("7892-POOKP", "high")
        assert r["status"] == "error" and "Neo4j" in r["message"]
        r = gt.get_eligible_offers(segments=["SEG_FIBER"])
        assert r["status"] == "error"
    finally:
        gt._open_session = saved


def test_langchain_tool_wrapper():
    from graph_db.agent.tools import search_customer_offers
    r = search_customer_offers.invoke({"customer_id": "7892-POOKP", "risk_level": "high"})
    assert r["status"] == "ok"
    r = search_customer_offers.invoke({"contract": "Month-to-month", "internet_service": "Fiber optic"})
    assert r["status"] == "ok"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"{name}: PASSED")
    print("\n========== ALL OFFLINE TESTS PASSED ==========")
