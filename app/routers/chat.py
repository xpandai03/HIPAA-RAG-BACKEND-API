import asyncio
import json
import logging
import time
from typing import Dict, Any, List
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.core.security import require_api_key
from app.database import get_database
from app.embeddings import get_embedding_provider
from app.chat import get_rag_composer
from app.routers.retrieval import perform_semantic_search
from app.services.conversation import get_conversation_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", tags=["chat"])


class ChatRequest(BaseModel):
    """Chat request model for RAG-powered SSE streaming."""
    message: str = Field(..., min_length=1, max_length=4000, description="User question or query")
    k: int = Field(6, ge=1, le=10, description="Number of context chunks to retrieve")
    conversation_id: str | None = Field(None, max_length=100, description="Optional conversation ID")


@router.post("/chat/stream")
async def chat_stream(
    request: ChatRequest,
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """
    RAG-powered chat streaming endpoint with Azure OpenAI and citations.
    
    Phase 2B: Retrieves relevant context, composes grounded response, and streams
    with proper citation metadata.
    
    HIPAA Note: Query content not logged, only metadata for audit compliance.
    """
    # HIPAA-safe logging - no query content
    logger.info(
        "RAG chat stream requested",
        extra={
            "message_length": len(request.message),
            "k_chunks": request.k,
            "conversation_id": request.conversation_id,
            "has_conversation": request.conversation_id is not None
        }
    )
    
    if len(request.message.strip()) == 0:
        raise HTTPException(status_code=400, detail="Message cannot be empty")
    
    async def generate_rag_response():
        """Generate RAG-powered SSE stream with citations."""
        try:
            # Step 1: Retrieve relevant context
            retrieval_results = await perform_semantic_search(
                query=request.message,
                k=request.k,
                min_score=0.1,  # Minimum relevance threshold
                db=db
            )
            
            # Convert to dict format for RAG composer
            retrieval_dicts = []
            for result in retrieval_results:
                retrieval_dicts.append({
                    'document_id': result.document_id,
                    'document_filename': result.document_filename,
                    'chunk_index': result.chunk_index,
                    'text': result.text,
                    'score': result.score,
                    'meta': result.meta
                })
            
            # Log retrieval stats (HIPAA-safe)
            logger.info(
                "Context retrieved for RAG",
                extra={
                    "chunks_found": len(retrieval_dicts),
                    "avg_score": round(sum(r['score'] for r in retrieval_dicts) / len(retrieval_dicts), 3) if retrieval_dicts else 0
                }
            )
            
            # Step 2: Handle no context case
            if not retrieval_dicts:
                no_context_response = {
                    "type": "content",
                    "content": "I don't have enough context to answer that question. Please try rephrasing your query or ensure relevant documents have been uploaded and indexed."
                }
                yield f"data: {json.dumps(no_context_response)}\n\n"
                
                done_response = {"type": "done", "finish_reason": "no_context"}
                yield f"data: {json.dumps(done_response)}\n\n"
                yield "data: [DONE]\n\n"
                return
            
            # Step 3: Stream RAG response with citations
            rag_composer = get_rag_composer()
            
            async for chunk in rag_composer.stream_rag_response(request.message, retrieval_dicts):
                yield f"data: {json.dumps(chunk)}\n\n"
            
            # Signal end of stream
            yield "data: [DONE]\n\n"
            
        except HTTPException:
            # Re-raise HTTP exceptions
            raise
        except Exception as e:
            logger.error(f"RAG chat stream failed: {str(e)}")
            error_data = {
                "type": "error",
                "error": "Failed to generate response",
                "message": "An error occurred processing your request"
            }
            yield f"data: {json.dumps(error_data)}\n\n"
            yield "data: [DONE]\n\n"
    
    return StreamingResponse(
        generate_rag_response(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",  # Will be restricted by CORS middleware
        }
    )