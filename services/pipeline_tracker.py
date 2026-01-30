"""
Production-ready pipeline tracker reader with Service Principal authentication.
Configured for: amityfabric workspace / amitychatbotfiles lakehouse
"""

import io
import os
from typing import List, Dict, Optional
import pandas as pd
from azure.identity import ClientSecretCredential
from azure.storage.filedatalake import DataLakeServiceClient
from azure.core.exceptions import ResourceNotFoundError
from dotenv import load_dotenv
# Load environment variables from .env file
load_dotenv()


# ==================== CONFIGURATION ====================
# Lakehouse configuration
WORKSPACE_NAME = "amityfabric"
LAKEHOUSE_NAME = "amitychatbotfiles"
TRACKER_FOLDER = "Files/prospectus_tracking"
TRACKER_FILENAME = "pipeline_tracker.xlsx"
ONELAKE_ENDPOINT = "https://onelake.dfs.fabric.microsoft.com"

# Azure Service Principal credentials (from environment variables)
AZURE_TENANT_ID = os.getenv("LAKEHOUSE_TENANT_ID")
AZURE_CLIENT_ID = os.getenv("LAKEHOUSE_CLIENT_ID")
AZURE_CLIENT_SECRET = os.getenv("LAKEHOUSE_CLIENT_SECRET")

# Required columns to extract
REQUIRED_COLUMNS = [
    "file_name",
    "file_path",
    "campus_name",
    "index_name",
    "base_file",
    "processed",
    "doc_id"
]

PLACEMENT_REQUIRED_COLUMNS = [
    "file_name",
    "file_path",
    "index_name",
    "processed",
    "doc_id"
]





# ==================== LAKEHOUSE CLIENT ====================
class LakehouseClient:
    """Client for interacting with Microsoft Fabric Lakehouse via OneLake"""
    
    def __init__(self, workspace_name: str, lakehouse_name: str, 
                 tenant_id: str, client_id: str, client_secret: str):
        """
        Initialize lakehouse client with Service Principal credentials.
        
        Parameters:
        - workspace_name: Fabric workspace name
        - lakehouse_name: Lakehouse name (without .Lakehouse suffix)
        - tenant_id: Azure tenant ID
        - client_id: Service principal client ID
        - client_secret: Service principal client secret
        """
        self.workspace_name = workspace_name
        self.lakehouse_name = lakehouse_name
        
        # Validate credentials
        if not all([tenant_id, client_id, client_secret]):
            raise ValueError(
                "Missing Service Principal credentials. "
                "Set AZURE_TENANT_ID, AZURE_CLIENT_ID, and AZURE_CLIENT_SECRET environment variables."
            )
        
        # Create credential using Service Principal
        self.credential = ClientSecretCredential(
            tenant_id=tenant_id,
            client_id=client_id,
            client_secret=client_secret
        )
        
        # Create service client
        self.service_client = DataLakeServiceClient(
            account_url=ONELAKE_ENDPOINT,
            credential=self.credential
        )
        
        # Get file system client (workspace is the filesystem)
        self.file_system_client = self.service_client.get_file_system_client(
            file_system=workspace_name
        )
        
        print(f"✓ LakehouseClient initialized for workspace: {workspace_name}")
        print(f"  Using Service Principal: {client_id[:8]}...")
    
    def download_file_as_bytes(
        self, 
        folder_name: str, 
        file_name: str
    ) -> Optional[bytes]:
        """
        Download a file from lakehouse and return its content as bytes.
        
        Parameters:
        - folder_name: Folder path in lakehouse
        - file_name: Name of the file to download
        
        Returns:
        - bytes: File content as bytes
        """
        try:
            # Construct full path
            file_path = f"{self.lakehouse_name}.Lakehouse/{folder_name}/{file_name}"
            
            print(f"Downloading: {file_path}")
            
            # Get file client
            file_client = self.file_system_client.get_file_client(file_path)
            
            # Download file
            download = file_client.download_file()
            file_bytes = download.readall()
            
            print(f"✓ Downloaded {len(file_bytes):,} bytes")
            
            return file_bytes
            
        except ResourceNotFoundError:
            print(f"✗ File not found: {folder_name}/{file_name}")
            raise
        except Exception as e:
            print(f"✗ Download failed: {str(e)}")
            raise


# ==================== TRACKER READER ====================
def get_pipeline_tracker_records(
    client: LakehouseClient,
    tracker_folder: str,
    tracker_filename: str,
) -> List[Dict]:
    """
    Read pipeline tracker Excel from lakehouse and return filtered records.
    """
    
    print(f"\nReading tracker: {tracker_folder}/{tracker_filename}")
    
    # Download Excel file as bytes
    file_bytes = client.download_file_as_bytes(
        folder_name=tracker_folder,
        file_name=tracker_filename,
    )
    
    if not file_bytes:
        raise ValueError("Downloaded file is empty")
    
    # Load Excel into pandas DataFrame
    df = pd.read_excel(io.BytesIO(file_bytes), engine='openpyxl')
    
    print(f"✓ Loaded Excel: {len(df)} rows, {len(df.columns)} columns")
    print(f"  Available columns: {list(df.columns)}")
    
    # Validate required columns exist
    missing_columns = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_columns:
        raise ValueError(f"Missing required columns: {missing_columns}")
    
    print(f"✓ All required columns found")
    
    # Filter to only required columns
    df_filtered = df[REQUIRED_COLUMNS].copy()
    
    # Convert to list of dicts
    records = df_filtered.to_dict(orient="records")
    
    print(f"✓ Extracted {len(records)} records with {len(REQUIRED_COLUMNS)} columns")
    
    return records


# ==================== TRACKER READER ====================
def get_placement_pipeline_tracker_records(
    client: LakehouseClient,
    tracker_folder: str,
    tracker_filename: str,
) -> List[Dict]:
    """
    Read pipeline tracker Excel from lakehouse and return filtered records.
    """
    
    print(f"\nReading tracker: {tracker_folder}/{tracker_filename}")
    
    # Download Excel file as bytes
    file_bytes = client.download_file_as_bytes(
        folder_name=tracker_folder,
        file_name=tracker_filename,
    )
    
    if not file_bytes:
        raise ValueError("Downloaded file is empty")
    
    # Load Excel into pandas DataFrame
    df = pd.read_excel(io.BytesIO(file_bytes), engine='openpyxl')
    
    print(f"✓ Loaded Excel: {len(df)} rows, {len(df.columns)} columns")
    print(f"  Available columns: {list(df.columns)}")
    
    # Validate required columns exist
    missing_columns = [col for col in PLACEMENT_REQUIRED_COLUMNS if col not in df.columns]
    if missing_columns:
        raise ValueError(f"Missing required columns: {missing_columns}")
    
    print(f"✓ All required columns found")
    
    # Filter to only required columns
    df_filtered = df[PLACEMENT_REQUIRED_COLUMNS].copy()
    
    # Convert to list of dicts
    records = df_filtered.to_dict(orient="records")
    
    print(f"✓ Extracted {len(records)} records with {len(PLACEMENT_REQUIRED_COLUMNS)} columns")
    
    return records



# ==================== MAIN TEST ====================
def main():
    """Test the lakehouse tracker reading functionality"""
    
    print("=" * 60)
    print("PIPELINE TRACKER READER - TEST")
    print("=" * 60)
    
    try:
        # Step 1: Initialize client with Service Principal
        print("\n[1] Initializing Lakehouse Client...")
        client = LakehouseClient(
            workspace_name=WORKSPACE_NAME,
            lakehouse_name=LAKEHOUSE_NAME,
            tenant_id=AZURE_TENANT_ID,
            client_id=AZURE_CLIENT_ID,
            client_secret=AZURE_CLIENT_SECRET
        )
        
        # Step 2: Read tracker records
        print("\n[2] Reading Pipeline Tracker...")
        records = get_pipeline_tracker_records(
            client=client,
            tracker_folder=TRACKER_FOLDER,
            tracker_filename=TRACKER_FILENAME,
        )
        
        # Step 3: Display results
        print("\n[3] Results:")
        print("=" * 60)
        print(f"Total records: {len(records)}\n")
        
        for i, record in enumerate(records, 1):
            print(f"Record {i}:")
            print(f"  File Name: {record['file_name']}")
            print(f"  Campus: {record['campus_name']}")
            print(f"  Index: {record['index_name']}")
            print(f"  Base File: {record['base_file']}")
            print(f"  Processed: {record['processed']}")
            path_display = record['file_path'][:80] + "..." if len(record['file_path']) > 80 else record['file_path']
            print(f"  Path: {path_display}")
            print()
        
        print("=" * 60)
        print("✓ TEST COMPLETED SUCCESSFULLY")
        print("=" * 60)
        
        return records
        
    except ValueError as e:
        print(f"\n✗ Configuration Error: {str(e)}")
        print("\nTo fix this, create a .env file or set environment variables:")
        print("  export AZURE_TENANT_ID='your-tenant-id'")
        print("  export AZURE_CLIENT_ID='your-client-id'")
        print("  export AZURE_CLIENT_SECRET='your-client-secret'")
        return None
        
    except Exception as e:
        print("\n" + "=" * 60)
        print("✗ TEST FAILED")
        print("=" * 60)
        print(f"Error: {str(e)}")
        import traceback
        traceback.print_exc()
        return None


# if __name__ == "__main__":
#     print("\nConfiguration:")
#     print(f"  Workspace: {WORKSPACE_NAME}")
#     print(f"  Lakehouse: {LAKEHOUSE_NAME}")
#     print(f"  File path: {TRACKER_FOLDER}/{TRACKER_FILENAME}")
    
#     # Check if credentials are set
#     if AZURE_TENANT_ID and AZURE_CLIENT_ID and AZURE_CLIENT_SECRET:
#         print(f"  Tenant ID: {AZURE_TENANT_ID[:8]}...")
#         print(f"  Client ID: {AZURE_CLIENT_ID[:8]}...")
#         print(f"  ✓ Credentials loaded from environment")
#     else:
#         print("\n⚠ WARNING: Service Principal credentials not found!")
#         print("Set these environment variables before running:")
#         print("  AZURE_TENANT_ID")
#         print("  AZURE_CLIENT_ID")
#         print("  AZURE_CLIENT_SECRET")
    
#     print()
#     main()
