# Neo4j Graph Database & LangGraph Tool

## 1. Overview

This module is responsible for retrieving customer segments and eligible retention offer candidates using Neo4j Graph Database.

It provides a LangChain Tool that can be integrated into the main LangGraph Agent.

**Main Tool:** `search_customer_offers`

## 2. Database Structure

### Nodes
- `Customer`: Stores customer information from the Telco Customer Churn dataset.
- `Segment`: Represents customer segments.
- `Contract`: Represents contract types.
- `InternetService`: Represents internet service types.
- `Offer`: Stores available retention offers.

### Relationships
- `(Customer)-[:IN_SEGMENT]->(Segment)`
- `(Customer)-[:ON_CONTRACT]->(Contract)`
- `(Customer)-[:USES_INTERNET]->(InternetService)`
- `(Offer)-[:TARGETS]->(Segment)`

See `schema.md` for the complete graph schema.

## 3. Customer Segmentation

The graph identifies the following segments:

| Segment ID | Condition |
|---|---|
| SEG_LONG_TENURE | Tenure >= 12 months |
| SEG_HIGH_VALUE | Tenure >= 24 and MonthlyCharges >= 80 |
| SEG_FIBER | InternetService = Fiber optic |
| SEG_NO_SUPPORT | TechSupport = No and InternetService is DSL or Fiber |
| SEG_MANUAL_PAY | PaymentMethod is Electronic check or Mailed check |
| SEG_MONTH_TO_MONTH | Contract = Month-to-month |

Customers can belong to multiple segments.

## 4. Main Tool

**Tool name:** `search_customer_offers`  (LangChain tool, `graph_db/agent/tools.py`)
**Underlying function:** `graph_db.graph_tool.get_eligible_offers`

### Two modes

| Mode | Parameters | Use for |
|---|---|---|
| Customer | `customer_id` + `risk_level` (low/medium/high, from the ML tool) | "Customer C102 wants to cancel" |
| Plan / segment | `contract` and/or `internet_service` and/or `segments`; `risk_level` optional | "Which offers can a month-to-month fiber customer get?" |

Passing both modes in one call, or nothing, returns an error.

```python
from graph_db.agent.tools import search_customer_offers

search_customer_offers.invoke({"customer_id": "7892-POOKP", "risk_level": "high"})
search_customer_offers.invoke({"contract": "Month-to-month", "internet_service": "Fiber optic"})
```

## 5. Output Structure (team contract)

Every call returns `{"status": "ok" | "error", "data": [...], "message": str}`.
Errors are returned, never raised.

`data` is a list of offers. Each offer has: `offer_id`, `name`, `offer_type`, `discount_percentage`, `duration_months`, `requirements` (list of strings), `status` (`candidate_pending_verification`), `pending_checks`.

Extra keys: customer mode adds `customer_id`, `risk_level`, `customer_segments`, `suggested_combination` (one non-conflicting set of offer ids; a suggestion only). Plan mode adds `segments`, `risk_level`.

| Situation | Result |
|---|---|
| Customer not found | `status=error`, `error_type=customer_not_found` |
| Customer exists but has no segment | `status=ok`, `data=[]`, message says so |
| Neo4j stopped / bad `.env` | `status=error`, `error_type=database_error` (or a configuration message) |
| Invalid risk level / contract / segment | `status=error` with the valid values in `message` |

Offers are candidates, not approved offers. The main agent must verify every pending check against the policy documents before recommending one.

## 6. Business Rules & Limitations

- Low-risk customers can only receive Fiber Speed and AutoPay Credit candidates.
- Offers must satisfy their minimum risk-level requirements.
- Customer segment and basic offer eligibility requirements are checked using Neo4j data.
- The tool does not predict churn risk or approve offers automatically.
- High Value Retention should be preferred over Loyalty Discount when both are eligible.
- High Value Retention must not be combined with another discount offer.
- Conflicting discounts must not be combined.
- AutoPay Credit is exempt from the annual retention-offer limit.
- Missing customer information must be verified before final approval.

The main Agent is responsible for final offer selection and enforcing offer-combination and retention policies.

Some information is not available in the original dataset, including:

- Unpaid balance and overdue days.
- Previous retention offer history.
- Active discounts.
- Current fiber speed tier.
- Customer agreement to switch to AutoPay.

These details are returned as pending verification checks where applicable.

## 7. Setup and run order

1. Start Neo4j (Neo4j Desktop, or Docker: `docker run -p 7687:7687 -p 7474:7474 -e NEO4J_AUTH=neo4j/your_password neo4j:5`). Create a database named as in `NEO4J_DATABASE` (on Community edition use the default `neo4j` and set it in `.env`).
2. `cp .env.example .env` and fill in the password.
3. `pip install -r requirements.txt`
4. From the project root, in this order:
   ```bash
   python graph_db/setup_graph.py    # constraints
   python graph_db/load_offers.py    # offers from data/offers.json
   python graph_db/load_graph.py     # customers, segments, relationships
   ```

## 8. Testing

Run from the project root.

| Command | Needs Neo4j | Checks |
|---|---|---|
| `python test_offline.py` | no | all logic with a fake DB: contract shape, risk rules, unknown customer, no-segment customer, plan query, error handling |
| `python test_connection.py` | yes | connection |
| `python test_risk_levels.py` | yes | low/medium/high rules |
| `python test_plan_query.py` | yes | plan/segment mode |
| `python test_error_handling.py` | yes (test 6) | invalid input, unknown customer, missing config |
| `python test_tool.py` | yes | LangChain tool |
| `python test_langgraph_tool.py` | yes | LangGraph `ToolNode` |

Failure test: stop Neo4j, run `python test_tool.py`. It must print `status: error`, not crash.

## 9. Environment Variables

Copy `.env.example` to `.env` in the project root:

```env
NEO4J_URI=neo4j://127.0.0.1:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=your_password
NEO4J_DATABASE=customerchurn
```

Never commit the actual `.env` file or database password to GitHub.

## 10. Integration Handoff

The Neo4j module provides the main Agent with customer segment information and retention offer candidates.

**Integration entry point:**

`graph_db.agent.tools.search_customer_offers`

The main LangGraph Agent can import this tool directly without duplicating the Neo4j implementation.