
"""Neo4j graph tool: eligible retention offers.

Shared output contract:
    {
        "status": "ok" | "error",
        "data": [...],
        "message": str,
        ...
    }

Errors are returned, never raised.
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


# =====================================
# 2. Result helpers
# =====================================

def _result(status, data=None, message="", **extra):
    return {
        "status": status,
        "data": data if data is not None else [],
        "message": message,
        **extra,
    }


def _error(message, **extra):
    return _result("error", [], message, **extra)


# =====================================
# 3. General helpers
# =====================================

def _as_list(value):
    """Normalize a Neo4j property into a Python list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _meets_minimum(actual, minimum):
    """Check a minimum numeric requirement safely."""
    if actual is None or minimum is None:
        return False

    try:
        return float(actual) >= float(minimum)
    except (TypeError, ValueError):
        return False


def _normalize_risk(risk_level, required):
    if risk_level is None:
        if required:
            return None, (
                "Missing risk level. Use low, medium, or high "
                "(from the ML tool)."
            )
        return None, None

    if not isinstance(risk_level, str):
        return None, "Invalid risk level. Use low, medium, or high."

    risk = risk_level.lower().strip()

    if risk not in RISK_ORDER:
        return None, "Invalid risk level. Use low, medium, or high."

    return risk, None


def _risk_is_eligible(risk, offer):
    """Check whether the supplied risk level meets the offer minimum."""
    minimum_risk = offer.get("minimum_risk_level")

    if not isinstance(minimum_risk, str):
        return False

    minimum_risk = minimum_risk.lower().strip()

    if minimum_risk not in RISK_ORDER:
        return False

    return RISK_ORDER[risk] >= RISK_ORDER[minimum_risk]


def _required_values_text(values):
    """Format a list of allowed values for human-readable requirements."""
    values = _as_list(values)

    if not values:
        return None

    return " or ".join(str(value) for value in values)


# =====================================
# 4. Offer requirements
# =====================================

def describe_requirements(offer):
    """Build human-readable offer requirements."""
    reqs = []

    minimum_tenure = offer.get("minimum_tenure")
    if minimum_tenure is not None and minimum_tenure > 0:
        reqs.append(f"Tenure >= {minimum_tenure} months")

    minimum_charges = offer.get("minimum_monthly_charges")
    if minimum_charges is not None and minimum_charges > 0:
        reqs.append(f"Monthly charges >= {minimum_charges}")

    internet_values = _as_list(
        offer.get("required_internet_service")
    )
    if internet_values:
        reqs.append(
            f"Internet service: {_required_values_text(internet_values)}"
        )

    contract_values = _as_list(
        offer.get("required_contract")
    )
    if contract_values:
        reqs.append(
            f"Contract: {_required_values_text(contract_values)}"
        )

    payment_values = _as_list(
        offer.get("required_payment_method")
    )
    if payment_values:
        reqs.append(
            f"Payment method: {_required_values_text(payment_values)}"
        )

    if offer.get("offer_id") == "OFF_TECH_SUPPORT_FREE":
        reqs.append("No existing Tech Support")

    if offer.get("minimum_risk_level"):
        reqs.append(
            f"Minimum churn risk level: {offer['minimum_risk_level']}"
        )

    if offer.get("target_segment"):
        reqs.append(f"Target segment: {offer['target_segment']}")

    return reqs


def check_offer_requirements(customer, offer):
    """Strict eligibility check against a complete customer record."""

    # Minimum tenure
    minimum_tenure = offer.get("minimum_tenure")
    if not _meets_minimum(customer.get("tenure"), minimum_tenure):
        return False

    # Minimum monthly charges
    minimum_charges = offer.get("minimum_monthly_charges")
    if not _meets_minimum(
        customer.get("MonthlyCharges"), minimum_charges
    ):
        return False

    # Internet service
    required_internet = _as_list(
        offer.get("required_internet_service")
    )
    if required_internet:
        if customer.get("InternetService") not in required_internet:
            return False

    # Contract
    required_contract = _as_list(
        offer.get("required_contract")
    )
    if required_contract:
        if customer.get("Contract") not in required_contract:
            return False

    # Payment method
    required_payment = _as_list(
        offer.get("required_payment_method")
    )
    if required_payment:
        if customer.get("PaymentMethod") not in required_payment:
            return False

    # Tech Support requirement
    if offer.get("offer_id") == "OFF_TECH_SUPPORT_FREE":
        if customer.get("TechSupport") != "No":
            return False

    return True


def check_partial_requirements(known, offer):
    """Check plan inputs and return requirements still needing verification."""

    unknown = []

    # Internet service
    required_internet = _as_list(
        offer.get("required_internet_service")
    )
    internet = known.get("InternetService")

    if required_internet:
        if internet is None:
            unknown.append(
                "Verify the customer's internet service is "
                f"{_required_values_text(required_internet)}."
            )
        elif internet not in required_internet:
            return False, []

    # Contract
    required_contract = _as_list(
        offer.get("required_contract")
    )
    contract = known.get("Contract")

    if required_contract:
        if contract is None:
            unknown.append(
                "Verify the customer's contract is "
                f"{_required_values_text(required_contract)}."
            )
        elif contract not in required_contract:
            return False, []

    # Payment method
    required_payment = _as_list(
        offer.get("required_payment_method")
    )
    if required_payment:
        payment_method = known.get("PaymentMethod")

        if payment_method is None:
            unknown.append(
                "Verify the customer's payment method is "
                f"{_required_values_text(required_payment)}."
            )
        elif payment_method not in required_payment:
            return False, []

    # Numeric requirements cannot be checked in plan mode
    minimum_tenure = offer.get("minimum_tenure")
    if minimum_tenure is not None and minimum_tenure > 0:
        unknown.append(
            f"Verify tenure >= {minimum_tenure} months."
        )

    minimum_charges = offer.get("minimum_monthly_charges")
    if minimum_charges is not None and minimum_charges > 0:
        unknown.append(
            f"Verify monthly charges >= {minimum_charges}."
        )

    if offer.get("offer_id") == "OFF_TECH_SUPPORT_FREE":
        unknown.append("Verify the customer has no Tech Support.")

    return True, unknown


# =====================================
# 5. Pending policy checks
# =====================================

def build_pending_checks(offer_id):
    """Checks that cannot be confirmed from the Telco dataset."""

    checks = []

    if offer_id != "OFF_AUTOPAY_CREDIT":
        checks.append(
            "Verify no retention offer was received in the last 12 months."
        )

    checks.append(
        "Verify there is no unpaid balance more than 60 days overdue."
    )

    if offer_id in [
        "OFF_LOYALTY_15",
        "OFF_CONTRACT_UPGRADE",
        "OFF_HIGH_VALUE_RETENTION",
    ]:
        checks.append("Verify no conflicting active discount.")

    if offer_id == "OFF_FIBER_SPEED":
        checks.append(
            "Verify the customer is not already on the highest speed tier."
        )

    if offer_id == "OFF_AUTOPAY_CREDIT":
        checks.append(
            "Confirm the customer agrees to switch to automatic payment."
        )

    return checks


# =====================================
# 6. Offer combination
# =====================================

def select_compatible_offers(candidates):
    """Suggest at most one discount/bundle and one service/billing offer."""

    selected = []
    discount_selected = False
    service_or_billing_selected = False

    candidates = sorted(
        candidates,
        key=lambda offer: (
            offer.get("offer_id") == "OFF_HIGH_VALUE_RETENTION",
            offer.get("offer_id") == "OFF_LOYALTY_15",
        ),
        reverse=True,
    )

    for offer in candidates:
        offer_type = offer.get("offer_type")

        # Contract Upgrade is normalized to discount by the loader.
        if offer_type in ("discount", "bundle"):
            if discount_selected:
                continue
            discount_selected = True

        elif offer_type in ("service", "billing"):
            if service_or_billing_selected:
                continue
            service_or_billing_selected = True

        else:
            # Unknown offer type: do not include it in a suggested combination.
            continue

        selected.append(offer)

    return selected


def _format_offer(offer, pending_checks):
    return {
        "offer_id": offer.get("offer_id"),
        "name": offer.get("name"),
        "offer_type": offer.get("offer_type"),
        "value": offer.get("value"),
        "discount_percentage": offer.get("discount_percentage"),
        "duration_months": offer.get("duration_months"),
        "credit_amount": offer.get("credit_amount"),
        "requirements": describe_requirements(offer),
        "status": "candidate_pending_verification",
        "pending_checks": pending_checks,
    }


# =====================================
# 7. Database access
# =====================================

def _open_session():
    """Create Neo4j driver and session."""
    if not all([URI, USERNAME, PASSWORD, DATABASE]):
        raise RuntimeError(
            "Missing Neo4j configuration. Check the .env file."
        )

    driver = GraphDatabase.driver(
        URI,
        auth=(USERNAME, PASSWORD),
        connection_timeout=10,
    )

    return driver, driver.session(database=DATABASE)


def _fetch_customer(session, customer_id):
    """Fetch customer properties and assigned segments."""

    record = session.run(
        """
        MATCH (c:Customer {customerID: $customer_id})
        OPTIONAL MATCH (c)-[:IN_SEGMENT]->(s:Segment)
        RETURN properties(c) AS customer,
               collect(s.segment_id) AS segments
        """,
        customer_id=customer_id,
    ).single()

    if record is None:
        return None

    return (
        record["customer"],
        [segment for segment in record["segments"] if segment],
    )


def _fetch_offers_for_segments(session, segments):
    """Fetch distinct offers targeting the supplied segments."""

    result = session.run(
        """
        MATCH (o:Offer)-[:TARGETS]->(s:Segment)
        WHERE s.segment_id IN $segments
        RETURN DISTINCT properties(o) AS offer
        """,
        segments=list(segments),
    )

    return [record["offer"] for record in result]


# =====================================
# 8. Public function
# =====================================

def get_eligible_offers(
    customer_id=None,
    risk_level=None,
    contract=None,
    internet_service=None,
    segments=None,
):
    """Return eligible retention offer candidates."""

    has_customer = customer_id is not None
    has_plan = any(
        value is not None
        for value in (contract, internet_service, segments)
    )

    if has_customer and has_plan:
        return _error(
            "Provide either customer_id or plan/segment filters, not both."
        )

    if not has_customer and not has_plan:
        return _error(
            "Missing input. Provide customer_id (with risk_level) "
            "or contract / internet_service / segments."
        )

    if has_customer:
        return _offers_for_customer(customer_id, risk_level)

    return _offers_for_plan(
        risk_level,
        contract,
        internet_service,
        segments,
    )


# =====================================
# 9. Customer mode
# =====================================

def _offers_for_customer(customer_id, risk_level):

    risk, error = _normalize_risk(risk_level, required=True)

    if error:
        return _error(error)

    if not isinstance(customer_id, str) or not customer_id.strip():
        return _error(
            "Invalid customer ID. A non-empty string is required."
        )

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
                    "ok",
                    [],
                    "Customer exists but belongs to no retention segment.",
                    customer_id=customer_id,
                    risk_level=risk,
                    customer_segments=[],
                )

            offers = _fetch_offers_for_segments(
                session, customer_segments
            )

            candidates = []

            for offer in offers:
                offer_id = offer.get("offer_id")

                if not offer_id:
                    continue

                # Low-risk whitelist
                if risk == "low" and offer_id not in (
                    "OFF_FIBER_SPEED",
                    "OFF_AUTOPAY_CREDIT",
                ):
                    continue

                if not _risk_is_eligible(risk, offer):
                    continue

                if not check_offer_requirements(customer, offer):
                    continue

                candidates.append(
                    _format_offer(
                        offer,
                        build_pending_checks(offer_id),
                    )
                )

            candidates.sort(
                key=lambda item: item["offer_id"]
            )

            suggested = [
                offer["offer_id"]
                for offer in select_compatible_offers(candidates)
            ]

            message = (
                f"Found {len(candidates)} candidate offer(s) "
                f"for {customer_id} at {risk} risk. "
                "Verify pending checks before recommending."
                if candidates
                else f"No offers match customer {customer_id} at {risk} risk."
            )

            return _result(
                "ok",
                candidates,
                message,
                customer_id=customer_id,
                risk_level=risk,
                customer_segments=customer_segments,
                suggested_combination=suggested,
            )

    except Exception as error:
        return _error(
            f"Neo4j query failed: {error}",
            customer_id=customer_id,
            error_type="database_error",
        )

    finally:
        if driver is not None:
            driver.close()


# =====================================
# 10. Plan / segment mode
# =====================================

def _offers_for_plan(
    risk_level,
    contract,
    internet_service,
    segments,
):

    risk, error = _normalize_risk(
        risk_level, required=False
    )

    if error:
        return _error(error)

    if contract is not None and contract not in VALID_CONTRACTS:
        return _error(
            f"Invalid contract. Use one of: {sorted(VALID_CONTRACTS)}."
        )

    if (
        internet_service is not None
        and internet_service not in VALID_INTERNET
    ):
        return _error(
            f"Invalid internet_service. Use one of: {sorted(VALID_INTERNET)}."
        )

    if isinstance(segments, str):
        segments = [segments]

    try:
        segments = list(segments or [])
    except TypeError:
        return _error("Segments must be a string or a list of strings.")

    bad_segments = [
        segment
        for segment in segments
        if segment not in VALID_SEGMENTS
    ]

    if bad_segments:
        return _error(
            f"Unknown segment(s): {bad_segments}. "
            f"Valid: {sorted(VALID_SEGMENTS)}."
        )

    # Derive only segments supported by the supplied inputs.
    if contract == "Month-to-month":
        segments.append("SEG_MONTH_TO_MONTH")

    if internet_service == "Fiber optic":
        segments.append("SEG_FIBER")

    segments = sorted(set(segments))

    if not segments:
        return _error(
            "The given inputs do not map to a segment. "
            "Provide a segment explicitly."
        )

    known = {
        "Contract": contract,
        "InternetService": internet_service,
    }

    driver = None

    try:
        driver, session = _open_session()

        with session:
            offers = _fetch_offers_for_segments(
                session, segments
            )

        results = []

        for offer in offers:
            offer_id = offer.get("offer_id")

            if not offer_id:
                continue

            # Risk supplied by caller
            if risk is not None:
                if not _risk_is_eligible(risk, offer):
                    continue

                if risk == "low" and offer_id not in (
                    "OFF_FIBER_SPEED",
                    "OFF_AUTOPAY_CREDIT",
                ):
                    continue

            ok, unknown = check_partial_requirements(
                known, offer
            )

            if not ok:
                continue

            pending = unknown + build_pending_checks(offer_id)

            # Risk is not known in plan mode unless supplied.
            if risk is None:
                pending.append(
                    "Verify the customer's churn risk level from the ML tool."
                )

            results.append(
                _format_offer(offer, pending)
            )

        results.sort(
            key=lambda item: item["offer_id"]
        )

        message = (
            f"Found {len(results)} offer(s) targeting {segments}. "
            "These are general candidates, not checked against a specific customer."
            if results
            else f"No offers target {segments} with the given filters."
        )

        return _result(
            "ok",
            results,
            message,
            segments=segments,
            risk_level=risk,
        )

    except Exception as error:
        return _error(
            f"Neo4j query failed: {error}",
            error_type="database_error",
        )

    finally:
        if driver is not None:
            driver.close()
