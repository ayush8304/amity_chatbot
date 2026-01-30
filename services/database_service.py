"""
Database service for storing leads in Fabric SQL Database
"""
from sqlalchemy import create_engine, text
import traceback
import os
from urllib.parse import quote_plus
from sqlalchemy import create_engine, Column, String, Integer, DateTime, Text, MetaData
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.exc import SQLAlchemyError
from datetime import datetime, timezone
from typing import Optional, Dict, Any, Tuple
from pydantic import BaseModel, EmailStr, Field
import json

# Database credentials - matching test.py working configuration
CLIENT_ID = os.getenv("FABRIC_CLIENT_ID")
# CLIENT_SECRET moved to _initialize_connection method (not stored in global scope)
SERVER = os.getenv("FABRIC_SERVER_LEADS")
DATABASE = os.getenv("FABRIC_DATABASE_LEADS")

# Pydantic models (same as in services.py for consistency)
class LeadIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=80, pattern=r"^[A-Za-zÀ-ž''.\- ]+$")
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
    result: str  # "created" | "updated" | "no_change"
    lead: Lead


# SQLAlchemy setup
Base = declarative_base()

class LeadModel(Base):
    """SQLAlchemy model for leads table"""
    __tablename__ = 'leads'
    
    phone = Column(String(20), primary_key=True)  # Phone is the primary key
    name = Column(String(80), nullable=False)
    email = Column(String(100), nullable=False)
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    visits = Column(Integer, default=1)
    events = Column(Text)  # Store events as JSON string


class DatabaseService:
    """Service for managing leads in Fabric SQL Database"""
    
    def __init__(self):
        self.engine = None
        self.Session = None
        self._initialize_connection()
    
    

    def _initialize_connection(self):
        try:
            # Load CLIENT_SECRET in local scope (not stored globally)
            client_secret = os.getenv("FABRIC_CLIENT_SECRET")
            
            driver = "{ODBC Driver 18 for SQL Server}"
            # If cross-tenant, set your tenant authority (uncomment and fill):
            # tenant_id = os.getenv("AZURE_TENANT_ID")
            # authority = f"https://login.microsoftonline.com/{tenant_id}"
    
            # Wrap PWD in braces to survive ';' and escape '}' if present
            pwd = client_secret.replace("}", "}}")
            odbc = (
                f"Driver={driver};"
                f"Server=tcp:{SERVER},1433;"
                f"Database={DATABASE};"
                "Authentication=ActiveDirectoryServicePrincipal;"
                f"Uid={CLIENT_ID};"
                f"Pwd={{{pwd}}};"  # braces!
                "Encrypt=yes;"
                "TrustServerCertificate=no;"
                "Connection Timeout=30;"
                # If cross-tenant, also include:
                # f"Authority=https://login.microsoftonline.com/{tenant_id};"
            )
    
            self.engine = create_engine(
                f"mssql+pyodbc:///?odbc_connect={quote_plus(odbc)}",
                pool_size=5,
                max_overflow=10,
                pool_pre_ping=True,  # Verify connections before using
                pool_recycle=3600    # Recycle connections after 1 hour
            )
    
            # Proactively test the connection and fail fast
            with self.engine.connect() as conn:
                conn.exec_driver_sql("SELECT 1")
    
            self.Session = sessionmaker(bind=self.engine)
    
            # Only try to create tables if you actually have DDL perms
            Base.metadata.create_all(self.engine)
    
            print("✅ Database connection initialized successfully")
        except Exception as e:
            print("❌ Failed to initialize database connection:", e)
            traceback.print_exc()
            self.engine = None
            self.Session = None

    
    def normalize_phone(self, phone: str) -> str:
        """Keep leading '+' if present; strip spaces."""
        return (phone or "").strip().replace(" ", "")
    
    def _now_iso(self) -> str:
        """Return current timestamp in ISO format"""
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    
    def upsert_lead(self, payload: LeadIn) -> Tuple[str, Lead]:
        """
        Insert or update a lead in the database.
        Returns (result, lead) where result ∈ {"created", "updated", "no_change"}.
        """
        if not self.Session:
            raise Exception("Database connection not available")
        
        session = self.Session()
        try:
            phone_key = self.normalize_phone(payload.phone)
            now_str = self._now_iso()
            now_dt = datetime.now(timezone.utc)
            
            # Check if lead exists
            existing_lead = session.query(LeadModel).filter_by(phone=phone_key).first()
            
            if not existing_lead:
                # Create new lead
                print(f"➕ Creating new lead for phone: {phone_key}")
                print(f"   Name: {payload.name.strip()}")
                print(f"   Email: {str(payload.email).strip()}")
                
                events = [{"ts": now_str, "type": "create"}]
                new_lead = LeadModel(
                    phone=phone_key,
                    name=payload.name.strip(),
                    email=str(payload.email).strip(),
                    created_at=now_dt,
                    updated_at=now_dt,
                    visits=1,
                    events=json.dumps(events)
                )
                session.add(new_lead)
                session.commit()
                print(f"   ✅ New lead created successfully")
                
                return "created", Lead(
                    phone=phone_key,
                    name=payload.name.strip(),
                    email=str(payload.email).strip(),
                    created_at=now_str,
                    updated_at=now_str,
                    visits=1,
                    events=events
                )
            
            # Update existing lead
            changed = False
            new_name = payload.name.strip()
            new_email = str(payload.email).strip()
            
            print(f"📝 Updating existing lead for phone: {phone_key}")
            print(f"   Current name: '{existing_lead.name}' -> New name: '{new_name}'")
            print(f"   Current email: '{existing_lead.email}' -> New email: '{new_email}'")
            
            if existing_lead.name != new_name:
                print(f"   ✅ Name changed: '{existing_lead.name}' -> '{new_name}'")
                existing_lead.name = new_name
                changed = True
            
            if existing_lead.email != new_email:
                print(f"   ✅ Email changed: '{existing_lead.email}' -> '{new_email}'")
                existing_lead.email = new_email
                changed = True
            
            # Always update visits and events (even if no other changes)
            existing_lead.visits += 1
            events = json.loads(existing_lead.events) if existing_lead.events else []
            events.append({"ts": now_str, "type": "update" if changed else "no_change"})
            existing_lead.events = json.dumps(events)
            
            # Always update updated_at timestamp when there's any interaction
            if changed:
                existing_lead.updated_at = now_dt
                print(f"   📅 Updated timestamp: {now_str}")
            
            print(f"   📊 Total visits: {existing_lead.visits}")
            print(f"   🔄 Changes made: {changed}")
            
            # Flush changes to database and refresh object to get latest state
            session.flush()
            session.commit()
            session.refresh(existing_lead)
            
            print(f"   ✅ Database committed successfully")
            print(f"   📝 Final state - Name: '{existing_lead.name}', Email: '{existing_lead.email}'")
            
            return ("updated" if changed else "no_change"), Lead(
                phone=existing_lead.phone,
                name=existing_lead.name,
                email=existing_lead.email,
                created_at=existing_lead.created_at.replace(tzinfo=timezone.utc).isoformat(),
                updated_at=existing_lead.updated_at.replace(tzinfo=timezone.utc).isoformat(),
                visits=existing_lead.visits,
                events=events
            )
        
        except SQLAlchemyError as e:
            session.rollback()
            raise Exception(f"Database error: {str(e)}")
        finally:
            session.close()
    
    def get_lead_by_phone(self, phone: str) -> Optional[Lead]:
        """Fetch a single lead by normalized phone. Returns None if not found."""
        if not self.Session:
            raise Exception("Database connection not available")
        
        session = self.Session()
        try:
            phone_key = self.normalize_phone(phone)
            lead = session.query(LeadModel).filter_by(phone=phone_key).first()
            
            if not lead:
                return None
            
            events = json.loads(lead.events) if lead.events else []
            
            return Lead(
                phone=lead.phone,
                name=lead.name,
                email=lead.email,
                created_at=lead.created_at.replace(tzinfo=timezone.utc).isoformat(),
                updated_at=lead.updated_at.replace(tzinfo=timezone.utc).isoformat(),
                visits=lead.visits,
                events=events
            )
        except SQLAlchemyError as e:
            raise Exception(f"Database error: {str(e)}")
        finally:
            session.close()
    
    def health_check(self) -> Dict[str, Any]:
        if not self.engine:
            return {"status": "error", "message": "Database not initialized"}
        try:
            with self.engine.connect() as conn:
                conn.exec_driver_sql("SELECT 1")
            with self.Session() as session:
                count = session.query(LeadModel).count()
            return {"status": "ok", "database": DATABASE, "server": SERVER, "total_leads": count}
        except Exception as e:
            return {"status": "error", "message": str(e)}


# Global instance
_database_service = None

def get_database_service() -> DatabaseService:
    """Get or create the global database service instance"""
    global _database_service
    if _database_service is None:
        _database_service = DatabaseService()
    return _database_service


# Convenience functions for backward compatibility with existing code
def upsert_lead(payload: LeadIn) -> Tuple[str, Lead]:
    """Upsert a lead using the database service"""
    service = get_database_service()
    return service.upsert_lead(payload)

def get_lead_by_phone(phone: str) -> Optional[Lead]:
    """Get a lead by phone using the database service"""
    service = get_database_service()
    return service.get_lead_by_phone(phone)

def leads_health() -> Dict[str, Any]:
    """Get database health status"""
    service = get_database_service()
    return service.health_check()
