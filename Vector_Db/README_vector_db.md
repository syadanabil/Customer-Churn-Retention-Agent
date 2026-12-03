# Vector DB tool (ChromaDB) - Member 2

Searches Horizon Telecom's policy documents so the agent can answer *why* and *how* questions: discount rules, offer terms, service guidelines and message templates.

## Files

| Path | What it is |
|---|---|
| `Vector_Db/docs/` | 5 policy documents in Markdown (the knowledge base) |
| `Vector_Db/build_vectordb.py` | Chunks the documents, embeds them and saves them to ChromaDB |
| `Vector_Db/vector_tool.py` | `search_policies(...)`, the function the agent calls |
| `Vector_Db/test_vector_tool.py` | Validation, search and threshold-calibration tests |
| `Vector_Db/test_log_vector_tool.txt` | Saved test output |
| `chroma_store/` | The saved ChromaDB database (created by the build script) |
| `offers.json` | Shared offer ids (with members 3 and 6) |

## Setup and run

```bash
pip install -r requirements.txt          # includes chromadb and sentence-transformers
python Vector_Db/build_vectordb.py       # first run downloads the embedding model (~130 MB)
python Vector_Db/test_vector_tool.py     # run the tests
python Vector_Db/vector_tool.py "Can a customer combine two discounts?"
```

No server, account or API key is needed: ChromaDB runs inside Python and stores its data in `chroma_store/`. Re-run `build_vectordb.py` after editing any document; it rebuilds the collection from scratch.

## How it works

1. **Documents.** Each Markdown file starts with a header giving its `doc_type`. Sections about one offer have the offer id in the heading, e.g. `## [OFF_LOYALTY_15] Loyalty Discount 15%`.
2. **Chunking.** Documents are split at each `##` heading, so every chunk is one complete topic (32 chunks, about 35-230 tokens each). The document title and section name are added to the top of each chunk for context. Sections longer than about 500 tokens would be split by paragraph.
3. **Metadata per chunk:** `source`, `doc_type`, `title`, `section`, `offer_id` (`general` if the section is not about one offer), `chunk_index`.
4. **Embeddings.** `BAAI/bge-small-en-v1.5` via `sentence-transformers`, running locally. It reads up to 512 tokens per chunk (the common `all-MiniLM-L6-v2` stops at 256), and vectors are normalized for cosine similarity.
5. **Hybrid search.** Each query is scored three ways and the rankings are merged with Reciprocal Rank Fusion:
   - semantic similarity (embeddings),
   - keyword relevance (BM25), which helps with exact terms such as "electronic check",
   - exact offer match: if the query names an offer id, the chunks about that offer rank first.
6. **Templates only on request.** Message templates are written in a chatty, customer-facing voice, so they slightly match almost any casual question. A plain search leaves them out. They are searched only when `doc_type="message_template"` or an `offer_id` is given.
7. **Relevance threshold.** A chunk is returned only if its similarity is at least `MIN_SIMILARITY = 0.55`, or it belongs to an offer the query names or filters on. Clearly off-topic questions therefore return an empty list instead of random policy text (see the known weak spots below).

## The function

```python
search_policies(query, k=3, doc_type=None, offer_id=None)
```

| Argument | Description |
|---|---|
| `query` | Question or keywords (required, max 1000 characters) |
| `k` | Number of passages, 1-10 (default 3) |
| `doc_type` | Optional filter: `retention_policy`, `discount_rules`, `service_guidelines`, `offer_description`, `message_template` |
| `offer_id` | Optional filter, e.g. `"OFF_LOYALTY_15"` (checked against `offers.json`) |

Message templates are only returned when `doc_type="message_template"` or an `offer_id` is given.

Returns:

```json
{
  "status": "ok",
  "data": [
    {"text": "...", "source": "02_discount_rules.md > Discounts for long-term customers",
     "offer_id": "general", "doc_type": "discount_rules",
     "section": "Discounts for long-term customers", "score": 0.793}
  ],
  "message": "Found 3 relevant passage(s)."
}
```

- `text`, `source` and `offer_id` follow the team contract; `doc_type`, `section` and `score` are extra fields.
- Nothing relevant found: `status: "ok"`, `data: []`, and a message saying so. This is not an error.
- Invalid input or a missing database: `status: "error"` with a clear message. Errors are returned, never raised.

**Typical agent calls:**
- Policy question: `search_policies("discount policy for long-term customers")`
- Terms of an offer from Neo4j: `search_policies("terms and eligibility", offer_id="OFF_LOYALTY_15")`
- Message to send the customer: `search_policies("message template", doc_type="message_template", offer_id="OFF_LOYALTY_15")`

## Agreements with other members

| With | Agreement |
|---|---|
| Members 3 and 6 | Offer ids and names come from the shared `offers.json`. The tool rejects an `offer_id` that is not in it. |
| Member 1 | The documents define churn risk as low < 0.4, medium 0.4-0.7, high >= 0.7. `predict_churn` should use the same cut-offs (ideally returning a `risk_level` field). If they change, update `01_retention_policy.md`, `02_discount_rules.md` and `offers.json`, then rebuild. |
| Members 4 and 5 | The tool description should mention the `doc_type` and `offer_id` filters, and that a template needs `doc_type="message_template"` or an `offer_id`. The system prompt must tell the LLM to use only what the returned passages actually say (see the known weak spots below). |

## Test results

Result: **21 passed, 3 failed**. The full output is saved in `Vector_Db/test_log_vector_tool.txt`.

| Check | Result |
|---|---|
| Input validation (6 cases) | All pass |
| Relevant questions (9): correct section ranked first | All pass, similarity 0.593-0.824 |
| Clearly off-topic questions (3) return nothing | All pass, similarity 0.390-0.415 |
| Near-miss questions (6) return nothing | 3 of 6 pass |

The lowest relevant score (0.593, "eligibility requirements") comes from a search filtered by `offer_id`, where chunks of the requested offer are always kept. The lowest relevant score decided by the threshold is 0.638.

Re-run `test_vector_tool.py` after any change to the documents or settings.

## Known weak spots

These questions are not answered in the documents but still return passages:

| Question | Best similarity | Top result |
|---|---|---|
| Do you offer international roaming plans? | 0.636 | `04_offer_descriptions.md > Introduction` |
| Do you have internet?? | 0.601 | `[OFF_TECH_SUPPORT_FREE] Free Tech Support Add-on` |
| can i buy mobile? | 0.565 | `03_service_guidelines.md > Handling common reasons for leaving` |

Short, casual questions that sound like telecom topics score above the 0.55 threshold. None of the returned passages answers them, so the agent must not build an answer from them: the system prompt tells the LLM to use only what the passages actually say. Member 6 should include these questions in the "no data" agent test.

**Possible improvements, measured but not applied yet:**
1. Raise `MIN_SIMILARITY` to about 0.62. It would reject "internet" and "mobile" while keeping every relevant test question (lowest threshold-decided score 0.638).
2. Remove the 20-word introduction chunk of `04_offer_descriptions.md`, which contains no policy and is the top match for "roaming".
3. Add a cross-encoder reranker if the weak spots still cause wrong agent answers.
4. Build a larger labelled evaluation set with separate dev and test questions. The threshold was calibrated on the same questions used for testing, so these results are likely better than performance on new questions.
