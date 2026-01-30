"""
SQL Query Service - HYBRID APPROACH: LLM parameter extraction + normalization + Static SQL queries
Compatible with L2 intent classification system
"""

import os
import time
import json
import logging
from typing import Dict, Any, Optional, List, Tuple
from openai import AzureOpenAI
import traceback
from urllib.parse import quote_plus
from sqlalchemy import create_engine, text, bindparam
from sqlalchemy.exc import SQLAlchemyError
from dotenv import load_dotenv
from datetime import datetime
from pydantic import BaseModel, Field
import re
from rapidfuzz import process, fuzz

load_dotenv()

# Create a dedicated SQL timing logger that outputs to console for server visibility
logger = logging.getLogger("amity_sql_timing")
logger.setLevel(logging.DEBUG)
logger.propagate = False  # Prevent duplicate logs to root logger
if not any(isinstance(h, logging.StreamHandler) for h in logger.handlers):
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)  # Only INFO and above to console
    console_handler.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
    logger.addHandler(console_handler)

# Program names cache file path
PROGRAM_NAMES_FILE = "data/program_names.json"
CATEGORIZED_PROGRAMS_FILE = "data/program_names_categorized.json"
PROGRAM_LIST_JSON_FILE = "data/program_list_amity.json"


# ============================================================================
# PYDANTIC MODELS FOR STRUCTURED LLM OUTPUT
# ============================================================================

class QueryParameters(BaseModel):
    """Structured output schema for LLM parameter extraction and normalization"""
    email: Optional[str] = Field(None, description="User's email address")
    form_number: Optional[int] = Field(None, description="Application form number")
    name: Optional[str] = Field(None, description="Applicant's name")
    normalized_program_names: Optional[List[str]] = Field(
        None, 
        description="List of EXACT program names from database that match user's query. Use ONLY names from the provided list."
    )
    intent: str = Field(..., description="Query intent (L2 level)")
    reasoning: str = Field(..., description="Brief reasoning for extracted parameters and program name matches")


# ============================================================================
# STATIC SQL QUERY REGISTRY - ALL FABRIC_SQL INTENTS
# ============================================================================

class StaticQueryTemplate:
    """Static SQL query template with parameter bindings"""
    def __init__(
        self, 
        sql: str, 
        required_params: List[str], 
        optional_params: Optional[List[str]] = None
    ):
        self.sql = sql
        self.required_params = required_params
        self.optional_params = optional_params or []


QUERY_REGISTRY: Dict[str, StaticQueryTemplate] = {
    # ========== FEE DETAILS - DOMESTIC PROGRAM FEE ==========
    "Fee Details - Domestic Program Fee": StaticQueryTemplate(
        sql="""
            SELECT DISTINCT 
                sShortName AS ProgramCode, 
                sFullName AS ProgramName, 
                sFeeNS AS FeeDomestic, 
                sDuration AS Duration,
                sInstlName AS Institute,
                sCampusName AS Campus
            FROM vwAI_ProgramList
            WHERE sShortName IN :programs
            ORDER BY sShortName
        """,
        required_params=["programs"]
    ),
    
    # ========== FEE DETAILS - INTERNATIONAL PROGRAM FEE ==========
    "Fee Details - International Program Fee": StaticQueryTemplate(
        sql="""
            SELECT DISTINCT 
                sShortName AS ProgramCode, 
                sFullName AS ProgramName, 
                sFeeSponsor AS FeeInternational, 
                sDuration AS Duration,
                sInstlName AS Institute,
                sCampusName AS Campus
            FROM vwAI_ProgramList
            WHERE sShortName IN :programs
            ORDER BY sShortName
        """,
        required_params=["programs"]
    ),
    
    # ========== FEE DETAILS - FOREIGN CATEGORY FEE ==========
    "Fee Details - Foreign Category Fee": StaticQueryTemplate(
        sql="""
            SELECT DISTINCT 
                sShortName AS ProgramCode, 
                sFullName AS ProgramName, 
                sFeeSponsor AS FeeForeignCategory, 
                sFeeNS AS FeeNonSponsored,
                sDuration AS Duration,
                sInstlName AS Institute,
                sCampusName AS Campus
            FROM vwAI_ProgramList
            WHERE sShortName IN :programs
            ORDER BY sShortName
        """,
        required_params=["programs"]
    ),
    
    # ========== ELIGIBILITY CRITERIA - PROGRAM SPECIFIC ==========
    "Eligibility Criteria - Program Specific": StaticQueryTemplate(
        sql="""
            SELECT DISTINCT 
                sShortName AS ProgramCode, 
                sFullName AS ProgramName, 
                sEligibility AS Eligibility, 
                sDuration AS Duration,
                sInstlName AS Institute,
                FirstDiscipline AS Discipline
            FROM vwAI_ProgramList
            WHERE sShortName IN :programs
            ORDER BY sShortName
        """,
        required_params=["programs"]
    ),
    
    # ========== APPLICATION STATUS ==========
    "Application Status": StaticQueryTemplate(
        sql="""
            SELECT TOP 5 
                iFormNo AS FormNumber, 
                sFirstName AS FullName,
                sEmail AS Email, 
                CourseShortName AS Course, 
                Institute, 
                Stage AS ApplicationStage
            FROM dbo.vwAI_FormApplicationDetails
            WHERE (:email IS NULL OR UPPER(sEmail) = UPPER(:email))
            AND (:form_no IS NULL OR iFormNo = :form_no)
            ORDER BY iFormNo DESC
        """,
        required_params=[],
        optional_params=["email", "form_no"]
    ),
    
    # ========== INTERVIEW DATES ==========
    "Interview Dates": StaticQueryTemplate(
        sql="""
            SELECT 
                f.iFormNo AS FormNumber,
                f.sFirstName AS FullName,
                f.sEmail AS Email,
                f.CourseShortName AS ProgramName,
                f.coursecd AS ProgramCode,
                f.Institute AS Institute,
                f.Stage AS ApplicationStage,
                i.dInterviewdate AS InterviewDate,
                i.sInterviewTime AS InterviewTime,
                i.sVenue AS Venue,
                i.sRemarks AS Remarks,
                i.bOnlineInterviewdate AS IsOnlineInterview
            FROM vwAI_FormApplicationDetails f
            JOIN vwAI_interviewdates i
                ON f.coursecd = i.Coursecd
            WHERE (:email IS NULL OR UPPER(f.sEmail) = UPPER(:email))
            ORDER BY i.dInterviewdate, i.sInterviewTime
        """,
        required_params=[],
        optional_params=["email"]
    )
}


# ============================================================================
# MAIN SERVICE CLASS
# ============================================================================

class SQLQueryService:
    """Hybrid SQL Query Service: LLM extraction + normalization + Static SQL execution
    Supports switching between AzureOpenAI and OpenAI via OpenRouter."""

    # OpenRouter configuration for OpenAI
    OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
    OPENROUTER_API_KEY = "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"
    OPENROUTER_MODEL = "openai/gpt-4o"

    def __init__(
        self,
        azure_endpoint: str,
        azure_api_key: str,
        model_deployment: str,
        api_version: str,
        fabric_client_id: str = None,
        fabric_client_secret: str = None,
        fabric_server: str = None,
        fabric_database: str = None
    ):
        """Initialize SQL Query Service with LLM client(s) and database connection"""
        # Initialize Azure OpenAI client for parameter extraction
        self.client = AzureOpenAI(
            azure_endpoint=azure_endpoint,
            api_key=azure_api_key,
            api_version=api_version
        )
        self.model_deployment = model_deployment
        
        # Initialize OpenAI/OpenRouter client
        try:
            from openai import OpenAI
            self.openai_client = OpenAI(
                base_url=self.OPENROUTER_BASE_URL,
                api_key=self.OPENROUTER_API_KEY
            )
            logger.info(f"✅ SQL Query Service OpenRouter client initialized with {self.OPENROUTER_MODEL}")
        except Exception as e:
            logger.error(f"❌ Failed to initialize SQL Query Service OpenRouter: {str(e)}")
            self.openai_client = None

        # Get Fabric credentials
        self.fabric_client_id = fabric_client_id or os.getenv("FABRIC_CLIENT_ID")
        self.fabric_client_secret = fabric_client_secret or os.getenv("FABRIC_CLIENT_SECRET")
        self.fabric_server = fabric_server or os.getenv("FABRIC_SERVER")
        self.fabric_database = fabric_database or os.getenv("FABRIC_DATABASE")

        # Initialize SQLAlchemy engine
        self.engine = None
        self._initialize_database_connection()
        
        logger.info(f"✅ SQL Query Service initialized (HYBRID MODE - LLM Normalization) with {model_deployment}")


    def _initialize_database_connection(self):
        """Initialize Fabric SQL Database connection using Service Principal authentication"""
        try:
            driver = "{ODBC Driver 18 for SQL Server}"

            odbc = (
                f"Driver={driver};"
                f"Server=tcp:{self.fabric_server},1433;"
                f"Database={self.fabric_database};"
                "Authentication=ActiveDirectoryServicePrincipal;"
                f"Uid={self.fabric_client_id};"
                f"Pwd={self.fabric_client_secret};"
                "Encrypt=yes;"
                "TrustServerCertificate=no;"
                "Connection Timeout=30;"
            )

            self.engine = create_engine(
                f"mssql+pyodbc:///?odbc_connect={quote_plus(odbc)}",
                connect_args={"fast_executemany": True},
                echo=False
            )

            logger.info(f"✅ Fabric SQL Database connection initialized")
            logger.info(f"   Server: {self.fabric_server}")
            logger.info(f"   Database: {self.fabric_database}")
        except Exception as e:
            logger.info(f"❌ Failed to initialize database connection: {str(e)}")
            traceback.print_exc()
            self.engine = None


    def load_program_names_from_file(self, return_full_names: bool = False) -> List[str]:
        """
        Load program names from cached JSON file.
        
        Args:
            return_full_names: If True, return full program names instead of short names.
                              Default is False (returns short names for backward compatibility).
        
        Returns:
            List of program names (short or full based on parameter)
        """
        try:
            if not os.path.exists(PROGRAM_NAMES_FILE):
                logger.info(f"⚠️ Program names file not found: {PROGRAM_NAMES_FILE}")
                logger.info(f"💡 Run fetch_and_store_program_names() to create the cache")
                return []
            
            with open(PROGRAM_NAMES_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            program_names = data.get('program_names', [])
            last_updated = data.get('last_updated', 'unknown')
            
            if return_full_names:
                # Return full names instead of short names
                full_names_map = data.get('program_full_names', {})
                if full_names_map:
                    full_names = [full_names_map.get(short, short) for short in program_names]
                    logger.info(f"✅ Loaded {len(full_names)} full program names from file")
                    return full_names
                else:
                    logger.warning("⚠️ Full names not found in file, returning short names")
            
            logger.info(f"✅ Loaded {len(program_names)} program names from file")
            logger.info(f"   Last updated: {last_updated}")
            
            return program_names
            
        except json.JSONDecodeError as e:
            logger.info(f"❌ Error decoding program names file: {e}")
            return []
        except Exception as e:
            logger.info(f"❌ Error loading program names from file: {e}")
            traceback.print_exc()
            return []
    
    def get_short_to_full_names_map(self) -> Dict[str, str]:
        """
        Get the mapping of short program names to full program names.
        
        Returns:
            Dictionary mapping short names to full names
        """
        try:
            if not os.path.exists(PROGRAM_NAMES_FILE):
                return {}
            
            with open(PROGRAM_NAMES_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            return data.get('program_full_names', {})
            
        except Exception as e:
            logger.error(f"❌ Error loading program names map: {e}")
            return {}


    def fetch_and_store_program_names(self) -> List[str]:
        """Fetch program names from database and store in JSON file"""
        if not self.engine:
            logger.warning("❌ Database engine not available")
            return []
        
        try:
            start_time = time.time()
            
            query = """
            SELECT DISTINCT 
                sShortName
            FROM vwAI_ProgramList 
            WHERE sShortName IS NOT NULL
                AND sShortName != ''
            ORDER BY sShortName
            """
            
            logger.info(f"🔄 Fetching program names from database...")
            
            with self.engine.connect() as conn:
                result = conn.exec_driver_sql(query)
                
                program_names = []
                for row in result:
                    if row[0]:
                        program_names.append(row[0].strip())
                
                duration = time.time() - start_time
                
                if program_names:
                    btech = [p for p in program_names if 'B.Tech' in p or 'B Tech' in p]
                    mba = [p for p in program_names if 'MBA' in p]
                    mtech = [p for p in program_names if 'M.Tech' in p or 'M Tech' in p]
                    other = [p for p in program_names if p not in btech + mba + mtech]
                    
                    logger.info(f"✅ Fetched {len(program_names)} program names in {duration:.2f}s")
                    logger.info(f"   B.Tech: {len(btech)}, MBA: {len(mba)}, M.Tech: {len(mtech)}, Other: {len(other)}")
                
                # Store to file
                os.makedirs(os.path.dirname(PROGRAM_NAMES_FILE), exist_ok=True)
                
                data = {
                    'last_updated': datetime.now().isoformat(),
                    'program_count': len(program_names),
                    'program_names': program_names
                }
                
                with open(PROGRAM_NAMES_FILE, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
                
                logger.info(f"💾 Stored program names to {PROGRAM_NAMES_FILE}")
                
                return program_names
                
        except Exception as e:
            logger.info(f"❌ Error fetching and storing program names: {e}")
            traceback.print_exc()
            return []

    def filter_programs_by_keywords(self, user_query: str, max_programs: int = 50, return_full_names: bool = False) -> List[str]:
        """
        Use LLM to filter relevant programs from the full program list.
        Replaces keyword + fuzzy matching with intelligent LLM-based selection.
        
        Args:
            user_query: The user's query to match programs against
            max_programs: Maximum number of programs to return
            return_full_names: If True, return full program names instead of short names.
                              Useful for CLARIFYING_QUESTION and COUNSELLING intents.
            
        Returns:
            List of matching program names (up to max_programs)
        """
        logger.info(f"\n{'='*80}")
        logger.info(f"📋 [LLM PROGRAM FILTER START]")
        logger.info(f"   └─ User Query: '{user_query}'")
        logger.info(f"   └─ Max Programs: {max_programs}")
        logger.info(f"   └─ Return Full Names: {return_full_names}")
        logger.info(f"{'='*80}")
        
        start_time = time.time()
        
        # Load all programs from file (always use short names for LLM matching)
        all_programs = self.load_program_names_from_file(return_full_names=False)
        if not all_programs:
            logger.warning("⚠️ No programs found in cache")
            return []
        
        # Always load short-to-full mapping for LLM understanding
        short_to_full = self.get_short_to_full_names_map()
        
        logger.info(f"   └─ Loaded {len(all_programs)} total programs")
        
        # Format programs with both short and full names for LLM understanding
        # LLM will still return only short names, but full names help it understand the query
        programs_formatted = []
        for short_name in all_programs:
            full_name = short_to_full.get(short_name, short_name)
            if full_name != short_name:
                # Include both short and full name
                programs_formatted.append(f'"{short_name}" ({full_name})')
            else:
                # Only short name available
                programs_formatted.append(f'"{short_name}"')
        
        programs_str = ", ".join(programs_formatted)
        
        prompt = f"""You are a program matching assistant. Given a user query and a list of university programs, identify the most relevant programs.

USER QUERY: "{user_query}"

AVAILABLE PROGRAMS (total {len(all_programs)}):
Programs are listed as "SHORT_NAME" (Full Name) where available. You must return ONLY the SHORT_NAME (the quoted part).
{programs_str}

TASK:
- Select up to {max_programs} programs most relevant to the user's query
- Match based on program type (B.Tech, MBA, M.Sc, etc.), specialization, and keywords
- The full names in parentheses help you understand what each abbreviation means
- Include related programs (e.g., "computer science" matches CSE, IT, AI programs)
- If query is vague (just "MBA" or "engineering"), return all programs of that type
- Return ONLY the SHORT NAMES (quoted part) from the list, exactly as written
- If no programs match, return an empty array


# MOST CRITICAL : YOU ALREADY HAVE THE DATA I WANT YOU TO REPLY AS FAST AS POSSIBLE.  


OUTPUT: Return a JSON object with a "programs" key containing an array of matching SHORT program names, e.g.:
{{"programs": ["MBA", "MBA (Fin)", "MBA (HR)"]}}

Return ONLY the JSON object, no explanation."""    

        try:
            # Use same client/model as intent classifier (AzureOpenAI responses API)
            response = self.client.responses.create(
                model=self.model_deployment,
                input=[
                    {
                        "role": "developer",
                        "content": "You are a program matching assistant. Return only valid JSON with a 'programs' array."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                max_output_tokens=2000,
                text={"format": {"type": "json_object"}},
                reasoning={"effort": "minimal"}
            )
            
            output_text = response.output_text.strip()
            duration = time.time() - start_time
            
            logger.info(f"   └─ LLM response received in {duration:.2f}s")
            
            # Parse JSON response
            if output_text.startswith('['):
                # Direct array response
                matched_programs = json.loads(output_text)
            else:
                # Object response with 'programs' key
                data = json.loads(output_text)
                matched_programs = data.get('programs', data.get('matches', []))
            
            # Validate programs exist in our list
            all_programs_set = set(all_programs)
            valid_programs = [p for p in matched_programs if p in all_programs_set]
            
            # Convert to full names if requested
            if return_full_names and short_to_full:
                valid_programs = [short_to_full.get(p, p) for p in valid_programs]
                logger.info(f"   └─ Converted to full names")
            
            logger.info(f"✅ LLM Program Filter completed in {duration:.2f}s")
            logger.info(f"   └─ LLM returned: {len(matched_programs)} programs")
            logger.info(f"   └─ Valid (in database): {len(valid_programs)} programs")
            for i, prog in enumerate(valid_programs[:10], 1):
                logger.info(f"   └─ {i}. {prog}")
            if len(valid_programs) > 10:
                logger.info(f"   └─ ...and {len(valid_programs) - 10} more")
            logger.info(f"{'='*80}\n")
            
            return valid_programs[:max_programs]
            
        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"❌ LLM Program Filter error after {duration:.2f}s: {e}")
            traceback.print_exc()
            # Fallback: return all programs (let downstream handle matching)
            logger.info(f"   └─ Falling back to returning all {len(all_programs)} programs")
            fallback_programs = all_programs[:max_programs]
            if return_full_names and short_to_full:
                fallback_programs = [short_to_full.get(p, p) for p in fallback_programs]
            return fallback_programs

    # ========================================================================
    # NEW: JSON-BASED QUERY (ALTERNATIVE TO DATABASE)
    # ========================================================================

    def _load_program_list_json(self) -> Optional[List[Dict[str, Any]]]:
        """
        Load the complete program list from JSON file (cached in memory after first load).
        Returns the list of program rows or None if loading fails.
        """
        # Check if already cached
        if hasattr(self, '_program_list_cache') and self._program_list_cache is not None:
            return self._program_list_cache
        
        try:
            if not os.path.exists(PROGRAM_LIST_JSON_FILE):
                logger.warning(f"⚠️ Program list JSON file not found: {PROGRAM_LIST_JSON_FILE}")
                return None
            
            with open(PROGRAM_LIST_JSON_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # The JSON structure has 'fields' and 'rows' keys
            rows = data.get('rows', [])
            
            logger.info(f"✅ Loaded {len(rows)} programs from JSON file")
            
            # Cache for future calls
            self._program_list_cache = rows
            return rows
            
        except json.JSONDecodeError as e:
            logger.error(f"❌ Error decoding program list JSON: {e}")
            return None
        except Exception as e:
            logger.error(f"❌ Error loading program list JSON: {e}")
            traceback.print_exc()
            return None

    def _strip_html_tags(self, text: str) -> str:
        """Remove HTML tags from text content (useful for eligibility field)."""
        if not text:
            return text
        # Remove HTML tags
        clean = re.sub(r'<[^>]+>', '', text)
        # Replace common HTML entities
        clean = clean.replace('&nbsp;', ' ')
        clean = clean.replace('&amp;', '&')
        clean = clean.replace('&lt;', '<')
        clean = clean.replace('&gt;', '>')
        clean = clean.replace('\\r\\n', '\n')
        clean = clean.replace('\\n', '\n')
        # Remove extra whitespace
        clean = re.sub(r'\s+', ' ', clean).strip()
        return clean

    def query_programs_from_json(
        self,
        program_names: List[str],
        intent: str
    ) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
        """
        Query program information directly from the JSON file instead of database.
        
        This provides a faster alternative to SQL queries for program-specific intents:
        - Fee Details - Domestic Program Fee
        - Fee Details - International Program Fee
        - Fee Details - Foreign Category Fee
        - Eligibility Criteria - Program Specific
        
        Args:
            program_names: List of program short names (sShortName) to filter by
            intent: L2 intent type to determine which fields to return
            
        Returns:
            Tuple of (list of result dicts matching SQL output format, error message if any)
        """
        logger.info(f"\n⏱️ [JSON QUERY START] {time.strftime('%H:%M:%S')}")
        logger.info(f"📋 Intent: {intent}")
        logger.info(f"📋 Programs to query: {len(program_names)} programs")
        
        # GRANULAR LOG: Log programs being queried from JSON
        logger.info(f"\n📋 [JSON QUERY - PROGRAMS TO SEARCH]")
        for i, prog in enumerate(program_names, 1):
            logger.info(f"   └─ {i}. {prog}")
        
        start_time = time.time()
        
        # Load the JSON data
        rows = self._load_program_list_json()
        if rows is None:
            return None, "Failed to load program list JSON file"
        
        logger.info(f"   └─ JSON file loaded: {len(rows)} total program rows")
        
        # Filter rows by program short names
        program_names_set = set(program_names)  # For O(1) lookup
        matching_rows = [
            row for row in rows 
            if row.get('sShortName') in program_names_set
        ]
        
        logger.info(f"🔍 Found {len(matching_rows)} matching program entries in JSON")
        
        # GRANULAR LOG: Log matching rows found
        logger.info(f"\n📋 [JSON QUERY - MATCHING ROWS]")
        for i, row in enumerate(matching_rows[:10], 1):
            logger.info(f"   └─ {i}. {row.get('sShortName', 'N/A')} - {row.get('sFullName', 'N/A')[:50]}...")
        if len(matching_rows) > 10:
            logger.info(f"   └─ ... and {len(matching_rows) - 10} more rows")
        
        if not matching_rows:
            logger.info(f"   └─ No matching rows found in JSON")
            return [], None
        
        # Format results based on intent (matching SQL query output format)
        results = []
        seen_programs = set()  # For deduplication (to match DISTINCT in SQL)
        
        for row in matching_rows:
            short_name = row.get('sShortName', '')
            
            # Skip if already seen (for DISTINCT behavior)
            if short_name in seen_programs:
                continue
            seen_programs.add(short_name)
            
            if intent == "Fee Details - Domestic Program Fee":
                result = {
                    "ProgramCode": short_name,
                    "ProgramName": row.get('sFullName', ''),
                    "FeeDomestic": row.get('sFeeNS', ''),
                    "Duration": row.get('sDuration', ''),
                    "Institute": row.get('sInstlName', ''),
                    "Campus": row.get('sCampusName', '')
                }
                
            elif intent == "Fee Details - International Program Fee":
                result = {
                    "ProgramCode": short_name,
                    "ProgramName": row.get('sFullName', ''),
                    "FeeInternational": row.get('sFeeSponsor', ''),
                    "Duration": row.get('sDuration', ''),
                    "Institute": row.get('sInstlName', ''),
                    "Campus": row.get('sCampusName', '')
                }
                
            elif intent == "Fee Details - Foreign Category Fee":
                result = {
                    "ProgramCode": short_name,
                    "ProgramName": row.get('sFullName', ''),
                    "FeeForeignCategory": row.get('sFeeSponsor', ''),
                    "FeeNonSponsored": row.get('sFeeNS', ''),
                    "Duration": row.get('sDuration', ''),
                    "Institute": row.get('sInstlName', ''),
                    "Campus": row.get('sCampusName', '')
                }
                
            elif intent == "Eligibility Criteria - Program Specific":
                # Clean HTML tags from eligibility field
                eligibility = self._strip_html_tags(row.get('sEligibility', ''))
                result = {
                    "ProgramCode": short_name,
                    "ProgramName": row.get('sFullName', ''),
                    "Eligibility": eligibility,
                    "Duration": row.get('sDuration', ''),
                    "Institute": row.get('sInstlName', ''),
                    "Discipline": row.get('FirstDiscipline', '')
                }
            else:
                # Unsupported intent for JSON query
                logger.warning(f"⚠️ Intent '{intent}' not supported for JSON query")
                return None, f"Intent '{intent}' is not supported for JSON-based queries. Use database queries for this intent."
            
            results.append(result)
        
        # Sort by ProgramCode for consistent output
        results.sort(key=lambda x: x.get('ProgramCode', ''))
        
        duration = time.time() - start_time
        logger.info(f"✅ JSON query completed in {duration:.4f}s")
        logger.info(f"📊 Results: {len(results)} unique programs")
        
        # GRANULAR LOG: Log extracted data from JSON
        logger.info(f"\n📋 [JSON QUERY - EXTRACTED DATA]")
        logger.info(f"   └─ Intent: {intent}")
        logger.info(f"   └─ Total Results: {len(results)}")
        for i, result in enumerate(results[:5], 1):
            logger.info(f"   └─ Result {i}:")
            for key, value in result.items():
                value_preview = str(value)[:80] + "..." if len(str(value)) > 80 else str(value)
                logger.info(f"      └─ {key}: {value_preview}")
        if len(results) > 5:
            logger.info(f"   └─ ... and {len(results) - 5} more results")
        
        return results, None

    # ========================================================================
    # NEW: LLM-BASED PARAMETER EXTRACTION + NORMALIZATION
    # ========================================================================

    def extract_and_normalize_with_llm(
        self,
        user_query: str,
        thread_id: str,
        intent: str
    ) -> Tuple[Optional[QueryParameters], str]:
        """
        Extract query parameters AND normalize program names using LLM in one call
        
        Args:
            user_query: User's natural language question
            thread_id: Thread ID for fetching available program names
            intent: L2 intent type (e.g., "Fee Details - Domestic Program Fee")
            
        Returns:
            Tuple of (QueryParameters object with normalized program names, error message if any)
        """
        logger.info(f"\n⏱️ [LLM EXTRACTION + NORMALIZATION START] {time.strftime('%H:%M:%S')}")
        logger.info(f"📝 User Query: '{user_query}'")
        logger.info(f"🎯 Intent: {intent}")
        
        start_time = time.time()
        
        # Determine if program names are needed based on intent
        needs_programs = intent in [
            "Fee Details - Domestic Program Fee",
            "Fee Details - International Program Fee",
            "Fee Details - Foreign Category Fee",
            "Eligibility Criteria - Program Specific",
        ]
        
        # Get available program names only if needed
        available_programs = []
        available_programs_str = ""
        
        if needs_programs:
            available_programs = self.filter_programs_by_keywords(user_query, max_programs=50)
            
            if not available_programs:
                logger.warning("⚠️ No program names available for normalization")
                available_programs_str = "No programs available"
            else:
                # OPTIMIZED: Format programs in COMPACT comma-separated format to save tokens
                # Instead of newlines, use compact format
                available_programs_str = ", ".join([f"'{prog}'" for prog in available_programs])
                logger.info(f"📚 Loaded {len(available_programs)} programs for normalization")
                
                # GRANULAR LOG: Log all available programs provided to LLM
                logger.info(f"\n📋 [AVAILABLE PROGRAMS FOR LLM NORMALIZATION]")
                logger.info(f"   └─ Total Programs: {len(available_programs)}")
                for i, prog in enumerate(available_programs, 1):
                    logger.info(f"   └─ {i}. {prog}")
        else:
            logger.info(f"⏭️ Skipping program names (Intent: {intent})")
        
        # Build prompt based on intent type
        if intent == "Application Status":
            prompt = f"""Extract structured parameters from the user's query about application status.

        USER QUERY: {user_query}
        INTENT: {intent}

        INSTRUCTIONS:
        1. Extract email address if present (keep ORIGINAL case - do NOT convert to lowercase)
        2. Extract form/application number if present (integer only)
        3. NO program names needed for application status queries
        4. Provide brief reasoning

        OUTPUT FORMAT (JSON):
        {{
            "intent": "{intent}",
            "email": "user@example.com" or null,
            "form_number": 12345 or null,
            "name": null,
            "normalized_program_names": null,
            "reasoning": "Extracted email and/or form number for application status lookup"
        }}
        """

        else:
            # Program-based queries - OPTIMIZED prompt to reduce tokens
            programs_section = f"""
    AVAILABLE PROGRAMS (comma-separated list of {len(available_programs)} programs):
    {available_programs_str}

    """ if needs_programs else ""
            
            prompt = f"""Extract parameters and normalize program names to EXACT database matches.

    USER QUERY: "{user_query}"
    INTENT: {intent}

    {programs_section}TASK:
    1. Match user's program/course mention to EXACT names from the AVAILABLE PROGRAMS list above
    2. For "MBA" → return ALL MBA programs; for "B.Tech CS" → return matching B.Tech Computer Science
    3. Extract email/form/name if present (usually not needed for program queries)

    EXAMPLES:
    - "MBA fee" → Match all MBA programs from list
    - "B.Tech CS eligibility" → Match "B.Tech. in Computer Science"
    - "MBA interview dates" → Match all MBA programs from list

    Return JSON with: intent, email, form_number, name, normalized_program_names (exact names only), reasoning"""
        
        # GRANULAR LOG: Log the complete LLM prompt
        logger.info(f"\n{'='*80}")
        logger.info(f"📋 [LLM PARAMETER EXTRACTION PROMPT]")
        logger.info(f"{'='*80}")
        logger.info(f"{prompt}")
        logger.info(f"{'='*80}\n")

        try:
            api_start = time.time()
            
            # INCREASED: Boost max_completion_tokens to handle structured output + reasoning
            response = self.client.beta.chat.completions.parse(
                model=self.model_deployment,
                messages=[
                    {
                        "role": "system",
                        "content": "Extract parameters and normalize program names to EXACT database values. Be concise."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                response_format=QueryParameters,
                max_completion_tokens=1500  # INCREASED from 1000 to 3000 to handle reasoning + structured output
            )
            
            api_duration = time.time() - api_start
            logger.info(f"⏱️ [LLM EXTRACTION + NORMALIZATION END] Duration: {api_duration:.2f}s")
            
            if response.choices[0].message.parsed:
                params = response.choices[0].message.parsed
                
                logger.info(f"\n{'='*80}")
                logger.info(f"🎯 EXTRACTED & NORMALIZED PARAMETERS")
                logger.info(f"{'='*80}")
                logger.info(f"Intent: {params.intent}")
                logger.info(f"Email: {params.email}")
                logger.info(f"Form Number: {params.form_number}")
                logger.info(f"Name: {params.name}")
                logger.info(f"Normalized Program Names: {params.normalized_program_names}")
                logger.info(f"Reasoning: {params.reasoning}")
                logger.info(f"{'='*80}\n")
                
                # Validate that returned program names are actually in database
                if params.normalized_program_names and available_programs:
                    valid_programs = [p for p in params.normalized_program_names if p in available_programs]
                    if len(valid_programs) != len(params.normalized_program_names):
                        logger.info(f"⚠️ LLM returned invalid program names, filtered to valid only")
                        params.normalized_program_names = valid_programs
                
                return params, None
            else:
                return None, "No structured output from LLM"
                
        except Exception as e:
            duration = time.time() - start_time
            logger.info(f"❌ LLM extraction error: {str(e)}")
            logger.info(f"⏱️ Duration: {duration:.2f}s")
            traceback.print_exc()
            return None, f"Error extracting parameters: {str(e)}"


    # ========================================================================
    # NEW: STATIC SQL QUERY BUILDER
    # ========================================================================

    def build_static_query(self, params: QueryParameters) -> Tuple[Optional[Any], Optional[str]]:
        """
        Build a static parameterized SQL query from LLM-extracted and normalized parameters
        
        Args:
            params: Extracted and normalized query parameters from LLM
            
        Returns:
            Tuple of (SQLAlchemy statement object, error message if any)
        """
        logger.info(f"⏱️ [STATIC QUERY BUILD START]")
        intent = params.intent
        
        # Get query template
        template = QUERY_REGISTRY.get(intent)
        if not template:
            return None, f"Unsupported intent: {intent}"
        
        # Build parameters for query
        query_params = {}
        
        # Handle program-based queries (programs already normalized by LLM)
        if "programs" in (template.required_params + template.optional_params):
            if params.normalized_program_names:
                query_params["programs"] = params.normalized_program_names
                logger.info(f"📋 Using LLM-normalized programs: {params.normalized_program_names}")
            elif "programs" in template.required_params:
                return None, "No valid program names provided"
            else:
                query_params["programs"] = ["NONE"]  # Placeholder for optional
        
        # Handle application status and interview dates queries - UPDATED
        if intent in ["Application Status", "Interview Dates"]:  # ✅ ADDED "Interview Dates"
            # At least one identifier required for Application Status
            # Email is optional for Interview Dates (will show all if no email)
            if intent == "Application Status" and not (params.email or params.form_number):
                return None, "Application Status requires email or form number"
            
            query_params["email"] = params.email
            if intent == "Application Status":
                query_params["form_no"] = params.form_number
        
        try:
            # Build SQLAlchemy statement with bound parameters
            stmt = text(template.sql)
            
            # Bind parameters with expanding for IN clauses
            if "programs" in query_params:
                stmt = stmt.bindparams(bindparam("programs", value=query_params["programs"], expanding=True))
            if "email" in query_params:
                stmt = stmt.bindparams(bindparam("email", value=query_params["email"]))
            if "form_no" in query_params:
                stmt = stmt.bindparams(bindparam("form_no", value=query_params["form_no"]))
            
            logger.info(f"✅ Static query built successfully")
            logger.info(f"📊 Intent: {intent}")
            logger.info(f"📊 Parameters: {query_params}")
            
            return stmt, None
            
        except Exception as e:
            logger.info(f"❌ Error building query: {str(e)}")
            traceback.print_exc()
            return None, f"Error building query: {str(e)}"



    # ========================================================================
    # NEW: UNIFIED QUERY PIPELINE (Called by services.py)
    # ========================================================================
    def query_and_format(
        self,
        user_query: str,
        thread_id: str = None,
        intent: str = None,
        email: str = None,
        skip_llm: bool = True,
        use_json_as_db: bool = True  # NEW: Use JSON file instead of database for program queries
    ) -> str:

        """
        MAIN PIPELINE: LLM extraction+normalization → Build static SQL/JSON Query → Execute
        
        Args:
            user_query: User's natural language question
            thread_id: Conversation thread ID (required for program normalization)
            intent: L2 intent type (e.g., "Fee Details - Domestic Program Fee")
            skip_llm: If True, bypass LLM extraction and use filtered programs directly (FASTER)
            use_json_as_db: If True, use local JSON file for program queries instead of database.
                           This is much faster (~0.01s vs ~2-3s) but only works for:
                           - Fee Details (Domestic/International/Foreign)
                           - Eligibility Criteria
                           User-specific queries (Application Status, Interview Dates) still use database.
            
        Returns:
            Formatted context string for main agent
        """
        logger.info(f"\n{'='*80}")
        logger.info(f"🔄 HYBRID SQL PIPELINE (LLM Extract+Normalize → {'JSON Query' if use_json_as_db else 'Static SQL'})")
        logger.info(f"   Intent: {intent}")
        logger.info(f"   Query: '{user_query[:50]}...'" if len(user_query) > 50 else f"   Query: '{user_query}'")
        logger.info(f"   Mode: {'JSON (Local File)' if use_json_as_db else 'Database (Fabric SQL)'}")
        logger.info(f"{'='*80}")
        
        if not thread_id:
            thread_id = "default"
        
        if not intent:
            return "[ERROR] Intent is required for SQL query service"
        
        total_start = time.time()
        llm_extraction_duration = 0
        query_build_duration = 0
        sql_execution_duration = 0
        format_duration = 0
        
        # =====================================================================
        # Step 1: Extract parameters AND normalize program names with LLM
        # =====================================================================
        logger.info(f"\n📍 SQL STEP 1: LLM Parameter Extraction + Normalization")
        logger.info(f"⏱️  [LLM EXTRACTION START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        llm_start = time.time()
        #### =====================================================================================================
        # OPTIMIZATION: Skip LLM extraction for Interview Dates when email is provided
        # NEW OPTIMIZATION: Skip LLM extraction entirely when skip_llm=True
        if skip_llm:
            logger.info(f"   ⚡ OPTIMIZATION MODE: Bypassing LLM extraction entirely")

            # Determine if program names are needed based on intent
            needs_programs = intent in [
                "Fee Details - Domestic Program Fee",
                "Fee Details - International Program Fee", 
                "Fee Details - Foreign Category Fee",
                "Eligibility Criteria - Program Specific"
            ]

            if needs_programs:
                # Use keyword filtering to get relevant programs
                logger.info(f"   🔍 Filtering programs using keywords from query...")
                filtered_programs = self.filter_programs_by_keywords(user_query, max_programs=50)

                if not filtered_programs:
                    return "ERROR: No matching programs found for the query. Please refine your search."

                # Create QueryParameters directly without LLM
                params = QueryParameters(
                    email=email,
                    form_number=None,
                    name=None,
                    normalized_program_names=filtered_programs,
                    intent=intent,
                    reasoning=f"Direct keyword-based program match - {len(filtered_programs)} programs selected"
                )

                logger.info(f"   ✅ Filtered {len(filtered_programs)} programs")
                logger.info(f"   📋 Sample: {filtered_programs[:3]}..." if len(filtered_programs) > 3 else f"   📋 Programs: {filtered_programs}")

            elif intent == "Interview Dates":
                # For Interview Dates - email is optional
                params = QueryParameters(
                    email=email if email else None,
                    form_number=None,
                    name=None,
                    normalized_program_names=None,
                    intent=intent,
                    reasoning="Interview Dates query" + (" with email filter" if email else " - all interviews")
                )
                logger.info(f"   ✅ Interview Dates configured" + (f" with email: {email}" if email else " (all interviews)"))

            elif intent == "Application Status":
                # For Application Status - email is required
                if not email:
                    return "ERROR: Application Status requires email address or form number."

                params = QueryParameters(
                    email=email,
                    form_number=None,
                    name=None,
                    normalized_program_names=None,
                    intent=intent,
                    reasoning="Application status query with provided email"
                )
                logger.info(f"   ✅ Application Status configured with email: {email}")

            else:
                return f"ERROR: Intent '{intent}' cannot skip LLM extraction. Requires LLM for parameter understanding."

            error = None
            llm_extraction_duration = time.time() - llm_start
            logger.info(f"⏱️  [LLM BYPASSED] Duration: {llm_extraction_duration:.2f}s | Time saved: ~3-5s ⚡")

       # FALLBACK: Use LLM extraction (existing logic)
        elif intent == "Interview Dates" and email:
            logger.info(f"   ⏭️ Skipping LLM extraction - using API-provided email: {email}")
            params = QueryParameters(
                email=email,
                form_number=None,
                name=None,
                normalized_program_names=None,
                intent=intent,
                reasoning="Email provided via API for Interview Dates query"
            )
            error = None
            llm_extraction_duration = time.time() - llm_start
            logger.info(f"⏱️  [LLM EXTRACTION END] Duration: {llm_extraction_duration:.2f}s (skipped)")
        else:
            # Use full LLM extraction
            params, error = self.extract_and_normalize_with_llm(user_query, thread_id, intent)
            llm_extraction_duration = time.time() - llm_start        
        #### =====================================================================================================

        ### UNCOMMENT BELOW TO ENABLE LLM EXTRACTION (IF skip_llm=False)
        # ## =====================================================================================================
        # if intent == "Interview Dates" and email:
        #     logger.info(f"   ⏭️ Skipping LLM extraction - using API-provided email: {email}")
        #     # Create minimal params object without LLM call
        #     params = QueryParameters(
        #         email=email,
        #         form_number=None,
        #         name=None,
        #         normalized_program_names=None,
        #         intent=intent,
        #         reasoning="Email provided via API for Interview Dates query"
        #     )
        #     error = None
        #     llm_extraction_duration = time.time() - llm_start
        #     logger.info(f"⏱️  [LLM EXTRACTION END] Duration: {llm_extraction_duration:.2f}s (skipped)")
        # else:
        #     params, error = self.extract_and_normalize_with_llm(user_query, thread_id, intent)
        #     llm_extraction_duration = time.time() - llm_start
        #     logger.info(f"⏱️  [LLM EXTRACTION END] Duration: {llm_extraction_duration:.2f}s")
        ## =====================================================================================================
            
            # OVERRIDE: If email is provided in API request, use it instead of LLM extraction
            if email and params:
                logger.info(f"   📧 Overriding LLM-extracted email with API-provided: {email}")
                params.email = email
        
        if error or not params:
            return f"""[PARAMETER EXTRACTION FAILED]
    Reason: {error}

    Unable to understand the query. Please provide:
    - Email address, form number, or name for application status
    - Program/course name for fee, eligibility, or interview queries"""
        
        # =====================================================================
        # Step 2 & 3: Build and Execute Query (JSON or SQL based on use_json_as_db)
        # =====================================================================
        
        # Determine if this intent supports JSON-based queries
        json_supported_intents = [
            "Fee Details - Domestic Program Fee",
            "Fee Details - International Program Fee", 
            "Fee Details - Foreign Category Fee",
            "Eligibility Criteria - Program Specific"
        ]
        # ## =====================================================================================================
        # Use JSON query if enabled AND intent is supported AND we have program names
        if use_json_as_db and intent in json_supported_intents and params.normalized_program_names:
            logger.info(f"\n📍 STEP 2-3: JSON Query (Bypassing Database)")
            logger.info(f"⏱️  [JSON QUERY START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            exec_start = time.time()
            
            results, error = self.query_programs_from_json(
                program_names=params.normalized_program_names,
                intent=intent
            )
            
            sql_execution_duration = time.time() - exec_start
            query_build_duration = 0  # No separate build step for JSON
            logger.info(f"⏱️  [JSON QUERY END] Duration: {sql_execution_duration:.4f}s | Rows: {len(results) if results else 0}")
            
            if error:
                # Fallback to database if JSON query fails
                logger.warning(f"⚠️ JSON query failed, falling back to database: {error}")
                use_json_as_db = False  # Reset to use database
        # ## =====================================================================================================





        # ## =====================================================================================================
        # # If you want to remove the JSON functionality, comment out the above code block and remove the if line below and then 
        # # correct the indentation of the code below
        # Use traditional SQL query (either as primary or fallback)
        if not use_json_as_db or intent not in json_supported_intents or not params.normalized_program_names:
            # Step 2: Build static SQL query
            logger.info(f"\n📍 SQL STEP 2: Building Static SQL Query")
            logger.info(f"⏱️  [QUERY BUILD START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            build_start = time.time()
            
            stmt, error = self.build_static_query(params)
            query_build_duration = time.time() - build_start
            logger.info(f"⏱️  [QUERY BUILD END] Duration: {query_build_duration:.2f}s")
            
            # FIXED: Check if stmt is None instead of using "not stmt"
            if error or stmt is None:
                return f"""[QUERY BUILD FAILED]
    Reason: {error}

    Please provide valid:
    - Program names (we support B.Tech, MBA, M.Tech, etc.)
    - Email, form number, or name for application queries"""
            
            # Step 3: Execute static SQL query
            logger.info(f"\n📍 SQL STEP 3: Executing SQL Query")
            logger.info(f"⏱️  [SQL EXECUTION START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
            exec_start = time.time()
            
            results, error = self.execute_static_query(stmt)
            sql_execution_duration = time.time() - exec_start
            logger.info(f"⏱️  [SQL EXECUTION END] Duration: {sql_execution_duration:.2f}s | Rows: {len(results) if results else 0}")
        # ## =====================================================================================================
        if error:
            return f"""[DATABASE QUERY ERROR]
    The database query failed:
    {error}

    Please try again or contact support."""
        
        # =====================================================================
        # Step 4: Format results for agent
        # =====================================================================
        logger.info(f"\n📍 SQL STEP 4: Formatting Results")
        logger.info(f"⏱️  [FORMAT START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
        format_start = time.time()
        
        formatted_context = self._format_results_for_agent(
            results=results,
            user_query=user_query,
            intent=params.intent
        )
        format_duration = time.time() - format_start
        logger.info(f"⏱️  [FORMAT END] Duration: {format_duration:.2f}s")
        
        # =====================================================================
        # Summary
        # =====================================================================
        total_duration = time.time() - total_start
        logger.info(f"\n{'='*80}")
        logger.info(f"⏱️  [SQL PIPELINE COMPLETE] Total: {total_duration:.2f}s")
        logger.info(f"   └─ LLM Extraction:    {llm_extraction_duration:.2f}s ({(llm_extraction_duration/total_duration*100):.1f}%)")
        logger.info(f"   └─ Query Build:       {query_build_duration:.2f}s ({(query_build_duration/total_duration*100):.1f}%)")
        logger.info(f"   └─ SQL Execution:     {sql_execution_duration:.2f}s ({(sql_execution_duration/total_duration*100):.1f}%)")
        logger.info(f"   └─ Result Format:     {format_duration:.2f}s ({(format_duration/total_duration*100):.1f}%)")
        logger.info(f"{'='*80}\n")
        
        return formatted_context


    def execute_static_query(self, stmt: Any) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
        """Execute static parameterized SQL query"""
        logger.info(f"\n⏱️ [SQL EXECUTION START]")
        
        if not self.engine:
            return None, "Database connection not available"
        
        start_time = time.time()
        
        try:
            with self.engine.connect() as conn:
                result = conn.execute(stmt)
                
                rows = result.fetchall()
                columns = result.keys()
                
                results = []
                for row in rows:
                    row_dict = {}
                    for idx, col in enumerate(columns):
                        value = row[idx]
                        if hasattr(value, 'isoformat'):
                            value = value.isoformat()
                        row_dict[col] = value
                    results.append(row_dict)
            
            duration = time.time() - start_time
            logger.info(f"✅ SQL Execution Successful")
            logger.info(f"⏱️ Duration: {duration:.2f}s")
            logger.info(f"📊 Rows Retrieved: {len(results)}")
            
            return results, None
            
        except SQLAlchemyError as e:
            duration = time.time() - start_time
            error_msg = f"SQL execution error: {str(e)}"
            logger.info(f"❌ {error_msg}")
            logger.info(f"⏱️ Duration: {duration:.2f}s")
            traceback.print_exc()
            return None, error_msg


    def _format_results_for_agent(
        self,
        results: List[Dict[str, Any]],
        user_query: str,
        intent: str
    ) -> str:
        """Format SQL results into context string for main agent"""
        
        if not results or len(results) == 0:
            return f"""[DATABASE SEARCH RESULTS]

Query: {user_query}
Intent: {intent}

No records found matching the provided criteria.

Please inform the user that:
1. No matching records were found
2. They should verify their input (email, form number, program name)
3. They can contact the admissions office for assistance"""
        
        context = f"""[DATABASE SEARCH RESULTS]

Query: {user_query}
Intent: {intent}
Records Found: {len(results)}

---

"""
        
        for idx, record in enumerate(results, 1):
            context += f"\n=== Record {idx} ===\n\n"
            
            for key, value in record.items():
                display_value = value if value is not None else "Not provided"
                field_name = self._format_field_name(key)
                context += f"**{field_name}**: {display_value}\n"
            
            context += "\n"
        
        context += f"""---

**Instructions for Response:**
1. Use the above database records to answer the user's question
2. Present information clearly and professionally
3. DO NOT mention SQL, databases, or technical details
4. If multiple records, explain each one
5. Be helpful and concise"""
        
        return context


    @staticmethod
    def _format_field_name(field_name: str) -> str:
        """Convert database field names to readable format"""
        field_mapping = {
            "FormNumber": "Form Number",
            "FullName": "Full Name",
            "Email": "Email",
            "Course": "Course",
            "Institute": "Institute",
            "ApplicationStage": "Application Stage",
            "ProgramCode": "Program Code",
            "ProgramName": "Program Name",
            "FeeDomestic": "Fee (Domestic Students)",
            "FeeInternational": "Fee (International Students)",
            "FeeForeignCategory": "Fee (Foreign Category)",
            "FeeNonSponsored": "Fee (Non-Sponsored)",
            "Duration": "Duration",
            "Eligibility": "Eligibility Criteria",
            "Campus": "Campus",
            "Discipline": "Discipline",
            # UPDATED: Interview Dates fields (new schema)
            "InterviewDate": "Interview Date",
            "InterviewTime": "Interview Time",
            "Venue": "Interview Venue",
            "Remarks": "Additional Information",
            "IsOnlineInterview": "Online Interview",
        }
        return field_mapping.get(field_name, field_name)


    def health_check(self) -> Dict[str, Any]:
        """Check database connection health"""
        if not self.engine:
            return {"status": "error", "message": "Database connection not initialized"}
        
        try:
            with self.engine.connect() as conn:
                conn.exec_driver_sql("SELECT 1")
            
            # Check if program names file exists
            program_names_status = "not cached"
            if os.path.exists(PROGRAM_NAMES_FILE):
                try:
                    with open(PROGRAM_NAMES_FILE, 'r') as f:
                        data = json.load(f)
                        program_names_status = f"cached ({data.get('program_count', 0)} programs, updated: {data.get('last_updated', 'unknown')})"
                except:
                    program_names_status = "cache file corrupted"
            
            return {
                "status": "ok",
                "mode": "hybrid (LLM extraction+normalization + static SQL)",
                "database": self.fabric_database,
                "server": self.fabric_server,
                "program_names_cache": program_names_status,
                "supported_intents": list(QUERY_REGISTRY.keys()),
                "message": "Database connection healthy"
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}


    # ========================================================================
    # KEEP EXISTING PROFILE EXTRACTION (UNCHANGED)
    # ========================================================================
    
    def extract_user_profile_at_login(
        self,
        user_identifier: str,
        identifier_type: str = "email"
    ) -> Dict[str, Any]:
        """Extract complete user profile at login for future personalization"""
        if not self.engine:
            logger.warning("❌ Database engine not available")
            return {"error": "Database connection not available"}
        
        logger.info(f"\n{'='*80}")
        logger.info(f"🔍 EXTRACTING USER PROFILE AT LOGIN")
        logger.info(f"{'='*80}")
        logger.info(f"Identifier: {user_identifier}")
        logger.info(f"Type: {identifier_type}")
        
        start_time = time.time()
        
        try:
            form_numbers = self._get_form_numbers(user_identifier, identifier_type)
            
            if not form_numbers:
                logger.info(f"❌ No applications found for {user_identifier}")
                return {
                    "error": "No applications found",
                    "identifier": user_identifier,
                    "extraction_timestamp": datetime.now().isoformat()
                }
            
            logger.info(f"✅ Found {len(form_numbers)} application(s): {form_numbers}")
            
            primary_form_no = form_numbers[0]
            
            user_profile = {
                "form_numbers": form_numbers,
                "primary_form_number": primary_form_no,
                "extraction_timestamp": datetime.now().isoformat(),
                "identifier": user_identifier,
                "identifier_type": identifier_type
            }
            
            with self.engine.connect() as conn:
                logger.info(f"📋 Extracting application details...")
                user_profile["application_details"] = self._extract_application_details(conn, primary_form_no)
                
                logger.info(f"🎓 Extracting UG marks...")
                user_profile["ug_marks"] = self._extract_ug_marks(conn, primary_form_no)
                
                logger.info(f"🎓 Extracting PG marks...")
                user_profile["pg_marks"] = self._extract_pg_marks(conn, primary_form_no)
                
                logger.info(f"🎓 Extracting M.Phil marks...")
                user_profile["mphil_marks"] = self._extract_mphil_marks(conn, primary_form_no)
                
                logger.info(f"📚 Extracting Class XII subject marks...")
                user_profile["class_xii_marks"] = self._extract_class_xii_marks(conn, primary_form_no)
                
                logger.info(f"📅 Extracting interview schedule...")
                user_profile["interview_schedule"] = self._extract_interview_schedule(conn, user_profile["application_details"])
                
                logger.info(f"🏫 Extracting applied program details...")
                user_profile["applied_programs"] = self._extract_applied_program_details(conn, user_profile["application_details"])
            
            duration = time.time() - start_time
            logger.info(f"\n✅ User profile extracted successfully in {duration:.2f}s")
            logger.info(f"{'='*80}\n")
            
            
            return user_profile
            
        except Exception as e:
            duration = time.time() - start_time
            logger.info(f"❌ Error extracting user profile: {str(e)}")
            logger.info(f"Duration: {duration:.2f}s")
            traceback.print_exc()
            return {
                "error": str(e),
                "identifier": user_identifier,
                "extraction_timestamp": datetime.now().isoformat()
            }


    def _get_form_numbers(self, user_identifier: str, identifier_type: str) -> List[int]:
        """Get all form numbers for a user"""
        try:
            with self.engine.connect() as conn:
                if identifier_type == "email":
                    query = "SELECT iFormNo FROM dbo.vwAI_FormApplicationDetails WHERE sEmail = ?"
                    result = conn.exec_driver_sql(query, (user_identifier,))
                elif identifier_type == "form_number":
                    return [int(user_identifier)]
                elif identifier_type == "name":
                    query = "SELECT iFormNo FROM dbo.vwAI_FormApplicationDetails WHERE LOWER(sFirstName) LIKE ?"
                    result = conn.exec_driver_sql(query, (f"%{user_identifier.lower()}%",))
                else:
                    return []
                
                return [row[0] for row in result if row[0]]
        except Exception as e:
            logger.info(f"Error getting form numbers: {e}")
            return []


    def _extract_application_details(self, conn, form_no: int) -> Dict[str, Any]:
        """Extract application details"""
        query = "SELECT * FROM dbo.vwAI_FormApplicationDetails WHERE iFormNo = ?"
        result = conn.exec_driver_sql(query, (form_no,))
        row = result.fetchone()
        
        if not row:
            return {}
        
        columns = result.keys()
        return {col: row[idx] for idx, col in enumerate(columns)}


    def _extract_ug_marks(self, conn, form_no: int) -> Dict[str, Any]:
        """Extract UG marks - returns first record as dict"""
        query = "SELECT * FROM vwAI_UGMarks WHERE iFormNo = ?"
        try:
            result = conn.exec_driver_sql(query, (form_no,))
            row = result.fetchone()  # Get first row only
            
            if not row:
                return {}
            
            columns = result.keys()
            return {col: row[idx] for idx, col in enumerate(columns)}
        except Exception as e:
            logger.info(f"⚠️ Could not fetch UG marks: {e}")
            return {}


    def _extract_pg_marks(self, conn, form_no: int) -> Dict[str, Any]:
        """Extract PG marks - returns first record as dict"""
        query = "SELECT * FROM vwAI_PGMarks WHERE iFormNo = ?"
        try:
            result = conn.exec_driver_sql(query, (form_no,))
            row = result.fetchone()  # Get first row only
            
            if not row:
                return {}
            
            columns = result.keys()
            return {col: row[idx] for idx, col in enumerate(columns)}
        except Exception as e:
            logger.info(f"⚠️ Could not fetch PG marks: {e}")
            return {}


    def _extract_mphil_marks(self, conn, form_no: int) -> Dict[str, Any]:
        """Extract M.Phil marks - returns first record as dict"""
        query = "SELECT * FROM vwAI_MphilMarks WHERE iFormNo = ?"
        try:
            result = conn.exec_driver_sql(query, (form_no,))
            row = result.fetchone()  # Get first row only
            
            if not row:
                return {}
            
            columns = result.keys()
            return {col: row[idx] for idx, col in enumerate(columns)}
        except Exception as e:
            logger.info(f"⚠️ Could not fetch M.Phil marks: {e}")
            return {}


    def _extract_class_xii_marks(self, conn, form_no: int) -> Dict[str, Any]:
        """Extract Class XII marks - returns first record as dict"""
        query = "SELECT * FROM vwAI_XIISubjectMark WHERE iFormNo = ?"
        try:
            result = conn.exec_driver_sql(query, (form_no,))
            row = result.fetchone()  # Get first row only
            
            if not row:
                return {}
            
            columns = result.keys()
            return {col: row[idx] for idx, col in enumerate(columns)}
        except Exception as e:
            logger.info(f"⚠️ Could not fetch Class XII marks: {e}")
            return {}


    def _extract_interview_schedule(self, conn, app_details: Dict) -> Dict[str, Any]:
        """Extract interview schedule - returns first record as dict"""
        if not app_details or not app_details.get("CourseShortName"):
            return {}
        
        query = "SELECT * FROM vwAI_interviewdates WHERE Coursecd = ?"
        try:
            result = conn.exec_driver_sql(query, (app_details.get("CourseShortName"),))
            row = result.fetchone()  # Get first row only
            
            if not row:
                return {}
            
            columns = result.keys()
            return {col: row[idx] for idx, col in enumerate(columns)}
        except Exception as e:
            logger.info(f"⚠️ Could not fetch interview schedule: {e}")
            return {}


    def _extract_applied_program_details(self, conn, app_details: Dict) -> Dict[str, Any]:
        """Extract program details"""
        if not app_details or not app_details.get("CourseShortName"):
            return {}
        
        query = "SELECT * FROM vwAI_ProgramList WHERE sShortName = ? OR sFullName = ?"
        try:
            result = conn.exec_driver_sql(
                query, 
                (app_details.get("CourseShortName"), app_details.get("CourseShortName"))
            )
            row = result.fetchone()
            if not row:
                return {}
            columns = result.keys()
            return {col: row[idx] for idx, col in enumerate(columns)}
        except Exception as e:
            logger.info(f"⚠️ Could not fetch program details: {e}")
            return {}


# =============================================================================
# TEST SCRIPT (UNCHANGED)
# =============================================================================

def test_extract_user_profile_at_login():
    """Test script for extract_user_profile_at_login() function"""
    print("="*80)
    print("🧪 TESTING extract_user_profile_at_login() FUNCTION")
    print("="*80)

    # Initialize the SQL Query Service
    service = SQLQueryService(
        azure_endpoint=os.getenv("AZURE_INTENT_ENDPOINT"),
        azure_api_key=os.getenv("AZURE_INTENT_API_KEY"),
        model_deployment=os.getenv("AZURE_INTENT_MODEL_DEPLOYMENT"),
        api_version=os.getenv("AZURE_INTENT_API_VERSION"),
        fabric_client_id=os.getenv("FABRIC_CLIENT_ID"),
        fabric_client_secret=os.getenv("FABRIC_CLIENT_SECRET"),
        fabric_server=os.getenv("FABRIC_SERVER"),
        fabric_database=os.getenv("FABRIC_DATABASE")
    )

    # Test cases
    test_cases = [
        {
            "name": "Test 1: Extract by Email",
            "user_identifier": "GUPTA.AKSHI080701@GMAIL.COM",
            "identifier_type": "email"
        },
        {
            "name": "Test 2: Extract by Form Number",
            "user_identifier": "12687348",
            "identifier_type": "form_number"
        },
        {
            "name": "Test 3: Extract by Name",
            "user_identifier": "AKSHI GUPTA",
            "identifier_type": "name"
        },
        {
            "name": "Test 4: Non-existent Email",
            "user_identifier": "nonexistent@example.com",
            "identifier_type": "email"
        }
    ]

    # Run tests
    results = []
    for test_case in test_cases:
        logger.info(f"{'='*80}")
        logger.info(f"📋 {test_case['name']}")
        logger.info(f"{'='*80}")
        logger.info(f"Identifier: {test_case['user_identifier']}")
        logger.info(f"Type: {test_case['identifier_type']}")

        # Execute the function
        result = service.extract_user_profile_at_login(
            user_identifier=test_case['user_identifier'],
            identifier_type=test_case['identifier_type']
        )

        # Store result
        results.append({
            "test_name": test_case['name'],
            "result": result
        })

        # Print result summary
        logger.info(f"{'='*80}")
        logger.info(f"📊 RESULT SUMMARY")
        logger.info(f"{'='*80}")

        if "error" in result:
            logger.info(f"❌ Error: {result['error']}")
        else:
            logger.info(f"✅ Success!")
            logger.info(f"   - Form Numbers: {result.get('form_numbers', 'N/A')}")
            logger.info(f"   - Primary Form: {result.get('primary_form_number', 'N/A')}")
            logger.info(f"   - Extraction Time: {result.get('extraction_timestamp', 'N/A')}")

            # Print extracted data summary
            if result.get('application_details'):
                logger.info(f"   - Application Details: ✅ Extracted")
            if result.get('ug_marks'):
                logger.info(f"   - UG Marks: ✅ Extracted ({len(result['ug_marks'])} records)")
            if result.get('pg_marks'):
                logger.info(f"   - PG Marks: ✅ Extracted ({len(result['pg_marks'])} records)")
            if result.get('mphil_marks'):
                logger.info(f"   - M.Phil Marks: ✅ Extracted ({len(result['mphil_marks'])} records)")
            if result.get('class_xii_marks'):
                logger.info(f"   - Class XII Marks: ✅ Extracted ({len(result['class_xii_marks'])} records)")
            if result.get('interview_schedule'):
                logger.info(f"   - Interview Schedule: ✅ Extracted ({len(result['interview_schedule'])} records)")
            if result.get('applied_programs'):
                logger.info(f"   - Applied Programs: ✅ Extracted")
            print(results)

        logger.info(f"{'='*80}")

    # Final summary
    logger.info(f"{'='*80}")
    logger.info(f"🎯 FINAL TEST SUMMARY")
    logger.info(f"{'='*80}")
    logger.info(f"Total Tests Run: {len(test_cases)}")

    success_count = sum(1 for r in results if "error" not in r["result"])
    error_count = len(results) - success_count

    logger.info(f"✅ Successful: {success_count}")
    logger.info(f"❌ Failed/Error: {error_count}")
    logger.info(f"{'='*80}")

    return results


# =============================================================================
# MAIN EXECUTION BLOCK
# =============================================================================

if __name__ == "__main__":

    # Initialize service
    service = SQLQueryService(
        azure_endpoint=os.getenv("AZURE_INTENT_ENDPOINT"),
        azure_api_key=os.getenv("AZURE_INTENT_API_KEY"),
        model_deployment=os.getenv("AZURE_INTENT_MODEL_DEPLOYMENT"),
        api_version=os.getenv("AZURE_INTENT_API_VERSION"),
        fabric_client_id=os.getenv("FABRIC_CLIENT_ID"),
        fabric_client_secret=os.getenv("FABRIC_CLIENT_SECRET"),
        fabric_server=os.getenv("FABRIC_SERVER"),
        fabric_database=os.getenv("FABRIC_DATABASE")
    )

    test_results = test_extract_user_profile_at_login()







































# Old COde




# """
# SQL Query Service - Generate and execute SQL queries using Azure OpenAI
# With per-thread caching of program names for performance
# """

# import os
# import time
# from typing import Dict, Any, Optional, List, Tuple
# from openai import AzureOpenAI
# import traceback
# from urllib.parse import quote_plus
# from sqlalchemy import create_engine, text
# from sqlalchemy.exc import SQLAlchemyError
# from dotenv import load_dotenv
# from datetime import datetime

# load_dotenv()


# class SQLQueryService:
#     """Generate and execute SQL queries using Azure OpenAI (same model as intent classifier)"""

#     def __init__(
#         self,
#         azure_endpoint: str,
#         azure_api_key: str,
#         model_deployment: str,
#         api_version: str,
#         fabric_client_id: str = None,
#         fabric_client_secret: str = None,
#         fabric_server: str = None,
#         fabric_database: str = None
#     ):
#         """Initialize SQL Query Service"""
#         # Initialize Azure OpenAI client for SQL generation
#         self.client = AzureOpenAI(
#             azure_endpoint=azure_endpoint,
#             api_key=azure_api_key,
#             api_version=api_version
#         )
#         self.model_deployment = model_deployment

#         # Get Fabric credentials
#         self.fabric_client_id = fabric_client_id or os.getenv("FABRIC_CLIENT_ID")
#         self.fabric_client_secret = fabric_client_secret or os.getenv("FABRIC_CLIENT_SECRET")
#         self.fabric_server = fabric_server or os.getenv("FABRIC_SERVER")
#         self.fabric_database = fabric_database or os.getenv("FABRIC_DATABASE")

#         # Initialize SQLAlchemy engine
#         self.engine = None
#         self._initialize_database_connection()

#         # NEW: Thread-level cache for program names
#         self.program_names_cache: Dict[str, List[str]] = {}
        
#         logger.info(f"✅ SQL Query Service initialized with {model_deployment}")

#     def _initialize_database_connection(self):
#         """Initialize Fabric SQL Database connection using Service Principal authentication"""
#         try:
#             driver = "{ODBC Driver 18 for SQL Server}"

#             odbc = (
#                 f"Driver={driver};"
#                 f"Server=tcp:{self.fabric_server},1433;"
#                 f"Database={self.fabric_database};"
#                 "Authentication=ActiveDirectoryServicePrincipal;"
#                 f"Uid={self.fabric_client_id};"
#                 f"Pwd={self.fabric_client_secret};"
#                 "Encrypt=yes;"
#                 "TrustServerCertificate=no;"
#                 "Connection Timeout=30;"
#             )

#             self.engine = create_engine(
#                 f"mssql+pyodbc:///?odbc_connect={quote_plus(odbc)}",
#                 connect_args={"fast_executemany": True},
#                 echo=False
#             )

#             logger.info(f"✅ Fabric SQL Database connection initialized")
#             logger.info(f"   Server: {self.fabric_server}")
#             logger.info(f"   Database: {self.fabric_database}")
#         except Exception as e:
#             logger.info(f"❌ Failed to initialize database connection: {str(e)}")
#             traceback.print_exc()
#             self.engine = None

#     def get_or_fetch_program_names(self, thread_id: str) -> List[str]:
#         """
#         Get program names from cache or fetch from database
        
#         Args:
#             thread_id: Conversation thread ID
            
#         Returns:
#             List of program names (cached or freshly fetched)
#         """
#         # Check if already cached for this thread
#         if thread_id in self.program_names_cache:
#             logger.info(f"✅ Using cached program names for thread {thread_id[:8]}...")
#             return self.program_names_cache[thread_id]
        
#         # Not in cache - fetch from database
#         logger.info(f"🔄 Fetching program names from database for thread {thread_id[:8]}...")
#         program_names = self._fetch_program_names_from_db()
        
#         # Cache for this thread
#         if program_names:
#             self.program_names_cache[thread_id] = program_names
#             logger.info(f"✅ Cached {len(program_names)} program names for thread {thread_id[:8]}...")
        
#         return program_names

#     def clear_thread_cache(self, thread_id: str):
#         """
#         Clear cached program names for a specific thread
#         Call this when thread is closed/deleted
        
#         Args:
#             thread_id: Conversation thread ID to clear
#         """
#         if thread_id in self.program_names_cache:
#             del self.program_names_cache[thread_id]
#             logger.info(f"🗑️ Cleared program names cache for thread {thread_id[:8]}...")

#     def _fetch_program_names_from_db(self) -> List[str]:
#         """
#         Internal method to fetch program names from database
#         Should only be called by get_or_fetch_program_names()
#         """
#         if not self.engine:
#             print("❌ Database engine not available")
#             return []
        
#         try:
#             start_time = time.time()
            
#             query = """
#             SELECT DISTINCT 
#                 sShortName
#             FROM vwAI_ProgramList 
#             WHERE sShortName IS NOT NULL
#                 AND sShortName != ''
#             ORDER BY sShortName
#             """
            
#             with self.engine.connect() as conn:
#                 result = conn.exec_driver_sql(query)
                
#                 program_names = []
#                 for row in result:
#                     if row[0]:
#                         program_names.append(row[0].strip())
                
#                 duration = time.time() - start_time
                
#                 # Show breakdown by category
#                 if program_names:
#                     btech = [p for p in program_names if 'B.Tech' in p or 'B Tech' in p]
#                     mba = [p for p in program_names if 'MBA' in p]
#                     mtech = [p for p in program_names if 'M.Tech' in p or 'M Tech' in p]
#                     other = [p for p in program_names if p not in btech + mba + mtech]
                    
#                     logger.info(f"✅ Fetched {len(program_names)} program names in {duration:.2f}s")
#                     logger.info(f"   B.Tech: {len(btech)}, MBA: {len(mba)}, M.Tech: {len(mtech)}, Other: {len(other)}")
                
#                 return program_names
                
#         except Exception as e:
#             logger.info(f"❌ Error fetching program names: {e}")
#             traceback.print_exc()
#             return []

#     def generate_sql_query(
#         self,
#         user_query: str,
#         extracted_entities: Optional[Dict[str, str]] = None,
#         thread_id: str = None,
#         intent: str = None  # NEW: Intent type to determine if program names needed
#     ) -> Tuple[Optional[str], str]:
#         """
#         Generate SQL query with optional program name context
        
#         Args:
#             user_query: User's question
#             extracted_entities: Extracted entities (email, name, form_number, course)
#             thread_id: Conversation thread ID (for caching)
#             intent: Intent type (e.g., "Fee Details", "Application Status")
#         """
#         logger.info(f"\n⏱️ [SQL GENERATION START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
#         logger.info(f"📝 User Query: '{user_query}'")
#         logger.info(f"🎯 Intent: {intent}")

#         if extracted_entities:
#             logger.info(f"🔍 Extracted Entities: {extracted_entities}")

#         start_time = time.time()
        
#         # NEW: Only fetch program names for program-related queries
#         # Skip for APPLICATION_STATUS (uses email/form number, not programs)
#         available_programs = []
        
#         program_related_intents = [
#             "Fee Details",
#             "Admission Details", 
#             "Eligibility Criteria"
#         ]
        
#         if intent in program_related_intents and thread_id:
#             available_programs = self.get_or_fetch_program_names(thread_id)
#             logger.info(f"✅ Including {len(available_programs)} program names in prompt")
#         else:
#             logger.info(f"⏭️ Skipping program names (Intent: {intent})")
        
#         # Build prompt with or without program names
#         prompt = self._build_sql_generation_prompt(
#             user_query, 
#             extracted_entities, 
#             available_programs if available_programs else None
#         )

#         try:
#             # Call Azure OpenAI
#             api_start = time.time()
#             logger.info(f"⏱️ [SQL API CALL START] Using {self.model_deployment}")

#             response = self.client.responses.create(
#                 model=self.model_deployment,
#                 input=[
#                     {
#                         "role": "developer",
#                         "content": """You are an expert SQL query generator for university admissions database.
# Generate SAFE, READ-ONLY SQL queries. Use exact program names from the provided list when available.
# Always respond with valid JSON."""
#                     },
#                     {
#                         "role": "user",
#                         "content": prompt
#                     }
#                 ],
#                 max_output_tokens=800,
#                 text={
#                     "format": {"type": "json_object"},
#                     "verbosity": "low"
#                 },
#                 reasoning={
#                     "effort": "minimal"
#                 }
#             )

#             api_duration = time.time() - api_start
#             logger.info(f"⏱️ [SQL API CALL END] Duration: {api_duration:.2f}s")

#             if response.output_text:
#                 import json
#                 result = json.loads(response.output_text.strip())
#                 sql_query = result.get("sql_query", None)
#                 reasoning = result.get("reasoning", "SQL query generated")

#                 total_duration = time.time() - start_time
#                 logger.info(f"\n{'='*80}")
#                 logger.info(f"🎯 SQL QUERY GENERATION RESULTS")
#                 logger.info(f"{'='*80}")
#                 logger.info(f"Generated SQL:")
#                 logger.info(f"{sql_query}")
#                 logger.info(f"\nReasoning: {reasoning}")
#                 logger.info(f"Duration: {total_duration:.2f}s")
#                 logger.info(f"{'='*80}\n")

#                 return sql_query, reasoning
#             else:
#                 logger.info(f"❌ No response from SQL generation API")
#                 return None, "No response from API"

#         except Exception as e:
#             duration = time.time() - start_time
#             logger.info(f"❌ SQL generation error: {str(e)}")
#             logger.info(f"⏱️ [SQL GENERATION ERROR] Duration: {duration:.2f}s")
#             traceback.print_exc()
#             return None, f"Error generating SQL: {str(e)}"

#     def execute_sql_query(self, sql_query: str) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
#         """Execute SQL query against the Fabric SQL Database"""
#         logger.info(f"\n⏱️ [SQL EXECUTION START] {time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d}")
#         logger.info(f"📝 Executing SQL Query:")
#         logger.info(f"{'─'*80}")
#         print(sql_query)
#         logger.info(f"{'─'*80}")

#         if not self.engine:
#             return None, "Database connection not available"

#         start_time = time.time()

#         try:
#             with self.engine.connect() as conn:
#                 result = conn.exec_driver_sql(sql_query)

#                 rows = result.fetchall()
#                 columns = result.keys()
                
#                 results = []
#                 for row in rows:
#                     row_dict = {}
#                     for idx, col in enumerate(columns):
#                         value = row[idx]
#                         if hasattr(value, 'isoformat'):
#                             value = value.isoformat()
#                         row_dict[col] = value
#                     results.append(row_dict)

#             duration = time.time() - start_time
#             logger.info(f"\n✅ SQL Execution Successful")
#             logger.info(f"⏱️ [SQL EXECUTION END] Duration: {duration:.2f}s")
#             logger.info(f"📊 Rows Retrieved: {len(results)}")

#             return results, None

#         except SQLAlchemyError as e:
#             duration = time.time() - start_time
#             error_msg = f"SQL execution error: {str(e)}"
#             logger.info(f"❌ {error_msg}")
#             logger.info(f"⏱️ [SQL EXECUTION ERROR] Duration: {duration:.2f}s")
#             traceback.print_exc()
#             return None, error_msg
#         except Exception as e:
#             duration = time.time() - start_time
#             error_msg = f"Unexpected error: {str(e)}"
#             logger.info(f"❌ {error_msg}")
#             logger.info(f"⏱️ [SQL EXECUTION ERROR] Duration: {duration:.2f}s")
#             traceback.print_exc()
#             return None, error_msg

#     def query_and_format(
#         self,
#         user_query: str,
#         extracted_entities: Optional[Dict[str, str]] = None,
#         thread_id: str = None,  # NEW parameter
#         intent: str = None  # NEW parameter
#     ) -> str:
#         """
#         Generate SQL, execute it, and format results for the main agent
        
#         Args:
#             user_query: User's original question
#             extracted_entities: Extracted entities from intent classification
#             thread_id: Conversation thread ID (for caching program names)
#             intent: Intent type (to determine if program names needed)
#         """
#         logger.info(f"\n{'='*80}")
#         logger.info(f"🔄 SQL QUERY & RETRIEVAL PIPELINE")
#         logger.info(f"{'='*80}")

#         total_start = time.time()

#         # Step 1: Generate SQL query with thread-aware caching
#         sql_query, reasoning = self.generate_sql_query(
#             user_query, 
#             extracted_entities,
#             thread_id=thread_id,
#             intent=intent
#         )

#         if not sql_query:
#             return f"""[DATABASE QUERY FAILED]
# Reason: {reasoning}

# Unable to generate SQL query for the user's question. Please ask the user to provide more specific information such as:
# - Email address
# - Form number / Application number
# - Full name
# - Course applied for"""

#         # Step 2: Execute SQL query
#         results, error = self.execute_sql_query(sql_query)

#         if error:
#             return f"""[DATABASE QUERY ERROR]
# The database query failed with the following error:
# {error}

# Please inform the user that there was a technical issue retrieving their information.
# Suggest they contact the admissions office directly or try again later."""

#         # Step 3: Format results for agent
#         formatted_context = self._format_results_for_agent(
#             results=results,
#             user_query=user_query,
#             sql_query=sql_query
#         )

#         total_duration = time.time() - total_start
#         logger.info(f"\n{'='*80}")
#         logger.info(f"⏱️ [SQL PIPELINE END] Total Duration: {total_duration:.2f}s")
#         logger.info(f"{'='*80}\n")

#         return formatted_context

#     def _build_sql_generation_prompt(
#         self,
#         user_query: str,
#         extracted_entities: Optional[Dict[str, str]],
#         available_programs: List[str] = None
#     ) -> str:
#         """Build minimal SQL generation prompt - let LLM match programs"""

#         entities_str = ""
#         if extracted_entities:
#             entities_str = "\n=== ENTITIES ===\n" + "\n".join(f"{k}: {v}" for k, v in extracted_entities.items() if v)

#         # Compact program list
#         programs_section = ""
#         if available_programs:
#             # Show programs in compact comma-separated format to save tokens
#             programs_section = f"\n=== AVAILABLE PROGRAMS ({len(available_programs)}) ===\n"
#             programs_section += ", ".join(f"'{p}'" for p in available_programs)

#         prompt = f"""Generate SQL query for: "{user_query}"{entities_str}{programs_section}

#     === SCHEMA ===
#     vwAI_ProgramList: iCourseId, sInstlName, sCampusName, sShortName, sFullName, FirstDiscipline, sEligibility, sDuration, sFeeNS, sFeeSponsor
#     dbo.vwAI_FormApplicationDetails: iFormNo, sFirstName, sEmail, CourseShortName, Institute, Stage

#     === RULES ===
#     1. SELECT only (no UPDATE/DELETE/INSERT)
#     2. For programs: Match user query to EXACT program names from list above
#     3. Use: WHERE sShortName = 'exact name 1' OR sShortName = 'exact name 2', ...
#     4. For applications: Filter by sEmail or iFormNo
#     5. Include fee columns for fee queries, eligibility for eligibility queries
#     6. TOP 20 for programs, TOP 5 for applications
#     7. DO NOT filter by Active or bAdmissionOpen

#     === OUTPUT ===
#     {{"sql_query": "SELECT ... WHERE sShortName = ...", "reasoning": "matched programs: ..."}}"""

#         return prompt



#     def _format_results_for_agent(
#         self,
#         results: List[Dict[str, Any]],
#         user_query: str,
#         sql_query: str
#     ) -> str:
#         """Format SQL results into context string for main agent"""

#         if not results or len(results) == 0:
#             return f"""[DATABASE SEARCH RESULTS]

# Query: {user_query}

# No records found matching the provided criteria.

# Please inform the user that:
# 1. No application/program was found with the provided information
# 2. They should verify the details (email, form number, course name, or filters)
# 3. They can contact the admissions office for assistance"""

#         # Build formatted context
#         context = f"""[DATABASE SEARCH RESULTS]

# Query: {user_query}
# Records Found: {len(results)}

# ---

# """

#         # Format each result
#         for idx, record in enumerate(results, 1):
#             context += f"\n=== Record {idx} ===\n\n"

#             for key, value in record.items():
#                 display_value = value if value is not None else "Not provided"
#                 field_name = self._format_field_name(key)
#                 context += f"**{field_name}**: {display_value}\n"

#             context += "\n"

#         # Add instructions for agent
#         context += f"""---

# **Instructions for Response:**
# 1. Use the above database records to answer the user's question
# 2. Present information in a clear, user-friendly format
# 3. Be professional and helpful
# 4. Do NOT mention SQL queries or technical database details
# 5. If multiple records found, explain each one clearly"""

#         return context

#     @staticmethod
#     def _format_field_name(field_name: str) -> str:
#         """Convert database field names to readable format"""
#         field_mapping = {
#             "iFormNo": "Form Number",
#             "sFirstName": "First Name",
#             "sEmail": "Email",
#             "CourseShortName": "Course",
#             "Institute": "Institute",
#             "Stage": "Application Stage",
#             "iCourseId": "Course ID",
#             "sInstlName": "Institute Name",
#             "sCampusName": "Campus",
#             "sShortName": "Course Short Name",
#             "sFullName": "Course Full Name",
#             "sDuration": "Duration",
#             "sFeeNS": "Fee (Non-Sponsored)",
#             "sFeeSponsor": "Fee (Sponsored)",
#             "sEligibility": "Eligibility",
#         }
#         return field_mapping.get(field_name, field_name)

#     def health_check(self) -> Dict[str, Any]:
#         """Check database connection health"""
#         if not self.engine:
#             return {"status": "error", "message": "Database connection not initialized"}

#         try:
#             with self.engine.connect() as conn:
#                 conn.exec_driver_sql("SELECT 1")

#             return {
#                 "status": "ok",
#                 "database": self.fabric_database,
#                 "server": self.fabric_server,
#                 "cached_threads": len(self.program_names_cache),
#                 "message": "Database connection healthy"
#             }
#         except Exception as e:
#             return {"status": "error", "message": str(e)}
        

#     def extract_user_profile_at_login(
#         self,
#         user_identifier: str,
#         identifier_type: str = "email"
#     ) -> Dict[str, Any]:
#         """
#         Extract complete user profile at login for future personalization
        
#         Args:
#             user_identifier: Email, form number, or name
#             identifier_type: Type of identifier - "email", "form_number", or "name"
        
#         Returns:
#             Dictionary containing all user data organized by category:
#             {
#                 "application_details": {...},
#                 "ug_marks": [...],
#                 "pg_marks": [...],
#                 "mphil_marks": [...],
#                 "class_xii_marks": [...],
#                 "interview_schedule": [...],
#                 "applied_programs": [...],
#                 "extraction_timestamp": "...",
#                 "form_number": "..."
#             }
#         """
#         if not self.engine:
#             print("❌ Database engine not available")
#             return {"error": "Database connection not available"}
        
#         logger.info(f"\n{'='*80}")
#         logger.info(f"🔍 EXTRACTING USER PROFILE AT LOGIN")
#         logger.info(f"{'='*80}")
#         logger.info(f"Identifier: {user_identifier}")
#         logger.info(f"Type: {identifier_type}")
        
#         start_time = time.time()
        
#         try:
#             # Step 1: Get form number(s) based on identifier
#             form_numbers = self._get_form_numbers(user_identifier, identifier_type)
            
#             if not form_numbers:
#                 logger.info(f"❌ No applications found for {user_identifier}")
#                 return {
#                     "error": "No applications found",
#                     "identifier": user_identifier,
#                     "extraction_timestamp": datetime.now().isoformat()
#                 }
            
#             logger.info(f"✅ Found {len(form_numbers)} application(s): {form_numbers}")
            
#             # Use primary form number for profile
#             primary_form_no = form_numbers[0]
            
#             # Step 2: Extract all data
#             user_profile = {
#                 "form_numbers": form_numbers,
#                 "primary_form_number": primary_form_no,
#                 "extraction_timestamp": datetime.now().isoformat(),
#                 "identifier": user_identifier,
#                 "identifier_type": identifier_type
#             }
            
#             # Extract from each table
#             with self.engine.connect() as conn:
#                 # 2.1: Application Details
#                 logger.info(f"📋 Extracting application details...")
#                 user_profile["application_details"] = self._extract_application_details(conn, primary_form_no)
                
#                 # 2.2: UG Marks
#                 logger.info(f"🎓 Extracting UG marks...")
#                 user_profile["ug_marks"] = self._extract_ug_marks(conn, primary_form_no)
                
#                 # 2.3: PG Marks
#                 logger.info(f"🎓 Extracting PG marks...")
#                 user_profile["pg_marks"] = self._extract_pg_marks(conn, primary_form_no)
                
#                 # 2.4: M.Phil Marks
#                 logger.info(f"🎓 Extracting M.Phil marks...")
#                 user_profile["mphil_marks"] = self._extract_mphil_marks(conn, primary_form_no)
                
#                 # 2.5: Class XII Subject Marks
#                 logger.info(f"📚 Extracting Class XII subject marks...")
#                 user_profile["class_xii_marks"] = self._extract_class_xii_marks(conn, primary_form_no)
                
#                 # 2.6: Interview Schedule
#                 logger.info(f"📅 Extracting interview schedule...")
#                 user_profile["interview_schedule"] = self._extract_interview_schedule(conn, user_profile["application_details"])
                
#                 # 2.7: Applied Program Details
#                 logger.info(f"🏫 Extracting applied program details...")
#                 user_profile["applied_programs"] = self._extract_applied_program_details(conn, user_profile["application_details"])
            
#             duration = time.time() - start_time
#             logger.info(f"\n✅ User profile extracted successfully in {duration:.2f}s")
#             logger.info(f"{'='*80}\n")
            
#             return user_profile
            
#         except Exception as e:
#             duration = time.time() - start_time
#             logger.info(f"❌ Error extracting user profile: {str(e)}")
#             logger.info(f"Duration: {duration:.2f}s")
#             traceback.print_exc()
#             return {
#                 "error": str(e),
#                 "identifier": user_identifier,
#                 "extraction_timestamp": datetime.now().isoformat()
#             }


#     def _get_form_numbers(self, user_identifier: str, identifier_type: str) -> List[int]:
#         """Get all form numbers for a user"""
#         try:
#             with self.engine.connect() as conn:
#                 if identifier_type == "email":
#                     query = "SELECT iFormNo FROM dbo.vwAI_FormApplicationDetails WHERE sEmail = ?"
#                     result = conn.exec_driver_sql(query, (user_identifier,))
#                 elif identifier_type == "form_number":
#                     return [int(user_identifier)]
#                 elif identifier_type == "name":
#                     query = "SELECT iFormNo FROM dbo.vwAI_FormApplicationDetails WHERE LOWER(sFirstName) LIKE ?"
#                     result = conn.exec_driver_sql(query, (f"%{user_identifier.lower()}%",))
#                 else:
#                     return []
                
#                 return [row[0] for row in result if row[0]]
#         except Exception as e:
#             logger.info(f"Error getting form numbers: {e}")
#             return []


#     def _extract_application_details(self, conn, form_no: int) -> Dict[str, Any]:
#         """Extract application details - using SELECT * to avoid column name issues"""
#         query = """
#         SELECT * 
#         FROM dbo.vwAI_FormApplicationDetails
#         WHERE iFormNo = ?
#         """
#         result = conn.exec_driver_sql(query, (form_no,))
#         row = result.fetchone()
        
#         if not row:
#             return {}
        
#         columns = result.keys()
#         return {col: row[idx] for idx, col in enumerate(columns)}


#     def _extract_ug_marks(self, conn, form_no: int) -> List[Dict[str, Any]]:
#         """Extract UG marks"""
#         query = "SELECT * FROM vwAI_UGMarks WHERE iFormNo = ?"
#         try:
#             result = conn.exec_driver_sql(query, (form_no,))
#             marks = []
#             columns = result.keys()
#             for row in result:
#                 marks.append({col: row[idx] for idx, col in enumerate(columns)})
#             return marks
#         except Exception as e:
#             logger.info(f"⚠️ Could not fetch UG marks: {e}")
#             return []


#     def _extract_pg_marks(self, conn, form_no: int) -> List[Dict[str, Any]]:
#         """Extract PG marks"""
#         query = "SELECT * FROM vwAI_PGMarks WHERE iFormNo = ?"
#         try:
#             result = conn.exec_driver_sql(query, (form_no,))
#             marks = []
#             columns = result.keys()
#             for row in result:
#                 marks.append({col: row[idx] for idx, col in enumerate(columns)})
#             return marks
#         except Exception as e:
#             logger.info(f"⚠️ Could not fetch PG marks: {e}")
#             return []


#     def _extract_mphil_marks(self, conn, form_no: int) -> List[Dict[str, Any]]:
#         """Extract M.Phil marks"""
#         query = "SELECT * FROM vwAI_MphilMarks WHERE iFormNo = ?"
#         try:
#             result = conn.exec_driver_sql(query, (form_no,))
#             marks = []
#             columns = result.keys()
#             for row in result:
#                 marks.append({col: row[idx] for idx, col in enumerate(columns)})
#             return marks
#         except Exception as e:
#             logger.info(f"⚠️ Could not fetch M.Phil marks: {e}")
#             return []


#     def _extract_class_xii_marks(self, conn, form_no: int) -> List[Dict[str, Any]]:
#         """Extract Class XII subject marks"""
#         query = "SELECT * FROM vwAI_XIISubjectMark WHERE iFormNo = ?"
#         try:
#             result = conn.exec_driver_sql(query, (form_no,))
#             marks = []
#             columns = result.keys()
#             for row in result:
#                 marks.append({col: row[idx] for idx, col in enumerate(columns)})
#             return marks
#         except Exception as e:
#             logger.info(f"⚠️ Could not fetch Class XII marks: {e}")
#             return []


#     def _extract_interview_schedule(self, conn, app_details: Dict) -> List[Dict[str, Any]]:
#         """Extract interview schedule"""
#         if not app_details or not app_details.get("CourseShortName"):
#             return []
        
#         query = "SELECT * FROM vwAI_interviewdates WHERE Coursecd = ?"
#         try:
#             result = conn.exec_driver_sql(query, (app_details.get("CourseShortName"),))
#             interviews = []
#             columns = result.keys()
#             for row in result:
#                 interviews.append({col: row[idx] for idx, col in enumerate(columns)})
#             return interviews
#         except Exception as e:
#             logger.info(f"⚠️ Could not fetch interview schedule: {e}")
#             return []


#     def _extract_applied_program_details(self, conn, app_details: Dict) -> Dict[str, Any]:
#         """Extract program details"""
#         if not app_details or not app_details.get("CourseShortName"):
#             return {}
        
#         query = "SELECT * FROM vwAI_ProgramList WHERE sShortName = ? OR sFullName = ?"
#         try:
#             result = conn.exec_driver_sql(
#                 query, 
#                 (app_details.get("CourseShortName"), app_details.get("CourseShortName"))
#             )
#             row = result.fetchone()
#             if not row:
#                 return {}
#             columns = result.keys()
#             return {col: row[idx] for idx, col in enumerate(columns)}
#         except Exception as e:
#             logger.info(f"⚠️ Could not fetch program details: {e}")
#             return {}



# if __name__ == "__main__":
#     """Test the user profile extraction functionality"""
    
#     print("\n" + "="*80)
#     print("TESTING USER PROFILE EXTRACTION")
#     print("="*80 + "\n")
    
#         # Initialize SQL Query Service
#     service = None
#     try:
#         fabric_client_id = os.getenv("FABRIC_CLIENT_ID")
#         fabric_client_secret = os.getenv("FABRIC_CLIENT_SECRET")
#         fabric_server = os.getenv("FABRIC_SERVER")
#         fabric_database = os.getenv("FABRIC_DATABASE")
        
#         if all([fabric_client_id, fabric_client_secret, fabric_server, fabric_database]):
#             service = SQLQueryService(
#                 azure_endpoint=os.getenv("AZURE_INTENT_ENDPOINT"),
#                 azure_api_key=os.getenv("AZURE_INTENT_API_KEY"),
#                 model_deployment=os.getenv("AZURE_INTENT_MODEL_DEPLOYMENT"),
#                 api_version=os.getenv("AZURE_INTENT_API_VERSION"),
#                 fabric_client_id=fabric_client_id,
#                 fabric_client_secret=fabric_client_secret,
#                 fabric_server=fabric_server,
#                 fabric_database=fabric_database
#             )
#             logger.info(f"✅ SQL Query Service initialized")
#         else:
#             logger.info(f"⚠️ SQL Query Service not initialized - Missing Fabric credentials")
#     except Exception as e:
#         logger.info(f"⚠️ SQL Query Service initialization failed: {str(e)}")
#         service = None
    
    
#     # Test with email
#     test_email = "VRINDAGARG154@GMAIL.COM"  # Replace with real email
#     logger.info(f"Testing profile extraction for: {test_email}\n")
    
#     profile = service.extract_user_profile_at_login(
#         user_identifier=test_email,
#         identifier_type="email"
#     )
    
#     # Display results
#     if "error" in profile:
#         logger.info(f"❌ Error: {profile['error']}")
#     else:
#         print("\n✅ Profile extracted successfully!")
#         logger.info(f"\nForm Number: {profile.get('primary_form_number')}")
        
#         app = profile.get('application_details', {})
#         logger.info(f"Name: {app.get('sFirstName')} {app.get('sLastName')}")
#         logger.info(f"Course: {app.get('CourseShortName')}")
#         logger.info(f"Stage: {app.get('Stage')}")
        
#         logger.info(f"\nUG Semesters: {len(profile.get('ug_marks', []))}")
#         logger.info(f"PG Semesters: {len(profile.get('pg_marks', []))}")
#         logger.info(f"Class XII Subjects: {len(profile.get('class_xii_marks', []))}")
#         logger.info(f"Interviews: {len(profile.get('interview_schedule', []))}")
        
#         # Save to file
#         import json
#         with open('user_profile_test.json', 'w') as f:
#             json.dump(profile, f, indent=2, default=str)
#         print("\n💾 Profile saved to user_profile_test.json")
    
#     print("\n" + "="*80)
#     print("TEST COMPLETE")
#     print("="*80 + "\n")
