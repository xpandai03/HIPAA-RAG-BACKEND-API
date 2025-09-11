import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import text, func
from pydantic import BaseModel

from app.core.security import require_api_key
from app.database import get_database
from app.models import Document, Chunk, Embedding
from app.embeddings import get_embedding_provider

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", tags=["retrieval"])


class RetrievalResult(BaseModel):
    """Single retrieval result with document context."""
    document_id: str
    document_filename: str
    chunk_index: int
    text: str
    score: float
    meta: dict | None = None


class RetrievalResponse(BaseModel):
    """Response model for retrieval queries."""
    query: str
    results: List[RetrievalResult]
    total_results: int
    processing_time_ms: float


@router.get("/retrieve", response_model=RetrievalResponse)
async def retrieve_documents(
    q: str = Query(..., description="Search query text"),
    k: int = Query(6, ge=1, le=50, description="Number of results to return (1-50)"),
    min_score: float = Query(0.0, ge=0.0, le=1.0, description="Minimum similarity score (0.0-1.0)"),
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """
    Semantic search over indexed documents using pgvector cosine similarity.
    
    Phase 2A: Returns relevant chunks with document metadata and similarity scores.
    
    HIPAA Notes:
    - Query text is not logged to prevent PHI exposure
    - Only document metadata and chunk indices returned
    - Similarity scores help with relevance ranking
    """
    
    if not q.strip():
        raise HTTPException(
            status_code=400,
            detail="Query parameter 'q' cannot be empty"
        )
    
    import time
    start_time = time.time()
    
    try:
        # Generate embedding for the query
        embedding_provider = get_embedding_provider()
        query_embeddings = await embedding_provider.embed_texts([q.strip()])
        
        if not query_embeddings:
            raise HTTPException(
                status_code=500,
                detail="Failed to generate query embedding"
            )
        
        query_vector = query_embeddings[0]
        
        # Perform vector similarity search using pgvector
        # Use cosine similarity (1 - cosine_distance) for scoring
        similarity_query = text("""
            SELECT 
                e.chunk_id,
                c.document_id,
                c.chunk_index,
                c.text,
                c.meta_json,
                d.filename,
                1 - (e.vector <=> :query_vector) as similarity_score
            FROM embeddings e
            JOIN chunks c ON e.chunk_id = c.id
            JOIN documents d ON c.document_id = d.id
            WHERE d.status = 'indexed'
              AND 1 - (e.vector <=> :query_vector) >= :min_score
            ORDER BY e.vector <=> :query_vector
            LIMIT :limit
        """)
        
        # Execute the similarity search
        result = db.execute(
            similarity_query,
            {
                'query_vector': query_vector,
                'min_score': min_score,
                'limit': k
            }
        ).fetchall()
        
        # Build response
        retrieval_results = []
        for row in result:
            retrieval_result = RetrievalResult(
                document_id=str(row.document_id),
                document_filename=row.filename,
                chunk_index=row.chunk_index,
                text=row.text,
                score=round(float(row.similarity_score), 4),
                meta=row.meta_json
            )
            retrieval_results.append(retrieval_result)
        
        processing_time = round((time.time() - start_time) * 1000, 2)
        
        # HIPAA-safe logging - no query content
        logger.info(
            "Retrieval query processed",
            extra={
                "query_length": len(q),
                "results_count": len(retrieval_results),
                "processing_time_ms": processing_time,
                "min_score": min_score,
                "k": k
            }
        )
        
        return RetrievalResponse(
            query=q,  # Return query in response for client reference
            results=retrieval_results,
            total_results=len(retrieval_results),
            processing_time_ms=processing_time
        )
        
    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"Retrieval query failed: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail="Internal server error during retrieval"
        )


@router.get("/retrieve/stats")
async def retrieval_stats(
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """Get statistics about the retrieval corpus."""
    try:
        # Count indexed documents and chunks
        indexed_docs = db.query(Document).filter(Document.status == 'indexed').count()
        total_chunks = db.query(Chunk).join(Document).filter(Document.status == 'indexed').count()
        total_embeddings = db.query(Embedding).join(Chunk).join(Document).filter(
            Document.status == 'indexed'
        ).count()
        
        # Get average chunk size
        avg_chunk_tokens = db.query(
            func.avg(Chunk.token_count)
        ).join(Document).filter(Document.status == 'indexed').scalar() or 0
        
        return {
            "indexed_documents": indexed_docs,
            "total_chunks": total_chunks,
            "total_embeddings": total_embeddings,
            "avg_chunk_tokens": round(float(avg_chunk_tokens), 1),
            "embedding_dimension": get_embedding_provider().get_dimension(),
            "search_ready": indexed_docs > 0
        }
        
    except Exception as e:
        logger.error(f"Error getting retrieval stats: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail="Error retrieving statistics"
        )


async def perform_semantic_search(
    query: str, 
    k: int = 6, 
    min_score: float = 0.0,
    db: Session = None
) -> List[RetrievalResult]:
    """
    Perform semantic search without HTTP response wrapping.
    Used internally by other modules like chat.
    """
    if not query.strip():
        return []
    
    try:
        # Generate embedding for the query
        embedding_provider = get_embedding_provider()
        query_embeddings = await embedding_provider.embed_texts([query.strip()])
        
        if not query_embeddings:
            return []
        
        query_vector = query_embeddings[0]
        
        # Perform vector similarity search
        similarity_query = text("""
            SELECT 
                e.chunk_id,
                c.document_id,
                c.chunk_index,
                c.text,
                c.meta_json,
                d.filename,
                1 - (e.vector <=> :query_vector) as similarity_score
            FROM embeddings e
            JOIN chunks c ON e.chunk_id = c.id
            JOIN documents d ON c.document_id = d.id
            WHERE d.status = 'indexed'
              AND 1 - (e.vector <=> :query_vector) >= :min_score
            ORDER BY e.vector <=> :query_vector
            LIMIT :limit
        """)
        
        # Execute the similarity search
        result = db.execute(
            similarity_query,
            {
                'query_vector': query_vector,
                'min_score': min_score,
                'limit': k
            }
        ).fetchall()
        
        # Build response
        retrieval_results = []
        for row in result:
            retrieval_result = RetrievalResult(
                document_id=str(row.document_id),
                document_filename=row.filename,
                chunk_index=row.chunk_index,
                text=row.text,
                score=round(float(row.similarity_score), 4),
                meta=row.meta_json
            )
            retrieval_results.append(retrieval_result)
        
        return retrieval_results
        
    except Exception as e:
        logger.error(f"Internal semantic search failed: {str(e)}")
        return []