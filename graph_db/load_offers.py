
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase


# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
OFFERS_PATH = PROJECT_ROOT / "offers.json"

# Load environment variables
load_dotenv(PROJECT_ROOT / ".env")

URI = os.getenv("NEO4J_URI")
USERNAME = os.getenv("NEO4J_USERNAME")
PASSWORD = os.getenv("NEO4J_PASSWORD")
DATABASE = os.getenv("NEO4J_DATABASE")


def load_contract():
    """Read and validate the shared offers contract."""

    if not OFFERS_PATH.exists():
        raise FileNotFoundError(
            f"Shared contract not found: {OFFERS_PATH}"
        )

    with open(OFFERS_PATH, "r", encoding="utf-8") as file:
        contract_data = json.load(file)

    if "offers" not in contract_data or "segments" not in contract_data:
        raise ValueError("Invalid shared contract structure.")

    return contract_data


def normalize_offer(offer):
    """Convert nested contract eligibility into Neo4j properties."""

    eligibility = offer.get("eligibility", {})
    original_type = offer.get("type")

    # Contract Upgrade is a discount for policy compatibility.
    offer_type = (
        "discount" if original_type == "contract" else original_type
    )

    normalized = {
        "offer_id": offer["offer_id"],
        "name": offer["name"],
        "offer_type": offer_type,
        "original_type": original_type,
        "value": offer.get("value", ""),
        "minimum_tenure": eligibility.get("min_tenure_months", 0),
        "minimum_monthly_charges": eligibility.get(
            "min_monthly_charges", 0
        ),
        "required_contract": eligibility.get("contract", []),
        "required_internet_service": eligibility.get(
            "internet_service", []
        ),
        "required_payment_method": eligibility.get(
            "payment_method", []
        ),
        "minimum_risk_level": eligibility.get(
            "min_churn_risk", "low"
        ),
        "target_segment": offer["target_segment"],
    }

    # Additional display information.
    offer_id = offer["offer_id"]

    details = {
        "OFF_LOYALTY_15": {
            "discount_percentage": 15,
            "duration_months": 6,
        },
        "OFF_CONTRACT_UPGRADE": {
            "discount_percentage": 20,
            "duration_months": 12,
        },
        "OFF_FIBER_SPEED": {
            "duration_months": 3,
        },
        "OFF_TECH_SUPPORT_FREE": {
            "duration_months": 6,
        },
        "OFF_AUTOPAY_CREDIT": {
            "credit_amount": 5,
        },
        "OFF_HIGH_VALUE_RETENTION": {
            "discount_percentage": 25,
            "duration_months": 12,
        },
    }

    normalized.update(details.get(offer_id, {}))

    return normalized


def create_offers(tx, offers, segments):
    """Create/update Offer nodes and their target relationships."""

    for segment in segments:
        tx.run(
            """
            MERGE (s:Segment {segment_id: $segment_id})
            SET s.name = $name,
                s.rule = $rule
            """,
            segment_id=segment["segment_id"],
            name=segment.get("name", ""),
            rule=segment.get("rule", ""),
        )

    tx.run(
        """
        UNWIND $offers AS offer

        MERGE (o:Offer {offer_id: offer.offer_id})
        SET o += offer

        WITH o, offer
        MERGE (s:Segment {segment_id: offer.target_segment})
        MERGE (o)-[:TARGETS]->(s)
        """,
        offers=offers,
    )


def main():
    if not all([URI, USERNAME, PASSWORD, DATABASE]):
        raise ValueError(
            "Missing Neo4j configuration. Check your local .env file."
        )

    contract_data = load_contract()

    offers = [
        normalize_offer(offer)
        for offer in contract_data["offers"]
    ]

    segments = contract_data["segments"]

    driver = GraphDatabase.driver(
        URI,
        auth=(USERNAME, PASSWORD)
    )

    try:
        with driver.session(database=DATABASE) as session:
            session.execute_write(
                create_offers,
                offers,
                segments
            )

        print(f"Successfully loaded {len(offers)} offers!")
        print(f"Loaded {len(segments)} segment definitions.")
        print(f"Contract version: {contract_data.get('version')}")

    finally:
        driver.close()


if __name__ == "__main__":
    main()
