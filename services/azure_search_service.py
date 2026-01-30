"""
Azure AI Search Service for Amity Chatbot
Intent-based HYBRID search (vector + keyword) with embeddings
Integrates with Azure OpenAI embedding model
Updated for L2 Intent Classification
Supports multiple campus indexes (Noida, Ranchi)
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

# Import your existing components
from config import settings
from services.intent_classifier import IntentType

logger = logging.getLogger(__name__)


class EmbeddingService:
    """Service to generate embeddings using Azure OpenAI (async)"""
    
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
            logger.info(f"✅ Embedding service initialized - Model: {self.embedding_deployment} (AsyncAzureOpenAI)")
            print(f"✅ Embedding service initialized - Model: {self.embedding_deployment} (AsyncAzureOpenAI)")
        except Exception as e:
            logger.error(f"❌ Failed to initialize embedding service AsyncAzureOpenAI: {e}")
            print(f"❌ Failed to initialize embedding service AsyncAzureOpenAI: {e}")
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
            logger.error("Embedding client not initialized")
            return []
        
        try:
            start_time = time.time()
            print(f"⏱️  [EMBEDDING START - AzureOpenAI] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            
            # Clean text
            text_clean = text.replace("\n", " ").strip()
            
            # Generate embedding using async client (non-blocking)
            response = await self.async_client.embeddings.create(
                input=text_clean,
                model=self.embedding_deployment
            )
            
            embedding = response.data[0].embedding
            duration = time.time() - start_time
            print(f"⏱️  [EMBEDDING END - AzureOpenAI] Duration: {duration:.2f}s | Dimensions: {len(embedding)}")
            logger.info(f"✅ Generated embedding with {len(embedding)} dimensions in {duration:.2f}s")
            return embedding
            
        except Exception as e:
            duration = time.time() - start_time if 'start_time' in locals() else 0
            print(f"⏱️  [EMBEDDING ERROR] Duration: {duration:.2f}s")
            logger.error(f"❌ Error generating embedding: {e}")
            return []


class AzureSearchService:
    """
    Azure AI Search service with campus-based index routing and hybrid search
    Uses vector + keyword search with Azure OpenAI embeddings
    Supports multiple campus indexes: Noida and Ranchi
    """
    
    def __init__(self):
        """Initialize Azure AI Search client and embedding service"""
        # Azure AI Search configuration
        self.search_endpoint = os.getenv("AZURE_SEARCH_ENDPOINT") or settings.AZURE_SEARCH_ENDPOINT
        self.search_key = os.getenv("AZURE_SEARCH_KEY") or settings.AZURE_SEARCH_KEY
        self.vector_field = "content_vector"
        
        # Campus-to-index mapping
        self.campus_indexes = {
            "Noida": "rag-intent-l1-l2-classified",
            "Bangalore": "blr-rag-intent-l1-l2-classified",
            "Gurgaon": "ggm-rag-intent-l1-l2-classified",
            "Gwalior": "gwl-rag-intent-l1-l2-classified",
            "Jaipur": "jai-rag-intent-l1-l2-classified",
            "Lucknow": "lko-rag-intent-l1-l2-classified",
            "Mumbai": "mum-rag-intent-l1-l2-classified",
            "Ranchi": "ranchi-rag-intent-l1-l2-classified",
            "Raipur": "rpr-rag-intent-l1-l2-classified",
        }
        
        # Cache for search clients per campus
        self.search_clients = {}
        
        # Initialize search clients for each campus
        for campus, index_name in self.campus_indexes.items():
            try:
                client = SearchClient(
                    endpoint=self.search_endpoint,
                    index_name=index_name,
                    credential=AzureKeyCredential(self.search_key)
                )
                self.search_clients[campus] = client
                logger.info(f"✅ Azure AI Search client initialized - Campus: {campus} | Index: {index_name}")
                print(f"✅ Azure AI Search client initialized - Campus: {campus} | Index: {index_name}")
            except Exception as e:
                logger.error(f"❌ Failed to initialize Azure AI Search for {campus}: {e}")
                print(f"❌ Failed to initialize Azure AI Search for {campus}: {e}")
                self.search_clients[campus] = None
        
        # Initialize embedding service
        self.embedding_service = EmbeddingService()
        
        # Map L2 IntentType to l1_intent field values (for backward compatibility with index)
        # Groups L2 intents by their L1 parent category
        self.intent_to_filter = {
            # Fee Details L2 Intents → L1: "Fee Details"
            IntentType.FEE_DETAILS_DOMESTIC_PROGRAM_FEE: "Fee Details",
            IntentType.FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE: "Fee Details",
            IntentType.FEE_DETAILS_FOREIGN_CATEGORY_FEE: "Fee Details",
            IntentType.FEE_DETAILS_APPLICATION_FEE: "Fee Details",
            IntentType.FEE_DETAILS_HOSTEL_FEE: "Fee Details",
            IntentType.FEE_DETAILS_EXAM_FEE: "Fee Details",
            IntentType.FEE_DETAILS_SECURITY_DEPOSIT: "Fee Details",
            IntentType.FEE_DETAILS_MISC_CHARGES: "Fee Details",
            IntentType.FEE_ESCALATION_AND_NOTES: "Fee Details",
            IntentType.FEE_DETAILS_REFUND_POLICY: "Fee Details",
            
            # Eligibility Criteria L2 Intents → L1: "Eligibility Criteria"
            IntentType.ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT: "Eligibility Criteria",
            IntentType.ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT: "Eligibility Criteria",
            IntentType.ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC: "Eligibility Criteria",
            
            # Other L1 Intents (unchanged)
            IntentType.ADMISSION_DETAILS: "Admission Details",
            IntentType.SCHOLARSHIPS: "Scholarships",
            IntentType.FACILITIES: "Facilities",
            IntentType.PLACEMENTS: "Placements",
            IntentType.CONTACT_INFO: "Contact Info",
        }
    
    def get_search_client(self, campus: str) -> Optional[SearchClient]:
        """
        Get the appropriate search client for the given campus
        
        Args:
            campus: Campus name (Noida, Ranchi)
            
        Returns:
            SearchClient instance or None
        """
        if campus not in self.search_clients:
            logger.error(f"❌ No search client configured for campus: {campus}")
            print(f"❌ No search client configured for campus: {campus}")
            # Fallback to Noida if campus not found
            return self.search_clients.get("Noida")
        
        return self.search_clients.get(campus)
    
    def build_intent_filter(self, intent: IntentType) -> Optional[str]:
        """
        Build OData filter for Azure AI Search based on L2 intent
        
        Args:
            intent: L2 IntentType from classification
            
        Returns:
            OData filter string or None
        """
        # Don't filter for unknown, out-of-context, or intents that don't use search
        skip_filter_intents = [
            IntentType.UNKNOWN,
            IntentType.OUT_OF_CONTEXT,
            IntentType.NSFW_IRRELEVANT,
            IntentType.APPLICATION_STATUS,
            IntentType.COUNSELLING
        ]
        
        if intent in skip_filter_intents:
            return None
        
        # Get the L1 intent value from mapping (for index compatibility)
        l1_intent_value = self.intent_to_filter.get(intent)
        if not l1_intent_value:
            return None
        
        # Build OData filter
        return f"l1_intent eq '{l1_intent_value}'"
    
    def get_l1_category(self, intent: IntentType) -> str:
        """
        Get L1 category name for a given L2 intent
        
        Args:
            intent: L2 IntentType
            
        Returns:
            L1 category name
        """
        return self.intent_to_filter.get(intent, intent.value)
    
    async def hybrid_search_with_intent(
        self,
        query: str,
        intent: IntentType,
        campus: str = "Noida",
        top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Perform HYBRID search (vector + keyword) with L2 intent-based filtering
        
        Args:
            query: User query text
            intent: Classified L2 intent type
            campus: Campus name (Noida, Ranchi)
            top_k: Number of results to return
            
        Returns:
            List of search results with metadata
        """
        print(f"\n⏱️  [SEARCH START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        search_start = time.time()
        
        # Get campus-specific search client
        search_client = self.get_search_client(campus)
        
        if not search_client:
            logger.error(f"Search client not initialized for campus: {campus}")
            return []
        
        try:
            # Step 1: Generate query embedding
            logger.info(f"🔍 Generating embedding for query: '{query}' | Campus: {campus}")
            query_vector = await self.embedding_service.get_embedding(query)
            
            if not query_vector:
                logger.error("Failed to generate query embedding, falling back to keyword search")
                return await self._keyword_search_only(query, intent, campus, top_k)
            
            # Step 2: Build intent filter (maps L2 → L1 for index)
            intent_filter = self.build_intent_filter(intent)
            l1_category = self.get_l1_category(intent)
            
            logger.info(f"🔎 Hybrid search | Query: '{query}' | Campus: {campus} | L2 Intent: {intent.value} | L1 Category: {l1_category} | Filter: {intent_filter}")
            
            # Step 3: Perform hybrid search (vector + keyword with intent filter)
            from azure.search.documents.models import VectorizedQuery
            
            search_api_start = time.time()
            print(f"⏱️  [SEARCH API CALL START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            
            vector_query = VectorizedQuery(
                vector=query_vector,
                k_nearest_neighbors=top_k * 2,  # Get more candidates for better results
                fields=self.vector_field
            )
            
            search_results = search_client.search(
                search_text=query,
                vector_queries=[vector_query],
                filter=intent_filter,
                select=[
                    "id",
                    "doc_id", 
                    "content", 
                    "l1_intent",
                    "type", 
                    "source_file",
                    "table_id",
                    "confidence"
                ],
                top=top_k
            )
            
            # Step 4: Format results
            results = []
            for idx, result in enumerate(search_results):
                formatted_result = {
                    "id": result.get("id", ""),
                    "doc_id": result.get("doc_id", ""),
                    "content": result.get("content", ""),
                    "l1_intent": result.get("l1_intent", ""),
                    "l2_intent": intent.value,  # Add L2 intent to result metadata
                    "type": result.get("type", ""),
                    "source_file": result.get("source_file", ""),
                    "table_id": result.get("table_id", ""),
                    "confidence": result.get("confidence", ""),
                    "score": result.get("@search.score", 0.0),
                    "rank": idx + 1,
                    "campus": campus  # Add campus to result metadata
                }
                results.append(formatted_result)
            
            search_api_duration = time.time() - search_api_start
            print(f"⏱️  [SEARCH API CALL END] Duration: {search_api_duration:.2f}s | Campus: {campus} | Found: {len(results)} chunks")
            
            total_search_duration = time.time() - search_start
            print(f"⏱️  [SEARCH END] Total Duration: {total_search_duration:.2f}s | Campus: {campus} | L2 Intent: {intent.value}")
            
            logger.info(f"✅ Hybrid search found {len(results)} chunks for L2 intent: {intent.value} (L1: {l1_category}) | Campus: {campus}")
            return results
            
        except Exception as e:
            duration = time.time() - search_start
            print(f"⏱️  [SEARCH ERROR] Duration: {duration:.2f}s | Campus: {campus}")
            logger.error(f"❌ Hybrid search error for campus {campus}: {e}")
            # Fallback to keyword search
            return await self._keyword_search_only(query, intent, campus, top_k)
    
    async def hybrid_search_unfiltered(
        self,
        query: str,
        campus: str = "Noida",
        top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Perform HYBRID search (vector + keyword) WITHOUT any intent filtering
        
        Args:
            query: User query text
            campus: Campus name (Noida, Ranchi)
            top_k: Number of results to return
            
        Returns:
            List of search results with metadata
        """
        print(f"\n⏱️  [UNFILTERED SEARCH START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        search_start = time.time()
        
        # Get campus-specific search client
        search_client = self.get_search_client(campus)
        
        if not search_client:
            logger.error(f"Search client not initialized for campus: {campus}")
            return []
        
        try:
            # Generate query embedding
            logger.info(f"🔍 Generating embedding for unfiltered query: '{query}' | Campus: {campus}")
            query_vector = await self.embedding_service.get_embedding(query)
            
            if not query_vector:
                logger.error("Failed to generate query embedding")
                return []
            
            logger.info(f"🔎 Hybrid search (UNFILTERED) | Query: '{query}' | Campus: {campus}")
            
            # Perform hybrid search WITHOUT any filter
            from azure.search.documents.models import VectorizedQuery
            
            vector_query = VectorizedQuery(
                vector=query_vector,
                k_nearest_neighbors=top_k * 2,
                fields=self.vector_field
            )
            
            search_results = search_client.search(
                search_text=query,
                vector_queries=[vector_query],
                filter=None,  # NO FILTER
                select=[
                    "id", "doc_id", "content", "l1_intent",
                    "type", "source_file", "table_id", "confidence"
                ],
                top=top_k
            )
            
            # Format results
            results = []
            for idx, result in enumerate(search_results):
                formatted_result = {
                    "id": result.get("id", ""),
                    "doc_id": result.get("doc_id", ""),
                    "content": result.get("content", ""),
                    "l1_intent": result.get("l1_intent", ""),
                    "type": result.get("type", ""),
                    "source_file": result.get("source_file", ""),
                    "table_id": result.get("table_id", ""),
                    "confidence": result.get("confidence", ""),
                    "score": result.get("@search.score", 0.0),
                    "rank": idx + 1,
                    "campus": campus  # Add campus to result metadata
                }
                results.append(formatted_result)
            
            total_search_duration = time.time() - search_start
            print(f"⏱️  [UNFILTERED SEARCH END] Duration: {total_search_duration:.2f}s | Campus: {campus} | Found: {len(results)} chunks")
            
            logger.info(f"✅ Unfiltered hybrid search found {len(results)} chunks | Campus: {campus}")
            return results
            
        except Exception as e:
            duration = time.time() - search_start
            print(f"⏱️  [UNFILTERED SEARCH ERROR] Duration: {duration:.2f}s | Campus: {campus}")
            logger.error(f"❌ Unfiltered hybrid search error for campus {campus}: {e}")
            return []
    
    async def _keyword_search_only(
        self,
        query: str,
        intent: IntentType,
        campus: str,
        top_k: int
    ) -> List[Dict[str, Any]]:
        """Fallback to keyword-only search if vector search fails"""
        try:
            # Get campus-specific search client
            search_client = self.get_search_client(campus)
            
            if not search_client:
                logger.error(f"Search client not initialized for campus: {campus}")
                return []
            
            intent_filter = self.build_intent_filter(intent)
            
            search_results = search_client.search(
                search_text=query,
                filter=intent_filter,
                select=[
                    "id", "doc_id", "content", "l1_intent",
                    "type", "source_file", "table_id", "confidence"
                ],
                top=top_k
            )
            
            results = []
            for idx, result in enumerate(search_results):
                results.append({
                    "id": result.get("id", ""),
                    "doc_id": result.get("doc_id", ""),
                    "content": result.get("content", ""),
                    "l1_intent": result.get("l1_intent", ""),
                    "l2_intent": intent.value,
                    "type": result.get("type", ""),
                    "source_file": result.get("source_file", ""),
                    "score": result.get("@search.score", 0.0),
                    "rank": idx + 1,
                    "campus": campus
                })
            
            logger.info(f"✅ Keyword search found {len(results)} results | Campus: {campus}")
            return results
            
        except Exception as e:
            logger.error(f"❌ Keyword search error for campus {campus}: {e}")
            return []
    
    async def search_and_build_context(
        self,
        query: str,
        intent: IntentType,
        campus: str = "Noida",
        top_k: int = 5
    ) -> Tuple[List[Dict[str, Any]], str]:
        """
        Search using hybrid (vector + keyword) and build context string
        
        Args:
            query: User query text
            intent: Classified L2 intent type
            campus: Campus name (Noida, Ranchi)
            top_k: Number of results to return
            
        Returns:
            Tuple of (search_results, context_string)
        """
        print(f"\n⏱️  [SEARCH & BUILD CONTEXT START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        start_time = time.time()
        
        # Perform hybrid search with embeddings
        results = await self.hybrid_search_with_intent(query, intent, campus, top_k)
        
        # Build context string
        context = self._build_context_string(results, intent, query, campus)
        
        duration = time.time() - start_time
        print(f"⏱️  [SEARCH & BUILD CONTEXT END] Total Duration: {duration:.2f}s\n")
        
        return results, context
    
    async def search_and_build_context_unfiltered(
        self,
        query: str,
        campus: str = "Noida",
        top_k: int = 5
    ) -> Tuple[List[Dict[str, Any]], str]:
        """
        Search using hybrid (vector + keyword) WITHOUT filtering and build context string
        
        Args:
            query: User query text
            campus: Campus name (Noida, Ranchi)
            top_k: Number of results to return
            
        Returns:
            Tuple of (search_results, context_string)
        """
        print(f"\n⏱️  [UNFILTERED SEARCH & BUILD CONTEXT START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        start_time = time.time()
        
        # Perform unfiltered hybrid search
        results = await self.hybrid_search_unfiltered(query, campus, top_k)
        
        # Build context string
        if not results:
            context = f"[No relevant information found in knowledge base (unfiltered search) | Campus: {campus}]"
        else:
            context_parts = [
                f"[KNOWLEDGE BASE - UNFILTERED SEARCH | Campus: {campus}]",
                f"User Query: {query}",
                f"Retrieved {len(results)} relevant chunks using hybrid search (vector + keyword):",
                ""
            ]
            
            for idx, result in enumerate(results, 1):
                context_parts.append(result['content'])
                context_parts.append("")
            
            context_parts.append("[END KNOWLEDGE BASE]")
            context_parts.append("")
            
            context = "\n".join(context_parts)
        
        duration = time.time() - start_time
        print(f"⏱️  [UNFILTERED SEARCH & BUILD CONTEXT END] Total Duration: {duration:.2f}s\n")
        
        return results, context
    
    def _build_context_string(
        self, 
        results: List[Dict[str, Any]], 
        intent: IntentType,
        query: str,
        campus: str
    ) -> str:
        """
        Build context string from search results to pass to agent
        
        Args:
            results: Search results
            intent: L2 Intent type
            query: Original user query
            campus: Campus name
            
        Returns:
            Formatted context string
        """
        if not results:
            l1_category = self.get_l1_category(intent)
            return f"[No relevant information found in knowledge base for L2 intent: {intent.value} (Category: {l1_category}) | Campus: {campus}]"
        
        l1_category = self.get_l1_category(intent)
        
        context_parts = [
            f"[KNOWLEDGE BASE - L2 Intent: {intent.value} | Category: {l1_category} | Campus: {campus}]",
            f"User Query: {query}",
            f"Retrieved {len(results)} relevant chunks using hybrid search (vector + keyword):",
            ""
        ]
        
        for idx, result in enumerate(results, 1):
            context_parts.append(result['content'])
            context_parts.append("")
        
        context_parts.append("[END KNOWLEDGE BASE]")
        context_parts.append("")
        
        return "\n".join(context_parts)


# Global instance
azure_search_service = AzureSearchService()
