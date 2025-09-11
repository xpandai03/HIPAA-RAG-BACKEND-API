from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    """Application configuration with HIPAA-aware defaults."""
    
    # API Security
    API_KEY: str = "dev-override-change-in-production"
    
    # CORS - restrict to your frontend domains
    ALLOW_ORIGINS: str = "http://localhost:3000,https://localhost:3000"
    
    # App Settings
    APP_NAME: str = "HIPAA RAG API"
    VERSION: str = "0.1.0"
    DEBUG: bool = False
    
    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 10000
    
    # Database
    DATABASE_URL: str = "postgresql://user:pass@localhost:5432/ragdb"
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379"
    
    # Azure OpenAI Configuration
    AZURE_OPENAI_ENDPOINT: str = ""
    AZURE_OPENAI_API_KEY: str = ""
    
    # Dual API versions for different endpoints
    AZURE_OPENAI_API_VERSION_CHAT: str = "2025-01-01-preview"
    AZURE_OPENAI_API_VERSION_EMBED: str = "2023-05-15"
    
    # Deployment names
    AZURE_OPENAI_DEPLOYMENT_CHAT: str = "gpt-4o-mini"
    AZURE_OPENAI_DEPLOYMENT_EMBED: str = "text-embedding-3-large"
    
    # Model names (for compatibility)
    GEN_MODEL: str = "gpt-4o-mini"
    EMBED_MODEL: str = "text-embedding-3-large"
    
    # Logging - structured for HIPAA compliance
    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = True
    
    class Config:
        env_file = ".env"
    
    @property
    def cors_origins(self) -> List[str]:
        """Parse CORS origins from comma-separated string."""
        return [origin.strip() for origin in self.ALLOW_ORIGINS.split(",")]


settings = Settings()