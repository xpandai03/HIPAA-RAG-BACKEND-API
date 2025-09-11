import logging
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.security import require_api_key
from app.database import get_database
from app.models import Document
from app.embeddings import get_embedding_provider

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/healthz")
async def health_check():
    """
    Health check endpoint for load balancer and monitoring.
    
    Returns basic service status without sensitive information.
    HIPAA compliant - no PHI exposure.
    """
    logger.debug("Health check requested")
    
    return {
        "ok": True,
        "service": settings.APP_NAME,
        "version": settings.VERSION
    }


@router.get("/v1/health/retrieve")
async def retrieval_health(
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """
    Health check for retrieval system.
    Returns 200 even with empty index to verify system is working.
    """
    try:
        # Simple database connectivity test
        total_docs = db.query(Document).count()
        indexed_docs = db.query(Document).filter(Document.status == 'indexed').count()
        
        return {
            "ok": True,
            "retrieval_ready": True,
            "total_documents": total_docs,
            "indexed_documents": indexed_docs,
            "embedding_dimension": get_embedding_provider().get_dimension()
        }
    except Exception as e:
        logger.error(f"Retrieval health check failed: {str(e)}")
        raise HTTPException(
            status_code=503,
            detail="Retrieval system unavailable"
        )


@router.post("/v1/test/embed")
async def test_embedding(
    _: bool = Depends(require_api_key)
):
    """
    Test endpoint for embedding generation.
    Dev-only endpoint to verify Azure OpenAI connectivity.
    """
    try:
        embedding_provider = get_embedding_provider()
        test_embeddings = await embedding_provider.embed_texts(["hello world"])
        
        if not test_embeddings or len(test_embeddings) != 1:
            raise Exception("Invalid embedding response")
        
        return {
            "ok": True,
            "embedding_test": "passed",
            "vector_length": len(test_embeddings[0]),
            "expected_dimension": embedding_provider.get_dimension(),
            "model": settings.AZURE_OPENAI_DEPLOYMENT_EMBED
        }
    except Exception as e:
        logger.error(f"Embedding test failed: {str(e)}")
        raise HTTPException(
            status_code=503,
            detail=f"Embedding service unavailable: {str(e)}"
        )