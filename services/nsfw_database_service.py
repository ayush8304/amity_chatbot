"""
NSFW database service for storing static responses in Azure Database for MySQL.

This module is intentionally standalone so `IntentResponseHandler` (or any other
component) can call into it without importing heavy dependencies.
"""
from __future__ import annotations

import importlib
import os
import threading
from dataclasses import dataclass
from typing import Dict, Optional
from contextlib import contextmanager


def _load_dotenv():
    spec = importlib.util.find_spec("dotenv")
    if not spec:  # pragma: no cover - optional dependency
        return lambda: None

    module = importlib.import_module("dotenv")
    return module.load_dotenv


load_dotenv = _load_dotenv()
load_dotenv()

try:
    import mysql.connector  # type: ignore
    from mysql.connector import pooling  # type: ignore
except ImportError as exc:  # pragma: no cover - import error path
    mysql = None  # type: ignore
    pooling = None  # type: ignore
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None


@dataclass
class NSFWDatabaseConfig:
    """Configuration holder for the NSFW static response database."""

    host: str
    port: int
    user: str
    password: str
    database: str
    ssl_mode: str = "require"
    pool_name: str = "nsfw_response_pool"
    pool_size: int = 5

    @classmethod
    def from_env(cls) -> "NSFWDatabaseConfig":
        """
        Build config strictly from environment variables.
        """
        host = os.getenv("NSFW_DB_HOST")
        if not host:
            raise ValueError("NSFW_DB_HOST is required for NSFW database connectivity.")

        port_value = os.getenv("NSFW_DB_PORT")
        if not port_value:
            raise ValueError("NSFW_DB_PORT is required for NSFW database connectivity.")
        try:
            port = int(port_value)
        except ValueError as exc:
            raise ValueError("NSFW_DB_PORT must be an integer.") from exc

        user = os.getenv("NSFW_DB_USER")
        if not user:
            raise ValueError("NSFW_DB_USER is required for NSFW database connectivity.")

        password = os.getenv("NSFW_DB_PASSWORD")
        if not password:
            raise ValueError("NSFW_DB_PASSWORD is required for NSFW database connectivity.")

        database = os.getenv("NSFW_DB_NAME")
        if not database:
            raise ValueError("NSFW_DB_NAME is required for NSFW database connectivity.")

        ssl_mode = os.getenv("NSFW_DB_SSL_MODE", "require")
        pool_name = os.getenv("NSFW_DB_POOL_NAME", "nsfw_response_pool")
        pool_size = int(os.getenv("NSFW_DB_POOL_SIZE", "5"))

        return cls(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            ssl_mode=ssl_mode,
            pool_name=pool_name,
            pool_size=pool_size,
        )


class NSFWDatabaseService:
    """
    Service that manages reads/writes to the `nsfw_static_responses` table.

    It exposes helper methods for fetching, upserting, and checking the health of
    the backing Azure MySQL database.
    """

    _lock = threading.Lock()

    def __init__(self, config: Optional[NSFWDatabaseConfig] = None):
        if _IMPORT_ERROR is not None:
            raise ImportError(
                "mysql-connector-python is required for NSFWDatabaseService. "
                "Install it with `pip install mysql-connector-python`."
            ) from _IMPORT_ERROR

        self.config = config or NSFWDatabaseConfig.from_env()
        self._pool: Optional[pooling.MySQLConnectionPool] = None
        self._ensure_pool()

    def _ensure_pool(self) -> None:
        """Lazily create a connection pool."""
        if self._pool:
            return

        with self._lock:
            if self._pool:
                return

            ssl_disabled = self.config.ssl_mode.lower() in {"disable", "disabled", "off"}
            connect_kwargs = {
                "pool_name": self.config.pool_name,
                "pool_size": self.config.pool_size,
                "host": self.config.host,
                "port": self.config.port,
                "user": self.config.user,
                "password": self.config.password,
                "database": self.config.database,
                "connection_timeout": 10,
                "autocommit": True,
            }

            if ssl_disabled:
                connect_kwargs["ssl_disabled"] = True
            else:
                # Azure Database for MySQL requires SSL. `ssl_disabled=False` enforces TLS.
                connect_kwargs["ssl_disabled"] = False

            self._pool = pooling.MySQLConnectionPool(**connect_kwargs)

    @contextmanager
    def _connection(self):
        """Context manager that yields a pooled MySQL connection."""
        if not self._pool:
            self._ensure_pool()

        if not self._pool:
            raise RuntimeError("Unable to initialize MySQL connection pool.")

        conn = self._pool.get_connection()
        try:
            yield conn
        finally:
            conn.close()

    def ensure_table(self) -> None:
        """
        Idempotently create the `nsfw_static_responses` table if it does not exist.

        Call this once during application startup to guarantee the schema.
        """
        ddl = """
        CREATE TABLE IF NOT EXISTS nsfw_static_responses (
            id INT AUTO_INCREMENT PRIMARY KEY,
            nsfw_class VARCHAR(100) NOT NULL,
            response_text TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uniq_nsfw_class (nsfw_class)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """

        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(ddl)
            cursor.close()

    def fetch_response(self, nsfw_class: str, allow_default: bool = True) -> Optional[str]:
        """
        Fetch the static response text for the provided NSFW class.

        If `allow_default` is True, the method will fall back to a `DEFAULT` class
        entry when the specific class is not found.
        """
        query_specific = """
            SELECT response_text
            FROM nsfw_static_responses
            WHERE nsfw_class = %s
            LIMIT 1;
        """

        query_default = """
            SELECT response_text
            FROM nsfw_static_responses
            WHERE nsfw_class = 'DEFAULT'
            LIMIT 1;
        """

        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query_specific, (nsfw_class,))
            row = cursor.fetchone()

            if row and row[0]:
                cursor.close()
                return row[0]

            if allow_default:
                cursor.execute(query_default)
                default_row = cursor.fetchone()
                cursor.close()
                if default_row:
                    return default_row[0]

            cursor.close()
            return None

    def upsert_response(self, nsfw_class: str, response_text: str) -> None:
        """Insert or update a static response for the provided NSFW class."""
        nsfw_class = nsfw_class.strip().upper()
        query = """
            INSERT INTO nsfw_static_responses (nsfw_class, response_text)
            VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE
                response_text = VALUES(response_text),
                updated_at = CURRENT_TIMESTAMP;
        """

        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, (nsfw_class, response_text))
            conn.commit()
            cursor.close()

    def health_check(self) -> Dict[str, str]:
        """Return a simple health dictionary summarizing DB connectivity."""
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT NOW();")
            cursor.fetchone()
            cursor.close()

        return {
            "status": "ok",
            "host": self.config.host,
            "database": self.config.database,
            "ssl_mode": self.config.ssl_mode,
        }


_nsfw_service: Optional[NSFWDatabaseService] = None


def get_nsfw_db_service() -> NSFWDatabaseService:
    """Return a singleton instance of the NSFW database service."""
    global _nsfw_service
    if _nsfw_service is None:
        _nsfw_service = NSFWDatabaseService()
    return _nsfw_service


def fetch_nsfw_static_response(nsfw_class: str, allow_default: bool = True) -> Optional[str]:
    """Convenience wrapper for fetching NSFW responses."""
    service = get_nsfw_db_service()
    return service.fetch_response(nsfw_class, allow_default=allow_default)


def upsert_nsfw_static_response(nsfw_class: str, response_text: str) -> None:
    """Convenience wrapper for inserting/updating NSFW responses."""
    service = get_nsfw_db_service()
    service.upsert_response(nsfw_class, response_text)


def initialize_nsfw_schema() -> None:
    """Convenience helper to ensure the NSFW table exists."""
    service = get_nsfw_db_service()
    service.ensure_table()


def nsfw_db_health() -> Dict[str, str]:
    """Return the health status for the NSFW database."""
    service = get_nsfw_db_service()
    return service.health_check()
