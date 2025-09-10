import logging
from fastapi import APIRouter
from app.core.config import settings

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