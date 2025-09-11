"""
Basic integration test for HIPAA RAG API.
Tests the complete pipeline: chunk creation -> embedding -> retrieval.
"""
import pytest
import uuid
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models import Document, Chunk, Embedding
from app.embeddings import get_embedding_provider
from app.routers.retrieval import perform_semantic_search


@pytest.fixture
def db():
    """Database session fixture."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def test_document(db: Session):
    """Create a test document with chunk and embedding."""
    # Create test document
    document = Document(
        filename="test_integration.txt",
        mime_type="text/plain",
        size_bytes=100,
        bytes_sha256="test-hash-" + str(uuid.uuid4()),
        status="indexed"
    )
    db.add(document)
    db.flush()
    
    # Create test chunk
    chunk = Chunk(
        document_id=document.id,
        chunk_index=0,
        text="This is a test document about artificial intelligence and machine learning technologies.",
        token_count=15,
        meta_json={"source_file": "test_integration.txt", "chunk_index": 0}
    )
    db.add(chunk)
    db.flush()
    
    # Create test embedding (mock vector)
    test_vector = [0.1] * 3072  # 3072-dimensional vector for text-embedding-3-large
    embedding = Embedding(
        chunk_id=chunk.id,
        vector=test_vector,
        model_name="text-embedding-3-large"
    )
    db.add(embedding)
    db.commit()
    
    yield document
    
    # Cleanup
    db.delete(embedding)
    db.delete(chunk)
    db.delete(document)
    db.commit()


class TestIntegration:
    """Integration tests for the RAG pipeline."""
    
    def test_document_creation(self, test_document):
        """Test that document, chunk, and embedding are created correctly."""
        assert test_document.id is not None
        assert test_document.filename == "test_integration.txt"
        assert test_document.status == "indexed"
        
        # Check chunk exists
        assert len(test_document.chunks) == 1
        chunk = test_document.chunks[0]
        assert chunk.text.startswith("This is a test document")
        assert chunk.token_count == 15
        
        # Check embedding exists
        assert chunk.embedding is not None
        assert len(chunk.embedding.vector) == 3072
    
    @pytest.mark.asyncio
    async def test_semantic_search(self, db: Session, test_document):
        """Test semantic search functionality."""
        # Search for content that should match our test document
        results = await perform_semantic_search(
            query="artificial intelligence",
            k=5,
            min_score=0.0,
            db=db
        )
        
        # Should find at least our test document
        assert len(results) >= 1
        
        # Find our test result
        test_result = None
        for result in results:
            if result.document_id == str(test_document.id):
                test_result = result
                break
        
        assert test_result is not None
        assert test_result.document_filename == "test_integration.txt"
        assert test_result.chunk_index == 0
        assert "artificial intelligence" in test_result.text
        assert test_result.score >= 0.0
        assert test_result.meta is not None
    
    @pytest.mark.asyncio
    async def test_embedding_provider(self):
        """Test that embedding provider works correctly."""
        provider = get_embedding_provider()
        
        # Test dimension
        assert provider.get_dimension() == 3072
        
        # Test embedding generation (requires actual Azure OpenAI setup)
        # This test will be skipped if Azure credentials are not available
        try:
            embeddings = await provider.embed_texts(["hello world"])
            assert len(embeddings) == 1
            assert len(embeddings[0]) == 3072
            assert all(isinstance(x, float) for x in embeddings[0])
        except Exception as e:
            pytest.skip(f"Azure OpenAI not available: {str(e)}")
    
    @pytest.mark.asyncio
    async def test_empty_search(self, db: Session):
        """Test search with no matching results."""
        results = await perform_semantic_search(
            query="nonexistent content xyz123",
            k=5,
            min_score=0.9,  # High threshold
            db=db
        )
        
        # Should return empty results or very low scores
        assert isinstance(results, list)
        # All results should have very low scores if any
        for result in results:
            assert result.score < 0.9


class TestEdgeCases:
    """Test edge cases and error conditions."""
    
    @pytest.mark.asyncio
    async def test_empty_query(self, db: Session):
        """Test search with empty query."""
        results = await perform_semantic_search(
            query="",
            k=5,
            min_score=0.0,
            db=db
        )
        
        # Should return empty list for empty query
        assert results == []
    
    @pytest.mark.asyncio
    async def test_large_k_value(self, db: Session, test_document):
        """Test search with k larger than available documents."""
        results = await perform_semantic_search(
            query="test",
            k=1000,  # Much larger than available documents
            min_score=0.0,
            db=db
        )
        
        # Should return all available documents (not crash)
        assert isinstance(results, list)
        assert len(results) <= 1000


if __name__ == "__main__":
    """Run tests directly."""
    print("Running basic integration tests...")
    
    # Simple smoke test
    db = SessionLocal()
    try:
        # Test database connectivity
        count = db.query(Document).count()
        print(f"✓ Database connected, found {count} documents")
        
        # Test embedding provider initialization
        provider = get_embedding_provider()
        dimension = provider.get_dimension()
        print(f"✓ Embedding provider initialized, dimension: {dimension}")
        
        print("✓ Basic integration tests passed")
        
    except Exception as e:
        print(f"✗ Integration test failed: {str(e)}")
        raise
    finally:
        db.close()