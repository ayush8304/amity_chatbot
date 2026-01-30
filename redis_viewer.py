import os
import sys
import logging
from dotenv import load_dotenv
import redis

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

# Load env vars
load_dotenv()

def view_redis_data():
    print("--- 🔍 Redis Data Viewer ---")
    
    # Connect
    try:
        # Replicating the connection logic from services/redis_otp_service.py
        host = os.getenv('REDIS_HOST')
        port = int(os.getenv('REDIS_PORT', 6379))
        password = os.getenv('REDIS_PASSWORD')
        ssl = os.getenv('REDIS_SSL', 'false').lower() == 'true'
        
        print(f"Connecting to {host}:{port}...")
        
        client = redis.Redis(
            host=host,
            port=port,
            password=password,
            ssl=ssl,
            ssl_cert_reqs=None if ssl else 'required',
            decode_responses=True
        )
        
        client.ping()
        print("✅ Connected successfully!\n")
        
    except Exception as e:
        print(f"❌ Connection failed: {e}")
        return

    # Scan for keys
    print("Listing all keys matching 'otp_session:*'...")
    cursor = '0'
    keys = []
    while cursor != 0:
        cursor, batch = client.scan(cursor=cursor, match='otp_session:*', count=100)
        keys.extend(batch)
    
    if not keys:
        print("📭 No OTP sessions found.")
        return

    print(f"Found {len(keys)} active session(s):\n")

    # Display details for each key
    for key in keys:
        ttl = client.ttl(key)
        data = client.hgetall(key)
        
        print(f"🔑 Key: {key}")
        print(f"   ⏱️  TTL: {ttl} seconds")
        print(f"   📄 Data:")
        for field, value in data.items():
            print(f"      - {field}: {value}")
        print("-" * 40)

if __name__ == "__main__":
    view_redis_data()
