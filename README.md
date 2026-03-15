# PaperMind

AI-powered university study assistant that lets students chat with their course materials. Upload lecture PDFs per subject, and PaperMind uses vision-based chunking (Gemini) + local embeddings + hybrid search (vector + BM25) to answer questions with precise citations back to the original document and page.

## Features

- **Per-Subject RAG Chatbot**: Select a subject, ask questions, get answers grounded in actual lecture materials
- **Vision-Based PDF Chunking**: Each PDF page is sent as an image to Gemini, which extracts structured content (text, formulas, tables, code, diagrams) with semantic understanding
- **Hybrid Search**: Combines vector similarity (local sentence-transformers embeddings) with BM25 keyword matching for superior retrieval
- **Inline PDF Viewer**: Click a citation `[1]` to open the source PDF at the exact page in a side panel
- **"Ask About This Page"**: Browse a PDF and ask questions about the current page — sends the page image + neighboring page context to the LLM
- **Local Embeddings**: Uses `sentence-transformers` (multilingual MiniLM) — no API costs for embeddings

## Tech Stack

- **Backend**: FastAPI, SQLAlchemy, Alembic, pgvector, PostgreSQL
- **Frontend**: Vue 3, TypeScript, Tailwind CSS, pdfjs-dist
- **AI**: Google Gemini (vision chunking + chat), sentence-transformers (local embeddings)
- **Infrastructure**: Docker, Docker Compose

## Project Structure

```
papermind/
├── backend/
│   ├── app/
│   │   ├── api/v1/routers/        # API endpoints (subjects, documents, chat)
│   │   ├── core/                  # Config, security, logging
│   │   ├── db/                    # Database session, base
│   │   ├── models/                # SQLAlchemy models (Subject, Document, Chunk, etc.)
│   │   ├── schemas/               # Pydantic schemas
│   │   └── services/
│   │       ├── agents/            # RAG chat agent, page agent
│   │       └── ingestion/         # PDF → vision chunking → embedding pipeline
│   ├── alembic/                   # Database migrations
│   └── tests/
├── frontend/
│   └── src/
│       ├── api/                   # API clients
│       ├── components/            # Vue components (ChatPanel, PdfViewer, etc.)
│       ├── pages/                 # HomePage, ChatPage
│       └── router/
├── docker/                        # Docker configuration
└── docs/
```

## Quick Start

```bash
# Start all services
cd docker
docker compose up -d

# Backend API docs
open http://localhost:8000/api/v1/docs

# Frontend
open http://localhost:5173
```
