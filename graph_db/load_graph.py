
import pandas as pd
import os
from pathlib import Path
from dotenv import load_dotenv
from neo4j import GraphDatabase

# =====================================
# 1. Load environment variables
# =====================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

URI = os.getenv("NEO4J_URI")
USERNAME = os.getenv("NEO4J_USERNAME")
PASSWORD = os.getenv("NEO4J_PASSWORD")
DATABASE = os.getenv("NEO4J_DATABASE")

PROJECT_ROOT = Path(__file__).resolve().parent.parent

CSV_PATH = (
    PROJECT_ROOT
    / "ML"
    / "data"
    / "Telco-Customer-Churn.csv"
)
# =====================================
# 2. Read and prepare the dataset
# =====================================

df = pd.read_csv(CSV_PATH)

# Remove spaces from column names and text values
df.columns = df.columns.str.strip()

for column in df.select_dtypes(include="object").columns:
    df[column] = df[column].str.strip()

# Convert numeric columns
df["tenure"] = pd.to_numeric(df["tenure"], errors="coerce")
df["MonthlyCharges"] = pd.to_numeric(
    df["MonthlyCharges"], errors="coerce"
)
df["TotalCharges"] = pd.to_numeric(
    df["TotalCharges"], errors="coerce"
)

# Remove rows without a customer ID
df = df.dropna(subset=["customerID"])

print("Dataset loaded:", df.shape)

# =====================================
# 3. Define customer segments
# =====================================

SEGMENTS = {
    "SEG_LONG_TENURE": "Customers with at least 12 months tenure",
    "SEG_HIGH_VALUE": "Customers with at least 24 months tenure and monthly charges >= 80",
    "SEG_FIBER": "Customers using Fiber optic internet",
    "SEG_NO_SUPPORT": "Customers with Tech Support = No",
    "SEG_MANUAL_PAY": "Customers paying by Electronic check or Mailed check",
    "SEG_MONTH_TO_MONTH": "Customers with Month-to-month contracts"
}


def get_customer_segments(row):

    segments = []

    if row["tenure"] >= 12:
        segments.append("SEG_LONG_TENURE")

    if row["tenure"] >= 24 and row["MonthlyCharges"] >= 80:
        segments.append("SEG_HIGH_VALUE")

    if row["Contract"] == "Month-to-month":
        segments.append("SEG_MONTH_TO_MONTH")

    if row["InternetService"] == "Fiber optic":
        segments.append("SEG_FIBER")

    if row["TechSupport"] == "No":
        segments.append("SEG_NO_SUPPORT")

    if row["PaymentMethod"] in [
        "Electronic check",
        "Mailed check"
    ]:
        segments.append("SEG_MANUAL_PAY")

    return segments


# =====================================
# 4. Convert rows to Neo4j records
# =====================================

def clean_value(value):

    if pd.isna(value):
        return None

    if hasattr(value, "item"):
        return value.item()

    return value


customers = []

for _, row in df.iterrows():

    properties = {
        column: clean_value(value)
        for column, value in row.items()
    }

    customers.append({
        "customerID": properties["customerID"],
        "properties": properties,
        "segments": get_customer_segments(row),
        "contract": properties.get("Contract"),
        "internet": properties.get("InternetService")
    })


# =====================================
# 5. Connect to Neo4j
# =====================================

driver = GraphDatabase.driver(
    URI,
    auth=(USERNAME, PASSWORD)
)


# =====================================
# 6. Load customers and relationships
# =====================================

def load_customers(tx, batch):

    # Create Customer nodes
    tx.run("""
        UNWIND $customers AS row

        MERGE (c:Customer {customerID: row.customerID})
        SET c += row.properties
    """, customers=batch)

    # Create Contract and InternetService nodes
    tx.run("""
        UNWIND $customers AS row

        MATCH (c:Customer {customerID: row.customerID})

        FOREACH (_ IN CASE
            WHEN row.contract IS NULL THEN []
            ELSE [1]
        END |
            MERGE (p:Contract {name: row.contract})
            MERGE (c)-[:ON_CONTRACT]->(p)
        )

        FOREACH (_ IN CASE
            WHEN row.internet IS NULL THEN []
            ELSE [1]
        END |
            MERGE (i:InternetService {name: row.internet})
            MERGE (c)-[:USES_INTERNET]->(i)
        )
    """, customers=batch)

    # Create Segment nodes and relationships
    tx.run("""
        UNWIND $customers AS row

        MATCH (c:Customer {customerID: row.customerID})

        UNWIND row.segments AS segment_id

        MERGE (s:Segment {segment_id: segment_id})
        MERGE (c)-[:IN_SEGMENT]->(s)
    """, customers=batch)


# =====================================
# 7. Execute loading in batches
# =====================================

try:

    with driver.session(database=DATABASE) as session:

        batch_size = 500

        for start in range(0, len(customers), batch_size):

            batch = customers[start:start + batch_size]

            session.execute_write(load_customers, batch)

            print(
                f"Loaded {min(start + batch_size, len(customers))}"
                f" / {len(customers)} customers"
            )

    print("\nCustomers and relationships loaded successfully!")

except Exception as e:

    print("Error while loading data:", e)

finally:
    driver.close()
