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
from app.models import Conversation, ConversationMessage

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", tags=["chat"])


class ChatRequest(BaseModel):
    """Chat request model for RAG-powered SSE streaming with conversation threading."""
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
    RAG-powered chat streaming endpoint with conversation threading and OpenAI Assistant integration.
    
    Phase 2B+: Maintains conversation state, retrieves relevant context, and streams
    responses with proper citation metadata and conversation memory.
    
    HIPAA Note: Query content not logged, only metadata for audit compliance.
    """
    start_time = time.time()
    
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
    
    async def generate_threaded_rag_response():
        """Generate RAG-powered SSE stream with conversation threading."""
        conversation = None
        conversation_service = get_conversation_service()
        
        try:
            # Step 1: Get or create conversation
            conversation, is_new = await conversation_service.get_or_create_conversation(
                conversation_id=request.conversation_id,
                user_message=request.message,
                db=db
            )
            
            # Send conversation metadata
            yield f"data: {json.dumps({'type': 'conversation', 'conversation_id': str(conversation.id), 'is_new': is_new})}\n\n"
            
            # Step 2: Add user message to conversation
            await conversation_service.add_message_to_conversation(
                conversation=conversation,
                role="user",
                content=request.message,
                db=db
            )
            
            # Step 3: Get conversation history for context
            message_history = conversation_service.get_conversation_history(
                conversation=conversation,
                db=db,
                limit=10  # Last 10 messages for context
            )
            
            # Step 4: Retrieve relevant context using RAG
            retrieval_results = await perform_semantic_search(
                query=request.message,
                k=request.k,
                min_score=0.1,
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
                "Context retrieved for threaded RAG",
                extra={
                    "conversation_id": str(conversation.id),
                    "chunks_found": len(retrieval_results),
                    "message_history_count": len(message_history),
                    "avg_score": sum(r.score for r in retrieval_results) / len(retrieval_results) if retrieval_results else 0
                }
            )
            
            # Step 5: Handle case where no relevant context is found
            if not retrieval_dicts:
                no_context_response = "I don't have enough context to answer that question. Please try rephrasing your query or ensure relevant documents have been uploaded and indexed."
                
                # Send response
                yield f"data: {json.dumps({'type': 'content', 'content': no_context_response})}\n\n"
                yield f"data: {json.dumps({'type': 'done', 'finish_reason': 'no_context'})}\n\n"
                
                # Save assistant response to conversation
                processing_time = int((time.time() - start_time) * 1000)
                await conversation_service.add_message_to_conversation(
                    conversation=conversation,
                    role="assistant",
                    content=no_context_response,
                    db=db,
                    processing_time_ms=processing_time,
                    finish_reason="no_context"
                )
                
                yield "data: [DONE]\n\n"
                return
            
            # Step 6: Build enhanced context with conversation history
            rag_composer = get_rag_composer()
            
            # Create conversation-aware prompt by including relevant message history
            conversation_context = ""
            if len(message_history) > 1:  # More than just the current user message
                conversation_context = "\n\nPrevious conversation context:\n"
                for msg in message_history[-6:]:  # Last 3 exchanges (6 messages)
                    if msg.role in ["user", "assistant"]:
                        conversation_context += f"{msg.role.title()}: {msg.content[:200]}...\n"
            
            enhanced_query = request.message
            if conversation_context:
                enhanced_query = f"{request.message}\n\nConversation context:{conversation_context}"
            
            # Step 7: Stream RAG response with conversation awareness
            assistant_content = ""
            citations_metadata = None
            
            async for chunk in rag_composer.stream_rag_response(enhanced_query, retrieval_dicts):
                if chunk["type"] == "error":
                    yield f"data: {json.dumps(chunk)}\n\n"
                    yield "data: [DONE]\n\n"
                    return
                
                # Collect assistant content and citations
                if chunk["type"] == "content":
                    assistant_content += chunk["content"]
                elif chunk["type"] == "citations":
                    citations_metadata = chunk["citations"]
                
                yield f"data: {json.dumps(chunk)}\n\n"
                
                if chunk["type"] == "done":
                    # Step 8: Save assistant response to conversation
                    processing_time = int((time.time() - start_time) * 1000)
                    await conversation_service.add_message_to_conversation(
                        conversation=conversation,
                        role="assistant",
                        content=assistant_content,
                        db=db,
                        processing_time_ms=processing_time,
                        retrieval_results=retrieval_dicts,
                        citations=citations_metadata,
                        finish_reason=chunk.get("finish_reason", "stop")
                    )
                    
                    yield "data: [DONE]\n\n"
                    return
                    
        except Exception as e:
            logger.error(f"Threaded RAG streaming error: {str(e)}")
            
            # Try to save error to conversation if we have one
            if conversation:
                try:
                    await conversation_service.add_message_to_conversation(
                        conversation=conversation,
                        role="assistant",
                        content="I encountered an error processing your request. Please try again.",
                        db=db,
                        processing_time_ms=int((time.time() - start_time) * 1000),
                        finish_reason="error"
                    )
                except Exception as save_error:
                    logger.error(f"Failed to save error message: {save_error}")
            
            error_chunk = {
                "type": "error",
                "error": "Internal server error",
                "message": "Failed to generate response"
            }
            yield f"data: {json.dumps(error_chunk)}\n\n"
            yield "data: [DONE]\n\n"
    
    return StreamingResponse(
        generate_threaded_rag_response(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "*",
        }
    )


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str,
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """Get conversation details and message history."""
    try:
        from uuid import UUID
        conv_uuid = UUID(conversation_id)
        
        conversation = db.query(Conversation).filter(
            Conversation.id == conv_uuid,
            Conversation.status == "active"
        ).first()
        
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        conversation_service = get_conversation_service()
        messages = conversation_service.get_conversation_history(
            conversation=conversation,
            db=db,
            limit=50
        )
        
        return {
            "conversation_id": str(conversation.id),
            "title": conversation.title,
            "created_at": conversation.created_at.isoformat(),
            "updated_at": conversation.updated_at.isoformat(),
            "message_count": len(messages),
            "messages": [
                {
                    "id": str(msg.id),
                    "role": msg.role,
                    "content": msg.content,
                    "created_at": msg.created_at.isoformat(),
                    "processing_time_ms": msg.processing_time_ms,
                    "citations": msg.citations
                }
                for msg in messages
            ]
        }
        
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid conversation ID format")
    except Exception as e:
        logger.error(f"Error getting conversation {conversation_id}: {e}")
        raise HTTPException(status_code=500, detail="Error retrieving conversation")


@router.delete("/conversations/{conversation_id}")
async def archive_conversation(
    conversation_id: str,
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """Archive (soft delete) a conversation."""
    conversation_service = get_conversation_service()
    success = await conversation_service.archive_conversation(
        conversation_id=conversation_id,
        db=db
    )
    
    if success:
        return {"message": "Conversation archived successfully"}
    else:
        raise HTTPException(status_code=404, detail="Conversation not found")