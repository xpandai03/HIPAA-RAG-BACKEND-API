#!/usr/bin/env python3
"""
Background worker module for document processing.
Usage: python -m app.worker
"""
import os
import asyncio
import hashlib
import logging
from typing import Optional, List, Dict, Any
from pathlib import Path
import io

import redis
from rq import Queue, Worker
from sqlalchemy.orm import Session
# import magic  # Temporarily disabled for testing
import pypdf

from .database import SessionLocal
from .models import Document, Chunk, Embedding
from .embeddings import get_embedding_provider, get_token_counter
from .core.config import settings

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Redis connection
redis_conn = redis.from_url(settings.REDIS_URL)
task_queue = Queue('ingestion', connection=redis_conn)


class DocumentProcessor:
    """Handles document parsing, chunking, and embedding."""
    
    def __init__(self):
        self.embedding_provider = get_embedding_provider()
        self.token_counter = get_token_counter()
        self.max_file_size = 10 * 1024 * 1024  # 10MB limit
    
    async def process_document(self, document_id: str, file_content: bytes, filename: str) -> bool:
        """
        Process a document: parse -> chunk -> embed -> store.
        
        Args:
            document_id: UUID of the document record
            file_content: Raw file bytes
            filename: Original filename
            
        Returns:
            True if processing succeeded, False otherwise
        """
        db = SessionLocal()
        
        try:
            # Get document record
            document = db.query(Document).filter(Document.id == document_id).first()
            if not document:
                logger.error(f"Document {document_id} not found")
                return False
            
            # Update status to processing
            document.status = 'processing'
            db.commit()
            
            # Validate file size
            if len(file_content) > self.max_file_size:
                logger.error(f"File too large: {len(file_content)} bytes")
                document.status = 'failed'
                db.commit()
                return False
            
            # Parse document text
            text = await self._parse_document(file_content, filename, document.mime_type)
            if not text:
                logger.error(f"Failed to parse document {document_id}")
                document.status = 'failed'
                db.commit()
                return False
            
            # Chunk the text
            chunks = self._chunk_text(text, filename)
            if not chunks:
                logger.error(f"No chunks generated for document {document_id}")
                document.status = 'failed'
                db.commit()
                return False
            
            logger.info(f"Generated {len(chunks)} chunks for document {document_id}")
            
            # Generate embeddings
            chunk_texts = [chunk['text'] for chunk in chunks]
            embeddings = await self.embedding_provider.embed_texts(chunk_texts)
            
            if len(embeddings) != len(chunks):
                logger.error(f"Embedding count mismatch for document {document_id}")
                document.status = 'failed'
                db.commit()
                return False
            
            # Store chunks and embeddings
            await self._store_chunks_and_embeddings(db, document_id, chunks, embeddings)
            
            # Update document status
            document.status = 'indexed'
            db.commit()
            
            logger.info(f"Successfully processed document {document_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error processing document {document_id}: {str(e)}")
            if 'document' in locals():
                document.status = 'failed'
                db.commit()
            return False
        finally:
            db.close()
    
    async def _parse_document(self, file_content: bytes, filename: str, mime_type: str) -> Optional[str]:
        """Parse document content based on MIME type."""
        try:
            if mime_type == 'text/plain' or filename.endswith('.txt'):
                return file_content.decode('utf-8', errors='ignore')
            
            elif mime_type == 'application/pdf' or filename.endswith('.pdf'):
                return await self._parse_pdf(file_content)
            
            else:
                logger.warning(f"Unsupported file type: {mime_type}")
                return None
                
        except Exception as e:
            logger.error(f"Error parsing document {filename}: {str(e)}")
            return None
    
    async def _parse_pdf(self, file_content: bytes) -> Optional[str]:
        """Parse PDF content safely."""
        try:
            pdf_file = io.BytesIO(file_content)
            reader = pypdf.PdfReader(pdf_file)
            
            text_parts = []
            for page_num, page in enumerate(reader.pages):
                try:
                    page_text = page.extract_text()
                    if page_text.strip():
                        text_parts.append(page_text)
                except Exception as e:
                    logger.warning(f"Error extracting page {page_num}: {str(e)}")
                    continue
            
            return '\n\n'.join(text_parts) if text_parts else None
            
        except Exception as e:
            logger.error(f"Error parsing PDF: {str(e)}")
            return None
    
    def _chunk_text(self, text: str, filename: str, chunk_size: int = 1200, overlap: float = 0.15) -> List[Dict[str, Any]]:
        """Chunk text into overlapping segments with metadata."""
        try:
            raw_chunks = self.token_counter.chunk_text(text, chunk_size, overlap)
            
            chunks = []
            for idx, chunk_text in enumerate(raw_chunks):
                if chunk_text.strip():  # Skip empty chunks
                    token_count = self.token_counter.count_tokens(chunk_text)
                    
                    chunk_data = {
                        'text': chunk_text.strip(),
                        'token_count': token_count,
                        'index': idx,
                        'meta': {
                            'source_file': filename,
                            'chunk_index': idx,
                            'total_chunks': len(raw_chunks)
                        }
                    }
                    chunks.append(chunk_data)
            
            return chunks
            
        except Exception as e:
            logger.error(f"Error chunking text: {str(e)}")
            return []
    
    async def _store_chunks_and_embeddings(
        self, 
        db: Session, 
        document_id: str, 
        chunks: List[Dict[str, Any]], 
        embeddings: List[List[float]]
    ):
        """Store chunks and their embeddings in the database."""
        try:
            for chunk_data, embedding_vector in zip(chunks, embeddings):
                # Create chunk record
                chunk = Chunk(
                    document_id=document_id,
                    chunk_index=chunk_data['index'],
                    text=chunk_data['text'],
                    token_count=chunk_data['token_count'],
                    meta_json=chunk_data['meta']
                )
                db.add(chunk)
                db.flush()  # Get the chunk ID
                
                # Create embedding record
                embedding = Embedding(
                    chunk_id=chunk.id,
                    vector=embedding_vector,
                    model_name=getattr(self.embedding_provider, 'model', 'text-embedding-3-large')
                )
                db.add(embedding)
            
            db.commit()
            
        except Exception as e:
            logger.error(f"Error storing chunks and embeddings: {str(e)}")
            db.rollback()
            raise


# Global processor instance
processor = DocumentProcessor()


def enqueue_document_processing(document_id: str, file_content: bytes, filename: str) -> str:
    """Enqueue a document for background processing."""
    job = task_queue.enqueue(
        process_document_job,
        document_id,
        file_content,
        filename,
        job_timeout='10m'
    )
    logger.info(f"Enqueued document {document_id} for processing (job {job.id})")
    return job.id


def process_document_job(document_id: str, file_content: bytes, filename: str) -> bool:
    """Background job wrapper for document processing."""
    logger.info(f"Starting background processing for document {document_id}")
    
    # Run the async processing function
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    try:
        result = loop.run_until_complete(
            processor.process_document(document_id, file_content, filename)
        )
        return result
    finally:
        loop.close()


def start_worker():
    """Start the RQ worker process."""
    logger.info("Starting document processing worker...")
    
    worker = Worker(['ingestion'], connection=redis_conn)
    worker.work(with_scheduler=True)


def main():
    """Entry point for module execution."""
    start_worker()


# Only execute when run as main script or directly as module
if __name__ == '__main__':
    main()