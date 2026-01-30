"""
Redis OTP Service for managing OTP sessions.

This service handles:
- Storing OTP sessions with 30-minute TTL
- Retrieving session data
- Managing resend cooldown (10 seconds)
- Tracking resend attempts
"""
import os
import redis
import json
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


class RedisOTPService:
    """Service for managing OTP sessions in Redis"""
    
    def __init__(self):
        """Initialize Redis connection pool"""
        self.redis_host = os.getenv('REDIS_HOST', 'localhost')
        self.redis_port = int(os.getenv('REDIS_PORT', 6379))
        self.redis_password = os.getenv('REDIS_PASSWORD', '')
        self.redis_ssl = os.getenv('REDIS_SSL', 'false').lower() == 'true'
        self.redis_db = int(os.getenv('REDIS_DB', 0))
        self.max_connections = int(os.getenv('REDIS_MAX_CONNECTIONS', 50))
        self.socket_timeout = int(os.getenv('REDIS_SOCKET_TIMEOUT', 5))
        self.socket_connect_timeout = int(os.getenv('REDIS_SOCKET_CONNECT_TIMEOUT', 5))
        
        # OTP settings
        self.otp_ttl = int(os.getenv('OTP_REDIS_TTL', 1800))  # 30 minutes
        self.resend_cooldown = int(os.getenv('OTP_RESEND_COOLDOWN', 10))  # 10 seconds
        self.max_resend_attempts = int(os.getenv('OTP_MAX_RESEND_ATTEMPTS', 5))
        
        # Create connection pool
        try:
            pool_kwargs = {
                'host': self.redis_host,
                'port': self.redis_port,
                'db': self.redis_db,
                'max_connections': self.max_connections,
                'socket_timeout': self.socket_timeout,
                'socket_connect_timeout': self.socket_connect_timeout,
                'decode_responses': True
            }
            
            if self.redis_password:
                pool_kwargs['password'] = self.redis_password
            
            if self.redis_ssl:
                # For Azure Redis Cache with SSL
                pool_kwargs['ssl_cert_reqs'] = None
                pool_kwargs['connection_class'] = redis.connection.SSLConnection
            
            self.pool = redis.ConnectionPool(**pool_kwargs)
            self.client = redis.Redis(connection_pool=self.pool)
            
            # Test connection
            self.client.ping()
            logger.info(f"Redis connection established: {self.redis_host}:{self.redis_port}")
            
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}")
            raise
    
    def _get_session_key(self, phone: str) -> str:
        """Generate Redis key for OTP session"""
        return f"otp_session:{phone}"
    
    def store_otp_session(
        self,
        phone: str,
        bearer_token: str,
        name: str,
        email: str,
        country_code: str
    ) -> bool:
        """
        Store OTP session in Redis with 30-minute TTL
        
        Args:
            phone: Phone number with country code
            bearer_token: Bearer token from Amity API response
            name: User's full name
            email: User's email
            country_code: Country code (e.g., +91)
        
        Returns:
            True if stored successfully, False otherwise
        """
        try:
            key = self._get_session_key(phone)
            now = datetime.utcnow().isoformat()
            
            session_data = {
                'bearer_token': bearer_token,
                'name': name,
                'email': email,
                'country_code': country_code,
                'created_at': now,
                'last_resend_at': now,
                'resend_count': 0
            }
            
            # Store as hash
            self.client.hset(key, mapping=session_data)
            
            # Set TTL (30 minutes)
            self.client.expire(key, self.otp_ttl)
            
            logger.info(f"OTP session stored for {phone}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to store OTP session for {phone}: {e}")
            return False
    
    def get_otp_session(self, phone: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve OTP session from Redis
        
        Args:
            phone: Phone number with country code
        
        Returns:
            Session data dictionary or None if not found/expired
        """
        try:
            key = self._get_session_key(phone)
            session_data = self.client.hgetall(key)
            
            if not session_data:
                logger.warning(f"No OTP session found for {phone}")
                return None
            
            # Convert resend_count to int
            if 'resend_count' in session_data:
                session_data['resend_count'] = int(session_data['resend_count'])
            
            logger.info(f"OTP session retrieved for {phone}")
            return session_data
            
        except Exception as e:
            logger.error(f"Failed to retrieve OTP session for {phone}: {e}")
            return None
    
    def check_resend_cooldown(self, phone: str) -> tuple[bool, int]:
        """
        Check if resend cooldown period has elapsed
        
        Args:
            phone: Phone number with country code
        
        Returns:
            Tuple of (can_resend: bool, seconds_remaining: int)
        """
        try:
            session = self.get_otp_session(phone)
            
            if not session:
                return False, 0
            
            last_resend_str = session.get('last_resend_at')
            if not last_resend_str:
                return True, 0
            
            last_resend = datetime.fromisoformat(last_resend_str)
            now = datetime.utcnow()
            elapsed = (now - last_resend).total_seconds()
            
            if elapsed >= self.resend_cooldown:
                return True, 0
            else:
                remaining = int(self.resend_cooldown - elapsed)
                logger.info(f"Resend cooldown active for {phone}: {remaining}s remaining")
                return False, remaining
                
        except Exception as e:
            logger.error(f"Failed to check resend cooldown for {phone}: {e}")
            return False, 0
    
    def update_resend_timestamp(self, phone: str) -> bool:
        """
        Update last resend timestamp and increment resend count
        
        Args:
            phone: Phone number with country code
        
        Returns:
            True if updated successfully, False otherwise
        """
        try:
            key = self._get_session_key(phone)
            now = datetime.utcnow().isoformat()
            
            # Update last_resend_at
            self.client.hset(key, 'last_resend_at', now)
            
            # Increment resend_count
            self.client.hincrby(key, 'resend_count', 1)
            
            logger.info(f"Resend timestamp updated for {phone}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to update resend timestamp for {phone}: {e}")
            return False
    
    def delete_otp_session(self, phone: str) -> bool:
        """
        Delete OTP session from Redis (after successful verification)
        
        Args:
            phone: Phone number with country code
        
        Returns:
            True if deleted successfully, False otherwise
        """
        try:
            key = self._get_session_key(phone)
            deleted = self.client.delete(key)
            
            if deleted:
                logger.info(f"OTP session deleted for {phone}")
                return True
            else:
                logger.warning(f"No OTP session to delete for {phone}")
                return False
                
        except Exception as e:
            logger.error(f"Failed to delete OTP session for {phone}: {e}")
            return False
    
    def get_resend_count(self, phone: str) -> int:
        """
        Get number of resend attempts for a phone number
        
        Args:
            phone: Phone number with country code
        
        Returns:
            Number of resend attempts
        """
        try:
            session = self.get_otp_session(phone)
            if session:
                return session.get('resend_count', 0)
            return 0
        except Exception as e:
            logger.error(f"Failed to get resend count for {phone}: {e}")
            return 0
    
    def close(self):
        """Close Redis connection pool"""
        try:
            self.pool.disconnect()
            logger.info("Redis connection pool closed")
        except Exception as e:
            logger.error(f"Error closing Redis connection: {e}")


# Global instance
_redis_otp_service = None


def get_redis_otp_service() -> RedisOTPService:
    """Get or create Redis OTP service instance"""
    global _redis_otp_service
    if _redis_otp_service is None:
        _redis_otp_service = RedisOTPService()
    return _redis_otp_service
