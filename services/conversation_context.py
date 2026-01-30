"""
Conversation Context Service for Amity Chatbot
Manages conversation history context and query rewriting for follow-up questions.
Uses LLM to expand vague references (e.g., "it", "that", "this program") using recent context.
"""

import logging
import time
from typing import List, Dict, Any, Optional
from openai import AzureOpenAI
import os
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("amity_timing")


class ConversationContextService:
    """
    Service to manage conversation context and rewrite queries with context.
    
    Uses a single LLM call that:
    1. Analyzes if the query needs context enrichment
    2. Rewrites the query if needed, or returns original if complete
    """
    
    def __init__(
        self,
        azure_endpoint: str = None,
        azure_api_key: str = None,
        model_deployment: str = "gpt-5-mini",
        api_version: str = "2025-04-01-preview"
    ):
        """Initialize the conversation context service with Azure OpenAI."""
        self.azure_endpoint = azure_endpoint or os.getenv("AZURE_INTENT_ENDPOINT")
        self.azure_api_key = azure_api_key or os.getenv("AZURE_INTENT_API_KEY")
        self.model_deployment = model_deployment
        self.api_version = api_version
        
        # Initialize AzureOpenAI client
        try:
            self.client = AzureOpenAI(
                azure_endpoint=self.azure_endpoint,
                api_key=self.azure_api_key,
                api_version=self.api_version
            )
            logger.info(f"✅ Conversation Context Service initialized with {model_deployment} (AzureOpenAI)")
        except Exception as e:
            logger.error(f"❌ Failed to initialize Conversation Context Service: {e}")
            self.client = None
    
    def get_recent_context(
        self, 
        messages: List[Dict[str, Any]], 
        max_turns: int = 4
    ) -> List[Dict[str, Any]]:
        """
        Extract recent conversation context from message history.
        
        Args:
            messages: List of conversation messages with 'role' and 'content' keys
            max_turns: Maximum number of user-assistant exchanges to include (default: 4)
            
        Returns:
            List of recent messages (up to max_turns * 2 messages)
        """
        if not messages:
            logger.info(f"\n📋 [GET RECENT CONTEXT] No messages in history")
            return []
        
        # Get the last (max_turns * 2) messages to capture user-assistant pairs
        max_messages = max_turns * 2
        recent = messages[-max_messages:] if len(messages) > max_messages else messages
        
        # Filter to only include user and assistant messages
        filtered = [
            {"role": msg.get("role"), "content": msg.get("content")}
            for msg in recent
            if msg.get("role") in ["user", "assistant"] and msg.get("content")
        ]
        
        # GRANULAR LOG: Log the extracted context
        logger.info(f"\n📋 [GET RECENT CONTEXT]")
        logger.info(f"   └─ Total messages in history: {len(messages)}")
        logger.info(f"   └─ Max turns to include: {max_turns}")
        logger.info(f"   └─ Filtered context messages: {len(filtered)}")
        for i, msg in enumerate(filtered, 1):
            content_preview = msg['content'][:100] + "..." if len(msg['content']) > 100 else msg['content']
            logger.info(f"   └─ {i}. [{msg['role'].upper()}]: {content_preview}")
        
        return filtered
    
    def format_context_for_prompt(self, context: List[Dict[str, Any]]) -> str:
        """
        Format conversation context into a string for the LLM prompt.
        
        Args:
            context: List of messages with 'role' and 'content' keys
            
        Returns:
            Formatted string representation of the conversation
        """
        if not context:
            logger.info(f"\n📋 [FORMAT CONTEXT] No context to format")
            return ""
        
        formatted_lines = []
        for msg in context:
            role = "User" if msg["role"] == "user" else "Assistant"
            # Truncate long messages to save tokens
            content = msg["content"][:1500] + "..." if len(msg["content"]) > 1500 else msg["content"]
            formatted_lines.append(f"{role}: {content}")
        
        formatted_str = "\n".join(formatted_lines)
        
        # GRANULAR LOG: Log the full formatted context
        logger.info(f"\n{'='*80}")
        logger.info(f"📋 [FORMATTED CONTEXT FOR LLM]")
        logger.info(f"{'='*80}")
        logger.info(f"   └─ Total messages formatted: {len(formatted_lines)}")
        logger.info(f"   └─ Context length: {len(formatted_str)} characters")
        logger.info(f"\n{formatted_str}")
        logger.info(f"{'='*80}\n")
        
        return formatted_str
    
    def rewrite_query_with_context(
        self, 
        query: str, 
        context: List[Dict[str, Any]]
    ) -> tuple[str, bool]:
        """
        Rewrite query using conversation context if it contains vague references.
        
        Uses a single LLM call that:
        - Checks if the query has vague references (it, that, this, the program, etc.)
        - If yes: rewrites the query with explicit context
        - If no: returns the original query unchanged
        
        Args:
            query: The current user query
            context: Recent conversation context (from get_recent_context)
            
        Returns:
            Tuple of (rewritten_query, was_rewritten)
            - rewritten_query: The query with context or original if unchanged
            - was_rewritten: True if query was modified, False otherwise
        """
        # If no context or no client, return original query
        if not context or not self.client:
            logger.info(f"⏱️  [CONTEXT REWRITE SKIPPED] No context ({len(context) if context else 0} messages) or no client")
            return query, False
        
        total_start = time.time()
        logger.info(f"\n{'='*60}")
        logger.info(f"⏱️  [CONTEXT REWRITE START - AzureOpenAI] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        logger.info(f"{'='*60}")
        logger.info(f"📝 Original query: '{query}'")
        logger.info(f"📊 Context messages: {len(context)}")
        
        # Format context for prompt
        format_start = time.time()
        context_str = self.format_context_for_prompt(context)
        format_duration = time.time() - format_start
        logger.info(f"⏱️  [CONTEXT FORMAT] Duration: {format_duration:.3f}s | Context length: {len(context_str)} chars")

        try:
            # Build prompt
            prompt_start = time.time()
            prompt = f"""You are a query rewriter for a university admissions chatbot. Your task is to make follow-up questions self-contained by resolving vague references.

RECENT CONVERSATION:
{context_str}

USER'S NEW QUESTION: "{query}"

INSTRUCTIONS:
1. **PROGRAM REFERENCES**: If the question contains references like "these programs", "those courses", "the programs mentioned", "the above programs", "them", "these", "those" referring to specific programs/courses mentioned in the assistant's response - rewrite the question to EXPLICITLY LIST the specific program names.

2. **PRONOUN RESOLUTION**: If the question contains "it", "that", "this", "the program", "the course", "same" referring to a specific program - replace with the actual program name from context.

3. **SELECTION with DISAMBIGUATION (CRITICAL for overlapping names)**: 
   This applies when the assistant previously asked the user to choose between programs AND the user is now making a selection. The selection can be:
   - Ordinal: "the first one", "the second one", "option 1", "option 2", etc.
   - Direct name: The user types the exact program name or a close variant (e.g., "Ph.D. (Marine Science)", "PHD Marine Science")
   
   **CRITICAL DISAMBIGUATION RULE**: If the selected program name is a PREFIX/SUBSTRING of another option that was presented:
   - Example: "Ph.D. (Marine Science)" is a prefix of "Ph.D. (Marine Science) - PT"
   - You MUST add a disambiguation note: "(this is the exact program selected, not the PT/part-time variant)"
   - This tells downstream systems that the user specifically chose the BASE program
   
   **How to detect**: Look at the assistant's previous message. If it asked "X or X - PT?" or presented similar overlapping options, and the user's response matches one of those options (or is close to it), add the disambiguation.

4. If the question is already complete and self-contained (has all necessary context), return it EXACTLY as-is.

5. **CRITICAL**: When the assistant's previous response lists specific programs (like "M.Tech (Automobile Engineering)", "M.Tech (Electric Vehicle Technology)"), and the user asks about "these programs" or "the fees" - you MUST include those exact program names in the rewritten query.

6. **SHORT SELECTION RESPONSES (CRITICAL)**: When the assistant asked "Which [program type] would you like?" and the user responds with JUST a specialization name or variant (like "General", "HR", "Finance", "Marketing", "CSE", "Data Science"):
   - This is a SELECTION response, not a standalone question
   - Combine the base program from the user's ORIGINAL question with the specialization they selected
   - Examples:
     - User asked "MBA fees", assistant asked "which MBA?", user says "General" → "MBA General fees"
     - User asked "MBA fees", assistant asked "which MBA?", user says "HR" → "MBA HR fees"
     - User asked "B.Tech eligibility", assistant asked "which B.Tech?", user says "CSE" → "B.Tech CSE eligibility"
   - Look at the user's PREVIOUS question to understand what info they originally wanted (fees, eligibility, etc.)

7. **FULL PROGRAM NAME SELECTION FROM LIST (CRITICAL FOR LOOP PREVENTION)**:
   This applies when ALL of these conditions are true:
   a) The assistant's PREVIOUS message listed multiple specific programs (e.g., "BBA, BBA (Honours/Honours with Research), BBA (AI), BBA (Business Development)...")
   b) The assistant asked the user to choose/pick/specify which one they want
   c) The user's CURRENT message is an EXACT or CLOSE MATCH to ONE of those listed programs (e.g., "BBA (Honours/Honours with Research)")
   
   When this pattern is detected, the user is SELECTING a specific program. You MUST:
   - Identify what info type the user originally wanted (look for "fees", "eligibility", "details", "options" in the conversation)
   - IF the original question mentioned "fees" or "cost": rewrite as "[exact program name] fees"
   - IF the original question mentioned "eligibility" or "criteria": rewrite as "[exact program name] eligibility"
   - IF the original question was general ("options", "details", "tell me about"): rewrite as "Tell me about [exact program name]"
   - Add "(user selected this specific program from the provided list)" at the end
   
   This is CRITICAL to prevent the system from asking the user the same clarifying question again.
   
   Examples:
   - User asked "Give me BBA options", assistant listed BBA programs, user says "BBA (Honours/Honours with Research)" → "Tell me about BBA (Honours/Honours with Research) (user selected this specific program from the provided list)"
   - User asked "BBA fees", assistant listed BBA programs, user says "BBA (Honours/Honours with Research)" → "BBA (Honours/Honours with Research) fees (user selected this specific program from the provided list)"
   - User asked "MBA eligibility", assistant listed MBA programs, user says "MBA (Marketing & Sales)" → "MBA (Marketing & Sales) eligibility (user selected this specific program from the provided list)"

8. **NEW TOPIC DETECTION (CRITICAL - DO NOT OVER-LINK)**:
   If the user's NEW question mentions a completely different academic field, subject, or program type that has NO logical connection to the programs discussed in the conversation, treat it as a STANDALONE question and return it UNCHANGED.
   
   **How to detect**: The user mentions a subject/field (like "chemistry", "physics", "law", "medicine", "psychology", "computer science", etc.) that is NOT a specialization or variant of the programs previously discussed.
   
   **Examples of when NOT to rewrite**:
   - Previous conversation was about BBA programs, user asks "What are options for chemistry?" → Return UNCHANGED as "What are options for chemistry?" (chemistry is a completely different field, not a BBA specialization)
   - Previous conversation was about MBA, user asks "Tell me about B.Tech CSE" → Return UNCHANGED (B.Tech CSE is unrelated to MBA)
   - Previous conversation was about law programs, user asks "What are the engineering programs?" → Return UNCHANGED
   
   **When TO still rewrite**: If the user says "What about the fees?" or "Tell me about it" and there's a clear program reference in context - that's a follow-up. But a question about a completely different academic discipline is a NEW topic.

EXAMPLES:
- Assistant asks "Ph.D. (Marine Science) or Ph.D. (Marine Science) - PT?", user says "The first one" → "Tell me about Ph.D. (Marine Science) (this is the exact program selected, not the PT variant)"
- Assistant asks "Ph.D. (Marine Science) or Ph.D. (Marine Science) - PT?", user says "Ph.D. (Marine Science)" → "Tell me about Ph.D. (Marine Science) (this is the exact program selected, not the PT variant)"
- Assistant asks "Ph.D. (Marine Science) or Ph.D. (Marine Science) - PT?", user says "PHD Marine Science" → "Tell me about Ph.D. (Marine Science) (this is the exact program selected, not the PT variant)"
- Assistant asks "MBA or MBA (HR)?", user says "the second one" → "MBA (HR)"
- Assistant asks "MBA or MBA (HR)?", user says "MBA" → "Tell me about MBA (this is the base MBA program, not MBA HR)"
- User asked "MBA fees", assistant lists MBA programs and asks "which one?", user says "General" → "MBA General fees"
- User asked "MBA fees", assistant lists MBA programs and asks "which one?", user says "HR" → "MBA HR fees"
- User asked "B.Tech eligibility", assistant asks "which B.Tech?", user says "CSE" → "B.Tech CSE eligibility"
- Assistant mentions "M.Tech (Automobile Engineering), M.Tech (Electric Vehicle Technology)", user asks "What is the fee for these programs?" → "What is the fee for M.Tech (Automobile Engineering) and M.Tech (Electric Vehicle Technology)?"
- Conversation mentions "B.Tech CSE fees", user asks "What's the eligibility for it?" → "What's the eligibility for B.Tech CSE?"
- User asks "What are the facilities on campus?" → "What are the facilities on campus?" (already complete)
- User asks "Tell me fees and eligibility for MBA CSE" → "Tell me fees for MBA CSE" (prioritize fees)
- Previous conversation was about BBA programs, user asks "What are options for chemistry?" → "What are options for chemistry?" (NEW TOPIC - chemistry is unrelated to BBA, return unchanged)
- Previous conversation was about MBA fees, user asks "Tell me about law programs" → "Tell me about law programs" (NEW TOPIC - law is unrelated to MBA)


Return ONLY the rewritten question (or original if unchanged). No explanations, no quotes, just the question."""
            prompt_duration = time.time() - prompt_start
            logger.info(f"⏱️  [PROMPT BUILD] Duration: {prompt_duration:.3f}s | Prompt length: {len(prompt)} chars")
            
            # GRANULAR LOG: Log the complete rewrite prompt sent to LLM
            logger.info(f"\n{'='*80}")
            logger.info(f"📋 [QUERY REWRITE PROMPT SENT TO LLM]")
            logger.info(f"{'='*80}")
            logger.info(f"{prompt}")
            logger.info(f"{'='*80}\n")
            
            # Call LLM API
            api_start = time.time()
            logger.info(f"⏱️  [CONTEXT LLM API START - AzureOpenAI] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            
            # Use AzureOpenAI
            response = self.client.responses.create(
                model=self.model_deployment,
                input=[
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_output_tokens=300,  # Increased to handle queries with multiple program names
                reasoning={"effort": "minimal"}
            )
            api_duration = time.time() - api_start
            logger.info(f"⏱️  [CONTEXT LLM API END - AzureOpenAI] Duration: {api_duration:.2f}s")
            output_text = response.output_text
            
            # Parse response
            parse_start = time.time()
            if output_text:
                rewritten = output_text.strip()
                
                was_rewritten = rewritten.lower() != query.lower()
                parse_duration = time.time() - parse_start
                
                total_duration = time.time() - total_start
                
                logger.info(f"⏱️  [RESPONSE PARSE] Duration: {parse_duration:.3f}s")
                
                if was_rewritten:
                    logger.info(f"🔄 Query REWRITTEN: '{query}' → '{rewritten}'")
                    
                    # GRANULAR LOG: Log the rewriting comparison
                    logger.info(f"\n{'='*80}")
                    logger.info(f"📋 [QUERY REWRITE RESULT - MODIFIED]")
                    logger.info(f"{'='*80}")
                    logger.info(f"   └─ ORIGINAL QUERY: '{query}'")
                    logger.info(f"   └─ REWRITTEN QUERY: '{rewritten}'")
                    logger.info(f"   └─ Was Rewritten: {was_rewritten}")
                    logger.info(f"{'='*80}\n")
                else:
                    logger.info(f"✅ Query UNCHANGED (already complete): '{query}'")
                    
                    # GRANULAR LOG: Log unchanged query
                    logger.info(f"\n📋 [QUERY REWRITE RESULT - UNCHANGED]")
                    logger.info(f"   └─ Query: '{query}'")
                    logger.info(f"   └─ Reason: Query already contains all necessary context")
                
                logger.info(f"{'='*60}")
                logger.info(f"⏱️  [CONTEXT REWRITE END] Total: {total_duration:.2f}s")
                logger.info(f"   └─ Context Format: {format_duration:.3f}s")
                logger.info(f"   └─ Prompt Build: {prompt_duration:.3f}s")
                logger.info(f"   └─ LLM API Call: {api_duration:.2f}s")
                logger.info(f"   └─ Response Parse: {parse_duration:.3f}s")
                logger.info(f"{'='*60}")
                
                return rewritten, was_rewritten
            
            total_duration = time.time() - total_start
            logger.info(f"⏱️  [CONTEXT REWRITE END] No response, using original. Total: {total_duration:.2f}s")
            return query, False
            
        except Exception as e:
            total_duration = time.time() - total_start
            logger.error(f"❌ Query rewrite error: {e}")
            logger.info(f"⏱️  [CONTEXT REWRITE ERROR] Total Duration: {total_duration:.2f}s")
            return query, False


# Global instance (will be initialized in services.py)
conversation_context_service = None
