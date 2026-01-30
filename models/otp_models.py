"""
Pydantic models for OTP authentication system.
"""
from pydantic import BaseModel, EmailStr, Field, validator
from typing import Optional
from datetime import datetime
import re


class LoginRequest(BaseModel):
    """Request model for POST /api/auth/login"""
    phone: str = Field(..., description="Phone number with country code, e.g., 911234567890 or +911234567890")
    name: str = Field(..., min_length=1, max_length=255, description="Full name of the user")
    email: EmailStr = Field(..., description="Email address")
    country_code: str = Field(..., description="Country code, e.g., 91 or +91")

    @validator('phone')
    def validate_phone(cls, v):
        """Validate phone number format and auto-add + if missing"""
        # Remove any spaces
        v = v.strip().replace(' ', '')
        
        # If doesn't start with +, add it
        if not v.startswith('+'):
            v = '+' + v
        
        # Validate format: + followed by country code (1-4 digits) and number (6-14 digits)
        if not re.match(r'^\+\d{1,4}\d{6,14}$', v):
            raise ValueError('Phone number must be in format: +[country_code][number] or [country_code][number]')
        return v

    @validator('country_code')
    def validate_country_code(cls, v):
        """Validate country code format and auto-add + if missing"""
        # Remove any spaces
        v = v.strip().replace(' ', '')
        
        # If doesn't start with +, add it
        if not v.startswith('+'):
            v = '+' + v
        
        # Validate format: + followed by 1-4 digits
        if not re.match(r'^\+\d{1,4}$', v):
            raise ValueError('Country code must be 1-4 digits, e.g., 91 or +91')
        return v


class LoginResponse(BaseModel):
    """Response model for POST /api/auth/login"""
    status: str = Field(..., description="Status of the request: pending_otp")
    message: str = Field(..., description="Human-readable message")


class OTPVerifyRequest(BaseModel):
    """Request model for POST /api/otp/verify"""
    phone: str = Field(..., description="Phone number with country code")
    email: EmailStr = Field(..., description="Email address")
    otp: str = Field(..., min_length=6, max_length=6, description="6-digit OTP code")

    @validator('phone')
    def validate_phone(cls, v):
        """Auto-add + if missing"""
        v = v.strip().replace(' ', '')
        if not v.startswith('+'):
            v = '+' + v
        return v

    @validator('otp')
    def validate_otp(cls, v):
        """Validate OTP is numeric"""
        if not v.isdigit():
            raise ValueError('OTP must contain only digits')
        return v


class OTPVerifyResponse(BaseModel):
    """Response model for POST /api/otp/verify - Success"""
    status: str = Field(..., description="Status: verified or failed or session_expired")
    phone: str = Field(..., description="Phone number that was verified")
    verified_at: Optional[str] = Field(None, description="ISO timestamp of verification")
    message: str = Field(..., description="Human-readable message")


class OTPResendRequest(BaseModel):
    """Request model for POST /api/otp/resend"""
    phone: str = Field(..., description="Phone number with country code")
    email: EmailStr = Field(..., description="Email address")

    @validator('phone')
    def validate_phone(cls, v):
        """Auto-add + if missing"""
        v = v.strip().replace(' ', '')
        if not v.startswith('+'):
            v = '+' + v
        return v


class OTPResendResponse(BaseModel):
    """Response model for POST /api/otp/resend"""
    status: str = Field(..., description="Status: success or failed")
    message: str = Field(..., description="Human-readable message")
    retry_after: Optional[int] = Field(None, description="Seconds to wait before retry (if cooldown active)")


class ErrorResponse(BaseModel):
    """Generic error response model"""
    error: str = Field(..., description="Error message")
