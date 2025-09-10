# HIPAA RAG API - Phase 1 Skeleton

Production-ready FastAPI skeleton for HIPAA-compliant RAG platform with SSE streaming, file uploads, and secure deployment on Render.

## Features

- ✅ **FastAPI** with SSE streaming chat endpoint
- ✅ **File upload** validation and processing stub
- ✅ **API key authentication** with request logging
- ✅ **CORS security** with configurable origins
- ✅ **Structured logging** for HIPAA audit compliance
- ✅ **Docker containerization** with security best practices
- ✅ **Render deployment** with health checks and auto-scaling
- ✅ **Type safety** with Pydantic models and mypy
- ✅ **Linting/formatting** with ruff and black

## Quick Start

### Local Development

1. **Clone and setup:**
   ```bash
   cd hipaa-rag-api
   python -m venv .venv
   source .venv/bin/activate  # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Configure environment:**
   ```bash
   # Create .env file
   echo "API_KEY=your-secret-api-key-here" > .env
   echo "ALLOW_ORIGINS=http://localhost:3000,https://localhost:3000" >> .env
   echo "DEBUG=true" >> .env
   ```

3. **Run locally:**
   ```bash
   uvicorn app.main:app --reload --port 8000
   # API available at: http://localhost:8000
   # Docs at: http://localhost:8000/docs
   ```

### Docker

1. **Build and run:**
   ```bash
   docker build -t hipaa-rag-api .
   docker run -p 8000:10000 -e API_KEY=test-key hipaa-rag-api
   ```

### Render Deployment

1. **Prepare deployment:**
   - Push code to GitHub repository
   - Sign up for Render account with HIPAA BAA
   - Update `render.yaml` with your frontend domain

2. **Deploy via Render Dashboard:**
   - Connect your GitHub repository
   - Use "Blueprint" deployment with `render.yaml`
   - Set environment variables in Render dashboard

3. **Configure CORS:**
   - Update `ALLOW_ORIGINS` environment variable in Render
   - Add your Vercel/frontend domain: `https://your-app.vercel.app`

## API Endpoints

### Health Check
```bash
curl https://your-api.onrender.com/healthz
```

### Chat Streaming (SSE)
```bash
curl -N -H "x-api-key: your-api-key" \
     -H "Content-Type: application/json" \
     -d '{"message": "Hello, can you help me?"}' \
     https://your-api.onrender.com/v1/chat/stream
```

### File Upload
```bash
curl -H "x-api-key: your-api-key" \
     -F "file=@document.pdf" \
     https://your-api.onrender.com/v1/uploads
```

## Development Tools

### Code Quality
```bash
# Install dev dependencies
pip install -e ".[dev]"

# Format code
black app tests
ruff --fix app tests

# Type checking
mypy app

# Run tests
pytest
```

### Pre-commit Setup
```bash
# Install pre-commit
pip install pre-commit
pre-commit install

# Run on all files
pre-commit run --all-files
```

## Configuration

Key environment variables:

| Variable | Description | Default |
|----------|-------------|---------|
| `API_KEY` | Authentication key for API access | `dev-override-change-in-production` |
| `ALLOW_ORIGINS` | CORS allowed origins (comma-separated) | `http://localhost:3000,https://localhost:3000` |
| `DEBUG` | Enable debug mode and docs | `false` |
| `LOG_LEVEL` | Logging level | `INFO` |
| `LOG_JSON` | Enable structured JSON logging | `true` |

## Security Notes

- **TLS**: Enforced automatically on Render
- **API Keys**: Rotate regularly, use secure generation
- **CORS**: Restrict to your frontend domains only
- **Logging**: No PHI/sensitive data in logs
- **Headers**: Security headers configured via middleware

## Phase 2 Roadmap

- [ ] PostgreSQL + pgvector integration
- [ ] Azure OpenAI embeddings and chat
- [ ] Google Drive OAuth sync
- [ ] Document chunking and indexing
- [ ] Real RAG retrieval and streaming
- [ ] Admin UI for tenant management

## HIPAA Compliance

- ✅ **Audit logging**: All requests logged with metadata
- ✅ **Data minimization**: No PHI in logs or error messages
- ✅ **Access controls**: API key authentication
- ✅ **Encryption**: TLS in transit, container isolation
- ✅ **Error handling**: Generic error responses
- 🚧 **BAAs**: Render (required), Azure OpenAI (Phase 2)

## Support

- GitHub Issues: [your-repo/issues]
- Documentation: `/docs` endpoint (development only)
- Health Check: `/healthz` endpoint