import os
import asyncio
from typing import List, Optional
from abc import ABC, abstractmethod
import logging

from openai import AsyncAzureOpenAI
import tiktoken
from app.core.config import settings

logger = logging.getLogger(__name__)


class EmbeddingProvider(ABC):
    """Abstract base class for embedding providers."""
    
    @abstractmethod
    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for a list of texts."""
        pass
    
    @abstractmethod
    def get_dimension(self) -> int:
        """Get the dimension of the embeddings."""
        pass


class AzureOpenAIEmbeddings(EmbeddingProvider):
    """Azure OpenAI embeddings provider with batching and retry logic."""
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        azure_endpoint: Optional[str] = None,
        deployment_name: Optional[str] = None,
        api_version: Optional[str] = None,
        batch_size: int = 100,
        max_retries: int = 3
    ):
        self.api_key = api_key or settings.AZURE_OPENAI_API_KEY
        self.azure_endpoint = azure_endpoint or settings.AZURE_OPENAI_ENDPOINT
        self.deployment_name = deployment_name or settings.AZURE_OPENAI_DEPLOYMENT_EMBED
        self.api_version = api_version or settings.AZURE_OPENAI_API_VERSION_EMBED
        self.batch_size = batch_size
        self.max_retries = max_retries
        
        if not self.api_key or not self.azure_endpoint:
            logger.warning("Azure OpenAI credentials missing - provider will fail on actual use")
            # For testing, allow initialization without credentials
            self.client = None
        else:
            self.client = AsyncAzureOpenAI(
                api_key=self.api_key,
                azure_endpoint=self.azure_endpoint,
                api_version=self.api_version
            )
        
        # Model dimensions mapping
        self.dimensions = {
            "text-embedding-3-large": 3072,
            "text-embedding-3-small": 1536,
            "text-embedding-ada-002": 1536
        }
    
    def get_dimension(self) -> int:
        """Get the dimension of the embeddings."""
        return self.dimensions.get(self.deployment_name, 3072)
    
    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for a list of texts with batching."""
        if not texts:
            return []
        
        all_embeddings = []
        
        # Process in batches to avoid rate limits
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i:i + self.batch_size]
            batch_embeddings = await self._embed_batch(batch)
            all_embeddings.extend(batch_embeddings)
            
            # Small delay between batches to be respectful to API
            if i + self.batch_size < len(texts):
                await asyncio.sleep(0.1)
        
        return all_embeddings
    
    async def _embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Embed a single batch of texts with retry logic."""
        for attempt in range(self.max_retries):
            try:
                # HIPAA-safe logging - only log count, not content
                logger.info(f"Generating embeddings for {len(texts)} texts (attempt {attempt + 1})")
                
                response = await self.client.embeddings.create(
                    model=self.deployment_name,
                    input=texts
                )
                
                embeddings = [data.embedding for data in response.data]
                logger.info(f"Successfully generated {len(embeddings)} embeddings")
                
                return embeddings
                
            except Exception as e:
                logger.warning(f"Embedding attempt {attempt + 1} failed: {str(e)}")
                if attempt == self.max_retries - 1:
                    logger.error(f"All embedding attempts failed for batch of {len(texts)} texts")
                    raise
                
                # Exponential backoff
                await asyncio.sleep(2 ** attempt)
        
        return []


class TokenCounter:
    """Utility class for counting tokens in text."""
    
    def __init__(self, model: str = "gpt-4"):
        try:
            self.encoding = tiktoken.encoding_for_model(model)
        except KeyError:
            # Fallback to cl100k_base for unknown models
            self.encoding = tiktoken.get_encoding("cl100k_base")
    
    def count_tokens(self, text: str) -> int:
        """Count the number of tokens in a text."""
        return len(self.encoding.encode(text))
    
    def chunk_text(
        self, 
        text: str, 
        chunk_size: int = 1200, 
        overlap_percentage: float = 0.15
    ) -> List[str]:
        """
        Chunk text into overlapping segments based on token count.
        
        Args:
            text: Input text to chunk
            chunk_size: Maximum tokens per chunk
            overlap_percentage: Percentage overlap between chunks (0.0-1.0)
        
        Returns:
            List of text chunks
        """
        if not text.strip():
            return []
        
        # Calculate overlap in tokens
        overlap_tokens = int(chunk_size * overlap_percentage)
        
        # Encode the full text
        tokens = self.encoding.encode(text)
        
        if len(tokens) <= chunk_size:
            return [text]
        
        chunks = []
        start = 0
        
        while start < len(tokens):
            # Define chunk boundaries
            end = min(start + chunk_size, len(tokens))
            
            # Extract chunk tokens
            chunk_tokens = tokens[start:end]
            
            # Decode back to text
            chunk_text = self.encoding.decode(chunk_tokens)
            chunks.append(chunk_text)
            
            # Move start position with overlap
            start = end - overlap_tokens
            
            # Avoid infinite loop with very small chunks
            if start >= end:
                break
        
        return chunks


# Global instances
_embedding_provider: Optional[EmbeddingProvider] = None
_token_counter: Optional[TokenCounter] = None


def get_embedding_provider() -> EmbeddingProvider:
    """Get the global embedding provider instance."""
    global _embedding_provider
    if _embedding_provider is None:
        _embedding_provider = AzureOpenAIEmbeddings()
    return _embedding_provider


def get_token_counter() -> TokenCounter:
    """Get the global token counter instance."""
    global _token_counter
    if _token_counter is None:
        _token_counter = TokenCounter()
    return _token_counter