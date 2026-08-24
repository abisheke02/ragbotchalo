"""
Pydantic schemas for API requests and responses.
"""
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., max_length=1000, description="User's question")
    session_id: str = Field(default="default", description="Session ID for conversation history")
    school_id: str = Field(..., description="School identifier (e.g., SCH001)")
    role: str = Field(default="parent", description="User role: parent, teacher, admin, super_admin")
    metadata: dict = Field(default_factory=dict, description="Extra info: class, section, etc.")


class ChatResponse(BaseModel):
    answer: str
    sources: list[str] = []
    quote: str = ""
    confidence: float = 0.0
    follow_up: list[str] = []
    session_id: str = ""
    suggestions: list[str] = []  # Suggested questions when answer not found
    intro: str = ""  # Do's/Don'ts message, set only on the first message of a session


class IngestStatus(BaseModel):
    status: str
    school_id: str
    documents_processed: int = 0
    chunks_created: int = 0


class DocumentInfo(BaseModel):
    filename: str
    category: str
    school_id: str
    chunks: int
    ingested_at: str
    file_hash: str


class HealthResponse(BaseModel):
    status: str
    embedding_server: str
    llm_server: str
    lancedb: str
    schools_configured: int
    total_documents: int
    total_chunks: int


class SchoolConfig(BaseModel):
    school_name: str
    primary_color: str
    welcome_message: str
    recent_documents: list[str] = []
