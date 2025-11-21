"""
API Search functionality - Keyword and Semantic Search
"""
import os
import getpass
from neo4j import GraphDatabase
from sentence_transformers import SentenceTransformer
import numpy as np
import logging
from typing import List, Dict, Optional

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
PASSWORD = os.getenv("NEO4J_PASSWORD", "Adm!n1234")
DB_NAME = os.getenv("NEO4J_DB_NAME", "inforapis")

if not PASSWORD:
    PASSWORD = getpass.getpass("Enter Neo4j password: ")

driver = GraphDatabase.driver(URI, auth=(USERNAME, PASSWORD))

# Load embedding model for semantic search
MODEL_NAME = "all-MiniLM-L6-v2"
try:
    model = SentenceTransformer(MODEL_NAME)
    log.info(f"Loaded embedding model: {MODEL_NAME}")
except Exception as e:
    log.warning(f"Could not load embedding model: {e}")
    model = None


class APISearcher:
    """Search APIs using keyword or semantic search"""
    
    def __init__(self):
        self.driver = driver
        self.model = model
    
    def keyword_search(
        self,
        query: str,
        search_fields: Optional[List[str]] = None,
        limit: int = 20,
        fuzzy: bool = True
    ) -> List[Dict]:
        """
        Keyword-based search across API metadata
        
        Args:
            query: Search query string
            search_fields: Fields to search in ['title', 'description', 'path', 'method', 'summary', 'parameter']
            limit: Maximum number of results
            fuzzy: Enable fuzzy matching (case-insensitive, partial matches)
        
        Returns:
            List of matching API paths with metadata
        """
        if search_fields is None:
            search_fields = ['title', 'description', 'path', 'method', 'summary']
        
        with self.driver.session(database=DB_NAME) as session:
            # Build dynamic WHERE clause based on search_fields
            conditions = []
            params = {"query": query.lower() if fuzzy else query}
            
            if 'title' in search_fields:
                conditions.append("toLower(api.title) CONTAINS $query")
            if 'description' in search_fields:
                conditions.append("(toLower(api.description) CONTAINS $query OR toLower(p.description) CONTAINS $query)")
            if 'path' in search_fields:
                conditions.append("toLower(p.path) CONTAINS $query")
            if 'method' in search_fields:
                conditions.append("toLower(p.method) CONTAINS $query")
            if 'summary' in search_fields:
                conditions.append("toLower(p.summary) CONTAINS $query")
            if 'parameter' in search_fields:
                conditions.append("toLower(param.name) CONTAINS $query OR toLower(param.description) CONTAINS $query")
            
            where_clause = " OR ".join(conditions) if conditions else "1=1"
            
            # Build query
            if 'parameter' in search_fields:
                cypher_query = f"""
                    MATCH (p:APIPath)<-[:HAS_PATH]-(api:APIBasePath)
                    OPTIONAL MATCH (p)-[:HAS_PARAMETER]->(param:Parameter)
                    WHERE {where_clause}
                    RETURN DISTINCT
                        p.basePath as basePath,
                        p.path as path,
                        p.method as method,
                        p.summary as summary,
                        p.description as description,
                        api.title as apiTitle,
                        api.description as apiDescription,
                        collect(DISTINCT {{name: param.name, type: param.type, required: param.required, description: param.description}}) as parameters
                    ORDER BY 
                        CASE 
                            WHEN toLower(p.path) CONTAINS $query THEN 1
                            WHEN toLower(api.title) CONTAINS $query THEN 2
                            ELSE 3
                        END
                    LIMIT $limit
                """
            else:
                cypher_query = f"""
                    MATCH (p:APIPath)<-[:HAS_PATH]-(api:APIBasePath)
                    WHERE {where_clause}
                    OPTIONAL MATCH (p)-[:HAS_PARAMETER]->(param:Parameter)
                    RETURN DISTINCT
                        p.basePath as basePath,
                        p.path as path,
                        p.method as method,
                        p.summary as summary,
                        p.description as description,
                        api.title as apiTitle,
                        api.description as apiDescription,
                        collect(DISTINCT {{name: param.name, type: param.type, required: param.required, description: param.description}}) as parameters
                    ORDER BY 
                        CASE 
                            WHEN toLower(p.path) CONTAINS $query THEN 1
                            WHEN toLower(api.title) CONTAINS $query THEN 2
                            ELSE 3
                        END
                    LIMIT $limit
                """
            
            result = session.run(cypher_query, {"query": params["query"], "limit": limit})
            results = [record.data() for record in result]
            
            return results
    
    def semantic_search(
        self,
        query: str,
        limit: int = 20,
        threshold: float = 0.3
    ) -> List[Dict]:
        """
        Semantic search using vector embeddings
        
        Args:
            query: Natural language query (e.g., "Retrieve supplier details")
            limit: Maximum number of results
            threshold: Minimum similarity score (0-1)
        
        Returns:
            List of matching API paths with similarity scores
        """
        if not self.model:
            raise ValueError("Embedding model not loaded. Run embeddings_generator.py first.")
        
        # Generate embedding for query
        query_embedding = self.model.encode(query, show_progress_bar=False)
        query_vector = query_embedding.tolist()
        
        with self.driver.session(database=DB_NAME) as session:
            # Use cosine similarity to find similar APIs
            # Neo4j doesn't have built-in vector similarity, so we calculate it
            cypher_query = """
                MATCH (p:APIPath)<-[:HAS_PATH]-(api:APIBasePath)
                WHERE p.embedding IS NOT NULL
                OPTIONAL MATCH (p)-[:HAS_PARAMETER]->(param:Parameter)
                RETURN 
                    p.basePath as basePath,
                    p.path as path,
                    p.method as method,
                    p.summary as summary,
                    p.description as description,
                    api.title as apiTitle,
                    api.description as apiDescription,
                    p.embedding as embedding,
                    p.searchText as searchText,
                    collect(DISTINCT {name: param.name, type: param.type, required: param.required, description: param.description}) as parameters
            """
            
            result = session.run(cypher_query)
            all_apis = [record.data() for record in result]
            
            # Calculate cosine similarity
            results_with_scores = []
            for api in all_apis:
                if api["embedding"]:
                    embedding = np.array(api["embedding"])
                    similarity = np.dot(query_embedding, embedding) / (
                        np.linalg.norm(query_embedding) * np.linalg.norm(embedding)
                    )
                    
                    if similarity >= threshold:
                        api_result = {k: v for k, v in api.items() if k != "embedding"}
                        api_result["similarity"] = float(similarity)
                        results_with_scores.append(api_result)
            
            # Sort by similarity score
            results_with_scores.sort(key=lambda x: x["similarity"], reverse=True)
            
            return results_with_scores[:limit]
    
    def hybrid_search(
        self,
        query: str,
        keyword_weight: float = 0.5,
        semantic_weight: float = 0.5,
        limit: int = 20
    ) -> List[Dict]:
        """
        Combine keyword and semantic search results
        
        Args:
            query: Search query
            keyword_weight: Weight for keyword search results (0-1)
            semantic_weight: Weight for semantic search results (0-1)
            limit: Maximum number of results
        
        Returns:
            Combined and ranked results
        """
        # Get results from both methods
        keyword_results = self.keyword_search(query, limit=limit * 2)
        semantic_results = []
        try:
            semantic_results = self.semantic_search(query, limit=limit * 2)
        except Exception as e:
            log.warning(f"Semantic search failed, using keyword only: {e}")
        
        # Create a combined scoring system
        results_dict = {}
        
        # Add keyword results
        for idx, result in enumerate(keyword_results):
            key = f"{result['basePath']}|{result['path']}|{result['method']}"
            score = keyword_weight * (1.0 - idx / max(len(keyword_results), 1))
            if key not in results_dict:
                result["keywordScore"] = score
                result["semanticScore"] = 0.0
                results_dict[key] = result
            else:
                results_dict[key]["keywordScore"] = score
        
        # Add semantic results
        for result in semantic_results:
            key = f"{result['basePath']}|{result['path']}|{result['method']}"
            semantic_score = result.get("similarity", 0.0) * semantic_weight
            if key not in results_dict:
                result["keywordScore"] = 0.0
                result["semanticScore"] = semantic_score
                results_dict[key] = result
            else:
                results_dict[key]["semanticScore"] = semantic_score
        
        # Calculate combined score and sort
        for result in results_dict.values():
            result["combinedScore"] = result.get("keywordScore", 0.0) + result.get("semanticScore", 0.0)
        
        # Sort by combined score
        final_results = sorted(
            results_dict.values(),
            key=lambda x: x["combinedScore"],
            reverse=True
        )
        
        return final_results[:limit]


# -------------------------------------------------------
# Example Usage
# -------------------------------------------------------
if __name__ == "__main__":
    searcher = APISearcher()
    
    print("\n" + "="*80)
    print("KEYWORD SEARCH EXAMPLE")
    print("="*80)
    keyword_results = searcher.keyword_search("supplier", limit=5)
    for i, result in enumerate(keyword_results, 1):
        print(f"\n{i}. {result['apiTitle']}")
        print(f"   Path: {result['method']} {result['path']}")
        print(f"   Summary: {result.get('summary', 'N/A')}")
    
    print("\n" + "="*80)
    print("SEMANTIC SEARCH EXAMPLE")
    print("="*80)
    try:
        semantic_results = searcher.semantic_search("Retrieve supplier details", limit=5)
        for i, result in enumerate(semantic_results, 1):
            print(f"\n{i}. {result['apiTitle']} (Similarity: {result['similarity']:.3f})")
            print(f"   Path: {result['method']} {result['path']}")
            print(f"   Summary: {result.get('summary', 'N/A')}")
    except Exception as e:
        print(f"Semantic search not available: {e}")
        print("Run embeddings_generator.py first to generate embeddings.")
    
    print("\n" + "="*80)
    print("HYBRID SEARCH EXAMPLE")
    print("="*80)
    try:
        hybrid_results = searcher.hybrid_search("supplier information", limit=5)
        for i, result in enumerate(hybrid_results, 1):
            print(f"\n{i}. {result['apiTitle']} (Score: {result.get('combinedScore', 0):.3f})")
            print(f"   Path: {result['method']} {result['path']}")
    except Exception as e:
        print(f"Hybrid search error: {e}")
    
    driver.close()

