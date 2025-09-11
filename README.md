# HIPAA RAG API - Phase 2A

FastAPI backend for HIPAA-compliant RAG (Retrieval-Augmented Generation) with document ingestion, vector embeddings, and semantic search.

## Features

- ✅ **PostgreSQL + pgvector** - Vector database for semantic search
- ✅ **Azure OpenAI Embeddings** - text-embedding-3-large integration
- ✅ **Background Processing** - Redis + RQ for async document ingestion
- ✅ **Document Parsing** - PDF and text file support with chunking
- ✅ **Semantic Search** - Cosine similarity search with pgvector
- ✅ **HIPAA Compliance** - No PHI in logs, secure processing pipeline
- ✅ **Real-time SSE** - Server-Sent Events for streaming responses
- ✅ **Docker + Render** - Production-ready deployment

## Quick Start

### 1. Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# Set up environment variables
export DATABASE_URL="postgresql://user:pass@localhost:5432/ragdb"
export REDIS_URL="redis://localhost:6379"
export AZURE_OPENAI_ENDPOINT="https://your-resource.openai.azure.com/"
export AZURE_OPENAI_API_KEY="your-api-key"
export API_KEY="your-secret-key"

# Enable pgvector extension (run in psql)
CREATE EXTENSION IF NOT EXISTS vector;

# Run database migrations
alembic upgrade head

# Start services
uvicorn app.main:app --reload --port 8000  # API server
python -m app.worker  # Background worker (separate terminal)
```

### 2. Deploy to Render

```bash
# Update render.yaml with your Azure OpenAI credentials
# Deploy with blueprint
render-cli blueprint render.yaml

# After deployment, enable pgvector in your database:
psql $DATABASE_URL -c "CREATE EXTENSION IF NOT EXISTS vector;"

# Run migrations
alembic upgrade head
```

## Phase 2A Endpoints

### Document Ingestion

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| `POST` | `/v1/uploads` | Upload document for processing | Yes |
| `GET` | `/v1/uploads/status` | Get processing statistics | Yes |

### Semantic Search

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| `GET` | `/v1/retrieve` | Semantic search over documents | Yes |
| `GET` | `/v1/retrieve/stats` | Get corpus statistics | Yes |

### RAG Chat

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| `POST` | `/v1/chat/stream` | RAG-powered streaming chat with citations | Yes |

### Legacy Endpoints

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| `GET` | `/healthz` | Health check | No |

## Environment Variables

### Required

| Variable | Description | Example |
|----------|-------------|---------|
| `DATABASE_URL` | PostgreSQL connection string | `postgresql://user:pass@host:5432/db` |
| `REDIS_URL` | Redis connection string | `redis://localhost:6379` |
| `AZURE_OPENAI_ENDPOINT` | Azure OpenAI resource URL | `https://your-resource.openai.azure.com/` |
| `AZURE_OPENAI_API_KEY` | Azure OpenAI API key | `your-api-key` |
| `API_KEY` | API authentication key | `your-secret-key` |

### Optional

| Variable | Description | Default |
|----------|-------------|---------|
| `EMBED_MODEL` | Embedding model name | `text-embedding-3-large` |
| `GEN_MODEL` | Chat generation model name | `gpt-4o-mini` |
| `ALLOW_ORIGINS` | CORS allowed origins | `*` |
| `LOG_LEVEL` | Logging level | `INFO` |

## Database Setup

### Enable pgvector Extension

```sql
-- Connect to your PostgreSQL database
CREATE EXTENSION IF NOT EXISTS vector;

-- Verify extension is installed
SELECT * FROM pg_extension WHERE extname = 'vector';
```

### Run Migrations

```bash
# Apply all migrations
alembic upgrade head

# Create new migration (after model changes)
alembic revision --autogenerate -m "Description"
```

### Database Schema

```sql
-- Documents table
CREATE TABLE documents (
    id UUID PRIMARY KEY,
    tenant_id UUID NULL,  -- Multi-tenant ready
    filename VARCHAR(255) NOT NULL,
    mime_type VARCHAR(100) NOT NULL,
    size_bytes INTEGER NOT NULL,
    bytes_sha256 VARCHAR(64) UNIQUE NOT NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'uploaded',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Chunks table
CREATE TABLE chunks (
    id UUID PRIMARY KEY,
    document_id UUID REFERENCES documents(id),
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    token_count INTEGER NOT NULL,
    meta_json JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Embeddings table with pgvector
CREATE TABLE embeddings (
    id UUID PRIMARY KEY,
    chunk_id UUID REFERENCES chunks(id) UNIQUE,
    vector vector(3072) NOT NULL,  -- text-embedding-3-large dimension
    model_name VARCHAR(100) NOT NULL DEFAULT 'text-embedding-3-large',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```

## API Usage Examples

### Upload Document

```bash
curl -X POST \
  -H "x-api-key: your-api-key" \
  -F "file=@policies.txt" \
  https://hipaa-rag-api.onrender.com/v1/uploads

# Response
{
  "document_id": "123e4567-e89b-12d3-a456-426614174000",
  "filename": "policies.txt",
  "size_bytes": 1048576,
  "mime_type": "text/plain",
  "status": "uploaded",
  "job_id": "job-uuid"
}
```

### Semantic Search

```bash
curl -G \
  -H "x-api-key: your-api-key" \
  -d "q=laser aftercare procedures" \
  -d "k=6" \
  -d "min_score=0.7" \
  https://hipaa-rag-api.onrender.com/v1/retrieve

# Response
{
  "query": "laser aftercare procedures",
  "results": [
    {
      "document_id": "123e4567-e89b-12d3-a456-426614174000",
      "document_filename": "policies.txt",
      "chunk_index": 5,
      "text": "After laser treatment, patients should...",
      "score": 0.8234,
      "meta": {
        "source_file": "policies.txt",
        "chunk_index": 5,
        "total_chunks": 42
      }
    }
  ],
  "total_results": 1,
  "processing_time_ms": 156.7
}
```

### Check Processing Status

```bash
curl -H "x-api-key: your-api-key" \
  https://hipaa-rag-api.onrender.com/v1/uploads/status

# Response
{
  "total_documents": 5,
  "processing": 1,
  "indexed": 4,
  "errors": 0,
  "storage_used_mb": 12.5
}
```

### RAG Chat with Streaming

```bash
curl -N \
  -H "content-type: application/json" \
  -H "x-api-key: your-api-key" \
  -d '{"message":"What is our CO2 laser post-op protocol?","k":6}' \
  https://hipaa-rag-api.onrender.com/v1/chat/stream

# Streaming Response (SSE format)
data: {"type":"citations","citations":[{"index":1,"document_name":"laser_sop.pdf","chunk_index":12,"score":0.856,"document_id":"..."}]}

data: {"type":"content","content":"Based on our protocols, the CO2 laser post-operative care includes:\n\n1. **Immediate Care (0-24 hours):**\n   - Apply ice packs for 15-20 minutes every 2 hours"}

data: {"type":"content","content":" (Laser SOP • #12)\n   - Keep the treated area clean and dry"}

data: {"type":"content","content":" (Laser SOP • #13)\n\n2. **Follow-up Care (1-7 days):**\n   - Apply prescribed topical medications twice daily"}

data: {"type":"done","finish_reason":"stop"}

data: [DONE]
```

## Processing Pipeline

### 1. Upload Phase
- File validation (type, size)
- SHA256 deduplication
- Database record creation
- Background job enqueue

### 2. Processing Phase (Background Worker)
- Document parsing (PDF, TXT)
- Text chunking (1200 tokens, 15% overlap)
- Embedding generation (batched)
- Vector storage in pgvector

### 3. Search Phase
- Query embedding generation
- Cosine similarity search
- Results ranking and filtering
- Response formatting

### 4. RAG Chat Phase (Phase 2B)
- Question analysis and context retrieval
- Prompt composition with system instructions
- Context truncation (6k token limit)
- Azure OpenAI streaming generation
- Citation metadata extraction
- Real-time SSE response streaming

## Worker Management

### Start Worker Locally

```bash
# Start background worker
python -m app.worker

# Monitor Redis queue
redis-cli monitor
```

### Production Worker (Render)

The worker service is automatically deployed as a separate service in `render.yaml`:

```yaml
- type: worker
  name: hipaa-rag-worker
  env: docker
  dockerCommand: python -m app.worker
```

## Supported File Types

### Phase 2A Support

- **Text Files**: `.txt`, `.md` (UTF-8 encoding)
- **PDF Files**: `.pdf` (text extraction only)

### Processing Limits

- **File Size**: 10MB maximum
- **Chunk Size**: 1200 tokens with 15% overlap
- **Embedding Model**: Azure text-embedding-3-large (3072 dimensions)

## Testing

### Basic Functionality Test

```bash
# Test upload
curl -X POST -H "x-api-key: $API_KEY" \
  -F "file=@test.txt" http://localhost:8000/v1/uploads

# Wait for processing (check logs)

# Test retrieval
curl -G -H "x-api-key: $API_KEY" \
  -d "q=test query" -d "k=3" \
  http://localhost:8000/v1/retrieve
```

### Database Test

```sql
-- Check document processing
SELECT d.filename, d.status, COUNT(c.id) as chunks, COUNT(e.id) as embeddings
FROM documents d
LEFT JOIN chunks c ON d.id = c.document_id
LEFT JOIN embeddings e ON c.id = e.chunk_id
GROUP BY d.id, d.filename, d.status;

-- Test vector similarity (after inserting test data)
SELECT text, 1 - (vector <=> '[0.1,0.2,...]'::vector) as similarity
FROM embeddings e
JOIN chunks c ON e.chunk_id = c.id
ORDER BY vector <=> '[0.1,0.2,...]'::vector
LIMIT 5;
```

## HIPAA Compliance

### Data Protection
- **No PHI Logging**: Only document metadata and processing status logged
- **Secure Processing**: Files processed in memory, not stored permanently
- **Access Control**: API key authentication for all operations
- **Audit Trail**: All operations logged with timestamps and IDs

### Security Features
- **SHA256 Deduplication**: Prevents duplicate processing
- **Background Processing**: Isolates file handling from API requests
- **Vector Isolation**: Embeddings separated from original content
- **Error Boundaries**: Generic error messages prevent information disclosure

## Troubleshooting

### Common Issues

1. **pgvector Extension Missing**
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```

2. **Worker Not Processing Jobs**
   ```bash
   # Check Redis connection
   redis-cli ping
   
   # Check worker logs
   python -m app.worker
   ```

3. **Azure OpenAI Errors**
   ```bash
   # Verify credentials
   curl -H "api-key: $AZURE_OPENAI_API_KEY" \
     "$AZURE_OPENAI_ENDPOINT/openai/deployments?api-version=2024-06-01"
   ```

4. **Empty Search Results**
   ```sql
   -- Check if documents are indexed
   SELECT COUNT(*) FROM documents WHERE status = 'indexed';
   ```

### Performance Optimization

- **Database**: Add connection pooling for high load
- **Embeddings**: Batch multiple documents for efficiency
- **Search**: Add caching for common queries
- **Scaling**: Run multiple worker instances

## Deployment Notes

### Render Configuration

1. **Database**: Enable pgvector extension manually
2. **Environment**: Set all required variables in Render dashboard
3. **Scaling**: Worker service scales independently from API
4. **Monitoring**: Check service logs for processing status

### Production Checklist

- [ ] pgvector extension enabled
- [ ] All environment variables set
- [ ] Database migrations applied
- [ ] Worker service running
- [ ] API endpoints responding
- [ ] Search returns results
- [ ] Upload processing working

## Support

- **API Documentation**: Visit `/docs` for interactive OpenAPI docs
- **Health Check**: Monitor `/healthz` endpoint
- **Processing Status**: Check `/v1/uploads/status` for pipeline health
- **Search Statistics**: Use `/v1/retrieve/stats` for corpus info