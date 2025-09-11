"""
Conversation management service for OpenAI Assistant API integration.

This service handles conversation threading, message history, and OpenAI Assistant
API interactions for maintaining conversation state across multiple messages.
"""

import logging
import time
from typing import List, Dict, Any, Optional, Tuple
from uuid import UUID
from sqlalchemy.orm import Session
from openai import AsyncAzureOpenAI

from app.models import Conversation, ConversationMessage, generate_conversation_title
from app.core.config import settings

logger = logging.getLogger(__name__)


class ConversationService:
    """
    Service for managing conversations with OpenAI Assistant API integration.
    
    This service handles:
    - Creating and managing OpenAI Assistant threads
    - Storing conversation history in the database
    - Retrieving conversation context for RAG responses
    - Managing conversation state and metadata
    """
    
    def __init__(self):
        # Initialize OpenAI client for Assistant API
        if settings.AZURE_OPENAI_API_KEY and settings.AZURE_OPENAI_ENDPOINT:
            self.openai_client = AsyncAzureOpenAI(
                api_key=settings.AZURE_OPENAI_API_KEY,
                azure_endpoint=settings.AZURE_OPENAI_ENDPOINT,
                api_version=settings.AZURE_OPENAI_API_VERSION_CHAT
            )
        else:
            logger.warning("Azure OpenAI credentials missing - Assistant features will not work")
            self.openai_client = None
    
    async def get_or_create_conversation(
        self, 
        conversation_id: Optional[str],
        user_message: str,
        db: Session,
        user_id: Optional[str] = None
    ) -> Tuple[Conversation, bool]:
        """
        Get existing conversation or create a new one with OpenAI thread.
        
        Args:
            conversation_id: Optional existing conversation ID
            user_message: The user message (for title generation if new)
            db: Database session
            user_id: Optional user identifier
            
        Returns:
            Tuple of (Conversation object, is_new_conversation)
        """
        if conversation_id:
            # Try to get existing conversation
            try:
                conv_uuid = UUID(conversation_id)
                conversation = db.query(Conversation).filter(
                    Conversation.id == conv_uuid,
                    Conversation.status == "active"
                ).first()
                
                if conversation:
                    return conversation, False
                else:
                    logger.warning(f"Conversation {conversation_id} not found, creating new")
            except ValueError:
                logger.warning(f"Invalid conversation ID format: {conversation_id}")
        
        # Create new conversation
        conversation = await self._create_new_conversation(
            user_message=user_message,
            db=db,
            user_id=user_id
        )
        
        return conversation, True
    
    async def _create_new_conversation(
        self,
        user_message: str,
        db: Session,
        user_id: Optional[str] = None
    ) -> Conversation:
        """Create a new conversation with OpenAI Assistant thread."""
        
        # Create OpenAI Assistant thread if client is available
        thread_id = None
        if self.openai_client:
            try:
                thread = await self.openai_client.beta.threads.create()
                thread_id = thread.id
                logger.info(f"Created OpenAI thread: {thread_id}")
            except Exception as e:
                logger.error(f"Failed to create OpenAI thread: {e}")
                # Continue without thread - we'll use basic chat completion
        
        # Generate conversation title
        title = generate_conversation_title(user_message)
        
        # Create conversation metadata
        metadata = {
            "created_by": "hipaa_rag_api",
            "version": "1.0",
            "has_openai_thread": thread_id is not None,
            "rag_settings": {
                "default_k": 6,
                "min_score": 0.1,
                "max_tokens": 2000
            }
        }
        
        # Create conversation record
        conversation = Conversation(
            thread_id=thread_id,
            title=title,
            user_id=user_id,
            status="active",
            meta_json=metadata
        )
        
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
        
        logger.info(f"Created conversation {conversation.id} with title: {title}")
        return conversation
    
    async def add_message_to_conversation(
        self,
        conversation: Conversation,
        role: str,
        content: str,
        db: Session,
        processing_time_ms: Optional[int] = None,
        retrieval_results: Optional[List[Dict]] = None,
        citations: Optional[List[Dict]] = None,
        finish_reason: Optional[str] = None
    ) -> ConversationMessage:
        """
        Add a message to the conversation and optionally to OpenAI thread.
        
        Args:
            conversation: The conversation object
            role: Message role (user, assistant, system)
            content: Message content
            db: Database session
            processing_time_ms: Time taken to process the message
            retrieval_results: RAG retrieval results
            citations: Citation metadata
            finish_reason: OpenAI finish reason
            
        Returns:
            Created ConversationMessage object
        """
        start_time = time.time()
        
        # Add message to OpenAI thread if available
        openai_message_id = None
        if self.openai_client and conversation.thread_id and role in ["user", "assistant"]:
            try:
                # For user messages, add to thread
                if role == "user":
                    message = await self.openai_client.beta.threads.messages.create(
                        thread_id=conversation.thread_id,
                        role=role,
                        content=content
                    )
                    openai_message_id = message.id
                # For assistant messages, we'll add them after generation
                elif role == "assistant":
                    message = await self.openai_client.beta.threads.messages.create(
                        thread_id=conversation.thread_id,
                        role=role,
                        content=content
                    )
                    openai_message_id = message.id
                    
            except Exception as e:
                logger.error(f"Failed to add message to OpenAI thread: {e}")
                # Continue without OpenAI thread integration
        
        # Create message record
        message = ConversationMessage(
            conversation_id=conversation.id,
            role=role,
            content=content,
            processing_time_ms=processing_time_ms,
            retrieval_results=retrieval_results,
            citations=citations,
            openai_message_id=openai_message_id,
            finish_reason=finish_reason,
            status="completed"
        )
        
        db.add(message)
        db.commit()
        db.refresh(message)
        
        # Update conversation timestamp
        conversation.updated_at = message.created_at
        db.commit()
        
        total_time = int((time.time() - start_time) * 1000)
        logger.info(f"Added {role} message to conversation {conversation.id} (took {total_time}ms)")
        
        return message
    
    def get_conversation_history(
        self,
        conversation: Conversation,
        db: Session,
        limit: int = 20
    ) -> List[ConversationMessage]:
        """
        Get conversation message history.
        
        Args:
            conversation: The conversation object
            db: Database session
            limit: Maximum number of messages to return
            
        Returns:
            List of ConversationMessage objects in chronological order
        """
        messages = db.query(ConversationMessage).filter(
            ConversationMessage.conversation_id == conversation.id
        ).order_by(ConversationMessage.created_at.asc()).limit(limit).all()
        
        return messages
    
    def format_conversation_context(
        self,
        messages: List[ConversationMessage],
        include_system_prompt: bool = True
    ) -> List[Dict[str, str]]:
        """
        Format conversation messages for OpenAI API.
        
        Args:
            messages: List of conversation messages
            include_system_prompt: Whether to include system prompt
            
        Returns:
            List of message dictionaries for OpenAI API
        """
        formatted_messages = []
        
        if include_system_prompt:
            formatted_messages.append({
                "role": "system",
                "content": self._get_rag_system_prompt()
            })
        
        for message in messages:
            if message.role in ["user", "assistant"]:
                formatted_messages.append({
                    "role": message.role,
                    "content": message.content
                })
        
        return formatted_messages
    
    def _get_rag_system_prompt(self) -> str:
        """Get the RAG system prompt for conversations."""
        return """You are a helpful AI assistant for a healthcare organization. Your role is to answer questions using ONLY the provided context from internal documents.

CRITICAL RULES:
1. Use ONLY information from the provided context - never use external knowledge
2. If the context doesn't contain enough information to answer, say "I don't have enough context to answer that question"
3. Always cite your sources using the format: (Document Name • #ChunkNumber)
4. Keep answers concise and well-structured
5. Never make up information or speculate
6. For procedures, provide step-by-step instructions when available
7. Maintain professional medical terminology when appropriate
8. Remember our conversation history and refer to previous messages when relevant

CITATION FORMAT:
- After each claim or fact, include: (Document Name • #ChunkNumber)
- Example: "Patients should apply ice for 15 minutes (Laser SOP • #3)"

Remember: Your responses must be grounded ONLY in the provided context, but you should maintain conversation continuity."""
    
    async def archive_conversation(
        self,
        conversation_id: str,
        db: Session
    ) -> bool:
        """
        Archive a conversation (soft delete).
        
        Args:
            conversation_id: The conversation ID to archive
            db: Database session
            
        Returns:
            True if successfully archived, False otherwise
        """
        try:
            conv_uuid = UUID(conversation_id)
            conversation = db.query(Conversation).filter(
                Conversation.id == conv_uuid
            ).first()
            
            if conversation:
                conversation.status = "archived"
                db.commit()
                logger.info(f"Archived conversation {conversation_id}")
                return True
            else:
                logger.warning(f"Conversation {conversation_id} not found for archiving")
                return False
                
        except ValueError:
            logger.error(f"Invalid conversation ID format: {conversation_id}")
            return False
        except Exception as e:
            logger.error(f"Error archiving conversation {conversation_id}: {e}")
            return False


# Global instance
_conversation_service: Optional[ConversationService] = None


def get_conversation_service() -> ConversationService:
    """Get the global conversation service instance."""
    global _conversation_service
    if _conversation_service is None:
        _conversation_service = ConversationService()
    return _conversation_service