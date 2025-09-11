import os
import asyncio
import json
from typing import List, Dict, Any, Optional, AsyncGenerator
from abc import ABC, abstractmethod
import logging

from openai import AsyncAzureOpenAI
from app.embeddings import get_token_counter
from app.core.config import settings

logger = logging.getLogger(__name__)


class ChatProvider(ABC):
    """Abstract base class for chat providers."""
    
    @abstractmethod
    async def stream_chat(
        self, 
        messages: List[Dict[str, str]], 
        temperature: float = 0.1
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Generate streaming chat response."""
        pass


class AzureOpenAIChat(ChatProvider):
    """Azure OpenAI chat provider with streaming support."""
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        azure_endpoint: Optional[str] = None,
        deployment_name: Optional[str] = None,
        api_version: Optional[str] = None,
        max_retries: int = 3
    ):
        self.api_key = api_key or settings.AZURE_OPENAI_API_KEY
        self.azure_endpoint = azure_endpoint or settings.AZURE_OPENAI_ENDPOINT
        self.deployment_name = deployment_name or settings.AZURE_OPENAI_DEPLOYMENT_CHAT
        self.api_version = api_version or settings.AZURE_OPENAI_API_VERSION_CHAT
        self.max_retries = max_retries
        
        if not self.api_key or not self.azure_endpoint:
            logger.warning("Azure OpenAI credentials missing - provider will fail on actual use")
            # For testing, allow initialization without credentials
            self.client = None
        else:
            self.client = AsyncAzureOpenAI(
                api_key=self.api_key,
                azure_endpoint=self.azure_endpoint,
                api_version=self.api_version
            )
    
    async def stream_chat(
        self, 
        messages: List[Dict[str, str]], 
        temperature: float = 0.1
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Generate streaming chat response with proper error handling."""
        
        for attempt in range(self.max_retries):
            try:
                # HIPAA-safe logging - only log message count, not content
                logger.info(f"Starting chat stream with {len(messages)} messages (attempt {attempt + 1})")
                
                response = await self.client.chat.completions.create(
                    model=self.deployment_name,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=2000,
                    stream=True
                )
                
                # Stream the response
                async for chunk in response:
                    if chunk.choices and chunk.choices[0].delta:
                        delta = chunk.choices[0].delta
                        
                        # Check if this is the end of the stream
                        if chunk.choices[0].finish_reason:
                            yield {
                                "type": "done",
                                "finish_reason": chunk.choices[0].finish_reason
                            }
                            return
                        
                        # Yield content chunk
                        if delta.content:
                            yield {
                                "type": "content",
                                "content": delta.content
                            }
                
                # If we get here, stream completed successfully
                logger.info("Chat stream completed successfully")
                return
                
            except Exception as e:
                logger.warning(f"Chat attempt {attempt + 1} failed: {str(e)}")
                if attempt == self.max_retries - 1:
                    logger.error(f"All chat attempts failed after {self.max_retries} tries")
                    raise
                
                # Exponential backoff
                await asyncio.sleep(2 ** attempt)


class RAGComposer:
    """Handles RAG composition with prompt building and context management."""
    
    def __init__(self, chat_provider: ChatProvider):
        self.chat_provider = chat_provider
        self.token_counter = get_token_counter()
        self.max_context_tokens = 6000  # Conservative limit for context
    
    def build_system_prompt(self) -> str:
        """Build the system prompt with RAG instructions and citation requirements."""
        return """You are a helpful AI assistant for a healthcare organization. Your role is to answer questions using ONLY the provided context from internal documents.

CRITICAL RULES:
1. Use ONLY information from the provided context - never use external knowledge
2. If the context doesn't contain enough information to answer, say "I don't have enough context to answer that question"
3. Always cite your sources using the format: (Document Name • #ChunkNumber)
4. Keep answers concise and well-structured
5. Never make up information or speculate
6. For procedures, provide step-by-step instructions when available
7. Maintain professional medical terminology when appropriate

CITATION FORMAT:
- After each claim or fact, include: (Document Name • #ChunkNumber)
- Example: "Patients should apply ice for 15 minutes (Laser SOP • #3)"

Remember: Your responses must be grounded ONLY in the provided context."""
    
    def build_context_section(self, retrieval_results: List[Dict[str, Any]]) -> tuple[str, List[Dict[str, Any]]]:
        """
        Build context section from retrieval results with token management.
        
        Returns:
            tuple: (context_text, citation_metadata)
        """
        if not retrieval_results:
            return "", []
        
        context_parts = []
        citation_metadata = []
        total_tokens = 0
        
        for i, result in enumerate(retrieval_results):
            # Format the context entry
            doc_name = result['document_filename']
            chunk_idx = result['chunk_index']
            text = result['text']
            score = result['score']
            
            # Create citation metadata
            citation_info = {
                "index": i + 1,
                "document_name": doc_name,
                "chunk_index": chunk_idx,
                "score": score,
                "document_id": result['document_id']
            }
            
            # Format context entry
            context_entry = f"\n--- Source {i + 1}: {doc_name} • #{chunk_idx} (Score: {score:.3f}) ---\n{text}\n"
            
            # Check token limit
            entry_tokens = self.token_counter.count_tokens(context_entry)
            if total_tokens + entry_tokens > self.max_context_tokens:
                logger.info(f"Context truncated at {i} results due to token limit")
                break
            
            context_parts.append(context_entry)
            citation_metadata.append(citation_info)
            total_tokens += entry_tokens
        
        context_text = "\n".join(context_parts)
        return context_text, citation_metadata
    
    def build_rag_messages(
        self, 
        user_question: str, 
        retrieval_results: List[Dict[str, Any]]
    ) -> tuple[List[Dict[str, str]], List[Dict[str, Any]]]:
        """
        Build the complete message array for RAG chat.
        
        Returns:
            tuple: (messages, citation_metadata)
        """
        system_prompt = self.build_system_prompt()
        context_text, citation_metadata = self.build_context_section(retrieval_results)
        
        if not context_text:
            # No context available
            user_message = f"Question: {user_question}\n\nContext: No relevant documents found."
        else:
            user_message = f"Question: {user_question}\n\nContext:\n{context_text}\n\nPlease answer the question using only the provided context and include proper citations."
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message}
        ]
        
        return messages, citation_metadata
    
    async def stream_rag_response(
        self, 
        user_question: str, 
        retrieval_results: List[Dict[str, Any]]
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Generate streaming RAG response with citation metadata.
        
        Yields:
            Dict with type: 'content', 'citations', 'done', or 'error'
        """
        try:
            # Build messages
            messages, citation_metadata = self.build_rag_messages(user_question, retrieval_results)
            
            # Send citation metadata first
            if citation_metadata:
                yield {
                    "type": "citations",
                    "citations": citation_metadata
                }
            
            # Stream the chat response
            async for chunk in self.chat_provider.stream_chat(messages):
                yield chunk
                
        except Exception as e:
            logger.error(f"RAG streaming failed: {str(e)}")
            yield {
                "type": "error",
                "error": "Failed to generate response",
                "message": str(e)
            }


# Global instances
_chat_provider: Optional[ChatProvider] = None
_rag_composer: Optional[RAGComposer] = None


def get_chat_provider() -> ChatProvider:
    """Get the global chat provider instance."""
    global _chat_provider
    if _chat_provider is None:
        _chat_provider = AzureOpenAIChat()
    return _chat_provider


def get_rag_composer() -> RAGComposer:
    """Get the global RAG composer instance."""
    global _rag_composer
    if _rag_composer is None:
        chat_provider = get_chat_provider()
        _rag_composer = RAGComposer(chat_provider)
    return _rag_composer