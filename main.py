import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from routers import chat, nsfw_responses, auth
import psutil
import os

# Import the program data scheduler
from services.program_data_scheduler import (
    start_program_data_scheduler,
    stop_program_data_scheduler,
    get_scheduler
)

import ast
import re

# Configure logging first (before scheduler starts)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler()],
)

# Suppress verbose Azure SDK HTTP request/response logging
logging.getLogger("azure.core.pipeline.policies.http_logging_policy").setLevel(logging.WARNING)
logging.getLogger("azure.core.pipeline").setLevel(logging.WARNING)
logging.getLogger("azure.identity").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("openai").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan context manager.
    Handles startup and shutdown events for the application.
    """
    # Startup
    logger.info("🚀 Application starting up...")
    
    # Start the program data scheduler
    try:
        scheduler = start_program_data_scheduler()
        logger.info("✅ Program data scheduler started")
    except Exception as e:
        logger.error(f"⚠️ Failed to start program data scheduler: {e}")
    
    yield
    
    # Shutdown
    logger.info("🛑 Application shutting down...")
    stop_program_data_scheduler()
    logger.info("✅ Program data scheduler stopped")


# Initialize FastAPI app with lifespan
app = FastAPI(lifespan=lifespan)


def get_allowed_origins():
    """
    Robustly retrieve ALLOWED_ORIGINS from environment.
    Handles both comma-separated strings and multi-line Python list formats in .env.
    """
    raw_origins = os.getenv("ALLOWED_ORIGINS", "*")
    
    # If it looks like a list start but truncated (common with python-dotenv and multi-line values)
    # or if it's just a bracket, try to read from .env directly
    if raw_origins.strip().startswith("[") and not raw_origins.strip().endswith("]"):
        try:
            with open(".env", "r") as f:
                content = f.read()
                # Regex to find ALLOWED_ORIGINS = [...]
                # Matches ALLOWED_ORIGINS, optional whitespace, =, optional whitespace,
                # then [ ... ] including newlines, until the closing ]
                match = re.search(r'ALLOWED_ORIGINS\s*=\s*(\[.*?\])', content, re.DOTALL)
                if match:
                    list_str = match.group(1)
                    try:
                        # Safely parse the python list string
                        return ast.literal_eval(list_str)
                    except (ValueError, SyntaxError):
                        logger.error("Failed to parse ALLOWED_ORIGINS list from .env")
        except Exception as e:
            logger.warning(f"Could not read .env file manually: {e}")
            
    # Fallback to standard processing
    if raw_origins.startswith("[") and raw_origins.endswith("]"):
        try:
            return ast.literal_eval(raw_origins)
        except:
            pass
            
    return raw_origins.split(",")


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {"status": "OK"}


@app.get("/admin/scheduler/status")
def get_scheduler_status():
    """Get the current status of the program data scheduler."""
    try:
        scheduler = get_scheduler()
        return scheduler.get_status()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/admin/scheduler/refresh")
def trigger_manual_refresh():
    """
    Trigger an immediate manual refresh of program data from database.
    This updates the program_list_amity.json file with fresh data.
    """
    try:
        scheduler = get_scheduler()
        result = scheduler.trigger_manual_refresh()
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def get_system_info():
    """Collects system and deployment info."""
   
    
    system_info = {
        
        "CPU Cores": psutil.cpu_count(logical=True),
        "Total Memory (GB)": round(psutil.virtual_memory().total / (1024 ** 3), 2),
        "Available Memory (GB)": round(psutil.virtual_memory().available / (1024 ** 3), 2),
        "Disk Usage (GB)": round(psutil.disk_usage('/').total / (1024 ** 3), 2),
        "Disk Free (GB)": round(psutil.disk_usage('/').free / (1024 ** 3), 2),
       
    }
    
    return system_info


app.include_router(chat.router)
app.include_router(nsfw_responses.router)
app.include_router(auth.router)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8080,
        workers=1,
        reload=False,
    )
