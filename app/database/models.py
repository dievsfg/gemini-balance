"""
Database models module
"""
import datetime
from sqlalchemy import Column, Float, Integer, String, Text, DateTime, JSON, Boolean, BigInteger, Enum
import enum

from app.core.crypto import EncryptedJSON, EncryptedText, ScrubbedText
from app.core.validation import SafeModelName
from app.database.connection import Base


class Settings(Base):
    """
    Settings table, corresponding to the settings in .env
    """
    __tablename__ = "t_settings"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    key = Column(String(100), nullable=False, unique=True, comment="Setting key name")
    value = Column(EncryptedText, nullable=True, comment="Setting value")
    description = Column(String(255), nullable=True, comment="Setting description")
    created_at = Column(DateTime, default=datetime.datetime.now, comment="Creation time")
    updated_at = Column(DateTime, default=datetime.datetime.now, onupdate=datetime.datetime.now, comment="Update time")
    
    def __repr__(self):
        return f"<Settings(key='{self.key}', value='{self.value}')>"


class ErrorLog(Base):
    """
    Error log table
    """
    __tablename__ = "t_error_logs"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    gemini_key = Column(EncryptedText, nullable=True, comment="Gemini API key")
    model_name = Column(SafeModelName, nullable=True, comment="Model name")
    error_type = Column(String(50), nullable=True, comment="Error type")
    error_log = Column(ScrubbedText, nullable=True, comment="Error log")
    error_code = Column(Integer, nullable=True, comment="Error code")
    request_msg = Column(EncryptedJSON, nullable=True, comment="Request message")
    request_time = Column(DateTime, default=datetime.datetime.now, comment="Request time")
    
    def __repr__(self):
        return f"<ErrorLog(id='{self.id}', gemini_key='{self.gemini_key}')>"


class RequestLog(Base):
    """
    API request log table
    """

    __tablename__ = "t_request_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    request_time = Column(DateTime, default=datetime.datetime.now, comment="Request time")
    model_name = Column(SafeModelName, nullable=True, comment="Model name")
    api_key = Column(EncryptedText, nullable=True, comment="API key used")
    is_success = Column(Boolean, nullable=False, comment="Whether the request succeeded")
    status_code = Column(Integer, nullable=True, comment="API response status code")
    latency_ms = Column(Integer, nullable=True, comment="Request latency (ms)")

    def __repr__(self):
        return f"<RequestLog(id='{self.id}', key='{self.api_key[:4]}...', success='{self.is_success}')>"


class SuccessLog(Base):
    """
    Successful request detail table (keeps at most the latest 300)
    """

    __tablename__ = "t_success_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    request_log_id = Column(Integer, nullable=True, index=True, comment="Corresponding t_request_log ID")
    request_time = Column(DateTime, default=datetime.datetime.now, index=True, comment="Request time")
    model_name = Column(SafeModelName, nullable=True, comment="Model name")
    api_key = Column(EncryptedText, nullable=True, index=True, comment="API key used")
    status_code = Column(Integer, default=200, comment="Response status code")
    latency_ms = Column(Integer, nullable=True, comment="Request latency (ms)")
    request_body = Column(EncryptedJSON, nullable=True, comment="Full request body")
    response_body = Column(EncryptedJSON, nullable=True, comment="Full response body")

    def __repr__(self):
        return f"<SuccessLog(id='{self.id}', model='{self.model_name}', key='{self.api_key[:4] if self.api_key else ''}...')>"


class FileState(enum.Enum):
    """File state enum"""
    PROCESSING = "PROCESSING"
    ACTIVE = "ACTIVE"
    FAILED = "FAILED"


class FileRecord(Base):
    """
    File record table, storing information about files uploaded to Gemini
    """
    __tablename__ = "t_file_records"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Basic file information
    name = Column(String(255), unique=True, nullable=False, comment="File name, format: files/{file_id}")
    display_name = Column(String(255), nullable=True, comment="Original file name at upload")
    mime_type = Column(String(100), nullable=False, comment="MIME type")
    size_bytes = Column(BigInteger, nullable=False, comment="File size (bytes)")
    sha256_hash = Column(String(255), nullable=True, comment="SHA256 hash of the file")
    
    # State information
    state = Column(Enum(FileState), nullable=False, default=FileState.PROCESSING, comment="File state")
    
    # Timestamps
    create_time = Column(DateTime, nullable=False, comment="Creation time")
    update_time = Column(DateTime, nullable=False, comment="Update time")
    expiration_time = Column(DateTime, nullable=False, comment="Expiration time")
    
    # API-related
    uri = Column(String(500), nullable=False, comment="File access URI")
    api_key = Column(EncryptedText, nullable=False, comment="API key used for upload")
    upload_url = Column(EncryptedText, nullable=True, comment="Temporary upload URL (for chunked upload)")
    
    # Extra information
    user_token = Column(String(100), nullable=True, comment="Token of the uploading user")
    upload_completed = Column(DateTime, nullable=True, comment="Upload completion time")
    
    def __repr__(self):
        return f"<FileRecord(name='{self.name}', state='{self.state.value if self.state else 'None'}', api_key='{self.api_key[:8]}...')>"
    
    def to_dict(self):
        """Convert to a dict, for API responses"""
        return {
            "name": self.name,
            "displayName": self.display_name,
            "mimeType": self.mime_type,
            "sizeBytes": str(self.size_bytes),
            "createTime": self.create_time.isoformat() + "Z",
            "updateTime": self.update_time.isoformat() + "Z",
            "expirationTime": self.expiration_time.isoformat() + "Z",
            "sha256Hash": self.sha256_hash,
            "uri": self.uri,
            "state": self.state.value if self.state else "PROCESSING"
        }
    
    def is_expired(self):
        """Check whether the file has expired"""
        # Make sure both sides of the comparison are timezone-aware
        expiration_time = self.expiration_time
        if expiration_time.tzinfo is None:
            expiration_time = expiration_time.replace(tzinfo=datetime.timezone.utc)
        return datetime.datetime.now(datetime.timezone.utc) > expiration_time


class AdminSession(Base):
    __tablename__ = "t_admin_sessions"
    hash = Column(String(64), primary_key=True)
    created = Column(Float, nullable=False)
    last_seen = Column(Float, nullable=False)
    generation = Column(String(16), nullable=False)


class ClientKey(Base):
    __tablename__ = "t_client_keys"
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(60), nullable=False)
    hash = Column(String(64), nullable=False, unique=True)
    created = Column(Float, nullable=False)
    last_used = Column(Float, nullable=True)
    revoked = Column(Boolean, nullable=False, default=False)
    rpm = Column(Integer, nullable=False, default=0)


class AuditLog(Base):
    __tablename__ = "t_audit_log"
    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(Float, nullable=False, index=True)
    ip = Column(String(64), nullable=True)
    action = Column(String(60), nullable=False)
    target = Column(String(200), nullable=True)


class UsedRecoveryCode(Base):
    __tablename__ = "t_used_recovery_codes"
    hash = Column(String(64), primary_key=True)
