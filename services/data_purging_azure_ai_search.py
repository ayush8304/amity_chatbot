import time
import logging
from typing import List, Dict, Optional
from azure.search.documents import SearchClient
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import AzureError

# ======================= CONFIG =======================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger(__name__)

BATCH_SIZE = 1000
RETRY_COUNT = 3
SLEEP_BETWEEN_BATCHES = 0.5

# ======================================================


def delete_documents_by_doc_id(
    doc_id: str,
    index_name: str,
    endpoint: str,
    admin_key: str,
    dry_run: bool = False
) -> Dict[str, any]:
    """
    Delete ALL documents matching a specific doc_id from Azure Search index.
    No maximum limit - continues until all matching documents are removed.
    
    Args:
        doc_id: The doc_id value to filter and delete by
        index_name: Azure Search index name
        endpoint: Azure Search endpoint URL
        admin_key: Azure Search admin key
        dry_run: If True, only simulates deletion without actual removal
        
    Returns:
        {
            'success': bool,
            'total_deleted': int,
            'batches_processed': int,
            'doc_id': str,
            'index_name': str,
            'message': str,
            'error': str (only if success=False)
        }
    """
    
    # Validation
    if not doc_id or not isinstance(doc_id, str):
        return {
            'success': False,
            'total_deleted': 0,
            'batches_processed': 0,
            'doc_id': doc_id,
            'index_name': index_name,
            'message': 'Invalid doc_id',
            'error': 'doc_id must be a non-empty string'
        }
    
    if not all([index_name, endpoint, admin_key]):
        return {
            'success': False,
            'total_deleted': 0,
            'batches_processed': 0,
            'doc_id': doc_id,
            'index_name': index_name,
            'message': 'Missing required parameters',
            'error': 'index_name, endpoint, and admin_key are required'
        }
    
    total_deleted = 0
    batches_processed = 0
    
    try:
        # Create search client
        client = SearchClient(
            endpoint=endpoint,
            index_name=index_name,
            credential=AzureKeyCredential(admin_key)
        )
        
        logger.info(
            f"Starting deletion | doc_id={doc_id} | "
            f"index={index_name} | dry_run={dry_run}"
        )
        
        # Process in batches until no more documents
        while True:
            # Fetch next batch
            results = client.search(
                search_text="*",
                filter=f"doc_id eq '{doc_id}'",
                select=["id"],
                top=BATCH_SIZE
            )
            
            doc_ids = [doc["id"] for doc in results]
            
            # Exit when no more documents found
            if not doc_ids:
                logger.info("No more documents found.")
                break
            
            batches_processed += 1
            logger.info(
                f"Batch {batches_processed}: Found {len(doc_ids)} documents"
            )
            
            # Dry run or actual deletion
            if dry_run:
                logger.info(f"[DRY RUN] Would delete {len(doc_ids)} documents")
                total_deleted += len(doc_ids)
            else:
                # Delete with retry logic
                deleted = _delete_batch_with_retry(client, doc_ids)
                total_deleted += deleted
                logger.info(f"✓ Deleted {deleted} documents")
            
            # Throttle to avoid rate limiting
            time.sleep(SLEEP_BETWEEN_BATCHES)
        
        message = (
            f"{'[DRY RUN] ' if dry_run else ''}Successfully processed "
            f"{total_deleted} documents in {batches_processed} batches"
        )
        
        logger.info(f"✅ {message}")
        
        return {
            'success': True,
            'total_deleted': total_deleted,
            'batches_processed': batches_processed,
            'doc_id': doc_id,
            'index_name': index_name,
            'message': message
        }
        
    except AzureError as e:
        error_msg = f"Azure Search error: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return {
            'success': False,
            'total_deleted': total_deleted,
            'batches_processed': batches_processed,
            'doc_id': doc_id,
            'index_name': index_name,
            'message': 'Deletion failed',
            'error': error_msg
        }
    
    except Exception as e:
        error_msg = f"Unexpected error: {str(e)}"
        logger.error(f"❌ {error_msg}")
        return {
            'success': False,
            'total_deleted': total_deleted,
            'batches_processed': batches_processed,
            'doc_id': doc_id,
            'index_name': index_name,
            'message': 'Deletion failed',
            'error': error_msg
        }


def _delete_batch_with_retry(
    client: SearchClient,
    doc_ids: List[str]
) -> int:
    """
    Delete a batch with retry logic
    
    Args:
        client: SearchClient instance
        doc_ids: List of document IDs to delete
        
    Returns:
        Number of documents deleted
        
    Raises:
        RuntimeError: If all retry attempts fail
    """
    for attempt in range(1, RETRY_COUNT + 1):
        try:
            client.delete_documents(
                documents=[{"id": doc_id} for doc_id in doc_ids]
            )
            return len(doc_ids)
        except AzureError as e:
            logger.warning(
                f"Delete attempt {attempt}/{RETRY_COUNT} failed: {e}"
            )
            if attempt < RETRY_COUNT:
                time.sleep(2)
            else:
                raise RuntimeError(
                    f"Delete failed after {RETRY_COUNT} attempts: {str(e)}"
                )
    return 0


# ======================= TEST FUNCTION =======================

def test_delete_function():
    """
    Test function to validate deletion before API integration
    """
    import os
    from dotenv import load_dotenv
    load_dotenv()
    
    # Get credentials from environment
    ENDPOINT = os.getenv("AZURE_SEARCH_ENDPOINT")
    ADMIN_KEY = os.getenv("AZURE_SEARCH_ADMIN_KEY")
    
    # Test parameters
    TEST_DOC_ID = "YOUR_TEST_DOC_ID"  # Change this
    TEST_INDEX_NAME = "YOUR_TEST_INDEX"  # Change this
    
    print("\n" + "="*70)
    print("TESTING DELETE FUNCTION")
    print("="*70)
    
    # Test 1: Dry run
    print("\n[TEST 1] Dry Run Test")
    result = delete_documents_by_doc_id(
        doc_id=TEST_DOC_ID,
        index_name=TEST_INDEX_NAME,
        endpoint=ENDPOINT,
        admin_key=ADMIN_KEY,
        dry_run=True
    )
    print(f"Result: {result}")
    
    # Test 2: Validation - empty doc_id
    print("\n[TEST 2] Validation Test - Empty doc_id")
    result = delete_documents_by_doc_id(
        doc_id="",
        index_name=TEST_INDEX_NAME,
        endpoint=ENDPOINT,
        admin_key=ADMIN_KEY
    )
    print(f"Result: {result}")
    
    # Test 3: Actual deletion (commented out for safety)
    # print("\n[TEST 3] Actual Deletion Test")
    # result = delete_documents_by_doc_id(
    #     doc_id=TEST_DOC_ID,
    #     index_name=TEST_INDEX_NAME,
    #     endpoint=ENDPOINT,
    #     admin_key=ADMIN_KEY,
    #     dry_run=False
    # )
    # print(f"Result: {result}")
    
    print("\n" + "="*70)
    print("TESTS COMPLETE")
    print("="*70 + "\n")


# ======================= API INTEGRATION EXAMPLES =======================

# Example 1: FastAPI
"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import os

app = FastAPI()

class DeleteRequest(BaseModel):
    doc_id: str
    index_name: str
    dry_run: bool = False

@app.post("/delete-documents")
async def delete_documents(request: DeleteRequest):
    result = delete_documents_by_doc_id(
        doc_id=request.doc_id,
        index_name=request.index_name,
        endpoint=os.getenv("AZURE_SEARCH_ENDPOINT"),
        admin_key=os.getenv("AZURE_SEARCH_ADMIN_KEY"),
        dry_run=request.dry_run
    )
    
    if not result['success']:
        raise HTTPException(status_code=500, detail=result['error'])
    
    return result
"""

# Example 2: Flask
"""
from flask import Flask, request, jsonify
import os

app = Flask(__name__)

@app.route('/delete-documents', methods=['POST'])
def delete_documents():
    data = request.get_json()
    
    result = delete_documents_by_doc_id(
        doc_id=data.get('doc_id'),
        index_name=data.get('index_name'),
        endpoint=os.getenv("AZURE_SEARCH_ENDPOINT"),
        admin_key=os.getenv("AZURE_SEARCH_ADMIN_KEY"),
        dry_run=data.get('dry_run', False)
    )
    
    status_code = 200 if result['success'] else 500
    return jsonify(result), status_code
"""


if __name__ == "__main__":
    # Run tests
    test_delete_function()
