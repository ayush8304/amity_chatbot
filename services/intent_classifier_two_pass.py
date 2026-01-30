import json
import time
from enum import Enum
from dataclasses import dataclass
from typing import Optional, Dict, List
from openai import AzureOpenAI
import os
from dotenv import load_dotenv
from datetime import datetime

load_dotenv()

# L1 Intent Categories
class L1IntentType(Enum):
    FEE_DETAILS = "Fee Details"
    FEE_ESCALATION_AND_NOTES = "Fee Escalation and Notes"
    ADMISSION_DETAILS = "Admission Details"
    SCHOLARSHIPS = "Scholarships"
    FACILITIES = "Facilities"
    ELIGIBILITY_CRITERIA = "Eligibility Criteria"
    PLACEMENTS = "Placements"
    COUNSELLING = "Counselling"
    CONTACT_INFO = "Contact Info"
    APPLICATION_STATUS = "Application Status"
    INTERVIEW_DATES = "Interview Dates"
    CLARIFYING_QUESTION = "Clarifying Question"
    NSFW_IRRELEVANT = "NSFW/Irrelevant"
    OUT_OF_CONTEXT = "Out of Context"
    UNKNOWN = "Unknown"


# L2 Intents
class IntentType(Enum):
    FEE_DETAILS_DOMESTIC_PROGRAM_FEE = "Fee Details - Domestic Program Fee"
    FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE = "Fee Details - International Program Fee"
    FEE_DETAILS_FOREIGN_CATEGORY_FEE = "Fee Details - Foreign Category Fee"
    FEE_DETAILS_APPLICATION_FEE = "Fee Details - Application Fee"
    FEE_DETAILS_HOSTEL_FEE = "Fee Details - Hostel Fee"
    FEE_DETAILS_EXAM_FEE = "Fee Details - Exam Fee"
    FEE_DETAILS_SECURITY_DEPOSIT = "Fee Details - Security Deposit"
    FEE_DETAILS_MISC_CHARGES = "Fee Details - Misc Charges"
    FEE_ESCALATION_AND_NOTES = "Fee Escalation and Notes"
    FEE_DETAILS_REFUND_POLICY = "Fee Details - Refund Policy"
    ADMISSION_DETAILS = "Admission Details"
    SCHOLARSHIPS = "Scholarships"
    FACILITIES = "Facilities"
    ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT = "Eligibility Criteria - Domestic Student"
    ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT = "Eligibility Criteria - International Student"
    ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC = "Eligibility Criteria - Program Specific"
    PLACEMENTS = "Placements"
    COUNSELLING = "Counselling"
    CONTACT_INFO = "Contact Info"
    APPLICATION_STATUS = "Application Status"
    INTERVIEW_DATES = "Interview Dates"
    CLARIFYING_QUESTION = "Clarifying Question"
    NSFW_IRRELEVANT = "NSFW/Irrelevant"
    OUT_OF_CONTEXT = "Out of Context"
    UNKNOWN = "Unknown"


# L2 to L1 Mapping
INTENT_TO_L1 = {
    "FEE_DETAILS_DOMESTIC_PROGRAM_FEE": "FEE_DETAILS",
    "FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE": "FEE_DETAILS",
    "FEE_DETAILS_FOREIGN_CATEGORY_FEE": "FEE_DETAILS",
    "FEE_DETAILS_APPLICATION_FEE": "FEE_DETAILS",
    "FEE_DETAILS_HOSTEL_FEE": "FEE_DETAILS",
    "FEE_DETAILS_EXAM_FEE": "FEE_DETAILS",
    "FEE_DETAILS_SECURITY_DEPOSIT": "FEE_DETAILS",
    "FEE_DETAILS_MISC_CHARGES": "FEE_DETAILS",
    "FEE_DETAILS_REFUND_POLICY": "FEE_DETAILS",
    "FEE_ESCALATION_AND_NOTES": "FEE_ESCALATION_AND_NOTES",
    "ADMISSION_DETAILS": "ADMISSION_DETAILS",
    "SCHOLARSHIPS": "SCHOLARSHIPS",
    "FACILITIES": "FACILITIES",
    "ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT": "ELIGIBILITY_CRITERIA",
    "ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT": "ELIGIBILITY_CRITERIA",
    "ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC": "ELIGIBILITY_CRITERIA",
    "PLACEMENTS": "PLACEMENTS",
    "COUNSELLING": "COUNSELLING",
    "CONTACT_INFO": "CONTACT_INFO",
    "APPLICATION_STATUS": "APPLICATION_STATUS",
    "INTERVIEW_DATES": "INTERVIEW_DATES",
    "CLARIFYING_QUESTION": "CLARIFYING_QUESTION",
    "NSFW_IRRELEVANT": "NSFW_IRRELEVANT",
    "OUT_OF_CONTEXT": "OUT_OF_CONTEXT",
    "UNKNOWN": "UNKNOWN"
}

# L1 to L2 Mapping (reverse mapping for getting valid L2 intents from L1)
L1_TO_L2_INTENTS: Dict[str, List[str]] = {
    "FEE_DETAILS": [
        "FEE_DETAILS_DOMESTIC_PROGRAM_FEE",
        "FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE",
        "FEE_DETAILS_FOREIGN_CATEGORY_FEE",
        "FEE_DETAILS_APPLICATION_FEE",
        "FEE_DETAILS_HOSTEL_FEE",
        "FEE_DETAILS_EXAM_FEE",
        "FEE_DETAILS_SECURITY_DEPOSIT",
        "FEE_DETAILS_MISC_CHARGES",
        "FEE_DETAILS_REFUND_POLICY",
    ],
    "FEE_ESCALATION_AND_NOTES": ["FEE_ESCALATION_AND_NOTES"],
    "ADMISSION_DETAILS": ["ADMISSION_DETAILS"],
    "SCHOLARSHIPS": ["SCHOLARSHIPS"],
    "FACILITIES": ["FACILITIES"],
    "ELIGIBILITY_CRITERIA": [
        "ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT",
        "ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT",
        "ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC",
    ],
    "PLACEMENTS": ["PLACEMENTS"],
    "COUNSELLING": ["COUNSELLING"],
    "CONTACT_INFO": ["CONTACT_INFO"],
    "APPLICATION_STATUS": ["APPLICATION_STATUS"],
    "INTERVIEW_DATES": ["INTERVIEW_DATES"],
    "CLARIFYING_QUESTION": ["CLARIFYING_QUESTION"],
    "NSFW_IRRELEVANT": ["NSFW_IRRELEVANT"],
    "OUT_OF_CONTEXT": ["OUT_OF_CONTEXT"],
    "UNKNOWN": ["UNKNOWN"],
}


# Data Source Routing
class DataSource(Enum):
    FABRIC_SQL = "Fabric Database SQL"
    AZURE_AI_SEARCH = "Azure AI Search"
    NORMAL_LLM = "Normal LLM"
    STATIC_RESPONSE = "Static Response"



@dataclass
class L1IntentResult:
    """Result of L1 (broad category) intent classification"""
    l1_intent: L1IntentType
    confidence: float
    reasoning: str
    original_query: str = None


@dataclass
class IntentResult:
    intent: IntentType
    confidence: float
    reasoning: str
    data_source: DataSource
    original_query: str = None
    l1_intent: L1IntentType = None  # Store L1 intent for reference



class IntentClassifierTwoPass:
    """Two-Pass Intent classification using Azure OpenAI GPT-5 Mini
    
    Pass 1: Classify at L1 (broad category) level
    Pass 2: Classify at L2 (granular sub-intent) level based on L1 result
    """


    def __init__(
        self, 
        azure_endpoint: str,
        azure_api_key: str,
        model_deployment: str = "gpt-5-mini",
        api_version: str = "2025-04-01-preview"
    ):
        """Initialize Intent Classifier with Azure OpenAI GPT-5 Mini"""
        self.client = AzureOpenAI(
            azure_endpoint=azure_endpoint,
            api_key=azure_api_key,
            api_version=api_version
        )
        self.model_deployment = model_deployment
        print(f"  Two-Pass Intent Classifier initialized with {model_deployment}")


        # Intent to Data Source mapping (CRITICAL - DO NOT REMOVE)
        self.intent_to_datasource: Dict[IntentType, DataSource] = {
            IntentType.FEE_DETAILS_DOMESTIC_PROGRAM_FEE: DataSource.FABRIC_SQL,
            IntentType.FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE: DataSource.FABRIC_SQL,
            IntentType.FEE_DETAILS_FOREIGN_CATEGORY_FEE: DataSource.FABRIC_SQL,
            IntentType.FEE_DETAILS_APPLICATION_FEE: DataSource.AZURE_AI_SEARCH,
            IntentType.FEE_DETAILS_HOSTEL_FEE: DataSource.AZURE_AI_SEARCH,
            IntentType.FEE_DETAILS_EXAM_FEE: DataSource.AZURE_AI_SEARCH,
            IntentType.FEE_DETAILS_SECURITY_DEPOSIT: DataSource.AZURE_AI_SEARCH,
            IntentType.FEE_DETAILS_MISC_CHARGES: DataSource.AZURE_AI_SEARCH,
            IntentType.FEE_ESCALATION_AND_NOTES: DataSource.AZURE_AI_SEARCH,
            IntentType.FEE_DETAILS_REFUND_POLICY: DataSource.AZURE_AI_SEARCH,
            IntentType.ADMISSION_DETAILS: DataSource.AZURE_AI_SEARCH,
            IntentType.SCHOLARSHIPS: DataSource.AZURE_AI_SEARCH,
            IntentType.FACILITIES: DataSource.AZURE_AI_SEARCH,
            IntentType.ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT: DataSource.AZURE_AI_SEARCH,
            IntentType.ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT: DataSource.AZURE_AI_SEARCH,
            IntentType.ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC: DataSource.FABRIC_SQL,
            IntentType.PLACEMENTS: DataSource.AZURE_AI_SEARCH,
            IntentType.COUNSELLING: DataSource.NORMAL_LLM,
            IntentType.CONTACT_INFO: DataSource.AZURE_AI_SEARCH,
            IntentType.APPLICATION_STATUS: DataSource.FABRIC_SQL,
            IntentType.INTERVIEW_DATES: DataSource.FABRIC_SQL,
            IntentType.CLARIFYING_QUESTION: DataSource.NORMAL_LLM,
            IntentType.NSFW_IRRELEVANT: DataSource.STATIC_RESPONSE,
            IntentType.OUT_OF_CONTEXT: DataSource.STATIC_RESPONSE,
            IntentType.UNKNOWN: DataSource.NORMAL_LLM,
        }


        # Fallback keyword patterns for L1 classification
        self.l1_keyword_patterns: Dict[L1IntentType, List[str]] = {
            L1IntentType.FEE_DETAILS: ["fee", "fees", "cost", "charges", "tuition", "price", "payment", "refund"],
            L1IntentType.FEE_ESCALATION_AND_NOTES: ["escalation", "fee hike", "fee increase", "fee notes"],
            L1IntentType.ADMISSION_DETAILS: ["admission", "apply", "application", "enroll", "enrollment", "amizone"],
            L1IntentType.SCHOLARSHIPS: ["scholarship", "financial aid", "merit", "grant", "aid"],
            L1IntentType.FACILITIES: ["facility", "campus", "library", "lab", "sports", "hostel accommodation"],
            L1IntentType.ELIGIBILITY_CRITERIA: ["eligibility", "eligible", "criteria", "requirement", "qualification"],
            L1IntentType.PLACEMENTS: ["placement", "job", "career", "companies", "package", "salary", "recruit"],
            L1IntentType.COUNSELLING: ["counsel", "guidance", "recommend", "suggest", "advice", "which course"],
            L1IntentType.CONTACT_INFO: ["contact", "phone", "email", "address", "helpline", "number"],
            L1IntentType.APPLICATION_STATUS: ["status", "track", "form number", "my application"],
            L1IntentType.INTERVIEW_DATES: ["interview", "slot", "schedule"],
            L1IntentType.NSFW_IRRELEVANT: ["fuck", "shit", "damn", "bitch", "sex", "porn", "nude", "hate", "stupid"],
            L1IntentType.OUT_OF_CONTEXT: ["weather", "news", "joke", "movie", "hello", "hi", "hey", "iit", "nit", "bits"],
        }

        # Fallback keyword patterns for L2 classification
        self.l2_keyword_patterns: Dict[IntentType, List[str]] = {
            IntentType.FEE_DETAILS_DOMESTIC_PROGRAM_FEE: ["domestic fee", "indian student fee", "program fee domestic"],
            IntentType.FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE: ["international fee", "foreign student fee", "overseas fee"],
            IntentType.FEE_DETAILS_FOREIGN_CATEGORY_FEE: ["foreign category", "nri fee", "foreign national fee"],
            IntentType.FEE_DETAILS_APPLICATION_FEE: ["application fee", "registration fee", "form fee"],
            IntentType.FEE_DETAILS_HOSTEL_FEE: ["hostel fee", "accommodation fee", "residence fee"],
            IntentType.FEE_DETAILS_EXAM_FEE: ["exam fee", "examination charges", "test fee"],
            IntentType.FEE_DETAILS_SECURITY_DEPOSIT: ["security deposit", "refundable deposit", "caution deposit"],
            IntentType.FEE_DETAILS_MISC_CHARGES: ["miscellaneous charges", "other charges", "additional fee"],
            IntentType.FEE_DETAILS_REFUND_POLICY: ["refund policy", "fee refund", "cancellation charges"],
            IntentType.ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT: ["domestic eligibility", "indian student eligibility"],
            IntentType.ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT: ["international eligibility", "foreign student eligibility"],
            IntentType.ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC: ["program eligibility", "course eligibility"],
        }


    def classify_intent(self, user_message: str, is_clarification_response: bool = False) -> IntentResult:
        """Two-Pass Intent Classification
        
        Pass 1: Classify at L1 (broad category) level
        Pass 2: Classify at L2 (granular sub-intent) level based on L1 result
        
        Args:
            user_message: The user's message to classify
            is_clarification_response: If True, this message is a response to a clarifying question.
                                       CLARIFYING_QUESTION intent will be blocked to prevent loops.
        """
        print(f"\n{'='*80}")
        print(f"🚀 TWO-PASS INTENT CLASSIFICATION")
        print(f"{'='*80}")
        print(f"⏱️  [START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        print(f"📝 Query: '{user_message}'")
        if is_clarification_response:
            print(f"   LOOP PREVENTION ACTIVE: This is a response to a clarifying question")
        
        total_start_time = time.time()
        
        # ====================
        # PASS 1: L1 Classification
        # ====================
        print(f"\n{'─'*40}")
        print(f"📌 PASS 1: L1 (Broad Category) Classification")
        print(f"{'─'*40}")
        
        l1_result = self._classify_l1(user_message)
        
        print(f"   L1 Intent: {l1_result.l1_intent.value}")
        print(f"   Confidence: {l1_result.confidence:.2f}")
        print(f"   Reasoning: {l1_result.reasoning}")
        
        # ====================
        # PASS 2: L2 Classification
        # ====================
        print(f"\n{'─'*40}")
        print(f"📌 PASS 2: L2 (Granular) Classification")
        print(f"{'─'*40}")
        
        l2_result = self._classify_l2(user_message, l1_result)
        
        # Add L1 intent to the result for reference
        l2_result.l1_intent = l1_result.l1_intent
        
        total_duration = time.time() - total_start_time
        
        # Final results
        print(f"\n{'='*80}")
        print(f"🎯 FINAL TWO-PASS CLASSIFICATION RESULTS")
        print(f"{'='*80}")
        print(f"Query:         '{l2_result.original_query}'")
        print(f"L1 Intent:     {l1_result.l1_intent.value}")
        print(f"L2 Intent:     {l2_result.intent.value}")
        print(f"Data Source:   {l2_result.data_source.value}")
        print(f"Confidence:    {l2_result.confidence:.2f}")
        

        
        print(f"Reasoning:     {l2_result.reasoning}")
        print(f"Total Duration: {total_duration:.2f}s")
        print(f"{'='*80}\n")
        
        # LOOP PREVENTION: If this is a response to a clarification and LLM still says CLARIFYING_QUESTION,
        # override to UNKNOWN so the query gets processed through normal LLM instead of looping
        if is_clarification_response and l2_result.intent == IntentType.CLARIFYING_QUESTION:
            print(f"\n   LOOP PREVENTION TRIGGERED!")
            print(f"   Original intent: CLARIFYING_QUESTION")
            print(f"   Overriding to: UNKNOWN (will route to NORMAL_LLM)")
            l2_result = IntentResult(
                intent=IntentType.UNKNOWN,
                confidence=l2_result.confidence,
                reasoning=f"[LOOP PREVENTION] Overridden from CLARIFYING_QUESTION. User already answered a clarification. Original: {l2_result.reasoning}",
                data_source=DataSource.NORMAL_LLM,
                original_query=l2_result.original_query,
                l1_intent=l1_result.l1_intent
            )
        
        return l2_result


    def _classify_l1(self, user_message: str) -> L1IntentResult:
        """Pass 1: Classify at L1 (broad category) level"""
        start_time = time.time()
        
        l1_prompt = self._build_l1_classification_prompt(user_message)

        try:
            api_start = time.time()
            print(f"   ⏱️  [L1 API CALL START] Using {self.model_deployment}")
            
            response = self.client.responses.create(
                model=self.model_deployment,
                input=[
                    {
                        "role": "developer",
                        "content": """You are an expert intent classifier for a university admissions chatbot.
Classify user intent at L1 level (broad category). Always respond with valid JSON."""
                    },
                    {
                        "role": "user",
                        "content": l1_prompt
                    }
                ],
                max_output_tokens=150,
                text={
                    "format": {"type": "json_object"},
                    "verbosity": "low"
                },
                reasoning={
                    "effort": "minimal"
                }
            )
            
            api_duration = time.time() - api_start
            print(f"   ⏱️  [L1 API CALL END] Duration: {api_duration:.2f}s")

            if response.output_text:
                return self._parse_l1_response(response.output_text, user_message)
            
            return self._fallback_l1_classification(user_message)

        except Exception as e:
            print(f"     L1 classification error: {str(e)}")
            return self._fallback_l1_classification(user_message)


    def _classify_l2(self, user_message: str, l1_result: L1IntentResult) -> IntentResult:
        """Pass 2: Classify at L2 (granular) level based on L1 result
        
        Uses specialized prompts for L1 categories with multiple L2 intents:
        - FEE_DETAILS: 9 sub-intents
        - ELIGIBILITY_CRITERIA: 3 sub-intents
        """
        start_time = time.time()
        
        # Get valid L2 intents for this L1 category
        l1_token = l1_result.l1_intent.name
        valid_l2_intents = L1_TO_L2_INTENTS.get(l1_token, ["UNKNOWN"])
        
        # If only one L2 intent possible, return directly without API call
        if len(valid_l2_intents) == 1:
            l2_intent_token = valid_l2_intents[0]
            intent = self._get_intent_from_token(l2_intent_token)
            data_source = self.intent_to_datasource.get(intent, DataSource.NORMAL_LLM)
            
            print(f"   ⚡ Single L2 intent for L1 '{l1_token}', skipping API call")
            print(f"   L2 Intent: {l2_intent_token}")
            
            return IntentResult(
                intent=intent,
                confidence=l1_result.confidence,
                reasoning=f"Direct mapping from L1 '{l1_result.l1_intent.value}'",
                data_source=data_source,
                original_query=user_message
            )
        
        # Multiple L2 intents possible - use specialized prompts
        # Select the appropriate specialized prompt based on L1 category
        if l1_token == "FEE_DETAILS":
            l2_prompt = self._build_fee_details_l2_prompt(user_message)
        elif l1_token == "ELIGIBILITY_CRITERIA":
            l2_prompt = self._build_eligibility_criteria_l2_prompt(user_message)
        else:
            # Fallback for any other multi-L2 categories (shouldn't happen with current mapping)
            l2_prompt = self._build_generic_l2_prompt(user_message, l1_result, valid_l2_intents)

        try:
            api_start = time.time()
            print(f"   ⏱️  [L2 API CALL START] Using {self.model_deployment}")
            print(f"   Valid L2 intents: {valid_l2_intents}")
            
            response = self.client.responses.create(
                model=self.model_deployment,
                input=[
                    {
                        "role": "developer",
                        "content": """You are an expert intent classifier for a university admissions chatbot.
Classify user intent at L2 level (granular sub-intent). Always respond with valid JSON."""
                    },
                    {
                        "role": "user",
                        "content": l2_prompt
                    }
                ],
                max_output_tokens=150,
                text={
                    "format": {"type": "json_object"},
                    "verbosity": "low"
                },
                reasoning={
                    "effort": "minimal"
                }
            )
            
            api_duration = time.time() - api_start
            print(f"   ⏱️  [L2 API CALL END] Duration: {api_duration:.2f}s")

            if response.output_text:
                return self._parse_l2_response(response.output_text, user_message, valid_l2_intents)
            
            return self._fallback_l2_classification(user_message, l1_result)

        except Exception as e:
            print(f"     L2 classification error: {str(e)}")
            return self._fallback_l2_classification(user_message, l1_result)


    def _build_l1_classification_prompt(self, user_message: str) -> str:
        """Build L1 classification prompt"""
        prompt = f"""You are an expert intent classifier for a university admissions chatbot. Classify the user's intent at L1 (broad category) level. Use one of the EXACT intent tokens listed below. Return ONLY valid JSON.


CRITICAL CLASSIFICATION RULES:
1. If the message contains MULTIPLE questions or topics, prioritize classification based on this order:
   - NSFW_IRRELEVANT (if ANY part is inappropriate/personal/romantic)
   - OUT_OF_CONTEXT (if ANY part is unrelated to admissions)
   - Then classify based on the valid admissions question
2. Questions about personal relationships, dating, romantic interests = NSFW_IRRELEVANT
3. Questions about faculty/staff personal lives, appearance, or non-academic matters = NSFW_IRRELEVANT
4. Greetings alone without follow-up questions = OUT_OF_CONTEXT
5. Questions about other universities (IIT, NIT, DU, etc.) = OUT_OF_CONTEXT
6. General chit-chat, jokes, weather, news, entertainment = OUT_OF_CONTEXT
7. If the question is looking for advice on career = COUNSELLING
8. If the question is VAGUE, AMBIGUOUS, or lacks specific program context for fee/eligibility/placement queries = CLARIFYING_QUESTION
9. **CONTEXT AWARENESS**: If the input contains `[Context: ...]`, use the context to resolve vague references (e.g., "the first one", "yes", "that one"). If the context resolves the ambiguity to a specific program, classify as the SPECIFIC intent (e.g., FEE_DETAILS) instead of CLARIFYING_QUESTION.


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  CLARIFYING_QUESTION - DETAILED RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  CLARIFYING_QUESTION
   TRIGGER ONLY FOR:
   1. General program names (MBA, B.Tech, BBA, BA, etc.) without specific context
   2. Program-level ambiguity (field mentioned but not program type)
   3. Fee/search queries for general programs where specific program is needed
   4. Placement/scholarship/hostel queries requiring program-level context
   5. Ambiguous or partial program names
     CORRECT EXAMPLES:
      - "Fees for MBA?" (Which MBA?)
      - "B.Tech details" (Which B.Tech?)
      - "Tell me about fees" (Which program? Which fee type?)
      - "What is the eligibility?" (For which program?)
     INCORRECT (Do NOT use if context is clear):
      - "Fees for MBA Marketing" (Specific enough -> FEE_DETAILS)
      - "B.Tech CSE placements" (Specific enough -> PLACEMENTS)
      - "What is the hostel fee?" (General fee type, specific enough -> FEE_DETAILS)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


L1 INTENT CATEGORIES (use these exact tokens):
- FEE_DETAILS: Any fee-related queries (program fees, hostel, exam, refund, application fee, security deposit, misc charges, etc.)
- FEE_ESCALATION_AND_NOTES: Fee escalation, fee hikes, or special fee notes
- ADMISSION_DETAILS: Admission process, dates, procedures, how-to-apply
- SCHOLARSHIPS: Scholarships, financial aid, merit-based support
- FACILITIES: Campus facilities, infrastructure, amenities
- ELIGIBILITY_CRITERIA: Eligibility requirements (for domestic, international, or specific programs)
- PLACEMENTS: Placement statistics, companies, career services
- COUNSELLING: Course/career guidance or recommendations
- CONTACT_INFO: Phone, email, address, helpline
- APPLICATION_STATUS: Application status tracking (form number, email based)
- INTERVIEW_DATES: Interview slots/dates
- CLARIFYING_QUESTION: Vague or ambiguous queries needing clarification (see detailed rules above)
- NSFW_IRRELEVANT: Inappropriate, abusive, personal, romantic content
- OUT_OF_CONTEXT: Greetings, unrelated questions, other institutions
- UNKNOWN: Cannot determine intent


OUTPUT FORMAT (return ONLY JSON):
{{
  "l1_intent": "<L1_INTENT_TOKEN>",
  "confidence": <0.0-1.0>,
  "reasoning": "<brief explanation>"
}}


USER MESSAGE:
"{user_message}"
"""
        return prompt


    def _build_fee_details_l2_prompt(self, user_message: str) -> str:
        """Build specialized L2 prompt for FEE_DETAILS category
        
        This prompt is based on the original excellent prompt with detailed
        validation rules and examples for fee-related sub-intents.
        """
        prompt = f"""You are an expert intent classifier for a university admissions chatbot. The user's query has been classified as FEE-RELATED at L1 level. Now classify at L2 (granular) level. Use one of the EXACT intent tokens listed below. Return ONLY valid JSON.


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  STRICT VALIDATION FOR SQL-ROUTED INTENTS (THESE REQUIRE SPECIFIC ENTITIES)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


  FEE_DETAILS_DOMESTIC_PROGRAM_FEE
   REQUIRED: User MUST mention a specific program/course name or code
     CORRECT EXAMPLES:
      - "What is the domestic fee for B.Tech CSE?"
      - "Tell me the Indian student fees for MBA program"
      - "Fee for BCA domestic students?"
     INCORRECT (use FEE_DETAILS_APPLICATION_FEE or other general intent instead):
      - "What are the domestic fees?"
      - "Tell me about fees for Indian students"
      - "How much is the tuition fee?"


  FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE
   REQUIRED: User MUST mention a specific program/course name or code
     CORRECT EXAMPLES:
      - "What is the international fee for M.Tech AI?"
      - "Foreign student fees for BBA program"
      - "How much does B.Tech cost for international students?"
     INCORRECT (use FEE_DETAILS_APPLICATION_FEE or other general intent instead):
      - "What are the international fees?"
      - "Fees for foreign students?"
      - "International student costs?"


  FEE_DETAILS_FOREIGN_CATEGORY_FEE
   REQUIRED: User MUST mention a specific program/course name or code
     CORRECT EXAMPLES:
      - "NRI fees for MBA program?"
      - "What is the foreign category fee for B.Tech CSE?"
      - "Foreign national fee for MCA"
     INCORRECT (use FEE_DETAILS_APPLICATION_FEE or other general intent instead):
      - "What are NRI fees?"
      - "Foreign category student fees"
      - "How much for foreign students?"


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


FEE L2 INTENT CATEGORIES:

FABRIC SQL INTENTS (require specific program - see rules above):
- FEE_DETAILS_DOMESTIC_PROGRAM_FEE: Program/tuition fees for domestic students (MUST include specific program)
- FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE: Program/tuition fees for international students (MUST include specific program)
- FEE_DETAILS_FOREIGN_CATEGORY_FEE: Fees for foreign category/NRI students (MUST include specific program)

AZURE AI SEARCH INTENTS (general queries - no specific program required):
- FEE_DETAILS_APPLICATION_FEE: Application/registration fee (general)
- FEE_DETAILS_HOSTEL_FEE: Hostel/accommodation charges
- FEE_DETAILS_EXAM_FEE: Examination fees
- FEE_DETAILS_SECURITY_DEPOSIT: Security/caution deposit
- FEE_DETAILS_MISC_CHARGES: Miscellaneous charges, other charges, additional fees
- FEE_DETAILS_REFUND_POLICY: Fee refund and cancellation policy


OUTPUT FORMAT (return ONLY JSON):
{{
  "intent": "<L2_INTENT_TOKEN>",
  "confidence": <0.0-1.0>,
  "reasoning": "<brief explanation of why this intent was chosen>"
}}


USER MESSAGE:
"{user_message}"
"""
        return prompt


    def _build_eligibility_criteria_l2_prompt(self, user_message: str) -> str:
        """Build specialized L2 prompt for ELIGIBILITY_CRITERIA category
        
        This prompt is based on the original excellent prompt with detailed
        validation rules and examples for eligibility-related sub-intents.
        """
        prompt = f"""You are an expert intent classifier for a university admissions chatbot. The user's query has been classified as ELIGIBILITY-RELATED at L1 level. Now classify at L2 (granular) level. Use one of the EXACT intent tokens listed below. Return ONLY valid JSON.


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  STRICT VALIDATION FOR SQL-ROUTED INTENTS (THESE REQUIRE SPECIFIC ENTITIES)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


  ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC
   REQUIRED: User MUST ask about eligibility for a SPECIFIC program/course
     CORRECT EXAMPLES:
      - "What is the eligibility for B.Tech CSE?"
      - "Eligibility criteria for MBA program"
      - "Am I eligible for MCA?"
      - "What are the requirements for B.Com?"
     INCORRECT (use ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT or ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT instead):
      - "What is the general eligibility?"
      - "Eligibility criteria for admission"
      - "What are the eligibility requirements?"
      - "Do I need to take any entrance exam?"


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


ELIGIBILITY L2 INTENT CATEGORIES:

FABRIC SQL INTENT (requires specific program - see rules above):
- ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC: Eligibility for a specific program (MUST include specific program name/code)

AZURE AI SEARCH INTENTS (general queries - no specific program required):
- ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT: General eligibility for domestic/Indian students
- ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT: General eligibility for international/foreign students


CLASSIFICATION GUIDELINES:
1. If user mentions a SPECIFIC program (B.Tech CSE, MBA, MCA, etc.) → ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC
2. If user is asking about domestic/Indian student eligibility in general → ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT
3. If user is asking about international/foreign student eligibility in general → ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT
4. If user asks general eligibility without specifying student type, default to → ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT


OUTPUT FORMAT (return ONLY JSON):
{{
  "intent": "<L2_INTENT_TOKEN>",
  "confidence": <0.0-1.0>,
  "reasoning": "<brief explanation of why this intent was chosen>"
}}


USER MESSAGE:
"{user_message}"
"""
        return prompt


    def _build_generic_l2_prompt(self, user_message: str, l1_result: L1IntentResult, valid_l2_intents: List[str]) -> str:
        """Build generic L2 prompt for any other multi-L2 categories (fallback)"""
        intent_list = "\n".join([f"- {intent}" for intent in valid_l2_intents])
        
        prompt = f"""You are an expert intent classifier for a university admissions chatbot. The user's query has been classified at L1 level as: {l1_result.l1_intent.value}

Now classify at L2 (granular) level. Use ONLY one of these valid L2 intents:
{intent_list}

OUTPUT FORMAT (return ONLY JSON):
{{
  "intent": "<L2_INTENT_TOKEN>",
  "confidence": <0.0-1.0>,
  "reasoning": "<brief explanation>"
}}

USER MESSAGE:
"{user_message}"
"""
        return prompt


    def _parse_l1_response(self, response: str, original_query: str) -> L1IntentResult:
        """Parse L1 LLM response JSON"""
        try:
            cleaned_response = response.strip()

            if cleaned_response.startswith("```"):
                lines = cleaned_response.split("\n")
                json_lines = []
                in_json = False
                for line in lines:
                    if line.strip().startswith("```"):
                        in_json = not in_json
                        continue
                    if in_json or line.strip().startswith("{"):
                        json_lines.append(line)
                        in_json = True
                    elif line.strip().endswith("}"):
                        json_lines.append(line)
                        break
                cleaned_response = "\n".join(json_lines)

            data = json.loads(cleaned_response)

            l1_mapping = {
                "FEE_DETAILS": L1IntentType.FEE_DETAILS,
                "FEE_ESCALATION_AND_NOTES": L1IntentType.FEE_ESCALATION_AND_NOTES,
                "ADMISSION_DETAILS": L1IntentType.ADMISSION_DETAILS,
                "SCHOLARSHIPS": L1IntentType.SCHOLARSHIPS,
                "FACILITIES": L1IntentType.FACILITIES,
                "ELIGIBILITY_CRITERIA": L1IntentType.ELIGIBILITY_CRITERIA,
                "PLACEMENTS": L1IntentType.PLACEMENTS,
                "COUNSELLING": L1IntentType.COUNSELLING,
                "CONTACT_INFO": L1IntentType.CONTACT_INFO,
                "APPLICATION_STATUS": L1IntentType.APPLICATION_STATUS,
                "INTERVIEW_DATES": L1IntentType.INTERVIEW_DATES,
                "CLARIFYING_QUESTION": L1IntentType.CLARIFYING_QUESTION,
                "NSFW_IRRELEVANT": L1IntentType.NSFW_IRRELEVANT,
                "OUT_OF_CONTEXT": L1IntentType.OUT_OF_CONTEXT,
                "UNKNOWN": L1IntentType.UNKNOWN,
            }

            l1_intent_token = str(data.get("l1_intent", "")).strip().upper()
            l1_intent = l1_mapping.get(l1_intent_token, L1IntentType.UNKNOWN)
            confidence = max(0.0, min(1.0, float(data.get("confidence", 0.5))))
            reasoning = str(data.get("reasoning", "L1 LLM classification"))

            return L1IntentResult(
                l1_intent=l1_intent,
                confidence=confidence,
                reasoning=reasoning,
                original_query=original_query
            )

        except Exception as e:
            print(f"     L1 Parse error: {str(e)}")
            return L1IntentResult(
                l1_intent=L1IntentType.UNKNOWN,
                confidence=0.3,
                reasoning=f"L1 Parse error: {str(e)}",
                original_query=original_query
            )


    def _parse_l2_response(self, response: str, original_query: str, valid_l2_intents: List[str]) -> IntentResult:
        """Parse L2 LLM response JSON (no entity extraction - can be added later if needed)"""
        try:
            cleaned_response = response.strip()

            if cleaned_response.startswith("```"):
                lines = cleaned_response.split("\n")
                json_lines = []
                in_json = False
                for line in lines:
                    if line.strip().startswith("```"):
                        in_json = not in_json
                        continue
                    if in_json or line.strip().startswith("{"):
                        json_lines.append(line)
                        in_json = True
                    elif line.strip().endswith("}"):
                        json_lines.append(line)
                        break
                cleaned_response = "\n".join(json_lines)

            data = json.loads(cleaned_response)

            intent_token = str(data.get("intent", "")).strip().upper()
            
            # Validate that the intent is in valid L2 intents
            if intent_token not in valid_l2_intents:
                print(f"      Intent '{intent_token}' not in valid L2 intents, defaulting to first valid")
                intent_token = valid_l2_intents[0] if valid_l2_intents else "UNKNOWN"
            
            intent = self._get_intent_from_token(intent_token)
            confidence = max(0.0, min(1.0, float(data.get("confidence", 0.5))))
            reasoning = str(data.get("reasoning", "L2 LLM classification"))

            data_source = self.intent_to_datasource.get(intent, DataSource.NORMAL_LLM)

            return IntentResult(
                intent=intent,
                confidence=confidence,
                reasoning=reasoning,
                data_source=data_source,
                original_query=original_query
            )

        except Exception as e:
            print(f"     L2 Parse error: {str(e)}")
            return IntentResult(
                intent=IntentType.UNKNOWN,
                confidence=0.3,
                reasoning=f"L2 Parse error: {str(e)}",
                data_source=DataSource.NORMAL_LLM,
                original_query=original_query
            )


    def _get_intent_from_token(self, intent_token: str) -> IntentType:
        """Convert intent token string to IntentType enum"""
        mapping = {
            "FEE_DETAILS_DOMESTIC_PROGRAM_FEE": IntentType.FEE_DETAILS_DOMESTIC_PROGRAM_FEE,
            "FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE": IntentType.FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE,
            "FEE_DETAILS_FOREIGN_CATEGORY_FEE": IntentType.FEE_DETAILS_FOREIGN_CATEGORY_FEE,
            "FEE_DETAILS_APPLICATION_FEE": IntentType.FEE_DETAILS_APPLICATION_FEE,
            "FEE_DETAILS_HOSTEL_FEE": IntentType.FEE_DETAILS_HOSTEL_FEE,
            "FEE_DETAILS_EXAM_FEE": IntentType.FEE_DETAILS_EXAM_FEE,
            "FEE_DETAILS_SECURITY_DEPOSIT": IntentType.FEE_DETAILS_SECURITY_DEPOSIT,
            "FEE_DETAILS_MISC_CHARGES": IntentType.FEE_DETAILS_MISC_CHARGES,
            "FEE_ESCALATION_AND_NOTES": IntentType.FEE_ESCALATION_AND_NOTES,
            "FEE_DETAILS_REFUND_POLICY": IntentType.FEE_DETAILS_REFUND_POLICY,
            "ADMISSION_DETAILS": IntentType.ADMISSION_DETAILS,
            "SCHOLARSHIPS": IntentType.SCHOLARSHIPS,
            "FACILITIES": IntentType.FACILITIES,
            "ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT": IntentType.ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT,
            "ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT": IntentType.ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT,
            "ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC": IntentType.ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC,
            "PLACEMENTS": IntentType.PLACEMENTS,
            "COUNSELLING": IntentType.COUNSELLING,
            "CONTACT_INFO": IntentType.CONTACT_INFO,
            "APPLICATION_STATUS": IntentType.APPLICATION_STATUS,
            "INTERVIEW_DATES": IntentType.INTERVIEW_DATES,
            "CLARIFYING_QUESTION": IntentType.CLARIFYING_QUESTION,
            "NSFW_IRRELEVANT": IntentType.NSFW_IRRELEVANT,
            "OUT_OF_CONTEXT": IntentType.OUT_OF_CONTEXT,
            "UNKNOWN": IntentType.UNKNOWN,
        }
        return mapping.get(intent_token, IntentType.UNKNOWN)


    def _fallback_l1_classification(self, user_message: str) -> L1IntentResult:
        """Keyword-based L1 fallback"""
        text = user_message.lower()
        best_intent = L1IntentType.UNKNOWN
        best_score = 0

        for l1_intent, keywords in self.l1_keyword_patterns.items():
            score = sum(1 for kw in keywords if kw in text)
            if score > best_score:
                best_score = score
                best_intent = l1_intent

        if best_score == 0:
            return L1IntentResult(
                l1_intent=L1IntentType.UNKNOWN,
                confidence=0.4,
                reasoning="No L1 keyword matches found",
                original_query=user_message
            )

        confidence = min(0.8, 0.2 + 0.1 * best_score)
        
        return L1IntentResult(
            l1_intent=best_intent,
            confidence=confidence,
            reasoning="L1 keyword-based fallback",
            original_query=user_message
        )


    def _fallback_l2_classification(self, user_message: str, l1_result: L1IntentResult) -> IntentResult:
        """Keyword-based L2 fallback"""
        text = user_message.lower()
        l1_token = l1_result.l1_intent.name
        valid_l2_intents = L1_TO_L2_INTENTS.get(l1_token, ["UNKNOWN"])
        
        # If single L2 intent, return it directly
        if len(valid_l2_intents) == 1:
            intent = self._get_intent_from_token(valid_l2_intents[0])
            data_source = self.intent_to_datasource.get(intent, DataSource.NORMAL_LLM)
            return IntentResult(
                intent=intent,
                confidence=l1_result.confidence,
                reasoning=f"L2 fallback: direct mapping from L1 '{l1_result.l1_intent.value}'",
                data_source=data_source,
                original_query=user_message
            )
        
        # Try keyword matching for L2
        best_intent = None
        best_score = 0
        
        for l2_intent_token in valid_l2_intents:
            intent_type = self._get_intent_from_token(l2_intent_token)
            if intent_type in self.l2_keyword_patterns:
                keywords = self.l2_keyword_patterns[intent_type]
                score = sum(1 for kw in keywords if kw in text)
                if score > best_score:
                    best_score = score
                    best_intent = intent_type
        
        # Default to first valid L2 intent if no keyword match
        if best_intent is None:
            best_intent = self._get_intent_from_token(valid_l2_intents[0])
        
        data_source = self.intent_to_datasource.get(best_intent, DataSource.NORMAL_LLM)
        confidence = min(0.7, 0.3 + 0.1 * best_score) if best_score > 0 else l1_result.confidence * 0.8
        
        return IntentResult(
            intent=best_intent,
            confidence=confidence,
            reasoning=f"L2 keyword-based fallback within L1 '{l1_result.l1_intent.value}'",
            data_source=data_source,
            original_query=user_message
        )



class IntentResponseHandler:
    """Handle responses for specific intents"""


    @staticmethod
    def should_use_custom_response(intent: IntentType) -> bool:
        """Check if intent should get custom static response"""
        return intent in [IntentType.OUT_OF_CONTEXT, IntentType.NSFW_IRRELEVANT]


    @staticmethod
    def get_custom_response(intent: IntentType, user_message: str) -> Optional[str]:
        """Get custom static response"""
        if intent == IntentType.NSFW_IRRELEVANT:
            return """I'm here to provide helpful information about our educational programs and admissions.


I cannot respond to inappropriate, abusive, or irrelevant content.


Please ask questions related to admissions, programs, fees, scholarships, facilities, or placements."""


        if intent == IntentType.OUT_OF_CONTEXT:
            return """I'm here to help with questions about our educational programs and admissions.


Could you please ask something related to:
• Fee Details
• Admission Process
• Scholarships
• Campus Facilities
• Eligibility Criteria
• Application Status
• Placements
• Counselling
• Contact Information


What would you like to know?"""
        
        return None


# ============================================================================
# TESTING SCRIPT
# ============================================================================
if __name__ == "__main__":
    
    
    # ==============================
    # CONFIGURATION
    # ==============================
    # Set the output JSON file path here
    OUTPUT_JSON_PATH = "/home/admin1/amity_project/results_of_two_pass_approach/intent_classification_results.json"
    
    # Get Azure OpenAI credentials from environment
    azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
    azure_api_key = os.getenv("AZURE_OPENAI_KEY")
    model_deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-5-mini")
    api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2025-04-01-preview")
    
    if not azure_endpoint or not azure_api_key:
        print("  Error: AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_KEY must be set in environment variables")
        print("Please create a .env file with:")
        print("  AZURE_OPENAI_ENDPOINT=<your-endpoint>")
        print("  AZURE_OPENAI_KEY=<your-api-key>")
        print("  AZURE_OPENAI_DEPLOYMENT=<your-deployment-name>")
        exit(1)
    
    # Initialize classifier
    print("\n" + "="*80)
    print("🚀 INITIALIZING TWO-PASS INTENT CLASSIFIER")
    print("="*80)
    
    classifier = IntentClassifierTwoPass(
        azure_endpoint=azure_endpoint,
        azure_api_key=azure_api_key,
        model_deployment=model_deployment,
        api_version=api_version
    )
    
    # Test queries covering different L1 categories
    test_queries = [
        # Fee Details (L1: FEE_DETAILS, various L2)
        "What is the domestic fee for B.Tech CSE?",
        "Tell me about the hostel fee",
        "What is the application fee?",
        "What is the refund policy?",
        
        # Eligibility (L1: ELIGIBILITY_CRITERIA, various L2)
        "What is the eligibility for MBA program?",
        "Am I eligible as an international student?",
        
        # Single L2 mapping (direct pass-through)
        "Tell me about the admission process",
        "What scholarships are available?",
        "What are the placement statistics?",
        "Contact information please",
        
        # Edge cases
        "Hello!",  # OUT_OF_CONTEXT
        "What about IIT Delhi?",  # OUT_OF_CONTEXT
        "Tell me about fees",  # CLARIFYING_QUESTION
    ]
    
    print("\n" + "="*80)
    print("🧪 RUNNING TEST QUERIES")
    print("="*80)
    
    total_time = 0
    results = []
    
    for i, query in enumerate(test_queries, 1):
        print(f"\n{'='*80}")
        print(f"📋 TEST {i}/{len(test_queries)}")
        print(f"{'='*80}")
        
        start_time = time.time()
        result = classifier.classify_intent(query)
        duration = time.time() - start_time
        total_time += duration
        
        results.append({
            "query": query,
            "l1_intent": result.l1_intent.value if result.l1_intent else "N/A",
            "l1_intent_token": result.l1_intent.name if result.l1_intent else "N/A",
            "l2_intent": result.intent.value,
            "l2_intent_token": result.intent.name,
            "data_source": result.data_source.value,
            "data_source_token": result.data_source.name,
            "confidence": round(result.confidence, 4),
            "reasoning": result.reasoning,
            "duration_seconds": round(duration, 4)
        })
        
        # Print time for this query
        print(f"⏱️  Query {i} completed in {duration:.2f}s")
    
    # Summary Table
    print("\n" + "="*80)
    print("📊 TEST SUMMARY")
    print("="*80)
    print(f"{'#':<3} | {'Query':<45} | {'L1 Intent':<20} | {'L2 Intent':<35} | {'Data Source':<18} | {'Time':>7}")
    print("-"*140)
    
    for i, r in enumerate(results, 1):
        query_short = r["query"][:42] + "..." if len(r["query"]) > 45 else r["query"]
        l1_short = r["l1_intent"][:17] + "..." if len(r["l1_intent"]) > 20 else r["l1_intent"]
        l2_short = r["l2_intent"][:32] + "..." if len(r["l2_intent"]) > 35 else r["l2_intent"]
        ds_short = r["data_source"][:15] + "..." if len(r["data_source"]) > 18 else r["data_source"]
        print(f"{i:<3} | {query_short:<45} | {l1_short:<20} | {l2_short:<35} | {ds_short:<18} | {r['duration_seconds']:>6.2f}s")
    
    print("-"*140)
    print(f"\n⏱️  Total Time: {total_time:.2f}s")
    print(f"⏱️  Average Time per Query: {total_time/len(test_queries):.2f}s")
    print(f"  Tests Completed: {len(test_queries)}")
    
    # Save results to JSON
    output_data = {
        "test_run_timestamp": datetime.now().isoformat(),
        "model_deployment": model_deployment,
        "api_version": api_version,
        "total_queries": len(test_queries),
        "total_time_seconds": round(total_time, 4),
        "average_time_per_query_seconds": round(total_time / len(test_queries), 4),
        "results": results
    }
    
    # Create directory if it doesn't exist
    output_dir = os.path.dirname(OUTPUT_JSON_PATH)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    # Write to JSON file
    with open(OUTPUT_JSON_PATH, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, indent=2, ensure_ascii=False)
    
    print(f"\n📁 Results saved to: {OUTPUT_JSON_PATH}")
