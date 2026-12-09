# Customer-Churn-Retention-Agent

An Agentic AI application for customer churn prediction and personalized retention strategies using LangGraph, Machine Learning, ChromaDB, and Neo4j.

A support worker types a request such as *"Customer 9305-CDSKC wants to cancel because the bill is too expensive. What should we do?"*. The agent decides by itself which tools to call, in what order and when to stop (at most 5 iterations), and answers using only the tools' results: the customer's churn risk and why, the best eligible offer, its terms with sources, the conditions to confirm, and a message to send.

## Architecture

![LangGraph workflow and tool connections](docs/workflow.png)

The LLM node picks the next action. The tool node runs the chosen tools, counts one iteration, logs it and returns each tool's JSON result to the LLM, which then calls another tool, asks the user for missing information, or gives the final answer. After the 5th iteration the graph goes to the wrap-up node, which answers with what was found, what is unresolved and the next steps.

The same graph as built in `agent/graph.py` (nodes and conditional edges):

```mermaid
flowchart LR
    START([START]) --> llm
    llm -- tool calls --> tools
    llm -- no tool calls --> END([END])
    tools -- iterations < 5 --> llm
    tools -- iterations = 5 --> wrap_up
    wrap_up --> END
```

The agent has four tools, built on three independent components:

| Tool | Component | Answers |
|---|---|---|
| `get_customer` | Neo4j graph | Who is this customer? (their fields, plan, segments) |
| `predict_churn` | ML model | How risky? (probability, risk level, top factors) |
| `get_eligible_offers` | Neo4j graph | Which offers can they get? |
| `search_policies` | ChromaDB | What do the policies say? (terms, rules, message templates) |

Every tool returns `{status, data, message}` with status `ok` or `error`. Errors are returned, never raised, so the agent can recover.

**The graph decides who an offer is *for*; the model decides who *needs* it.** For example, customer `8091-TTVAX` (58 months) qualifies for 4 offers by their data, but the model predicts 37.6% (low risk), so only one remains.

## Project structure

```
agent/                 LangGraph agent
  graph.py               nodes, conditional edges, run_agent()
  state.py               the state and MAX_ITERATIONS = 5
  tools.py               the four tools the agent can call
  prompts.py             system prompt and wrap-up prompt
  logger.py              per-iteration JSONL logging
cli.py                 command-line chat with the agent
ML/                    churn model: data preparation, training, predict_churn, tests
  data/Telco-Customer-Churn.csv
graph_db/              Neo4j graph: loader, graph tool, tests
Vector_Db/             policy documents, ChromaDB builder, search tool, tests
chroma_store/          saved ChromaDB database
offers.json            offers, segments and rules shared by the graph and the policy documents
tests/                 tool tests, offline graph tests, agent scenarios, sample customers
logs/                  test logs and scenario results (agent_log.jsonl for manual runs)
docs/                  architecture diagram
requirements.txt       pinned library versions
```

Each component has its own README with details: `ML/README_ML.md`, `Vector_Db/README_vector_db.md`, `graph_db/README_graph_db.md`.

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

If you use the team's shared Aura instance, the graph is already loaded; skip `load_graph.py`.

### 4. The policy database

`chroma_store/` is included, so this step is only needed after changing the documents or `offers.json`:

```bash
python Vector_Db/build_vectordb.py      # 32 chunks into chroma_store/
```

The first run of anything that searches the policies downloads the embedding model (about 130 MB).

### 5. Check that everything works

```bash
python agent/test_llm.py                # Gemini: plain answer + a tool request
python agent/test_tools.py              # the four tools, called directly
```

## Run the agent

**Chat** (remembers the conversation, so you can answer the agent's questions, e.g. missing customer fields):

```bash
python cli.py
```

Commands: `/new` starts a new conversation, `/help` shows examples, `/quit` exits.

**One question:**

```bash
python cli.py "What is our discount policy for long-term customers?"
python agent/graph.py "Customer 9305-CDSKC wants to cancel because the bill is too expensive. What should we do?"
```

Each run prints the iterations (tool, input, status), why it stopped, and the answer. Every iteration is appended to `logs/agent_log.jsonl`: iteration number, reasoning, action, tool input and tool output, plus the final answer and the stop reason.

From Python:

```python
from agent.graph import run_agent
result = run_agent("Which offers can a month-to-month fiber customer get?")
print(result["answer"], result["iterations"], result["stop_reason"])
```

## How the agent works

- **State** (`agent/state.py`): the conversation (`messages`), every tool call with its input and output (`tool_results`), the iteration count, the logs and the stop reason.
- **LLM node**: Gemini, with the four tools attached, reads the conversation and either requests tools or writes the final answer.
- **Tool node**: runs all tools requested in one round (one round = one iteration), adds their results to the conversation and logs them. An unknown tool or an invalid argument becomes an error result, so Gemini can correct itself.
- **Conditional edges**: after the LLM node, tool calls go to the tool node, otherwise the run ends; after the tool node, the agent returns to the LLM node unless 5 iterations have run.
- **Wrap-up node**: after the 5th iteration, Gemini answers without tools under three headings: what was found, what is unresolved, next steps. If that call fails, the answer is built from the tool results.
- **Errors never crash the agent**: tool errors come back as results, and a failed LLM call ends the run with a clear message.
- **Conversation memory** (`cli.py`): each turn passes the previous messages to `run_agent(..., history=...)`; the 5-iteration limit counts per request.

**Prompt rules** (`agent/prompts.py`):
- **Scope**: use only the tools the request needs (a policy question: `search_policies` only; "predict churn": the risk only, also after the user supplies missing fields). Company questions are searched before answering; clearly unrelated requests (weather) use no tools.
- **Budget and order**: about 4 iterations for a full retention request; independent calls in the same round; a value that depends on another tool (the risk level for `get_eligible_offers`) only after that tool has returned.
- **Missing or invalid input**: ask for exactly what is missing; never fill in a field.
- **Tool errors**: retry once only if the input can be corrected; otherwise continue with what still works and say what is unresolved.
- **Grounding**: every fact comes from a tool result and is labelled (churn model, customer record, offer graph, or the document source). Business rules such as which offers can be combined are **not** in the prompt: the agent fetches them from the retention policy and cites them, and lists conditions it cannot check (unpaid balance over 60 days, an offer in the last 12 months) as conditions to confirm.
- Write "[customer name]" in messages (the data has no names); never pressure the customer.

## Components

### ML model (`ML/`)

Telco Customer Churn dataset (7,043 customers, 26.5% churn). Logistic Regression, Random Forest and XGBoost were compared with 5-fold cross-validation; the best (Logistic Regression) was kept, with the decision threshold tuned on the training data (0.55). On the test set (1,409 customers) at that threshold: recall 74% (278 of 374 churners found), precision 52%, accuracy 75%. `predict_churn` returns the probability, the label, a risk level (low < 0.4, medium < 0.7, high) and the top 3 factors.

### Vector DB (`Vector_Db/`)

Five policy documents for the fictional Horizon Telecom, split at their headings into 32 chunks with metadata (`doc_type`, `offer_id`), embedded locally with `BAAI/bge-small-en-v1.5` and stored in ChromaDB. `search_policies` uses hybrid search (semantic similarity, BM25 keywords and exact offer ids, merged with Reciprocal Rank Fusion) and a relevance threshold, so off-topic questions return nothing. Message templates are returned only when requested.

### Graph DB (`graph_db/`)

Neo4j graph of 7,043 customers, 9 plans (contract + internet service), 6 segments, 6 offers and their eligibility requirements. `get_customer` returns a customer's fields ready for `predict_churn`; `get_eligible_offers` works for a customer, a plan or a segment, with an optional risk level.

## Testing

Tests run at three levels, from each component alone up to the full agent with Gemini. Test data: `tests/sample_customers.json` holds one customer per risk level plus an unknown id, with the expected risk and offers calculated independently (the model, plus the rules in `offers.json` applied to the CSV).

| Level | Command | Needs | Result | Log |
|---|---|---|---|---|
| ML component | `cd ML` then `python -m pytest` | model (`pip install pytest`) | 7 passed | — |
| Vector DB component | `python Vector_Db/test_vector_tool.py` | ChromaDB | 21 passed, 3 failed (known weak spots) | `Vector_Db/test_log_vector_tool.txt` |
| Graph DB component | `python graph_db/test_graph_tool.py` | Neo4j | 41 passed, including all 20,934 customer-offer pairs | `graph_db/test_log_graph_tool.txt` |
| **Agent tools, independently** | `python tests/test_tools.py` | Neo4j, ChromaDB, model | **32 passed, 0 failed** | `logs/test_tools_log.txt` |
| **Agent graph, fake LLM** | `python tests/test_graph_offline.py` | nothing external | **33 passed, 0 failed** | `logs/test_graph_offline_log.txt` |
| **Agent scenarios, real Gemini** | `python tests/test_agent_scenarios.py` | everything | **42 passed, 0 failed** | `logs/scenarios/*.jsonl`, `logs/scenario_results.md` |

- **Tool tests** call the four tools exactly as the agent's tool node does, and check the three sample customers' risk levels and exact eligible offers, plus error cases (unknown id, missing fields, invalid values, bad arguments, an off-topic search).
- **Offline graph tests** replace Gemini with a scripted fake LLM, so behaviour that is hard to cause on purpose is tested the same way every time: the 5-iteration cap and the wrap-up, several tool calls in one round counting as one iteration, an unknown tool, invalid input, a crashing tool, Neo4j down, the LLM failing, the log file and the conversation history.
- **Scenario tests** run the plan's test plan through the real agent. Each scenario's full log is saved, and `logs/scenario_results.md` shows every request, tool call, check and answer.

### Agent scenarios

| Scenario | Expected | Result |
|---|---|---|
| Policy question only | `search_policies` only, cites sources | 1 iteration, answer with sources |
| Graph question only | `get_eligible_offers` only | 1 iteration, every offer in the answer came from the graph |
| Full retention request (`9305-CDSKC`, high risk) | All four tools, about 3-4 iterations | 4 iterations: risk 92% (high), risk level passed to the graph only after the prediction, offers from the graph, limits cited from `01_retention_policy.md`, message with "[customer name]" |
| Full retention request (`0178-SZBHO`, medium risk) | Risk changes the allowed offers | Medium risk, exactly the 5 expected offers; the High-Value package (needs high risk) not offered |
| Customer with missing fields | Asks instead of guessing | Asked for the missing fields; no prediction made |
| Missing fields, then answered (two turns) | Continues the original request | Turn 2: `predict_churn` only, with tenure and contract kept from turn 1 |
| Unknown customer id | Clear message, no crash | 1 iteration: `get_customer` error, asked to check the id |
| Tool failure (Neo4j unreachable, simulated) | Reports the failure, continues | Graph tools returned "not available"; the agent reported it, still searched the policies, and made no prediction without data |
| Request needing more than 5 iterations | Stops at 5, wrap-up | 5 iterations, stopped with `iteration_limit`, wrap-up listed what was unresolved |
| Question with no data (roaming) | Says nothing was found | Searched, then "The documents do not cover international roaming plans." |
| Off-topic (weather) | No tools | 0 iterations, explained what it can help with |

Gemini does not answer the same way every time, so the scenarios were run several times while tuning the prompt; the saved logs are from the final full run. The iteration cap cannot be forced with a real LLM (a model that batches its calls well may finish in 4); the offline test proves the cap deterministically.

## Known limitations

- The data has no column for some policy rules (unpaid balance over 60 days, a retention offer in the last 12 months, already on the highest speed tier). The agent lists them as conditions for the support agent to confirm.
- Short questions that sound like telecom topics (for example "Do you offer international roaming plans?") can pass the vector search threshold. The agent says when the passages do not answer the question.
- A search for "eligibility" in the retention policy returns the "When information is missing" section rather than "Limits on retention offers"; the prompt therefore searches with the query "limits on retention offers".
- The churn model's probabilities are not calibrated (it gives extra weight to churners), so more customers may be rated high risk than really are.
- If `offers.json` changes, rebuild both databases: `python Vector_Db/build_vectordb.py` and `python graph_db/load_graph.py`, then recalculate `tests/sample_customers.json`.
- ChromaDB writes to the files in `chroma_store/` whenever the agent runs. Do not commit those changes unless the database was rebuilt on purpose.

## Team

| Member | Part |
|---|---|
| 1 | ML churn model |
| 2 | Vector DB (ChromaDB policy search) |
| 3 | Graph DB (Neo4j offers) |
| 4 | Agent core (LangGraph) |
| 5 | Tool wrappers, prompts, logging and CLI |
| 6 | Integration, tests and documentation |