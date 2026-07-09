# PaperMind

> AI-powered collaborative study assistant. Upload PDFs, Markdown, text and images into shared **Knowledge Spaces** and chat with them — PaperMind streams answers with precise citations that jump straight to the source, and turns your material into quizzes, flashcards, and study guides.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Vue 3](https://img.shields.io/badge/Vue-3-4FC08D?logo=vuedotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL%20+%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

PaperMind turns your study materials into a searchable, conversational knowledge base. PDF pages (and standalone images) are read as **images** by Google Gemini — so formulas, tables, diagrams and code are understood, not just plain text — while Markdown and plain-text files are chunked directly; every chunk is embedded via the **Gemini embedding API** and stored in PostgreSQL. When you ask a question, a **hybrid retriever** (semantic vectors + keyword search) finds the most relevant chunks and Gemini writes a streaming answer with inline citations you can click to open the exact source.

Materials live in **Knowledge Spaces** (shared, subscribable collections). Any owner can publish a Space to the community, choosing per document whether each is **Shared** with everyone or kept **Only me** — and that visibility is enforced everywhere, including retrieval. Sign in with email/password or **Google**.

---

## Features

- **Knowledge Spaces** — materials live in **Spaces** (shared, subscribable collections). Browse **your spaces** and **community spaces** with search, sort, and visibility/membership/has-docs filters; clickable cards open a Space; create a Space straight from the library. **Any owner can publish** their own Space to the community (no admin gate) — publishing is a positive, reversible action confirmed with a consequence prompt.
- **Multi-format ingestion** — upload **PDF, Markdown (`.md`), plain text (`.txt`), and images (`.png` / `.jpg` / `.webp`)**. Each format has its own ingestion strategy (PDFs and images go through Gemini vision; text/markdown are chunked directly), validated by extension **and** per-format magic bytes. A drag-and-drop upload modal shows per-file progress and an explicit public/private choice; a multi-format viewer renders PDF, image, rendered Markdown, and preformatted text.
- **Per-document visibility** — inside a public Space each document is either **Shared** (visible to the community and usable by members' chats) or **Only me** (owner + explicitly-added members only). Default at upload is **Only me** (private-by-default); visibility is enforced in listing, RAG retrieval, **and** direct file/page-image fetches — a community browser can never see or retrieve another user's private material.
- **ChatGPT-style chat** — a global left **conversation sidebar** across all spaces (Today / Previous 7 days / Older grouping, search, rename/delete, collapsible with persisted width) and a right **materials panel** with a prominent "Add material" CTA and a space switcher/breadcrumb. Answers **stream token-by-token** (Server-Sent Events), grounded strictly in the Space's materials. Messages carry avatars, timestamps, copy, and retry-on-error; the user message is persisted before streaming and partial answers survive an abort/network blip (no vanishing turns).
- **Inline citations with source jump** — answers include clickable `[1]`, `[2]` citations; clicking one opens the source beside the chat (the exact PDF page, or the image/markdown/text document). The full source is viewable in-app.
- **"Ask about this page"** — while viewing a PDF page, ask a question about it directly; the current page image plus text from the neighboring pages (N-1 / N+1) is sent to Gemini for a focused answer.
- **Background ingestion with live progress** — uploads return immediately (`202`) and a per-format (render →) chunk → embed → store pipeline runs in an in-process async worker with bounded concurrency and retries. The UI shows a status chip (`pending` → `processing` → `completed` / `failed`) that polls until done, with a **Retry** (re-ingest) action for failures.
- **Vision-based chunking** — PDF pages and images are sent to Gemini, which extracts structured chunks (`text`, `formula`, `table`, `code`, `diagram`), section titles, and search keywords. Formulas come back as LaTeX and tables as Markdown.
- **Hybrid vector + keyword search** — combines pgvector cosine similarity with PostgreSQL full-text (`tsvector`) matching, fused via Reciprocal Rank Fusion (RRF) for better recall than either alone.
- **Folders** — organize documents into nested folders within a Space (drag-and-drop or keyboard "Move to…").
- **Study tools** — generate, per document or folder:
  - **Study guides** — a structured, cited Markdown summary of the material.
  - **Quizzes** — multiple-choice + short-answer questions; take an attempt, get graded (MCQs locally, short answers by Gemini) with per-question review and **source-page citations**.
  - **Flashcards** — a spaced-repetition deck (SM-2 algorithm) with due-count tracking and a review flow (Again / Hard / Good / Easy).
- **Accounts & auth** — email/password registration and login (JWT) **or Google Sign-In** (Google Identity Services ID-token flow; accounts auto-link by verified email). **Avatars** (Google picture or initials) appear top-right everywhere and on your chat messages. A per-user Gemini API key is stored **encrypted at rest** and can be **revealed to you** via an eye toggle on the settings page. Full **forgot / reset password** flow (tokenized, anti-enumeration, email or dev-log delivery).
- **Gemini API embeddings** — chunks are embedded with Gemini's `gemini-embedding-001` (Matryoshka-truncated to 1024-dim to fit the vector column), using each user's own Gemini key — no local model download.
- **Multilingual** — extraction, retrieval, and answers preserve the source language and respond in the language of your question.
- **Hardened by default** — access-controlled file serving (no public static mount), path-traversal-proof uploads (uuid filenames + magic-byte validation), owner-scoped conversations/study artifacts and per-document visibility (no IDOR), an explicit CORS allow-list, a global toast system + app error boundary, and rate limiting on auth **and** LLM-cost endpoints.

---

## Tech stack

| Layer | Technologies |
| --- | --- |
| **Backend** | FastAPI, SQLAlchemy (async), Alembic, Pydantic, Uvicorn, slowapi (rate limiting) |
| **Database** | PostgreSQL with the `pgvector` extension (vector + `tsvector` full-text search) |
| **AI** | Google Gemini via `google-genai` (vision chunking + streaming chat + grading + `gemini-embedding-001` embeddings) |
| **Auth** | JWT (`python-jose`), Argon2 password hashing (`pwdlib`), Google Identity Services ID-token verification (`google-auth`) |
| **Documents** | PyMuPDF (`fitz`) for PDF page rendering; `pdfjs-dist` + `markdown-it` in the browser viewer |
| **Frontend** | Vue 3, TypeScript, Vite, Tailwind CSS v4, Pinia, Vue Router, markdown-it |
| **Infra** | Docker, Docker Compose |

---

## How it works

### Ingestion pipeline (`backend/app/services/ingestion/`)

Upload is **asynchronous**: `POST …/documents` validates and stores the file, creates a `pending` `Document`, enqueues it on the in-process worker pool, and returns `202` immediately. The worker then runs:

```
Upload (202, status=pending)     PDF · Markdown · text · image
  → queue/worker       in-process asyncio worker picks up the job
  → per-format strategy
      · PDF    PdfRenderer renders each page to a PNG (PyMuPDF) → VisionChunker
      · image  raw bytes → VisionChunker (parameterized mime type)
      · md/txt read + chunk by headings/size — no render, no vision
  → VisionChunker      send each page/image to Gemini → structured chunks
                       (content, chunk_type, section_title, keywords);
                       pages run concurrently (INGESTION_CONCURRENCY) with retries
  → GeminiEmbedder     embed each chunk via the Gemini API (gemini-embedding-001,
                       Matryoshka-truncated to 1024-dim, L2-normalized)
  → PostgreSQL         store DocumentChunk rows; progress (pages_processed)
                       and status (processing → completed / failed) are updated live
```

Poll `GET /documents/{id}/status` (every ~2s) for `status` / `pages_processed` / `page_count`. Interrupted jobs (e.g. a restart) are marked `failed` on startup recovery and can be re-ingested. See [`parallel-plan/INGESTION-API.md`](parallel-plan/INGESTION-API.md) for the full contract.

### Query path (`backend/app/services/agents/rag_chat/`)

```
Question
  → HybridRetriever    embed the query, run vector search (pgvector) AND
                       keyword search (websearch_to_tsquery/tsvector), fuse with RRF
  → RagChatAgent       build a prompt with the retrieved sources + recent history
  → Gemini (stream)    answer using ONLY the sources, citing them as [1], [2], ...
  → SSE                meta → delta* → sources → done  (errors surface as event: error)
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
- A **Google Gemini API key** (each user supplies their own key in-app; it powers chat, ingestion **and** embeddings)
- **(Optional) A Google OAuth client id** to enable "Sign in with Google" (see [Google Sign-In setup](#google-sign-in-setup)) — the app runs fine without it
- Redis and SMTP are **optional** (not required to run; SMTP enables real password-reset emails, otherwise the reset link is logged)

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
| `ADMIN_EMAILS` | no | — | Comma-separated emails granted admin on register (and promoted at login if pre-existing). Admins can delete any space, re-ingest any document, and list all users. **Publishing is not admin-gated** — any owner may publish their own Space. |
| `GOOGLE_CLIENT_ID` | no | — | Google Identity Services OAuth 2.0 **Web** client id used to verify "Sign in with Google" ID tokens (`POST /auth/google`). Must match the frontend `VITE_GOOGLE_CLIENT_ID`. If blank, `/auth/google` returns `503` and the frontend hides the button (password login still works). See [Google Sign-In setup](#google-sign-in-setup). |
| `MAX_UPLOAD_SIZE_MB` | no | `50` | Max upload size in MB for any format (rejected mid-stream with `413`) |
| `MAX_PDF_PAGES` | no | `300` | Max page count accepted after opening the PDF (`413` if exceeded) |
| `INGESTION_CONCURRENCY` | no | `4` | Concurrent Gemini vision page calls per document during background ingestion |
| `PASSWORD_RESET_TOKEN_TTL_MINUTES` | no | `60` | Lifetime (minutes) of a password-reset token |
| `FRONTEND_BASE_URL` | no | `http://localhost:5173` | Base URL used to build the reset link: `{FRONTEND_BASE_URL}/reset-password?token=...` |
| `REDIS_URL` | no | — | Redis connection URL (optional; reserved for future caching/jobs) |
| `EMAIL_FROM` | no | — | "From" address for password-reset email. If `SMTP_HOST` + `EMAIL_FROM` are unset, the reset link is logged instead (dev fallback) |
| `SMTP_HOST` | no | — | SMTP server host (optional; enables real reset emails) |
| `SMTP_PORT` | no | — | SMTP server port (optional) |
| `SMTP_USER` | no | — | SMTP username (optional; auth only used when set) |
| `SMTP_PASSWORD` | no | — | SMTP password (optional) |
| `GEMINI_API_KEY` | no | — | Server-level Gemini key (optional convenience default; per-user keys are the source of truth for chat/upload) |
| `GEMINI_MODEL` | no | `gemini-3.5-flash` | Gemini model used for chunking, chat, and grading |
| `EMBEDDING_MODEL` | no | `gemini-embedding-001` | Gemini API embedding model (no local model); output is Matryoshka-truncated to `EMBEDDING_DIMENSION`. Uses each user's Gemini key |
| `EMBEDDING_DIMENSION` | no | `1024` | Embedding vector dimension (must match the DB `Vector` column) |

### Frontend (`frontend/.env`, see `frontend/.env.example`)

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `VITE_API_URL` | no | `/api/v1` | Base URL the frontend uses to reach the API |
| `VITE_PROXY_TARGET` | no | `http://localhost:8000` | Dev-server proxy target for `/api` (Docker sets this to `http://papermind-backend:8000`) |
| `VITE_GOOGLE_CLIENT_ID` | no | — | Google Identity Services **Web** client id for the "Sign in with Google" button. Must match the backend `GOOGLE_CLIENT_ID`. Leave empty to hide the button and disable Google sign-in (password auth still works). See [Google Sign-In setup](#google-sign-in-setup). |

---

## Setup & run

### Option A — Docker Compose

```bash
# 1. Create the env files
cp backend/.env.example backend/.env     # then set SECRET_KEY (GEMINI_API_KEY is optional)
cp frontend/.env.example frontend/.env

# 2. Bring up the stack (backend, frontend, pgvector)
cd docker
docker compose up --build

# 3. On first run, create the database schema (the app does not auto-migrate):
docker compose exec papermind-backend alembic upgrade head
```

Services:
- Backend API → http://localhost:8000
- Interactive API docs → http://localhost:8000/api/v1/docs
- Frontend → http://localhost:5173
- PostgreSQL (pgvector) → localhost:5432

> The backend service reads `backend/.env` via Compose's `env_file`, so every backend setting above is passed through automatically — no per-variable wiring in the compose file. The Postgres container reads the same `POSTGRES_*` values. There is **no Redis service** and Redis is not required; if you later add a feature that needs it, run one separately and set `REDIS_URL`.

### Option B — Manual

**Backend**

```bash
# from the repo root
pip install -r requirements.txt          # add -r requirements-dev.txt for tooling/tests

cd backend
cp .env.example .env                      # set SECRET_KEY, DATABASE_URL, GEMINI_* vars, etc.
alembic upgrade head                      # run database migrations
uvicorn app.main:app --reload --port 8000
```

> No heavy local ML dependencies: embeddings run through the Gemini API, so there is no `torch`/`sentence-transformers` download.

API docs will be at http://localhost:8000/api/v1/docs.

**Frontend**

```bash
cd frontend
cp .env.example .env
npm install
npm run dev                               # Vite dev server on http://localhost:5173
```

Other frontend scripts: `npm run build`, `npm run preview`, `npm run lint`, `npm run type-check`, `npm run test:unit`.

---

## Google Sign-In setup

Google sign-in is **optional** and **feature-flagged**: with no client id configured, the "Sign in with Google" button is hidden and `POST /auth/google` returns `503` — email/password auth works exactly as before. To enable it you need one **OAuth 2.0 Web client id** from Google, used by both the backend (to verify ID tokens) and the frontend (to render the button).

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and create or select a project.
2. **APIs & Services → OAuth consent screen** — configure it (User type *External* is fine). While the app is in "Testing", add the Google accounts you'll sign in with as **Test users**.
3. **APIs & Services → Credentials → Create Credentials → OAuth client ID**. Choose **Application type: Web application**.
4. Under **Authorized JavaScript origins**, add every origin the app is served from — e.g. `http://localhost:5173` for local dev (and your production URL later). *No* redirect URI is needed: this uses the Google Identity Services **ID-token** flow, not the OAuth redirect/code flow.
5. Create it and copy the generated **Client ID** (looks like `1234567890-abc123.apps.googleusercontent.com`).
6. Put the **same** value in both env files — they must match, because the backend verifies each ID token's audience against it:
   - `backend/.env` → `GOOGLE_CLIENT_ID=1234567890-abc123.apps.googleusercontent.com`
   - `frontend/.env` → `VITE_GOOGLE_CLIENT_ID=1234567890-abc123.apps.googleusercontent.com`
7. Restart the backend and rebuild/restart the frontend. The Google button now appears on the login and register pages.

**How it works:** the frontend loads Google Identity Services, renders the button with `VITE_GOOGLE_CLIENT_ID`, and on success POSTs the resulting ID token to `POST /auth/google`. The backend verifies it against `GOOGLE_CLIENT_ID`, requires a Google-asserted verified email, then **resolves the account**: match by `google_id`, else link to an existing user with the same verified email (filling in avatar/name), else create a new Google-only user (no password). It returns the same app JWT as password login. There are no refresh tokens and no client secret.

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
pytest            # full suite green with the DB up; DB-backed tests skip if it is down
ruff check app tests
```

Frontend:

```bash
cd frontend
npm run type-check
npm run build
npm run test:unit
```

See [`parallel-plan/TESTING.md`](parallel-plan/TESTING.md) for full details
(venv setup, `TEST_DATABASE_URL`, CI, and migration checks).

---

## API overview

The API surface lives under `/api/v1` (see the routers in `backend/app/api/v1/routers/`). All non-auth routes require an `Authorization: Bearer <jwt>` header.

- **Auth** — `POST /auth/register`, `POST /auth/token` (login), `POST /auth/google` (Sign in with Google; `503` when unconfigured), `POST /auth/forgot-password`, `POST /auth/reset-password` (all rate-limited).
- **Users** — `GET /users/me` (profile incl. `avatar_url`), `PUT /users/me/gemini-key` (validated + encrypted), `GET /users/me/gemini-key` (owner-only decrypt/reveal for the eye toggle), `DELETE /users/me/gemini-key`, `GET /users/` (admin only).
- **Spaces (subjects) & sharing** — `GET/POST /subjects/`, `GET /subjects/public` (community), `GET /subjects/{slug}`, `PATCH/DELETE /subjects/{id}`, `POST/DELETE /subjects/{id}/subscribe`, `…/members` (owner-only member management). Publishing = setting a Space's `is_global` via `PATCH` — **allowed for any owner** (no admin gate). Routes/params keep the `subjects` name; the UI calls them Spaces.
- **Folders** — CRUD under a Space for organizing documents.
- **Documents (multi-format, background ingestion)** — `POST /subjects/{id}/documents` (`202`; PDF/Markdown/TXT/image, per-upload public/private choice), `GET /subjects/{id}/documents` (filtered by per-doc visibility), `GET /documents/{id}/status` (poll), `POST /documents/{id}/reingest`, `PATCH /documents/{id}` (move), `GET /documents/{id}/file` (media type per format), `GET /documents/{id}/pages/{n}/image` (PDF only), `DELETE /documents/{id}`. File and page-image serving enforce per-document visibility (an "Only me" doc in a public Space is `404` to non-members).
- **Chat (SSE)** — `POST /chat/` and `POST /chat/page` stream `text/event-stream`; `GET /chat/conversations` (global list across all Spaces for the sidebar), `GET/PATCH/DELETE /chat/conversations/{id}`, and `GET /subjects/{id}/conversations` for per-space history.
- **Study** — `POST/GET/DELETE /study/guides`, `/study/quizzes` (+ `…/attempts`, `…/attempts/{id}/submit`), `/study/decks` (+ `…/review`, `…/cards/{id}/review`).
- **Health** — `GET /health`.

From the UI: register/login (email/password or Google), add your Gemini key in your profile (with a reveal toggle), browse your and community Spaces, upload PDFs/Markdown/text/images choosing Shared or Only-me, open `/chat/{subjectSlug}` to chat with the source viewer and conversation sidebar, and open `/study/{subjectSlug}` for guides, quizzes, and flashcards.

---

## Project structure

```
papermind/
├── backend/
│   ├── app/
│   │   ├── api/v1/routers/        # auth, user, subjects, folders, documents, chat, study, health
│   │   ├── core/                  # config, security (JWT + Fernet), logging, ratelimit
│   │   ├── db/                    # async session, declarative base
│   │   ├── middleware/            # CORS, request timing
│   │   ├── models/                # User, Subject, SubjectMember, Folder, Document, DocumentChunk,
│   │   │                          #   Conversation, Message, StudyGuide, Quiz, Flashcard, ...
│   │   ├── schemas/               # Pydantic request/response models
│   │   ├── services/
│   │   │   ├── access.py                # subject/document ACL + is_global guard + Gemini-key gate
│   │   │   ├── agents/
│   │   │   │   ├── llm_client.py        # GeminiClient (google-genai)
│   │   │   │   └── rag_chat/            # agent, page_agent, retriever
│   │   │   ├── ingestion/              # pdf_renderer, vision_chunker, embedder, pipeline, queue
│   │   │   ├── study/                  # runner, grading, srs (SM-2)
│   │   │   ├── auth.py / email.py / health.py
│   │   │   └── ...
│   │   ├── static/uploads/        # uploaded PDFs (created at startup; served ONLY via
│   │   │                          #   access-controlled endpoints — never a public static mount)
│   │   └── main.py                # FastAPI app factory (limiter, middleware, ingestion lifespan)
│   ├── alembic/                   # migrations (alembic.ini + versions/)
│   └── tests/
├── frontend/
│   └── src/
│       ├── api/                   # client + typed service wrappers
│       ├── components/            # chat/, study/, ui/ (Modal, status chip, ...), layout/
│       ├── pages/                 # Library, Chat (viewer + streaming), Study, Profile, auth pages, 404
│       ├── stores/                # Pinia: auth, materials, chat, ...
│       ├── router/                # routes incl. /chat/:subjectSlug, /study/:subjectSlug
│       └── types/                 # shared TypeScript types
├── docker/
│   ├── backend/Dockerfile         # python:3.13-slim, multi-stage
│   ├── frontend/Dockerfile        # node dev / nginx prod
│   └── docker-compose.yml
├── parallel-plan/                 # build plan, testing guide, ingestion API contract
├── requirements.txt
└── requirements-dev.txt
```

---

## Known limitations

- **In-process ingestion queue** — background ingestion runs in the API process (asyncio worker pool), not a separate broker. It does not survive a restart mid-job: interrupted documents are marked `failed` on startup and can be re-ingested. Single-node only.
- **No refresh tokens** — JWT access tokens expire after `ACCESS_TOKEN_EXPIRE_MINUTES`; there is no refresh-token rotation, so users re-authenticate when a token lapses.
- **Docker does not auto-migrate** — run `alembic upgrade head` once after `docker compose up` (see setup).
- **Rate limiting is per-process, in-memory** — slowapi keeps counters in memory, so limits are per instance; horizontal scaling would need a shared (e.g. Redis) store.

---

## Known gaps / future work

PaperMind is pivoting from a solo "chat with your PDFs" tool toward a collaborative knowledge platform for students; the current release intentionally stops short of the following, which are deliberate next steps rather than bugs:

- **Community moderation** — publishing a Space to the community is open to any owner and has no reporting/takedown/spam controls yet. Mitigations today: browsing the community is opt-in and owners only ever publish their own content. `ensure_can_set_global` is retained as the single, documented hook to reintroduce moderation/rate-limits.
- **Custom avatar upload** — Google users get their Google picture and everyone else gets a generated initial; uploading a custom avatar is not supported yet.
- **Light mode** — the app ships only the dark "Scholarly Aurora" theme; there is no theme toggle.
- **Real-time collaboration** — no live co-editing, presence, whiteboards/boards, or collaborative docs. The "Space" model and per-document visibility are designed to accommodate these later, but they are not built.
