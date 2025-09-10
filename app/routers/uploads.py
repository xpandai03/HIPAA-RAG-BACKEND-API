import logging
from typing import List
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from app.core.security import require_api_key

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", tags=["uploads"])


class UploadResponse(BaseModel):
    """Response model for file uploads."""
    filename: str
    size_bytes: int
    mime_type: str | None
    status: str


# HIPAA-safe file types for Phase 1 validation
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",  # .docx
    "application/msword",  # .doc
    "text/plain",
    "text/markdown",
    "image/jpeg",
    "image/png"
}

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB limit


@router.post("/uploads", response_model=UploadResponse)
async def upload_file(
    file: UploadFile = File(..., description="Document file to upload"),
    _: bool = Depends(require_api_key)
):
    """
    File upload endpoint for document ingestion.
    
    Phase 1: Validates and accepts files without processing.
    Phase 2: Will add chunking, embedding, and vector storage.
    
    HIPAA Notes:
    - File content is not logged or stored permanently yet
    - Only metadata logged for audit trail
    - File types restricted to prevent executable uploads
    """
    
    # Validate file size
    if file.size and file.size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum size: {MAX_FILE_SIZE // 1024 // 1024}MB"
        )
    
    # Validate MIME type
    if file.content_type not in ALLOWED_MIME_TYPES:
        logger.warning(
            "Rejected file upload - invalid MIME type",
            extra={
                "filename": file.filename,
                "mime_type": file.content_type,
                "allowed_types": list(ALLOWED_MIME_TYPES)
            }
        )
        raise HTTPException(
            status_code=400,
            detail=f"File type '{file.content_type}' not allowed. Supported: PDF, DOCX, DOC, TXT, MD, JPG, PNG"
        )
    
    # Read file content (Phase 1: validate only, don't store)
    try:
        content = await file.read()
        actual_size = len(content)
        
        # Log upload metadata (HIPAA compliant - no content)
        logger.info(
            "File upload received",
            extra={
                "filename": file.filename,
                "declared_size": file.size,
                "actual_size": actual_size,
                "mime_type": file.content_type,
                "status": "validated"
            }
        )
        
        # Phase 1: Return success without processing
        return UploadResponse(
            filename=file.filename or "unknown",
            size_bytes=actual_size,
            mime_type=file.content_type,
            status="received"  # Phase 2: will be "processing" -> "indexed"
        )
        
    except Exception as e:
        logger.error(
            "File upload processing failed",
            extra={
                "filename": file.filename,
                "error": str(e)
            }
        )
        raise HTTPException(
            status_code=500,
            detail="File upload processing failed"
        )


@router.get("/uploads/status")
async def upload_status(_: bool = Depends(require_api_key)):
    """
    Get upload processing status.
    Phase 1: Returns placeholder data.
    """
    return {
        "total_documents": 0,
        "processing": 0,
        "indexed": 0,
        "errors": 0,
        "storage_used_mb": 0
    }