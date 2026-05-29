# Accurate RAG

Upload complex PDFs, extract them losslessly with a vision LLM, chunk + embed
them into a persistent vector database, and chat over them with a citation-aware
ReAct agent.

**Pipeline:** `render → extract (vision) → chunk → embed → chat`

- **Render** — each page is rasterized to PNG with PyMuPDF.
- **Extract** — every page image is sent to a vision model for lossless
  Markdown (tables, charts, and figures are transcribed in full).
- **Chunk** — page Markdown is split into token-based, page-tagged chunks.
- **Embed** — chunks are embedded and stored in a persistent Chroma DB.
- **Chat** — a LangGraph ReAct agent retrieves relevant chunks and answers with
  inline page citations.

One process serves both the JSON API and the built React UI on **port 8000**.

---

## Prerequisites

- An **OpenAI API key**.
- **Docker** (with Compose) — for the containerized run, **or**
- **[uv](https://docs.astral.sh/uv/)** + **Node.js 22+** — for local development.

## Configuration

Create a `.env` file in this directory:

```
OPENAI_API_KEY=sk-...
```

The key is **never baked into the image** — it is injected at runtime.

Tunable settings live in `config.py`:

| Setting | Default | Purpose |
|---|---|---|
| `MAX_PAGES` | `10` | Hard cap on pages processed per document |
| `CONCURRENCY` | `3` | Pages extracted in parallel (vision calls) |
| `DEFAULT_DPI` | `170` | Page render DPI |
| `MODEL` | `gpt-5.4` | Vision extraction model |
| `EMBEDDING_MODEL` | `text-embedding-3-large` | Embedding model |
| `CHAT_MODEL` | `gpt-5.4` | Chat agent model |
| `CHUNK_TOKENS` / `CHUNK_OVERLAP_TOKENS` | `700` / `120` | Chunking |
| `RETRIEVAL_K` | `6` | Chunks retrieved per search |

---

## Run with Docker (recommended)

### Using Compose

```bash
cd rag_accurate

# Build the image and start the app (reads OPENAI_API_KEY from .env)
docker compose up --build

# …or run detached
docker compose up --build -d
```

Open **http://localhost:8000**.

```bash
docker compose logs -f     # follow logs (when detached)
docker compose down        # stop — KEEPS ingested data
docker compose down -v     # stop and WIPE the rag-data volume (all docs + vectors)
```

### Using plain Docker

```bash
docker build -t rag-accurate:latest .

docker run --rm -p 8000:8000 \
  -e OPENAI_API_KEY=sk-... \
  -v rag-data:/app/data \
  rag-accurate:latest
```

**Data persistence:** ingested documents and the Chroma vector store live in the
`/app/data` volume (named `rag-data`), so they survive restarts. Drop the volume
to start clean.

**Rebuild after code changes:** `docker compose up --build`
(or `docker compose build --no-cache` for a clean rebuild).

---

## Local development

Run the backend and the Vite dev server in two terminals.

**Backend** (FastAPI on :8000):

```bash
cd rag_accurate
uv sync
uv run uvicorn backend.main:app --reload --port 8000
```

**Frontend** (Vite dev server on :5173, proxies `/api` → :8000):

```bash
cd rag_accurate/frontend
npm install
npm run dev
```

Open **http://localhost:5173** for development. To produce the production
bundle that the backend serves directly: `npm run build` (outputs `frontend/dist`).

---

## Project layout

```
rag_accurate/
├── backend/
│   ├── main.py        FastAPI app: documents, ingestion stream, chat
│   └── jobs.py        ingestion pipeline + on-disk persistence + live events
├── rag/
│   ├── chunking.py    token-based, page-tagged Markdown chunking
│   ├── store.py       persistent Chroma store + OpenAI embeddings
│   └── agent.py       streaming ReAct chat agent with citations
├── extractor.py       PDF render + vision extraction
├── config.py          tunable models / limits / prompt
├── frontend/          React + Vite + Tailwind UI
├── data/              PDFs, extracted Markdown, Chroma DB (gitignored)
├── Dockerfile         multi-stage build (frontend + Python runtime)
└── docker-compose.yml one-command build + run with a persistent volume
```

---

## Notes

- **Only the first `MAX_PAGES` (default 10) pages** of any document are processed
  — rendered, extracted, chunked, and embedded. The rest are ignored. This is
  surfaced as a note in the upload UI and shown per-document (e.g. `10/74 pages`).
- **Extraction is text-first:** the vision prompt (`config.py`) emits plain prose
  and bullet sentences — no Markdown tables/grids — because flattened, self-contained
  text embeds and retrieves far better in the vector store than pipe tables.
- **Chat sessions are ephemeral** (kept in memory); only ingested documents and
  their vectors persist on disk.
- **Restart caveat:** if the server is restarted *during* an ingestion, that
  document can remain stuck in the `running` state — there is currently no
  resume/reconcile on startup. Delete and re-upload it, or remove its folder
  under `data/docs/`.


----
docker run -d --name rag-accurate \
    -p 8000:8000 \
    -e OPENAI_API_KEY=sk-... \
    -v rag-data:/app/data \
    --restart unless-stopped \
    saivignanlc/rag_accurate:may28