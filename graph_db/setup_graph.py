
import os
from pathlib import Path
from dotenv import load_dotenv
from neo4j import GraphDatabase

# Load .env from the main project folder
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

URI = os.getenv("NEO4J_URI")
USERNAME = os.getenv("NEO4J_USERNAME")
PASSWORD = os.getenv("NEO4J_PASSWORD")
DATABASE = os.getenv("NEO4J_DATABASE")

# Create Neo4j driver
driver = GraphDatabase.driver(
    URI,
    auth=(USERNAME, PASSWORD)
)

# Unique constraints for graph nodes
constraints = [
    """
    CREATE CONSTRAINT customer_id_unique IF NOT EXISTS
    FOR (c:Customer)
    REQUIRE c.customerID IS UNIQUE
    """,
    """
    CREATE CONSTRAINT segment_id_unique IF NOT EXISTS
    FOR (s:Segment)
    REQUIRE s.segment_id IS UNIQUE
    """,
    """
    CREATE CONSTRAINT offer_id_unique IF NOT EXISTS
    FOR (o:Offer)
    REQUIRE o.offer_id IS UNIQUE
    """,
    """
    CREATE CONSTRAINT contract_name_unique IF NOT EXISTS
    FOR (c:Contract)
    REQUIRE c.name IS UNIQUE
    """,
    """
    CREATE CONSTRAINT internet_name_unique IF NOT EXISTS
    FOR (i:InternetService)
    REQUIRE i.name IS UNIQUE
    """
]

try:
    with driver.session(database=DATABASE) as session:

        for query in constraints:
            session.run(query)

        print("All constraints created successfully!")

except Exception as e:
    print("Error:", e)

finally:
    driver.close()
