import os
from typing import List
from pydantic_settings import BaseSettings
from pydantic import field_validator
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


class Settings:
    # Azure AI Configuration
    AZURE_ENDPOINT = os.getenv("AZURE_ENDPOINT")
    AZURE_AGENT_ID = os.getenv("AZURE_AGENT_ID")

    # API Configuration
    API_TITLE = os.getenv("API_TITLE")
    API_DESCRIPTION = os.getenv("API_DESCRIPTION")
    API_VERSION = os.getenv("API_VERSION")

    # CORS Settings (split comma-separated values into list)
    #ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "").split(",")

    # Data Storage
    DATA_DIR = os.getenv("DATA_DIR")
    STUDENT_DATA_FILE = os.getenv("STUDENT_DATA_FILE")

    # Azure Search Configuration
    AZURE_SEARCH_ENDPOINT = os.getenv("AZURE_SEARCH_ENDPOINT")
    AZURE_SEARCH_KEY = os.getenv("AZURE_SEARCH_KEY")
    AZURE_SEARCH_INDEX = os.getenv("AZURE_SEARCH_INDEX")
    AZURE_PLACEMENTS_SEARCH_INDEX = os.getenv("AZURE_PLACEMENTS_SEARCH_INDEX")

    AZURE_OPENAI_API_KEY: str = os.getenv("AZURE_OPENAI_API_KEY")
    AZURE_OPENAI_ENDPOINT: str = os.getenv("AZURE_OPENAI_ENDPOINT")
    AZURE_EMBEDDING_DEPLOYMENT: str = os.getenv("AZURE_EMBEDDING_DEPLOYMENT", "text-embedding-3-large")
    
    # Intent Classification Model Configuration (GPT-5 Mini)
    AZURE_INTENT_ENDPOINT: str = os.getenv("AZURE_INTENT_ENDPOINT")
    AZURE_INTENT_API_KEY: str = os.getenv("AZURE_INTENT_API_KEY")
    AZURE_INTENT_MODEL_DEPLOYMENT: str = os.getenv("AZURE_INTENT_MODEL_DEPLOYMENT", "gpt-5-mini")
    AZURE_INTENT_API_VERSION: str = os.getenv("AZURE_INTENT_API_VERSION", "2025-04-01-preview")
    
    # LLM Model Configuration (GPT-4.1 for response generation)
    AZURE_LLM_DEPLOYMENT: str = os.getenv("AZURE_LLM_DEPLOYMENT", "gpt-4.1")
    
    # Lakehouse Configuration
    LAKEHOUSE_TENANT_ID: str = os.getenv("LAKEHOUSE_TENANT_ID")
    LAKEHOUSE_CLIENT_ID: str = os.getenv("LAKEHOUSE_CLIENT_ID")
    LAKEHOUSE_CLIENT_SECRET: str = os.getenv("LAKEHOUSE_CLIENT_SECRET")
    LAKEHOUSE_WORKSPACE_NAME: str = os.getenv("LAKEHOUSE_WORKSPACE_NAME")
    LAKEHOUSE_NAME: str = os.getenv("LAKEHOUSE_NAME")
    
    # File Upload Configuration
    PLACEMENT_FOLDER_PATH: str = os.getenv("PLACEMENT_FOLDER_PATH", "placement")
    PROSPECTUS_FOLDER_PATH: str = os.getenv("PROSPECTUS_FOLDER_PATH", "prospectus")
    MAX_FILE_SIZE_MB: int = int(os.getenv("MAX_FILE_SIZE_MB", "100"))
    
    # Conversation Storage Configuration
    CONVERSATION_REDIS_TTL: int = int(os.getenv("CONVERSATION_REDIS_TTL", "3600"))  # 60 minutes
    
    @property
    def max_file_size_bytes(self) -> int:
        """Calculate max file size in bytes"""
        return self.MAX_FILE_SIZE_MB * 1024 * 1024

# Global settings instance
settings = Settings()
