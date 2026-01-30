"""
Utility script to verify NSFW DB connection and insert a sample row.

Usage:
    $ source amity_chatbot_venv/bin/activate
    $ python scripts/test_nsfw_db_connection.py
"""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.nsfw_database_service import (  # noqa: E402
    initialize_nsfw_schema,
    get_nsfw_db_service,
)


def main() -> int:
    print("🔍 Testing NSFW database connection...")

    service = get_nsfw_db_service()
    initialize_nsfw_schema()

    nsfw_class = "ABUSIVE"
    message = "Don't abuse"

    print(f"➕ Upserting sample record [{nsfw_class} -> {message}]")
    service.upsert_response(nsfw_class, message)

    print("✅ Fetching record back for verification...")
    result = service.fetch_response(nsfw_class, allow_default=False)

    if result == message:
        print("🎉 Success! Record inserted and retrieved correctly.")
        return 0

    print("⚠️ Record content mismatch or missing.")
    return 1


if __name__ == "__main__":
    sys.exit(main())

