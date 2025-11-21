"""
Generate and store embeddings for semantic search in Neo4j
"""
import os
import getpass
from neo4j import GraphDatabase
from sentence_transformers import SentenceTransformer
import logging
from tqdm import tqdm

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%H:%M:%S"
)
log = logging.getLogger(__name__)

# -------------------------------------------------------
# NEO4J CONNECTION CONFIG
# -------------------------------------------------------
URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
USERNAME = os.getenv("NEO4J_USERNAME", "neo4j")
PASSWORD = os.getenv("NEO4J_PASSWORD", "")
DB_NAME = os.getenv("NEO4J_DB_NAME", "inforapis")

# If password not in environment, prompt for it
if not PASSWORD:
    PASSWORD = getpass.getpass("Enter Neo4j password: ")

driver = GraphDatabase.driver(URI, auth=(USERNAME, PASSWORD))

# Load embedding model (using all-MiniLM-L6-v2 - lightweight and fast)
MODEL_NAME = "all-MiniLM-L6-v2"
log.info(f"Loading embedding model: {MODEL_NAME}")
model = SentenceTransformer(MODEL_NAME)


def generate_text_for_embedding(api_data):
    """
    Combine API metadata into a searchable text string
    """
    parts = []
    
    if api_data.get("api_title"):
        parts.append(f"API: {api_data['api_title']}")
    if api_data.get("api_description"):
        parts.append(f"Description: {api_data['api_description']}")
    if api_data.get("path"):
        parts.append(f"Path: {api_data['path']}")
    if api_data.get("method"):
        parts.append(f"Method: {api_data['method']}")
    if api_data.get("summary"):
        parts.append(f"Summary: {api_data['summary']}")
    if api_data.get("description"):
        parts.append(f"Operation: {api_data['description']}")
    
    return " | ".join(parts)


def generate_embeddings_for_all_apis():
    """
    Generate embeddings for all API paths and store them in Neo4j
    """
    with driver.session(database=DB_NAME) as session:
        # Get all API paths
        result = session.run("""
            MATCH (p:APIPath)
            OPTIONAL MATCH (p)<-[:HAS_PATH]-(api:APIBasePath)
            RETURN p.basePath as basePath,
                   p.path as path,
                   p.method as method,
                   p.summary as summary,
                   p.description as description,
                   api.title as api_title,
                   api.description as api_description
        """)
        
        paths = [record.data() for record in result]
        log.info(f"Found {len(paths)} API paths to process")
        
        if len(paths) == 0:
            log.warning("No API paths found. Make sure APIs are loaded first.")
            return
        
        # Process in batches for efficiency
        batch_size = 100
        total_batches = (len(paths) + batch_size - 1) // batch_size
        
        with tqdm(total=len(paths), desc="Generating embeddings", unit="paths") as pbar:
            for batch_idx in range(total_batches):
                batch = paths[batch_idx * batch_size:(batch_idx + 1) * batch_size]
                
                # Generate text for each path
                texts = [generate_text_for_embedding(path) for path in batch]
                
                # Generate embeddings
                embeddings = model.encode(texts, show_progress_bar=False)
                
                # Store embeddings in Neo4j
                for path_data, embedding in zip(batch, embeddings):
                    embedding_list = embedding.tolist()
                    
                    session.run("""
                        MATCH (p:APIPath {
                            basePath: $basePath,
                            path: $path,
                            method: $method
                        })
                        SET p.embedding = $embedding,
                            p.searchText = $searchText
                    """, {
                        "basePath": path_data["basePath"],
                        "path": path_data["path"],
                        "method": path_data["method"],
                        "embedding": embedding_list,
                        "searchText": generate_text_for_embedding(path_data)
                    })
                
                pbar.update(len(batch))
        
        log.info("✅ Embeddings generated and stored successfully")


def create_vector_index():
    """
    Create a vector index in Neo4j for semantic search
    Note: Requires Neo4j 5.11+ with vector index support
    """
    with driver.session(database=DB_NAME) as session:
        try:
            # Check Neo4j version and create appropriate index
            version_result = session.run("CALL dbms.components() YIELD versions RETURN versions[0] as version")
            version = version_result.single()["version"]
            log.info(f"Neo4j version: {version}")
            
            # For Neo4j 5.11+, use vector index
            # For older versions, we'll use cosine similarity in queries
            try:
                session.run("""
                    CREATE INDEX apipath_embedding_index IF NOT EXISTS
                    FOR (p:APIPath)
                    ON p.embedding
                """)
                log.info("✅ Vector index created (or already exists)")
            except Exception as e:
                log.warning(f"Could not create vector index (may not be supported): {e}")
                log.info("Will use cosine similarity in queries instead")
        except Exception as e:
            log.warning(f"Could not check Neo4j version: {e}")
            log.info("Will use cosine similarity in queries instead")


if __name__ == "__main__":
    log.info("Starting embedding generation...")
    generate_embeddings_for_all_apis()
    create_vector_index()
    log.info("🎉 Embedding generation complete!")
    driver.close()

