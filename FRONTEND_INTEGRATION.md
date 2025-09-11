# Frontend Integration Guide for HIPAA RAG API

## 🎯 Overview

This guide shows how to integrate the HIPAA RAG API with your frontend application, focusing on:
- Server-Sent Events (SSE) for streaming chat
- File upload handling
- Citation display
- Real-time status updates

## 🔑 Authentication

All API endpoints require authentication via the `x-api-key` header:

```javascript
const API_BASE = 'https://hipaa-rag-api.onrender.com';
const API_KEY = process.env.NEXT_PUBLIC_API_KEY; // Set in your environment

const headers = {
  'x-api-key': API_KEY,
  'Content-Type': 'application/json'
};
```

## 📤 Document Upload

### Basic Upload Implementation

```javascript
// React component for file upload
import { useState } from 'react';

function DocumentUpload() {
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState(null);

  const handleFileUpload = async (file) => {
    setUploading(true);
    
    const formData = new FormData();
    formData.append('file', file);

    try {
      const response = await fetch(`${API_BASE}/v1/uploads`, {
        method: 'POST',
        headers: {
          'x-api-key': API_KEY
          // Don't set Content-Type for FormData
        },
        body: formData
      });

      if (!response.ok) {
        throw new Error(`Upload failed: ${response.statusText}`);
      }

      const result = await response.json();
      setUploadResult(result);
      
      // Start polling for processing status
      pollProcessingStatus(result.document_id);
      
    } catch (error) {
      console.error('Upload error:', error);
    } finally {
      setUploading(false);
    }
  };

  const pollProcessingStatus = async (documentId) => {
    const checkStatus = async () => {
      const response = await fetch(`${API_BASE}/v1/uploads/status`, {
        headers: { 'x-api-key': API_KEY }
      });
      const status = await response.json();
      
      // Update UI with processing status
      updateProcessingUI(status);
      
      // Continue polling if still processing
      if (status.processing > 0) {
        setTimeout(checkStatus, 2000);
      }
    };
    
    checkStatus();
  };

  return (
    <div className="upload-area">
      <input 
        type="file" 
        onChange={(e) => handleFileUpload(e.target.files[0])}
        accept=".pdf,.docx,.doc,.txt,.md"
        disabled={uploading}
      />
      {uploading && <div>Uploading...</div>}
      {uploadResult && (
        <div>
          Document uploaded: {uploadResult.filename}
          <br />
          Status: {uploadResult.status}
          <br />
          Job ID: {uploadResult.job_id}
        </div>
      )}
    </div>
  );
}
```

### Upload Status Monitoring

```javascript
// Real-time upload status component
function UploadStatus() {
  const [status, setStatus] = useState(null);

  useEffect(() => {
    const fetchStatus = async () => {
      try {
        const response = await fetch(`${API_BASE}/v1/uploads/status`, {
          headers: { 'x-api-key': API_KEY }
        });
        const data = await response.json();
        setStatus(data);
      } catch (error) {
        console.error('Status fetch error:', error);
      }
    };

    fetchStatus();
    const interval = setInterval(fetchStatus, 5000); // Update every 5 seconds
    
    return () => clearInterval(interval);
  }, []);

  if (!status) return <div>Loading status...</div>;

  return (
    <div className="status-dashboard">
      <h3>Document Processing Status</h3>
      <div className="status-grid">
        <div>Total Documents: {status.total_documents}</div>
        <div>Processing: {status.processing}</div>
        <div>Indexed: {status.indexed}</div>
        <div>Errors: {status.errors}</div>
        <div>Storage Used: {status.storage_used_mb} MB</div>
      </div>
    </div>
  );
}
```

## 🔍 Semantic Search

```javascript
// Search component with results display
function SearchInterface() {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);

  const performSearch = async () => {
    if (!query.trim()) return;
    
    setLoading(true);
    
    try {
      const params = new URLSearchParams({
        q: query,
        k: '6',
        min_score: '0.1'
      });
      
      const response = await fetch(`${API_BASE}/v1/retrieve?${params}`, {
        headers: { 'x-api-key': API_KEY }
      });
      
      if (!response.ok) {
        throw new Error(`Search failed: ${response.statusText}`);
      }
      
      const data = await response.json();
      setResults(data);
      
    } catch (error) {
      console.error('Search error:', error);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="search-interface">
      <div className="search-input">
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search documents..."
          onKeyPress={(e) => e.key === 'Enter' && performSearch()}
        />
        <button onClick={performSearch} disabled={loading}>
          {loading ? 'Searching...' : 'Search'}
        </button>
      </div>
      
      {results && (
        <div className="search-results">
          <h3>Found {results.total_results} results in {results.processing_time_ms}ms</h3>
          {results.results.map((result, index) => (
            <div key={index} className="result-item">
              <div className="result-header">
                <strong>{result.document_filename}</strong>
                <span className="score">Score: {result.score}</span>
              </div>
              <div className="result-text">{result.text}</div>
              <div className="result-meta">
                Chunk #{result.chunk_index} • Document ID: {result.document_id}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
```

## 💬 Streaming Chat with SSE

### Core Chat Implementation

```javascript
// Streaming chat component with SSE
import { useState, useRef } from 'react';

function StreamingChat() {
  const [messages, setMessages] = useState([]);
  const [currentMessage, setCurrentMessage] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [input, setInput] = useState('');
  const eventSourceRef = useRef(null);

  const sendMessage = async () => {
    if (!input.trim() || isStreaming) return;

    const userMessage = { role: 'user', content: input.trim() };
    setMessages(prev => [...prev, userMessage]);
    setInput('');
    setIsStreaming(true);
    setCurrentMessage('');

    const assistantMessage = { 
      role: 'assistant', 
      content: '', 
      citations: [],
      isComplete: false 
    };
    setMessages(prev => [...prev, assistantMessage]);

    try {
      const params = new URLSearchParams({
        q: userMessage.content
      });

      // Create EventSource for SSE
      const url = `${API_BASE}/v1/chat/stream?${params}`;
      const eventSource = new EventSource(url, {
        headers: { 'x-api-key': API_KEY }
      });
      
      eventSourceRef.current = eventSource;

      eventSource.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          
          switch (data.type) {
            case 'citations':
              // Update citations for the current message
              setMessages(prev => {
                const updated = [...prev];
                const lastMessage = updated[updated.length - 1];
                lastMessage.citations = data.citations;
                return updated;
              });
              break;
              
            case 'content':
              // Append content to current message
              setMessages(prev => {
                const updated = [...prev];
                const lastMessage = updated[updated.length - 1];
                lastMessage.content += data.content;
                return updated;
              });
              break;
              
            case 'done':
              // Mark message as complete
              setMessages(prev => {
                const updated = [...prev];
                const lastMessage = updated[updated.length - 1];
                lastMessage.isComplete = true;
                return updated;
              });
              setIsStreaming(false);
              eventSource.close();
              break;
              
            case 'error':
              console.error('Chat error:', data);
              setIsStreaming(false);
              eventSource.close();
              break;
          }
        } catch (error) {
          console.error('Failed to parse SSE data:', error);
        }
      };

      eventSource.onerror = (error) => {
        console.error('SSE error:', error);
        setIsStreaming(false);
        eventSource.close();
      };

    } catch (error) {
      console.error('Chat error:', error);
      setIsStreaming(false);
    }
  };

  const stopStreaming = () => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      setIsStreaming(false);
    }
  };

  return (
    <div className="chat-interface">
      <div className="messages">
        {messages.map((message, index) => (
          <ChatMessage 
            key={index} 
            message={message}
            isStreaming={isStreaming && index === messages.length - 1}
          />
        ))}
      </div>
      
      <div className="input-area">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask a question about your documents..."
          onKeyPress={(e) => e.key === 'Enter' && sendMessage()}
          disabled={isStreaming}
        />
        <button 
          onClick={isStreaming ? stopStreaming : sendMessage}
          disabled={!input.trim() && !isStreaming}
        >
          {isStreaming ? 'Stop' : 'Send'}
        </button>
      </div>
    </div>
  );
}
```

### Chat Message Component with Citations

```javascript
function ChatMessage({ message, isStreaming }) {
  const isUser = message.role === 'user';
  
  return (
    <div className={`message ${isUser ? 'user' : 'assistant'}`}>
      <div className="message-content">
        {message.content}
        {isStreaming && <span className="cursor">▊</span>}
      </div>
      
      {/* Display citations for assistant messages */}
      {!isUser && message.citations && message.citations.length > 0 && (
        <div className="citations">
          <h4>Sources:</h4>
          {message.citations.map((citation, index) => (
            <div key={index} className="citation-item">
              <span className="citation-number">{citation.index}</span>
              <span className="citation-source">
                {citation.document_name} • Chunk #{citation.chunk_index}
              </span>
              <span className="citation-score">
                Score: {citation.score.toFixed(3)}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
```

### Advanced SSE Error Handling

```javascript
// Enhanced SSE with reconnection and error handling
class RobustEventSource {
  constructor(url, options = {}) {
    this.url = url;
    this.options = options;
    this.reconnectDelay = 1000;
    this.maxReconnectDelay = 30000;
    this.reconnectAttempts = 0;
    this.maxReconnectAttempts = 5;
    
    this.connect();
  }

  connect() {
    this.eventSource = new EventSource(this.url);
    
    this.eventSource.onopen = () => {
      console.log('SSE connected');
      this.reconnectAttempts = 0;
      this.reconnectDelay = 1000;
      this.options.onOpen?.();
    };

    this.eventSource.onmessage = (event) => {
      this.options.onMessage?.(event);
    };

    this.eventSource.onerror = (error) => {
      console.error('SSE error:', error);
      this.eventSource.close();
      
      if (this.reconnectAttempts < this.maxReconnectAttempts) {
        setTimeout(() => {
          this.reconnectAttempts++;
          this.reconnectDelay = Math.min(
            this.reconnectDelay * 2, 
            this.maxReconnectDelay
          );
          this.connect();
        }, this.reconnectDelay);
      } else {
        this.options.onError?.(error);
      }
    };
  }

  close() {
    this.eventSource?.close();
  }
}
```

## 🎨 CSS Styles for Demo

```css
/* Chat interface styles */
.chat-interface {
  display: flex;
  flex-direction: column;
  height: 600px;
  border: 1px solid #ddd;
  border-radius: 8px;
}

.messages {
  flex: 1;
  overflow-y: auto;
  padding: 1rem;
  background: #f9f9f9;
}

.message {
  margin-bottom: 1rem;
  padding: 0.75rem;
  border-radius: 8px;
  max-width: 80%;
}

.message.user {
  background: #007bff;
  color: white;
  margin-left: auto;
}

.message.assistant {
  background: white;
  border: 1px solid #ddd;
}

.citations {
  margin-top: 0.5rem;
  padding-top: 0.5rem;
  border-top: 1px solid #eee;
  font-size: 0.875rem;
}

.citation-item {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.25rem;
}

.citation-number {
  background: #007bff;
  color: white;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.75rem;
}

.cursor {
  animation: blink 1s infinite;
}

@keyframes blink {
  0%, 50% { opacity: 1; }
  51%, 100% { opacity: 0; }
}

/* Upload interface styles */
.upload-area {
  border: 2px dashed #ddd;
  border-radius: 8px;
  padding: 2rem;
  text-align: center;
  margin-bottom: 1rem;
}

.status-dashboard {
  background: #f8f9fa;
  padding: 1rem;
  border-radius: 8px;
  margin-bottom: 1rem;
}

.status-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 1rem;
  margin-top: 0.5rem;
}

/* Search interface styles */
.search-interface {
  margin-bottom: 2rem;
}

.search-input {
  display: flex;
  gap: 0.5rem;
  margin-bottom: 1rem;
}

.search-input input {
  flex: 1;
  padding: 0.5rem;
  border: 1px solid #ddd;
  border-radius: 4px;
}

.result-item {
  background: white;
  border: 1px solid #ddd;
  border-radius: 8px;
  padding: 1rem;
  margin-bottom: 0.5rem;
}

.result-header {
  display: flex;
  justify-content: space-between;
  margin-bottom: 0.5rem;
}

.score {
  background: #e9ecef;
  padding: 0.25rem 0.5rem;
  border-radius: 4px;
  font-size: 0.875rem;
}
```

## 🚀 Demo Implementation Tips

### 1. Progressive Enhancement
Start with basic functionality and add streaming/real-time features progressively.

### 2. Error Boundaries
```javascript
class ChatErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return <div>Something went wrong with the chat interface.</div>;
    }
    return this.props.children;
  }
}
```

### 3. Loading States
Always provide visual feedback for async operations:
```javascript
const LoadingSpinner = () => (
  <div className="loading-spinner">
    <div className="spinner"></div>
    <span>Processing...</span>
  </div>
);
```

### 4. Environment Configuration
```javascript
// config.js
export const config = {
  API_BASE: process.env.NEXT_PUBLIC_API_BASE || 'https://hipaa-rag-api.onrender.com',
  API_KEY: process.env.NEXT_PUBLIC_API_KEY,
  MAX_FILE_SIZE: 10 * 1024 * 1024, // 10MB
  ALLOWED_FILE_TYPES: ['.pdf', '.docx', '.doc', '.txt', '.md'],
  POLLING_INTERVAL: 2000, // 2 seconds
  SSE_RECONNECT_DELAY: 1000
};
```

## 🧪 Testing Your Integration

### Unit Tests
```javascript
// Test file upload
test('should upload file successfully', async () => {
  const file = new File(['test content'], 'test.txt', { type: 'text/plain' });
  const result = await uploadFile(file);
  expect(result.status).toBe('uploaded');
});

// Test SSE parsing
test('should parse SSE messages correctly', () => {
  const mockData = '{"type": "content", "content": "Hello"}';
  const parsed = parseSSEMessage(mockData);
  expect(parsed.type).toBe('content');
});
```

### Integration Tests
Test the complete flow:
1. Upload document
2. Wait for processing
3. Perform search
4. Test chat with citations

This integration guide provides everything needed to build a robust frontend that showcases the RAG API's capabilities effectively for demos.