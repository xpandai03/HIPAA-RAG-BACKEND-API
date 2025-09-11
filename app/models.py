from sqlalchemy import Column, Integer, String, DateTime, Text, ForeignKey, JSON, LargeBinary
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from pgvector.sqlalchemy import Vector
import uuid
from datetime import datetime
from typing import Optional

from .database import Base


class Document(Base):
    """Document storage table with HIPAA-compliant metadata."""
    __tablename__ = "documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=True, index=True)  # Multi-tenant ready
    filename = Column(String(255), nullable=False)
    mime_type = Column(String(100), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    bytes_sha256 = Column(String(64), nullable=False, unique=True, index=True)
    status = Column(String(50), nullable=False, default='uploaded', index=True)  # uploaded, processing, indexed, failed
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    chunks = relationship("Chunk", back_populates="document", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Document(id={self.id}, filename={self.filename}, status={self.status})>"


class Chunk(Base):
    """Text chunks from documents with metadata."""
    __tablename__ = "chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False)  # Order within document
    text = Column(Text, nullable=False)
    token_count = Column(Integer, nullable=False)
    meta_json = Column(JSON, nullable=True)  # Page numbers, headers, etc.
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    document = relationship("Document", back_populates="chunks")
    embedding = relationship("Embedding", back_populates="chunk", uselist=False, cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Chunk(id={self.id}, document_id={self.document_id}, index={self.chunk_index})>"


class Embedding(Base):
    """Vector embeddings for semantic search."""
    __tablename__ = "embeddings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    chunk_id = Column(UUID(as_uuid=True), ForeignKey("chunks.id"), nullable=False, unique=True, index=True)
    vector = Column(Vector(3072), nullable=False)  # Azure text-embedding-3-large dimension
    model_name = Column(String(100), nullable=False, default='text-embedding-3-large')
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    chunk = relationship("Chunk", back_populates="embedding")

    def __repr__(self):
        return f"<Embedding(id={self.id}, chunk_id={self.chunk_id}, model={self.model_name})>"


class Conversation(Base):
    """
    Conversation model for managing chat sessions and OpenAI Assistant threads.
    
    Each conversation corresponds to an OpenAI Assistant thread and maintains
    the conversation state across multiple messages.
    """
    __tablename__ = "conversations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # OpenAI Assistant thread ID for maintaining conversation state
    thread_id = Column(String(255), nullable=True, index=True)
    
    # Optional conversation title (generated from first message)
    title = Column(String(200), nullable=True)
    
    # Conversation metadata
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Optional user/session identification (for future multi-user support)
    user_id = Column(String(100), nullable=True, index=True)
    
    # Conversation status
    status = Column(String(20), default="active")  # active, archived, deleted
    
    # Conversation metadata (RAG settings, preferences, etc.)
    meta_json = Column(JSON, nullable=True)
    
    # Relationship to messages
    messages = relationship("ConversationMessage", back_populates="conversation", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Conversation(id={self.id}, thread_id={self.thread_id}, status={self.status})>"


class ConversationMessage(Base):
    """
    Individual message within a conversation.
    
    Stores both user messages and assistant responses with their metadata,
    citations, and processing information.
    """
    __tablename__ = "conversation_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # Link to conversation
    conversation_id = Column(UUID(as_uuid=True), ForeignKey("conversations.id"), nullable=False, index=True)
    
    # Message details
    role = Column(String(20), nullable=False)  # user, assistant, system
    content = Column(Text, nullable=False)
    
    # Message metadata
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Processing metadata
    processing_time_ms = Column(Integer, nullable=True)
    token_count = Column(Integer, nullable=True)
    
    # RAG-specific metadata
    retrieval_results = Column(JSON, nullable=True)  # Context chunks used
    citations = Column(JSON, nullable=True)  # Citation metadata
    
    # OpenAI metadata
    openai_message_id = Column(String(255), nullable=True)  # OpenAI message ID
    finish_reason = Column(String(50), nullable=True)  # stop, length, content_filter, etc.
    
    # Message status and error handling
    status = Column(String(20), default="completed")  # processing, completed, failed
    error_message = Column(Text, nullable=True)
    
    # Relationship back to conversation
    conversation = relationship("Conversation", back_populates="messages")

    def __repr__(self):
        return f"<ConversationMessage(id={self.id}, conversation_id={self.conversation_id}, role={self.role})>"


def generate_conversation_title(first_message: str, max_length: int = 50) -> str:
    """
    Generate a conversation title from the first user message.
    
    Args:
        first_message: The first user message in the conversation
        max_length: Maximum length for the title
        
    Returns:
        A cleaned and truncated title
    """
    # Clean and truncate the message
    title = first_message.strip()
    
    # Remove newlines and extra spaces
    title = " ".join(title.split())
    
    # Truncate if too long
    if len(title) > max_length:
        title = title[:max_length-3] + "..."
    
    # Fallback for very short or empty messages
    if len(title) < 3:
        title = "New Conversation"
    
    return title