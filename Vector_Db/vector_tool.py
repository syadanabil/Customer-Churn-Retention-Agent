"""
vector_tool.py - Member 2 (Vector DB tool)

search_policies(query, k=3, doc_type=None, offer_id=None) searches the
Horizon Telecom policy documents stored in ChromaDB.

How a search works (hybrid search):
  1. Semantic search: the query is embedded with the same model used to build
     the database, and every chunk gets a cosine similarity score.
  2. Keyword search: every chunk also gets a BM25 score, which rewards exact
     words such as offer ids ("OFF_AUTOPAY_CREDIT") or "electronic check".
  3. If the query names an offer id, the chunks about that offer (by their
     offer_id metadata) form a third ranking.
     The rankings are merged with Reciprocal Rank Fusion (RRF).
  4. Chunks that are not relevant enough are dropped, so a question with no
     answer in the documents returns an empty list instead of random text.

Every call returns a dict {status, data, message}. Errors are returned,
never raised, so the agent can recover.
"""

import json
import math
import re
from collections import Counter
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent
CHROMA_DIR = BASE_DIR.parent / "chroma_store"
OFFERS_FILE = BASE_DIR.parent / "offers.json"
COLLECTION_NAME = "horizon_policies"

# bge models work best when the *query* (not the documents) has this prefix
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

DOC_TYPES = {"retention_policy", "discount_rules", "service_guidelines",
             "offer_description", "message_template"}
MAX_K = 10
RRF_K = 60  # standard constant for Reciprocal Rank Fusion

# A chunk is kept if its semantic similarity is at least MIN_SIMILARITY
# (or it belongs to an offer the query names or filters on).
# Calibrated with test_vector_tool.py on BAAI/bge-small-en-v1.5:
# relevant questions scored 0.632-0.830, off-topic ones 0.392-0.546.
MIN_SIMILARITY = 0.55

_model = None
_collection = None


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
def _ok(data, message):
    return {"status": "ok", "data": data, "message": message}


def _error(message):
    return {"status": "error", "data": [], "message": message}


# ---------------------------------------------------------------------------
# Keyword search (BM25) - written by hand, no extra library needed
# ---------------------------------------------------------------------------
STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "is", "are",
    "be", "with", "what", "which", "who", "how", "do", "does", "our", "we",
    "can", "i", "it", "this", "that", "they", "their", "by", "at", "as", "from",
}


def tokenize(text):
    """Lowercase words; keeps offer ids like off_loyalty_15 as one token."""
    return [t for t in re.findall(r"[a-z0-9_]+", text.lower()) if t not in STOPWORDS]


def bm25_scores(query, documents, k1=1.5, b=0.75):
    """Return one BM25 score per document for the query."""
    docs_tokens = [tokenize(d) for d in documents]
    n_docs = len(docs_tokens)
    avg_len = sum(len(t) for t in docs_tokens) / max(n_docs, 1)
    doc_freq = Counter()
    for tokens in docs_tokens:
        doc_freq.update(set(tokens))

    scores = []
    query_tokens = tokenize(query)
    for tokens in docs_tokens:
        counts = Counter(tokens)
        score = 0.0
        for term in query_tokens:
            if term not in counts:
                continue
            idf = math.log(1 + (n_docs - doc_freq[term] + 0.5) / (doc_freq[term] + 0.5))
            tf = counts[term]
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * len(tokens) / avg_len))
        scores.append(score)
    return scores


def rrf_merge(*rankings):
    """Reciprocal Rank Fusion: each ranking is a list of indices, best first.
    Returns {index: fused score}."""
    fused = Counter()
    for ranking in rankings:
        for rank, idx in enumerate(ranking):
            fused[idx] += 1.0 / (RRF_K + rank + 1)
    return fused


# ---------------------------------------------------------------------------
# Loading the database and model (once, on first call)
# ---------------------------------------------------------------------------
def _load():
    global _model, _collection
    if _collection is not None:
        return
    import chromadb
    from sentence_transformers import SentenceTransformer

    if not CHROMA_DIR.exists():
        raise FileNotFoundError(
            f"ChromaDB folder not found at {CHROMA_DIR}. Run: python vector_db/build_vectordb.py")
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_collection(COLLECTION_NAME)
    # Use exactly the model the database was built with
    model_name = (collection.metadata or {}).get("embedding_model", "BAAI/bge-small-en-v1.5")
    _model = SentenceTransformer(model_name)
    _collection = collection


def _known_offer_ids():
    try:
        return {o["offer_id"] for o in json.loads(OFFERS_FILE.read_text())["offers"]}
    except Exception:
        return None  # offers.json missing: skip this check


def _validate(query, k, doc_type, offer_id):
    if not isinstance(query, str) or not query.strip():
        return "query must be a non-empty string."
    if len(query) > 1000:
        return "query is too long (max 1000 characters)."
    if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= MAX_K:
        return f"k must be an integer between 1 and {MAX_K}."
    if doc_type is not None and doc_type not in DOC_TYPES:
        return f"doc_type must be one of {sorted(DOC_TYPES)}."
    if offer_id is not None:
        known = _known_offer_ids()
        if known is not None and offer_id not in known:
            return f"Unknown offer_id '{offer_id}'. Known offer ids: {sorted(known)}."
    return None


def build_where(doc_type=None, offer_id=None):
    """ChromaDB metadata filter for a search.

    Message templates are written in a chatty, customer-facing voice, so they
    match almost any casual question a little ("Do you have internet?",
    "Do you offer roaming plans?"). The agent only needs a template when it
    writes the final message, and then it asks for one with doc_type or
    offer_id. So a plain search leaves templates out."""
    filters = []
    if doc_type:
        filters.append({"doc_type": doc_type})
    if offer_id:
        filters.append({"offer_id": offer_id})
    if not doc_type and not offer_id:
        filters.append({"doc_type": {"$ne": "message_template"}})
    return filters[0] if len(filters) == 1 else {"$and": filters}


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------
def search_policies(query, k=3, doc_type=None, offer_id=None):
    """Search the policy documents.

    Args:
        query: the question or keywords to search for.
        k: number of passages to return (1-10, default 3).
        doc_type: optional filter, one of retention_policy, discount_rules,
            service_guidelines, offer_description, message_template.
        offer_id: optional filter, e.g. "OFF_LOYALTY_15".
        Message templates are only searched when doc_type="message_template"
        or an offer_id is given.

    Returns:
        {"status": "ok"|"error",
         "data": [{"text", "source", "offer_id", "doc_type", "section", "score"}],
         "message": str}
    """
    problem = _validate(query, k, doc_type, offer_id)
    if problem:
        return _error(problem)

    try:
        _load()
    except Exception as exc:
        return _error(f"Vector database is not available: {exc}")

    try:
        where = build_where(doc_type, offer_id)

        # The collection is small, so we score every matching chunk.
        stored = _collection.get(where=where, include=["documents", "metadatas", "embeddings"])
        documents, metadatas = stored["documents"], stored["metadatas"]
        if not documents:
            return _ok([], "No policy passages match these filters.")

        query_vec = _model.encode(QUERY_PREFIX + query, normalize_embeddings=True)
        # Vectors are normalized, so the dot product is the cosine similarity
        similarities = (np.asarray(stored["embeddings"]) @ query_vec).tolist()
        keyword = bm25_scores(query, documents)

        semantic_rank = sorted(range(len(documents)), key=lambda i: -similarities[i])
        keyword_rank = [i for i in sorted(range(len(documents)), key=lambda i: -keyword[i])
                        if keyword[i] > 0]
        # If the query names an offer id, chunks *about* that offer
        # (metadata offer_id) form a third ranking and always count as relevant
        mentioned = set(re.findall(r"OFF_[A-Z0-9_]+", query.upper()))
        if offer_id:
            mentioned.add(offer_id)  # the caller asked for this offer explicitly
        offer_rank = [i for i in semantic_rank if metadatas[i]["offer_id"] in mentioned]
        fused = rrf_merge(semantic_rank, keyword_rank, offer_rank)

        # Relevance is decided by the semantic score only (or an explicitly
        # requested offer). BM25 changes the ranking, never the relevance:
        # for an off-topic query its best match is just a common word.
        def is_relevant(i):
            return metadatas[i]["offer_id"] in mentioned or similarities[i] >= MIN_SIMILARITY

        relevant = sorted((i for i in fused if is_relevant(i)), key=lambda i: -fused[i])

        results = [{
            "text": documents[i],
            "source": f"{metadatas[i]['source']} > {metadatas[i]['section']}",
            "offer_id": metadatas[i]["offer_id"],
            "doc_type": metadatas[i]["doc_type"],
            "section": metadatas[i]["section"],
            "score": round(similarities[i], 3),
        } for i in relevant[:k]]

        if not results:
            return _ok([], "No relevant policy information found for this query.")
        return _ok(results, f"Found {len(results)} relevant passage(s).")
    except Exception as exc:
        return _error(f"Policy search failed: {exc}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Try search_policies from the command line.",
        epilog='Example: python Vector_Db/vector_tool.py "message template" '
               '--doc-type message_template --offer-id OFF_LOYALTY_15')
    parser.add_argument("query", nargs="*", help="the question (put it in quotes)")
    parser.add_argument("-k", type=int, default=3, help="number of passages (1-10, default 3)")
    parser.add_argument("--doc-type", choices=sorted(DOC_TYPES), help="only search this document type")
    parser.add_argument("--offer-id", help="only search chunks about this offer, e.g. OFF_LOYALTY_15")
    parser.add_argument("--short", action="store_true", help="show source and score only, not the full text")
    parser.add_argument("-i", "--interactive", action="store_true",
                        help="keep asking questions; the model loads only once")
    args = parser.parse_args()

    def show(question):
        result = search_policies(question, k=args.k, doc_type=args.doc_type, offer_id=args.offer_id)
        if args.short:
            print(f"[{result['status']}] {result['message']}")
            for item in result["data"]:
                print(f"  {item['score']:.3f}  {item['source']}")
        else:
            print(json.dumps(result, indent=2))

    if args.interactive:
        print("Loading model and database ...")
        try:
            _load()
        except Exception as exc:
            raise SystemExit(f"Vector database is not available: {exc}")
        print("Type a question and press Enter. Empty line or 'exit' to quit.")
        while True:
            try:
                question = input("\nquestion> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not question or question.lower() in {"exit", "quit"}:
                break
            show(question)
    else:
        show(" ".join(args.query) or "What is our discount policy for long-term customers?")