
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from neo4j import GraphDatabase

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
OFFERS_PATH = Path(__file__).resolve().parent / "data" / "offers.json"

# Load environment variables
load_dotenv(PROJECT_ROOT / ".env")

URI = os.getenv("NEO4J_URI")
USERNAME = os.getenv("NEO4J_USERNAME")
PASSWORD = os.getenv("NEO4J_PASSWORD")
DATABASE = os.getenv("NEO4J_DATABASE")

# Read offers
with open(OFFERS_PATH, "r", encoding="utf-8") as file:
    offers = json.load(file)

driver = GraphDatabase.driver(
    URI,
    auth=(USERNAME, PASSWORD)
)

def create_offers(tx, offers):

    tx.run("""
        UNWIND $offers AS offer

        MERGE (o:Offer {offer_id: offer.offer_id})
        SET o += offer

        WITH o, offer

        MERGE (s:Segment {segment_id: offer.target_segment})
        MERGE (o)-[:TARGETS]->(s)
    """, offers=offers)


try:
    with driver.session(database=DATABASE) as session:
        session.execute_write(create_offers, offers)

    print(f"Successfully loaded {len(offers)} offers!")

except Exception as e:
    print("Error loading offers:", e)

finally:
    driver.close()
