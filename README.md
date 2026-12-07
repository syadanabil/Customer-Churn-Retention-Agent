# Customer-Churn-Retention-Agent

An Agentic AI application for customer churn prediction and personalized retention strategies using LangGraph, Machine Learning, ChromaDB, and Neo4j.

A support worker types a request such as *"Customer 9305-CDSKC wants to cancel because the bill is too expensive. What should we do?"*. The agent decides by itself which tools to call, in what order and when to stop (at most 5 iterations), and answers using only the tools' results: the customer's churn risk and why, the best eligible offer, its terms with sources, the conditions to confirm, and a message to send.

## Architecture

```
                         User request
                              |
                              v
            +----------> LLM node (Gemini) ----------+------------------+
            |            decides the next step       |                  |
            |                 |                      | no tool needed   | 5 iterations used
            |                 | tool call(s)         v                  v
            |                 v                 Final answer       Wrap-up node
            +-------- Tool node                                    (found / unresolved)
              result     runs the chosen tool(s), counts one iteration, logs it
```

The agent has four tools, built on three independent components:

| Tool | Component | Answers |
|---|---|---|
| `get_customer` | Neo4j graph | Who is this customer? (their fields, plan, segments) |
| `predict_churn` | ML model | How risky? (probability, risk level, top factors) |
| `get_eligible_offers` | Neo4j graph | Which offers can they get? |
| `search_policies` | ChromaDB | What do the policies say? (terms, rules, message templates) |

**The graph decides who an offer is *for*; the model decides who *needs* it.** For example, customer `8091-TTVAX` (58 months) qualifies for 4 offers by their data, but the model predicts 37.6% (low risk), so only one remains.

## Project structure

```
agent/                 LangGraph agent (state, tools, prompts, graph)
ML/                    Churn model: data preparation, training, predict_churn
graph_db/              Neo4j graph: schema, loader, graph tool, tests
Vector_Db/             Policy documents, ChromaDB builder, search tool, tests
chroma_store/          Saved ChromaDB database
data/                  Telco-Customer-Churn.csv
offers.json            Offers, segments and rules shared by the graph and the policy documents
logs/                  Agent run logs (agent_log.jsonl)
requirements.txt       Pinned library versions
```

Each component has its own README with details:
- `Vector_Db/README_vector_db.md`
- `graph_db/README_graph_db.md` and `graph_db/schema.md`

## Setup

### 1. Install the libraries

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows   (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
```

`scikit-learn` must be **1.9.1**, the version the churn model was saved with.

### 2. Create `.env`

Create a file called `.env` in the project folder. **Never commit it** (it is in `.gitignore`).

```
# Neo4j (from the Aura credentials file)
NEO4J_URI=neo4j+s://xxxxxxxx.databases.neo4j.io
NEO4J_USERNAME=your-username
NEO4J_PASSWORD=your-password
NEO4J_DATABASE=your-database

# Gemini (from https://aistudio.google.com/apikey)
GOOGLE_API_KEY=your-key
GEMINI_MODEL=gemini-3.5-flash-lite
```

### 3. Start Neo4j and load the graph

Create a free Neo4j Aura instance (or use Docker); see `graph_db/README_graph_db.md`. Then:

```bash
python graph_db/test_connection.py      # should print "Connected"
python graph_db/load_graph.py           # loads 7,043 customers, offers, segments and plans
```

### 4. Build the policy database

```bash
python Vector_Db/build_vectordb.py      # 32 chunks into chroma_store/
```

The first run downloads the embedding model (about 130 MB).

### 5. Check that Gemini works

```bash
python agent/test_llm.py                # plain answer + a tool request
python agent/test_tools.py              # the four tools, called directly
```

## Run the agent

```bash
python agent/graph.py "What is our discount policy for long-term customers?"
python agent/graph.py "Which offers can a month-to-month fiber customer get?"
python agent/graph.py "Customer 9305-CDSKC wants to cancel because the bill is too expensive. What should we do?"
```

Each run prints the iterations (tool, input, status), why it stopped, and the answer. Every iteration is appended to `logs/agent_log.jsonl`: iteration number, reasoning, action, tool input and tool output, plus the final answer.

From Python:

```python
from agent.graph import run_agent
result = run_agent("Which offers can a month-to-month fiber customer get?")
print(result["answer"], result["iterations"], result["stop_reason"])
```

## How the agent works

- **State** (`agent/state.py`): the conversation (`messages`), every tool call with its input and output (`tool_results`), the iteration count, the logs and the stop reason.
- **LLM node**: Gemini, with the four tools attached, reads the conversation and either requests tools or writes the final answer.
- **Tool node**: runs the requested tools, adds their results to the conversation, counts one iteration and logs it. An unknown tool or a bad argument becomes an error result, so Gemini can correct itself.
- **Conditional edges**: after the LLM node, tool calls go to the tool node, otherwise the run ends; after the tool node, the agent returns to the LLM node unless 5 iterations have run.
- **Wrap-up node**: after the 5th iteration, Gemini writes a final answer without tools, stating what was found and what is unresolved.
- **Errors never crash the agent**: every tool returns `{status, data, message}`, and a failed LLM call ends the run with a clear message.

**Prompt rules** (`agent/prompts.py`): use only tool results; ask the user when information is missing; never pass a risk level before `predict_churn` has returned it; recommend the offer that matches the customer's top risk factors and stated reason; present unverifiable policy conditions (unpaid balance over 60 days, an offer in the last 12 months) as conditions to confirm; cite document sources only for document facts; write "[customer name]" because the data has no names; never pressure the customer.

## Components

### ML model (`ML/`)

Telco Customer Churn dataset (7,043 customers, 26.5% churn). Logistic Regression, Random Forest and XGBoost were compared with 5-fold cross-validation; the best (Logistic Regression) was kept, with the decision threshold tuned on the training data (0.55). On the test set (1,409 customers) at that threshold: recall 74% (278 of 374 churners found), precision 52%, accuracy 75%. `predict_churn` returns the probability, the label, a risk level (low < 0.4, medium < 0.7, high) and the top 3 factors.

### Vector DB (`Vector_Db/`)

Five policy documents for the fictional Horizon Telecom, split at their headings into 32 chunks with metadata (`doc_type`, `offer_id`), embedded locally with `BAAI/bge-small-en-v1.5` and stored in ChromaDB. `search_policies` uses hybrid search (semantic similarity, BM25 keywords and exact offer ids, merged with Reciprocal Rank Fusion) and a relevance threshold, so off-topic questions return nothing. Message templates are returned only when requested.

### Graph DB (`graph_db/`)

Neo4j graph of 7,043 customers, 9 plans (contract + internet service), 6 segments, 6 offers and their eligibility requirements. `get_customer` returns a customer's fields ready for `predict_churn`; `get_eligible_offers` works for a customer, a plan or a segment, with an optional risk level.

## Test results

| Component | Tests | Result |
|---|---|---|
| Vector DB | `Vector_Db/test_vector_tool.py` | 21 passed, 3 failed (known weak spots, documented in its README) |
| Graph DB | `graph_db/test_graph_tool.py` | 41 passed, 0 failed, including all 20,934 customer-offer pairs recalculated independently |
| Agent | scenarios below | 8 of 9 scenarios verified, tool failure pending |

### Agent scenarios

| Scenario | Expected | Result |
|---|---|---|
| Policy question only | `search_policies` only, cites sources | Correct answer with sources |
| Plan question only | `get_eligible_offers` only, 1 iteration | 1 iteration, 6 offers with requirements |
| Full retention request (`9305-CDSKC`) | All four tools, about 3-4 iterations | 4 iterations: high risk (92%), Contract Upgrade + Auto-Pay Credit, terms cited, message drafted |
| Customer with missing fields | Asks for the missing fields | 0 iterations: listed the 15 missing fields and offered to look the customer up by id instead |
| Unknown customer id | Clear message, no crash | 1 iteration: `get_customer` error, asked the user to check the id |
| Question with no data (roaming) | Says nothing was found | 2 searches, then "The official documents do not cover international roaming plans." The vector search returned passages (a known weak spot), but the agent did not use them |
| Off-topic question (weather) | Declines without tools | 0 iterations: declined and explained what it can help with |
| Tool failure (Neo4j stopped) | Reports the failure, continues or states what is unresolved | pending |
| More than 5 iterations | Stops at 5, wrap-up answer | Observed: a run reached 5 iterations and the wrap-up node produced a complete answer |

## Known limitations

- The data has no column for some policy rules (unpaid balance over 60 days, a retention offer in the last 12 months, already on the highest speed tier). The agent lists them as conditions for the support agent to confirm.
- Short questions that sound like telecom topics (for example "Do you offer international roaming plans?") can pass the vector search threshold; the prompt tells the agent to say when the passages do not answer the question.
- The churn model's probabilities are not calibrated (it gives extra weight to churners), so more customers may be rated high risk than really are.
- If `offers.json` changes, rebuild both databases: `python Vector_Db/build_vectordb.py` and `python graph_db/load_graph.py`.

## Team

| Member | Part |
|---|---|
| 1 | ML churn model |
| 2 | Vector DB (ChromaDB policy search) |
| 3 | Graph DB (Neo4j offers) |
| 4 | Agent core (LangGraph) |
| 5 | Tool wrappers, prompts, logging and CLI |
| 6 | Integration, tests and documentation |