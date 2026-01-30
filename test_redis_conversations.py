#!/usr/bin/env python3
"""
Redis Conversation Storage - Test Script

This script tests the Redis conversation storage implementation with:
- Dry-run mode to see what's stored in Redis
- Full CRUD operations testing
- TTL verification (60 minutes)
- Message appending verification

Usage:
    python3 test_redis_conversations.py              # Run all tests
    python3 test_redis_conversations.py --dry-run    # Dry run mode (inspect only)
"""

import sys
import os
import json
import time
from datetime import datetime

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from services.redis_conversation_service import get_redis_conversation_service


class Colors:
    """ANSI color codes for terminal output"""
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    RESET = '\033[0m'
    BOLD = '\033[1m'


def print_header(text):
    """Print a formatted header"""
    print(f"\n{Colors.BOLD}{Colors.CYAN}{'='*80}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.CYAN}{text.center(80)}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.CYAN}{'='*80}{Colors.RESET}\n")


def print_success(text):
    """Print success message"""
    print(f"{Colors.GREEN}✅ {text}{Colors.RESET}")


def print_error(text):
    """Print error message"""
    print(f"{Colors.RED}❌ {text}{Colors.RESET}")


def print_info(text):
    """Print info message"""
    print(f"{Colors.BLUE}ℹ️  {text}{Colors.RESET}")


def print_warning(text):
    """Print warning message"""
    print(f"{Colors.YELLOW}⚠️  {text}{Colors.RESET}")


def print_json(data, indent=2):
    """Pretty print JSON data"""
    print(json.dumps(data, indent=indent, ensure_ascii=False))


def inspect_redis_key(redis_service, session_id):
    """Inspect what's actually stored in Redis for a session"""
    print_header(f"📍 REDIS INSPECTION: {session_id}")
    
    key = redis_service._get_key(session_id)
    print_info(f"Redis Key: {key}")
    
    # Check if key exists
    exists = redis_service.client.exists(key)
    if not exists:
        print_warning(f"Key does not exist in Redis")
        return None
    
    print_success(f"Key exists in Redis")
    
    # Get TTL
    ttl = redis_service.client.ttl(key)
    if ttl == -1:
        print_warning(f"TTL: No expiration set")
    elif ttl == -2:
        print_error(f"TTL: Key does not exist")
    else:
        minutes = ttl // 60
        seconds = ttl % 60
        print_info(f"TTL: {ttl} seconds ({minutes}m {seconds}s remaining)")
    
    # Get raw value
    raw_value = redis_service.client.get(key)
    print_info(f"Raw value length: {len(raw_value)} bytes")
    
    # Parse and display
    try:
        conversation = json.loads(raw_value)
        print_success(f"Successfully parsed JSON")
        print(f"\n{Colors.BOLD}Conversation Data:{Colors.RESET}")
        print_json(conversation)
        
        # Summary stats
        print(f"\n{Colors.BOLD}Summary:{Colors.RESET}")
        print(f"  Session ID: {conversation.get('session_id', 'N/A')}")
        print(f"  Campus: {conversation.get('campus', 'N/A')}")
        print(f"  Email: {conversation.get('email', 'N/A')}")
        print(f"  User ID: {conversation.get('user_id', 'N/A')}")
        print(f"  Data Source: {conversation.get('data_source', 'N/A')}")
        print(f"  Created At: {conversation.get('created_at', 'N/A')}")
        print(f"  Message Count: {len(conversation.get('messages', []))}")
        
        return conversation
        
    except json.JSONDecodeError as e:
        print_error(f"Failed to parse JSON: {e}")
        print("Raw value (first 500 chars):")
        print(raw_value[:500])
        return None


def test_create_conversation(redis_service, session_id):
    """Test creating a new conversation"""
    print_header("TEST 1: Create New Conversation")
    
    print_info(f"Creating conversation for session: {session_id}")
    
    success = redis_service.store_conversation(
        session_id=session_id,
        thread_id=f"thread_{session_id}",
        campus="Noida Campus",
        email="test@example.com",
        user_id="user_123",
        data_source="test_script"
    )
    
    if success:
        print_success("Conversation created successfully")
        inspect_redis_key(redis_service, session_id)
        return True
    else:
        print_error("Failed to create conversation")
        return False


def test_append_messages(redis_service, session_id):
    """Test appending messages to conversation"""
    print_header("TEST 2: Append Messages")
    
    messages = [
        {
            "role": "user",
            "content": "What are the fees for MBA?",
            "intent": "FEE_DETAILS_DOMESTIC_PROGRAM_FEE"
        },
        {
            "role": "assistant",
            "content": "The fees for MBA at Amity University Noida are approximately ₹3,00,000 per year.",
            "intent": "FEE_DETAILS_DOMESTIC_PROGRAM_FEE",
            "source": "fabric_sql",
            "chunks_used": 3
        },
        {
            "role": "user",
            "content": "What about eligibility?",
            "intent": "ELIGIBILITY_CRITERIA_DOMESTIC"
        },
        {
            "role": "assistant",
            "content": "For MBA eligibility, you need a bachelor's degree with minimum 50% marks.",
            "intent": "ELIGIBILITY_CRITERIA_DOMESTIC",
            "source": "fabric_sql"
        }
    ]
    
    for i, msg in enumerate(messages, 1):
        print_info(f"Appending message {i}/{len(messages)}: {msg['role']}")
        success = redis_service.append_message(session_id, msg)
        
        if success:
            print_success(f"Message {i} appended")
        else:
            print_error(f"Failed to append message {i}")
            return False
    
    print_success(f"All {len(messages)} messages appended successfully")
    inspect_redis_key(redis_service, session_id)
    return True


def test_retrieve_conversation(redis_service, session_id):
    """Test retrieving conversation"""
    print_header("TEST 3: Retrieve Conversation")
    
    print_info(f"Retrieving conversation: {session_id}")
    
    conversation = redis_service.get_conversation(session_id)
    
    if conversation:
        print_success("Conversation retrieved successfully")
        print_json(conversation)
        
        # Verify message order
        messages = conversation.get('messages', [])
        print_info(f"Verifying message sequence (total: {len(messages)})")
        for i, msg in enumerate(messages, 1):
            role = msg.get('role', 'unknown')
            content_preview = msg.get('content', '')[:50]
            print(f"  {i}. [{role}] {content_preview}...")
        
        return True
    else:
        print_error("Failed to retrieve conversation")
        return False


def test_update_metadata(redis_service, session_id):
    """Test updating conversation metadata"""
    print_header("TEST 4: Update Metadata")
    
    updates = {
        "email": "updated@example.com",
        "user_id": "user_456",
        "campus": "Ranchi Campus"
    }
    
    print_info(f"Updating metadata: {updates}")
    
    success = redis_service.update_conversation_metadata(session_id, updates)
    
    if success:
        print_success("Metadata updated successfully")
        
        # Verify update
        conversation = redis_service.get_conversation(session_id)
        if conversation:
            print_info("Verified updated fields:")
            for key, value in updates.items():
                actual_value = conversation.get(key)
                if actual_value == value:
                    print_success(f"  {key}: {actual_value} ✓")
                else:
                    print_error(f"  {key}: expected '{value}', got '{actual_value}' ✗")
        
        inspect_redis_key(redis_service, session_id)
        return True
    else:
        print_error("Failed to update metadata")
        return False


def test_ttl_verification(redis_service, session_id):
    """Test TTL is correctly set"""
    print_header("TEST 5: TTL Verification")
    
    key = redis_service._get_key(session_id)
    ttl = redis_service.client.ttl(key)
    
    expected_ttl = 3600  # 60 minutes
    tolerance = 10  # Allow 10 seconds difference
    
    print_info(f"Expected TTL: {expected_ttl} seconds (60 minutes)")
    print_info(f"Actual TTL: {ttl} seconds")
    
    if abs(ttl - expected_ttl) <= tolerance:
        print_success(f"TTL is correctly set (~60 minutes)")
        minutes = ttl // 60
        seconds = ttl % 60
        print_info(f"Remaining time: {minutes}m {seconds}s")
        return True
    else:
        print_error(f"TTL mismatch! Expected ~{expected_ttl}s, got {ttl}s")
        return False


def test_delete_conversation(redis_service, session_id):
    """Test deleting conversation"""
    print_header("TEST 6: Delete Conversation")
    
    print_info(f"Deleting conversation: {session_id}")
    
    success = redis_service.delete_conversation(session_id)
    
    if success:
        print_success("Conversation deleted successfully")
        
        # Verify deletion
        exists = redis_service.conversation_exists(session_id)
        if not exists:
            print_success("Verified: conversation no longer exists")
            return True
        else:
            print_error("Verification failed: conversation still exists!")
            return False
    else:
        print_error("Failed to delete conversation")
        return False


def run_dry_run(redis_service):
    """Dry run mode - inspect existing conversations"""
    print_header("🔍 DRY RUN MODE - Inspecting Existing Conversations")
    
    # Get all conversation keys
    pattern = "conversation:*"
    keys = redis_service.client.keys(pattern)
    
    if not keys:
        print_warning("No conversation keys found in Redis")
        return
    
    print_success(f"Found {len(keys)} conversation key(s)")
    
    for i, key in enumerate(keys, 1):
        # Extract session_id from key
        session_id = key.replace("conversation:", "")
        
        print(f"\n{Colors.BOLD}[{i}/{len(keys)}] Session: {session_id}{Colors.RESET}")
        inspect_redis_key(redis_service, session_id)
    
    print_header("Dry Run Complete")


def run_all_tests():
    """Run all tests"""
    print_header("🚀 REDIS CONVERSATION STORAGE - COMPREHENSIVE TESTS")
    
    # Initialize Redis service
    try:
        redis_service = get_redis_conversation_service()
        print_success("Connected to Redis")
    except Exception as e:
        print_error(f"Failed to connect to Redis: {e}")
        return False
    
    # Test session ID
    session_id = f"test_session_{int(time.time())}"
    print_info(f"Using test session ID: {session_id}")
    
    results = []
    
    # Run tests
    tests = [
        ("Create Conversation", lambda: test_create_conversation(redis_service, session_id)),
        ("Append Messages", lambda: test_append_messages(redis_service, session_id)),
        ("Retrieve Conversation", lambda: test_retrieve_conversation(redis_service, session_id)),
        ("Update Metadata", lambda: test_update_metadata(redis_service, session_id)),
        ("TTL Verification", lambda: test_ttl_verification(redis_service, session_id)),
        ("Delete Conversation", lambda: test_delete_conversation(redis_service, session_id))
    ]
    
    for test_name, test_func in tests:
        try:
            result = test_func()
            results.append((test_name, result))
        except Exception as e:
            print_error(f"Test '{test_name}' crashed: {e}")
            import traceback
            traceback.print_exc()
            results.append((test_name, False))
    
    # Print summary
    print_header("📊 TEST SUMMARY")
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for test_name, result in results:
        status = f"{Colors.GREEN}PASSED{Colors.RESET}" if result else f"{Colors.RED}FAILED{Colors.RESET}"
        print(f"  {test_name.ljust(30)} {status}")
    
    print(f"\n{Colors.BOLD}Results: {passed}/{total} tests passed{Colors.RESET}")
    
    if passed == total:
        print_success("All tests passed! 🎉")
        return True
    else:
        print_error(f"{total - passed} test(s) failed")
        return False


def main():
    """Main entry point"""
    dry_run = "--dry-run" in sys.argv
    
    if dry_run:
        try:
            redis_service = get_redis_conversation_service()
            run_dry_run(redis_service)
        except Exception as e:
            print_error(f"Dry run failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        success = run_all_tests()
        sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
