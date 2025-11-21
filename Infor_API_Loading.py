import json
import pandas as pd
from pathlib import Path
from neo4j import GraphDatabase
from tqdm import tqdm
import logging
import os
import getpass

# -------------------------------------------------------
# LOGGING SETUP
# -------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%H:%M:%S"
)
log = logging.getLogger(__name__)

# -------------------------------------------------------
# NEO4J CONNECTION CONFIG
# -------------------------------------------------------
URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")  # or your Neo4j URI
USERNAME = os.getenv("NEO4J_USERNAME", "neo4j")  # your Neo4j username
PASSWORD = "Adm!n1234" # Read from environment variable
DB_NAME = os.getenv("NEO4J_DB_NAME", "inforapis")  # name for your new database

# If password not in environment, prompt for it
if not PASSWORD:
    PASSWORD = getpass.getpass("Enter Neo4j password: ")

driver = GraphDatabase.driver(URI, auth=(USERNAME, PASSWORD))


# -------------------------------------------------------
# EXTRACTOR
# -------------------------------------------------------
def extract_api_details(swagger_file):
    """Extract API metadata + real query/header parameters from any Swagger 2.0 JSON."""
    try:
        with open(swagger_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        log.error(f"Failed to read file: {swagger_file} → {e}")
        return pd.DataFrame()

    base_path = data.get("basePath", "")
    api_title = data.get("info", {}).get("title", "")
    api_description = data.get("info", {}).get("description", "")

    rows = []

    for path, methods in data.get("paths", {}).items():
        for method, details in methods.items():
            params = details.get("parameters", [])

            for param in params:
                rows.append({
                    "basePath": base_path,
                    "api_title": api_title,
                    "api_description": api_description,
                    "path": path,
                    "method": method.upper(),
                    "summary": details.get("summary", ""),
                    "operation_description": details.get("description", ""),
                    "param_name": param.get("name", ""),
                    "param_in": param.get("in", ""),
                    "param_type": param.get("type", ""),
                    "required": param.get("required", False),
                    "param_description": param.get("description", ""),
                    "enum": ",".join(param.get("enum", [])) if isinstance(param.get("enum", []), list) else ""
                })

    return pd.DataFrame(rows)


# -------------------------------------------------------
# DATABASE + CONSTRAINTS
# -------------------------------------------------------
def ensure_database():
    with driver.session(database="system") as sys_session:
        # Check if database exists
        result = sys_session.run("SHOW DATABASES").data()
        db_exists = any(db['name'] == DB_NAME for db in result)
        
        if not db_exists:
            sys_session.run(f"CREATE DATABASE {DB_NAME}")
            log.info(f"Database `{DB_NAME}` created.")
        else:
            log.info(f"Database `{DB_NAME}` already exists.")
        
        # Start the database if it's not running
        try:
            sys_session.run(f"START DATABASE {DB_NAME}")
            log.info(f"Database `{DB_NAME}` started.")
        except Exception as e:
            # Database might already be running, which is fine
            log.debug(f"Database start check: {e}")
    
    log.info(f"Database `{DB_NAME}` is ready.")


def ensure_constraints():
    with driver.session(database=DB_NAME) as session:

        session.run("""
            CREATE CONSTRAINT infor_api_root IF NOT EXISTS
            FOR (r:InforAPIs)
            REQUIRE r.name IS UNIQUE;
        """)

        session.run("""
            CREATE CONSTRAINT api_base IF NOT EXISTS
            FOR (a:APIBasePath)
            REQUIRE a.basePath IS UNIQUE;
        """)

        session.run("""
            CREATE CONSTRAINT api_path IF NOT EXISTS
            FOR (p:APIPath)
            REQUIRE (p.basePath, p.path, p.method) IS UNIQUE;
        """)

        session.run("""
            CREATE CONSTRAINT parameter_unique IF NOT EXISTS
            FOR (pr:Parameter)
            REQUIRE (pr.basePath, pr.path, pr.method, pr.name) IS UNIQUE;
        """)

    log.info("Constraints are created or already exist.")


# -------------------------------------------------------
# INSERT GRAPH
# -------------------------------------------------------
def insert_api_graph(df):
    with driver.session(database=DB_NAME) as session:

        session.run("MERGE (root:InforAPIs {name: 'INFOR APIs'})")

        with tqdm(total=len(df), desc="Inserting rows", unit="rows", mininterval=0.1) as pbar:
            for _, row in df.iterrows():

                if not row["basePath"] or not row["path"] or not row["param_name"]:
                    pbar.update(1)
                    continue

                try:
                    session.run("""
                        MERGE (root:InforAPIs {name: 'INFOR APIs'})

                        MERGE (api:APIBasePath {basePath: $basePath})
                            ON CREATE SET api.title = $api_title,
                                          api.description = $api_description
                        MERGE (root)-[:HAS_API]->(api)

                        MERGE (p:APIPath {
                            basePath: $basePath,
                            path: $path,
                            method: $method
                        })
                            ON CREATE SET p.summary = $summary,
                                          p.description = $operation_description
                        MERGE (api)-[:HAS_PATH]->(p)

                        MERGE (param:Parameter {
                            basePath: $basePath,
                            path: $path,
                            method: $method,
                            name: $param_name
                        })
                            ON CREATE SET param.in = $param_in,
                                          param.type = $param_type,
                                          param.required = $required,
                                          param.description = $param_description,
                                          param.enum = $enum

                        MERGE (p)-[:HAS_PARAMETER]->(param)
                    """, dict(row))
                except Exception as e:
                    log.error(f"Insert error at: {row['path']} {row['param_name']} → {e}")

                pbar.update(1)

        log.info("✅ Insertion completed.")


# -------------------------------------------------------
# PROCESS MULTIPLE FILES
# -------------------------------------------------------
def insert_multiple_files(folder_path):
    files = sorted(f for f in os.listdir(folder_path) if f.endswith(".json"))

    if not files:
        log.warning("No JSON files found.")
        return

    log.info(f"Found {len(files)} Swagger files to process:")

    for file_name in files:
        log.info(f"→ Processing: {file_name}")
        full_path = os.path.join(folder_path, file_name)

        df = extract_api_details(full_path)

        if df.empty:
            log.warning(f"⚠️ No parameters found → Skipping {file_name}")
            continue

        log.info(f"Sample extracted data from {file_name}:")
        print(df.head(5).to_string(index=False))
        print("-" * 160)

        insert_api_graph(df)
        log.info(f"✅ Completed: {file_name}")

    log.info("🎉 All files processed successfully.")


# -------------------------------------------------------
# MAIN EXECUTION
# -------------------------------------------------------
if __name__ == "__main__":
    ensure_database()
    ensure_constraints()
    insert_multiple_files("INFOR APIs")