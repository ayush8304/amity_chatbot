"""
Test script to verify the program names file-based caching system

This script will:
1. Initialize the SQLQueryService
2. Call fetch_and_store_program_names() to populate the cache
3. Call load_program_names_from_file() to verify retrieval
4. Show the health check status
"""

import os
import sys
from dotenv import load_dotenv

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

load_dotenv()

from services.sql_query_service import SQLQueryService

def test_program_names_caching():
    """Test the new file-based program names caching"""
    
    print("="*80)
    print("Testing File-Based Program Names Caching")
    print("="*80)
    
    # Initialize service
    print("\n1. Initializing SQLQueryService...")
    service = SQLQueryService(
        azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
        azure_api_key=os.getenv("AZURE_OPENAI_API_KEY"),
        model_deployment=os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME"),
        api_version=os.getenv("AZURE_OPENAI_API_VERSION")
    )
    
    # Test 1: Fetch and store program names
    print("\n2. Fetching program names from database and storing to file...")
    program_names = service.fetch_and_store_program_names()
    
    if program_names:
        print(f"✅ Successfully fetched and stored {len(program_names)} program names")
        print(f"   Sample programs (first 5): {program_names[:5]}")
    else:
        print("❌ Failed to fetch program names")
        return False
    
    # Test 2: Load from file
    print("\n3. Loading program names from file...")
    loaded_names = service.load_program_names_from_file()
    
    if loaded_names:
        print(f"✅ Successfully loaded {len(loaded_names)} program names from file")
        print(f"   Sample programs (first 5): {loaded_names[:5]}")
    else:
        print("❌ Failed to load program names from file")
        return False
    
    # Test 3: Verify they match
    print("\n4. Verifying consistency...")
    if program_names == loaded_names:
        print("✅ Program names match perfectly")
    else:
        print("❌ Mismatch between fetched and loaded program names")
        return False
    
    # Test 4: Health check
    print("\n5. Running health check...")
    health = service.health_check()
    print(f"   Status: {health.get('status')}")
    print(f"   Cache status: {health.get('program_names_cache')}")
    
    print("\n" + "="*80)
    print("✅ All tests passed successfully!")
    print("="*80)
    
    return True

if __name__ == "__main__":
    try:
        success = test_program_names_caching()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
