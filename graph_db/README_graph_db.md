# Graph DB tool (Neo4j)

Answers **"which offers can this customer get?"**. It also stores each customer's data, so the agent can turn a customer id into the fields Member 1's churn model needs.

## Files

| Path | What it is |
|---|---|
| `graph_db/schema.md` | The graph design: nodes, relationships, eligibility rules |
| `graph_db/load_graph.py` | Builds the graph from the customer CSV and `offers.json` |
| `graph_db/graph_tool.py` | `get_customer(...)` and `get_eligible_offers(...)`, the functions the agent calls |
| `graph_db/test_connection.py` | Checks that Python can reach Neo4j |
| `graph_db/test_graph_tool.py` | Tests (41 checks) |
| `graph_db/test_log_graph_tool.txt` | Saved test output |
| `graph_db/try_all_tools.py` | Chains the graph, the ML model and the vector DB for one customer |
| `data/Telco-Customer-Churn.csv` | Customer data (same file as the ML model) |
| `offers.json` | Offers, segments and rules (shared with the vector DB) |

## 1. Start Neo4j

Choose **one** option.

### Option A: Neo4j Aura Free (cloud, recommended)

1. Go to https://console.neo4j.io and sign in.
2. Click **Create instance**, choose **AuraDB Free**, then **Create**.
3. **Download the credentials file** when it is offered: the password is shown only once.
4. Wait until the instance status is **Running**.

Aura Free instances can be paused after a period of inactivity. If the tool cannot connect, check the instance in the console and resume it.

### Option B: Docker (local)

```bash
docker run -d --name neo4j -p 7474:7474 -p 7687:7687 -e NEO4J_AUTH=neo4j/choose-a-password neo4j:5
```

The database is then at `neo4j://localhost:7687`, with a browser at http://localhost:7474.

## 2. Set up `.env`

Create a file called `.env` in the project folder (next to `offers.json`). With Aura, copy these lines from the downloaded credentials file:

```
NEO4J_URI=neo4j+s://xxxxxxxx.databases.neo4j.io
NEO4J_USERNAME=your-username
NEO4J_PASSWORD=your-password
NEO4J_DATABASE=your-database
```

With Docker, use `NEO4J_URI=neo4j://localhost:7687`, `NEO4J_USERNAME=neo4j`, your chosen password, and `NEO4J_DATABASE=neo4j`.

**Never commit `.env`.** It is listed in `.gitignore`.

## 3. Install, load and test

Run from the project folder:

```bash
pip install -r requirements.txt               # includes neo4j, python-dotenv, pandas
python graph_db/test_connection.py            # should print "Connected"
python graph_db/load_graph.py --dry-run       # calculate and print counts, database untouched
python graph_db/load_graph.py                 # wipe the database and load everything (about a minute)
python graph_db/test_graph_tool.py            # 41 checks
```

Re-run `load_graph.py` whenever `offers.json` or the CSV changes. **If `offers.json` changes, rebuild the vector DB too** (`python Vector_Db/build_vectordb.py`), so both databases use the same offers.

**Try the tool:**

```bash
python graph_db/graph_tool.py                                   # short demo
python graph_db/graph_tool.py customer 8091-TTVAX
python graph_db/graph_tool.py offers --customer-id 8091-TTVAX --risk-level medium
python graph_db/graph_tool.py offers --contract Month-to-month --internet-service "Fiber optic"
python graph_db/try_all_tools.py 9305-CDSKC                     # graph + ML model + vector DB
```

## How it works

### The graph

```
(Customer)-[:IN_SEGMENT]->(Segment)<-[:TARGETS]-(Offer)
(Customer)-[:ON_PLAN]->(Plan)<-[:AVAILABLE_FOR]-(Offer)
(Offer)-[:REQUIRES]->(Eligibility)
```

| Node | Count | Source |
|---|---|---|
| Customer | 7,043 | One per CSV row, all columns except `Churn`, with the CSV column names |
| Plan | 9 | Contract + internet service combinations, e.g. `Month-to-month / Fiber optic` |
| Segment | 6 | `offers.json`, e.g. Long-tenure customers (`tenure >= 12`) |
| Offer | 6 | `offers.json`, same ids as the policy documents |
| Eligibility | 6 | Each offer's requirements from `offers.json` |

Relationships: 7,043 `ON_PLAN`, 21,278 `IN_SEGMENT`, 6 `TARGETS`, 6 `REQUIRES`, 36 `AVAILABLE_FOR`. Full details are in `schema.md`.

**Design choices:**
- Customer properties keep the **CSV column names**, so `get_customer`'s output can be passed straight to `predict_churn`.
- The **`Churn` label is not stored**: it is the historical answer the model predicts, and the agent must use the prediction.
- `TotalCharges` blanks (11 new customers) are stored as 0.0, as in Member 1's `data_prep.py`.

### When is a customer eligible?

All of these must be true:
1. The customer is in a segment the offer targets.
2. The customer's plan is one the offer is available for.
3. The customer meets the requirements: minimum tenure, minimum monthly charges, allowed payment methods.
4. **Optional:** if a `risk_level` from `predict_churn` is given, it must be at least the offer's minimum churn risk.

The graph cannot check rules that have no column in the data (an unpaid balance over 60 days, an offer accepted in the last 12 months, already being on the highest speed tier). The agent should mention them as conditions to confirm.

## The functions

All functions return `{"status": "ok" | "error", "data": ..., "message": ...}` and never raise.

### `get_customer(customer_id)`

```json
{"status": "ok",
 "data": {"customerID": "8091-TTVAX",
          "features": {"gender": "Male", "tenure": 58, "Contract": "One year", "...": "..."},
          "plan": "One year / Fiber optic",
          "segments": [{"segment_id": "SEG_FIBER", "name": "Fiber customers"}, "..."]},
 "message": "Found customer 8091-TTVAX (One year / Fiber optic, 4 segment(s))."}
```

`features` contains the 17 fields `predict_churn` needs, plus `MonthlyCharges` and `TotalCharges` (which `predict_churn` ignores).

### `get_eligible_offers(customer_id=None, contract=None, internet_service=None, segment_id=None, risk_level=None)`

| Mode | Give | Checks |
|---|---|---|
| Customer | `customer_id` | All eligibility rules |
| Plan | `contract` + `internet_service` | Offers available for that plan; tenure, charges and payment method cannot be checked, so each offer's requirements are returned |
| Segment | `segment_id` | Offers targeting that segment |

`risk_level` (`low`, `medium` or `high`, from `predict_churn`) is optional in every mode. Each offer is returned with `offer_id`, `name`, `type`, `value` and `requirements`; customer mode also gives `matched_segment`, the reason the offer applies.

**Errors** (for example an unknown customer id, a plan with a missing field, or Neo4j unreachable) come back as `status: "error"` with a message written for the agent, e.g. "Plan mode needs both contract and internet_service; missing: internet_service. Ask the user for it."

## The agent's flow with this tool

For "Customer 9305-CDSKC wants to cancel":

| Round | Tool | Result (real run) |
|---|---|---|
| 1 | `get_customer("9305-CDSKC")` | the customer's fields |
| 2 | `predict_churn(features)` | 92.0%, high risk; top factors: tenure 8, month-to-month, fiber |
| 3 | `get_eligible_offers("9305-CDSKC", risk_level="high")` | 4 offers: Auto-Pay Credit, Fiber Speed, Contract Upgrade, Tech Support |
| 4 | `search_policies(..., offer_id=...)` | the chosen offer's terms and message template |

For customer `8091-TTVAX` (58 months), the data alone qualifies for 4 offers, but the model predicts 37.6% (low risk), so only the Fiber Speed upgrade remains. **The graph decides who an offer is for; the model decides who needs it.**

## Agreements with other members

| With | Agreement |
|---|---|
| Member 1 | `get_customer` returns the CSV field names `predict_churn` expects. Risk levels use the same cut-offs (low < 0.4, medium < 0.7, high). The model was saved with scikit-learn 1.9.1: everyone should install that version. |
| Member 2 | Offer ids come from the shared `offers.json`; `test_graph_tool.py` checks the graph uses exactly those ids. Rebuild both databases when it changes. |
| Members 4 and 5 | The agent should call `get_customer` first when it only has a customer id, then pass `risk_level` from `predict_churn` to `get_eligible_offers`. When several offers are eligible, the system prompt should ask the LLM to pick the one that matches the customer's top risk factors (e.g. month-to-month contract → Contract Upgrade). |
| Member 6 | Customer ids look like `7590-VHVEG`, not `C102`. Use real ids from the CSV in test scenarios. |

## Test results

**41 passed, 0 failed.** The full output is in `graph_db/test_log_graph_tool.txt`.

| Part | Checks | Result |
|---|---|---|
| 1. Input validation | Bad ids, risk levels, contracts, missing plan fields | 8 of 8 pass |
| 2. Stored data | Node and relationship counts, offer ids match `offers.json`, `Churn` not stored | 12 of 12 pass |
| 3. Known customers | `8091-TTVAX` (4, 3, 1 offers at high, medium, low risk), `9305-CDSKC`, plan mode, segment mode, unknown ids, output format | 18 of 18 pass |
| 4. Whole graph | All 7,043 customers recalculated in pandas from `offers.json` and the CSV | Agree on all 20,934 customer-offer pairs |
| 5. Neo4j unreachable | Both functions return an error, no crash | 3 of 3 pass |

Eligible customers per offer before the risk filter: Loyalty Discount 4,974; Auto-Pay Credit 3,977; Contract Upgrade 3,875; Tech Support 3,473; Fiber Speed 2,752; High-Value Retention 1,883.
