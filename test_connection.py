import os
from dotenv import load_dotenv
from neo4j import GraphDatabase

# Load credentials from .env
load_dotenv()

URI = os.getenv("NEO4J_URI")
USERNAME = os.getenv("NEO4J_USERNAME")
PASSWORD = os.getenv("NEO4J_PASSWORD")
DATABASE = os.getenv("NEO4J_DATABASE")

try:
    # Create connection
    driver = GraphDatabase.driver(
        URI,
        auth=(USERNAME, PASSWORD)
    )

    # Check connection
    driver.verify_connectivity()

    # Run a test query on our database
    with driver.session(database=DATABASE) as session:
        result = session.run(
            "RETURN 'Connected successfully!' AS message"
        )

        record = result.single()

        print("Message:", record["message"])
        print("Database:", DATABASE)

    driver.close()

except Exception as e:
    print("Connection failed!")
    print("Error:", e)