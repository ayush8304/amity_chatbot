"""
One-time script to initialize the program names cache
Run this once to populate data/program_names.json
"""

import os
from dotenv import load_dotenv
from services.sql_query_service import SQLQueryService
from config import settings

load_dotenv()

def initialize_program_names_cache():
    """Initialize the program names cache file"""
    
    print("="*80)
    print("Initializing Program Names Cache")
    print("="*80)
    
    # Initialize SQL service with correct settings
    service = SQLQueryService(
        azure_endpoint=settings.AZURE_INTENT_ENDPOINT,
        azure_api_key=settings.AZURE_INTENT_API_KEY,
        model_deployment=settings.AZURE_INTENT_MODEL_DEPLOYMENT,
        api_version=settings.AZURE_INTENT_API_VERSION
    )
    
    # Fetch and store program names
    print("\n🔄 Fetching program names from database and storing to file...")
    program_names = service.fetch_and_store_program_names()
    
    if program_names:
        print(f"\n✅ SUCCESS!")
        print(f"   Cached {len(program_names)} program names to data/program_names.json")
        print(f"\n💡 You can now restart your main.py server")
        print(f"   The cache will be used automatically for all queries")
        return True
    else:
        print("\n❌ FAILED to fetch program names")
        print("   Please check your database connection")
        return False

if __name__ == "__main__":
    try:
        success = initialize_program_names_cache()
        exit(0 if success else 1)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        exit(1)
