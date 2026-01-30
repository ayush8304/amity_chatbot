"""
Program Data Scheduler - Scheduled Auto-Refresh of Program List JSON

This module handles automatic synchronization of program data from 
the SQL database to the local JSON cache file.

Features:
- Scheduled refresh at configurable intervals (default: daily at 2 AM IST)
- Manual refresh capability via function call
- Graceful startup/shutdown handling
- Logging of refresh operations
"""

import os
import json
import time
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR
import traceback

# Configure logger
logger = logging.getLogger("amity_program_scheduler")
logger.setLevel(logging.INFO)
logger.propagate = False
if not any(isinstance(h, logging.StreamHandler) for h in logger.handlers):
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter("%(asctime)s - [SCHEDULER] %(message)s"))
    logger.addHandler(console_handler)

# Constants
PROGRAM_LIST_JSON_FILE = "data/program_list_amity.json"
PROGRAM_NAMES_FILE = "data/program_names.json"
# NOTE: CATEGORIZED_PROGRAMS_FILE is no longer used for program filtering.
# The filter_programs_by_keywords() function now uses LLM-based matching instead.
# Keeping this for backward compatibility and potential future use.
CATEGORIZED_PROGRAMS_FILE = "data/program_names_categorized.json"


class ProgramDataScheduler:
    """
    Scheduler for automatic refresh of program data from SQL database.
    
    This class manages a background scheduler that periodically fetches
    the latest program data from the Fabric SQL database and updates
    the local JSON cache files.
    """
    
    def __init__(
        self,
        refresh_hour: int = 2,
        refresh_minute: int = 0,
        timezone: str = "Asia/Kolkata"
    ):
        """
        Initialize the program data scheduler.
        
        Args:
            refresh_hour: Hour to run refresh (0-23, default: 2 AM)
            refresh_minute: Minute to run refresh (0-59, default: 0)
            timezone: Timezone for scheduling (default: Asia/Kolkata for IST)
        """
        self.refresh_hour = refresh_hour
        self.refresh_minute = refresh_minute
        self.timezone = timezone
        self.scheduler: Optional[BackgroundScheduler] = None
        self.sql_service = None
        self._is_running = False
        
        logger.info(f"📅 ProgramDataScheduler initialized")
        logger.info(f"   Scheduled refresh: {refresh_hour:02d}:{refresh_minute:02d} {timezone}")
    
    def _get_sql_service(self):
        """
        Lazy initialization of SQL Query Service.
        This avoids circular imports and ensures service is created when needed.
        """
        if self.sql_service is None:
            try:
                from services.sql_query_service import SQLQueryService
                
                self.sql_service = SQLQueryService(
                    azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
                    azure_api_key=os.getenv("AZURE_OPENAI_API_KEY"),
                    model_deployment=os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4.1"),
                    api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview"),
                    fabric_client_id=os.getenv("FABRIC_CLIENT_ID"),
                    fabric_client_secret=os.getenv("FABRIC_CLIENT_SECRET"),
                    fabric_server=os.getenv("FABRIC_SERVER"),
                    fabric_database=os.getenv("FABRIC_DATABASE")
                )
                logger.info("✅ SQL Query Service initialized for scheduler")
            except Exception as e:
                logger.error(f"❌ Failed to initialize SQL Query Service: {e}")
                traceback.print_exc()
                return None
        
        return self.sql_service
    
    # ========================================================================
    # NOTE: _update_categorized_programs is no longer actively used for filtering.
    # The filter_programs_by_keywords() function now uses LLM-based matching.
    # This function is kept for backward compatibility and is still called during
    # scheduled refreshes to keep the categorized file in sync with active programs.
    # ========================================================================
    def _update_categorized_programs(self, active_program_names: List[str]) -> bool:
        """
        Update program_names_categorized.json to only include programs 
        that exist in the active program list.
        
        NOTE: This file is no longer used for program filtering (LLM handles that now).
        This function is kept for backward compatibility.
        
        Args:
            active_program_names: List of active program sShortName values
            
        Returns:
            True if update was successful, False otherwise
        """
        import re
        
        logger.info("🔄 Updating categorized programs file...")
        
        try:
            # Load existing categorized structure (keeps category definitions and keywords)
            if not os.path.exists(CATEGORIZED_PROGRAMS_FILE):
                logger.warning(f"⚠️ Categorized file not found: {CATEGORIZED_PROGRAMS_FILE}")
                return False
            
            with open(CATEGORIZED_PROGRAMS_FILE, 'r', encoding='utf-8') as f:
                categorized_data = json.load(f)
            
            active_programs_set = set(active_program_names)
            original_total = 0
            filtered_total = 0
            removed_programs = []
            
            # Update each category's program list
            for category_name, category_data in categorized_data.get('categories', {}).items():
                if 'programs' in category_data:
                    original_programs = category_data['programs']
                    original_total += len(original_programs)
                    
                    # Filter to only include active programs
                    filtered_programs = [
                        prog for prog in original_programs 
                        if prog in active_programs_set
                    ]
                    
                    # Track removed programs for logging
                    removed = set(original_programs) - set(filtered_programs)
                    if removed:
                        removed_programs.extend([(category_name, p) for p in removed])
                    
                    category_data['programs'] = filtered_programs
                    filtered_total += len(filtered_programs)
            
            # Update metadata
            categorized_data['last_updated'] = datetime.now().isoformat()
            categorized_data['total_program_count'] = filtered_total
            categorized_data['synced_with_active_programs'] = True
            
            # Write updated file
            with open(CATEGORIZED_PROGRAMS_FILE, 'w', encoding='utf-8') as f:
                json.dump(categorized_data, f, indent=2, ensure_ascii=False)
            
            logger.info(f"✅ Updated {CATEGORIZED_PROGRAMS_FILE}")
            logger.info(f"   Programs: {original_total} → {filtered_total} (removed {original_total - filtered_total} inactive)")
            
            if removed_programs and len(removed_programs) <= 10:
                logger.info(f"   Removed: {[f'{cat}:{prog}' for cat, prog in removed_programs]}")
            elif removed_programs:
                logger.info(f"   Removed {len(removed_programs)} inactive programs (too many to list)")
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Failed to update categorized programs: {e}")
            traceback.print_exc()
            return False
    
    def refresh_program_list_json(self) -> Dict[str, Any]:
        """
        Fetch fresh program data from SQL database and update the JSON cache.
        
        This is the main refresh function that:
        1. Queries the vwAI_ProgramList view from Fabric SQL
        2. Updates the program_list_amity.json file
        3. Also updates program_names.json for normalization
        
        Returns:
            Dict with refresh status and statistics
        """
        logger.info(f"\n{'='*60}")
        logger.info(f"🔄 PROGRAM DATA REFRESH STARTED - {datetime.now().isoformat()}")
        logger.info(f"{'='*60}")
        
        start_time = time.time()
        result = {
            "success": False,
            "timestamp": datetime.now().isoformat(),
            "programs_fetched": 0,
            "duration_seconds": 0,
            "error": None
        }
        
        try:
            sql_service = self._get_sql_service()
            if sql_service is None or sql_service.engine is None:
                result["error"] = "Database connection not available"
                logger.error(f"❌ {result['error']}")
                return result
            
            # Query to fetch all program data (same structure as existing JSON)
            query = """
            SELECT 
                iCourseId,
                iInstId,
                iInstCourseCode,
                iCampusId,
                sCampusName,
                sInstlName,
                sInstURL,
                sShortName,
                sFullName,
                sCourseGroup,
                sType,
                sEligibility,
                CourseCd,
                sCourseCode,
                sDuration,
                sFeeNS,
                sFeeSponsor,
                FirstDiscipline,
                SecondDiscipline,
                sFullPartTime,
                sCourseStructure,
                iCourseInterviewId,
                Prequal,
                Active,
                bAdmissionOpen,
                badmissionclosed,
                sGenericName,
                isLateral,
                isLaptop,
                isInstSiteUpdated,
                FirstDownloadDate,
                CourseAspects
            FROM vwAI_ProgramList
            WHERE Active = 'Yes'
            ORDER BY sShortName
            """
            
            logger.info("📡 Fetching program data from database...")
            
            with sql_service.engine.connect() as conn:
                result_proxy = conn.exec_driver_sql(query)
                columns = result_proxy.keys()
                
                rows = []
                for row in result_proxy:
                    row_dict = {}
                    for i, col in enumerate(columns):
                        value = row[i]
                        # Convert to string for JSON compatibility
                        if value is None:
                            row_dict[col] = ""
                        elif isinstance(value, datetime):
                            row_dict[col] = value.isoformat()
                        else:
                            row_dict[col] = str(value) if not isinstance(value, str) else value
                    rows.append(row_dict)
            
            fetch_duration = time.time() - start_time
            logger.info(f"✅ Fetched {len(rows)} programs from database in {fetch_duration:.2f}s")
            
            if not rows:
                result["error"] = "No programs returned from database"
                logger.warning(f"⚠️ {result['error']}")
                return result
            
            # Build the JSON structure (matching existing format)
            fields = [
                {"key": str(i), "name": col, "tag": {"type": "string"}}
                for i, col in enumerate(columns)
            ]
            
            json_data = {
                "fields": fields,
                "rows": rows,
                "last_updated": datetime.now().isoformat(),
                "total_programs": len(rows)
            }
            
            # Ensure data directory exists
            os.makedirs(os.path.dirname(PROGRAM_LIST_JSON_FILE), exist_ok=True)
            
            # Write to JSON file
            with open(PROGRAM_LIST_JSON_FILE, 'w', encoding='utf-8') as f:
                json.dump(json_data, f, ensure_ascii=False)
            
            logger.info(f"💾 Updated {PROGRAM_LIST_JSON_FILE}")
            
            # Also update program_names.json for normalization
            program_names = list(set(row.get('sShortName', '') for row in rows if row.get('sShortName')))
            program_names.sort()
            program_full_names = {
                row.get('sShortName'): row.get('sFullName', '')
                for row in rows
                if row.get('sShortName')
            }
            
            names_data = {
                'last_updated': datetime.now().isoformat(),
                'program_count': len(program_names),
                'program_names': program_names,
                'program_full_names': program_full_names
            }
            
            with open(PROGRAM_NAMES_FILE, 'w', encoding='utf-8') as f:
                json.dump(names_data, f, indent=2, ensure_ascii=False)
            
            logger.info(f"💾 Updated {PROGRAM_NAMES_FILE} with {len(program_names)} program names")
            
            # Update categorized programs file to sync with active programs
            self._update_categorized_programs(program_names)
            
            # Clear the in-memory cache if exists
            if hasattr(sql_service, '_program_list_cache'):
                sql_service._program_list_cache = None
                logger.info("🧹 Cleared in-memory program list cache")
            
            duration = time.time() - start_time
            
            result["success"] = True
            result["programs_fetched"] = len(rows)
            result["program_names_count"] = len(program_names)
            result["duration_seconds"] = round(duration, 2)
            
            logger.info(f"\n{'='*60}")
            logger.info(f"✅ PROGRAM DATA REFRESH COMPLETED")
            logger.info(f"   Programs: {len(rows)}")
            logger.info(f"   Duration: {duration:.2f}s")
            logger.info(f"   Timestamp: {result['timestamp']}")
            logger.info(f"{'='*60}\n")
            
            return result
            
        except Exception as e:
            duration = time.time() - start_time
            result["error"] = str(e)
            result["duration_seconds"] = round(duration, 2)
            
            logger.error(f"❌ PROGRAM DATA REFRESH FAILED: {e}")
            traceback.print_exc()
            
            return result
    
    def _job_listener(self, event):
        """Listener for scheduler job events."""
        if event.exception:
            logger.error(f"❌ Scheduled refresh job failed: {event.exception}")
        else:
            logger.info(f"✅ Scheduled refresh job completed successfully")
    
    def start(self):
        """Start the background scheduler."""
        if self._is_running:
            logger.warning("⚠️ Scheduler is already running")
            return
        
        try:
            self.scheduler = BackgroundScheduler(timezone=self.timezone)
            
            # Add the refresh job with cron trigger
            self.scheduler.add_job(
                func=self.refresh_program_list_json,
                trigger=CronTrigger(
                    hour=self.refresh_hour,
                    minute=self.refresh_minute,
                    timezone=self.timezone
                ),
                id="program_data_refresh",
                name="Daily Program Data Refresh",
                replace_existing=True,
                misfire_grace_time=3600  # Allow 1 hour grace time for missed jobs
            )
            
            # Add event listener
            self.scheduler.add_listener(
                self._job_listener,
                EVENT_JOB_EXECUTED | EVENT_JOB_ERROR
            )
            
            self.scheduler.start()
            self._is_running = True
            
            next_run = self.scheduler.get_job("program_data_refresh").next_run_time
            
            logger.info(f"\n{'='*60}")
            logger.info(f"🚀 PROGRAM DATA SCHEDULER STARTED")
            logger.info(f"   Schedule: Daily at {self.refresh_hour:02d}:{self.refresh_minute:02d} IST")
            logger.info(f"   Next run: {next_run}")
            logger.info(f"{'='*60}\n")
            
        except Exception as e:
            logger.error(f"❌ Failed to start scheduler: {e}")
            traceback.print_exc()
    
    def stop(self):
        """Stop the background scheduler gracefully."""
        if self.scheduler and self._is_running:
            self.scheduler.shutdown(wait=False)
            self._is_running = False
            logger.info("🛑 Program data scheduler stopped")
    
    def get_status(self) -> Dict[str, Any]:
        """Get the current status of the scheduler."""
        status = {
            "is_running": self._is_running,
            "schedule": f"{self.refresh_hour:02d}:{self.refresh_minute:02d} {self.timezone}",
            "next_run": None,
            "json_file_exists": os.path.exists(PROGRAM_LIST_JSON_FILE),
            "last_updated": None
        }
        
        if self.scheduler and self._is_running:
            job = self.scheduler.get_job("program_data_refresh")
            if job:
                status["next_run"] = str(job.next_run_time)
        
        # Check last update time from JSON file
        if os.path.exists(PROGRAM_LIST_JSON_FILE):
            try:
                with open(PROGRAM_LIST_JSON_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    status["last_updated"] = data.get("last_updated")
            except:
                pass
        
        return status
    
    def trigger_manual_refresh(self) -> Dict[str, Any]:
        """
        Trigger an immediate manual refresh outside of the schedule.
        Useful for admin operations or initial data load.
        """
        logger.info("🔄 Manual refresh triggered")
        return self.refresh_program_list_json()


# Global scheduler instance
_scheduler_instance: Optional[ProgramDataScheduler] = None


def get_scheduler() -> ProgramDataScheduler:
    """Get or create the global scheduler instance."""
    global _scheduler_instance
    if _scheduler_instance is None:
        _scheduler_instance = ProgramDataScheduler(
            refresh_hour=int(os.getenv("PROGRAM_REFRESH_HOUR", "2")),
            refresh_minute=int(os.getenv("PROGRAM_REFRESH_MINUTE", "0")),
            timezone=os.getenv("PROGRAM_REFRESH_TIMEZONE", "Asia/Kolkata")
        )
    return _scheduler_instance


def start_program_data_scheduler():
    """Start the global program data scheduler."""
    scheduler = get_scheduler()
    scheduler.start()
    return scheduler


def stop_program_data_scheduler():
    """Stop the global program data scheduler."""
    global _scheduler_instance
    if _scheduler_instance:
        _scheduler_instance.stop()
