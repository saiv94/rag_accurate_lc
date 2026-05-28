"""FastAPI backend for the accurate RAG app.

Endpoints cover: document upload + ingestion (with a live progress stream),
the persistent document library, and ephemeral chat sessions whose turns are
answered by a streaming ReAct agent over the ingested vector store.
"""
import json
import os
import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config
from backend import jobs as J
from rag.agent import stream_chat

load_dotenv(os.path.join(J.PROJECT_ROOT, ".env"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    # On boot, flag any ingestion left 'running' by a previous crash/restart.
    J.reconcile_orphans()
    yield


app = FastAPI(title="Accurate RAG API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Ephemeral chat sessions (lost on restart — only ingested data persists).
SESSIONS: dict[str, dict] = {}

NDJSON = "application/x-ndjson"


def _require_key():
    if not os.environ.get("OPENAI_API_KEY"):
        raise HTTPException(status_code=400, detail="OPENAI_API_KEY is not set on the server (.env).")


# ----------------------------------------------------------------- config

@app.get("/api/config")
def get_config():
    return {
        "extraction_model": config.MODEL,
        "embedding_model": config.EMBEDDING_MODEL,
        "chat_model": config.CHAT_MODEL,
        "max_pages": config.MAX_PAGES,
        "concurrency": config.CONCURRENCY,
    }


# ----------------------------------------------------------------- documents

@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...)):
    _require_key()
    data = await file.read()
    try:
        return J.create_and_ingest(file.filename, data)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Could not read PDF: {e}")


@app.get("/api/documents")
def list_documents():
    return J.list_docs()


@app.get("/api/documents/{doc_id}")
def get_document(doc_id: str):
    meta = J.get_doc(doc_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Document not found.")
    summary = J._summary(meta)
    summary["pages_detail"] = [J._public_page(p) for p in meta.get("page_meta", [])]
    summary["content"] = J.doc_content(doc_id)
    return summary


@app.get("/api/documents/{doc_id}/events")
def document_events(doc_id: str):
    if not J.get_doc(doc_id):
        raise HTTPException(status_code=404, detail="Document not found.")
    return StreamingResponse(
        J.event_stream(doc_id),
        media_type=NDJSON,
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/documents/{doc_id}/pages/{index}/image")
def page_image(doc_id: str, index: int):
    path = J.page_image_path(doc_id, index)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Image not found.")
    return FileResponse(path, media_type="image/png")


@app.post("/api/documents/{doc_id}/stop")
def stop_document(doc_id: str):
    if not J.get_doc(doc_id):
        raise HTTPException(status_code=404, detail="Document not found.")
    if not J.stop_doc(doc_id):
        raise HTTPException(status_code=400, detail="Document is not running.")
    return {"ok": True}


@app.delete("/api/documents/{doc_id}")
def remove_document(doc_id: str):
    if not J.get_doc(doc_id):
        raise HTTPException(status_code=404, detail="Document not found.")
    J.delete_doc(doc_id)
    return {"ok": True}


# ----------------------------------------------------------------- chat

class CreateSession(BaseModel):
    doc_ids: list[str]


class ChatMessage(BaseModel):
    message: str


@app.post("/api/sessions")
def create_session(req: CreateSession):
    _require_key()
    valid = []
    for d in req.doc_ids:
        meta = J.get_doc(d)
        if meta and meta["status"] == "ingested":
            valid.append(d)
    if not valid:
        raise HTTPException(status_code=400, detail="Select at least one ingested document.")
    sid = uuid.uuid4().hex
    SESSIONS[sid] = {"doc_ids": valid, "messages": []}
    docs = [J._summary(J.get_doc(d)) for d in valid]
    return {"session_id": sid, "documents": docs}


@app.post("/api/sessions/{sid}/chat")
async def chat(sid: str, req: ChatMessage):
    _require_key()
    session = SESSIONS.get(sid)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found (it may have expired).")
    user_msg = req.message.strip()
    if not user_msg:
        raise HTTPException(status_code=400, detail="Empty message.")
    session["messages"].append({"role": "user", "content": user_msg})
    history = list(session["messages"])
    doc_ids = session["doc_ids"]

    async def gen():
        answer = ""
        try:
            async for evt in stream_chat(history, doc_ids):
                if evt["type"] == "token":
                    answer += evt["text"]
                yield json.dumps(evt) + "\n"
        except Exception as e:  # noqa: BLE001
            yield json.dumps({"type": "error", "error": str(e)}) + "\n"
        finally:
            if answer:
                session["messages"].append({"role": "assistant", "content": answer})

    return StreamingResponse(gen(), media_type=NDJSON, headers={"X-Accel-Buffering": "no"})


# ----------------------------------------------------------------- static SPA
# In production (e.g. the Docker image) the built frontend is served from the
# same origin, so /api works without a dev proxy. Mounted last so /api/* wins.
_FRONTEND_DIST = os.path.join(J.PROJECT_ROOT, "frontend", "dist")
if os.path.isdir(_FRONTEND_DIST):
    app.mount("/", StaticFiles(directory=_FRONTEND_DIST, html=True), name="frontend")
