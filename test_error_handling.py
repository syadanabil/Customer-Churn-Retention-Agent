"""Error-handling tests. Tests 1-5 need no database; 6-7 need Neo4j running."""
from graph_db.graph_tool import get_eligible_offers


def is_error(r):
    return r["status"] == "error" and r["message"] and r["data"] == []


# 1. Invalid risk level
assert is_error(get_eligible_offers("7892-POOKP", "very_high"))
print("Test 1 - Invalid risk level: PASSED")

# 2. Empty customer ID
assert is_error(get_eligible_offers("", "high"))
print("Test 2 - Empty customer ID: PASSED")

# 3. Invalid risk type
assert is_error(get_eligible_offers("7892-POOKP", 123))
print("Test 3 - Invalid risk type: PASSED")

# 4. Missing risk level in customer mode
assert is_error(get_eligible_offers("7892-POOKP"))
print("Test 4 - Missing risk level: PASSED")

# 5. No input / mixed modes / bad plan values
assert is_error(get_eligible_offers())
assert is_error(get_eligible_offers("7892-POOKP", "high", contract="Two year"))
assert is_error(get_eligible_offers(contract="Weekly"))
assert is_error(get_eligible_offers(segments=["SEG_DOES_NOT_EXIST"]))
print("Test 5 - Missing / mixed / invalid plan input: PASSED")

# 6. Unknown customer (needs Neo4j): clear error, not an empty ok
r = get_eligible_offers("INVALID_CUSTOMER", "high")
assert r["status"] == "error" and r.get("error_type") == "customer_not_found", r
assert "not found" in r["message"].lower()
print("Test 6 - Unknown customer: PASSED")

# 7. Missing .env configuration returns an error instead of raising
import graph_db.graph_tool as gt
saved = gt.URI
gt.URI = None
try:
    r = get_eligible_offers("7892-POOKP", "high")
    assert r["status"] == "error" and "configuration" in r["message"].lower(), r
finally:
    gt.URI = saved
print("Test 7 - Missing configuration: PASSED")

print("\n========== ALL ERROR TESTS PASSED ==========")
