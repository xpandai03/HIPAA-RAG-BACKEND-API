# Production Setup Guide for HIPAA RAG API

## 🚀 Quick Start for Demo Preparation

### Phase 1: Database Setup (Required)

#### Step 1: Connect to Production Service
```bash
# Access your Render service shell
# Go to: https://dashboard.render.com → hipaa-rag-api → Shell
```

#### Step 2: Run Database Setup Script
```bash
# In the Render shell, run:
python scripts/setup_production_db.py
```

This script will:
- ✅ Enable pgvector extension
- ✅ Run Alembic migrations
- ✅ Verify all tables exist
- ✅ Test basic database operations

#### Step 3: Verify Environment Variables
Ensure these are set in Render dashboard:
```
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
AZURE_OPENAI_API_KEY=your-actual-api-key
AZURE_OPENAI_API_VERSION_CHAT=2025-01-01-preview
AZURE_OPENAI_API_VERSION_EMBED=2023-05-15
AZURE_OPENAI_DEPLOYMENT_CHAT=gpt-4o-mini
AZURE_OPENAI_DEPLOYMENT_EMBED=text-embedding-3-large
```

### Phase 2: Testing Pipeline

#### Step 4: Test Document Upload
```bash
# Get your API key from Render environment variables
curl -X POST "https://hipaa-rag-api.onrender.com/v1/uploads" \
  -H "x-api-key: YOUR_PRODUCTION_API_KEY" \
  -F "file=@test_document.pdf"
```

#### Step 5: Monitor Processing
```bash
# Check upload status
curl -H "x-api-key: YOUR_PRODUCTION_API_KEY" \
  "https://hipaa-rag-api.onrender.com/v1/uploads/status"

# Check retrieval stats
curl -H "x-api-key: YOUR_PRODUCTION_API_KEY" \
  "https://hipaa-rag-api.onrender.com/v1/retrieve/stats"
```

#### Step 6: Test Semantic Search
```bash
curl -H "x-api-key: YOUR_PRODUCTION_API_KEY" \
  "https://hipaa-rag-api.onrender.com/v1/retrieve?q=patient%20privacy&k=3"
```

#### Step 7: Test RAG Chat
```bash
curl -H "x-api-key: YOUR_PRODUCTION_API_KEY" \
  -H "Accept: text/event-stream" \
  "https://hipaa-rag-api.onrender.com/v1/chat/stream?q=What%20are%20the%20patient%20privacy%20requirements?"
```

## 🔧 Troubleshooting

### Database Issues
```bash
# Check if pgvector is enabled
python -c "
from sqlalchemy import create_engine, text
import os
engine = create_engine(os.environ['DATABASE_URL'])
with engine.connect() as conn:
    result = conn.execute(text('SELECT * FROM pg_extension WHERE extname = \\'vector\\''))
    print('pgvector:', result.fetchone() is not None)
"
```

### Worker Issues
```bash
# Check Redis connection
python -c "
import redis
import os
r = redis.from_url(os.environ['REDIS_URL'])
print('Redis ping:', r.ping())
"
```

### Azure OpenAI Issues
```bash
# Test Azure connection
python -c "
from openai import AsyncAzureOpenAI
import os, asyncio
client = AsyncAzureOpenAI(
    api_key=os.environ['AZURE_OPENAI_API_KEY'],
    azure_endpoint=os.environ['AZURE_OPENAI_ENDPOINT'],
    api_version=os.environ['AZURE_OPENAI_API_VERSION_EMBED']
)
print('Azure OpenAI configured')
"
```

## 📋 Demo Preparation Checklist

### Essential Prerequisites
- [ ] pgvector extension enabled
- [ ] Database migrations completed
- [ ] Azure OpenAI credentials verified
- [ ] Background worker running
- [ ] Redis connection working

### Demo Data Setup
- [ ] Upload 5-10 healthcare policy documents
- [ ] Wait for processing completion (check `/uploads/status`)
- [ ] Verify embeddings created (check `/retrieve/stats`)
- [ ] Test sample queries (see test scenarios below)

### Sample Demo Documents
Upload these types of documents for best demo experience:
- Patient privacy policies (HIPAA compliance)
- Infection control procedures
- Medical records handling guidelines  
- Emergency response protocols
- Clinical best practices documents

### Demo Test Queries
Test these questions to verify RAG functionality:
```
1. "What are the patient privacy requirements?"
2. "How should we handle medical record requests?"
3. "What is the infection control policy?"
4. "What are the emergency response procedures?"
5. "How do we maintain HIPAA compliance?"
```

## 🔍 Health Check Commands

### Quick Status Check
```bash
# All-in-one health check
curl -s https://hipaa-rag-api.onrender.com/healthz && echo "✅ API healthy"

# Check with API key (replace YOUR_API_KEY)
API_KEY="YOUR_PRODUCTION_API_KEY"
echo "Upload Status:" && curl -s -H "x-api-key: $API_KEY" https://hipaa-rag-api.onrender.com/v1/uploads/status
echo "Retrieval Stats:" && curl -s -H "x-api-key: $API_KEY" https://hipaa-rag-api.onrender.com/v1/retrieve/stats
```

### Performance Benchmarks
Expected performance for demo:
- Document upload: < 5 seconds
- Processing time: 1-3 minutes per document
- Retrieval query: < 1 second
- Chat response: 2-5 seconds (streaming)

## 🎯 Next Steps After Setup

1. **Upload Demo Documents**: Start with 3-5 PDF healthcare policies
2. **Monitor Processing**: Watch background worker logs in Render
3. **Test Search Quality**: Try various healthcare-related queries
4. **Prepare Frontend**: Use the integration guide for frontend development
5. **Create Demo Script**: Prepare specific scenarios showcasing RAG capabilities

## 🚨 Production Notes

- **Starter Plan Limits**: Monitor usage and upgrade if needed
- **API Key Security**: Rotate keys regularly, use environment variables
- **Logging**: All requests logged (metadata only, HIPAA compliant)
- **Scaling**: Consider upgrading to Standard plan for production workloads
- **Backup**: Database backups handled by Render automatically

---

**Ready for Demo?** ✅ Once all checkboxes are complete, your RAG API is ready for frontend integration and live demonstrations!