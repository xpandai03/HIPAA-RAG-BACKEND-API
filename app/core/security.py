import logging
from fastapi import Depends, Header, HTTPException, Request
from app.core.config import settings

logger = logging.getLogger(__name__)


async def require_api_key(
    request: Request,
    x_api_key: str = Header(..., alias="x-api-key", description="API key for authentication")
) -> bool:
    """
    Validate API key from x-api-key header.
    
    HIPAA Note: Logs authentication attempts without exposing key material.
    """
    client_ip = request.client.host if request.client else "unknown"
    
    if x_api_key != settings.API_KEY:
        logger.warning(
            "Invalid API key attempt",
            extra={
                "client_ip": client_ip,
                "user_agent": request.headers.get("user-agent", "unknown"),
                "path": request.url.path
            }
        )
        raise HTTPException(
            status_code=401,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    
    logger.info(
        "API key validated",
        extra={
            "client_ip": client_ip,
            "path": request.url.path
        }
    )
    return True