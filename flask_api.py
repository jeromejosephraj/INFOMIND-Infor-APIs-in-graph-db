"""
Flask REST API for API Search
"""
from flask import Flask, request, jsonify
from flask_cors import CORS
from search_api import APISearcher
import logging

app = Flask(__name__)
CORS(app)  # Enable CORS for frontend access

searcher = APISearcher()

@app.route('/api/search/keyword', methods=['POST'])
def keyword_search():
    """Keyword search endpoint"""
    data = request.json
    query = data.get('query', '')
    search_fields = data.get('fields', None)
    limit = data.get('limit', 20)
    fuzzy = data.get('fuzzy', True)
    
    if not query:
        return jsonify({"error": "Query parameter is required"}), 400
    
    try:
        results = searcher.keyword_search(query, search_fields, limit, fuzzy)
        return jsonify({"results": results, "count": len(results)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/search/semantic', methods=['POST'])
def semantic_search():
    """Semantic search endpoint"""
    data = request.json
    query = data.get('query', '')
    limit = data.get('limit', 20)
    threshold = data.get('threshold', 0.3)
    
    if not query:
        return jsonify({"error": "Query parameter is required"}), 400
    
    try:
        results = searcher.semantic_search(query, limit, threshold)
        return jsonify({"results": results, "count": len(results)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/search/hybrid', methods=['POST'])
def hybrid_search():
    """Hybrid search endpoint"""
    data = request.json
    query = data.get('query', '')
    keyword_weight = data.get('keyword_weight', 0.5)
    semantic_weight = data.get('semantic_weight', 0.5)
    limit = data.get('limit', 20)
    
    if not query:
        return jsonify({"error": "Query parameter is required"}), 400
    
    try:
        results = searcher.hybrid_search(query, keyword_weight, semantic_weight, limit)
        return jsonify({"results": results, "count": len(results)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/health', methods=['GET'])
def health():
    """Health check endpoint"""
    return jsonify({"status": "healthy", "service": "API Search"})

if __name__ == '__main__':
    print("Starting API Search Server...")
    print("Endpoints:")
    print("  POST /api/search/keyword - Keyword search")
    print("  POST /api/search/semantic - Semantic search")
    print("  POST /api/search/hybrid - Hybrid search")
    print("  GET /api/health - Health check")
    print("\nServer running on http://localhost:8080")
    app.run(debug=True, port=8080)

