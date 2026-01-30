"""
Function to update base_file field in pipeline tracker Excel stored in Fabric Lakehouse
"""

import io
import os
from typing import Optional
import pandas as pd
from azure.identity import ClientSecretCredential
from azure.storage.filedatalake import DataLakeServiceClient
from azure.core.exceptions import ResourceNotFoundError
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration (same as your existing code)
WORKSPACE_NAME = "amityfabric"
LAKEHOUSE_NAME = "amitychatbotfiles"
TRACKER_FOLDER = "Files/prospectus_tracking"
TRACKER_FILENAME = "pipeline_tracker.xlsx"
ONELAKE_ENDPOINT = "https://onelake.dfs.fabric.microsoft.com"

# Azure Service Principal credentials
AZURE_TENANT_ID = os.getenv("LAKEHOUSE_TENANT_ID")
AZURE_CLIENT_ID = os.getenv("LAKEHOUSE_CLIENT_ID")
AZURE_CLIENT_SECRET = os.getenv("LAKEHOUSE_CLIENT_SECRET")


class LakehouseClientBaseFile:
    """Client for interacting with Microsoft Fabric Lakehouse via OneLake"""

    def __init__(self, workspace_name: str, lakehouse_name: str,
                 tenant_id: str, client_id: str, client_secret: str):
        """Initialize lakehouse client with Service Principal credentials."""
        self.workspace_name = workspace_name
        self.lakehouse_name = lakehouse_name

        # Validate credentials
        if not all([tenant_id, client_id, client_secret]):
            raise ValueError(
                "Missing Service Principal credentials. "
                "Set LAKEHOUSE_TENANT_ID, LAKEHOUSE_CLIENT_ID, and LAKEHOUSE_CLIENT_SECRET."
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

        print(f"✓ LakehouseClientBaseFile initialized for workspace: {workspace_name}")

    def download_file_as_bytes(self, folder_name: str, file_name: str) -> Optional[bytes]:
        """Download a file from lakehouse and return its content as bytes."""
        try:
            file_path = f"{self.lakehouse_name}.Lakehouse/{folder_name}/{file_name}"
            print(f"Downloading: {file_path}")

            file_client = self.file_system_client.get_file_client(file_path)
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

    def upload_file_from_bytes(self, folder_name: str, file_name: str, 
                               file_bytes: bytes, overwrite: bool = True) -> None:
        """Upload a file to lakehouse from bytes."""
        try:
            file_path = f"{self.lakehouse_name}.Lakehouse/{folder_name}/{file_name}"
            print(f"Uploading: {file_path}")

            file_client = self.file_system_client.get_file_client(file_path)

            # Upload file
            file_client.upload_data(file_bytes, overwrite=overwrite)

            print(f"✓ Uploaded {len(file_bytes):,} bytes")
        except Exception as e:
            print(f"✗ Upload failed: {str(e)}")
            raise


def update_base_file_in_tracker(
    client: LakehouseClientBaseFile,
    target_file_path: str,
    tracker_folder: str = TRACKER_FOLDER,
    tracker_filename: str = TRACKER_FILENAME,
) -> pd.DataFrame:
    """
    Update the base_file column in pipeline tracker Excel.
    Sets base_file to TRUE for the specified file_path and FALSE for all others.

    Parameters:
    - client: LakehouseClientBaseFile instance
    - target_file_path: The file_path that should have base_file=TRUE
    - tracker_folder: Folder path in lakehouse (default from config)
    - tracker_filename: Excel filename (default from config)

    Returns:
    - pd.DataFrame: Updated dataframe
    """
    print(f"\n{'='*60}")
    print("UPDATING BASE_FILE IN TRACKER")
    print(f"{'='*60}")
    print(f"Target file_path: {target_file_path}\n")

    # Step 1: Download existing Excel file
    print("[1] Downloading existing tracker...")
    file_bytes = client.download_file_as_bytes(
        folder_name=tracker_folder,
        file_name=tracker_filename
    )

    if not file_bytes:
        raise ValueError("Downloaded file is empty")

    # Step 2: Load into pandas DataFrame
    print("\n[2] Loading Excel into DataFrame...")
    df = pd.read_excel(io.BytesIO(file_bytes), engine='openpyxl')
    print(f"✓ Loaded {len(df)} rows, {len(df.columns)} columns")

    # Validate base_file column exists
    if 'base_file' not in df.columns:
        raise ValueError("Column 'base_file' not found in Excel file")

    if 'file_path' not in df.columns:
        raise ValueError("Column 'file_path' not found in Excel file")

    # Step 3: Update base_file column
    print("\n[3] Updating base_file column...")

    # Check if target file_path exists
    matching_rows = df['file_path'] == target_file_path
    num_matches = matching_rows.sum()

    if num_matches == 0:
        print(f"⚠ WARNING: No rows found with file_path = '{target_file_path}'")
        print("Available file_paths:")
        for idx, path in enumerate(df['file_path'].values, 1):
            print(f"  {idx}. {path}")
        raise ValueError(f"Target file_path not found: {target_file_path}")

    # Set all base_file to False first
    df['base_file'] = False

    # Set target file_path to True
    df.loc[matching_rows, 'base_file'] = True

    print(f"✓ Updated {num_matches} row(s) to base_file=True")
    print(f"✓ Set {len(df) - num_matches} row(s) to base_file=False")

    # Step 4: Save to BytesIO buffer
    print("\n[4] Saving updated Excel...")
    output_buffer = io.BytesIO()
    with pd.ExcelWriter(output_buffer, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Sheet1')

    output_bytes = output_buffer.getvalue()
    print(f"✓ Created Excel file: {len(output_bytes):,} bytes")

    # Step 5: Upload back to Fabric
    print("\n[5] Uploading updated tracker to Fabric...")
    client.upload_file_from_bytes(
        folder_name=tracker_folder,
        file_name=tracker_filename,
        file_bytes=output_bytes,
        overwrite=True
    )

    print(f"\n{'='*60}")
    print("✓ BASE_FILE UPDATE COMPLETED SUCCESSFULLY")
    print(f"{'='*60}\n")

    # Display summary
    print("Summary of base_file column:")
    base_file_summary = df.groupby('base_file').size()
    for value, count in base_file_summary.items():
        print(f"  base_file={value}: {count} row(s)")

    print("\nRow with base_file=True:")
    true_rows = df[df['base_file'] == True][['file_name', 'file_path', 'campus_name', 'base_file']]
    for _, row in true_rows.iterrows():
        print(f"  - {row['file_name']} ({row.get('campus_name', 'N/A')})")

    return df


# ==================== USAGE EXAMPLE ====================

def main():
    """Example usage of the update_base_file_in_tracker function"""
    print("\nInitializing Lakehouse Client...")

    try:
        # Initialize client
        client = LakehouseClientBaseFile(
            workspace_name=WORKSPACE_NAME,
            lakehouse_name=LAKEHOUSE_NAME,
            tenant_id=AZURE_TENANT_ID,
            client_id=AZURE_CLIENT_ID,
            client_secret=AZURE_CLIENT_SECRET
        )

        # Update base_file for a specific file_path
        target_path = "Files/prospectus_raw_input_data/BLR 2025 Prospectus.pdf"

        updated_df = update_base_file_in_tracker(
            client=client,
            target_file_path=target_path
        )

        return updated_df

    except ValueError as e:
        print(f"\n✗ Configuration Error: {str(e)}")
        return None
    except Exception as e:
        print(f"\n✗ Error: {str(e)}")
        import traceback
        traceback.print_exc()
        return None


# Uncomment to run the example
if __name__ == "__main__":
    main()
