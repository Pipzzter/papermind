<div align="center">
  <img src="./frontend/public/papermind-logo.png" alt="PaperMind logo" width="112" height="112">
  <h1>PaperMind</h1>
  <p>Upload your notes. Learn together.</p>
  <p><strong>For students turning course materials into shared knowledge,<br>with cited answers, study guides, quizzes, and flashcards.</strong></p>
  <p><a href="#how-to-run-it"><strong>▶ Run PaperMind locally</strong></a></p>
  <p><a href="#what-it-does">What it does</a> · <a href="#who-it-is-for">Who it's for</a> · <a href="#how-to-run-it">Run it</a> · <a href="#see-it-working">Walkthrough</a> · <a href="#how-the-ai-works">How the AI works</a> · <a href="#how-its-built">How it's built</a> · <a href="#does-it-hold-up">Tests</a></p>
</div>

---

## What it does

- **Bring your materials together.** Upload PDFs, Markdown, plain text, and images into Knowledge Spaces, organized with folders.
- **Ask questions and check the source.** Stream answers with clickable citations, open the exact source page beside chat, or ask about a PDF page directly.
- **Turn reading into practice.** Generate study guides, quizzes with grading, and flashcards with spaced repetition.
- **Study with others.** Share private Spaces through revocable invite links, publish public Spaces, and follow contributions in an activity feed. Public Spaces support both visitor-visible and members-only documents.
- **Make it yours.** Choose Gemini or OpenAI, sign in with email/password or Google, and use light or dark mode.

## Who it is for

Students working through lecture notes, study groups building a shared course library, and independent learners who want to trace AI answers back to their own materials.

## How to run it

**Requires Docker and Docker Compose.** AI features need a server-side OpenAI key for embeddings and a Gemini or OpenAI key added by each user in **Profile settings**.

From the repository root, create the environment files:

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

Edit `backend/.env` for the Docker network:

```dotenv
DATABASE_URL=postgresql+psycopg2://postgres:postgres@papermind-db:5432/papermind_db
POSTGRES_SERVER=papermind-db
SECRET_KEY=replace-with-a-long-random-secret
OPENAI_API_KEY=your-openai-api-key
```

Then start the app and apply database migrations:

```bash
docker compose -f docker/docker-compose.yml up -d --build
docker compose -f docker/docker-compose.yml exec papermind-backend alembic upgrade head
```

Open **[PaperMind](http://localhost:5173)** or the **[API docs](http://localhost:8000/api/v1/docs)**. Register, choose a username, and add your provider key in Profile settings.

See [backend configuration](backend/.env.example) and [frontend configuration](frontend/.env.example) for all options, including a dedicated `ENCRYPTION_KEY`, optional Google sign-in, and SMTP for password resets. Google sign-in uses matching `GOOGLE_CLIENT_ID` and `VITE_GOOGLE_CLIENT_ID` values; Redis is not required.

## See it working

After local setup, try this workflow with your own materials:

1. Create a **Space**, upload a short PDF or some notes, and wait for processing to finish.
2. Open **Chat** and ask, “What are the key ideas in this material?” Click a citation to inspect the source.
3. Open the Space's **Learn** tab and generate a quiz, flashcard deck, or study guide.
4. Create an **invite link** so a friend can join the same Space.

This walkthrough uses live AI providers and requires the keys described above.

## How the AI works

1. **Read:** Gemini or OpenAI extracts text, formulas, tables, code, and diagrams from PDF pages and images. Markdown and plain text are chunked directly.
2. **Find:** OpenAI's `text-embedding-3-large` embeds chunks into PostgreSQL with pgvector. Questions use a combination of vector similarity and keyword search, filtered by document access.
3. **Explain:** Your selected provider receives the retrieved passages and streams an answer with citations. Study tools use the same materials to generate guides, quizzes, and flashcards.

Generation uses each user's encrypted provider key. Embeddings always use the server's OpenAI key so documents and questions share one embedding model. See the [ingestion pipeline](backend/app/services/ingestion/) and [chat agents](backend/app/services/agents/rag_chat/).

## How it's built

| Layer | Stack |
| --- | --- |
| Frontend | Vue 3, TypeScript, Vite, Tailwind CSS, Pinia |
| Backend | FastAPI, SQLAlchemy, Alembic, Pydantic |
| Storage & search | PostgreSQL, pgvector, full-text search |
| AI & documents | Gemini, OpenAI, PyMuPDF |
| Development | Docker Compose, pytest, Vitest, Ruff |

Explore [`backend/app/`](backend/app/), the [frontend developer guide](frontend/README.md), and [`docker/`](docker/). The [project logo](frontend/public/papermind-logo.png) and its [SVG source](frontend/public/papermind-logo.svg) live with the frontend's public assets.

## Does it hold up?

With the Docker stack running, run the existing checks from the repository root:

```bash
docker compose -f docker/docker-compose.yml exec -e TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@papermind-db:5432 papermind-backend pytest
docker compose -f docker/docker-compose.yml exec papermind-backend ruff check app tests
docker compose -f docker/docker-compose.yml exec papermind-frontend npm run test:unit
docker compose -f docker/docker-compose.yml exec papermind-frontend npm run build
```

Backend tests use an isolated temporary PostgreSQL database with pgvector; database-dependent tests skip when the server is unavailable. The frontend build includes TypeScript checks. Test suites live in [`backend/tests/`](backend/tests/) and alongside the [frontend code](frontend/src/).
