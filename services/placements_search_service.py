"""
Azure AI Search Service for Placements Data
Dedicated search index for placement statistics and career information
Uses HYBRID search (vector + keyword) with embeddings
"""

import logging
import time
from typing import List, Dict, Any, Optional, Tuple
from azure.search.documents import SearchClient
from azure.core.credentials import AzureKeyCredential
from openai import AsyncAzureOpenAI
import os
from dotenv import load_dotenv

load_dotenv()

from config import settings

logger = logging.getLogger(__name__)


class PlacementsEmbeddingService:
    """Service to generate embeddings using Azure OpenAI (async, dedicated for placements)"""
    
    def __init__(self):
        """Initialize async Azure OpenAI client for embeddings"""
        self.api_key = os.getenv("AZURE_OPENAI_API_KEY") or settings.AZURE_OPENAI_API_KEY
        self.endpoint = os.getenv("AZURE_OPENAI_ENDPOINT") or settings.AZURE_OPENAI_ENDPOINT
        self.embedding_deployment = os.getenv("AZURE_EMBEDDING_DEPLOYMENT", "text-embedding-3-large")
        self.api_version = "2024-02-01"
        
        # Initialize AsyncAzureOpenAI client (non-blocking)
        try:
            self.async_client = AsyncAzureOpenAI(
                api_key=self.api_key,
                api_version=self.api_version,
                azure_endpoint=self.endpoint
            )
            logger.info(f"✅ Placements Embedding service initialized - Model: {self.embedding_deployment} (AsyncAzureOpenAI)")
            print(f"✅ Placements Embedding service initialized - Model: {self.embedding_deployment} (AsyncAzureOpenAI)")
        except Exception as e:
            logger.error(f"❌ Failed to initialize placements embedding service AsyncAzureOpenAI: {e}")
            print(f"❌ Failed to initialize placements embedding service AsyncAzureOpenAI: {e}")
            self.async_client = None
    
    async def get_embedding(self, text: str) -> List[float]:
        """
        Generate embedding for text using Azure OpenAI (async)
        
        Args:
            text: Text to embed
            
        Returns:
            Embedding vector (3072 dimensions for text-embedding-3-large)
        """
        if not self.async_client:
            logger.error("Placements embedding client not initialized")
            return []
        
        try:
            start_time = time.time()
            print(f"⏱️  [PLACEMENTS EMBEDDING START - AzureOpenAI] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            
            # Clean text
            text_clean = text.replace("\n", " ").strip()
            
            # Generate embedding using async client (non-blocking)
            response = await self.async_client.embeddings.create(
                input=text_clean,
                model=self.embedding_deployment
            )
            
            embedding = response.data[0].embedding
            duration = time.time() - start_time
            print(f"⏱️  [PLACEMENTS EMBEDDING END - AzureOpenAI] Duration: {duration:.2f}s | Dimensions: {len(embedding)}")
            logger.info(f"✅ Generated placements embedding with {len(embedding)} dimensions in {duration:.2f}s")
            return embedding
            
        except Exception as e:
            duration = time.time() - start_time if 'start_time' in locals() else 0
            print(f"⏱️  [PLACEMENTS EMBEDDING ERROR] Duration: {duration:.2f}s")
            logger.error(f"❌ Error generating placements embedding: {e}")
            return []


class PlacementsSearchService:
    """
    Azure AI Search service for Placements data
    Uses dedicated search index: placement-data-2025
    Implements HYBRID search (vector + keyword) with Azure OpenAI embeddings
    """
    
    def __init__(self):
        """Initialize Azure AI Search client for placements index"""
        # Azure AI Search configuration - PLACEMENTS INDEX
        self.search_endpoint = os.getenv("AZURE_SEARCH_ENDPOINT") or settings.AZURE_SEARCH_ENDPOINT
        self.search_key = os.getenv("AZURE_SEARCH_KEY") or settings.AZURE_SEARCH_KEY
        
        # Dedicated placements index name
        self.index_name = os.getenv("AZURE_PLACEMENTS_INDEX", "placement-data-2025")
        self.vector_field = "content_vector"  # 3072 dimensions
        
        # Initialize search client
        try:
            self.search_client = SearchClient(
                endpoint=self.search_endpoint,
                index_name=self.index_name,
                credential=AzureKeyCredential(self.search_key)
            )
            logger.info(f"✅ Placements Search client initialized - Index: {self.index_name}")
            print(f"✅ Placements Search client initialized - Index: {self.index_name}")
        except Exception as e:
            logger.error(f"❌ Failed to initialize Placements Search: {e}")
            print(f"❌ Failed to initialize Placements Search: {e}")
            self.search_client = None
        
        # Initialize embedding service
        self.embedding_service = PlacementsEmbeddingService()
    
    async def hybrid_search_placements(
        self,
        query: str,
        top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Perform HYBRID search (vector + keyword) on placements index
        
        Args:
            query: User query text about placements
            top_k: Number of results to return
            
        Returns:
            List of search results with metadata
        """
        print(f"\n⏱️  [PLACEMENTS SEARCH START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        search_start = time.time()
        
        if not self.search_client:
            logger.error("Placements search client not initialized")
            return []
        
        try:
            # Step 1: Generate query embedding
            logger.info(f"🔍 Generating embedding for placements query: '{query}'")
            query_vector = await self.embedding_service.get_embedding(query)
            
            if not query_vector:
                logger.error("Failed to generate placements query embedding, falling back to keyword search")
                return await self._keyword_search_only(query, top_k)
            
            logger.info(f"🔎 Placements hybrid search | Query: '{query}'")
            
            # Step 2: Perform hybrid search (vector + keyword)
            from azure.search.documents.models import VectorizedQuery
            
            search_api_start = time.time()
            print(f"⏱️  [PLACEMENTS SEARCH API CALL START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            
            vector_query = VectorizedQuery(
                vector=query_vector,
                k_nearest_neighbors=top_k * 2,  # Get more candidates for better results
                fields=self.vector_field
            )
            
            # Use exact field names from your placement-data-2025 index schema
            search_results = self.search_client.search(
                search_text=query,
                vector_queries=[vector_query],
                select=[
                    "id",
                    "doc_id", 
                    "type",
                    "content", 
                    "l1_intent",
                    "l2_intent",
                    "confidence",
                    "table_id",
                    "source_file"
                ],
                top=top_k
            )
            
            # Step 3: Format results
            results = []
            for idx, result in enumerate(search_results):
                formatted_result = {
                    "id": result.get("id", ""),
                    "doc_id": result.get("doc_id", ""),
                    "type": result.get("type", ""),
                    "content": result.get("content", ""),
                    "l1_intent": result.get("l1_intent", ""),
                    "l2_intent": result.get("l2_intent", ""),
                    "confidence": result.get("confidence", ""),
                    "table_id": result.get("table_id", ""),
                    "source_file": result.get("source_file", ""),
                    "score": result.get("@search.score", 0.0),
                    "rank": idx + 1
                }
                results.append(formatted_result)
            
            search_api_duration = time.time() - search_api_start
            print(f"⏱️  [PLACEMENTS SEARCH API CALL END] Duration: {search_api_duration:.2f}s | Found: {len(results)} chunks")
            
            total_search_duration = time.time() - search_start
            print(f"⏱️  [PLACEMENTS SEARCH END] Total Duration: {total_search_duration:.2f}s")
            
            logger.info(f"✅ Placements hybrid search found {len(results)} chunks")
            return results
            
        except Exception as e:
            duration = time.time() - search_start
            print(f"⏱️  [PLACEMENTS SEARCH ERROR] Duration: {duration:.2f}s")
            logger.error(f"❌ Placements hybrid search error: {e}")
            import traceback
            traceback.print_exc()
            # Fallback to keyword search
            return await self._keyword_search_only(query, top_k)
    
    async def _keyword_search_only(
        self,
        query: str,
        top_k: int
    ) -> List[Dict[str, Any]]:
        """Fallback to keyword-only search if vector search fails"""
        try:
            logger.info(f"🔍 Placements keyword-only search | Query: '{query}'")
            
            search_results = self.search_client.search(
                search_text=query,
                select=[
                    "id", "doc_id", "type", "content", "l1_intent", 
                    "l2_intent", "confidence", "table_id", "source_file"
                ],
                top=top_k
            )
            
            results = []
            for idx, result in enumerate(search_results):
                results.append({
                    "id": result.get("id", ""),
                    "doc_id": result.get("doc_id", ""),
                    "type": result.get("type", ""),
                    "content": result.get("content", ""),
                    "l1_intent": result.get("l1_intent", ""),
                    "l2_intent": result.get("l2_intent", ""),
                    "confidence": result.get("confidence", ""),
                    "table_id": result.get("table_id", ""),
                    "source_file": result.get("source_file", ""),
                    "score": result.get("@search.score", 0.0),
                    "rank": idx + 1
                })
            
            logger.info(f"✅ Placements keyword search found {len(results)} results")
            return results
            
        except Exception as e:
            logger.error(f"❌ Placements keyword search error: {e}")
            import traceback
            traceback.print_exc()
            return []
    
    async def search_and_build_context(
        self,
        query: str,
        top_k: int = 5
    ) -> Tuple[List[Dict[str, Any]], str]:
        """
        Search placements index using hybrid (vector + keyword) and build context string
        
        Args:
            query: User query text about placements
            top_k: Number of results to return
            
        Returns:
            Tuple of (search_results, context_string)
        """
        print(f"\n⏱️  [PLACEMENTS SEARCH & BUILD CONTEXT START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        start_time = time.time()
        
        # Perform hybrid search on placements index
        results = await self.hybrid_search_placements(query, top_k)
        
        # Build context string
        context = self._build_context_string(results, query)
        
        duration = time.time() - start_time
        print(f"⏱️  [PLACEMENTS SEARCH & BUILD CONTEXT END] Total Duration: {duration:.2f}s\n")
        
        return results, context
    
    def _build_context_string(
        self, 
        results: List[Dict[str, Any]], 
        query: str
    ) -> str:
        """
        Build context string from placements search results to pass to agent
        
        Args:
            results: Search results from placements index
            query: Original user query
            
        Returns:
            Formatted context string
        """
        if not results:
            return "[No placement information found in knowledge base]"
        
        context_parts = [
            "[PLACEMENTS KNOWLEDGE BASE]",
            f"User Query: {query}",
            f"Retrieved {len(results)} relevant placement records using hybrid search (vector + keyword):",
            ""
        ]
        
        for idx, result in enumerate(results, 1):
            # Add the main content
            context_parts.append(result['content'])
            
            # Add metadata if available (optional - can be removed if not needed)
            metadata_parts = []
            if result.get('type'):
                metadata_parts.append(f"Type: {result['type']}")
            if result.get('l2_intent'):
                metadata_parts.append(f"Category: {result['l2_intent']}")
            if result.get('source_file'):
                metadata_parts.append(f"Source: {result['source_file']}")
            
            if metadata_parts:
                context_parts.append(f"[{', '.join(metadata_parts)}]")
            
            context_parts.append("")
        
        context_parts.append("[END PLACEMENTS KNOWLEDGE BASE]")
        context_parts.append("")
        
        return "\n".join(context_parts)


# Global instance
placements_search_service = PlacementsSearchService()
