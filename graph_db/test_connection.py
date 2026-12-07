"""
test_connection.py - Graph DB tool, step 1 check

Checks that Python can reach your Neo4j database using the values in .env.

Run from the project folder:
    python Graph_Db/test_connection.py
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

# .env lives in the project folder, one level above Graph_Db/
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# Names as in the credentials file Neo4j Aura gives you
uri = os.getenv("NEO4J_URI")
user = os.getenv("NEO4J_USERNAME")
password = os.getenv("NEO4J_PASSWORD")
database = os.getenv("NEO4J_DATABASE") or "neo4j"

missing = [name for name, value in [("NEO4J_URI", uri), ("NEO4J_USERNAME", user),
                                     ("NEO4J_PASSWORD", password)] if not value]
if missing:
    raise SystemExit(f"Missing in .env: {', '.join(missing)}")

print(f"Connecting to {uri} as {user} ...")
try:
    with GraphDatabase.driver(uri, auth=(user, password)) as driver:
        driver.verify_connectivity()
        with driver.session(database=database) as session:
            count = session.run("MATCH (n) RETURN count(n) AS nodes").single()["nodes"]
    print(f"Connected. The database currently has {count} nodes.")
except Exception as exc:
    raise SystemExit(f"Connection failed: {exc}")