#tests/test_tools.py - each agent tool tested on its own, without the LLM
import json
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.tools import (ChurnFeatures, get_customer, get_eligible_offers,  # noqa: E402
                         predict_churn, search_policies)

MODEL_FIELDS = list(ChurnFeatures.model_fields)  # the 17 fields predict_churn needs

LOG_FILE = ROOT / "logs" / "test_tools_log.txt"
CUSTOMERS = json.loads((ROOT / "tests" / "sample_customers.json").read_text(encoding="utf-8"))["customers"]
REAL = [c for c in CUSTOMERS if "expected_risk_level" in c]
UNKNOWN_ID = next(c["customer_id"] for c in CUSTOMERS if c.get("expected_status") == "error")

lines, passed, failed = [], 0, 0


def say(text=""):
    print(text)
    lines.append(text)


def call(tool, args):
    try:
        return tool.invoke(args)
    except Exception as exc:
        return {"status": "error", "data": None, "message": f"Invalid input for {tool.name}: {exc}"}


def check(name, condition, result=None):
    global passed, failed
    if condition:
        passed += 1
        say(f"  PASS  {name}")
    else:
        failed += 1
        detail = f"  -> [{result.get('status')}] {result.get('message')}" if isinstance(result, dict) else ""
        say(f"  FAIL  {name}{detail}")


def well_formed(result):
    return (isinstance(result, dict) and {"status", "data", "message"} <= set(result)
            and result["status"] in ("ok", "error"))


def offer_ids(result):
    return {o["offer_id"] for o in (result.get("data") or [])}


# ---------------------------------------------------------------------------
say(f"Tool tests (no LLM) - {datetime.now().isoformat(timespec='seconds')}")

# 1. get_customer 
say("\n1. get_customer (Neo4j)")
features = {}
for c in REAL:
    r = call(get_customer, {"customer_id": c["customer_id"]})
    stored = (r.get("data") or {}).get("features", {})
    ok = r["status"] == "ok" and all(f in stored for f in MODEL_FIELDS)
    check(f"{c['customer_id']} found, with the 17 model fields", ok, r)
    if ok:  # the record also has MonthlyCharges, TotalCharges, Churn: keep only the model's fields
        features[c["customer_id"]] = {f: stored[f] for f in MODEL_FIELDS}
r = call(get_customer, {"customer_id": UNKNOWN_ID})
check(f"unknown id {UNKNOWN_ID} -> error, no crash", r["status"] == "error", r)
r = call(get_customer, {"customer_id": ""})
check("empty id -> error", r["status"] == "error", r)

# 2. predict_churn 
say("\n2. predict_churn (ML model)")
for c in REAL:
    f = features.get(c["customer_id"])
    if not f:
        check(f"{c['customer_id']} prediction (skipped: customer not loaded)", False)
        continue
    r = call(predict_churn, f)
    d = r.get("data") or {}
    check(f"{c['customer_id']} risk = {c['expected_risk_level']}",
          r["status"] == "ok" and d.get("risk_level") == c["expected_risk_level"], r)
    check(f"{c['customer_id']} probability ~ {c['expected_probability']}",
          r["status"] == "ok" and abs(d.get("probability", -1) - c["expected_probability"]) < 0.01, r)
    check(f"{c['customer_id']} returns top factors", bool(d.get("top_factors")), r)
r = call(predict_churn, {"tenure": 8, "Contract": "Month-to-month"})
check("missing fields -> error listing them (agent must ask the user)",
      r["status"] == "error" and "gender" in ((r.get("data") or {}).get("missing_fields") or []), r)
if features:
    bad = dict(next(iter(features.values())), Contract="Weekly")
    r = call(predict_churn, bad)
    check("invalid value (Contract='Weekly') -> error", r["status"] == "error", r)
    bad = dict(next(iter(features.values())), tenure=-5)
    r = call(predict_churn, bad)
    check("negative tenure -> error", r["status"] == "error", r)

# 3. get_eligible_offers
say("\n3. get_eligible_offers (Neo4j)")
for c in REAL:
    r = call(get_eligible_offers, {"customer_id": c["customer_id"], "risk_level": c["expected_risk_level"]})
    expected = set(c["expected_offers_at_risk"])
    check(f"{c['customer_id']} at {c['expected_risk_level']} risk -> {len(expected)} expected offers",
          r["status"] == "ok" and offer_ids(r) == expected, r)
    if r["status"] == "ok" and offer_ids(r) != expected:
        say(f"        got {sorted(offer_ids(r))}, expected {sorted(expected)}")
r = call(get_eligible_offers, {"contract": "Month-to-month", "internet_service": "Fiber optic"})
check("plan mode (Month-to-month + Fiber optic) -> offers", r["status"] == "ok" and len(offer_ids(r)) > 0, r)
r = call(get_eligible_offers, {"customer_id": UNKNOWN_ID, "risk_level": "high"})
check(f"unknown id {UNKNOWN_ID} -> error", r["status"] == "error", r)
r = call(get_eligible_offers, {"customer_id": REAL[0]["customer_id"], "risk_level": "very_high"})
check("invalid risk_level 'very_high' -> error", r["status"] == "error", r)
r = call(get_eligible_offers, {})
check("no input at all -> error", r["status"] == "error", r)

# 4. search_policies 
say("\n4. search_policies (ChromaDB)")
r = call(search_policies, {"query": "discount policy for long-term customers"})
check("policy question -> passages, each with a source",
      r["status"] == "ok" and r["data"] and all(p.get("source") for p in r["data"]), r)
r = call(search_policies, {"offer_id": "OFF_CONTRACT_UPGRADE"})
check("offer_id only -> passages about that offer",
      r["status"] == "ok" and r["data"] and all(p.get("offer_id") == "OFF_CONTRACT_UPGRADE" for p in r["data"]), r)
r = call(search_policies, {"query": "limits on retention offers", "doc_type": "retention_policy"})
check("retention policy limits -> 'Limits on retention offers' first",
      r["status"] == "ok" and r["data"] and "Limits on retention offers" in r["data"][0].get("source", ""), r)
r = call(search_policies, {"query": "limits on retention offers", "doc_type": "retention_policy",
                           "offer_id": "OFF_CONTRACT_UPGRADE"})
check("retention policy + offer_id still finds the limits (offer_id ignored)",
      r["status"] == "ok" and r["data"] and "Limits on retention offers" in r["data"][0].get("source", ""), r)
r = call(search_policies, {"query": "what is the weather in Cairo tomorrow"})
check("off-topic question -> no passages (agent must say not covered)",
      r["status"] == "ok" and not r["data"], r)
r = call(search_policies, {})
check("no query and no offer_id -> error", r["status"] == "error", r)
r = call(search_policies, {"query": "discounts", "doc_type": "faq"})
check("invalid doc_type -> error", r["status"] == "error", r)

# 5. Output format 
say("\n5. Output format (every tool, ok and error cases)")
samples = [call(get_customer, {"customer_id": REAL[0]["customer_id"]}),
           call(get_customer, {"customer_id": UNKNOWN_ID}),
           call(predict_churn, {"tenure": 1}),
           call(get_eligible_offers, {"contract": "Two year", "internet_service": "DSL"}),
           call(search_policies, {"query": "late fees"})]
check("all results are {status, data, message} with status ok/error", all(well_formed(s) for s in samples))

# ---------------------------------
say(f"\nResult: {passed} passed, {failed} failed")
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
LOG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"(saved to {LOG_FILE})")
sys.exit(1 if failed else 0)