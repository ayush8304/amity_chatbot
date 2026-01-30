"""
Service for uploading base files and adding records to pipeline tracker.
Combines file upload functionality with tracker record creation.
"""

import io
import os
import tempfile
import uuid
from typing import List

import pandas as pd
from fastapi import HTTPException, UploadFile, status

from config.lakehouse_client import LakehouseClient
from services.update_base_file import LakehouseClientBaseFile, TRACKER_FOLDER, TRACKER_FILENAME
from models import BaseFileUploadResponse

import logging

logger = logging.getLogger(__name__)


def add_record_to_tracker(
    client: LakehouseClientBaseFile,
    file_name: str,
    file_path: str,
    campus_name: str,
    index_name: str,
    tracker_folder: str = TRACKER_FOLDER,
    tracker_filename: str = TRACKER_FILENAME,
) -> tuple[pd.DataFrame, str]:
    """
    Add a new record to the pipeline tracker Excel.
    
    Parameters:
    - client: LakehouseClientBaseFile instance
    - file_name: Original filename
    - file_path: Full lakehouse path
    - campus_name: Campus name for the tracker
    - index_name: Azure Search index name
    - tracker_folder: Folder path in lakehouse (default from config)
    - tracker_filename: Excel filename (default from config)
    
    Returns:
    - tuple: (Updated DataFrame, generated doc_id)
    """
    logger.info(f"Adding new record to tracker for file: {file_name}")
    
    # Generate unique doc_id
    doc_id = str(uuid.uuid4())
    logger.info(f"Generated doc_id: {doc_id}")
    
    # Step 1: Download existing Excel file
    logger.info("[1] Downloading existing tracker...")
    file_bytes = client.download_file_as_bytes(
        folder_name=tracker_folder,
        file_name=tracker_filename
    )
    
    if not file_bytes:
        raise ValueError("Downloaded tracker file is empty")
    
    # Step 2: Load into pandas DataFrame
    logger.info("[2] Loading Excel into DataFrame...")
    df = pd.read_excel(io.BytesIO(file_bytes), engine='openpyxl')
    logger.info(f"✓ Loaded {len(df)} existing rows")
    
    # Step 3: Create new record
    logger.info("[3] Creating new tracker record...")
    new_record = {
        'file_name': file_name,
        'file_path': file_path,
        'campus_name': campus_name,
        'index_name': index_name,
        'doc_id': doc_id,
        'base_file': True,
        'processed': False,
        'processed_timestamp': None,
        'merged_json_path': None,
        'notes': None
    }
    
    # Append new row to DataFrame
    df = pd.concat([df, pd.DataFrame([new_record])], ignore_index=True)
    logger.info(f"✓ Added new record. Total rows: {len(df)}")
    
    # Step 4: Save to BytesIO buffer
    logger.info("[4] Saving updated Excel...")
    output_buffer = io.BytesIO()
    with pd.ExcelWriter(output_buffer, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Sheet1')
    
    output_bytes = output_buffer.getvalue()
    logger.info(f"✓ Created Excel file: {len(output_bytes):,} bytes")
    
    # Step 5: Upload back to Fabric
    logger.info("[5] Uploading updated tracker to Fabric...")
    client.upload_file_from_bytes(
        folder_name=tracker_folder,
        file_name=tracker_filename,
        file_bytes=output_bytes,
        overwrite=True
    )
    
    logger.info("✓ Tracker record added successfully")
    
    return df, doc_id


async def process_base_file_upload(
    files: List[UploadFile],
    campus_name: str,
    index_name: str,
    client: LakehouseClient,
    tracker_client: LakehouseClientBaseFile,
    settings,
) -> BaseFileUploadResponse:
    """
    Upload a single base file and add record to pipeline tracker.
    
    Parameters:
    - files: List[UploadFile] - should contain exactly one file
    - campus_name: Campus name for tracker
    - index_name: Azure Search index name for tracker
    - client: LakehouseClient - initialized Fabric lakehouse client for file upload
    - tracker_client: LakehouseClientBaseFile - client for tracker operations
    - settings: Settings - application settings containing folder paths and limits
    
    Returns:
    - BaseFileUploadResponse with upload and tracker update results
    """
    
    # Validate exactly one file
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No files provided",
        )
    
    if len(files) > 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only one file can be uploaded at a time for base file upload",
        )
    
    upload_file = files[0]
    logger.info(f"Received base file upload request: {upload_file.filename}")
    
    temp_file_path = None
    upload_success = False
    tracker_update_success = False
    lakehouse_path = None
    file_size_mb = None
    upload_duration = None
    tracker_message = None
    total_tracker_records = None
    generated_doc_id = None
    error_message = None
    
    try:
        # Step 1: Validate file size
        file_content = await upload_file.read()
        file_size = len(file_content)
        file_size_mb = round(file_size / (1024 * 1024), 2)
        
        if file_size > settings.max_file_size_bytes:
            logger.warning(
                f"File {upload_file.filename} exceeds size limit: {file_size} bytes"
            )
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=(
                    f"File {upload_file.filename} exceeds maximum size of "
                    f"{settings.MAX_FILE_SIZE_MB}MB"
                ),
            )
        
        # Step 2: Create temporary file
        suffix = os.path.splitext(upload_file.filename)[1]
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        temp_file.write(file_content)
        temp_file.close()
        temp_file_path = temp_file.name
        
        logger.info(f"Saved {upload_file.filename} to temp file: {temp_file_path}")
        
        # Step 3: Upload file to lakehouse
        logger.info("Uploading file to lakehouse...")
        result = client.upload_file(
            file_path=temp_file_path,
            folder_name="prospectus_raw_input_data",
            custom_filename=upload_file.filename,
        )
        
        if result["success"]:
            upload_success = True
            lakehouse_path = result.get("lakehouse_path")
            upload_duration = result.get("upload_duration_seconds")
            logger.info(f"✓ File uploaded successfully to: {lakehouse_path}")
        else:
            error_message = result.get("error", "Upload failed")
            logger.error(f"✗ Upload failed: {error_message}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Upload failed: {error_message}",
            )
        
        # Step 4: Add record to tracker (only if upload succeeded)
        logger.info("Adding record to pipeline tracker...")
        try:
            updated_df, generated_doc_id = add_record_to_tracker(
                client=tracker_client,
                file_name=upload_file.filename,
                file_path=lakehouse_path,
                campus_name=campus_name,
                index_name=index_name,
            )
            tracker_update_success = True
            total_tracker_records = len(updated_df)
            tracker_message = f"Successfully added record to tracker with doc_id: {generated_doc_id}"
            logger.info(f"✓ {tracker_message}")
        except Exception as tracker_error:
            # Log warning but don't fail the entire operation
            tracker_message = f"Tracker update failed: {str(tracker_error)}"
            logger.warning(f"⚠ {tracker_message}")
            # File is uploaded, so this is a partial success
        
        logger.info(
            f"Base file upload completed: upload_success={upload_success}, "
            f"tracker_success={tracker_update_success}"
        )
        
        return BaseFileUploadResponse(
            upload_success=upload_success,
            tracker_update_success=tracker_update_success,
            filename=upload_file.filename,
            lakehouse_path=lakehouse_path,
            file_size_mb=file_size_mb,
            upload_duration_seconds=upload_duration,
            tracker_message=tracker_message,
            total_tracker_records=total_tracker_records,
            doc_id=generated_doc_id,
            error=error_message,
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Unexpected error during base file upload: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Upload failed: {str(e)}",
        )
    
    finally:
        # Cleanup temporary file
        if temp_file_path:
            try:
                if os.path.exists(temp_file_path):
                    os.unlink(temp_file_path)
                    logger.debug(f"Cleaned up temp file: {temp_file_path}")
            except Exception as e:
                logger.warning(f"Failed to delete temp file {temp_file_path}: {str(e)}")
