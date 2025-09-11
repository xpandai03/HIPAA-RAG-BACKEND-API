"""Debug endpoints to test and fix the RAG pipeline."""
import logging
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.core.security import require_api_key
from app.database import get_database
from app.models import Document, Chunk, Embedding
from app.embeddings import get_embedding_provider

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/debug", tags=["debug"])


class TestDocumentRequest(BaseModel):
    text: str
    filename: str = "test-document.txt"


@router.post("/inject-test-document")
async def inject_test_document(
    request: TestDocumentRequest,
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """Inject a test document directly into the database for testing chat."""
    
    try:
        # Create document record
        document = Document(
            filename=request.filename,
            mime_type="text/plain",
            size_bytes=len(request.text.encode('utf-8')),
            bytes_sha256="test-hash-123",
            status="processing"
        )
        
        db.add(document)
        db.commit()
        db.refresh(document)
        
        # Create test chunks
        chunks_data = [
            {"text": request.text[:500], "index": 0},
            {"text": request.text[400:900] if len(request.text) > 400 else request.text, "index": 1}
        ]
        
        # Get embedding provider
        embedding_provider = get_embedding_provider()
        
        # Generate embeddings
        chunk_texts = [chunk["text"] for chunk in chunks_data]
        embeddings = await embedding_provider.embed_texts(chunk_texts)
        
        # Store chunks and embeddings
        for chunk_data, embedding_vector in zip(chunks_data, embeddings):
            # Create chunk
            chunk = Chunk(
                document_id=str(document.id),
                chunk_index=chunk_data["index"],
                text=chunk_data["text"],
                token_count=len(chunk_data["text"].split()),
                meta_json={"source_file": request.filename, "chunk_index": chunk_data["index"]}
            )
            db.add(chunk)
            db.flush()
            
            # Create embedding
            embedding = Embedding(
                chunk_id=chunk.id,
                vector=embedding_vector,
                model_name="text-embedding-3-large"
            )
            db.add(embedding)
        
        # Update document status
        document.status = "indexed"
        db.commit()
        
        return {
            "success": True,
            "document_id": str(document.id),
            "filename": request.filename,
            "chunks_created": len(chunks_data),
            "embeddings_created": len(embeddings)
        }
        
    except Exception as e:
        logger.error(f"Failed to inject test document: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to inject test document: {str(e)}")


@router.get("/stats")
async def debug_stats(
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """Get database statistics for debugging."""
    
    try:
        doc_count = db.query(Document).count()
        chunk_count = db.query(Chunk).count()
        embedding_count = db.query(Embedding).count()
        
        indexed_docs = db.query(Document).filter(Document.status == "indexed").count()
        
        return {
            "total_documents": doc_count,
            "indexed_documents": indexed_docs,
            "total_chunks": chunk_count,
            "total_embeddings": embedding_count
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database query failed: {str(e)}")


@router.post("/test-retrieval")
async def test_retrieval(
    query: str,
    k: int = 3,
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """Test the retrieval system directly."""
    
    try:
        from app.routers.retrieval import perform_semantic_search
        
        results = await perform_semantic_search(
            query=query,
            k=k,
            min_score=0.0,
            db=db
        )
        
        return {
            "query": query,
            "results_found": len(results),
            "results": [
                {
                    "document_filename": r.document_filename,
                    "chunk_index": r.chunk_index,
                    "score": r.score,
                    "text_preview": r.text[:100] + "..." if len(r.text) > 100 else r.text
                }
                for r in results
            ]
        }
    except Exception as e:
        logger.error(f"Retrieval test failed: {e}")
        raise HTTPException(status_code=500, detail=f"Retrieval failed: {str(e)}")