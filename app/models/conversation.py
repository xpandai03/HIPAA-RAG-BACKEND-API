"""
Conversation and Message models for chat threading support.

This module handles conversation state management and message history
for multi-turn conversations with OpenAI Assistant API integration.
"""

import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import Column, String, Text, DateTime, ForeignKey, Integer, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID

from app.database import Base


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
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Optional user/session identification (for future multi-user support)
    user_id = Column(String(100), nullable=True, index=True)
    
    # Conversation status
    status = Column(String(20), default="active")  # active, archived, deleted
    
    # Conversation metadata (RAG settings, preferences, etc.)
    metadata = Column(JSON, nullable=True)
    
    # Relationship to messages
    messages = relationship("ConversationMessage", back_populates="conversation", cascade="all, delete-orphan")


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
    created_at = Column(DateTime, default=datetime.utcnow)
    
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


# Utility functions for conversation management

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


def create_conversation_metadata(
    rag_settings: Optional[dict] = None,
    user_preferences: Optional[dict] = None
) -> dict:
    """
    Create conversation metadata dictionary.
    
    Args:
        rag_settings: RAG-specific settings (k, min_score, etc.)
        user_preferences: User preferences for the conversation
        
    Returns:
        Metadata dictionary
    """
    metadata = {
        "created_by": "hipaa_rag_api",
        "version": "1.0",
        "rag_settings": rag_settings or {
            "default_k": 6,
            "min_score": 0.1,
            "max_tokens": 2000
        },
        "user_preferences": user_preferences or {}
    }
    
    return metadata