import logging
import hashlib
from typing import List
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session
from sqlalchemy import func
from pydantic import BaseModel
from app.core.security import require_api_key
from app.database import get_database
from app.models import Document
from app.worker import enqueue_document_processing

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", tags=["uploads"])


class UploadResponse(BaseModel):
    """Response model for file uploads."""
    document_id: str
    filename: str
    size_bytes: int
    mime_type: str | None
    status: str
    job_id: str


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
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """
    File upload endpoint for document ingestion with background processing.
    
    Phase 2A: Validates files, creates document record, and enqueues for processing.
    
    HIPAA Notes:
    - File content is processed asynchronously and securely
    - Only metadata logged for audit trail
    - File types restricted to prevent executable uploads
    - SHA256 hash prevents duplicate processing
    """
    
    # Validate file size first (before reading content)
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
    
    try:
        # Read and validate file content
        content = await file.read()
        actual_size = len(content)
        
        # Double-check size after reading
        if actual_size > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail=f"File too large. Maximum size: {MAX_FILE_SIZE // 1024 // 1024}MB"
            )
        
        # Generate SHA256 hash for deduplication
        file_hash = hashlib.sha256(content).hexdigest()
        
        # Check if file already exists
        existing_doc = db.query(Document).filter(Document.bytes_sha256 == file_hash).first()
        if existing_doc:
            logger.info(f"Duplicate file upload detected: {file_hash}")
            return UploadResponse(
                document_id=str(existing_doc.id),
                filename=existing_doc.filename,
                size_bytes=existing_doc.size_bytes,
                mime_type=existing_doc.mime_type,
                status=existing_doc.status,
                job_id="duplicate"
            )
        
        # Create document record
        document = Document(
            filename=file.filename or "unknown",
            mime_type=file.content_type or "application/octet-stream",
            size_bytes=actual_size,
            bytes_sha256=file_hash,
            status="uploaded"
        )
        
        db.add(document)
        db.commit()
        db.refresh(document)
        
        # Process document immediately (sync) to fix chat functionality
        try:
            from app.worker import processor
            import asyncio
            
            # Process document synchronously
            success = await processor.process_document(
                str(document.id),
                content,
                document.filename
            )
            
            job_id = "sync_processed" if success else "sync_failed"
            
        except Exception as e:
            logger.error(f"Synchronous document processing failed: {e}")
            job_id = "sync_error"
        
        # Log upload metadata (HIPAA compliant - no content)
        logger.info(
            "File upload received and queued for processing",
            extra={
                "document_id": str(document.id),
                "filename": file.filename,
                "size_bytes": actual_size,
                "mime_type": file.content_type,
                "job_id": job_id,
                "sha256": file_hash[:16] + "..."  # Log partial hash for debugging
            }
        )
        
        return UploadResponse(
            document_id=str(document.id),
            filename=document.filename,
            size_bytes=actual_size,
            mime_type=file.content_type,
            status="uploaded",
            job_id=job_id
        )
        
    except HTTPException:
        # Re-raise HTTP exceptions (like file too large)
        raise
    except Exception as e:
        logger.error(
            "File upload processing failed",
            extra={
                "filename": file.filename,
                "error": str(e)
            }
        )
        # Rollback any database changes
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Internal server error"
        )


@router.get("/uploads/status")
async def upload_status(
    db: Session = Depends(get_database),
    _: bool = Depends(require_api_key)
):
    """Get upload processing status with real database counts."""
    try:
        # Count documents by status
        total_docs = db.query(Document).count()
        processing_docs = db.query(Document).filter(Document.status == 'processing').count()
        indexed_docs = db.query(Document).filter(Document.status == 'indexed').count()
        failed_docs = db.query(Document).filter(Document.status == 'failed').count()
        
        # Calculate storage usage
        total_bytes = db.query(Document).with_entities(
            func.sum(Document.size_bytes)
        ).scalar() or 0
        storage_mb = round(total_bytes / (1024 * 1024), 2)
        
        return {
            "total_documents": total_docs,
            "processing": processing_docs,
            "indexed": indexed_docs,
            "errors": failed_docs,
            "storage_used_mb": storage_mb
        }
    except Exception as e:
        logger.error(f"Error getting upload status: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail="Error retrieving status"
        )