"""
Authentication router for OTP-based login system.

Endpoints:
- POST /api/auth/login - Initiate OTP login
- POST /api/otp/verify - Verify OTP code
- POST /api/otp/resend - Resend OTP with cooldown
"""
import logging
from fastapi import APIRouter, HTTPException, status
from datetime import datetime

from models.otp_models import (
    LoginRequest,
    LoginResponse,
    OTPVerifyRequest,
    OTPVerifyResponse,
    OTPResendRequest,
    OTPResendResponse,
    ErrorResponse
)
from services.redis_otp_service import get_redis_otp_service
from services.amity_otp_service import get_amity_otp_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Authentication"])


@router.post(
    "/auth/login",
    response_model=LoginResponse,
    responses={
        400: {"model": ErrorResponse, "description": "Bad Request - Missing required fields"},
        500: {"model": ErrorResponse, "description": "Internal Server Error"},
        501: {"model": ErrorResponse, "description": "Amity OTP API Error"}
    },
    summary="Initiate OTP Login",
    description="Collect user metadata and trigger OTP generation via Amity API"
)
async def login(request: LoginRequest):
    """
    Initiate OTP login process
    
    - Validates input parameters
    - Determines delivery channel (SMS for +91, Email for international)
    - Calls Amity OTP generation API
    - Stores secret_key in Redis with 30-minute TTL
    """
    try:
        logger.info(f"Login request received for phone: {request.phone}")
        
        # Get services
        redis_service = get_redis_otp_service()
        amity_service = get_amity_otp_service()
        
        # Request OTP via Amity API
        otp_result = await amity_service.request_otp(
            phone=request.phone,
            email=request.email,
            country_code=request.country_code,
            name=request.name
        )
        
        if not otp_result or not otp_result.get('success'):
            logger.error(f"Amity OTP request failed for {request.phone}")
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail="Unable to request OTP API."
            )
        
        # Store session in Redis with bearer token
        stored = redis_service.store_otp_session(
            phone=request.phone,
            bearer_token=otp_result['bearer_token'],
            name=request.name,
            email=request.email,
            country_code=request.country_code
        )
        
        if not stored:
            logger.error(f"Failed to store OTP session in Redis for {request.phone}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to process identify request."
            )
        
        logger.info(f"OTP sent successfully to {request.phone}")
        
        return LoginResponse(
            status="pending_otp",
            message="OTP Sent"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error in login endpoint: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process identify request."
        )


@router.post(
    "/otp/verify",
    response_model=OTPVerifyResponse,
    responses={
        400: {"model": OTPVerifyResponse, "description": "OTP Validation Failed"},
        404: {"model": ErrorResponse, "description": "Session Not Found or Expired"},
        500: {"model": ErrorResponse, "description": "Internal Server Error"}
    },
    summary="Verify OTP",
    description="Verify the OTP code entered by the user"
)
async def verify_otp(request: OTPVerifyRequest):
    """
    Verify OTP code
    
    - Retrieves secret_key from Redis
    - Validates OTP via Amity API
    - Deletes Redis session on success
    - Returns verification result
    """
    try:
        logger.info(f"OTP verification request for phone: {request.phone}")
        
        # Get services
        redis_service = get_redis_otp_service()
        amity_service = get_amity_otp_service()
        
        # Retrieve session from Redis
        session = redis_service.get_otp_session(request.phone)
        
        if not session:
            logger.warning(f"No OTP session found for {request.phone}")
            return OTPVerifyResponse(
                status="session_expired",
                phone=request.phone,
                message="Session expired. Please initiate authentication again."
            )
        
        # Validate OTP via Amity API using bearer token
        is_valid = await amity_service.verify_otp(
            bearer_token=session['bearer_token'],
            otp=request.otp
        )
        
        if is_valid:
            # Delete session from Redis
            redis_service.delete_otp_session(request.phone)
            
            logger.info(f"OTP verified successfully for {request.phone}")
            
            return OTPVerifyResponse(
                status="verified",
                phone=request.phone,
                verified_at=datetime.utcnow().isoformat() + "Z",
                message="OTP success"
            )
        else:
            logger.warning(f"OTP validation failed for {request.phone}")
            
            return OTPVerifyResponse(
                status="failed",
                phone=request.phone,
                message="OTP failed"
            )
        
    except Exception as e:
        logger.error(f"Unexpected error in verify_otp endpoint: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to verify OTP right now."
        )


@router.post(
    "/otp/resend",
    response_model=OTPResendResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Session Not Found or Expired"},
        429: {"model": OTPResendResponse, "description": "Too Many Requests - Cooldown Active"},
        500: {"model": ErrorResponse, "description": "Internal Server Error"}
    },
    summary="Resend OTP",
    description="Resend OTP with 10-second cooldown protection"
)
async def resend_otp(request: OTPResendRequest):
    """
    Resend OTP code
    
    - Checks 10-second cooldown period
    - Reuses existing secret_key
    - Calls Amity API to resend OTP
    - Updates resend timestamp in Redis
    """
    try:
        logger.info(f"OTP resend request for phone: {request.phone}")
        
        # Get services
        redis_service = get_redis_otp_service()
        amity_service = get_amity_otp_service()
        
        # Retrieve session from Redis
        session = redis_service.get_otp_session(request.phone)
        
        if not session:
            logger.warning(f"No OTP session found for {request.phone}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="OTP not found for the provided session."
            )
        
        # Check resend cooldown
        can_resend, seconds_remaining = redis_service.check_resend_cooldown(request.phone)
        
        if not can_resend:
            logger.info(f"Resend cooldown active for {request.phone}: {seconds_remaining}s remaining")
            return OTPResendResponse(
                status="cooldown_active",
                message=f"Please wait {seconds_remaining} seconds before requesting a new OTP.",
                retry_after=seconds_remaining
            )
        
        # Check max resend attempts
        resend_count = redis_service.get_resend_count(request.phone)
        max_attempts = redis_service.max_resend_attempts
        
        if resend_count >= max_attempts:
            logger.warning(f"Max resend attempts reached for {request.phone}")
            return OTPResendResponse(
                status="max_attempts_reached",
                message="Maximum resend attempts reached. Please initiate authentication again.",
                retry_after=0
            )
        
        # Resend OTP via Amity API using bearer token
        resend_success = await amity_service.resend_otp(
            bearer_token=session['bearer_token']
        )
        
        if not resend_success:
            logger.error(f"Amity OTP resend failed for {request.phone}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to resend OTP right now."
            )
        
        # Update resend timestamp
        redis_service.update_resend_timestamp(request.phone)
        
        logger.info(f"OTP resent successfully to {request.phone}")
        
        return OTPResendResponse(
            status="success",
            message="OTP resent successfully",
            retry_after=0
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error in resend_otp endpoint: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to resend OTP right now."
        )
