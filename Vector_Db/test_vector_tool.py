"""
test_vector_tool.py - Member 2 (Vector DB tool)

Run after building the database:
    python vector_db/test_vector_tool.py

Part 1 checks input validation (no database needed).
Part 2 runs real searches and checks the expected source is found.
Part 3 prints similarity scores so MIN_SIMILARITY in vector_tool.py can be
calibrated: relevant questions should score above it, unrelated ones below.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vector_tool as vt  # noqa: E402

passed = failed = 0


def check(name, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}  {detail}")


def part1_validation():
    print("\nPart 1: input validation")
    for name, kwargs in [
        ("empty query", {"query": ""}),
        ("query not a string", {"query": 123}),
        ("k too large", {"query": "discount", "k": 50}),
        ("k not an integer", {"query": "discount", "k": "3"}),
        ("unknown doc_type", {"query": "discount", "doc_type": "faq"}),
        ("unknown offer_id", {"query": "discount", "offer_id": "OFF_FAKE"}),
    ]:
        result = vt.search_policies(**kwargs)
        check(name, result["status"] == "error" and result["data"] == [], result["message"])


# (question, filters, expected offer_id or section words in the top result)
SEARCH_CASES = [
    ("What is our discount policy for long-term customers?", {}, "long-term"),
    ("What are the terms of OFF_AUTOPAY_CREDIT?", {}, "OFF_AUTOPAY_CREDIT"),
    ("Can a customer combine two discounts?", {}, "Limits on retention offers"),
    ("early termination fee if they cancel after upgrading contract", {}, "contract"),
    ("message to present the loyalty discount", {"doc_type": "message_template"}, "OFF_LOYALTY_15"),
    ("eligibility requirements", {"offer_id": "OFF_FIBER_SPEED"}, "OFF_FIBER_SPEED"),
    ("What should I do if the customer's contract type is unknown?", {}, "missing"),
    # The general guideline (line test first, then the right offer) is the
    # correct top answer here, not one specific offer
    ("customer complains internet is slow", {}, "reasons for leaving"),
    ("Which offer helps a fiber customer with slow speeds?", {}, "OFF_FIBER_SPEED"),
]

UNRELATED = [
    # clearly off-topic
    "What is the weather in Cairo tomorrow?",
    "Who won the football match yesterday?",
    "Give me a recipe for chocolate cake",
    # near misses: sound like telecom questions but the documents do not cover them
    "What are your store opening hours?",
    "How do I change my Wi-Fi password?",
    "How much does the new iPhone cost?",
    "Do you offer international roaming plans?",
    # found by trying the tool by hand
    "can i buy mobile?",
    "Do you have internet??",
]


def part2_search():
    print("\nPart 2: search results")
    for question, filters, expected in SEARCH_CASES:
        result = vt.search_policies(question, k=3, **filters)
        if result["status"] != "ok":
            check(question, False, result["message"])
            continue
        top = result["data"][0] if result["data"] else {}
        found = expected.lower() in (top.get("source", "") + top.get("offer_id", "")).lower()
        check(question, found, f"top result: {top.get('source')} ({top.get('score')})")

    for question in UNRELATED:
        result = vt.search_policies(question)
        check(f"no answer: {question}", result["status"] == "ok" and result["data"] == [],
              f"got {[d['source'] for d in result['data']]}")


def part3_calibration():
    print(f"\nPart 3: best similarity per question (current MIN_SIMILARITY = {vt.MIN_SIMILARITY})")
    print("  (each question searched with its own filters, like search_policies does)")
    vt._load()
    cases = [("relevant", q, f) for q, f, _ in SEARCH_CASES] + [("unrelated", q, {}) for q in UNRELATED]
    for label, q, filters in cases:
        stored = vt._collection.get(where=vt.build_where(**filters), include=["embeddings"])
        vec = vt._model.encode(vt.QUERY_PREFIX + q, normalize_embeddings=True)
        best = float((vt.np.asarray(stored["embeddings"]) @ vec).max())
        print(f"  {label:<9} {best:.3f}  {q}")
    print("  -> set MIN_SIMILARITY between the lowest 'relevant' and highest 'unrelated' score.")


if __name__ == "__main__":
    part1_validation()
    if "--validation-only" not in sys.argv:
        part2_search()
        part3_calibration()
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)