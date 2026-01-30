# from fastapi import APIRouter, HTTPException
# from typing import Optional

# from models import ChatMessage, ChatResponse, ConversationHistory
# from services import get_conversation_service

# # Create router instance
# router = APIRouter(
#     prefix="/api/chat",          # All endpoints will start with /api/chat
#     tags=["chat"],               # Groups endpoints in docs
#     responses={
#         404: {"description": "Not found"},
#         500: {"description": "Internal server error"}
#     }
# )

# # === CHAT ENDPOINTS ===

# @router.post("/message", response_model=ChatResponse)
# async def send_chat_message(message: ChatMessage):
#     """
#     Send a chat message and get AI response
    
#     This endpoint:
#     1. Receives user message
#     2. Processes with Azure AI (like your Streamlit app)
#     3. Returns AI response
#     """
#     try:
#         conversation_service = get_conversation_service()
#         response = await conversation_service.process_message(
#             content=message.content,
#             session_id=message.session_id,
#             campus=message.campus
#         )
#         return response
#     except Exception as e:
#         raise HTTPException(status_code=500, detail=f"Chat processing error: {str(e)}")

# @router.get("/history/{session_id}", response_model=Optional[ConversationHistory])
# async def get_chat_history(session_id: str):
#     """
#     Get conversation history for a session
#     """
#     try:
#         conversation_service = get_conversation_service()
#         history = conversation_service.get_conversation_history(session_id)
#         if not history:
#             raise HTTPException(status_code=404, detail="Conversation not found")
#         return history
#     except HTTPException:
#         raise
#     except Exception as e:
#         raise HTTPException(status_code=500, detail=f"Error retrieving history: {str(e)}")

# # === ADDITIONAL CHAT ENDPOINTS (You can add more) ===

# @router.delete("/history/{session_id}")
# async def delete_chat_history(session_id: str):
#     """Delete conversation history for a session"""
#     try:
#         # You can implement this in your conversation_service
#         conversation_service = get_conversation_service()
#         success = conversation_service.delete_conversation(session_id)
#         if not success:
#             raise HTTPException(status_code=404, detail="Conversation not found")
#         return {"message": f"Conversation {session_id} deleted successfully"}
#     except HTTPException:
#         raise
#     except Exception as e:
#         raise HTTPException(status_code=500, detail=f"Error deleting conversation: {str(e)}")

# @router.get("/sessions")
# async def get_active_sessions():
#     """Get list of active chat sessions"""
#     try:
#         conversation_service = get_conversation_service()
#         sessions = conversation_service.get_active_sessions()
#         return {"active_sessions": sessions, "count": len(sessions)}
#     except Exception as e:
#         raise HTTPException(status_code=500, detail=f"Error retrieving sessions: {str(e)}")

import re
import math
import logging
from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Form
from typing import Optional, List

from models import ChatMessage, ChatResponse, ConversationHistory, BatchUploadResponse, PipelineTrackerResponse, PipelineTrackerRecord, DataPurgingRequest, DataPurgingResponse, PipelineTrackerRecordPlacement, PipelineTrackerResponsePlacement, UpdateBaseFileRequest, UpdateBaseFileResponse, BaseFileUploadResponse
from services import get_conversation_service
from config import settings
from config.lakehouse_client import LakehouseClient
from services.placement_function import process_placement_files
from services.prospectus_function import process_prospectus_files
from services.upload_base_file import process_base_file_upload
from services.pipeline_tracker import LakehouseClient as PipelineLakehouseClient, get_pipeline_tracker_records, get_placement_pipeline_tracker_records
from services.data_purging_azure_ai_search import delete_documents_by_doc_id
from services.update_base_file import LakehouseClientBaseFile, update_base_file_in_tracker, WORKSPACE_NAME, LAKEHOUSE_NAME, AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET

# Create a dedicated API timing logger that outputs to console for server visibility
logger = logging.getLogger("amity_api_timing")
logger.setLevel(logging.DEBUG)
logger.propagate = False  # Prevent duplicate logs to root logger
if not any(isinstance(h, logging.StreamHandler) for h in logger.handlers):
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
    logger.addHandler(console_handler)

# Phone validation pattern for lead lookups
PHONE_PATTERN = re.compile(r'^\+?\d{10,15}$')


# Create router instance
router = APIRouter(
    prefix="/api/chat",          # All endpoints will start with /api/chat
    tags=["chat"],               # Groups endpoints in docs
    responses={
        401: {"description": "Unauthorized"},
        404: {"description": "Not found"},
        500: {"description": "Internal server error"},
        503: {"description": "Service unavailable"}
    }
)

# === CHAT ENDPOINTS ===

@router.post("/message", response_model=ChatResponse)
async def send_chat_message(message: ChatMessage):
    """
    Send a chat message and get AI response
    
    This endpoint:
    1. Receives user message
    2. Processes with Azure AI (like your Streamlit app)
    3. Returns AI response
    """
    import time
    api_start = time.time()
    logger.info(f"\n{'='*80}")
    logger.info(f"⏱️  [API ENDPOINT START] /api/chat/message | {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
    logger.info(f"   Session: {message.session_id[:16]}..." if message.session_id else "   Session: None")
    logger.info(f"   Campus: {message.campus}")
    logger.info(f"   Query: '{message.content[:50]}...'" if len(message.content) > 50 else f"   Query: '{message.content}'")
    logger.info(f"{'='*80}")

    conversation_service = get_conversation_service()

    # =====================================================================
    # 404 NOT FOUND - Session ID required
    # =====================================================================
    if not message.session_id or not message.session_id.strip():
        raise HTTPException(
            status_code=404,
            detail="Session not found. Please provide a valid session ID."
        )

    # =====================================================================
    # 401 UNAUTHORIZED - basic email-based gate
    # =====================================================================
    if not message.email or not message.email.strip():
        raise HTTPException(
            status_code=401,
            detail="Unauthorized: email is required to access this endpoint."
        )

    # =====================================================================
    # Process Message
    # =====================================================================
    try:
        response = await conversation_service.process_message(
            content=message.content,
            session_id=message.session_id,
            campus=message.campus,
            email=message.email
        )
        api_duration = time.time() - api_start
        logger.info(f"\n{'='*80}")
        logger.info(f"⏱️  [API ENDPOINT END] /api/chat/message | Total: {api_duration:.2f}s")
        logger.info(f"   Intent: {response.intent}")
        logger.info(f"   Response Length: {len(response.content)} chars")
        logger.info(f"{'='*80}\n")
        return response
    except Exception as e:
        api_duration = time.time() - api_start
        logger.info(f"⏱️  [API ENDPOINT ERROR] Duration: {api_duration:.2f}s | Error: {str(e)[:100]}")
        # Check for specific service errors that should map to 503
        error_str = str(e).lower()
        if "unable to connect" in error_str or "azure" in error_str or "service not available" in error_str:
            raise HTTPException(
                status_code=503,
                detail="Azure AI service unavailable. Please try again in a moment."
            )
        # Default to 500 for unexpected errors
        raise HTTPException(
            status_code=500, 
            detail=f"Chat processing error: {str(e)}"
        )

@router.get("/history/{session_id}", response_model=Optional[ConversationHistory])
async def get_chat_history(session_id: str):
    """
    Get conversation history for a session
    """
    try:
        conversation_service = get_conversation_service()
        history = conversation_service.get_conversation_history(session_id)
        if not history:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return history
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving history: {str(e)}")

# === ADDITIONAL CHAT ENDPOINTS (You can add more) ===

@router.delete("/history/{session_id}")
async def delete_chat_history(session_id: str):
    """Delete conversation history for a session"""
    conversation_service = get_conversation_service()
    
    success = conversation_service.delete_conversation(session_id)
    
    if success:
        return {"status": "success", "message": f"Session {session_id} deleted"}
    else:
        return {"status": "error", "message": f"Session {session_id} not found"}



# =====================================================================
#                    LEADS ENDPOINTS - Fabric SQL Database
#         Stores lead data in Microsoft Fabric SQL Database
# =====================================================================
from fastapi import Response
from services import LeadIn, Lead, LeadResponse, upsert_lead, get_lead_by_phone, leads_health as _leads_health


@router.post("/leads", response_model=LeadResponse, status_code=201)
async def create_or_update_lead(lead: LeadIn):
    """
    Create or update a lead in Fabric SQL Database (phone is the primary key).
    
    Request Body:
    - name: Full name (2-80 characters)
    - email: Valid email address
    - phone: Phone number (10-16 digits, with optional +)
    
    Response:
    - 201: Lead created successfully
    - 200: Lead updated or no changes
    
    Returns:
    - result: "created" | "updated" | "no_change"
    - lead: Complete lead object with visits and events history
    """
    try:
        result, obj = upsert_lead(lead)
        if result == "created":
            return {"result": result, "lead": obj}
        else:
            return Response(
                content=LeadResponse(result=result, lead=obj).model_dump_json(),
                media_type="application/json",
                status_code=200,
            )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lead upsert failed: {e}")

@router.get("/leads/{phone}", response_model=Lead)
async def get_lead(phone: str):
    """
    Fetch a single lead by phone number from Fabric SQL Database.
    
    Parameters:
    - phone: Phone number (will be normalized automatically)
    
    Returns:
    - Lead object with all details including visits and events history
    - 404 if lead not found
    """
    normalized_phone = phone.strip()
    if not PHONE_PATTERN.match(normalized_phone):
        raise HTTPException(
            status_code=422,
            detail="Invalid phone number. Expected optional '+' followed by 10-15 digits.",
        )

    try:
        lead = get_lead_by_phone(normalized_phone)
        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")
        return lead
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving lead: {e}")

# =====================================================================
#                    FILE UPLOAD ENDPOINTS - Lakehouse
#         Upload placement and prospectus files to Microsoft Fabric Lakehouse
# =====================================================================

# Global lakehouse client instance
_lakehouse_client = None

def get_lakehouse_client() -> LakehouseClient:
    """
    FastAPI dependency to get or create LakehouseClient instance.
    """
    global _lakehouse_client
    
    if _lakehouse_client is None:
        # Validate required settings
        required_settings = [
            settings.LAKEHOUSE_TENANT_ID,
            settings.LAKEHOUSE_CLIENT_ID,
            settings.LAKEHOUSE_CLIENT_SECRET,
            settings.LAKEHOUSE_WORKSPACE_NAME,
            settings.LAKEHOUSE_NAME,
        ]
        
        if not all(required_settings):
            raise HTTPException(
                status_code=500,
                detail="Lakehouse configuration is incomplete. Please check environment variables."
            )
        
        _lakehouse_client = LakehouseClient(
            tenant_id=settings.LAKEHOUSE_TENANT_ID,
            client_id=settings.LAKEHOUSE_CLIENT_ID,
            client_secret=settings.LAKEHOUSE_CLIENT_SECRET,
            workspace_name=settings.LAKEHOUSE_WORKSPACE_NAME,
            lakehouse_name=settings.LAKEHOUSE_NAME,
        )
    
    return _lakehouse_client


@router.post("/placement/upload", response_model=BatchUploadResponse)
async def upload_placement_files(
    files: List[UploadFile] = File(...),
    client: LakehouseClient = Depends(get_lakehouse_client),
):
    """
    Upload placement files to Microsoft Fabric Lakehouse.
    
    This endpoint:
    - Accepts multiple files for upload
    - Validates file sizes
    - Uploads files to the placement folder in the lakehouse
    - Returns batch upload results
    
    Parameters:
    - files: List of files to upload (PDF, DOC, DOCX, TXT)
    
    Returns:
    - BatchUploadResponse with upload results for each file
    """
    
    
    try:
        result = await process_placement_files(
            files=files,
            client=client,
            settings=settings,
        )
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Placement file upload failed: {str(e)}"
        )


@router.post("/prospectus/upload", response_model=BatchUploadResponse)
async def upload_prospectus_files(
    files: List[UploadFile] = File(...),
    client: LakehouseClient = Depends(get_lakehouse_client),
):
    """
    Upload prospectus files to Microsoft Fabric Lakehouse.
    
    This endpoint:
    - Accepts multiple files for upload
    - Validates file sizes
    - Uploads files to the prospectus folder in the lakehouse
    - Returns batch upload results
    
    Parameters:
    - files: List of files to upload (PDF, DOC, DOCX, TXT)
    
    Returns:
    - BatchUploadResponse with upload results for each file
    """
    
    
    try:
        result = await process_prospectus_files(
            files=files,
            client=client,
            settings=settings,
        )
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Prospectus file upload failed: {str(e)}"
        )

# =====================================================================
#                    Welcome Message Endpoint
# =====================================================================


@router.get("/welcome-message")
async def get_welcome_message():
    """
    Get the welcome message configured in settings.
    """
    try:    
        welcome_message = """Welcome to Amity! I’m Ami, your AI-powered Admission Assistant.
        I’m here 24×7 to support you with program information, eligibility, fees, scholarships, and the admission process.
        How may I help you today?"""

        return {"welcome_message": welcome_message}
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error retrieving welcome message: {str(e)}"
        )

# =====================================================================
#                    Pipeline Tracker Endpoint
#         Read pipeline tracker Excel from Microsoft Fabric Lakehouse
# =====================================================================

# Global pipeline lakehouse client instance (for reading files)
_pipeline_lakehouse_client = None

def get_pipeline_lakehouse_client() -> PipelineLakehouseClient:
    """
    FastAPI dependency to get or create PipelineLakehouseClient instance.
    This client uses DataLakeServiceClient for reading files from the lakehouse.
    """
    global _pipeline_lakehouse_client
    
    if _pipeline_lakehouse_client is None:
        # Validate required settings
        required_settings = [
            settings.LAKEHOUSE_TENANT_ID,
            settings.LAKEHOUSE_CLIENT_ID,
            settings.LAKEHOUSE_CLIENT_SECRET,
            settings.LAKEHOUSE_WORKSPACE_NAME,
            settings.LAKEHOUSE_NAME,
        ]
        
        if not all(required_settings):
            raise HTTPException(
                status_code=500,
                detail="Lakehouse configuration is incomplete. Please check environment variables."
            )
        
        _pipeline_lakehouse_client = PipelineLakehouseClient(
            workspace_name=settings.LAKEHOUSE_WORKSPACE_NAME,
            lakehouse_name=settings.LAKEHOUSE_NAME,
            tenant_id=settings.LAKEHOUSE_TENANT_ID,
            client_id=settings.LAKEHOUSE_CLIENT_ID,
            client_secret=settings.LAKEHOUSE_CLIENT_SECRET,
        )
    
    return _pipeline_lakehouse_client


@router.get("/pipeline_tracker", response_model=PipelineTrackerResponse)
async def get_pipeline_tracker(
    client: PipelineLakehouseClient = Depends(get_pipeline_lakehouse_client),
):
    """
    Get pipeline tracker records from Microsoft Fabric Lakehouse.
    
    This endpoint:
    - Downloads the pipeline tracker Excel file from the lakehouse
    - Extracts records with required columns (file_name, file_path, campus_name, index_name, base_file, processed)
    - Returns all pipeline tracker records
    
    Returns:
    - PipelineTrackerResponse with total_records count and list of records
    """
    try:
        # Default tracker folder and filename (can be made configurable later)
        tracker_folder = "Files/prospectus_tracking"
        tracker_filename = "pipeline_tracker.xlsx"
        
        # Get pipeline tracker records
        records_dict = get_pipeline_tracker_records(
            client=client,
            tracker_folder=tracker_folder,
            tracker_filename=tracker_filename,
        )
        
        # Clean and convert records - handle mixed types from Excel (bool, str, None, etc.)
        cleaned_records = []
        for record in records_dict:
            cleaned_record = {}
            for key, value in record.items():
                # Handle NaN/None values from pandas - convert to None
                if value is None:
                    cleaned_record[key] = None
                # Handle pandas NaN (float('nan'))
                elif isinstance(value, float) and math.isnan(value):
                    cleaned_record[key] = None
                else:
                    # Keep value as-is (bool, str, int, etc.)
                    cleaned_record[key] = value
            cleaned_records.append(cleaned_record)
        
        # Convert dict records to Pydantic models
        records = [PipelineTrackerRecord(**record) for record in cleaned_records]
        
        return PipelineTrackerResponse(
            total_records=len(records),
            records=records
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Pipeline tracker retrieval failed: {str(e)}"
        )
    
 


# ========# =====================================================================
#                    PLACEMENT TRACKER ENDPOINT
# =====================================================================


@router.get("/placement_pipeline_tracker", response_model=PipelineTrackerResponsePlacement)
async def get_pipeline_tracker(
    client: PipelineLakehouseClient = Depends(get_pipeline_lakehouse_client),
):
    """
    Get pipeline tracker records from Microsoft Fabric Lakehouse.
    
    This endpoint:
    - Downloads the pipeline tracker Excel file from the lakehouse
    - Extracts records with required columns (file_name, file_path, campus_name, index_name, base_file, processed)
    - Returns all pipeline tracker records
    
    Returns:
    - PipelineTrackerResponse with total_records count and list of records
    """
    try:
        # Default tracker folder and filename (can be made configurable later)
        tracker_folder = "Files/placements_tracking"
        tracker_filename = "placements_pipeline_tracker.xlsx"
        
        # Get pipeline tracker records
        records_dict = get_placement_pipeline_tracker_records(
            client=client,
            tracker_folder=tracker_folder,
            tracker_filename=tracker_filename,
        )
        
        # Clean and convert records - handle mixed types from Excel (bool, str, None, etc.)
        cleaned_records = []
        for record in records_dict:
            cleaned_record = {}
            for key, value in record.items():
                # Handle NaN/None values from pandas - convert to None
                if value is None:
                    cleaned_record[key] = None
                # Handle pandas NaN (float('nan'))
                elif isinstance(value, float) and math.isnan(value):
                    cleaned_record[key] = None
                else:
                    # Keep value as-is (bool, str, int, etc.)
                    cleaned_record[key] = value
            cleaned_records.append(cleaned_record)
        
        # Convert dict records to Pydantic models
        records = [PipelineTrackerRecordPlacement(**record) for record in cleaned_records]
        
        return PipelineTrackerResponsePlacement(
            total_records=len(records),
            records=records
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Pipeline tracker retrieval failed: {str(e)}"
        )




# =============================================================
#                    Data Purging Endpoint
#         Delete documents from Azure AI Search by doc_id
# =====================================================================

@router.post("/data_purging_ai_search", response_model=DataPurgingResponse)
async def purge_azure_search_data(request: DataPurgingRequest):
    """
    Delete documents from Azure AI Search index by doc_id.
    
    This endpoint:
    - Accepts doc_id and index_name
    - Deletes all documents matching the doc_id in batches
    - Returns detailed deletion results
    
    Parameters:
    - doc_id: The doc_id value to filter and delete by
    - index_name: Azure Search index name
    
    Returns:
    - DataPurgingResponse with deletion results including:
      - success: Whether the operation succeeded
      - total_deleted: Number of documents deleted
      - batches_processed: Number of batches processed
      - message: Status message
      - error: Error message (if any)
    """
    try:
        # Validate Azure Search configuration
        if not settings.AZURE_SEARCH_ENDPOINT or not settings.AZURE_SEARCH_KEY:
            raise HTTPException(
                status_code=500,
                detail="Azure Search configuration is incomplete. Please check environment variables."
            )
        
        # Call the deletion function (always performs actual deletion)
        result = delete_documents_by_doc_id(
            doc_id=request.doc_id,
            index_name=request.index_name,
            endpoint=settings.AZURE_SEARCH_ENDPOINT,
            admin_key=settings.AZURE_SEARCH_KEY,
            dry_run=False
        )
        
        # If deletion failed, return error response
        if not result['success']:
            raise HTTPException(
                status_code=500,
                detail=result.get('error', 'Deletion failed')
            )
        
        # Return successful response
        return DataPurgingResponse(
            success=result['success'],
            total_deleted=result['total_deleted'],
            batches_processed=result['batches_processed'],
            doc_id=result['doc_id'],
            index_name=result['index_name'],
            message=result['message'],
            error=result.get('error')
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Data purging failed: {str(e)}"
        )
    
# =====================================================================


# =====================================================================
#                    UPDATE BASE FILE ENDPOINT
#         Update base_file field in pipeline tracker Excel
# =====================================================================

# Global base file lakehouse client instance
_base_file_lakehouse_client = None

def get_base_file_lakehouse_client() -> LakehouseClientBaseFile:
    """
    FastAPI dependency to get or create LakehouseClientBaseFile instance.
    """
    global _base_file_lakehouse_client
    
    if _base_file_lakehouse_client is None:
        # Validate required settings
        if not all([AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET]):
            raise HTTPException(
                status_code=500,
                detail="Lakehouse configuration is incomplete. Please check environment variables."
            )
        
        _base_file_lakehouse_client = LakehouseClientBaseFile(
            workspace_name=WORKSPACE_NAME,
            lakehouse_name=LAKEHOUSE_NAME,
            tenant_id=AZURE_TENANT_ID,
            client_id=AZURE_CLIENT_ID,
            client_secret=AZURE_CLIENT_SECRET,
        )
    
    return _base_file_lakehouse_client


@router.post("/upload_base_file", response_model=BaseFileUploadResponse)
async def upload_base_file(
    campus_name: str = Form(...),
    index_name: str = Form(...),
    files: List[UploadFile] = File(...),
    upload_client: LakehouseClient = Depends(get_lakehouse_client),
    tracker_client: LakehouseClientBaseFile = Depends(get_base_file_lakehouse_client),
):
    """
    Upload a single base file to Microsoft Fabric Lakehouse and add record to pipeline tracker.
    
    This endpoint:
    - Accepts exactly ONE file for upload
    - Validates file size
    - Uploads file to the prospectus folder in the lakehouse (same location as prospectus files)
    - Automatically adds a new record to the pipeline tracker with:
      - file_name and file_path from upload
      - campus_name and index_name from form data
      - doc_id auto-generated as unique UUID
      - base_file set to True
      - processed set to False
    - Returns combined upload and tracker update results
    
    Parameters:
    - campus_name: Campus name for the tracker record (required form field)
    - index_name: Azure Search index name for the tracker record (required form field)
    - files: Single file to upload (PDF, DOC, DOCX, TXT)
    
    Returns:
    - BaseFileUploadResponse with upload and tracker update results
    """
    
    try:
        result = await process_base_file_upload(
            files=files,
            campus_name=campus_name,
            index_name=index_name,
            client=upload_client,
            tracker_client=tracker_client,
            settings=settings,
        )
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Base file upload failed: {str(e)}"
        )


@router.post("/update_base_file", response_model=UpdateBaseFileResponse)
async def update_base_file(
    request: UpdateBaseFileRequest,
    client: LakehouseClientBaseFile = Depends(get_base_file_lakehouse_client),
):
    """
    Update the base_file field in the pipeline tracker Excel.
    
    This endpoint:
    - Accepts a file_name (which is the file_path in the tracker)
    - Sets base_file=TRUE for the specified file
    - Sets base_file=FALSE for all other files
    - Uploads the updated Excel back to the Lakehouse
    
    Parameters:
    - file_name: The file_path that should have base_file=TRUE
    
    Returns:
    - UpdateBaseFileResponse with success status and details
    """
    try:
        # Default tracker folder and filename
        tracker_folder = "Files/prospectus_tracking"
        tracker_filename = "pipeline_tracker.xlsx"
        
        # Update base_file in tracker
        updated_df = update_base_file_in_tracker(
            client=client,
            target_file_path=request.file_name,
            tracker_folder=tracker_folder,
            tracker_filename=tracker_filename,
        )
        
        return UpdateBaseFileResponse(
            success=True,
            message=f"Successfully updated base_file for: {request.file_name}",
            updated_file=request.file_name,
            total_records=len(updated_df),
            error=None
        )
    except ValueError as e:
        # Handle specific errors like file not found
        raise HTTPException(
            status_code=404,
            detail=str(e)
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Update base file failed: {str(e)}"
        )