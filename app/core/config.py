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