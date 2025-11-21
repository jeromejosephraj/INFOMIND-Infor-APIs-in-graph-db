"""
Simple test script for the API
"""
import requests
import json

BASE_URL = "http://localhost:8080"

def test_health():
    """Test health endpoint"""
    try:
        response = requests.get(f"{BASE_URL}/api/health", timeout=5)
        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.json()}")
        return True
    except requests.exceptions.ConnectionError:
        print("❌ Cannot connect to server. Is flask_api.py running?")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def test_keyword_search(query="supplier", limit=3):
    """Test keyword search"""
    try:
        response = requests.post(
            f"{BASE_URL}/api/search/keyword",
            json={"query": query, "limit": limit},
            timeout=10
        )
        print(f"\nStatus Code: {response.status_code}")
        data = response.json()
        print(f"Found {data.get('count', 0)} results")
        if data.get('results'):
            for i, result in enumerate(data['results'][:3], 1):
                print(f"\n{i}. {result.get('apiTitle', 'N/A')}")
                print(f"   {result.get('method', 'N/A')} {result.get('path', 'N/A')}")
        return True
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

if __name__ == "__main__":
    print("Testing API Search Server...")
    print("=" * 50)
    
    if test_health():
        print("\n" + "=" * 50)
        print("Testing Keyword Search...")
        test_keyword_search()

