"""
Standalone script to append/upsert a pandas DataFrame to Fabric SQL Database leads table.
Demonstrates both simple append and bulk upsert with MERGE statement.
"""
import pandas as pd
import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, text
from urllib.parse import quote_plus
import json


def create_fabric_engine():
    """Create SQLAlchemy engine for Fabric SQL Database"""
    CLIENT_ID = os.getenv("FABRIC_CLIENT_ID")
    CLIENT_SECRET = os.getenv("FABRIC_CLIENT_SECRET")
    SERVER = os.getenv("FABRIC_SERVER_LEADS")
    DATABASE = os.getenv("FABRIC_DATABASE_LEADS")
    
    driver = "{ODBC Driver 18 for SQL Server}"
    pwd = CLIENT_SECRET.replace("}", "}}")
    
    odbc = (
        f"Driver={driver};"
        f"Server=tcp:{SERVER},1433;"
        f"Database={DATABASE};"
        "Authentication=ActiveDirectoryServicePrincipal;"
        f"Uid={CLIENT_ID};"
        f"Pwd={{{pwd}}};"
        "Encrypt=yes;"
        "TrustServerCertificate=no;"
        "Connection Timeout=30;"
    )
    
    engine = create_engine(
        f"mssql+pyodbc:///?odbc_connect={quote_plus(odbc)}",
        fast_executemany=True,  # Enable fast bulk inserts
        pool_pre_ping=True
    )
    
    return engine


def append_dataframe_simple(df, engine):
    """
    Simple append - only works if all phone numbers are new (no duplicates).
    Will fail with primary key violation if phone already exists.
    """
    print(f"📥 Appending {len(df)} rows to leads table...")
    
    df.to_sql(
        name='leads',
        con=engine,
        if_exists='append',
        index=False,
        method='multi',  # Batch insert for better performance
        chunksize=1000
    )
    
    print("✅ Append completed successfully")


def upsert_dataframe_bulk(df, engine):
    """
    Bulk upsert using staging table + MERGE statement.
    Updates existing records and inserts new ones based on phone (primary key).
    """
    print(f"🔄 Starting bulk upsert for {len(df)} rows...")
    
    # Step 1: Create staging table and load DataFrame
    staging_table = 'leads_staging_temp'
    print(f"   📦 Loading data into staging table '{staging_table}'...")
    
    df.to_sql(
        name=staging_table,
        con=engine,
        if_exists='replace',  # Drop and recreate staging table
        index=False,
        method='multi',
        chunksize=1000
    )
    
    # Step 2: Execute MERGE statement
    merge_sql = f"""
    MERGE INTO leads AS target
    USING {staging_table} AS source
    ON target.phone = source.phone
    
    WHEN MATCHED THEN
        UPDATE SET
            target.name = source.name,
            target.email = source.email,
            target.updated_at = source.updated_at,
            target.visits = target.visits + 1,
            target.events = source.events
    
    WHEN NOT MATCHED THEN
        INSERT (phone, name, email, created_at, updated_at, visits, events)
        VALUES (source.phone, source.name, source.email, 
                source.created_at, source.updated_at, source.visits, source.events);
    """
    
    print(f"   🔀 Executing MERGE statement...")
    with engine.begin() as conn:  # Use begin() for auto-commit
        result = conn.execute(text(merge_sql))
        print(f"   ✅ MERGE completed: {result.rowcount} rows affected")
    
    # Step 3: Clean up staging table
    print(f"   🧹 Dropping staging table...")
    with engine.begin() as conn:
        conn.execute(text(f"DROP TABLE {staging_table}"))
    
    print("✅ Bulk upsert completed successfully")


def prepare_sample_dataframe():
    """Create a sample DataFrame matching the leads table schema"""
    now = datetime.now(timezone.utc)
    
    data = {
        'phone': ['+919876543210', '+919876543211', '+919876543212'],
        'name': ['John Doe', 'Jane Smith', 'Bob Johnson'],
        'email': ['john@example.com', 'jane@example.com', 'bob@example.com'],
        'created_at': [now, now, now],
        'updated_at': [now, now, now],
        'visits': [1, 1, 1],
        'events': [
            json.dumps([{"ts": now.isoformat(), "type": "create"}]),
            json.dumps([{"ts": now.isoformat(), "type": "create"}]),
            json.dumps([{"ts": now.isoformat(), "type": "create"}])
        ]
    }
    
    return pd.DataFrame(data)


def main():
    """Main execution function"""
    print("=" * 60)
    print("DataFrame to Fabric SQL Database - Append/Upsert Script")
    print("=" * 60)
    
    # Create engine
    print("\n🔌 Connecting to Fabric SQL Database...")
    engine = create_fabric_engine()
    
    # Test connection
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    print("✅ Connection successful\n")
    
    # Prepare your DataFrame
    # Option 1: Use sample data
    df = prepare_sample_dataframe()
    
    # Option 2: Load from your own source (uncomment and modify)
    # df = pd.read_csv('your_data.csv')
    # df = your_existing_dataframe.copy()
    
    print(f"📊 DataFrame preview ({len(df)} rows):")
    print(df.head())
    print()
    
    # Choose your method
    method = 'upsert'  # Change to 'append' for simple append
    
    try:
        if method == 'append':
            # Simple append - faster but fails on duplicate phone numbers
            append_dataframe_simple(df, engine)
        else:
            # Bulk upsert - handles duplicates, updates existing records
            upsert_dataframe_bulk(df, engine)
        
        # Verify results
        print("\n📈 Verification - Total leads in database:")
        with engine.connect() as conn:
            result = conn.execute(text("SELECT COUNT(*) as total FROM leads"))
            total = result.fetchone()[0]
            print(f"   Total leads: {total}")
    
    except Exception as e:
        print(f"\n❌ Error: {e}")
        raise
    finally:
        engine.dispose()
        print("\n🔌 Connection closed")
    
    print("\n" + "=" * 60)
    print("✅ Script completed successfully")
    print("=" * 60)


if __name__ == "__main__":
    main()
