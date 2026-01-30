from typing import List

import os
import tempfile

from fastapi import HTTPException, UploadFile, status

from config.lakehouse_client import LakehouseClient
from models import BatchUploadResponse, FileUploadResponse

import logging

logger = logging.getLogger(__name__)


async def process_prospectus_files(
    files: List[UploadFile],
    client: LakehouseClient,
    settings,
) -> BatchUploadResponse:
    """
    Core prospectus upload logic that can be reused from other APIs.

    Parameters:
    - files: List[UploadFile] - files to upload
    - client: LakehouseClient - initialized Fabric lakehouse client
    - settings: Settings - application settings containing folder paths and limits
    """

    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No files provided",
        )

    logger.info(f"Received prospectus data upload request with {len(files)} file(s)")

    temp_files = []
    file_paths = []

    try:
        # Save uploaded files to temp directory
        for upload_file in files:
            # Validate file size
            file_content = await upload_file.read()
            file_size = len(file_content)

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

            # Create temporary file
            suffix = os.path.splitext(upload_file.filename)[1]
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
            temp_file.write(file_content)
            temp_file.close()

            temp_files.append(temp_file.name)
            file_paths.append((temp_file.name, upload_file.filename))

            logger.info(f"Saved {upload_file.filename} to temp file: {temp_file.name}")

        # Upload files to lakehouse
        results = {
            "total": len(file_paths),
            "successful": 0,
            "failed": 0,
            "details": [],
        }

        for temp_path, original_filename in file_paths:
            result = client.upload_file(
                file_path=temp_path,
                folder_name=settings.PROSPECTUS_FOLDER_PATH,
                custom_filename=original_filename,
            )

            if result["success"]:
                results["successful"] += 1
            else:
                results["failed"] += 1

            results["details"].append(FileUploadResponse(**result))

        # Calculate total duration
        total_duration = sum(
            detail.upload_duration_seconds or 0 for detail in results["details"]
        )
        results["total_duration_seconds"] = round(total_duration, 2)

        logger.info(
            f"Prospectus upload completed: "
            f"{results['successful']}/{results['total']} successful"
        )

        return BatchUploadResponse(**results)

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Unexpected error during prospectus upload: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Upload failed: {str(e)}",
        )

    finally:
        # Cleanup temporary files
        for temp_file in temp_files:
            try:
                if os.path.exists(temp_file):
                    os.unlink(temp_file)
                    logger.debug(f"Cleaned up temp file: {temp_file}")
            except Exception as e:
                logger.warning(f"Failed to delete temp file {temp_file}: {str(e)}")


