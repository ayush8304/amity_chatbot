from msal import ConfidentialClientApplication
import requests
import os
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, List
from pathlib import Path


logger = logging.getLogger(__name__)


class TokenCache:
    """Simple in-memory token cache."""
    
    def __init__(self):
        self._token: Optional[str] = None
        self._expiry: Optional[datetime] = None
    
    def get_token(self) -> Optional[str]:
        """Get cached token if still valid."""
        if self._token and self._expiry and datetime.now() < self._expiry:
            logger.debug("Using cached access token")
            return self._token
        return None
    
    def set_token(self, token: str, expires_in: int):
        """Cache token with expiry time."""
        self._token = token
        # Set expiry 5 minutes before actual expiry for safety
        self._expiry = datetime.now() + timedelta(seconds=expires_in - 300)
        logger.debug(f"Token cached until {self._expiry}")


class LakehouseClient:
    """Client for uploading files to Microsoft Fabric Lakehouse via OneLake API."""
    
    def __init__(
        self,
        tenant_id: str,
        client_id: str,
        client_secret: str,
        workspace_name: str,
        lakehouse_name: str,
        base_folder: str = "Files",
        allowed_extensions: Optional[List[str]] = None
    ):
        self.tenant_id = tenant_id
        self.client_id = client_id
        self.client_secret = client_secret
        self.workspace_name = workspace_name
        self.lakehouse_name = lakehouse_name
        self.base_folder = base_folder
        self.allowed_extensions = allowed_extensions or [".pdf", ".doc", ".docx", ".txt"]
        
        self._token_cache = TokenCache()
        self._authority = f"https://login.microsoftonline.com/{self.tenant_id}"
        
        logger.info(f"LakehouseClient initialized for workspace: {workspace_name}, lakehouse: {lakehouse_name}")
    
    def _get_access_token(self) -> str:
        """Get Azure AD access token for OneLake with caching."""
        
        # Try to get from cache first
        cached_token = self._token_cache.get_token()
        if cached_token:
            return cached_token
        
        logger.info("Requesting new access token from Azure AD...")
        
        try:
            app = ConfidentialClientApplication(
                self.client_id,
                authority=self._authority,
                client_credential=self.client_secret
            )
            
            token_response = app.acquire_token_for_client(
                scopes=["https://storage.azure.com/.default"]
            )
            
            if "access_token" not in token_response:
                error_msg = token_response.get('error_description', 'Unknown error')
                logger.error(f"Failed to get access token: {error_msg}")
                raise Exception(f"Authentication failed: {error_msg}")
            
            # Cache the token
            expires_in = token_response.get('expires_in', 3600)
            self._token_cache.set_token(token_response["access_token"], expires_in)
            
            logger.info("Access token acquired and cached successfully")
            return token_response["access_token"]
        
        except Exception as e:
            logger.exception(f"Exception while getting access token: {str(e)}")
            raise
    
    def _validate_file(self, file_path: str) -> tuple[bool, Optional[str]]:
        """
        Validate file existence and extension.
        
        Returns:
            tuple: (is_valid, error_message)
        """
        if not os.path.exists(file_path):
            return False, f"File not found: {file_path}"
        
        _, ext = os.path.splitext(file_path.lower())
        if ext not in self.allowed_extensions:
            return False, f"File type '{ext}' not allowed. Allowed: {self.allowed_extensions}"
        
        return True, None
    
    def upload_file(
        self,
        file_path: str,
        folder_name: str,
        custom_filename: Optional[str] = None
    ) -> Dict:
        """
        Upload a single file to Fabric Lakehouse.
        
        Args:
            file_path: Local path to the file
            folder_name: Target folder name inside base folder
            custom_filename: Optional custom filename (defaults to original)
            
        Returns:
            dict with upload status and details
        """
        start_time = datetime.now()
        filename = custom_filename or os.path.basename(file_path)
        
        logger.info(f"Starting upload for file: {file_path} -> {folder_name}/{filename}")
        
        # Validate file
        is_valid, error_msg = self._validate_file(file_path)
        if not is_valid:
            logger.error(error_msg)
            return {"success": False, "error": error_msg, "filename": filename}
        
        # Get access token
        try:
            token = self._get_access_token()
        except Exception as e:
            logger.error(f"Token acquisition failed for file: {filename}")
            return {"success": False, "error": f"Authentication error: {str(e)}", "filename": filename}
        
        # Construct lakehouse path
        lakehouse_path = f"{self.base_folder}/{folder_name}/{filename}"
        base_url = f"https://onelake.dfs.fabric.microsoft.com/{self.workspace_name}/{self.lakehouse_name}.Lakehouse/{lakehouse_path}"
        
        logger.info(f"Target path: {lakehouse_path}")
        
        headers = {
            "Authorization": f"Bearer {token}",
            "x-ms-version": "2022-11-02"
        }
        
        # Read file content
        try:
            with open(file_path, "rb") as f:
                file_content = f.read()
            file_size = len(file_content)
            logger.info(f"File read successfully. Size: {file_size} bytes ({file_size / 1024 / 1024:.2f} MB)")
        except Exception as e:
            logger.exception(f"Failed to read file: {file_path}")
            return {"success": False, "error": f"Failed to read file: {str(e)}", "filename": filename}
        
        # Step 1: Create file
        logger.info("Step 1/3: Creating file in OneLake...")
        try:
            create_resp = requests.put(f"{base_url}?resource=file", headers=headers, timeout=30)
            
            if create_resp.status_code not in [200, 201]:
                logger.error(f"Create failed: {create_resp.status_code} - {create_resp.text}")
                return {
                    "success": False,
                    "error": f"Failed to create file: {create_resp.text}",
                    "filename": filename,
                    "status_code": create_resp.status_code
                }
            logger.info("File created successfully")
        except requests.RequestException as e:
            logger.exception(f"Request exception during create: {str(e)}")
            return {"success": False, "error": f"Create request failed: {str(e)}", "filename": filename}
        
        # Step 2: Append content
        logger.info(f"Step 2/3: Appending content ({file_size} bytes)...")
        try:
            append_resp = requests.patch(
                f"{base_url}?action=append&position=0",
                headers=headers,
                data=file_content,
                timeout=300  # 5 minutes for large files
            )
            
            if append_resp.status_code not in [200, 202]:
                logger.error(f"Append failed: {append_resp.status_code} - {append_resp.text}")
                return {
                    "success": False,
                    "error": f"Failed to append content: {append_resp.text}",
                    "filename": filename,
                    "status_code": append_resp.status_code
                }
            logger.info("Content appended successfully")
        except requests.RequestException as e:
            logger.exception(f"Request exception during append: {str(e)}")
            return {"success": False, "error": f"Append request failed: {str(e)}", "filename": filename}
        
        # Step 3: Flush
        logger.info("Step 3/3: Flushing file...")
        try:
            flush_resp = requests.patch(
                f"{base_url}?action=flush&position={file_size}",
                headers=headers,
                timeout=30
            )
            
            if flush_resp.status_code != 200:
                logger.error(f"Flush failed: {flush_resp.status_code} - {flush_resp.text}")
                return {
                    "success": False,
                    "error": f"Failed to flush file: {flush_resp.text}",
                    "filename": filename,
                    "status_code": flush_resp.status_code
                }
            logger.info("File flushed successfully")
        except requests.RequestException as e:
            logger.exception(f"Request exception during flush: {str(e)}")
            return {"success": False, "error": f"Flush request failed: {str(e)}", "filename": filename}
        
        # Calculate duration
        duration = (datetime.now() - start_time).total_seconds()
        logger.info(f"Upload completed successfully for '{filename}' in {duration:.2f} seconds")
        
        return {
            "success": True,
            "filename": filename,
            "lakehouse_path": lakehouse_path,
            "file_size_bytes": file_size,
            "file_size_mb": round(file_size / 1024 / 1024, 2),
            "upload_duration_seconds": round(duration, 2)
        }
    
    def upload_multiple_files(
        self,
        file_paths: List[str],
        folder_name: str
    ) -> Dict:
        """
        Upload multiple files to Fabric Lakehouse.
        
        Args:
            file_paths: List of local file paths
            folder_name: Target folder name
            
        Returns:
            dict with overall results and per-file details
        """
        start_time = datetime.now()
        total_files = len(file_paths)
        
        logger.info("=" * 60)
        logger.info(f"Starting batch upload: {total_files} files to folder: {folder_name}")
        logger.info("=" * 60)
        
        results = {
            "total": total_files,
            "successful": 0,
            "failed": 0,
            "details": []
        }
        
        for index, file_path in enumerate(file_paths, 1):
            logger.info(f"Processing file {index}/{total_files}: {file_path}")
            
            result = self.upload_file(file_path, folder_name)
            
            if result["success"]:
                results["successful"] += 1
                logger.info(f"✓ File {index}/{total_files} uploaded successfully")
            else:
                results["failed"] += 1
                logger.warning(f"✗ File {index}/{total_files} failed: {result.get('error')}")
            
            results["details"].append(result)
        
        # Calculate total duration
        total_duration = (datetime.now() - start_time).total_seconds()
        results["total_duration_seconds"] = round(total_duration, 2)
        
        logger.info("=" * 60)
        logger.info(f"Batch upload completed in {total_duration:.2f} seconds")
        logger.info(f"Results: {results['successful']} successful, {results['failed']} failed out of {total_files}")
        logger.info("=" * 60)
        
        return results
