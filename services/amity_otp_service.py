"""
Amity OTP API Service

Integrates with Amity's actual OTP API endpoints.
Base URL: https://portal.amity.edu/chatbot
"""
import os
import requests
import urllib3
import logging
from typing import Optional, Dict, Any
from dotenv import load_dotenv

# Disable SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

load_dotenv()

logger = logging.getLogger(__name__)


class AmityOTPService:
    """Service for interacting with Amity OTP APIs"""
    
    def __init__(self):
        """Initialize Amity OTP service with configuration"""
        self.base_url = os.getenv('AMITY_OTP_BASE_URL')
        self.secret_key = os.getenv('AMITY_OTP_SECRET_KEY')
        self.request_endpoint = os.getenv('AMITY_OTP_REQUEST_ENDPOINT')
        self.verify_endpoint = os.getenv('AMITY_OTP_VERIFY_ENDPOINT')
        self.resend_endpoint = os.getenv('AMITY_OTP_RESEND_ENDPOINT')
        
        # Validate required environment variables
        if not self.base_url:
            raise ValueError("AMITY_OTP_BASE_URL environment variable is required")
        if not self.secret_key:
            raise ValueError("AMITY_OTP_SECRET_KEY environment variable is required")
        if not self.request_endpoint:
            raise ValueError("AMITY_OTP_REQUEST_ENDPOINT environment variable is required")
        if not self.verify_endpoint:
            raise ValueError("AMITY_OTP_VERIFY_ENDPOINT environment variable is required")
        if not self.resend_endpoint:
            raise ValueError("AMITY_OTP_RESEND_ENDPOINT environment variable is required")
        
        # HTTP client configuration
        timeout_str = os.getenv('AMITY_OTP_TIMEOUT', '30.0')
        self.timeout = float(timeout_str)
        
        logger.info(f"Amity OTP Service initialized with base URL: {self.base_url}")
    
    def _determine_channel(self, country_code: str) -> str:
        """
        Determine delivery channel based on country code
        
        Args:
            country_code: Country code (e.g., +91)
        
        Returns:
            'sms' for India (default +91), 'email' for international
        """
        # Get SMS country code from environment (default to +91 for India)
        sms_country_code = os.getenv('OTP_SMS_COUNTRY_CODE', '+91')
        
        if country_code == sms_country_code:
            return 'sms'
        else:
            return 'email'
    
    async def request_otp(
        self,
        phone: str,
        email: str,
        country_code: str,
        name: str
    ) -> Optional[Dict[str, Any]]:
        """
        Request OTP via Amity API
        
        Args:
            phone: Phone number with country code (e.g., +911234567890)
            email: Email address
            country_code: Country code (e.g., +91)
            name: User's full name
        
        Returns:
            Dictionary with 'bearer_token', 'user', and 'channel' or None on failure
        """
        try:
            channel = self._determine_channel(country_code)
            
            # Remove country code prefix from phone for Mobile field
            mobile = phone.replace(country_code, '').lstrip('+')
            
            # Keep the + in country code
            country_code_for_api = country_code
            
            # Construct URL with secret key as query parameter
            url = f"{self.base_url}{self.request_endpoint}"
            params = {"secretkey": self.secret_key}
            
            # CRITICAL: These headers mimic Postman EXACTLY - this is what makes it work!
            headers = {
                "Accept": "*/*",
                "Accept-Encoding": "gzip, deflate, br",
                "Connection": "keep-alive",
                "User-Agent": "PostmanRuntime/7.36.0",
                "Cache-Control": "no-cache",
                "Postman-Token": "dummy-token",
            }
            
            # Use 'files' parameter for multipart/form-data (Postman style)
            files = {
                'Name': (None, name),
                'Email': (None, email),
                'Mobile': (None, mobile),
                'CountryCode': (None, country_code_for_api),
            }
            
            logger.info(f"Requesting OTP for {phone} via {channel} channel")
            logger.debug(f"Form data: Name={name}, Email={email}, Mobile={mobile}, CountryCode={country_code_for_api}")
            
            # Use requests library (not httpx) with Postman-style headers
            response = requests.post(
                url,
                params=params,
                headers=headers,
                files=files,
                verify=False,  # Disable SSL verification
                timeout=self.timeout
            )
            
            logger.debug(f"Amity API response status: {response.status_code}")
            logger.debug(f"Amity API response: {response.text}")
            
            if response.status_code == 200:
                data = response.json()
                
                # Extract bearer token from response
                bearer_token = data.get('data', {}).get('token')
                user_data = data.get('data', {}).get('user', {})
                
                if not bearer_token:
                    logger.error("Bearer token not found in Amity API response")
                    return None
                
                logger.info(f"OTP requested successfully for {phone}, token received")
                
                return {
                    'bearer_token': bearer_token,
                    'user': user_data,
                    'channel': channel,
                    'success': True
                }
            else:
                logger.error(f"Amity OTP request failed: {response.status_code} - {response.text}")
                return None
        
        except requests.exceptions.Timeout as e:
            logger.error(f"Timeout requesting OTP for {phone}: {e}")
            return None
        except requests.exceptions.RequestException as e:
            logger.error(f"Network error requesting OTP for {phone}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error requesting OTP for {phone}: {e}")
            return None
    
    async def verify_otp(
        self,
        bearer_token: str,
        otp: str
    ) -> bool:
        """
        Verify OTP via Amity API
        
        Args:
            bearer_token: Bearer token from request_otp response
            otp: 6-digit OTP code entered by user
        
        Returns:
            True if OTP is valid, False otherwise
        """
        try:
            url = f"{self.base_url}{self.verify_endpoint}"
            
            # Postman-style headers (required - same as request_otp)
            headers = {
                "Accept": "*/*",
                "Accept-Encoding": "gzip, deflate, br",
                "Connection": "keep-alive",
                "User-Agent": "PostmanRuntime/7.36.0",
                "Cache-Control": "no-cache",
                "Postman-Token": "dummy-token",
                "Authorization": f"Bearer {bearer_token}",
                "Content-Type": "application/json",
            }
            
            payload = {"otp": otp}
            
            logger.info(f"Verifying OTP: {otp}")
            logger.debug(f"Using bearer token: {bearer_token[:30]}...")
            
            response = requests.post(
                url,
                headers=headers,
                json=payload,
                verify=False,
                timeout=self.timeout
            )
            
            logger.debug(f"Amity verify response status: {response.status_code}")
            logger.debug(f"Amity verify response: {response.text}")
            
            if response.status_code == 200:
                data = response.json()
                is_valid = data.get('data', False)
                
                if is_valid:
                    logger.info("OTP verified successfully")
                else:
                    logger.warning("OTP verification failed - invalid OTP")
                
                return is_valid
            else:
                logger.error(f"Amity OTP verification failed: {response.status_code} - {response.text}")
                return False
        
        except requests.exceptions.Timeout as e:
            logger.error(f"Timeout verifying OTP: {e}")
            return False
        except requests.exceptions.RequestException as e:
            logger.error(f"Network error verifying OTP: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error verifying OTP: {e}")
            return False
    
    async def resend_otp(
        self,
        bearer_token: str
    ) -> bool:
        """
        Resend OTP using existing bearer token
        
        Args:
            bearer_token: Bearer token from request_otp response
        
        Returns:
            True if resend successful, False otherwise
        """
        try:
            url = f"{self.base_url}{self.resend_endpoint}"
            
            # Postman-style headers (consistent with request_otp and verify_otp)
            headers = {
                "Accept": "*/*",
                "Accept-Encoding": "gzip, deflate, br",
                "Connection": "keep-alive",
                "User-Agent": "PostmanRuntime/7.36.0",
                "Cache-Control": "no-cache",
                "Postman-Token": "dummy-token",
                "Authorization": f"Bearer {bearer_token}",
                "Content-Type": "application/json",
            }
            
            logger.info("Resending OTP")
            logger.debug(f"Using bearer token: {bearer_token[:30]}...")
            
            # Note: Resend is a GET request, not POST (as per Amity API contract)
            response = requests.get(
                url,
                headers=headers,
                verify=False,
                timeout=self.timeout
            )
            
            logger.debug(f"Amity resend response status: {response.status_code}")
            logger.debug(f"Amity resend response: {response.text}")
            
            if response.status_code == 200:
                data = response.json()
                success = data.get('data', False)
                
                if success:
                    logger.info("OTP resent successfully")
                else:
                    logger.warning("OTP resend failed")
                
                return success
            else:
                logger.error(f"Amity OTP resend failed: {response.status_code} - {response.text}")
                return False
        
        except requests.exceptions.Timeout as e:
            logger.error(f"Timeout resending OTP: {e}")
            return False
        except requests.exceptions.RequestException as e:
            logger.error(f"Network error resending OTP: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error resending OTP: {e}")
            return False


# Global instance
_amity_otp_service = None


def get_amity_otp_service() -> AmityOTPService:
    """Get or create Amity OTP service instance"""
    global _amity_otp_service
    if _amity_otp_service is None:
        _amity_otp_service = AmityOTPService()
    return _amity_otp_service
