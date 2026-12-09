"""
agent/tools.py - the four tools the agent can call

Each tool wraps an existing project function. Gemini only sees each tool's
name, description and arguments, so the descriptions say WHEN to use it.

    get_customer         graph_db/graph_tool.py   (customer id -> fields, plan, segments)
    predict_churn        ML/src/ml_tool.py        (fields -> probability, risk level)
    get_eligible_offers  graph_db/graph_tool.py   (customer / plan / segment -> offers)
    search_policies      Vector_Db/vector_tool.py (question -> policy passages)

Every tool returns the project's {status, data, message} dict and never raises.
"""

import sys
from pathlib import Path
from typing import Literal, Optional

from langchain_core.tools import tool
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _safe(call):
    """Run a project function; turn any unexpected exception into an error result."""
    try:
        return call()
    except Exception as exc:
        return {"status": "error", "data": None, "message": f"Tool failed: {exc}"}


# ---------------------------------------------------------------------------
# 1. get_customers.
# ---------------------------------------------------------------------------
@tool
def get_customer(customer_id: str) -> dict:
    """Look up a customer by customer id (format like '7590-VHVEG').

    Returns the customer's stored fields, their plan and their segments.
    Call this FIRST whenever the user gives a customer id: its 'features'
    are the input that predict_churn needs. If the customer is not found,
    tell the user and ask them to check the id.
    """
    from graph_db import graph_tool
    return _safe(lambda: graph_tool.get_customer(customer_id))


# ---------------------------------------------------------------------------
# 2. predict_churn.
# ---------------------------------------------------------------------------
class ChurnFeatures(BaseModel):
    """The 17 customer fields the churn model uses (names as in the dataset)."""
    gender: Optional[str] = Field(None, description="'Male' or 'Female'")
    SeniorCitizen: Optional[int] = Field(None, description="1 if senior citizen, else 0")
    Partner: Optional[str] = Field(None, description="'Yes' or 'No'")
    Dependents: Optional[str] = Field(None, description="'Yes' or 'No'")
    tenure: Optional[float] = Field(None, description="Months as a customer, e.g. 12")
    PhoneService: Optional[str] = Field(None, description="'Yes' or 'No'")
    MultipleLines: Optional[str] = Field(None, description="'Yes', 'No' or 'No phone service'")
    InternetService: Optional[str] = Field(None, description="'DSL', 'Fiber optic' or 'No'")
    OnlineSecurity: Optional[str] = Field(None, description="'Yes', 'No' or 'No internet service'")
    OnlineBackup: Optional[str] = Field(None, description="'Yes', 'No' or 'No internet service'")
    DeviceProtection: Optional[str] = Field(None, description="'Yes', 'No' or 'No internet service'")
    TechSupport: Optional[str] = Field(None, description="'Yes', 'No' or 'No internet service'")
    StreamingTV: Optional[str] = Field(None, description="'Yes', 'No' or 'No internet service'")
    StreamingMovies: Optional[str] = Field(None, description="'Yes', 'No' or 'No internet service'")
    Contract: Optional[str] = Field(None, description="'Month-to-month', 'One year' or 'Two year'")
    PaperlessBilling: Optional[str] = Field(None, description="'Yes' or 'No'")
    PaymentMethod: Optional[str] = Field(None, description=(
        "'Electronic check', 'Mailed check', 'Bank transfer (automatic)' or 'Credit card (automatic)'"))


@tool(args_schema=ChurnFeatures)
def predict_churn(**features) -> dict:
    """Predict how likely a customer is to leave (churn).

    Pass the customer's 17 fields, copied exactly from get_customer's
    'features' (or given by the user). Returns the churn probability, a
    risk_level ('low', 'medium' or 'high') and the top factors behind it.
    Never guess a field: if the result lists missing fields, ask the user
    for them. Pass the returned risk_level to get_eligible_offers.
    """
    from ML.src import ml_tool
    given = {k: v for k, v in features.items() if v is not None}
    return _safe(lambda: ml_tool.predict_churn(given))


# ---------------------------------------------------------------------------
# 3. get_eligible_offers.
# ---------------------------------------------------------------------------
@tool
def get_eligible_offers(
    customer_id: Optional[str] = None,
    contract: Optional[Literal["Month-to-month", "One year", "Two year"]] = None,
    internet_service: Optional[Literal["DSL", "Fiber optic", "No"]] = None,
    segment_id: Optional[str] = None,
    risk_level: Optional[Literal["low", "medium", "high"]] = None,
) -> dict:
    """Find the retention offers a customer, a plan or a segment can get (Neo4j graph).

    Use ONE of these modes:
    - customer_id: all eligibility rules are checked for that customer.
    - contract + internet_service: offers for a plan, e.g. 'Month-to-month'
      + 'Fiber optic' (no customer needed).
    - segment_id: offers for a segment, e.g. 'SEG_FIBER'.
    risk_level: pass the risk_level from predict_churn whenever you have it,
    so only offers allowed at that risk are returned.
    Each offer comes with its offer_id, requirements and (customer mode) the
    segment it matched. Use the offer_id with search_policies to get its terms.
    """
    from graph_db import graph_tool
    return _safe(lambda: graph_tool.get_eligible_offers(
        customer_id=customer_id, contract=contract, internet_service=internet_service,
        segment_id=segment_id, risk_level=risk_level))


# ---------------------------------------------------------------------------
# 4. search_policies.
# ---------------------------------------------------------------------------
@tool
def search_policies(
    query: Optional[str] = None,
    k: int = 3,
    doc_type: Optional[Literal["retention_policy", "discount_rules", "service_guidelines",
                               "offer_description", "message_template"]] = None,
    offer_id: Optional[str] = None,
) -> dict:
    """Search Horizon Telecom's policy documents (ChromaDB).

    Use it for questions about policies, discount rules, service guidelines,
    an offer's terms, or the message template for an offer.
    - offer_id (e.g. 'OFF_LOYALTY_15'): only passages about that offer.
    - doc_type='message_template' (with an offer_id): the approved wording
      to present the offer. Templates are only returned when asked for.
    - query can be left out when offer_id is given (the offer's terms and
      template are then returned).
    An empty data list means the documents do not cover the question: say so,
    never invent policy. Cite each passage's 'source' in your answer.
    """
    from Vector_Db import vector_tool
    # The general documents have no offer-specific sections (their passages are
    # stored with offer_id "general"), so an offer_id filter there always finds
    # nothing and wastes an iteration. Ignore offer_id for those doc types.
    if offer_id and doc_type in ("retention_policy", "discount_rules", "service_guidelines"):
        offer_id = None
    if not query:
        if not offer_id:
            return {"status": "error", "data": [],
                    "message": "Give a query (the question to search for), or an offer_id."}
        query = "terms, eligibility and message template"
    return _safe(lambda: vector_tool.search_policies(query, k=k, doc_type=doc_type, offer_id=offer_id))


TOOLS = [get_customer, predict_churn, get_eligible_offers, search_policies]