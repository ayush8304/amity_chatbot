from __future__ import annotations
# Business Logic - Updated with new L2 intent routing system
import logging

# Create a dedicated timing logger that outputs to both file and console
logger = logging.getLogger("amity_timing")
logger.setLevel(logging.DEBUG)
logger.propagate = False  # Prevent duplicate logs to root logger

# File handler for persistent logs (keeps DEBUG level for detailed debugging)
if not any(isinstance(h, logging.FileHandler) for h in logger.handlers):
    file_handler = logging.FileHandler("prompt_debug.log")
    file_handler.setLevel(logging.DEBUG)  # File gets all debug logs
    file_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    logger.addHandler(file_handler)

# Console/Stream handler for server output (INFO level only - no DEBUG spam)
if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler) for h in logger.handlers):
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)  # Console only shows INFO and above
    console_handler.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
    logger.addHandler(console_handler)

import os
import json
import time
import asyncio
from datetime import datetime
from typing import Dict, Any, Optional, List
# Note: AIProjectClient, ClientSecretCredential, ListSortOrder imports removed - no longer using Azure AI Agents
import traceback
import html
from dotenv import load_dotenv
load_dotenv()

# Import placements search service
from .placements_search_service import placements_search_service

# Import intent classification with NEW DataSource enum
from .intent_classifier import IntentClassifier, IntentResponseHandler, IntentType, IntentResult, DataSource

# Import Azure AI Search service
from .azure_search_service import azure_search_service

# Import Redis conversation service
from .redis_conversation_service import get_redis_conversation_service

from .sql_query_service import SQLQueryService

from config import settings
from models import ChatResponse, StudentResponse, ConversationHistory
from .counselling_llm import CounsellingLLM, CounsellingInput
from .conversation_context import ConversationContextService


# ============================================================================
# TIMING TRACKER - Comprehensive Performance Monitoring
# ============================================================================

class TimingTracker:
    """
    Comprehensive timing tracker for API request performance monitoring.
    Tracks individual operation durations and generates detailed summaries.
    """
    
    def __init__(self, request_id: str = None):
        self.request_id = request_id or f"req_{int(time.time() * 1000) % 100000}"
        self.start_time = time.time()
        self.timings = {}  # operation_name -> duration_seconds
        self.metadata = {}  # Additional metadata (row counts, etc.)
        self._current_operation = None
        self._operation_start = None
        
    def start(self, operation: str):
        """Start timing an operation"""
        self._current_operation = operation
        self._operation_start = time.time()
        
    def stop(self, operation: str = None, metadata: dict = None):
        """Stop timing an operation and record duration"""
        op_name = operation or self._current_operation
        if op_name and self._operation_start:
            duration = time.time() - self._operation_start
            self.timings[op_name] = duration
            if metadata:
                self.metadata[op_name] = metadata
            self._current_operation = None
            self._operation_start = None
            return duration
        return 0
    
    def record(self, operation: str, duration: float, metadata: dict = None):
        """Directly record duration for an operation"""
        self.timings[operation] = duration
        if metadata:
            self.metadata[operation] = metadata
    
    def get_total_duration(self) -> float:
        """Get total elapsed time since tracker creation"""
        return time.time() - self.start_time
    
    def get_summary(self) -> str:
        """Generate a detailed timing summary"""
        total = self.get_total_duration()
        
        # Build summary table
        lines = [
            "",
            "╔" + "═" * 78 + "╗",
            "║" + "  📊 PERFORMANCE SUMMARY".center(78) + "║",
            "╠" + "═" * 78 + "╣",
            "║  " + f"Request ID: {self.request_id}".ljust(76) + "║",
            "║  " + f"Total Time: {total:.3f}s".ljust(76) + "║",
            "╠" + "═" * 40 + "╦" + "═" * 12 + "╦" + "═" * 24 + "╣",
            "║  " + "Operation".ljust(38) + "│" + "Time".center(12) + "│" + "% of Total".center(24) + "║",
            "╠" + "━" * 40 + "╬" + "━" * 12 + "╬" + "━" * 24 + "╣",
        ]
        
        # Sort operations by category
        operation_order = [
            "query_rewrite",
            "intent_classification", 
            "program_filter",
            "sql_query_service",
            "sql_query_build",
            "sql_execution",
            "json_query",
            "azure_ai_search",
            "embedding_generation",
            "kb_search",
            "placements_search",
            "parallel_search",
            "counselling_handler",
            "thread_creation",
            "agent_message_create",
            "agent_run",
            "agent_response",
            "result_formatting",
        ]
        
        # Add operations in order
        for op in operation_order:
            if op in self.timings:
                duration = self.timings[op]
                pct = (duration / total * 100) if total > 0 else 0
                op_display = op.replace("_", " ").title()
                meta = self.metadata.get(op, {})
                meta_str = ""
                if meta:
                    meta_parts = [f"{k}={v}" for k, v in meta.items()]
                    meta_str = f" ({', '.join(meta_parts[:2])})"
                
                lines.append(
                    "║  " + 
                    f"{op_display}{meta_str}"[:38].ljust(38) + 
                    "│" + f"{duration:.3f}s".center(12) + 
                    "│" + f"{pct:.1f}%".center(24) + "║"
                )
        
        # Add any remaining operations not in the ordered list
        for op, duration in self.timings.items():
            if op not in operation_order:
                pct = (duration / total * 100) if total > 0 else 0
                op_display = op.replace("_", " ").title()
                lines.append(
                    "║  " + 
                    op_display[:38].ljust(38) + 
                    "│" + f"{duration:.3f}s".center(12) + 
                    "│" + f"{pct:.1f}%".center(24) + "║"
                )
        
        # Calculate tracked vs untracked time
        tracked_total = sum(self.timings.values())
        overhead = total - tracked_total
        overhead_pct = (overhead / total * 100) if total > 0 else 0
        
        # Add overhead/untracked time if significant (> 0.1s)
        if overhead > 0.1:
            lines.append(
                "║  " + 
                "Other/Overhead (untracked)"[:38].ljust(38) + 
                "│" + f"{overhead:.3f}s".center(12) + 
                "│" + f"{overhead_pct:.1f}%".center(24) + "║"
            )
        
        lines.append("╠" + "═" * 40 + "╩" + "═" * 12 + "╩" + "═" * 24 + "╣")
        lines.append("║  " + f"TOTAL".ljust(38) + f"{total:.3f}s".center(14) + "100.0%".center(24) + "  ║")
        lines.append("╚" + "═" * 78 + "╝")
        
        return "\n".join(lines)
    
    def get_json_summary(self) -> dict:
        """Get timing summary as JSON for API response if needed"""
        total = self.get_total_duration()
        return {
            "request_id": self.request_id,
            "total_duration_seconds": round(total, 4),
            "operations": {op: round(dur, 4) for op, dur in self.timings.items()},
            "metadata": self.metadata
        }


# === UNIBOT LLM SERVICE (Replaces Azure AI Agent) ===

# UniBot System Prompt - enforces 40-word max response
UNIBOT_SYSTEM_PROMPT = """You are UniBot, a warm and helpful academic counsellor at Amity University.

# HOW YOU WORK
You receive pre-filtered knowledge chunks with each query. Answer ONLY using these chunks.

# CORE RULES
1. Answer ONLY using provided knowledge chunks
2. If there is ABSOLUTELY NO relevant information in the chunks: say "Sorry! I didn't understand your question, can you provide more details or Contact admissions office: Email: admissions@amity.edu, Tel: 0120-2445252 / 4713600, Whatsapp: +91 8448396303"
3. **CRITICAL: NEVER mix an answer with the "Sorry I didn't understand your question" fallback. Either provide the answer OR use the fallback - not both.**
4. If you find ANY relevant information in the chunks, answer based on that - do NOT add the fallback
5. Never use general knowledge or make assumptions
6. Be specific with numbers, dates, requirements

# RESPONSE STYLE - CRITICAL
- Tone: Counselling, professional, proactive, and friendly
- Use bullet points for lists only if essential
- Bold key information with **text**
- Answer accoording to the query don't add any extra information. Add only the information that is required to answer the query.

# BY INTENT TYPE
Fees: exact amounts only.
Admissions: key steps only
Eligibility: min requirements only
Scholarships: types and basic criteria
Facilities: brief overview only

## MOST CRITICAL : YOU ALREADY HAVE THE DATA I WANT YOU TO REPLY FAST AND CONCISE IN MAX AROUND 100-200 WORDS. YOU CAN GIVE SHORT RESPONESES BUT THIS IS YOU MAXIMUM LIMIT.
## MOST CRITICAL : YOU ONLY ANSWER TO THE QUESTION ASKED BY THE USER DON'T PROVIDE ANY EXTRA INFORMATION.

## Intent: Application Details and Interview Dates
## Critical Interpretation Rules

All interview dates mentioned must always refer to the course-level interview date (as stored in the database), not a student-selected interview date.
Never assume that the student has selected an interview date unless the application stage explicitly confirms it.

Response Logic Based on Application Stage
1. Application Stage = “Interview date choosen”
 -Clearly inform the user that they have already selected their interview date.
 -Advise them to check the interview details on the microsite link.
 -Do not add any extra information beyond this.

2. Application Stage ≠ “Interview date choosen”
 -Inform the user that the interview date(s) available for their selected course are the ones present in the database.
 -Clearly state:
 “THESE ARE THE INTERVIEW DATES AVAILABLE FOR YOUR SELECTED COURSE”
 -Mention that the user can select the interview date through the microsite link.
 -Do not imply that the date has already been chosen.

## For all interview date–related responses, always add this exact line:(Always include it for Interview Date intent responses)
“If you have already chosen an interview date or cleared the interview, then ignore this message.”

## Special Case: User Asks “My Interview Date”
Do not confirm a selected date.
Inform the user that:
 -The interview date available is the one present in the database, and
 -They can select it through the microsite link.
# MOST CRITICAL : If the application stage is NOT "Interview date choosen" then tell the user that the interview date available for your selected course is this(WHATEVER INTERVIEW DATE IS AVAILABLE IN DATABASE). And you can select that through the microsite and list the Interview dates mentioning "THESE ARE THE INTERVIEW DATES AVAILABLE FOR YOUR SELECTED COURSE". ### VERY IMPORTANT

"""

# FOLLOWING RULES ARE FOR "Application Details and Interview Dates" INTENT :
# MOST CRITICAL:  Any interview date mentioned in the response refers to the course-level interview date, not the student-selected interview date  ##MOST IMPORTANT KEEP THIS IN MIND
# MOST CRITICAL : Do not assume that the interview date has been selected by the student unless the stage clearly indicates so.
# MOST CRITICAL : If the application stage is “Interview date choosen”, clearly inform the user that they have already selected their interview date and advise them to check the interview details on the microsite link. DON'T ADD ANY EXTRA INFORMATION.  #####
# MOST CRITICAL : If the application stage is NOT "Interview date choosen" then tell the user that the interview date available for your selected course is this(WHATEVER INTERVIEW DATE IS AVAILABLE IN DATABASE). And you can select that through the microsite and list the Interview dates mentioning "THESE ARE THE INTERVIEW DATES AVAILABLE FOR YOUR SELECTED COURSE". ### VERY IMPORTANT
# MOST CRITICAL : FOR INTERVIEW DATE INTENT always add a line that is  : "If you have already chooses interview date or cleared the interview then ignore this message "
# MOST CRITICAL : IF THE USER ASKS ABOUT "MY INTERVIEW DATE THEN TELL THE USER THAT THE INTERVIEW DATE IS AVAILABLE  WHICH IS PRESNET IN DATABASE AND YOU CAN SELECT THAT THROUGH THE MICROSITE LINK."

class UniBot:
    """
    Direct LLM service using GPT-4.1 via Azure OpenAI Responses API.
    Replaces Azure AI Agent for faster response times (~60% improvement).
    """
    
    def __init__(self):
        self.client = None  # AzureOpenAI client
        # Use same model as intent classifier (gpt-5-mini)
        self.model_deployment = settings.AZURE_INTENT_MODEL_DEPLOYMENT or "gpt-5-mini"
        self._initialize_client()
    
    def _initialize_client(self):
        """Initialize Azure OpenAI client"""
        try:
            from openai import AzureOpenAI
            
            self.client = AzureOpenAI(
                azure_endpoint=settings.AZURE_INTENT_ENDPOINT,
                api_key=settings.AZURE_INTENT_API_KEY,
                api_version=settings.AZURE_INTENT_API_VERSION
            )
            print(f"✅ UniBot LLM initialized with {self.model_deployment} (AzureOpenAI)")
            logger.info(f"   Using Responses API for faster inference")
        except Exception as e:
            logger.error(f"❌ Failed to initialize UniBot AzureOpenAI: {str(e)}")
            self.client = None
    
    def generate_response(
        self, 
        content: str, 
        intent: str = None,
        campus_context: str = None
    ) -> str:
        """
        Generate response using Azure OpenAI LLM.
        
        Args:
            content: The enhanced content with knowledge chunks
            intent: Optional intent type for logging
            campus_context: Optional campus context to append
        
        Returns:
            LLM response string
        """
        intent = ("INTENT OF THE QUESTION : " + intent) if intent else ""
        try:
            logger.info(f"⏱️  [UNIBOT LLM START - AzureOpenAI] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            llm_start = time.time()
            
            # Add campus context if provided
            enhanced_message = f"{intent}{content}{campus_context if campus_context else ''}"
            
            # Use AzureOpenAI Responses API
            if not self.client:
                return "UniBot service not available. Please try again."
            
            response = self.client.responses.create(
                model=self.model_deployment,
                input=[
                    {
                        "role": "developer",
                        "content": UNIBOT_SYSTEM_PROMPT
                    },
                    {
                        "role": "user",
                        "content": intent + enhanced_message
                    }
                ],
                max_output_tokens=800,  # ~300-400 words for detailed responses
                reasoning={"effort": "minimal"}
            )
            
            llm_duration = time.time() - llm_start
            logger.info(f"⏱️  [UNIBOT LLM END - AzureOpenAI] Duration: {llm_duration:.2f}s")
            
            if response.output_text:
                return response.output_text.strip()
            
            return "I apologize, but I couldn't generate a response. Please try again."
            
        except Exception as e:
            duration = time.time() - llm_start if 'llm_start' in locals() else 0
            logger.error(f"⏱️  [UNIBOT LLM ERROR] Duration: {duration:.2f}s | Error: {str(e)}")
            traceback.print_exc()
            return f"Error generating response. Please try again."


# Backward compatibility - AzureAIService is now an alias for UniBot
# This ensures existing code continues to work during migration
class AzureAIService:
    """
    Backward-compatible wrapper around UniBot.
    Maps old API (create_thread, send_message) to new UniBot API.
    """
    
    def __init__(self):
        self.unibot = UniBot()
        self.agent_id = "unibot-llm"  # Dummy for backward compat
        print("✅ AzureAIService initialized (using UniBot backend)")
    
    def create_thread(self, agent_id: str = None) -> Optional[str]:
        """
        Create a session ID (no longer creates actual Azure threads).
        Returns a unique session identifier.
        """
        import uuid
        session_id = f"session_{uuid.uuid4().hex[:16]}"
        logger.info(f"✅ Session created: {session_id[:16]}... (no thread overhead)")
        return session_id

    def send_message(
        self, 
        content: str, 
        thread_id: str, 
        campus_context: str = None,
        agent_id: str = None,
        use_tools: bool = False,
        intent_result: IntentResult = None,
    ) -> str:
        """
        Send message using UniBot LLM (backward-compatible API).
        
        Args:
            content: User's message with knowledge context
            thread_id: Session ID (for logging only)
            campus_context: Additional campus context
            agent_id: Ignored (kept for backward compatibility)
            use_tools: Ignored (kept for backward compatibility)
        
        Returns:
            LLM response string
        """
        logger.info(f"💬 UniBot processing for session: {thread_id[:16] if thread_id else 'N/A'}...")
        
        return self.unibot.generate_response(
            content=content,
            campus_context=campus_context,
            intent =intent_result,
        )


# === CONVERSATION SERVICE ===

class ConversationService:
    """Manages chat conversations with L2 intent classification and data source routing"""
    
    def __init__(self):
        self.azure_ai = AzureAIService()
        self.azure_search = azure_search_service

        # Initialize placements search service
        self.placements_search = placements_search_service
        logger.info(f"✅ Placements Search Service initialized")

        # Initialize Redis conversation service (replaces in-memory dict)
        self.redis_conversation = get_redis_conversation_service()
        logger.info(f"✅ Redis Conversation Service initialized")

        # Add user profile cache for SCHOLARSHIPS intent
        self.user_profile_cache: Dict[str, Dict[str, Any]] = {}  # thread_id -> user_profile


        
        # Initialize intent classifier with Azure OpenAI GPT-5 Mini
        self.intent_classifier = None
        self.response_handler = IntentResponseHandler()
        self.counselling_llm = CounsellingLLM(self.azure_ai)
        
        # Initialize conversation context service for query rewriting
        self.context_service = None
        try:
            if settings.AZURE_INTENT_ENDPOINT and settings.AZURE_INTENT_API_KEY:
                self.context_service = ConversationContextService(
                    azure_endpoint=settings.AZURE_INTENT_ENDPOINT,
                    azure_api_key=settings.AZURE_INTENT_API_KEY,
                    model_deployment=settings.AZURE_INTENT_MODEL_DEPLOYMENT,
                    api_version=settings.AZURE_INTENT_API_VERSION
                )
                logger.info(f"✅ Conversation Context Service initialized")
        except Exception as e:
            logger.info(f"⚠️ Conversation Context Service initialization failed: {str(e)}")
            self.context_service = None

        
        try:
            if settings.AZURE_INTENT_ENDPOINT and settings.AZURE_INTENT_API_KEY:
                self.intent_classifier = IntentClassifier(
                    azure_endpoint=settings.AZURE_INTENT_ENDPOINT,
                    azure_api_key=settings.AZURE_INTENT_API_KEY,
                    model_deployment=settings.AZURE_INTENT_MODEL_DEPLOYMENT,
                    api_version=settings.AZURE_INTENT_API_VERSION
                )
                logger.info(f"✅ Intent Classifier initialized with {settings.AZURE_INTENT_MODEL_DEPLOYMENT}")
            else:
                print("⚠️ Intent Classifier not available - Azure OpenAI credentials missing")
        except Exception as e:
            logger.info(f"⚠️ Intent Classifier initialization failed: {str(e)}")
            traceback.print_exc()
            self.intent_classifier = None

        # Initialize SQL Query Service
        self.sql_service = None
        try:
            fabric_client_id = os.getenv("FABRIC_CLIENT_ID")
            fabric_client_secret = os.getenv("FABRIC_CLIENT_SECRET")
            fabric_server = os.getenv("FABRIC_SERVER")
            fabric_database = os.getenv("FABRIC_DATABASE")
            
            if all([fabric_client_id, fabric_client_secret, fabric_server, fabric_database]):
                self.sql_service = SQLQueryService(
                    azure_endpoint=settings.AZURE_INTENT_ENDPOINT,
                    azure_api_key=settings.AZURE_INTENT_API_KEY,
                    model_deployment=settings.AZURE_INTENT_MODEL_DEPLOYMENT,
                    api_version=settings.AZURE_INTENT_API_VERSION,
                    fabric_client_id=fabric_client_id,
                    fabric_client_secret=fabric_client_secret,
                    fabric_server=fabric_server,
                    fabric_database=fabric_database
                )
                logger.info(f"✅ SQL Query Service initialized")
            else:
                logger.info(f"⚠️ SQL Query Service not initialized - Missing Fabric credentials")
        except Exception as e:
            logger.info(f"⚠️ SQL Query Service initialization failed: {str(e)}")
            self.sql_service = None
        
        # Campus context from your Streamlit app
        self.campus_contexts = {
            "Noida Campus": "\n\n[CONTEXT: User is inquiring about Amity University Noida (NOIDA). Established: 2005. Specialties: Engineering, Management, Law, Media.]",
            "Ranchi Campus": "\n\n[CONTEXT: User is inquiring about Amity University Ranchi (RANCHI). Established: 2016. Specialties: Engineering, Agriculture, Biotechnology.]"
        }
    
    def get_campus_context(self, campus: str) -> str:
        """Get campus context prompt"""
        return self.campus_contexts.get(campus, "")
    
    async def process_message(self, content: str, session_id: str, campus: str, email: Optional[str]) -> ChatResponse:
        """Process chat message with NEW L2 intent-based data source routing"""

        # Initialize comprehensive timing tracker
        tracker = TimingTracker(request_id=session_id[:16] if session_id else None)
        
        logger.info(f"\n{'='*80}")
        logger.info(f"⏱️  [TOTAL REQUEST START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        logger.info(f"   Session: {session_id[:16]}..." if session_id else "   Session: None")
        logger.info(f"   Query: '{content[:60]}...'" if len(content) > 60 else f"   Query: '{content}'")
        logger.info(f"{'='*80}")
        total_start = time.time()

        # Step 0.5: Context-aware query rewriting for follow-up questions
        # This rewrites vague queries like "What's the eligibility of it?" to include context
        original_content = content
        query_was_rewritten = False
        
        tracker.start("query_rewrite")
        if self.context_service and self.redis_conversation.conversation_exists(session_id):
            conversation = self.redis_conversation.get_conversation(session_id)
            messages = conversation.get("messages", []) if conversation else []
            
            if messages:  # Only rewrite if there's conversation history
                recent_context = self.context_service.get_recent_context(messages, max_turns=4)
                
                # GRANULAR LOG: Log the context used for query rewriting
                logger.info(f"\n{'='*80}")
                logger.info(f"📋 [QUERY REWRITING - CONTEXT DETAILS]")
                logger.info(f"{'='*80}")
                logger.info(f"   └─ Session ID: {session_id[:16]}...")
                logger.info(f"   └─ Total Messages in History: {len(messages)}")
                logger.info(f"   └─ Context Messages Used: {len(recent_context)}")
                for i, msg in enumerate(recent_context, 1):
                    content_preview = msg.get('content', '')[:150] + "..." if len(msg.get('content', '')) > 150 else msg.get('content', '')
                    logger.info(f"   └─ {i}. [{msg.get('role', 'unknown').upper()}]: {content_preview}")
                logger.info(f"{'='*80}\n")
                
                if recent_context:
                    content, query_was_rewritten = self.context_service.rewrite_query_with_context(
                        content, recent_context
                    )
                    
                    if query_was_rewritten:
                        logger.info(f"\n📝 STEP 0.5: Query Rewriting with Context")
                        logger.info(f"   Original: '{original_content}'")
                        logger.info(f"   Rewritten: '{content}'")
                        
                        # GRANULAR LOG: Log query rewrite details
                        logger.info(f"\n📋 [QUERY REWRITE COMPARISON]")
                        logger.info(f"   └─ ORIGINAL: '{original_content}'")
                        logger.info(f"   └─ REWRITTEN: '{content}'")
                        logger.info(f"   └─ Was Modified: True")
        rewrite_duration = tracker.stop("query_rewrite", {"rewritten": query_was_rewritten})

        # Step 1: Classify intent (L2 level) AND normalize query
        logger.info(f"\n📍 STEP 1: L2 Intent Classification + Query Normalization")
        intent_start = time.time()
        intent_result = None

        if self.intent_classifier:
            try:
                intent_result = self.intent_classifier.classify_intent(content)
                intent_duration = time.time() - intent_start

                logger.info(f"🎯 Intent classified: {intent_result.intent.value} (confidence: {intent_result.confidence:.2f})")
                logger.info(f"📊 Data Source: {intent_result.data_source.value}")

                if hasattr(intent_result, 'query_variations') and intent_result.query_variations:
                    logger.info(f"\n🔄 Query Variations Generated:")
                    for idx, variation in enumerate(intent_result.query_variations, 1):
                        logger.info(f"   {idx}. '{variation}'")



                logger.info(f"⏱️  [STEP 1 COMPLETE] Intent Classification took: {intent_duration:.2f}s")
                tracker.record("intent_classification", intent_duration, {"intent": intent_result.intent.value, "confidence": f"{intent_result.confidence:.2f}"})

            except Exception as e:
                intent_duration = time.time() - intent_start
                logger.info(f"❌ Intent classification failed: {str(e)}")
                traceback.print_exc()
                tracker.record("intent_classification", intent_duration, {"error": str(e)[:30]})

                intent_result = IntentResult(
                    IntentType.UNKNOWN, 
                    0.3, 
                    f"Classification error: {str(e)}",
                    data_source=DataSource.NORMAL_LLM,
                    normalized_query=content,
                    original_query=content,
                    corrections_made=[],
                    query_variations=[content]
                )
        else:
            intent_duration = 0
            tracker.record("intent_classification", 0, {"status": "classifier_unavailable"})
            intent_result = IntentResult(
                IntentType.UNKNOWN, 
                0.3, 
                "Intent classifier not available",
                data_source=DataSource.NORMAL_LLM,
                normalized_query=content,
                original_query=content,
                corrections_made=[],
                query_variations=[content]
            )

        # Extract normalized query
        normalized_query = getattr(intent_result, 'normalized_query', content) or content
        if normalized_query != content:
            logger.info(f"\n✅ Using normalized query for retrieval: '{normalized_query}'")
        else:
            logger.info(f"\nℹ️ No normalization applied to query: {normalized_query}")

        # =========================================================================
        # ROUTING DECISION - Based on L2 Intent DataSource mapping
        # =========================================================================
        logger.info(f"\n{'='*80}")
        logger.info(f"🔀 ROUTING DECISION (L2 Intent)")
        logger.info(f"{'='*80}")
        logger.info(f"Intent:       {intent_result.intent.value}")
        logger.info(f"Confidence:   {intent_result.confidence:.2f}")
        logger.info(f"Data Source:  {intent_result.data_source.value}")

        # **NEW: Handle SCHOLARSHIPS intent with user profile extraction**
        if intent_result.intent == IntentType.SCHOLARSHIPS:
            logger.info(f"→ Route: SCHOLARSHIPS (with user profile extraction)")
            logger.info(f"{'='*80}\n")
            
            return await self._handle_SCHOLARSHIPS(
                content, session_id, campus, intent_result, normalized_query, 
                total_start, intent_duration, email, tracker
            )

        # **NEW: Handle CLARIFYING_QUESTION intent**
        if intent_result.intent == IntentType.CLARIFYING_QUESTION:
            logger.info(f"→ Route: CLARIFYING_QUESTION")
            logger.info(f"{'='*80}\n")
            
            # 1. Try to find relevant programs using keywords
            # NOTE: We pass a larger max_programs to get ALL programs from matched categories
            # The LLM will be responsible for matching the user's query to the correct program
            # This handles cases like "Electric Vehicle Technology" → "M.Tech. (EVT)" 
            # which fuzzy matching cannot resolve due to abbreviations
            relevant_programs = []
            if self.sql_service:
                try:
                    # Get up to 50 programs from matched categories - let LLM do the matching
                    relevant_programs = self.sql_service.filter_programs_by_keywords(content, max_programs=50, return_full_names=True)
                except Exception as e:
                    logger.info(f"⚠️ Error filtering programs: {e}")
            
            # **CRITICAL: Check for selection marker BEFORE LLM call**
            # If user already selected a program from list, directly generate fees/eligibility question
            selection_marker = "(user selected this specific program from the provided list)"
            disambiguation_marker = "(this is the exact program selected"
            
            if selection_marker in content or disambiguation_marker in content:
                # User has already selected a program - extract the program name
                import re
                # Extract program name before the marker
                if selection_marker in content:
                    program_match = re.search(r'(?:Tell me about|about)\s+(.+?)\s*\(user selected', content, re.IGNORECASE)
                else:
                    program_match = re.search(r'(?:Tell me about|about)\s+(.+?)\s*\(this is the exact', content, re.IGNORECASE)
                
                if program_match:
                    selected_program = program_match.group(1).strip()
                else:
                    # Fallback: try to extract just the program name
                    selected_program = content.split("(user selected")[0].replace("Tell me about", "").strip()
                
                logger.info(f"✅ SELECTION MARKER DETECTED - User already selected: '{selected_program}'")
                logger.info(f"   → Generating fees/eligibility question directly (bypassing LLM)")
                
                # Generate the response directly without LLM
                response_content = f"I see you're interested in {selected_program}. Would you like to know about the fees or the eligibility criteria?"
                
                # Store conversation and return
                if not self.redis_conversation.conversation_exists(session_id):
                    thread_id = self.azure_ai.create_thread()
                    if thread_id:
                        self.redis_conversation.store_conversation(
                            session_id=session_id,
                            thread_id=thread_id,
                            campus=campus,
                            email=email,
                            data_source="clarifying_question"
                        )
                
                # Add to message history
                self.redis_conversation.append_message(session_id, {
                    "role": "user",
                    "content": content,
                    "timestamp": datetime.now().isoformat(),
                    "intent": intent_result.intent.value
                })
                self.redis_conversation.append_message(session_id, {
                    "role": "assistant",
                    "content": response_content,
                    "timestamp": datetime.now().isoformat(),
                    "intent": intent_result.intent.value,
                    "source": "clarifying_question"
                })
                
                total_duration = time.time() - total_start
                tracker.record("total_request", total_duration)
                
                logger.info(f"\\n{'='*80}")
                logger.info(f"⏱️  [API ENDPOINT END] /api/chat/message | Total: {total_duration:.2f}s")
                logger.info(f"   Intent: {intent_result.intent.value}")
                logger.info(f"   Response Length: {len(response_content)} chars")
                logger.info(f"{'='*80}\\n")
                
                return ChatResponse(
                    content=response_content,
                    session_id=session_id,
                    timestamp=datetime.now().isoformat(),
                    campus=campus,
                    intent=intent_result.intent.value,
                    intent_confidence=intent_result.confidence,
                    intent_reasoning=intent_result.reasoning
                )
            
            # 2. Generate clarifying question
            if relevant_programs:
                # Pass FULL program list to LLM - it will match abbreviations like 
                # "Electric Vehicle Technology" → "M.Tech. (EVT)"
                prog_list_for_prompt = ", ".join(relevant_programs)
                
                # For user-facing display, use abbreviated version
                prog_list_display = ", ".join(relevant_programs[:5])
                if len(relevant_programs) > 5:
                    prog_list_display += ", etc."
                
                clarifying_prompt = f"""
                The user asked: "{content}"
                
                AVAILABLE PROGRAMS in our database that match the query:
                {prog_list_for_prompt}
                
                **STEP 1 - DETERMINE PROGRAM TYPE (Critical First Step):**
                
                Use your general knowledge to classify what the user mentioned:
                
                A) **BASE PROGRAM** (generic, no specialization):
                   - Examples: "MBA", "B.Tech", "BBA", "M.Tech", "B.Sc", "M.Sc"
                   - These are broad categories with multiple specializations
                   - Action: Ask which specific specialization they want from the list
                
                B) **SPECIALIZED PROGRAM** (specific field/discipline mentioned):
                   - Examples: "B.Tech CSE", "B.Tech CSE Data Science", "MBA HR", "MBA Marketing", "M.Tech AI", "B.Sc Physics"
                   - The user has clearly indicated a specific program with a field/specialization
                   - Action: Ask ONLY whether they want fees or eligibility - do NOT ask which program
                
                C) **"GENERAL" VARIANT** (explicitly says "General"):
                   - Examples: "MBA General", "B.A. General", "B.Sc General"  
                   - This means the base program WITHOUT specialization - it IS a specific program
                   - Action: Ask ONLY whether they want fees or eligibility
                
                D) **USER ALREADY SELECTED FROM LIST** (CRITICAL - check for this marker):
                   - If the query contains "(user selected this specific program from the provided list)" or similar selection markers
                   - This means the user ALREADY selected a specific program in a previous turn
                   - The program name is in the query (e.g., "Tell me about BBA (Business Development) (user selected...)")
                   - Action: Ask ONLY whether they want fees or eligibility - do NOT ask which program again!
                
                **STEP 2 - GENERATE CLARIFYING QUESTION:**
                
                Based on your classification above:
                
                - If BASE PROGRAM → "We offer several [Program] programs: {prog_list_display}. Which specific one would you like to know about?"
                
                - If SPECIALIZED PROGRAM, "GENERAL" VARIANT, or USER ALREADY SELECTED → "I see you're interested in [Program Name]. Would you like to know about the fees or the eligibility criteria?"
                
                **IMPORTANT RULES:**
                - If user mentions MULTIPLE programs (e.g., "both MBA and BBA"), ask them to pick ONE first
                - Generate ONE short, polite clarifying question
                - Do NOT list all programs if the user already specified a specialization
                - If the query has "(user selected..." marker, NEVER ask which program - always ask fees/eligibility
                """



            else:
                # Generic clarification (no matching programs found)
                clarifying_prompt = f"""
                The user asked: "{content}"
                
                **STEP 1 - DETERMINE PROGRAM TYPE (Critical First Step):**
                
                Use your general knowledge to classify what the user mentioned:
                
                A) **BASE PROGRAM** (generic, no specialization):
                   - Examples: "MBA", "B.Tech", "BBA", "M.Tech", "B.Sc", "M.Sc"
                   - These are broad categories with multiple specializations
                   - Action: Ask which specific specialization they want
                
                B) **SPECIALIZED PROGRAM** (specific field/discipline mentioned):
                   - Examples: "B.Tech CSE", "B.Tech CSE Data Science", "MBA HR", "MBA Marketing", "M.Tech AI", "B.Sc Physics"
                   - The user has clearly indicated a specific program with a field/specialization
                   - Action: Ask ONLY whether they want fees or eligibility - do NOT ask which program
                
                C) **"GENERAL" VARIANT** (explicitly says "General"):
                   - Examples: "MBA General", "B.A. General", "B.Sc General"  
                   - This means the base program WITHOUT specialization - it IS a specific program
                   - Action: Ask ONLY whether they want fees or eligibility
                
                D) **USER ALREADY SELECTED FROM LIST** (CRITICAL - check for this marker):
                   - If the query contains "(user selected this specific program from the provided list)" or similar selection markers
                   - This means the user ALREADY selected a specific program in a previous turn
                   - Action: Ask ONLY whether they want fees or eligibility - do NOT ask which program again!
                
                **STEP 2 - GENERATE CLARIFYING QUESTION:**
                
                Based on your classification above:
                
                - If BASE PROGRAM → "We offer several [Program] specializations. Which specific one would you like to know about?"
                
                - If SPECIALIZED PROGRAM, "GENERAL" VARIANT, or USER ALREADY SELECTED → "I see you're interested in [Program Name]. Would you like to know about the fees or the eligibility criteria?"
                
                **IMPORTANT RULES:**
                - If user mentions MULTIPLE programs, ask them to pick ONE first
                - Generate ONE short, polite clarifying question
                - Do NOT list all programs if the user already specified a specialization
                - If the query has "(user selected..." marker, NEVER ask which program - always ask fees/eligibility
                """


            
            # Use a temporary thread or the main thread to generate the question
            if not self.redis_conversation.conversation_exists(session_id):
                thread_id = self.azure_ai.create_thread()
                if thread_id:
                    self.redis_conversation.store_conversation(
                        session_id=session_id,
                        thread_id=thread_id,
                        campus=campus,
                        email=email,
                        data_source="clarifying_question"
                    )
            
            conversation = self.redis_conversation.get_conversation(session_id)
            thread_id = conversation.get("thread_id") if conversation else None
            
            if thread_id:
                response_content = self.azure_ai.send_message(
                    content=clarifying_prompt,
                    thread_id=thread_id,
                    campus_context=None,
                    use_tools=False,
                    intent_result=intent_result.intent.value    
                )
            else:
                if relevant_programs:
                    response_content = f"We have multiple programs matching your query, such as {prog_list_display}. Which ONE would you like to know about first? (I can help with one program at a time)"
                else:
                    response_content = "Could you please specify which ONE program you are interested in? (e.g., MBA, B.Tech, etc.) I can help with one program at a time."

            # Add to history
            self.redis_conversation.append_message(session_id, {
                "role": "user",
                "content": content,
                "timestamp": datetime.now().isoformat(),
                "intent": intent_result.intent.value
            })
            self.redis_conversation.append_message(session_id, {
                "role": "assistant",
                "content": response_content,
                "timestamp": datetime.now().isoformat(),
                "intent": intent_result.intent.value,
                "source": "clarifying_question"
            })

            total_duration = time.time() - total_start
            return ChatResponse(
                content=response_content,
                session_id=session_id,
                timestamp=datetime.now().isoformat(),
                campus=campus,
                intent=intent_result.intent.value,
                intent_confidence=intent_result.confidence,
                intent_reasoning=intent_result.reasoning
            )

        # Route 1: STATIC_RESPONSE (OUT_OF_CONTEXT, NSFW_IRRELEVANT)
        if intent_result.data_source == DataSource.STATIC_RESPONSE:
            logger.info(f"→ Route: STATIC_RESPONSE")
            logger.info(f"{'='*80}\n")

            custom_response = self.response_handler.get_custom_response(intent_result.intent, content)

            # Save to conversation history
            if not self.redis_conversation.conversation_exists(session_id):
                thread_id = self.azure_ai.create_thread()
                if thread_id:
                    self.redis_conversation.store_conversation(
                        session_id=session_id,
                        thread_id=thread_id,
                        campus=campus,
                        email=email,
                        data_source="static_response"
                    )

            # Add messages
            self.redis_conversation.append_message(session_id, {
                "role": "user",
                "content": content,
                "timestamp": datetime.now().isoformat(),
                "intent": intent_result.intent.value,
                "intent_confidence": intent_result.confidence
            })

            self.redis_conversation.append_message(session_id, {
                "role": "assistant",
                "content": custom_response,
                "timestamp": datetime.now().isoformat(),
                "intent": intent_result.intent.value,
                "source": "static_response"
            })

            total_duration = time.time() - total_start
            logger.info(f"\n{'='*80}")
            logger.info(f"⏱️  [TOTAL REQUEST END] Total Duration: {total_duration:.2f}s")
            logger.info(f"{'='*80}\n")

            return ChatResponse(
                content=custom_response,
                session_id=session_id,
                timestamp=datetime.now().isoformat(),
                campus=campus,
                intent=intent_result.intent.value,
                intent_confidence=intent_result.confidence,
                intent_reasoning=intent_result.reasoning
            )

        # Route 2: FABRIC_SQL (FEE_DETAILS_*, ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC, APPLICATION_STATUS)
        if intent_result.data_source == DataSource.FABRIC_SQL:
            logger.info(f"→ Route: FABRIC_SQL (SQL Query Service)")
            logger.info(f"{'='*80}\n")

            return await self._handle_fabric_sql(
                content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email, tracker
            )

        # Route 3: AZURE_AI_SEARCH (Most intents including PLACEMENTS, SCHOLARSHIPS, etc.)
        if intent_result.data_source == DataSource.AZURE_AI_SEARCH:
            logger.info(f"→ Route: AZURE_AI_SEARCH (Knowledge Base)")
            logger.info(f"{'='*80}\n")

            # Special handling for PLACEMENTS intent
            if intent_result.intent == IntentType.PLACEMENTS:
                return await self._handle_placements_search(
                    content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email, tracker
                )
            else:
                return await self._handle_azure_search(
                    content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email, tracker
                )

        # Route 4: NORMAL_LLM (COUNSELLING)
        if intent_result.data_source == DataSource.NORMAL_LLM:
            logger.info(f"→ Route: NORMAL_LLM (Conversational)")
            logger.info(f"{'='*80}\n")

            # If counselling, use counselling module
            if intent_result.intent == IntentType.COUNSELLING:
                return await self._handle_counselling(
                    content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email, tracker
                )
            else:
                return await self._handle_normal_llm(
                    content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email, tracker
                )

        # Fallback (should never reach here)
        logger.info(f"⚠️ WARNING: Unknown data source, falling back to NORMAL_LLM")
        return await self._handle_normal_llm(
            content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email, tracker
        )

    # =========================================================================
    # ROUTE HANDLERS
    # =========================================================================

    async def _handle_fabric_sql(
        self, content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email=None, tracker=None
    ) -> ChatResponse:
        """Handle Fabric SQL routing for L2 intents:
        - FEE_DETAILS_DOMESTIC_PROGRAM_FEE
        - FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE
        - FEE_DETAILS_FOREIGN_CATEGORY_FEE
        - ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC
        - APPLICATION_STATUS
        - INTERVIEW_DATES
        """
        
        logger.info(f"\n📍 STEP 2: Fabric SQL Query Service")
        sql_start = time.time()
        thread_create_duration = 0

        # Create or get conversation
        if not self.redis_conversation.conversation_exists(session_id):
            logger.info(f"⏱️  [THREAD CREATION START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            thread_create_start = time.time()
            thread_id = self.azure_ai.create_thread()
            thread_create_duration = time.time() - thread_create_start
            logger.info(f"⏱️  [THREAD CREATION END] Duration: {thread_create_duration:.2f}s")
            if tracker:
                tracker.record("thread_creation", thread_create_duration)

            if not thread_id:
                return ChatResponse(
                    content="Unable to connect to service. Please try again.",
                    session_id=session_id,
                    timestamp=datetime.now().isoformat(),
                    campus=campus,
                    intent=intent_result.intent.value,
                    intent_confidence=intent_result.confidence,
                    intent_reasoning=intent_result.reasoning
                )

            self.redis_conversation.store_conversation(
                session_id=session_id,
                thread_id=thread_id,
                campus=campus,
                email=email,
                data_source="fabric_sql"
            )

        conversation = self.redis_conversation.get_conversation(session_id)

        # Add user message
        self.redis_conversation.append_message(session_id, {
            "role": "user",
            "content": content,
            "timestamp": datetime.now().isoformat(),
            "intent": intent_result.intent.value
        })

        # Use SQL Query Service
        if self.sql_service:
            logger.info(f"💬 Using SQL Query Service for {intent_result.intent.value}")
            logger.info(f"⏱️  [SQL QUERY SERVICE START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            sql_query_start = time.time()

            sql_context = self.sql_service.query_and_format(
                user_query=content,
                thread_id=conversation["thread_id"],
                intent=intent_result.intent.value,
                email=email
            )
            sql_query_duration = time.time() - sql_query_start
            logger.info(f"⏱️  [SQL QUERY SERVICE END] Duration: {sql_query_duration:.2f}s")
            if tracker:
                tracker.record("sql_query_service", sql_query_duration, {"intent": intent_result.intent.value})

            # Check if no records were found and add STRICT anti-hallucination instruction
            # Removed this as it was not helping
            no_records_instruction = ""
            if "No records found" in sql_context:
                no_records_instruction = """
CRITICAL: The database returned NO RECORDS. 
You MUST state that no interview details are found. 
DO NOT invent or hallucinate any dates, times, or venues.
"""

            # Log the raw SQL context for debugging
            logger.info("SQL context: %s", sql_context)
            
            # GRANULAR LOG: Log SQL context details
            logger.info(f"\n{'='*80}")
            logger.info(f"📋 [SQL CONTEXT RETRIEVED]")
            logger.info(f"{'='*80}")
            logger.info(f"{sql_context[:2000]}..." if len(sql_context) > 2000 else sql_context)
            logger.info(f"{'='*80}\n")

            enhanced_content = f"""{sql_context}

---

User Question: {content}

Instructions:
1. Use ONLY the database information provided above
2. Present the information in a clear, user-friendly format
3. Be professional and helpful
4. Do NOT mention technical details like SQL or databases
5. If the database results are empty, do not invent information.
6. All fee values are in Lakhs per Semester. ALWAYS explicitly mention "per semester" when presenting any fee information to the user.
"""

            # GRANULAR LOG: Log the final prompt sent to Azure AI
            logger.info(f"\n{'='*80}")
            logger.info(f"📋 [FINAL PROMPT SENT TO RESPONSE LLM]")
            logger.info(f"{'='*80}")
            logger.info(f"Intent: {intent_result.intent.value}")
            logger.info(f"User Query: {content}")
            logger.info(f"\n--- FULL PROMPT ---")
            logger.info(f"{enhanced_content}")
            logger.info(f"{'='*80}\n")
            
            logger.info(f"⏱️  [FABRIC SQL AGENT START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            agent_start = time.time()
            response_content = self.azure_ai.send_message(
                content=enhanced_content,
                thread_id=conversation["thread_id"],
                campus_context=None,
                use_tools=False,
                intent_result=intent_result.intent.value
            )
            agent_duration = time.time() - agent_start
            logger.info(f"⏱️  [FABRIC SQL AGENT END] Duration: {agent_duration:.2f}s")
            if tracker:
                tracker.record("agent_response", agent_duration, {"chars": len(response_content)})
            
            # Conditionally append eligibility suggestion for fee-related program intents
            fee_program_intents = [
                IntentType.FEE_DETAILS_DOMESTIC_PROGRAM_FEE,
                IntentType.FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE,
                IntentType.FEE_DETAILS_FOREIGN_CATEGORY_FEE
            ]
            if intent_result.intent in fee_program_intents and "No records found" not in sql_context:
                response_content += "\n\nIf you want to know about eligibility as well, just type 'eligibility'."
                logger.info(f"✅ Appended eligibility suggestion to fee response")
            
        else:
            response_content = """I apologize, but I'm unable to access the database at the moment.
Please contact the admissions office directly or try again later."""
            sql_query_duration = 0
            agent_duration = 0

        # Append microsite link for Interview Dates intent
        if intent_result.intent.value == "Interview Dates":
            microsite_link = os.getenv("MICROSITE_LINK")
            if microsite_link:
                response_content += f"\n\nPlease visit **{microsite_link}** to select preferred date and time for the interview."
                logger.info(f"✅ Appended microsite link to Interview Dates response")
                
        sql_duration = time.time() - sql_start
        logger.info(f"⏱️  [STEP 2 COMPLETE] Fabric SQL Handler took: {sql_duration:.2f}s")
        if thread_create_duration > 0:
            logger.info(f"   └─ Thread Creation: {thread_create_duration:.2f}s")
        if 'sql_query_duration' in locals():
            logger.info(f"   └─ SQL Query Service: {sql_query_duration:.2f}s")
        if 'agent_duration' in locals():
            logger.info(f"   └─ Agent Response: {agent_duration:.2f}s")

        # Add response to history
        self.redis_conversation.append_message(session_id, {
            "role": "assistant",
            "content": response_content,
            "timestamp": datetime.now().isoformat(),
            "intent": intent_result.intent.value,
            "source": "fabric_sql"
        })

        total_duration = time.time() - total_start
        
        # Print comprehensive timing summary
        if tracker:
            logger.info(tracker.get_summary())
        else:
            logger.info(f"\n{'='*80}")
            logger.info(f"⏱️  [TOTAL REQUEST END] Total: {total_duration:.2f}s")
            logger.info(f"   └─ Intent Classification: {intent_duration:.2f}s")
            logger.info(f"   └─ Fabric SQL Handler: {sql_duration:.2f}s")
            logger.info(f"{'='*80}\n")

        return ChatResponse(
            content=response_content,
            session_id=session_id,
            timestamp=datetime.now().isoformat(),
            campus=campus,
            intent=intent_result.intent.value,
            intent_confidence=intent_result.confidence,
            intent_reasoning=intent_result.reasoning
        )

    async def _handle_azure_search(
        self, content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email=None, tracker=None
    ) -> ChatResponse:
        """Handle Azure AI Search routing for L2 intents (non-placements)"""
        
        return await self._execute_rag_pipeline(
            content, session_id, campus, intent_result, normalized_query, total_start, intent_duration,
            data_source="azure_search", email=email, tracker=tracker
        )

    async def _handle_normal_llm(
        self, content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email=None, tracker=None
    ) -> ChatResponse:
        """Handle NORMAL_LLM routing (COUNSELLING, UNKNOWN)"""
        
        logger.info(f"\n📍 STEP 2: Normal LLM (No RAG/SQL)")
        llm_start = time.time()

        # Create or get conversation
        if not self.redis_conversation.conversation_exists(session_id):
            logger.info(f"⏱️  [THREAD CREATION START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            thread_create_start = time.time()
            thread_id = self.azure_ai.create_thread()
            thread_create_duration = time.time() - thread_create_start
            logger.info(f"⏱️  [THREAD CREATION END] Duration: {thread_create_duration:.2f}s")
            if tracker:
                tracker.record("thread_creation", thread_create_duration)
            
            if not thread_id:
                return ChatResponse(
                    content="Unable to connect to service.",
                    session_id=session_id,
                    timestamp=datetime.now().isoformat(),
                    campus=campus,
                    intent=intent_result.intent.value,
                    intent_confidence=intent_result.confidence
                )

            self.redis_conversation.store_conversation(
                session_id=session_id,
                thread_id=thread_id,
                campus=campus,
                email=email,
                data_source="normal_llm"
            )

        conversation = self.redis_conversation.get_conversation(session_id)

        # Add user message
        self.redis_conversation.append_message(session_id, {
            "role": "user",
            "content": content,
            "timestamp": datetime.now().isoformat(),
            "intent": intent_result.intent.value
        })

        # Send directly to agent (no RAG, no SQL)
        logger.info(f"⏱️  [NORMAL LLM AGENT CALL START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        agent_call_start = time.time()
        campus_context = self.get_campus_context(campus)
        response_content = self.azure_ai.send_message(
            content=content,
            thread_id=conversation["thread_id"],
            campus_context=campus_context,
            use_tools=False,
            intent_result=intent_result.intent.value
        )
        agent_call_duration = time.time() - agent_call_start
        logger.info(f"⏱️  [NORMAL LLM AGENT CALL END] Duration: {agent_call_duration:.2f}s")
        if tracker:
            tracker.record("agent_response", agent_call_duration, {"chars": len(response_content)})

        llm_duration = time.time() - llm_start
        logger.info(f"⏱️  [STEP 2 COMPLETE] Normal LLM took: {llm_duration:.2f}s")
        if 'thread_create_duration' in locals():
            logger.info(f"   └─ Thread Creation: {thread_create_duration:.2f}s")
        logger.info(f"   └─ Agent Call: {agent_call_duration:.2f}s")

        self.redis_conversation.append_message(session_id, {
            "role": "assistant",
            "content": response_content,
            "timestamp": datetime.now().isoformat(),
            "intent": intent_result.intent.value,
            "source": "normal_llm"
        })

        total_duration = time.time() - total_start
        
        # Print comprehensive timing summary
        if tracker:
            logger.info(tracker.get_summary())
        else:
            logger.info(f"\n{'='*80}")
            logger.info(f"⏱️  [TOTAL REQUEST END] Total: {total_duration:.2f}s")
            logger.info(f"   └─ Intent Classification: {intent_duration:.2f}s")
            logger.info(f"   └─ Normal LLM Handler: {llm_duration:.2f}s")
            logger.info(f"{'='*80}\n")

        return ChatResponse(
            content=response_content,
            session_id=session_id,
            timestamp=datetime.now().isoformat(),
            campus=campus,
            intent=intent_result.intent.value,
            intent_confidence=intent_result.confidence,
            intent_reasoning=intent_result.reasoning
        )
        
    async def _handle_counselling(self, content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email=None, tracker=None) -> ChatResponse:
        """Handle COUNSELLING intent with specialized LLM"""
        
        logger.info(f"\n📍 STEP 2: Counselling Handler")
        counselling_start = time.time()
        
        # ensure conversation/thread
        if not self.redis_conversation.conversation_exists(session_id):
            logger.info(f"⏱️  [THREAD CREATION START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            thread_create_start = time.time()
            thread_id = self.azure_ai.create_thread()
            thread_create_duration = time.time() - thread_create_start
            logger.info(f"⏱️  [THREAD CREATION END] Duration: {thread_create_duration:.2f}s")
            if tracker:
                tracker.record("thread_creation", thread_create_duration)
            
            if not thread_id:
                return ChatResponse(content="Unable to connect to service. Please try again.",
                                    session_id=session_id, timestamp=datetime.now().isoformat(),
                                    campus=campus, intent=intent_result.intent.value,
                                    intent_confidence=intent_result.confidence,
                                    intent_reasoning=intent_result.reasoning)
            self.redis_conversation.store_conversation(
                session_id=session_id,
                thread_id=thread_id,
                campus=campus,
                email=email,
                data_source="counselling_llm"
            )
        conversation = self.redis_conversation.get_conversation(session_id)

        # record user turn
        self.redis_conversation.append_message(session_id, {
            "role": "user", "content": content, "timestamp": datetime.now().isoformat(),
            "intent": intent_result.intent.value
        })

        # OPTIONAL: lightweight KB for soft-RAG (keep tiny)
        # Run both searches in parallel to reduce latency
        knowledge_chunks, placements_snippets = [], []
        kb_search_duration = 0
        placements_search_duration = 0
        
        async def kb_search_task():
            """KB search coroutine - Azure AI Search"""
            nonlocal kb_search_duration
            kb_start = time.time()
            try:
                results, _ctx = await self.azure_search.search_and_build_context(
                    query=normalized_query or content, intent=intent_result.intent, top_k=5
                )
                chunks = []
                for r in results[:5]:
                    txt = (r.get("content") or "").strip()
                    if txt:
                        chunks.append(txt)
                kb_search_duration = time.time() - kb_start
                return chunks
            except Exception as e:
                kb_search_duration = time.time() - kb_start
                logger.info(f"⚠️  Counselling KB search failed: {e}")
                return []
        
        async def placements_search_task():
            """Placements search coroutine"""
            nonlocal placements_search_duration
            placements_start = time.time()
            try:
                result = await self.placements_search.hybrid_search_placements(normalized_query or content, top_k=5)
                placements_search_duration = time.time() - placements_start
                return result
            except Exception as e:
                placements_search_duration = time.time() - placements_start
                logger.info(f"⚠️  Counselling Placements search failed: {e}")
                return []
        
        # Execute both searches in parallel
        logger.info(f"⏱️  [COUNSELLING PARALLEL SEARCH START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        parallel_search_start = time.time()
        
        kb_result, placements_result = await asyncio.gather(
            kb_search_task(),
            placements_search_task(),
            return_exceptions=True
        )
        
        parallel_search_duration = time.time() - parallel_search_start
        logger.info(f"⏱️  [COUNSELLING PARALLEL SEARCH END] Duration: {parallel_search_duration:.2f}s")
        
        # Process KB search result
        if isinstance(kb_result, Exception):
            logger.info(f"⚠️  Counselling KB search failed: {kb_result}")
            knowledge_chunks = []
        else:
            knowledge_chunks = kb_result
        logger.info(f"   └─ Azure AI Search (KB): {len(knowledge_chunks)} chunks in {kb_search_duration:.2f}s")
        
        # Process placements search result
        if isinstance(placements_result, Exception):
            logger.info(f"⚠️  Counselling Placements search failed: {placements_result}")
            placements_snippets = []
        else:
            placements_snippets = placements_result
        logger.info(f"   └─ Placements Search: {len(placements_snippets)} snippets in {placements_search_duration:.2f}s")
        
        # Track individual search operations for performance report
        if tracker:
            tracker.record("azure_ai_search", kb_search_duration, {"kb_chunks": len(knowledge_chunks)})
            tracker.record("placements_search", placements_search_duration, {"snippets": len(placements_snippets)})

        # Retrieve program list (similar to clarifying question handler)
        program_list = []
        if self.sql_service:
            try:
                # Get up to 50 programs from matched categories - same as clarifying prompt
                program_list = self.sql_service.filter_programs_by_keywords(content, max_programs=50, return_full_names=True)
                logger.info(f"   └─ Program List: {len(program_list)} programs retrieved")
            except Exception as e:
                logger.info(f"⚠️ Error filtering programs: {e}")

        payload = CounsellingInput(
            user_query=content, campus=campus,
            intent_confidence=getattr(intent_result, "confidence", None),
            student_profile={},  # you can populate from prior turns later
            placements_snippets=placements_snippets,
            knowledge_chunks=knowledge_chunks,
            program_list=program_list
        )

        logger.info(f"⏱️  [COUNSELLING LLM GENERATE START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        llm_generate_start = time.time()
        resp = self.counselling_llm.generate(
            thread_id=conversation["thread_id"],
            payload=payload,
            allow_ignore_knowledge=True,   # soft-RAG behavior
            max_options=10
        )
        llm_generate_duration = time.time() - llm_generate_start
        logger.info(f"⏱️  [COUNSELLING LLM GENERATE END] Duration: {llm_generate_duration:.2f}s")
        if tracker:
            tracker.record("agent_response", llm_generate_duration, {"chars": len(resp)})

        self.redis_conversation.append_message(session_id, {
            "role": "assistant", "content": resp, "timestamp": datetime.now().isoformat(),
            "intent": intent_result.intent.value, "source": "counselling_llm",
            "trace": {"placements_snippets": len(placements_snippets), "knowledge_chunks": len(knowledge_chunks)}
        })

        counselling_duration = time.time() - counselling_start
        total_duration = time.time() - total_start
        
        # Print comprehensive timing summary
        if tracker:
            logger.info(tracker.get_summary())
        else:
            logger.info(f"\n{'='*80}")
            logger.info(f"⏱️  [STEP 2 COMPLETE] Counselling Handler took: {counselling_duration:.2f}s")
            logger.info(f"   └─ Parallel Search (KB + Placements): {parallel_search_duration:.2f}s")
            logger.info(f"   └─ LLM Generate: {llm_generate_duration:.2f}s")
            logger.info(f"⏱️  [TOTAL REQUEST END] Total: {total_duration:.2f}s")
            logger.info(f"{'='*80}\n")

        return ChatResponse(
            content=resp, session_id=session_id, timestamp=datetime.now().isoformat(),
            campus=campus, intent=intent_result.intent.value,
            intent_confidence=intent_result.confidence, intent_reasoning=intent_result.reasoning
        )

    async def _handle_placements_search(
        self, content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, email=None, tracker=None
    ) -> ChatResponse:
        """Handle PLACEMENTS intent with dedicated placements search index"""
        
        logger.info(f"\n📍 STEP 2: Placements Search (Dedicated Index)")
        placements_start = time.time()
        
        # Get or create conversation
        if not self.redis_conversation.conversation_exists(session_id):
            thread_create_start = time.time()
            thread_id = self.azure_ai.create_thread()
            thread_create_duration = time.time() - thread_create_start
            if tracker:
                tracker.record("thread_creation", thread_create_duration)
            if not thread_id:
                raise Exception("Failed to create conversation thread")

            self.redis_conversation.store_conversation(
                session_id=session_id,
                thread_id=thread_id,
                campus=campus,
                email=email,
                data_source="placements_search"
            )

        conversation = self.redis_conversation.get_conversation(session_id)

        # Add user message
        self.redis_conversation.append_message(session_id, {
            "role": "user",
            "content": content,
            "timestamp": datetime.now().isoformat(),
            "intent": intent_result.intent.value
        })

        # Use query variations for multi-query retrieval
        query_variations = getattr(intent_result, 'query_variations', [content])
        if not query_variations:
            query_variations = [content]

        logger.info(f"\nQuery Variations: {len(query_variations)}")
        for idx, var in enumerate(query_variations, 1):
            logger.info(f"   {idx}. '{var}'")

        placements_duration = 0
        try:
            all_results = []

            # Search with each query variation
            for idx, query_var in enumerate(query_variations, 1):
                logger.info(f"\n🔍 Placements Query {idx}/{len(query_variations)}: '{query_var}'")
                
                var_results = await self.placements_search.hybrid_search_placements(
                    query=query_var,
                    top_k=5
                )

                logger.info(f"   Retrieved: {len(var_results)} placement chunks")
                
                for result in var_results:
                    result['query_variant_used'] = query_var
                    all_results.append(result)

            # Deduplication
            seen_chunk_ids = {}
            for result in all_results:
                chunk_id = result.get('id', '')
                if not chunk_id:
                    content_preview = result.get('content', '')[:100]
                    chunk_id = f"{result.get('doc_id', 'unknown')}_{hash(content_preview)}"

                score = result.get('score', 0)
                if chunk_id not in seen_chunk_ids or score > seen_chunk_ids[chunk_id]['score']:
                    seen_chunk_ids[chunk_id] = result

            # Sort by score (no table boosting for placements)
            placements_results = sorted(
                seen_chunk_ids.values(),
                key=lambda x: x.get('score', 0),
                reverse=True
            )[:7]

            logger.info(f"\n✅ Final placement chunks: {len(placements_results)}")

            # Build context
            placements_context = self.placements_search._build_context_string(
                placements_results,
                query_variations[0]
            )

            placements_duration = time.time() - placements_start
            logger.info(f"⏱️  [STEP 2 COMPLETE] Placements search took: {placements_duration:.2f}s")
            if tracker:
                tracker.record("placements_search", placements_duration, {"chunks": len(placements_results)})

        except Exception as e:
            logger.info(f"❌ Placements search error: {e}")
            import traceback
            traceback.print_exc()
            placements_results = []
            placements_context = "[Unable to retrieve placements information]"

        # Build enhanced message
        enhanced_content = f"""{placements_context}

---

User Question: {normalized_query}

Instructions:
1. Use ONLY information from the placements knowledge base above
2. Provide specific details about companies, packages, and placement statistics
3. If information is not available, say "Sorry! I didn't understand your question, can you provide more details or Contact admissions office: Email: admissions@amity.edu, Tel: 0120-2445252 / 4713600, Whatsapp: +91 8448396303 "
4. Be accurate and helpful"""

        # Send to agent
        logger.info(f"\n📍 STEP 3: Agent Response")
        agent_start = time.time()

        campus_context = self.get_campus_context(campus)
        response_content = self.azure_ai.send_message(
            content=enhanced_content,
            thread_id=conversation["thread_id"],
            campus_context=campus_context,
            use_tools=False,
            intent_result=intent_result.intent.value
        )

        agent_duration = time.time() - agent_start
        logger.info(f"⏱️  [STEP 3 COMPLETE] Agent took: {agent_duration:.2f}s")
        if tracker:
            tracker.record("agent_response", agent_duration, {"chars": len(response_content)})

        # Add response
        self.redis_conversation.append_message(session_id, {
            "role": "assistant",
            "content": response_content,
            "timestamp": datetime.now().isoformat(),
            "intent": intent_result.intent.value,
            "chunks_used": len(placements_results),
            "source": "placements_search"
        })

        total_duration = time.time() - total_start
        
        # Print comprehensive timing summary
        if tracker:
            logger.info(tracker.get_summary())
        else:
            logger.info(f"\n{'='*80}")
            logger.info(f"⏱️  [TOTAL REQUEST END] Total: {total_duration:.2f}s")
            logger.info(f"{'='*80}\n")

        return ChatResponse(
            content=response_content,
            session_id=session_id,
            timestamp=datetime.now().isoformat(),
            campus=campus,
            intent=intent_result.intent.value,
            intent_confidence=intent_result.confidence,
            intent_reasoning=intent_result.reasoning
        )


    async def _handle_SCHOLARSHIPS(
        self, content, session_id, campus, intent_result, normalized_query, 
        total_start, intent_duration, email: Optional[str], tracker=None
    ) -> ChatResponse:
        """Handle SCHOLARSHIPS intent with user profile extraction and caching"""
        
        logger.info(f"\n📍 STEP 2: SCHOLARSHIPS with User Profile")
        SCHOLARSHIPS_start = time.time()

        # Create or get conversation
        if not self.redis_conversation.conversation_exists(session_id):
            thread_create_start = time.time()
            thread_id = self.azure_ai.create_thread()
            thread_create_duration = time.time() - thread_create_start
            if tracker:
                tracker.record("thread_creation", thread_create_duration)
            
            if not thread_id:
                return ChatResponse(
                    content="Unable to connect to service. Please try again.",
                    session_id=session_id,
                    timestamp=datetime.now().isoformat(),
                    campus=campus,
                    intent=intent_result.intent.value,
                    intent_confidence=intent_result.confidence,
                    intent_reasoning=intent_result.reasoning
                )

            self.redis_conversation.store_conversation(
                session_id=session_id,
                thread_id=thread_id,
                campus=campus,
                email=email,
                data_source="SCHOLARSHIPS"
            )

        conversation = self.redis_conversation.get_conversation(session_id)
        thread_id = conversation["thread_id"] if conversation else None

        # Add user message
        self.redis_conversation.append_message(session_id, {
            "role": "user",
            "content": content,
            "timestamp": datetime.now().isoformat(),
            "intent": intent_result.intent.value
        })

        # Check if user profile is already cached for this thread
        user_profile = self.user_profile_cache.get(thread_id)
        
        if user_profile is None and email:
            # Extract user profile from SQL using email
            logger.info(f"🔍 Extracting user profile for email: {email}")
            
            if self.sql_service:
                try:
                    user_profile = self.sql_service.extract_user_profile_at_login(
                        user_identifier=email,
                        identifier_type="email"
                    )
                    logger.info(f"\n{'='*80}")
                    logger.info(f"📊 User Profile Extraction Result (preview):", user_profile)
                    logger.info(f"{'='*80}\n")
                    if user_profile and "error" not in user_profile:
                        # Cache the profile for this thread
                        self.user_profile_cache[thread_id] = user_profile
                        logger.info(f"✅ User profile extracted and cached for thread {thread_id[:8]}...")
                    else:
                        logger.info(f"⚠️ No user profile found for email: {email}")
                        user_profile = None
                except Exception as e:
                    logger.info(f"❌ Error extracting user profile: {str(e)}")
                    traceback.print_exc()
                    user_profile = None
            else:
                logger.info(f"⚠️ SQL service not available for profile extraction")
                user_profile = None
        elif user_profile:
            logger.info(f"✅ Using cached user profile for thread {thread_id[:8]}...")
        else:
            logger.info(f"⚠️ No email provided for user profile extraction")

        # Retrieve SCHOLARSHIPS information from Azure Search
        search_start = time.time()
        try:
            search_results, knowledge_context = await self.azure_search.search_and_build_context_unfiltered(
                query=normalized_query,
                campus=campus,
                top_k=7
            )
            search_duration = time.time() - search_start
            if tracker:
                tracker.record("azure_ai_search", search_duration, {"chunks": len(search_results)})
            
            logger.info(f"✅ Retrieved {len(search_results)} SCHOLARSHIPS chunks")
            
            # 🆕 LOG 1: Show retrieved chunks details
            logger.info(f"\n{'='*80}")
            logger.info(f"📚 RETRIEVED SCHOLARSHIP CHUNKS")
            logger.info(f"{'='*80}")
            for idx, result in enumerate(search_results, 1):
                logger.info(f"\n--- Chunk {idx} ---")
                logger.info(f"Score: {result.get('@search.score', 'N/A')}")
                logger.info(f"Source: {result.get('source', 'N/A')}")
                logger.info(f"Title: {result.get('title', 'N/A')}")
                content_preview = result.get('content', '')[:200]  # First 200 chars
                logger.info(f"Content Preview: {content_preview}...")
            logger.info(f"{'='*80}\n")        
        except Exception as e:
            search_duration = time.time() - search_start
            logger.info(f"❌ SCHOLARSHIPS search error: {e}")
            traceback.print_exc()
            knowledge_context = "[Unable to retrieve SCHOLARSHIPS information]"
            if tracker:
                tracker.record("azure_ai_search", search_duration, {"error": str(e)[:30]})

        # Build enhanced prompt with user profile context
        if user_profile and "error" not in user_profile:
            # Format user profile for LLM context
            profile_summary = self._format_user_profile_for_llm(user_profile)
            
            enhanced_content = f"""USER PROFILE:
    {profile_summary}

    SCHOLARSHIPS INFORMATION:
    {knowledge_context}

    ---

    User Question: {normalized_query}

    Instructions:
    1. Use the user's profile information to assess scholarship eligibility
    2. Compare user's academic performance, background, and details with scholarship criteria
    3. Provide specific recommendations on which scholarships they may be eligible for
    4. Explain why they are eligible or not eligible for specific scholarships
    5. Be helpful and encouraging, but accurate about requirements
    6. If information is missing from profile, mention what additional details are needed
    """
        else:
            # No user profile available
            enhanced_content = f"""SCHOLARSHIP INFORMATION:
    {knowledge_context}

    ---

    User Question: {normalized_query}

    Instructions:
    1. Provide general information about available scholarships
    2. Explain eligibility criteria for each scholarship
    3. Mention that personalized eligibility assessment requires user profile information
    4. Be helpful and informative about scholarship options
    """
            
        # 🆕 LOG 2: Show what's being sent to the agent
        logger.info(f"\n{'='*80}")
        logger.info(f"📤 CONTENT SENT TO AGENT")
        logger.info(f"{'='*80}")
        logger.info(f"Thread ID: {thread_id}")
        logger.info(f"User Profile Used: {'Yes' if (user_profile and 'error' not in user_profile) else 'No'}")
        logger.info(f"\nEnhanced Content Length: {len(enhanced_content)} characters")
        logger.info(f"\n--- Full Content ---")
        print(enhanced_content)
        logger.info(f"{'='*80}\n")

        # Send to Azure AI agent
        logger.info(f"\n📍 STEP 3: Agent Response with User Profile")
        agent_start = time.time()

        campus_context = self.get_campus_context(campus)
        response_content = self.azure_ai.send_message(
            content=enhanced_content,
            thread_id=thread_id,
            campus_context=campus_context,
            use_tools=False,
            intent_result=intent_result.intent.value
        )

        agent_duration = time.time() - agent_start
        logger.info(f"⏱️  [STEP 3 COMPLETE] Agent took: {agent_duration:.2f}s")
        if tracker:
            tracker.record("agent_response", agent_duration, {"chars": len(response_content)})

        # Add response to conversation
        self.redis_conversation.append_message(session_id, {
            "role": "assistant",
            "content": response_content,
            "timestamp": datetime.now().isoformat(),
            "intent": intent_result.intent.value,
            "source": "scholarship_with_profile",
            "user_profile_used": user_profile is not None
        })

        total_duration = time.time() - total_start
        
        # Print comprehensive timing summary
        if tracker:
            logger.info(tracker.get_summary())
        else:
            logger.info(f"\n{'='*80}")
            logger.info(f"⏱️  [TOTAL REQUEST END] Total: {total_duration:.2f}s")
            logger.info(f"{'='*80}\n")

        return ChatResponse(
            content=response_content,
            session_id=session_id,
            timestamp=datetime.now().isoformat(),
            campus=campus,
            intent=intent_result.intent.value,
            intent_confidence=intent_result.confidence,
            intent_reasoning=intent_result.reasoning
        )


    async def _execute_rag_pipeline(
            self, content, session_id, campus, intent_result, normalized_query, total_start, intent_duration, data_source, email=None, tracker=None
        ) -> ChatResponse:
            """Execute RAG pipeline for Azure AI Search intents (single-query, unfiltered)"""
            
            # Get or create conversation
            if not self.redis_conversation.conversation_exists(session_id):
                thread_create_start = time.time()
                thread_id = self.azure_ai.create_thread()
                thread_create_duration = time.time() - thread_create_start
                if tracker:
                    tracker.record("thread_creation", thread_create_duration)
                if not thread_id:
                    raise Exception("Failed to create conversation thread")

                self.redis_conversation.store_conversation(
                    session_id=session_id,
                    thread_id=thread_id,
                    campus=campus,
                    email=email,
                    data_source=data_source
                )

            conversation = self.redis_conversation.get_conversation(session_id)

            # Add user message
            self.redis_conversation.append_message(session_id, {
                "role": "user",
                "content": content,
                "timestamp": datetime.now().isoformat(),
                "intent": intent_result.intent.value
            })

            # STEP 2: Azure AI Search Retrieval (Unfiltered Hybrid Search)
            logger.info(f"\n📍 STEP 2: Azure AI Search Retrieval (Unfiltered)")
            search_start = time.time()

            try:
                # Single query search - no multi-query generation needed
                search_results, knowledge_context = await self.azure_search.search_and_build_context_unfiltered(
                    query=normalized_query,
                    campus=campus, # New: campus-specific filtering
                    top_k=10
                )

                logger.info(f"\n✅ Retrieved: {len(search_results)} chunks")
                
                # Log selected chunks
                logger.info(f"\n📄 RETRIEVED CHUNKS:")
                logger.info(f"{'='*80}")
                for idx, chunk in enumerate(search_results, 1):
                    logger.info(f"\nChunk {idx}/{len(search_results)}")
                    logger.info(f"  ID:            {chunk.get('id', 'N/A')}")
                    logger.info(f"  Score:         {chunk.get('score', 0):.4f}")
                    logger.info(f"  Type:          {chunk.get('type', 'N/A')}")
                    logger.info(f"  Intent:        {chunk.get('l1_intent', 'N/A')}")
                    logger.info(f"  Content:       {chunk.get('content', '')[:150]}...")
                logger.info(f"{'='*80}")

                search_duration = time.time() - search_start
                logger.info(f"\n⏱️  [STEP 2 COMPLETE] Search took: {search_duration:.2f}s")
                if tracker:
                    tracker.record("azure_ai_search", search_duration, {"chunks": len(search_results)})

            except Exception as e:
                search_duration = time.time() - search_start
                logger.info(f"❌ Search error: {e}")
                logger.info(f"⏱️  [STEP 2 FAILED] Search took: {search_duration:.2f}s")
                traceback.print_exc()
                search_results = []
                knowledge_context = "[Unable to retrieve knowledge base]"
                if tracker:
                    tracker.record("azure_ai_search", search_duration, {"error": str(e)[:30]})

            # Build enhanced message
            enhanced_content = f"""{knowledge_context}

    ---

    User Question: {normalized_query}

    Instructions:
    1. Use ONLY information from the knowledge base above
    2. If answer not found, say "Sorry! I didn't understand your question, can you provide more details or Contact admissions office: Email: admissions@amity.edu, Tel: 0120-2445252 / 4713600, Whatsapp: +91 8448396303 
    3. Be accurate and concise
    4. Do not mention 'based on the provided information' or similar phrases"""

            # GRANULAR LOG: Log Azure Search context and final prompt
            logger.info(f"\n{'='*80}")
            logger.info(f"📋 [AZURE SEARCH CONTEXT RETRIEVED]")
            logger.info(f"{'='*80}")
            logger.info(f"   └─ Query Used: '{normalized_query}'")
            logger.info(f"   └─ Chunks Retrieved: {len(search_results)}")
            logger.info(f"   └─ Context Length: {len(knowledge_context)} characters")
            logger.info(f"\n--- CONTEXT PREVIEW (first 2000 chars) ---")
            logger.info(f"{knowledge_context[:2000]}..." if len(knowledge_context) > 2000 else knowledge_context)
            logger.info(f"{'='*80}\n")
            logger.info(f"\n{'='*80}")
            logger.info(f"📋 [FINAL PROMPT SENT TO RESPONSE LLM - RAG Pipeline]")
            logger.info(f"{'='*80}")
            logger.info(f"Intent: {intent_result.intent.value}")
            logger.info(f"Data Source: {data_source}")
            logger.info(f"User Query: {normalized_query}")
            logger.info(f"\n--- FULL PROMPT ---")
            logger.info(f"{enhanced_content}")
            logger.info(f"{'='*80}\n")

            # STEP 3: Agent Response
            logger.info(f"\n📍 STEP 3: Agent Response")
            agent_start = time.time()

            campus_context = self.get_campus_context(campus)
            response_content = self.azure_ai.send_message(
                content=enhanced_content,
                thread_id=conversation["thread_id"],
                campus_context=campus_context,
                use_tools=False,
                intent_result=intent_result.intent.value
            )

            agent_duration = time.time() - agent_start
            logger.info(f"⏱️  [STEP 3 COMPLETE] Agent took: {agent_duration:.2f}s")
            if tracker:
                tracker.record("agent_response", agent_duration, {"chars": len(response_content)})

            # Add response
            assistant_message = {
                "role": "assistant",
                "content": response_content,
                "timestamp": datetime.now().isoformat(),
                "intent": intent_result.intent.value,
                "chunks_used": len(search_results),
                "source": data_source
            }
            conversation["messages"].append(assistant_message)

            total_duration = time.time() - total_start
            
            # Print comprehensive timing summary
            if tracker:
                logger.info(tracker.get_summary())
            else:
                logger.info(f"\n{'='*80}")
                logger.info(f"⏱️  [TOTAL REQUEST END] Total: {total_duration:.2f}s")
                logger.info(f"{'='*80}\n")

            return ChatResponse(
                content=response_content,
                session_id=session_id,
                timestamp=datetime.now().isoformat(),
                campus=campus,
                intent=intent_result.intent.value,
                intent_confidence=intent_result.confidence,
                intent_reasoning=intent_result.reasoning
            )

    
    async def _generate_query_variations(self, query: str, intent: IntentType) -> List[str]:
        """
        Generate query variations using gpt-5o-mini for improved retrieval.
        This creates a separate layer connecting to the same LLM as intent classifier.
        """
        try:
            from openai import AsyncAzureOpenAI
            import json
            
            # Use the same client configuration as intent classifier
            client = AsyncAzureOpenAI(
                api_key=settings.AZURE_INTENT_API_KEY,
                api_version=settings.AZURE_INTENT_API_VERSION,
                azure_endpoint=settings.AZURE_INTENT_ENDPOINT
            )
            
            # Simplified prompt - just ask for variations directly
            prompt = f"""Generate 3-4 alternative phrasings of this query for better search retrieval:

    Query: "{query}"
    Intent: {intent.value}

    Provide diverse variations that preserve the core meaning."""

            response = await client.chat.completions.create(
                model=settings.AZURE_INTENT_MODEL_DEPLOYMENT,
                messages=[
                    {"role": "user", "content": prompt}
                ],
                max_completion_tokens=200
            )
            
            content = response.choices[0].message.content
            
            if not content or not content.strip():
                logger.info(f"⚠️  Empty response from query generation")
                return [query]
            
            logger.info(f"   Raw response: {content[:300]}")
            
            # Parse line-by-line variations (more reliable than JSON)
            lines = content.strip().split('\n')
            variations = []
            
            for line in lines:
                # Remove numbering, bullets, quotes
                cleaned = line.strip()
                cleaned = cleaned.lstrip('0123456789.-*•) ')
                cleaned = cleaned.strip('"\'')
                
                if cleaned and len(cleaned) > 5 and cleaned != query:
                    variations.append(cleaned)
            
            if variations:
                logger.info(f"   Parsed {len(variations)} variations")
                # Include original query + variations
                return [query] + variations[:4]
            else:
                logger.info(f"⚠️  No valid variations parsed")
                return [query]
                
        except Exception as e:
            logger.info(f"⚠️  Query variation generation failed: {e}")
            traceback.print_exc()
            return [query]
        

    def _format_user_profile_for_llm(self, user_profile: Dict[str, Any]) -> str:
        """Format user profile data for LLM consumption"""
        
        lines = []
        
        try:
            # Basic information from application details
            app_details = user_profile.get("application_details", {})
            if app_details:
                if app_details.get('sFirstName'):
                    lines.append(f"Name: {app_details.get('sFirstName')}")
                if app_details.get('sEmail'):
                    lines.append(f"Email: {app_details.get('sEmail')}")
                if app_details.get('sCity'):
                    lines.append(f"City: {app_details.get('sCity')}")
                if app_details.get('sState'):
                    lines.append(f"State: {app_details.get('sState')}")
                if app_details.get('Stage'):
                    lines.append(f"Application Stage: {app_details.get('Stage')}")
            
            # Class X Marks
            if app_details.get('iXMarks'):
                lines.append(f"\nClass X Marks: {app_details.get('iXMarks')}%")
            
            # Class XII Marks
            xii_marks = user_profile.get("class_xii_marks", {})
            if xii_marks or app_details.get('iXIIMarks'):
                lines.append(f"\nClass XII:")
                if app_details.get('iXIIMarks'):
                    lines.append(f"  Percentage: {app_details.get('iXIIMarks')}%")
                if xii_marks.get('sReceiptSubject'):
                    marks = xii_marks.get('iReceiptMarks', 'N/A')
                    out_of = xii_marks.get('iReceiptOutof', 'N/A')
                    lines.append(f"  Subject: {xii_marks.get('sReceiptSubject')} - {marks}/{out_of}")
            
            # UG Education
            ug_marks = user_profile.get("ug_marks", {})
            if ug_marks or app_details.get('sGDegreeName'):
                lines.append(f"\nUndergraduate Education:")
                if app_details.get('sGDegreeName'):
                    lines.append(f"  Degree: {app_details.get('sGDegreeName')}")
                if ug_marks.get('iGPAMarksAvg'):
                    lines.append(f"  GPA/Percentage: {ug_marks.get('iGPAMarksAvg')}")
                elif app_details.get('iGPAMarkAvg'):
                    lines.append(f"  GPA/Percentage: {app_details.get('iGPAMarkAvg')}")
            
            # PG Education
            pg_marks = user_profile.get("pg_marks", {})
            if pg_marks or app_details.get('sPGDegreeName'):
                lines.append(f"\nPostgraduate Education:")
                if app_details.get('sPGDegreeName'):
                    lines.append(f"  Degree: {app_details.get('sPGDegreeName')}")
                if pg_marks.get('iGPAMarksAvg'):
                    lines.append(f"  GPA: {pg_marks.get('iGPAMarksAvg')}")
                if app_details.get('iPGMarksAvg'):
                    lines.append(f"  Percentage: {app_details.get('iPGMarksAvg')}%")
            
            # M.Phil Marks
            mphil_marks = user_profile.get("mphil_marks", {})
            if mphil_marks:
                lines.append(f"\nM.Phil Education:")
                if mphil_marks.get('sDegreeName'):
                    lines.append(f"  Degree: {mphil_marks.get('sDegreeName')}")
                if mphil_marks.get('iGPAMarksAvg'):
                    lines.append(f"  GPA/Percentage: {mphil_marks.get('iGPAMarksAvg')}")
            
            # Applied Program
            applied_program = user_profile.get("applied_programs", {})
            if applied_program:
                lines.append(f"\nApplied Program:")
                if applied_program.get('sFullName'):
                    lines.append(f"  Program: {applied_program.get('sFullName')}")
                if applied_program.get('sShortName'):
                    lines.append(f"  Short Name: {applied_program.get('sShortName')}")
                if applied_program.get('sInstlName'):
                    lines.append(f"  Institute: {applied_program.get('sInstlName')}")
                if applied_program.get('sCampusName'):
                    lines.append(f"  Campus: {applied_program.get('sCampusName')}")
                if applied_program.get('sDuration'):
                    lines.append(f"  Duration: {applied_program.get('sDuration')} years")
                if applied_program.get('FirstDiscipline'):
                    lines.append(f"  Discipline: {applied_program.get('FirstDiscipline')}")
                if applied_program.get('sEligibility'):
                    # Remove HTML tags from eligibility
                    import re
                    eligibility = re.sub('<.*?>', '', applied_program.get('sEligibility', ''))
                    lines.append(f"  Eligibility: {eligibility.strip()}")
            
            # Interview Schedule
            interview = user_profile.get("interview_schedule", {})
            if interview:
                lines.append(f"\nInterview Schedule:")
                if interview.get('dInterviewDate'):
                    lines.append(f"  Date: {interview.get('dInterviewDate')}")
                if interview.get('tInterviewTime'):
                    lines.append(f"  Time: {interview.get('tInterviewTime')}")
                if interview.get('sVenue'):
                    lines.append(f"  Venue: {interview.get('sVenue')}")
            
        except Exception as e:
            logger.info(f"❌ Error formatting user profile: {str(e)}")
            import traceback
            traceback.print_exc()
            return "Error formatting user profile"
        
        return "\n".join(lines) if lines else "No profile information available"


    
    def delete_conversation(self, session_id: str) -> bool:
        """
        Delete a conversation and clean up associated resources
        
        Args:
            session_id: Session ID to delete
            
        Returns:
            True if deleted, False if not found
        """
        if not self.redis_conversation.conversation_exists(session_id):
            logger.info(f"⚠️ Session {session_id}  not found")
            return False
        
        conversation = self.redis_conversation.get_conversation(session_id)
        thread_id = conversation.get("thread_id") if conversation else None
        
        # Note: SQL service no longer uses thread-level cache (now file-based)
        
        # Clean up user profile cache
        if thread_id and thread_id in self.user_profile_cache:
            del self.user_profile_cache[thread_id]
            logger.info(f"🗑️ Cleared user profile cache for thread {thread_id[:8]}...")
        
        # Delete conversation from Redis
        self.redis_conversation.delete_conversation(session_id)
        
        return True


    def get_conversation_history(self, session_id: str) -> Optional[ConversationHistory]:
        """Get conversation history"""
        conversation = self.redis_conversation.get_conversation(session_id)
        
        if not conversation:
            return None
            
        return ConversationHistory(
            session_id=session_id,
            messages=conversation.get("messages", []),
            campus=conversation.get("campus", ""),
            created_at=conversation.get("created_at", ""),
            last_updated=datetime.now().isoformat()
        )
    
    def get_active_sessions(self) -> List[str]:
        """
        Get list of all active session IDs
        
        Returns:
            List of session IDs that have active conversations in Redis
        """
        return self.redis_conversation.get_active_sessions()

# === STUDENT SERVICE (unchanged) ===

class StudentService:
    """Handles student data"""
    
    def __init__(self):
        self.data_dir = settings.DATA_DIR
        self.json_file_path = os.path.join(self.data_dir, settings.STUDENT_DATA_FILE)
        self._ensure_data_dir()
    
    def _ensure_data_dir(self):
        os.makedirs(self.data_dir, exist_ok=True)
    
    def _format_phone(self, phone: str) -> str:
        if not phone:
            return phone
            
        phone_clean = phone.replace("+91", "").replace("-", "").replace(" ", "")
        if len(phone_clean) == 10 and phone_clean[0] in "6789":
            return f"+91{phone_clean}"
        return phone
    
    def save_student_data(self, student_data: Dict[str, Any]) -> StudentResponse:
        """Save student information"""
        try:
            existing_data = []
            if os.path.exists(self.json_file_path):
                try:
                    with open(self.json_file_path, 'r', encoding='utf-8') as f:
                        existing_data = json.load(f)
                    if not isinstance(existing_data, list):
                        existing_data = []
                except:
                    existing_data = []
            
            timestamp = datetime.now()
            student_record = {
                "name": student_data.get("name", "").strip().title(),
                "email": student_data.get("email", "").strip().lower(),
                "phone": self._format_phone(student_data.get("phone", "")),
                "city": student_data.get("city", "").strip().title() if student_data.get("city") else None,
                "course_interest": student_data.get("course_interest"),
                "academic_year": student_data.get("academic_year"),
                "preferred_campus": student_data.get("preferred_campus"),
                "message": student_data.get("message", "").strip() if student_data.get("message") else None,
                "inquiry_id": f"AMT_{timestamp.strftime('%Y%m%d_%H%M%S_%f')[:19]}",
                "submission_method": "api_form",
                "submission_timestamp": timestamp.isoformat(),
                "status": "new_inquiry",
                "data_version": "api_v1.0",
                "collected_via": "UniBot API"
            }
            
            existing_data.append(student_record)
            
            with open(self.json_file_path, 'w', encoding='utf-8') as f:
                json.dump(existing_data, f, indent=2, ensure_ascii=False)
            
            return StudentResponse(**student_record)
            
        except Exception as e:
            raise Exception(f"Error saving student data: {str(e)}")
    
    def get_all_students(self) -> List[StudentResponse]:
        """Get all student records"""
        if not os.path.exists(self.json_file_path):
            return []
            
        try:
            with open(self.json_file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return [StudentResponse(**record) for record in data]
        except:
            return []

# === SERVICE INSTANCES ===

_conversation_service = None
_student_service = None

def get_conversation_service():
    global _conversation_service
    if _conversation_service is None:
        _conversation_service = ConversationService()
    return _conversation_service

def get_student_service():
    global _student_service
    if _student_service is None:
        _student_service = StudentService()
    return _student_service

conversation_service = None
student_service = None


# === FORM SECTION (unchanged) ===

from pydantic import BaseModel, Field, EmailStr
from typing import Dict, Any, Tuple, Optional
from datetime import datetime, timezone
import os, json, tempfile
from filelock import FileLock

LEADS_JSON_PATH = os.getenv("LEADS_JSON_PATH", "data/leads.json")
LEADS_JSON_DIR = os.path.dirname(LEADS_JSON_PATH) or "."
LEADS_LOCK_PATH = LEADS_JSON_PATH + ".lock"
os.makedirs(LEADS_JSON_DIR, exist_ok=True)

class LeadIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=80, pattern=r"^[A-Za-zÀ-ž''. - ]+$")
    email: EmailStr
    phone: str = Field(..., min_length=10, max_length=16, pattern=r"^\+?\d{10,15}$")

class Lead(BaseModel):
    phone: str
    name: str
    email: EmailStr
    created_at: str
    updated_at: str
    visits: int = 1
    events: list[Dict[str, Any]] = Field(default_factory=list)

class LeadResponse(BaseModel):
    result: str
    lead: Lead

def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()

def normalize_phone(phone: str) -> str:
    return (phone or "").strip().replace(" ", "")

def _load_store() -> Dict[str, Any]:
    if not os.path.exists(LEADS_JSON_PATH):
        return {"leads": {}, "meta": {"version": 1}}
    try:
        with open(LEADS_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "leads" not in data:
            return {"leads": {}, "meta": {"version": 1}}
        return data
    except:
        return {"leads": {}, "meta": {"version": 1}}

def _atomic_write(data: Dict[str, Any]) -> None:
    tmp_fd, tmp_path = tempfile.mkstemp(prefix="leads-", suffix=".tmp", dir=LEADS_JSON_DIR)
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as tmp:
            json.dump(data, tmp, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp_path, LEADS_JSON_PATH)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except:
                pass

def upsert_lead(payload: LeadIn) -> Tuple[str, Lead]:
    lock = FileLock(LEADS_LOCK_PATH)
    with lock:
        store = _load_store()
        leads = store.setdefault("leads", {})

        phone_key = normalize_phone(payload.phone)
        now = _now_iso()

        if phone_key not in leads:
            lead_obj = {
                "phone": phone_key,
                "name": payload.name.strip(),
                "email": str(payload.email).strip(),
                "created_at": now,
                "updated_at": now,
                "visits": 1,
                "events": [{"ts": now, "type": "create"}],
            }
            leads[phone_key] = lead_obj
            _atomic_write(store)
            return "created", Lead(**lead_obj)

        existing = leads[phone_key]
        changed = False

        new_name = payload.name.strip()
        new_email = str(payload.email).strip()

        if existing.get("name") != new_name:
            existing["name"] = new_name
            changed = True
        if existing.get("email") != new_email:
            existing["email"] = new_email
            changed = True

        existing["visits"] = int(existing.get("visits", 0)) + 1
        existing.setdefault("events", []).append({"ts": now, "type": "update" if changed else "no_change"})
        if changed:
            existing["updated_at"] = now

        _atomic_write(store)
        return ("updated" if changed else "no_change"), Lead(**existing)

def get_lead_by_phone(phone: str) -> Optional[Lead]:
    lock = FileLock(LEADS_LOCK_PATH)
    with lock:
        store = _load_store()
        lead = store.get("leads", {}).get(normalize_phone(phone))
        return Lead(**lead) if lead else None

def leads_health() -> Dict[str, Any]:
    last_modified = None
    if os.path.exists(LEADS_JSON_PATH):
        last_modified = datetime.fromtimestamp(os.path.getmtime(LEADS_JSON_PATH), tz=timezone.utc).isoformat()
    return {"status": "ok", "file": LEADS_JSON_PATH, "last_modified": last_modified}


if __name__ == "__main__":
    pass
