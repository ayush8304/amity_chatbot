from pydantic import BaseModel, EmailStr
from typing import Optional, List, Dict, Any
from datetime import datetime

# === CHAT MODELS ===

class ChatMessage(BaseModel):
    """Chat message from frontend"""
    content: str
    session_id: str
    campus: str
    user_id: Optional[str] = None
    email: Optional[str] = None  # Add this field

class ChatResponse(BaseModel):
    """Chat response to frontend"""
    content: str
    session_id: str
    timestamp: str
    campus: str
    
    # NEW: Intent classification fields
    intent: Optional[str] = None
    intent_confidence: Optional[float] = None
    intent_reasoning: Optional[str] = None

class ConversationHistory(BaseModel):
    """Full conversation history"""
    session_id: str
    messages: List[Dict[str, Any]]
    campus: str
    created_at: str
    last_updated: str

# === STUDENT MODELS ===

class StudentCreate(BaseModel):
    """Student form data from frontend"""
    name: str
    email: EmailStr
    phone: str
    city: Optional[str] = None
    course_interest: Optional[str] = None
    academic_year: Optional[str] = None
    preferred_campus: str
    message: Optional[str] = None

class StudentResponse(BaseModel):
    """Student data response"""
    inquiry_id: str
    name: str
    email: str
    phone: str
    city: Optional[str] = None
    course_interest: Optional[str] = None
    academic_year: Optional[str] = None
    preferred_campus: str
    message: Optional[str] = None
    submission_timestamp: str
    status: str = "new_inquiry"

# === UTILITY MODELS ===

class HealthResponse(BaseModel):
    """Health check response"""
    status: str
    timestamp: str
    version: str

class ErrorResponse(BaseModel):
    """Error response"""
    error: str
    detail: Optional[str] = None
    timestamp: str

# === FILE UPLOAD MODELS ===

class FileUploadResponse(BaseModel):
    """Response for a single file upload"""
    success: bool
    filename: str
    lakehouse_path: Optional[str] = None
    file_size_bytes: Optional[int] = None
    file_size_mb: Optional[float] = None
    upload_duration_seconds: Optional[float] = None
    error: Optional[str] = None
    status_code: Optional[int] = None

class BatchUploadResponse(BaseModel):
    """Response for batch file upload"""
    total: int
    successful: int
    failed: int
    total_duration_seconds: float
    details: List[FileUploadResponse]

# === PIPELINE TRACKER MODELS ===

class PipelineTrackerRecord(BaseModel):
    """Single pipeline tracker record"""
    file_name: str
    file_path: str
    campus_name: str
    index_name: str
    base_file: Any  # Can be bool, str, or other types from Excel
    processed: Any  # Can be bool, str, or other types from Excel
    doc_id: Optional[str] = None

class PipelineTrackerResponse(BaseModel):
    """Response for pipeline tracker endpoint"""
    total_records: int
    records: List[PipelineTrackerRecord]

class PipelineTrackerRecordPlacement(BaseModel):
    """Single pipeline tracker record"""
    file_name: str
    file_path: str
    index_name: str
    processed: Any  # Can be bool, str, or other types from Excel
    doc_id: Optional[str] = None

class PipelineTrackerResponsePlacement(BaseModel):
    """Response for pipeline tracker endpoint"""
    total_records: int
    records: List[PipelineTrackerRecordPlacement]

# === DATA PURGING MODELS ===

class DataPurgingRequest(BaseModel):
    """Request model for Azure AI Search data purging"""
    doc_id: str
    index_name: str

class DataPurgingResponse(BaseModel):
    """Response model for Azure AI Search data purging"""
    success: bool
    total_deleted: int
    batches_processed: int
    doc_id: str
    index_name: str
    message: str
    error: Optional[str] = None

# === UPDATE BASE FILE MODELS ===

class UpdateBaseFileRequest(BaseModel):
    """Request model for updating base file in pipeline tracker"""
    file_name: str  # The file_path that should have base_file=TRUE

class UpdateBaseFileResponse(BaseModel):
    """Response model for updating base file in pipeline tracker"""
    success: bool
    message: str
    updated_file: str
    total_records: int
    error: Optional[str] = None

# === UPLOAD BASE FILE MODELS ===

class BaseFileUploadResponse(BaseModel):
    """Response for base file upload and tracker update"""
    upload_success: bool
    tracker_update_success: bool
    filename: str
    lakehouse_path: Optional[str] = None
    file_size_mb: Optional[float] = None
    upload_duration_seconds: Optional[float] = None
    tracker_message: Optional[str] = None
    total_tracker_records: Optional[int] = None
    doc_id: Optional[str] = None  # The auto-generated doc_id
    error: Optional[str] = None