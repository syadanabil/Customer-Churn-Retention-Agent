from typing import List, Optional

from langchain_core.tools import tool

from graph_db.graph_tool import get_eligible_offers


@tool
def search_customer_offers(
    customer_id: Optional[str] = None,
    risk_level: Optional[str] = None,
    contract: Optional[str] = None,
    internet_service: Optional[str] = None,
    segments: Optional[List[str]] = None,
) -> dict:
    """
    Query the Neo4j graph for retention offer candidates.

    Use ONE of two modes:
    1. Customer mode: pass customer_id AND risk_level (low, medium or high,
       taken from the ML churn tool). Returns the customer's segments and the
       offers they qualify for.
    2. Plan/segment mode (no customer id): pass contract
       ("Month-to-month", "One year", "Two year") and/or internet_service
       ("DSL", "Fiber optic", "No") and/or segments (for example
       ["SEG_LONG_TENURE"]). risk_level is optional. Returns the offers that
       target those segments.

    Returns a dict: {"status": "ok" | "error", "data": [offers], "message": str}.
    Each offer has offer_id, name, offer_type, discount_percentage,
    duration_months, requirements, status and pending_checks.
    Offers are candidates only; the agent must verify the pending_checks
    and the retention policy before recommending one. On "error", read
    "message" and tell the user what could not be checked.
    This tool does not predict churn and does not pick the final offer.
    """

    return get_eligible_offers(
        customer_id=customer_id,
        risk_level=risk_level,
        contract=contract,
        internet_service=internet_service,
        segments=segments,
    )
