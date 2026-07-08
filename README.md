# PaperMind

> AI-powered knowledge assistant. Upload your PDFs per subject and chat with them — PaperMind answers your questions with precise citations that jump straight to the source page.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Vue 3](https://img.shields.io/badge/Vue-3-4FC08D?logo=vuedotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL%20+%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

PaperMind turns a pile of PDFs into a searchable, conversational knowledge base. Each PDF page is read as an **image** by Google Gemini (so formulas, tables, diagrams and code are understood — not just plain text), chunked into structured pieces, embedded locally, and stored in PostgreSQL. When you ask a question, a **hybrid retriever** (semantic vectors + keyword search) finds the most relevant chunks and Gemini writes an answer with inline citations you can click to open the exact PDF page.

---

## Features

- **Per-subject RAG chat** — pick a subject and ask questions; answers are grounded strictly in that subject's uploaded materials.
- **Vision-based PDF chunking** — every page is rendered to an image and sent to Gemini, which extracts structured chunks (`text`, `formula`, `table`, `code`, `diagram`), section titles, and search keywords. Formulas come back as LaTeX and tables as Markdown.
- **Hybrid vector + BM25 search** — combines pgvector cosine similarity with PostgreSQL full-text (`tsvector`) keyword matching, fused via Reciprocal Rank Fusion (RRF) for better recall than either alone.
- **Inline PDF viewer with citation jump** — answers include clickable `[1]`, `[2]` citations; clicking one opens the source PDF at the exact page right beside the chat.
- **"Ask about this page"** — while viewing a PDF page, ask a question about it directly; the current page image plus text from the neighboring pages (N-1 / N+1) is sent to Gemini for a focused answer.
- **Local embeddings, zero embedding API cost** — uses `sentence-transformers` with `BAAI/bge-m3` (1024-dim, strong multilingual support incl. Cyrillic/Macedonian) running on your own hardware.
- **Multilingual** — extraction, retrieval, and answers preserve the source language and respond in the language of your question.

---

## Tech stack

| Layer | Technologies |
| --- | --- |
| **Backend** | FastAPI, SQLAlchemy (async), Alembic, Pydantic, Uvicorn |
| **Database** | PostgreSQL with the `pgvector` extension (vector + `tsvector` full-text search) |
| **AI** | Google Gemini via `google-genai` (vision chunking + chat), `sentence-transformers` (local embeddings) |
| **PDF** | PyMuPDF (`fitz`) for page rendering, `pdfjs-dist` in the browser viewer |
| **Frontend** | Vue 3, TypeScript, Vite, Tailwind CSS v4, Pinia, Vue Router, markdown-it |
| **Infra** | Docker, Docker Compose |

---

## How it works

### Ingestion pipeline (`backend/app/services/ingestion/`)

When you upload a PDF to a subject, `IngestionPipeline.ingest_pdf` runs the full flow:

```
PDF upload
  → PdfRenderer        render each page to a 200-DPI PNG (PyMuPDF)
  → VisionChunker      send the page image to Gemini → structured chunks
                       (content, chunk_type, section_title, keywords)
  → LocalEmbedder      embed each chunk locally (BAAI/bge-m3, normalized)
  → PostgreSQL         store Document + DocumentChunk rows
                       (embedding → pgvector, content+keywords → tsvector)
```

### Query path (`backend/app/services/agents/rag_chat/`)

```
Question
  → HybridRetriever    embed the query, run vector search (pgvector) AND
                       BM25 keyword search (tsvector), fuse with RRF → top-K chunks
  → RagChatAgent       build a prompt with the retrieved sources + recent history
  → Gemini             answer using ONLY the sources, citing them as [1], [2], ...
  → Response           message + SourceReferences (document, filename, page, snippet)
```

The **"Ask about this page"** flow (`PageChatAgent`) is separate: it skips retrieval and instead sends the rendered page image plus the text chunks from the adjacent pages directly to Gemini.

---

## Prerequisites

**Option A — Docker (recommended):**
- Docker and Docker Compose

**Option B — Manual setup:**
- Python **3.12** (local dev uses 3.12; the backend Docker image is built on `python:3.13-slim` and the code runs on both)
- Node.js **20+** (frontend `package.json` requires `>=20`)
- PostgreSQL with the **pgvector** extension (the Compose stack uses the `ankane/pgvector` image)
- A **Google Gemini API key**
- Redis and SMTP are **optional** (not required to run; reserved for future features)

---

## Environment variables

### Backend (`backend/.env`, see `backend/.env.example`)

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `APP_NAME` | yes | `PaperMind` | Application name shown in API metadata |
| `ENVIRONMENT` | yes | `development` | Environment label |
| `API_V1_PREFIX` | yes | `/api/v1` | Prefix for all v1 routes and the docs URL |
| `DATABASE_URL` | yes | — | SQLAlchemy DB URL (`postgresql+psycopg2://...`); converted to asyncpg at runtime |
| `POSTGRES_SERVER` | yes | `localhost` | Postgres host |
| `POSTGRES_PORT` | yes | `5432` | Postgres port |
| `POSTGRES_DB` | yes | `papermind_db` | Database name |
| `POSTGRES_USER` | yes | `postgres` | Database user |
| `POSTGRES_PASSWORD` | yes | `postgres` | Database password |
| `SECRET_KEY` | yes | — | Secret used for signing JWTs |
| `ENCRYPTION_KEY` | no | — | Fernet key for encrypting secrets at rest (per-user Gemini keys), separate from `SECRET_KEY`. Generate via `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. If unset, derived from `SECRET_KEY` (dev-only, logs a warning). Changing it makes previously stored keys undecryptable (users re-enter). |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | yes | `30` | JWT access-token lifetime (minutes) |
| `JWT_ALGORITHM` | yes | `HS256` | JWT signing algorithm |
| `LOG_LEVEL` | no | `INFO` | Logging level |
| `CORS_ORIGINS` | no | `http://localhost:5173` | Comma-separated allow-list of browser origins (credentials are enabled, so never `*`). Production example: `https://app.example.com,https://www.example.com` |
| `ADMIN_EMAILS` | no | — | Comma-separated emails granted admin on register (and promoted at login if pre-existing). Admins may publish global content and list all users. |
| `REDIS_URL` | no | — | Redis connection URL (optional; reserved for future caching/jobs) |
| `EMAIL_FROM` | no | — | Default "from" address for outgoing email (optional) |
| `SMTP_HOST` | no | — | SMTP server host (optional) |
| `SMTP_PORT` | no | — | SMTP server port (optional) |
| `SMTP_USER` | no | — | SMTP username (optional) |
| `SMTP_PASSWORD` | no | — | SMTP password (optional) |
| `GEMINI_API_KEY` | **yes** | — | Google Gemini API key (vision chunking + chat) |
| `GEMINI_MODEL` | no | `gemini-3.5-flash` | Gemini model used for chunking and chat |
| `EMBEDDING_MODEL` | no | `BAAI/bge-m3` | Local sentence-transformers model |
| `EMBEDDING_DIMENSION` | no | `1024` | Embedding vector dimension (must match the model & DB column) |

### Frontend (`frontend/.env`, see `frontend/.env.example`)

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `VITE_API_URL` | no | `/api/v1` | Base URL the frontend uses to reach the API |
| `VITE_PROXY_TARGET` | no | `http://localhost:8000` | Dev-server proxy target for `/api` (Docker sets this to `http://papermind-backend:8000`) |

---

## Setup & run

### Option A — Docker Compose

```bash
# 1. Create the env files
cp backend/.env.example backend/.env     # then set GEMINI_API_KEY (and SECRET_KEY)
cp frontend/.env.example frontend/.env

# 2. Bring up the stack (backend, frontend, pgvector)
cd docker
docker compose up
```

Services:
- Backend API → http://localhost:8000
- Interactive API docs → http://localhost:8000/api/v1/docs
- Frontend → http://localhost:5173
- PostgreSQL (pgvector) → localhost:5432

> Note: the Compose stack does not include a Redis service, and Redis is not required to run PaperMind. If you later add features that need Redis, run one separately and set the optional `REDIS_URL`.

### Option B — Manual

**Backend**

```bash
# from the repo root
pip install torch --index-url https://download.pytorch.org/whl/cpu   # CPU build for sentence-transformers
pip install -r requirements.txt          # add -r requirements-dev.txt for tooling/tests

cd backend
cp .env.example .env                      # set GEMINI_API_KEY, DATABASE_URL, etc.
alembic upgrade head                      # run database migrations
uvicorn app.main:app --reload --port 8000
```

API docs will be at http://localhost:8000/api/v1/docs.

**Frontend**

```bash
cd frontend
cp .env.example .env
npm install
npm run dev                               # Vite dev server on http://localhost:5173
```

Other frontend scripts: `npm run build`, `npm run preview`, `npm run lint`, `npm run type-check`.

---

## Testing

Backend tests run against **real PostgreSQL + pgvector** (the models use
Postgres-only column types). Each run provisions a uniquely named throwaway
database and drops it afterwards, so runs are isolated and parallel-safe.

```bash
# start the shared pgvector container (publishes localhost:5432)
docker compose -f docker/docker-compose.yml up -d papermind-db

cd backend
export TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432
pytest            # 30 passed with the DB up; DB-backed tests skip if it is down
```

Frontend: `npm run type-check` and `npm run build`. See
[`parallel-plan/TESTING.md`](parallel-plan/TESTING.md) for full details
(venv setup, `TEST_DATABASE_URL`, CI, and migration checks).

---

## Using PaperMind

The API surface lives under `/api/v1` (see the routers in `backend/app/api/v1/routers/`):

1. **Create a subject** — `POST /api/v1/subjects/` with `{ name, slug, description? }`.
2. **Upload a PDF** — `POST /api/v1/subjects/{subject_id}/documents` (multipart `file`, PDF only). This triggers the full render → vision-chunk → embed → store pipeline and returns the page/chunk counts.
3. **Chat** — `POST /api/v1/chat/` with `{ message, subject_id, conversation_id? }` for RAG chat, or `POST /api/v1/chat/page` to ask about a specific page.

Supporting endpoints include listing subjects/documents, serving the raw PDF (`/documents/{id}/file`) and per-page images (`/documents/{id}/pages/{n}/image`), conversation history, plus health, user, and auth (`/auth/register`, `/auth/token`) routes. From the UI, browse subjects on the home page and open `/chat/{subjectSlug}` to chat, view the source PDF, and click citations to jump to the cited page.

---

## Project structure

```
papermind/
├── backend/
│   ├── app/
│   │   ├── api/v1/routers/        # auth, chat, documents, subjects, health, user
│   │   ├── core/                  # config, security, logging
│   │   ├── db/                    # async session, declarative base
│   │   ├── middleware/            # request timing, registration
│   │   ├── models/                # Subject, Document, DocumentChunk, Conversation, Message, User
│   │   ├── schemas/               # Pydantic request/response models
│   │   ├── services/
│   │   │   ├── agents/
│   │   │   │   ├── llm_client.py        # GeminiClient (google-genai)
│   │   │   │   └── rag_chat/            # agent, page_agent, retriever
│   │   │   ├── ingestion/              # pdf_renderer, vision_chunker, embedder, pipeline
│   │   │   ├── auth.py / user.py / health.py
│   │   │   └── ...
│   │   ├── static/uploads/        # uploaded PDFs (created at startup, served at /static/uploads)
│   │   └── main.py                # FastAPI app factory
│   ├── alembic/                   # migrations (alembic.ini + versions/)
│   └── tests/
├── frontend/
│   └── src/
│       ├── api/                   # client + typed service wrappers
│       ├── components/layout/     # AppHeader
│       ├── layouts/               # DefaultLayout
│       ├── pages/                 # HomePage, ChatPage (inline chat + PDF viewer)
│       ├── router/                # routes: /, /chat, /chat/:subjectSlug
│       └── types/                 # shared TypeScript types
├── docker/
│   ├── backend/Dockerfile         # python:3.13-slim, multi-stage
│   ├── frontend/Dockerfile        # node:22-alpine dev / nginx prod
│   └── docker-compose.yml
├── requirements.txt
└── requirements-dev.txt
```
