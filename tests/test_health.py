import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_check():
    """Test health check endpoint returns correct response."""
    response = client.get("/healthz")
    assert response.status_code == 200
    
    data = response.json()
    assert data["ok"] is True
    assert "service" in data
    assert "version" in data


def test_root_endpoint():
    """Test root endpoint returns API information."""
    response = client.get("/")
    assert response.status_code == 200
    
    data = response.json()
    assert "service" in data
    assert "version" in data
    assert "status" in data
    assert "endpoints" in data


def test_chat_stream_requires_auth():
    """Test chat stream endpoint requires valid API key."""
    response = client.post("/v1/chat/stream", json={"message": "hello"})
    assert response.status_code == 422  # Missing header


def test_chat_stream_with_invalid_api_key():
    """Test chat stream with invalid API key returns 401."""
    response = client.post(
        "/v1/chat/stream",
        json={"message": "hello"},
        headers={"x-api-key": "invalid-key"}
    )
    assert response.status_code == 401


def test_uploads_requires_auth():
    """Test uploads endpoint requires valid API key."""
    response = client.post("/v1/uploads")
    assert response.status_code == 422  # Missing header


def test_upload_status_requires_auth():
    """Test upload status endpoint requires auth."""
    response = client.get("/v1/uploads/status")
    assert response.status_code == 422  # Missing header