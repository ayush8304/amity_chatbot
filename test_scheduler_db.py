"""
Test Script: Verify Scheduler Database Refresh

This script tests the program data refresh functionality by:
1. Connecting to the Fabric SQL database
2. Fetching program data from vwAI_ProgramList
3. Saving to a test file (test_scheduler_db.json)
4. Comparing with the existing program_list_amity.json
"""

import os
import json
import time
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

# Test output file
TEST_OUTPUT_FILE = "data/test_scheduler_db.json"
EXISTING_FILE = "data/program_list_amity.json"


def test_database_refresh():
    """Test the database refresh functionality."""
    print("\n" + "="*70)
    print("🧪 SCHEDULER DATABASE REFRESH TEST")
    print("="*70)
    
    start_time = time.time()
    
    # Import the SQL Query Service
    try:
        from services.sql_query_service import SQLQueryService
        print("✅ Imported SQLQueryService")
    except Exception as e:
        print(f"❌ Failed to import SQLQueryService: {e}")
        return False
    
    # Initialize the service
    try:
        sql_service = SQLQueryService(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            azure_api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            model_deployment=os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4.1"),
            api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview"),
            fabric_client_id=os.getenv("FABRIC_CLIENT_ID"),
            fabric_client_secret=os.getenv("FABRIC_CLIENT_SECRET"),
            fabric_server=os.getenv("FABRIC_SERVER"),
            fabric_database=os.getenv("FABRIC_DATABASE")
        )
        print("✅ SQLQueryService initialized")
    except Exception as e:
        print(f"❌ Failed to initialize SQLQueryService: {e}")
        return False
    
    # Check database connection
    if sql_service.engine is None:
        print("❌ Database engine not available")
        return False
    
    print("✅ Database connection available")
    
    # Query the database
    query = """
    SELECT 
        iCourseId,
        iInstId,
        iInstCourseCode,
        iCampusId,
        sCampusName,
        sInstlName,
        sInstURL,
        sShortName,
        sFullName,
        sCourseGroup,
        sType,
        sEligibility,
        CourseCd,
        sCourseCode,
        sDuration,
        sFeeNS,
        sFeeSponsor,
        FirstDiscipline,
        SecondDiscipline,
        sFullPartTime,
        sCourseStructure,
        iCourseInterviewId,
        Prequal,
        Active,
        bAdmissionOpen,
        badmissionclosed,
        sGenericName,
        isLateral,
        isLaptop,
        isInstSiteUpdated,
        FirstDownloadDate,
        CourseAspects
    FROM vwAI_ProgramList
    WHERE Active = 'Yes'
    ORDER BY sShortName
    """
    
    print("\n📡 Fetching data from database...")
    
    try:
        with sql_service.engine.connect() as conn:
            result_proxy = conn.exec_driver_sql(query)
            columns = list(result_proxy.keys())
            
            rows = []
            for row in result_proxy:
                row_dict = {}
                for i, col in enumerate(columns):
                    value = row[i]
                    if value is None:
                        row_dict[col] = ""
                    elif isinstance(value, datetime):
                        row_dict[col] = value.isoformat()
                    else:
                        row_dict[col] = str(value) if not isinstance(value, str) else value
                rows.append(row_dict)
        
        fetch_duration = time.time() - start_time
        print(f"✅ Fetched {len(rows)} programs from database in {fetch_duration:.2f}s")
        
    except Exception as e:
        print(f"❌ Database query failed: {e}")
        import traceback
        traceback.print_exc()
        return False
    
    if not rows:
        print("❌ No data returned from database")
        return False
    
    # Build JSON structure
    fields = [
        {"key": str(i), "name": col, "tag": {"type": "string"}}
        for i, col in enumerate(columns)
    ]
    
    json_data = {
        "fields": fields,
        "rows": rows,
        "last_updated": datetime.now().isoformat(),
        "total_programs": len(rows)
    }
    
    # Save to test file
    print(f"\n💾 Saving to {TEST_OUTPUT_FILE}...")
    
    try:
        os.makedirs(os.path.dirname(TEST_OUTPUT_FILE), exist_ok=True)
        with open(TEST_OUTPUT_FILE, 'w', encoding='utf-8') as f:
            json.dump(json_data, f, ensure_ascii=False)
        print(f"✅ Saved {len(rows)} programs to {TEST_OUTPUT_FILE}")
    except Exception as e:
        print(f"❌ Failed to save test file: {e}")
        return False
    
    # Compare with existing file
    print(f"\n🔍 Comparing with {EXISTING_FILE}...")
    
    try:
        with open(EXISTING_FILE, 'r', encoding='utf-8') as f:
            existing_data = json.load(f)
        
        existing_rows = existing_data.get('rows', [])
        new_rows = json_data['rows']
        
        # Get program short names for comparison
        existing_programs = set(row.get('sShortName', '') for row in existing_rows)
        new_programs = set(row.get('sShortName', '') for row in new_rows)
        
        print(f"\n📊 COMPARISON RESULTS:")
        print(f"   Existing file: {len(existing_rows)} programs ({len(existing_programs)} unique)")
        print(f"   New from DB:   {len(new_rows)} programs ({len(new_programs)} unique)")
        
        # Find differences
        added = new_programs - existing_programs
        removed = existing_programs - new_programs
        common = new_programs & existing_programs
        
        print(f"\n   Common programs: {len(common)}")
        
        if added:
            print(f"   ✨ NEW programs (in DB, not in existing file): {len(added)}")
            for prog in sorted(added)[:5]:
                print(f"      + {prog}")
            if len(added) > 5:
                print(f"      ... and {len(added) - 5} more")
        
        if removed:
            print(f"   🗑️ REMOVED programs (in existing file, not in DB): {len(removed)}")
            for prog in sorted(removed)[:5]:
                print(f"      - {prog}")
            if len(removed) > 5:
                print(f"      ... and {len(removed) - 5} more")
        
        if not added and not removed:
            print(f"\n   ✅ PERFECT MATCH! Both files have the same programs.")
        
    except FileNotFoundError:
        print(f"⚠️ Existing file not found: {EXISTING_FILE}")
    except Exception as e:
        print(f"⚠️ Error comparing files: {e}")
    
    total_duration = time.time() - start_time
    
    print(f"\n{'='*70}")
    print(f"✅ TEST COMPLETED SUCCESSFULLY")
    print(f"   Total duration: {total_duration:.2f}s")
    print(f"   Test file: {TEST_OUTPUT_FILE}")
    print(f"   Programs fetched: {len(rows)}")
    print(f"{'='*70}\n")
    
    return True


if __name__ == "__main__":
    success = test_database_refresh()
    exit(0 if success else 1)
