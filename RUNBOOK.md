# HIPAA RAG API - Deployment Runbook

Complete deployment and testing guide for the HIPAA-compliant RAG API backend.

## Pre-Deployment Setup

### 1. Enable pgvector Extension

Connect to your PostgreSQL database and run:

```sql
-- Enable the pgvector extension (required for embeddings)
CREATE EXTENSION IF NOT EXISTS vector;

-- Verify extension is installed
SELECT * FROM pg_extension WHERE extname = 'vector';
```

### 2. Environment Variables

Ensure all required environment variables are set on your Render services:

**API Service & Worker Service:**
```bash
# Database & Redis
DATABASE_URL=postgresql://user:pass@host:5432/ragdb
REDIS_URL=redis://red-xxxxx:6379

# Azure OpenAI Configuration
AZURE_OPENAI_ENDPOINT=https://azure-openai-instance-xpand.openai.azure.com
AZURE_OPENAI_API_KEY=your-azure-api-key

# Dual API Versions
AZURE_OPENAI_API_VERSION_CHAT=2025-01-01-preview
AZURE_OPENAI_API_VERSION_EMBED=2023-05-15

# Deployment Names
AZURE_OPENAI_DEPLOYMENT_CHAT=gpt-4o-mini
AZURE_OPENAI_DEPLOYMENT_EMBED=text-embedding-3-large

# Model Names (compatibility)
GEN_MODEL=gpt-4o-mini
EMBED_MODEL=text-embedding-3-large

# API Configuration
API_KEY=your-secure-api-key
ALLOW_ORIGINS=https://hipaa-rag-frontend.vercel.app,http://localhost:3000
LOG_LEVEL=INFO
```

## Deployment Steps

### 1. Database Migrations

After deploying the API service, run migrations:

```bash
# SSH into your Render API service or run locally
alembic upgrade head
```

### 2. Start Worker Service

Ensure the worker service is deployed and running in Render with:
- **Start Command:** `python -m app.worker`
- **Same environment variables as API service**

### 3. Verify Services

Check that both services are running:
- **API Service:** Health check at `/healthz`
- **Worker Service:** Check Render logs for "Starting document processing worker..."

## Testing Guide

### 1. Health Checks

```bash
# Basic health check (no auth required)
curl https://your-api-domain.onrender.com/healthz

# Should return:
# {"ok": true, "service": "HIPAA RAG API", "version": "0.1.0"}
```

```bash
# Retrieval system health (requires API key)
curl -H "x-api-key: $API_KEY" \
  https://your-api-domain.onrender.com/v1/health/retrieve

# Should return database stats and embedding info
```

### 2. Azure OpenAI Connectivity Test

```bash
# Test embedding generation (requires API key)
curl -X POST -H "x-api-key: $API_KEY" \
  -H "Content-Type: application/json" \
  https://your-api-domain.onrender.com/v1/test/embed

# Should return:
# {"ok": true, "embedding_test": "passed", "vector_length": 3072, ...}
```

### 3. Document Upload Test

```bash
# Create a test file
echo "This is a test document for HIPAA RAG processing." > test.txt

# Upload document
curl -X POST \
  -H "x-api-key: $API_KEY" \
  -F "file=@test.txt" \
  https://your-api-domain.onrender.com/v1/uploads

# Expected response:
# {
#   "document_id": "uuid",
#   "filename": "test.txt",
#   "size_bytes": 52,
#   "mime_type": "text/plain",
#   "status": "uploaded",
#   "job_id": "job-uuid"
# }
```

### 4. Monitor Processing

```bash
# Check upload status
curl -H "x-api-key: $API_KEY" \
  https://your-api-domain.onrender.com/v1/uploads/status

# Wait for processing to complete (check worker logs)
# Status should change from "processing" to "indexed"
```

### 5. Test Retrieval

```bash
# Search for content
curl -G \
  -H "x-api-key: $API_KEY" \
  -d "q=test document" \
  -d "k=3" \
  https://your-api-domain.onrender.com/v1/retrieve

# Should return chunks with similarity scores
```

### 6. Test RAG Chat

```bash
# Stream chat response
curl -N \
  -H "Content-Type: application/json" \
  -H "x-api-key: $API_KEY" \
  -d '{"message":"What is this document about?","k":3}' \
  https://your-api-domain.onrender.com/v1/chat/stream

# Should stream SSE response with citations
```

## Local Development

### 1. Start Services Locally

```bash
# Terminal 1: Start API
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000

# Terminal 2: Start Worker
source .venv/bin/activate
python -m app.worker

# Terminal 3: Monitor Redis (optional)
redis-cli monitor
```

### 2. Local Testing

Replace `https://your-api-domain.onrender.com` with `http://localhost:8000` in all curl commands above.

## Troubleshooting

### Common Issues

1. **pgvector Extension Missing**
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```

2. **Worker Not Processing Jobs**
   ```bash
   # Check Redis connectivity
   redis-cli -u $REDIS_URL ping
   
   # Check worker logs in Render dashboard
   # Restart worker service if needed
   ```

3. **Azure OpenAI Errors**
   ```bash
   # Test credentials directly
   curl -H "api-key: $AZURE_OPENAI_API_KEY" \
     "$AZURE_OPENAI_ENDPOINT/openai/deployments?api-version=2024-06-01"
   ```

4. **Empty Search Results**
   ```sql
   -- Check if documents are indexed
   SELECT filename, status, COUNT(c.id) as chunks 
   FROM documents d 
   LEFT JOIN chunks c ON d.id = c.document_id 
   GROUP BY d.id, d.filename, d.status;
   ```

5. **Import Errors**
   - Verify all dependencies in requirements.txt are installed
   - Check Python path and module imports

### Performance Monitoring

```bash
# Check database connections
SELECT count(*) FROM pg_stat_activity WHERE datname = 'your_db_name';

# Check Redis memory usage
redis-cli -u $REDIS_URL info memory

# Monitor API response times
curl -w "@curl-format.txt" -H "x-api-key: $API_KEY" https://your-api/healthz
```

### Logs and Debugging

- **API Logs:** Render Dashboard → hipaa-rag-api → Logs
- **Worker Logs:** Render Dashboard → hipaa-rag-worker → Logs  
- **Database Logs:** Render Dashboard → Your Database → Logs

Look for:
- `HIPAA-safe logging` messages (content should never be logged)
- `Successfully generated X embeddings`
- `Successfully processed document X`
- `RAG chat stream requested`

## Security Checklist

- [ ] pgvector extension enabled
- [ ] All environment variables set securely
- [ ] Database migrations applied
- [ ] Worker service running
- [ ] API key authentication working
- [ ] No PHI in logs (check log patterns)
- [ ] CORS configured for your frontend domain
- [ ] File upload limits enforced (10MB)
- [ ] Only allowed file types accepted

## Production Optimization

1. **Scale Worker Service:** Increase worker instances for high document volume
2. **Database Connection Pooling:** Consider pgbouncer for high API load  
3. **Redis Memory:** Monitor and adjust maxmemory-policy as needed
4. **Embedding Batch Size:** Tune batch_size in embedding provider for rate limits
5. **Context Truncation:** Adjust max_context_tokens in RAG composer for longer documents

## Support

For issues:
1. Check Render service logs first
2. Verify environment variables match this runbook
3. Test individual components (health checks, embedding test)
4. Monitor database and Redis connectivity
5. Check Azure OpenAI quota and rate limits