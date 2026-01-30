"""
Redis Conversation Service for managing chat conversation persistence.

This service handles:
- Storing complete conversation data as single JSON object
- Managing sequential message history
- Conversation TTL (24 hours default)
- Thread-safe operations using Redis connection pool

Schema:
    conversation:{session_id} - JSON string containing all data
    {
        "session_id": "session_abc123...",
        "campus": "Noida Campus",
        "email": "user@example.com",
        "user_id": "xyz",
        "thread_id": "thread_xyz...",
        "created_at": "2026-01-21T13:49:33+05:30",
        "data_source": "azure_search",
        "messages": [...]
    }
"""
import os
import redis
import json
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


class RedisConversationService:
    """Service for managing conversation persistence in Redis"""
    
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
        
        # Conversation settings
        self.conversation_ttl = int(os.getenv('CONVERSATION_REDIS_TTL', 3600))  # 60 minutes default
        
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
            logger.info(f"✅ Redis Conversation Service connected: {self.redis_host}:{self.redis_port}")
            
        except Exception as e:
            logger.error(f"❌ Failed to connect to Redis for conversations: {e}")
            raise
    
    def _get_key(self, session_id: str) -> str:
        """Generate Redis key for conversation"""
        return f"conversation:{session_id}"
    
    def store_conversation(
        self,
        session_id: str,
        thread_id: str,
        campus: str,
        email: Optional[str] = None,
        user_id: Optional[str] = None,
        data_source: Optional[str] = None,
        created_at: Optional[str] = None
    ) -> bool:
        """
        Store conversation in Redis as single JSON object
        
        Args:
            session_id: Unique session identifier
            thread_id: Thread identifier from Azure AI
            campus: Campus name (Noida/Ranchi/etc)
            email: User email address
            user_id: User identifier
            data_source: Data source type (azure_search/fabric_sql/etc)
            created_at: Creation timestamp (ISO format)
        
        Returns:
            True if stored successfully, False otherwise
        """
        try:
            key = self._get_key(session_id)
            
            if created_at is None:
                created_at = datetime.now().isoformat()
            
            conversation_data = {
                'session_id': session_id,
                'thread_id': thread_id,
                'campus': campus,
                'created_at': created_at,
                'messages': []
            }
            
            # Add optional fields if provided
            if email:
                conversation_data['email'] = email
            if user_id:
                conversation_data['user_id'] = user_id
            if data_source:
                conversation_data['data_source'] = data_source
            
            # Store as JSON string
            self.client.set(key, json.dumps(conversation_data))
            
            # Set TTL
            self.client.expire(key, self.conversation_ttl)
            
            logger.info(f"💾 Conversation stored in Redis: {session_id[:16]}...")
            return True
            
        except Exception as e:
            logger.error(f"❌ Failed to store conversation {session_id}: {e}")
            return False
    
    def get_conversation(self, session_id: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve full conversation data from Redis
        
        Args:
            session_id: Unique session identifier
        
        Returns:
            Dictionary with metadata and messages, or None if not found
        """
        try:
            key = self._get_key(session_id)
            
            # Get JSON string
            conversation_json = self.client.get(key)
            
            if not conversation_json:
                return None
            
            # Parse JSON
            conversation = json.loads(conversation_json)
            
            return conversation
            
        except Exception as e:
            logger.error(f"❌ Failed to retrieve conversation {session_id}: {e}")
            return None
    
    def append_message(
        self,
        session_id: str,
        message: Dict[str, Any]
    ) -> bool:
        """
        Append a message to the conversation (maintains sequential order)
        
        Args:
            session_id: Unique session identifier
            message: Message dictionary with role, content, timestamp, etc.
        
        Returns:
            True if appended successfully, False otherwise
        """
        try:
            key = self._get_key(session_id)
            
            # Get existing conversation
            conversation = self.get_conversation(session_id)
            
            if not conversation:
                logger.warning(f"⚠️ Conversation {session_id} not found for message append")
                return False
            
            # Add timestamp if not present
            if 'timestamp' not in message:
                message['timestamp'] = datetime.now().isoformat()
            
            # Append message to list
            conversation['messages'].append(message)
            
            # Save back to Redis
            self.client.set(key, json.dumps(conversation))
            
            # Refresh TTL
            self.client.expire(key, self.conversation_ttl)
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Failed to append message to conversation {session_id}: {e}")
            return False
    
    def update_conversation_metadata(
        self,
        session_id: str,
        updates: Dict[str, str]
    ) -> bool:
        """
        Update conversation metadata fields (email, user_id, campus, data_source, etc.)
        
        Args:
            session_id: Unique session identifier
            updates: Dictionary of fields to update
        
        Returns:
            True if updated successfully, False otherwise
        """
        try:
            key = self._get_key(session_id)
            
            # Get existing conversation
            conversation = self.get_conversation(session_id)
            
            if not conversation:
                logger.warning(f"⚠️ Conversation {session_id} not found for update")
                return False
            
            # Update fields (preserving messages array)
            for field, value in updates.items():
                if field != 'messages':  # Don't overwrite messages array
                    conversation[field] = value
            
            # Save back to Redis
            self.client.set(key, json.dumps(conversation))
            
            # Refresh TTL
            self.client.expire(key, self.conversation_ttl)
            
            logger.info(f"✏️ Updated metadata for conversation {session_id[:16]}...")
            return True
            
        except Exception as e:
            logger.error(f"❌ Failed to update conversation metadata {session_id}: {e}")
            return False
    
    def delete_conversation(self, session_id: str) -> bool:
        """
        Delete conversation from Redis
        
        Args:
            session_id: Unique session identifier
        
        Returns:
            True if deleted successfully, False otherwise
        """
        try:
            key = self._get_key(session_id)
            
            # Delete key
            deleted_count = self.client.delete(key)
            
            if deleted_count > 0:
                logger.info(f"🗑️ Deleted conversation from Redis: {session_id[:16]}...")
                return True
            else:
                logger.warning(f"⚠️ No conversation found to delete: {session_id}")
                return False
                
        except Exception as e:
            logger.error(f"❌ Failed to delete conversation {session_id}: {e}")
            return False
    
    def get_messages(self, session_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Retrieve messages from conversation in sequential order
        
        Args:
            session_id: Unique session identifier
            limit: Optional limit on number of messages to retrieve (most recent)
        
        Returns:
            List of message dictionaries in chronological order
        """
        try:
            conversation = self.get_conversation(session_id)
            
            if not conversation:
                return []
            
            messages = conversation.get('messages', [])
            
            if limit and limit > 0:
                # Return last N messages
                return messages[-limit:]
            
            return messages
            
        except Exception as e:
            logger.error(f"❌ Failed to retrieve messages for {session_id}: {e}")
            return []
    
    def conversation_exists(self, session_id: str) -> bool:
        """
        Check if a conversation exists in Redis
        
        Args:
            session_id: Unique session identifier
        
        Returns:
            True if conversation exists, False otherwise
        """
        try:
            key = self._get_key(session_id)
            return self.client.exists(key) > 0
        except Exception as e:
            logger.error(f"❌ Failed to check conversation existence {session_id}: {e}")
            return False
    
    def get_active_sessions(self) -> List[str]:
        """
        Get list of all active session IDs from Redis
        
        Returns:
            List of active session IDs
        """
        try:
            # Get all conversation keys
            pattern = "conversation:*"
            keys = self.client.keys(pattern)
            
            # Extract session IDs from keys
            session_ids = []
            for key in keys:
                # Remove "conversation:" prefix to get session_id
                session_id = key.replace("conversation:", "")
                session_ids.append(session_id)
            
            logger.info(f"📋 Found {len(session_ids)} active sessions")
            return session_ids
            
        except Exception as e:
            logger.error(f"❌ Failed to get active sessions: {e}")
            return []
    
    def close(self):
        """Close Redis connection pool"""
        try:
            self.pool.disconnect()
            logger.info("Redis conversation service connection pool closed")
        except Exception as e:
            logger.error(f"Error closing Redis connection: {e}")


# Global instance
_redis_conversation_service = None


def get_redis_conversation_service() -> RedisConversationService:
    """Get or create Redis Conversation service instance"""
    global _redis_conversation_service
    if _redis_conversation_service is None:
        _redis_conversation_service = RedisConversationService()
    return _redis_conversation_service
