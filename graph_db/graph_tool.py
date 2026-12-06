"""Neo4j graph tool: eligible retention offers.

Contract (shared with the whole team):
    get_eligible_offers(...) -> {"status": "ok" | "error",
                                 "data": [ {offer_id, name, requirements, ...} ],
                                 "message": str,
                                 ...extra keys (customer_segments, risk_level)}

Errors are RETURNED, never raised, so the agent can recover.
Two ways to call it:
    1. By customer:  get_eligible_offers(customer_id="7892-POOKP", risk_level="high")
    2. By plan/segment (no customer id):
       get_eligible_offers(contract="Month-to-month", internet_service="Fiber optic")
       get_eligible_offers(segments=["SEG_FIBER"])
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

# =====================================
# 1. Neo4j Configuration
# =====================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

URI = os.getenv("NEO4J_URI")
USERNAME = os.getenv("NEO4J_USERNAME")
PASSWORD = os.getenv("NEO4J_PASSWORD")
DATABASE = os.getenv("NEO4J_DATABASE")

RISK_ORDER = {"low": 1, "medium": 2, "high": 3}

VALID_SEGMENTS = {
    "SEG_LONG_TENURE",
    "SEG_HIGH_VALUE",
    "SEG_FIBER",
    "SEG_NO_SUPPORT",
    "SEG_MANUAL_PAY",
    "SEG_MONTH_TO_MONTH",
}

VALID_CONTRACTS = {"Month-to-month", "One year", "Two year"}
VALID_INTERNET = {"DSL", "Fiber optic", "No"}


def _result(status, data=None, message="", **extra):
    """Build a contract-compliant result dict."""
    out = {"status": status, "data": data if data is not None else [], "message": message}
    out.update(extra)
    return out


def _error(message, **extra):
    return _result("error", [], message, **extra)


# =====================================
# 2. Pure logic (no database access)
# =====================================

def describe_requirements(offer):
    """Human-readable requirements of an offer (the `requirements` field of the contract)."""
    reqs = []
    if offer.get("minimum_tenure"):
        reqs.append(f"Tenure >= {offer['minimum_tenure']} months")
    if offer.get("minimum_monthly_charges"):
        reqs.append(f"Monthly charges >= {offer['minimum_monthly_charges']}")
    internet = offer.get("required_internet_service")
    if internet and internet != "Any":
        reqs.append(f"Internet service: {internet}")
    contract = offer.get("required_contract")
    if contract and contract != "Any":
        reqs.append(f"Contract: {contract}")
    if offer.get("offer_id") == "OFF_TECH_SUPPORT_FREE":
        reqs.append("No existing Tech Support")
    if offer.get("offer_id") == "OFF_AUTOPAY_CREDIT":
        reqs.append("Pays by Electronic check or Mailed check")
    if offer.get("minimum_risk_level"):
        reqs.append(f"Minimum churn risk level: {offer['minimum_risk_level']}")
    if offer.get("target_segment"):
        reqs.append(f"Target segment: {offer['target_segment']}")
    return reqs


def check_offer_requirements(customer, offer):
    """Strict check against a full customer record. Missing data -> not eligible."""
    offer_id = offer["offer_id"]

    if customer.get("tenure") is None or offer.get("minimum_tenure") is None:
        return False
    if customer["tenure"] < offer["minimum_tenure"]:
        return False

    if customer.get("MonthlyCharges") is None or offer.get("minimum_monthly_charges") is None:
        return False
    if customer["MonthlyCharges"] < offer["minimum_monthly_charges"]:
        return False

    internet = customer.get("InternetService")
    required_internet = offer.get("required_internet_service")
    if required_internet is None:
        return False
    if required_internet == "Fiber optic" and internet != "Fiber optic":
        return False
    if required_internet == "DSL or Fiber optic" and internet not in ["DSL", "Fiber optic"]:
        return False

    required_contract = offer.get("required_contract")
    if required_contract is None:
        return False
    if required_contract != "Any" and customer.get("Contract") != required_contract:
        return False

    if offer_id == "OFF_TECH_SUPPORT_FREE" and customer.get("TechSupport") != "No":
        return False

    if offer_id == "OFF_AUTOPAY_CREDIT" and customer.get("PaymentMethod") not in [
        "Electronic check",
        "Mailed check",
    ]:
        return False

    return True


def check_partial_requirements(known, offer):
    """Lenient check for plan/segment queries.

    `known` holds only the fields the caller supplied (Contract, InternetService).
    A supplied field that contradicts the offer -> (False, []).
    A field that is needed but not supplied -> offer is kept and the field
    is returned as something that still has to be verified.
    """
    unknown = []

    required_internet = offer.get("required_internet_service")
    internet = known.get("InternetService")
    if required_internet in ("Fiber optic", "DSL or Fiber optic"):
        if internet is None:
            unknown.append(f"Verify the customer's internet service ({required_internet}).")
        elif required_internet == "Fiber optic" and internet != "Fiber optic":
            return False, []
        elif required_internet == "DSL or Fiber optic" and internet not in ["DSL", "Fiber optic"]:
            return False, []

    required_contract = offer.get("required_contract")
    if required_contract and required_contract != "Any":
        contract = known.get("Contract")
        if contract is None:
            unknown.append(f"Verify the customer's contract is {required_contract}.")
        elif contract != required_contract:
            return False, []

    if offer.get("minimum_tenure"):
        unknown.append(f"Verify tenure >= {offer['minimum_tenure']} months.")
    if offer.get("minimum_monthly_charges"):
        unknown.append(f"Verify monthly charges >= {offer['minimum_monthly_charges']}.")
    if offer.get("offer_id") == "OFF_TECH_SUPPORT_FREE":
        unknown.append("Verify the customer has no Tech Support.")
    if offer.get("offer_id") == "OFF_AUTOPAY_CREDIT":
        unknown.append("Verify the customer pays by Electronic check or Mailed check.")

    return True, unknown


def build_pending_checks(offer_id):
    """Checks the dataset cannot answer; the main agent must verify them."""
    checks = []
    if offer_id != "OFF_AUTOPAY_CREDIT":
        checks.append("Verify no retention offer was received in the last 12 months.")
    checks.append("Verify there is no unpaid balance more than 60 days overdue.")
    if offer_id in ["OFF_LOYALTY_15", "OFF_CONTRACT_UPGRADE", "OFF_HIGH_VALUE_RETENTION"]:
        checks.append("Verify no conflicting active discount.")
    if offer_id == "OFF_FIBER_SPEED":
        checks.append("Verify the customer is not already on the highest speed tier.")
    if offer_id == "OFF_AUTOPAY_CREDIT":
        checks.append("Confirm the customer agrees to switch to automatic payment.")
    return checks


def select_compatible_offers(candidates):
    """Suggest one non-conflicting combination (at most one discount/bundle and
    one service/billing offer). High Value Retention is preferred over Loyalty.
    This is only a suggestion; the agent makes the final choice."""
    selected = []
    discount_selected = False
    service_or_billing_selected = False

    candidates = sorted(
        candidates,
        key=lambda offer: (
            offer["offer_id"] == "OFF_HIGH_VALUE_RETENTION",
            offer["offer_id"] == "OFF_LOYALTY_15",
        ),
        reverse=True,
    )

    for offer in candidates:
        offer_type = offer.get("offer_type")
        if offer_type in ("discount", "bundle"):
            if discount_selected:
                continue
            discount_selected = True
        elif offer_type in ("service", "billing"):
            if service_or_billing_selected:
                continue
            service_or_billing_selected = True
        selected.append(offer)

    return selected


def _format_offer(offer, pending_checks):
    return {
        "offer_id": offer.get("offer_id"),
        "name": offer.get("name"),
        "offer_type": offer.get("offer_type"),
        "discount_percentage": offer.get("discount_percentage"),
        "duration_months": offer.get("duration_months"),
        "requirements": describe_requirements(offer),
        "status": "candidate_pending_verification",
        "pending_checks": pending_checks,
    }


def _normalize_risk(risk_level, required):
    """Return (risk_or_None, error_message_or_None)."""
    if risk_level is None:
        if required:
            return None, "Missing risk level. Use low, medium, or high (from the ML tool)."
        return None, None
    if not isinstance(risk_level, str) or risk_level.lower().strip() not in RISK_ORDER:
        return None, "Invalid risk level. Use low, medium, or high."
    return risk_level.lower().strip(), None


# =====================================
# 3. Database access (thin layer, easy to mock in tests)
# =====================================

def _open_session():
    """Return (driver, session) or raise. Callers must catch."""
    if not all([URI, USERNAME, PASSWORD, DATABASE]):
        raise RuntimeError("Missing Neo4j configuration. Please check the .env file.")
    driver = GraphDatabase.driver(URI, auth=(USERNAME, PASSWORD), connection_timeout=10)
    return driver, driver.session(database=DATABASE)


def _fetch_customer(session, customer_id):
    """Return (customer_props, segment_ids) or None when the customer does not exist."""
    record = session.run(
        """
        MATCH (c:Customer {customerID: $customer_id})
        OPTIONAL MATCH (c)-[:IN_SEGMENT]->(s:Segment)
        RETURN properties(c) AS customer, collect(s.segment_id) AS segments
        """,
        customer_id=customer_id,
    ).single()
    if record is None:
        return None
    return record["customer"], [s for s in record["segments"] if s]


def _fetch_offers_for_segments(session, segments):
    result = session.run(
        """
        MATCH (o:Offer)-[:TARGETS]->(s:Segment)
        WHERE s.segment_id IN $segments
        RETURN DISTINCT properties(o) AS offer
        """,
        segments=list(segments),
    )
    return [r["offer"] for r in result]


# =====================================
# 4. Public function
# =====================================

def get_eligible_offers(
    customer_id=None,
    risk_level=None,
    contract=None,
    internet_service=None,
    segments=None,
):
    """Return eligible retention offers. See module docstring for the contract."""

    has_customer = customer_id is not None
    has_plan = any(v for v in (contract, internet_service, segments))

    if has_customer and has_plan:
        return _error("Provide either customer_id or plan/segment filters, not both.")
    if not has_customer and not has_plan:
        return _error(
            "Missing input. Provide customer_id (with risk_level) "
            "or contract / internet_service / segments."
        )

    if has_customer:
        return _offers_for_customer(customer_id, risk_level)
    return _offers_for_plan(risk_level, contract, internet_service, segments)


def _offers_for_customer(customer_id, risk_level):
    risk, err = _normalize_risk(risk_level, required=True)
    if err:
        return _error(err)

    if not isinstance(customer_id, str) or not customer_id.strip():
        return _error("Invalid customer ID. A non-empty string is required.")
    customer_id = customer_id.strip()

    driver = None
    try:
        driver, session = _open_session()
        with session:
            found = _fetch_customer(session, customer_id)
            if found is None:
                return _error(
                    f"Customer {customer_id} was not found in the graph.",
                    customer_id=customer_id,
                    error_type="customer_not_found",
                )
            customer, customer_segments = found

            if not customer_segments:
                return _result(
                    "ok", [],
                    f"Customer {customer_id} exists but belongs to no retention segment, "
                    "so no targeted offers apply.",
                    customer_id=customer_id, risk_level=risk, customer_segments=[],
                )

            candidates = []
            for offer in _fetch_offers_for_segments(session, customer_segments):
                offer_id = offer.get("offer_id")
                if not offer_id:
                    continue

                if risk == "low" and offer_id not in ("OFF_FIBER_SPEED", "OFF_AUTOPAY_CREDIT"):
                    continue

                minimum_risk = offer.get("minimum_risk_level")
                if not isinstance(minimum_risk, str) or minimum_risk.lower() not in RISK_ORDER:
                    continue
                if RISK_ORDER[risk] < RISK_ORDER[minimum_risk.lower()]:
                    continue

                if not check_offer_requirements(customer, offer):
                    continue

                candidates.append(_format_offer(offer, build_pending_checks(offer_id)))

            candidates.sort(key=lambda o: o["offer_id"])
            suggested = [o["offer_id"] for o in select_compatible_offers(candidates)]
            message = (
                f"Found {len(candidates)} candidate offer(s) for {customer_id} at {risk} risk. "
                "They are candidates only; verify the pending checks before recommending."
                if candidates
                else f"No offers match customer {customer_id} at {risk} risk."
            )
            return _result(
                "ok", candidates, message,
                customer_id=customer_id, risk_level=risk,
                customer_segments=customer_segments,
                suggested_combination=suggested,
            )

    except Exception as e:  # never raise to the agent
        return _error(f"Neo4j query failed: {e}", customer_id=customer_id,
                      error_type="database_error")
    finally:
        if driver is not None:
            driver.close()


def _offers_for_plan(risk_level, contract, internet_service, segments):
    risk, err = _normalize_risk(risk_level, required=False)
    if err:
        return _error(err)

    if contract is not None and contract not in VALID_CONTRACTS:
        return _error(f"Invalid contract. Use one of: {sorted(VALID_CONTRACTS)}.")
    if internet_service is not None and internet_service not in VALID_INTERNET:
        return _error(f"Invalid internet_service. Use one of: {sorted(VALID_INTERNET)}.")

    if isinstance(segments, str):
        segments = [segments]
    segments = list(segments or [])
    bad = [s for s in segments if s not in VALID_SEGMENTS]
    if bad:
        return _error(f"Unknown segment(s): {bad}. Valid: {sorted(VALID_SEGMENTS)}.")

    # A plan implies segments we can safely derive (no assumptions beyond the input).
    if contract == "Month-to-month":
        segments.append("SEG_MONTH_TO_MONTH")
    if internet_service == "Fiber optic":
        segments.append("SEG_FIBER")
    segments = sorted(set(segments))
    if not segments:
        return _error(
            "The given contract / internet_service do not map to any segment. "
            "Provide a segment explicitly (for example SEG_LONG_TENURE)."
        )

    known = {"Contract": contract, "InternetService": internet_service}

    driver = None
    try:
        driver, session = _open_session()
        with session:
            offers = _fetch_offers_for_segments(session, segments)

        results = []
        for offer in offers:
            offer_id = offer.get("offer_id")
            if not offer_id:
                continue
            if risk is not None:
                minimum_risk = offer.get("minimum_risk_level")
                if not isinstance(minimum_risk, str) or minimum_risk.lower() not in RISK_ORDER:
                    continue
                if RISK_ORDER[risk] < RISK_ORDER[minimum_risk.lower()]:
                    continue
                if risk == "low" and offer_id not in ("OFF_FIBER_SPEED", "OFF_AUTOPAY_CREDIT"):
                    continue
            ok, unknown = check_partial_requirements(known, offer)
            if not ok:
                continue
            results.append(_format_offer(offer, unknown + build_pending_checks(offer_id)))

        results.sort(key=lambda o: o["offer_id"])
        message = (
            f"Found {len(results)} offer(s) targeting {segments}. "
            "These are general candidates, not checked against a specific customer."
            if results
            else f"No offers target {segments} with the given filters."
        )
        return _result("ok", results, message, segments=segments, risk_level=risk)

    except Exception as e:
        return _error(f"Neo4j query failed: {e}", error_type="database_error")
    finally:
        if driver is not None:
            driver.close()
