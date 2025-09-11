#!/usr/bin/env python3
"""
Production Database Setup Script for HIPAA RAG API

This script:
1. Enables pgvector extension
2. Runs Alembic migrations
3. Verifies database setup
4. Tests basic functionality

Run this in production environment:
python scripts/setup_production_db.py
"""

import os
import sys
import asyncio
import logging
from pathlib import Path

# Add app to Python path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from alembic.config import Config
from alembic import command

from app.core.config import settings
from app.database import get_database
from app.models import Document, Chunk, Embedding

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def check_database_connection():
    """Test basic database connectivity."""
    logger.info("Testing database connection...")
    try:
        engine = create_engine(settings.DATABASE_URL)
        with engine.connect() as conn:
            result = conn.execute(text("SELECT version()"))
            version = result.fetchone()[0]
            logger.info(f"✅ Connected to PostgreSQL: {version}")
            return engine
    except Exception as e:
        logger.error(f"❌ Database connection failed: {e}")
        raise


def enable_pgvector_extension(engine):
    """Enable pgvector extension if not already enabled."""
    logger.info("Enabling pgvector extension...")
    try:
        with engine.connect() as conn:
            # Check if extension exists
            result = conn.execute(text(
                "SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname = 'vector')"
            ))
            exists = result.fetchone()[0]
            
            if exists:
                logger.info("✅ pgvector extension already enabled")
            else:
                # Enable the extension
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                conn.commit()
                logger.info("✅ pgvector extension enabled successfully")
                
        # Verify extension is working
        with engine.connect() as conn:
            result = conn.execute(text("SELECT '[1,2,3]'::vector"))
            vector_test = result.fetchone()[0]
            logger.info(f"✅ pgvector test successful: {vector_test}")
            
    except Exception as e:
        logger.error(f"❌ Failed to enable pgvector: {e}")
        raise


def run_migrations():
    """Run Alembic database migrations."""
    logger.info("Running database migrations...")
    try:
        # Get the alembic config
        alembic_cfg = Config("alembic.ini")
        
        # Run migrations
        command.upgrade(alembic_cfg, "head")
        logger.info("✅ Database migrations completed successfully")
        
    except Exception as e:
        logger.error(f"❌ Migration failed: {e}")
        raise


def verify_tables(engine):
    """Verify that all required tables exist."""
    logger.info("Verifying database tables...")
    
    required_tables = [
        'documents', 'chunks', 'embeddings', 
        'alembic_version'
    ]
    
    try:
        with engine.connect() as conn:
            for table in required_tables:
                result = conn.execute(text(
                    f"SELECT EXISTS(SELECT 1 FROM information_schema.tables WHERE table_name = '{table}')"
                ))
                exists = result.fetchone()[0]
                if exists:
                    logger.info(f"✅ Table '{table}' exists")
                else:
                    logger.error(f"❌ Table '{table}' missing")
                    raise Exception(f"Required table '{table}' not found")
                    
    except Exception as e:
        logger.error(f"❌ Table verification failed: {e}")
        raise


def test_basic_operations(engine):
    """Test basic database operations."""
    logger.info("Testing basic database operations...")
    
    try:
        SessionLocal = sessionmaker(bind=engine)
        db = SessionLocal()
        
        # Test document count
        doc_count = db.query(Document).count()
        logger.info(f"✅ Current documents: {doc_count}")
        
        # Test chunk count
        chunk_count = db.query(Chunk).count()
        logger.info(f"✅ Current chunks: {chunk_count}")
        
        # Test embedding count
        embedding_count = db.query(Embedding).count()
        logger.info(f"✅ Current embeddings: {embedding_count}")
        
        # Test vector operations if we have embeddings
        if embedding_count > 0:
            result = db.execute(text(
                "SELECT COUNT(*) FROM embeddings WHERE vector IS NOT NULL"
            ))
            vector_count = result.fetchone()[0]
            logger.info(f"✅ Valid vectors: {vector_count}")
        
        db.close()
        
    except Exception as e:
        logger.error(f"❌ Basic operations test failed: {e}")
        raise


def main():
    """Main setup function."""
    logger.info("🚀 Starting production database setup...")
    
    try:
        # Step 1: Check connection
        engine = check_database_connection()
        
        # Step 2: Enable pgvector
        enable_pgvector_extension(engine)
        
        # Step 3: Run migrations
        run_migrations()
        
        # Step 4: Verify tables
        verify_tables(engine)
        
        # Step 5: Test operations
        test_basic_operations(engine)
        
        logger.info("🎉 Production database setup completed successfully!")
        logger.info("📋 Next steps:")
        logger.info("   1. Upload test documents via /v1/uploads")
        logger.info("   2. Monitor background worker processing")
        logger.info("   3. Test retrieval via /v1/retrieve")
        logger.info("   4. Test chat via /v1/chat/stream")
        
    except Exception as e:
        logger.error(f"💥 Setup failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()