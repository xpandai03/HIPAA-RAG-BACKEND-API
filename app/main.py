import logging
import sys
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
import uvicorn

from app.core.config import settings
from app.routers import health, uploads, retrieval, debug
from app.routers import chat


# Configure structured logging for HIPAA compliance
def setup_logging():
    """Setup structured JSON logging for production HIPAA compliance."""
    log_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    
    logging.basicConfig(
        level=getattr(logging, settings.LOG_LEVEL),
        format=log_format,
        handlers=[
            logging.StreamHandler(sys.stdout)
        ]
    )
    
    # Suppress uvicorn access logs in production (use structured logging instead)
    if not settings.DEBUG:
        logging.getLogger("uvicorn.access").disabled = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan management."""
    # Startup
    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info(
        "Starting HIPAA RAG API",
        extra={
            "version": settings.VERSION,
            "environment": "development" if settings.DEBUG else "production"
        }
    )
    yield
    # Shutdown
    logger.info("Shutting down HIPAA RAG API")


# Create FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="HIPAA-compliant RAG API for secure document chat",
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,  # Disable docs in production
    redoc_url="/redoc" if settings.DEBUG else None,
)

# Security middleware
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["*"]  # Configure specific hosts in production
)

# CORS middleware - restrict to known frontend origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)


# Global exception handler for HIPAA compliance
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler that prevents PHI leakage in error responses."""
    logger = logging.getLogger(__name__)
    
    logger.error(
        "Unhandled exception",
        extra={
            "path": request.url.path,
            "method": request.method,
            "client_ip": request.client.host if request.client else "unknown",
            "error_type": type(exc).__name__,
            "error_message": str(exc)
        },
        exc_info=True
    )
    
    # Return generic error message to prevent information disclosure
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "message": "An error occurred processing your request"
        }
    )


# Request logging middleware for audit trail
@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log all requests for HIPAA audit compliance."""
    logger = logging.getLogger(__name__)
    
    # Log request (without body content to prevent PHI exposure)
    logger.info(
        "Request received",
        extra={
            "method": request.method,
            "path": request.url.path,
            "client_ip": request.client.host if request.client else "unknown",
            "user_agent": request.headers.get("user-agent", "unknown"),
            "content_length": request.headers.get("content-length", 0)
        }
    )
    
    response = await call_next(request)
    
    # Log response
    logger.info(
        "Response sent",
        extra={
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "response_time_ms": "unknown"  # Add timing middleware in Phase 2
        }
    )
    
    return response


# Include routers
app.include_router(health.router)
app.include_router(chat.router)  
app.include_router(uploads.router)
app.include_router(retrieval.router)
app.include_router(debug.router)


# Root endpoint
@app.get("/")
async def root():
    """Root endpoint with basic API information."""
    return {
        "service": settings.APP_NAME,
        "version": settings.VERSION,
        "status": "online",
        "endpoints": {
            "health": "/healthz",
            "chat": "/v1/chat/stream",
            "uploads": "/v1/uploads",
            "docs": "/docs" if settings.DEBUG else "disabled"
        }
    }


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level=settings.LOG_LEVEL.lower()
    )