import json
import time
import logging
from enum import Enum
from dataclasses import dataclass
from typing import Optional, Dict, List
from openai import AzureOpenAI

# Create a dedicated logger for intent classification
logger = logging.getLogger("amity_timing")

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
    SELECTION_PROCESS = "Selection Process"
    COUNSELOR_REQUEST = "Counselor Request"
    NSFW_IRRELEVANT = "NSFW/Irrelevant"
    OUT_OF_CONTEXT = "Out of Context"
    UNKNOWN = "Unknown"



# Data Source Routing
class DataSource(Enum):
    FABRIC_SQL = "Fabric Database SQL"
    AZURE_AI_SEARCH = "Azure AI Search"
    NORMAL_LLM = "Normal LLM"
    STATIC_RESPONSE = "Static Response"



@dataclass
class IntentResult:
    intent: IntentType
    confidence: float
    reasoning: str
    data_source: DataSource
    original_query: str = None



class IntentClassifier:
    """Intent classification using Azure OpenAI"""

    def __init__(
        self, 
        azure_endpoint: str,
        azure_api_key: str,
        model_deployment: str = "gpt-4o-mini",
        api_version: str = "2025-04-01-preview"
    ):
        """Initialize Intent Classifier with Azure OpenAI client"""
        # Initialize AzureOpenAI client
        self.client = AzureOpenAI(
            azure_endpoint=azure_endpoint,
            api_key=azure_api_key,
            api_version=api_version
        )
        self.model_deployment = model_deployment
        print(f"✅ Intent Classifier initialized with {model_deployment} (AzureOpenAI)")


        # Intent to Data Source mapping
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
            IntentType.SELECTION_PROCESS: DataSource.STATIC_RESPONSE,
            IntentType.COUNSELOR_REQUEST: DataSource.STATIC_RESPONSE,
            IntentType.NSFW_IRRELEVANT: DataSource.STATIC_RESPONSE,
            IntentType.OUT_OF_CONTEXT: DataSource.STATIC_RESPONSE,
            IntentType.UNKNOWN: DataSource.NORMAL_LLM,
        }


        # Fallback keyword patterns
        self.intent_patterns: Dict[IntentType, Dict[str, List[str]]] = {
            IntentType.FEE_DETAILS_DOMESTIC_PROGRAM_FEE: {
                "keywords": ["domestic fee", "indian student fee", "program fee", "tuition fee domestic"]
            },
            IntentType.FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE: {
                "keywords": ["international fee", "foreign student fee", "overseas fee"]
            },
            IntentType.FEE_DETAILS_FOREIGN_CATEGORY_FEE: {
                "keywords": ["foreign category", "nri fee", "foreign national fee"]
            },
            IntentType.FEE_DETAILS_APPLICATION_FEE: {
                "keywords": ["application fee", "registration fee", "form fee"]
            },
            IntentType.FEE_DETAILS_HOSTEL_FEE: {
                "keywords": ["hostel fee", "accommodation fee", "residence fee"]
            },
            IntentType.FEE_DETAILS_EXAM_FEE: {
                "keywords": ["exam fee", "examination charges", "test fee"]
            },
            IntentType.FEE_DETAILS_SECURITY_DEPOSIT: {
                "keywords": ["security deposit", "refundable deposit", "caution deposit"]
            },
            IntentType.FEE_DETAILS_MISC_CHARGES: {
                "keywords": ["miscellaneous charges", "other charges", "additional fee"]
            },
            IntentType.FEE_ESCALATION_AND_NOTES: {
                "keywords": ["fee escalation", "fee increase", "fee hike", "fee notes"]
            },
            IntentType.FEE_DETAILS_REFUND_POLICY: {
                "keywords": ["refund policy", "fee refund", "cancellation charges"]
            },
            IntentType.ADMISSION_DETAILS: {
                "keywords": ["admission", "apply", "application", "process", "enrollment", "amizone", "amity portal"]
            },
            IntentType.SCHOLARSHIPS: {
                "keywords": ["scholarship", "financial aid", "merit", "grant"]
            },
            IntentType.FACILITIES: {
                "keywords": ["facility", "campus", "library", "lab", "sports"]
            },
            IntentType.ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT: {
                "keywords": ["eligibility domestic", "domestic student eligibility", "indian student eligibility"]
            },
            IntentType.ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT: {
                "keywords": ["eligibility international", "foreign student eligibility", "overseas eligibility"]
            },
            IntentType.ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC: {
                "keywords": ["program eligibility", "course eligibility", "specific eligibility"]
            },
            IntentType.APPLICATION_STATUS: {
                "keywords": ["application status", "form number", "track application", "my application"]
            },
            IntentType.INTERVIEW_DATES: {
                "keywords": ["interview date", "interview slot", "interview schedule", "interview time", 
                            "available interview", "book interview", "interview availability"]
            },
            IntentType.PLACEMENTS: {
                "keywords": ["placement", "job", "career", "companies", "package", "salary"]
            },
            IntentType.COUNSELLING: {
                "keywords": ["which course", "advice", "suggest", "guidance", "recommend", "pg options", "postgraduate options", "what can i do after", "programs after", "options after", "career options", "higher studies"]
            },
            IntentType.COUNSELOR_REQUEST: {
                "keywords": ["speak to counselor", "contact counselor", "call counselor", "talk to advisor", "connect with counselor"]
            },
            IntentType.CONTACT_INFO: {
                "keywords": ["contact", "phone", "email", "address", "helpline"]
            },
            IntentType.NSFW_IRRELEVANT: {
                "keywords": ["fuck", "shit", "damn", "bitch", "ass", "bastard", "sex", "porn", "nude", 
                            "kill", "die", "hate", "stupid", "idiot", "dumb", "moron", "scam", "fraud", 
                            "cheat", "abuse", "harassment", "spam", "offensive", "inappropriate"]
            },
            IntentType.OUT_OF_CONTEXT: {
                "keywords": ["weather", "news", "joke", "story", "game", "movie", "film", "song", "music",
                            "recipe", "cook", "sports", "cricket", "football", "politics", "election",
                            "hello", "hi", "hey", "good morning", "good evening", "good night",
                            "how are you", "what's up", "sup", "wassup", "iit", "nit", "bits", "du"]
            },
        }


    def classify_intent(self, user_message: str) -> IntentResult:
        """Classify user intent using Azure OpenAI
        
        Args:
            user_message: The user's message to classify
        """
        print(f"\n⏱️  [INTENT CLASSIFICATION START - AzureOpenAI] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        print(f"📝 Query: '{user_message}'")
        start_time = time.time()
        
        classification_prompt = self._build_classification_prompt(user_message)
        
        # GRANULAR LOG: Log the full classification prompt
        logger.info(f"\n{'='*80}")
        logger.info(f"📋 [INTENT CLASSIFICATION PROMPT]")
        logger.info(f"{'='*80}")
        logger.info(f"{classification_prompt}")
        logger.info(f"{'='*80}\n")

        system_content = """You are an expert intent classifier for a university admissions chatbot.
Classify user intent at L2 level (granular sub-intents).
Always respond with valid JSON."""

        try:
            api_start = time.time()
            
            # Use AzureOpenAI
            print(f"⏱️  [INTENT API CALL START] Using {self.model_deployment} (AzureOpenAI)")
            
            # ============================================================
            # GPT-5-MINI / O-SERIES REASONING MODELS - Use responses.create
            # Uncomment below and comment out chat.completions.create section
            # ============================================================
            response = self.client.responses.create(
                model=self.model_deployment,
                input=[
                    {
                        "role": "developer",
                        "content": system_content
                    },
                    {
                        "role": "user",
                        "content": classification_prompt
                    }
                ],
                max_output_tokens=200,
                text={
                    "format": {"type": "json_object"},
                    "verbosity": "low"
                },
                reasoning={
                    "effort": "minimal"
                }
            )
            output_text = response.output_text
            # ============================================================
            
            # ============================================================
            # GPT-4O-MINI / STANDARD CHAT MODELS - Use chat.completions.create
            # ============================================================
            # response = self.client.chat.completions.create(
            #     model=self.model_deployment,
            #     messages=[
            #         {
            #             "role": "system",
            #             "content": system_content
            #         },
            #         {
            #             "role": "user",
            #             "content": classification_prompt
            #         }
            #     ],
            #     max_tokens=200,
            #     temperature=0,
            #     response_format={"type": "json_object"}
            # )
            # output_text = response.choices[0].message.content
            # ============================================================
            
            api_duration = time.time() - api_start
            print(f"⏱️  [INTENT API CALL END - AzureOpenAI] Duration: {api_duration:.2f}s")
            
            # GRANULAR LOG: Log the raw LLM response before parsing
            logger.info(f"\n{'='*80}")
            logger.info(f"📋 [RAW INTENT CLASSIFICATION RESPONSE]")
            logger.info(f"{'='*80}")
            logger.info(f"{output_text}")
            logger.info(f"{'='*80}\n")

            if output_text:
                result = self._parse_classification_response(output_text, user_message)
                total_duration = time.time() - start_time
                
                print(f"\n{'='*80}")
                print(f"🎯 INTENT CLASSIFICATION RESULTS")
                print(f"{'='*80}")
                print(f"Query:        '{result.original_query}'")
                print(f"Intent:       {result.intent.value}")
                print(f"Data Source:  {result.data_source.value}")
                print(f"Confidence:   {result.confidence:.2f}")
                

                
                print(f"Reasoning:    {result.reasoning}")
                print(f"Duration:     {total_duration:.2f}s")
                print(f"{'='*80}\n")
                
                # GRANULAR LOG: Log parsed intent details
                logger.info(f"\n📋 [PARSED INTENT DETAILS]")
                logger.info(f"   └─ Original Query: '{result.original_query}'")
                logger.info(f"   └─ Classified Intent: {result.intent.value}")
                logger.info(f"   └─ Data Source: {result.data_source.value}")
                logger.info(f"   └─ Confidence: {result.confidence:.2f}")
                logger.info(f"   └─ Reasoning: {result.reasoning}")
                logger.info(f"   └─ Classification Duration: {total_duration:.2f}s")
                
                return result
            
            return self._fallback_classification(user_message)

        except Exception as e:
            print(f"❌ Intent classification error: {str(e)}")
            logger.info(f"\n📋 [INTENT CLASSIFICATION ERROR]")
            logger.info(f"   └─ Error: {str(e)}")
            duration = time.time() - start_time
            print(f"⏱️  [INTENT ERROR] Duration: {duration:.2f}s")
            return self._fallback_classification(user_message)


    def _build_classification_prompt(self, user_message: str) -> str:
        """Build classification prompt"""
        prompt = f"""You are an expert intent classifier for a university admissions chatbot. Classify the user's intent at L2 (granular) level. Use one of the EXACT intent tokens listed below. Return ONLY valid JSON.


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
8. Questions asking to connect/speak/contact a counselor = COUNSELOR_REQUEST
9. **CONTEXT AWARENESS**: If the input contains `[Context: ...]`, use the context to resolve vague references (e.g., "the first one", "yes", "that one"). If the context resolves the ambiguity to a specific program, classify as the SPECIFIC intent (e.g., FEE_DETAILS_DOMESTIC_PROGRAM_FEE) instead of CLARIFYING_QUESTION.
10. **SELECTION PROCESS**: Questions about "selection process" or "how students are selected" = SELECTION_PROCESS
11. **PG OPTIONS / PROGRAM RECOMMENDATIONS**: If user asks for "PG options", "postgraduate programs", "what can I do after [degree]", "programs I can pursue after completing [degree]", or any career/program guidance after specifying their background = COUNSELLING (NOT CLARIFYING_QUESTION)
12. **USER SELECTED FROM LIST (CRITICAL FOR LOOP PREVENTION)**: If the query contains the marker "(user selected this specific program from the provided list)" or "(this is the exact program selected", this means the user has explicitly selected a specific program from a list. In this case:
    - If the query includes "fees": classify as FEE_DETAILS_DOMESTIC_PROGRAM_FEE
    - If the query includes "eligibility": classify as ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC  
    - If the query is general like "Tell me about [program]" (no fees/eligibility mentioned): classify as CLARIFYING_QUESTION (the clarifying handler will ask if they want fees or eligibility)


################################################################################
# STRICT VALIDATION FOR SQL-ROUTED INTENTS
################################################################################


⚠️ FEE_DETAILS_DOMESTIC_PROGRAM_FEE
   REQUIRED: User MUST mention a specific program/course name or code
   ✅ CORRECT EXAMPLES:
      - "What is the domestic fee for B.Tech CSE?"
      - "Tell me the Indian student fees for MBA program"
      - "Fee for BCA domestic students?"
   ❌ INCORRECT (use FEE_DETAILS_APPLICATION_FEE or ADMISSION_DETAILS instead):
      - "What are the domestic fees?"
      - "Tell me about fees for Indian students"
      - "How much is the tuition fee?"


⚠️ FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE
   REQUIRED: User MUST mention a specific program/course name or code
   ✅ CORRECT EXAMPLES:
      - "What is the international fee for M.Tech AI?"
      - "Foreign student fees for BBA program"
      - "How much does B.Tech cost for international students?"
   ❌ INCORRECT (use FEE_DETAILS_APPLICATION_FEE or ADMISSION_DETAILS instead):
      - "What are the international fees?"
      - "Fees for foreign students?"
      - "International student costs?"


⚠️ FEE_DETAILS_FOREIGN_CATEGORY_FEE
   REQUIRED: User MUST mention a specific program/course name or code
   ✅ CORRECT EXAMPLES:
      - "NRI fees for MBA program?"
      - "What is the foreign category fee for B.Tech CSE?"
      - "Foreign national fee for MCA"
   ❌ INCORRECT (use FEE_DETAILS_APPLICATION_FEE or ADMISSION_DETAILS instead):
      - "What are NRI fees?"
      - "Foreign category student fees"
      - "How much for foreign students?"


⚠️ ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC
   REQUIRED: User MUST ask about eligibility for a SPECIFIC program/course
   ✅ CORRECT EXAMPLES:
      - "What is the eligibility for B.Tech CSE?"
      - "Eligibility criteria for MBA program"
      - "Am I eligible for MCA?"
   ❌ INCORRECT (use ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT or ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT instead):
      - "What is the general eligibility?"
      - "Eligibility criteria for admission"
      - "What are the eligibility requirements?"
      - "Do I need to take any entrance exam?"
   ❌ INCORRECT (use SELECTION_PROCESS instead):
      - "What is the selection process of B.TECH (Computer Science program)?"
      - "How will I be selected for MBA?"
      - "Selection criteria for BBA"


⚠️ APPLICATION_STATUS
   REQUIRED: User MUST provide or reference a form number OR email address
   ✅ CORRECT EXAMPLES:
      - "What is my application status? My form number is 12345"
      - "Check status for form 98765"
      - "Application status for john@email.com"
      - "Track my application for form no 45678"
   ❌ INCORRECT (use ADMISSION_DETAILS instead):
      - "How do I check my application status?"
      - "Where can I track my application?"
      - "What is the application process?"
      - "How long does application take?"


⚠️ INTERVIEW_DATES
   REQUIRED: User MUST mention a specific program/course name or code (optional: date/time preferences)
   ✅ CORRECT EXAMPLES:
      - "What are the available interview slots for me?"
      - What is my interview date?
      - When is my interview?
   ❌ INCORRECT (use ADMISSION_DETAILS instead):
      - "Do I need to give an interview?"
      - "How do I schedule an interview?"
      - "What is the interview process?"
      - "What is the interview process?"
      - "When are interviews conducted?"


⚠️ CLARIFYING_QUESTION
   TRIGGER ONLY FOR:
   1. General program names (MBA, B.Tech, BBA, BA, etc.) without specific context
   2. Queries like "Tell me about MBA" or "Details of B.Tech" (too broad)
   3. Program-level ambiguity (field mentioned but not program type)
   4. Fee/search queries for general programs where specific program is needed
   5. Placement/scholarship/hostel queries requiring program-level context
   6. Ambiguous or partial program names
   7. **MULTIPLE PROGRAMS**: Query mentions multiple specific programs (e.g., "fees for MBA and BBA", "eligibility for M.Tech X and M.Tech Y") - ask user to pick ONE program
   
   **IMPORTANT - "General" variants are SPECIFIC programs:**
   - "MBA General" means the base "MBA" program (without specialization) - this IS a specific program in the database
   - "B.A. General" means "B.A. (General) (Hons./Hons. with Research)" - this IS a specific program
   - "B.Sc. General" means "B.Sc. (Gen) (Hons./Hons. with Research)" - this IS a specific program
   - When user says "[Program] General", they want the base program without specialization
   - For these, the clarifying question should ask about fees/eligibility, NOT about specialization
   
   ✅ CORRECT EXAMPLES (trigger CLARIFYING_QUESTION):
      - "Tell me about MBA" (Which MBA specialization?)
      - "Fees for MBA?" (Which MBA specialization?)
      - "MBA General" (Specific program - ask fees or eligibility?)
      - "B.A. General" (Specific program - ask fees or eligibility?)
      - "B.Tech details" (Which B.Tech?)
      - "Give me details of BBA" (Which BBA?)
      - "What is the fee for M.Tech (Automobile) and M.Tech (EVT)?" (Pick one)
      - "Eligibility for MBA Marketing and MBA HR" (Pick one)
   ❌ INCORRECT (Do NOT use CLARIFYING_QUESTION for these):
      - "Fees for MBA Marketing" (Specific enough) → FEE_DETAILS_DOMESTIC_PROGRAM_FEE
      - "MBA General fees" (Specific program + info type) → FEE_DETAILS_DOMESTIC_PROGRAM_FEE
      - "MBA General eligibility" (Specific program + info type) → ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC
      - "B.Tech CSE placements" (Specific enough) → PLACEMENTS
      - "Tell me about B.Tech CSE" (Specific enough)
      - **"I have done B.Tech Mechanical, give me PG options"** → COUNSELLING (program recommendations)
      - **"What are my PG options after B.Tech?"** → COUNSELLING (career guidance)
      - **"Which programs can I pursue after B.Com?"** → COUNSELLING (program recommendations)
      - **"Suggest programs for me after completing BCA"** → COUNSELLING (career advice)



━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


L2 INTENT CATEGORIES (use these exact tokens):


FABRIC SQL INTENTS (require specific entities - see rules above):
- FEE_DETAILS_DOMESTIC_PROGRAM_FEE: Program/tuition fees for domestic students (MUST include specific program)
- FEE_DETAILS_INTERNATIONAL_PROGRAM_FEE: Program/tuition fees for international students (MUST include specific program)
- FEE_DETAILS_FOREIGN_CATEGORY_FEE: Fees for foreign category/NRI students (MUST include specific program)
- ELIGIBILITY_CRITERIA_PROGRAM_SPECIFIC: Eligibility for a specific program (MUST include specific program)
- APPLICATION_STATUS: Application status tracking (MUST include form number OR email)
- INTERVIEW_DATES: Available interview slots/dates


AZURE AI SEARCH INTENTS (general queries):
- FEE_DETAILS_APPLICATION_FEE: Application/registration fee (general)
- FEE_DETAILS_HOSTEL_FEE: Hostel/accommodation charges
- FEE_DETAILS_EXAM_FEE: Examination fees
- FEE_DETAILS_SECURITY_DEPOSIT: Security/caution deposit
- FEE_DETAILS_MISC_CHARGES: Miscellaneous charges
- FEE_ESCALATION_AND_NOTES: Fee escalation, hikes, or special notes
- FEE_DETAILS_REFUND_POLICY: Fee refund and cancellation policy
- ELIGIBILITY_CRITERIA_DOMESTIC_STUDENT: General eligibility for domestic students
- ELIGIBILITY_CRITERIA_INTERNATIONAL_STUDENT: General eligibility for international students
- ADMISSION_DETAILS: Admission process, dates, procedures, general how-to-apply (EXCLUDE selection process)<bos>
- SELECTION_PROCESS: Selection criteria, how students are selected, entrance process
- SCHOLARSHIPS: Scholarships, financial aid, merit-based support
- FACILITIES: Campus facilities, infrastructure, amenities
- PLACEMENTS: Placement statistics, companies, career services
- CONTACT_INFO: Phone, email, address, helpline


OTHER INTENTS:
- COUNSELLING: Course/career guidance, program recommendations, PG options after completing a degree, "what can I do after X" queries
- COUNSELOR_REQUEST: Requests to connect with or speak to a counselor
- CLARIFYING_QUESTION: Vague, ambiguous, or missing context queries
- NSFW_IRRELEVANT: Inappropriate, abusive, personal, romantic content
- OUT_OF_CONTEXT: Greetings, unrelated questions, other institutions


OUTPUT FORMAT (return ONLY JSON):
{{
  "intent": "<INTENT_TOKEN>",
  "confidence": <0.0-1.0>,
  "reasoning": "<brief explanation of why this intent was chosen>"
}}


    USER MESSAGE:
    "{user_message}"
    """
        return prompt


    def _parse_classification_response(self, response: str, original_query: str) -> IntentResult:
        """Parse LLM response JSON"""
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


            # Updated mapping for L2 intents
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
                "SELECTION_PROCESS": IntentType.SELECTION_PROCESS,
                "COUNSELOR_REQUEST": IntentType.COUNSELOR_REQUEST,
                "NSFW_IRRELEVANT": IntentType.NSFW_IRRELEVANT,
                "OUT_OF_CONTEXT": IntentType.OUT_OF_CONTEXT,
            }


            intent_token = str(data.get("intent", "")).strip().upper()
            intent = mapping.get(intent_token, IntentType.UNKNOWN)
            confidence = max(0.0, min(1.0, float(data.get("confidence", 0.5))))
            reasoning = str(data.get("reasoning", "LLM classification"))
            
            


            data_source = self.intent_to_datasource.get(intent, DataSource.NORMAL_LLM)

            return IntentResult(
                intent=intent, 
                confidence=confidence, 
                reasoning=reasoning,
                data_source=data_source,
                original_query=original_query
            )


        except Exception as e:
            print(f"❌ Parse error: {str(e)}")
            return IntentResult(
                intent=IntentType.UNKNOWN, 
                confidence=0.3, 
                reasoning=f"Parse error: {str(e)}",
                data_source=DataSource.NORMAL_LLM,
                original_query=original_query
            )


    def _fallback_classification(self, user_message: str) -> IntentResult:
        """Keyword-based fallback"""
        text = user_message.lower()
        best_intent = IntentType.UNKNOWN
        best_score = 0


        for intent_type, pattern in self.intent_patterns.items():
            score = 0
            for kw in pattern.get("keywords", []):
                if kw in text:
                    score += 1
            if score > best_score:
                best_score = score
                best_intent = intent_type


        if best_score == 0:
            return IntentResult(
                IntentType.UNKNOWN, 
                0.4, 
                "No keyword matches found",
                data_source=DataSource.NORMAL_LLM,
                original_query=user_message
            )


        confidence = min(0.8, 0.2 + 0.1 * best_score)
        data_source = self.intent_to_datasource.get(best_intent, DataSource.NORMAL_LLM)
        
        return IntentResult(
            best_intent, 
            confidence, 
            "Keyword-based fallback",
            data_source=data_source,
            original_query=user_message
        )



class IntentResponseHandler:
    """Handle responses for specific intents"""


    def should_use_custom_response(intent: IntentType) -> bool:
        """Check if intent should get custom static response"""
        return intent in [IntentType.OUT_OF_CONTEXT, IntentType.NSFW_IRRELEVANT, IntentType.SELECTION_PROCESS, IntentType.COUNSELOR_REQUEST]


    @staticmethod
    def get_custom_response(intent: IntentType, user_message: str) -> Optional[str]:
        """Get custom static response"""
        if intent == IntentType.NSFW_IRRELEVANT:
            return """I'm here to provide helpful information about our educational programs and admissions.


I cannot respond to inappropriate, abusive, or irrelevant content.


Please ask questions related to admissions, programs, fees, scholarships, facilities, or placements."""


        if intent == IntentType.OUT_OF_CONTEXT:
            return """
Greetings! I'm here to support you and answer any questions you may have about our educational programs and admissions.
"""

        
        if intent == IntentType.SELECTION_PROCESS:
            SELECTION_PROCESS_TEMPLATE = """
Amity University Selection Process — General Steps

Step 1: Application Form
Candidates must fill out the online application form available at https://www.amity.edu/noida after paying the non-refundable fee of ₹1,500. Applicants should carefully read the instructions and ensure they meet the eligibility criteria for the selected program before applying.

Step 2: Selection of Program
Amity offers a wide range of programs. Applicants are encouraged to take the Career Aptitude Test at https://amity.edu/admission-career-test.aspx or contact counselors at 0120-2445252 / 4713600 or admissions@amity.edu for guidance.

Step 3: Application Submission
Applicants must upload the required documents (10th marksheet, photograph, and if applicable, AIU equivalence certificate for foreign degrees). Incorrect or incomplete forms will be rejected. The application will be processed within 2-3 working days after receipt confirmation on the Admission Microsite.

Step 4: Admission Microsite
All updates — including form receipt, registration status, shortlisting, selection process details, admission offer, and fee payment links — are available on the Admission Microsite at https://www.amity.edu/microsite. Applicants must regularly check the microsite, as no separate communication is made by post or calls.

Step 5: Selection Process
The selection process is subject-specific and may include written tests, interviews, or other assessments depending on the program. For detailed criteria, refer to the Admission Selection Process section of the Admission Prospectus 2025.

Step 6: Offer of Admission
Selection results will be communicated on the Admission Microsite and via Email/SMS. The Admission Letter will include details about fees, commencement date, venue, hostel allocation (if applied), scholarship (if any), and required documents. The offer is provisional and valid only for the current academic year. Failure to meet eligibility, pay fees, or report on time will result in cancellation of admission.

Note:
To proceed, you must meet the eligibility criteria for your chosen program.
If you'd like to know the eligibility requirements for your specific program, please ask: "What is the eligibility for [program name]?"
"""

            return SELECTION_PROCESS_TEMPLATE

        if intent == IntentType.COUNSELOR_REQUEST:
            COUNSELOR_REQUEST_TEMPLATE = "Admission aspirants can speak to the counselors on helpline numbers 0120-2445252 / 4713600 or write at admissions@amity.edu"
            return COUNSELOR_REQUEST_TEMPLATE

