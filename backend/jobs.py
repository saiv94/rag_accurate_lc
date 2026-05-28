"""Document library + ingestion pipeline with disk persistence and live events.

A document moves through phases: render -> extract -> chunk -> embed -> done.
Progress is streamed to the UI as NDJSON events. Ingested documents (their
extracted Markdown + vector chunks) persist on disk so the user can return later
and chat in a fresh session.

Layout (under rag_accurate/data/):
  docs/{doc_id}/source.pdf       uploaded PDF bytes
  docs/{doc_id}/doc.json         metadata + ingestion state
  docs/{doc_id}/page_{i}.png     rendered page image
  docs/{doc_id}/content.md       combined extracted Markdown
  chroma/                        persistent vector store (see rag/store.py)
"""
import json
import os
import queue
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from openai import OpenAI

import config
from extractor import extract_page, pdf_page_count, render_page_png
from rag import chunking, store

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
DOCS_DIR = os.path.join(DATA_DIR, "docs")
os.makedirs(DOCS_DIR, exist_ok=True)

# Active ingestions kept in memory for live event streaming.
ACTIVE: dict[str, "Ingestion"] = {}


# ----------------------------------------------------------------- paths / io

def _doc_dir(doc_id):
    return os.path.join(DOCS_DIR, doc_id)


def _doc_meta_path(doc_id):
    return os.path.join(_doc_dir(doc_id), "doc.json")


def _pdf_path(doc_id):
    return os.path.join(_doc_dir(doc_id), "source.pdf")


def _content_path(doc_id):
    return os.path.join(_doc_dir(doc_id), "content.md")


def page_image_path(doc_id, index):
    return os.path.join(_doc_dir(doc_id), f"page_{index}.png")


def _read_json(path):
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _now():
    return datetime.now(timezone.utc).isoformat()


# ----------------------------------------------------------------- documents

def get_doc(doc_id):
    return _read_json(_doc_meta_path(doc_id))


def list_docs():
    out = []
    if not os.path.isdir(DOCS_DIR):
        return out
    for doc_id in os.listdir(DOCS_DIR):
        meta = get_doc(doc_id)
        if meta:
            out.append(_summary(meta))
    out.sort(key=lambda d: d["created_at"], reverse=True)
    return out


def _summary(meta):
    return {
        "doc_id": meta["doc_id"],
        "filename": meta["filename"],
        "pages": meta["pages"],
        "process_pages": meta["process_pages"],
        "status": meta["status"],
        "phase": meta.get("phase"),
        "pages_done": meta.get("pages_done", 0),
        "chunk_count": meta.get("chunk_count", 0),
        "created_at": meta["created_at"],
        "error": meta.get("error"),
    }


def doc_content(doc_id):
    path = _content_path(doc_id)
    if not os.path.exists(path):
        return ""
    with open(path) as f:
        return f.read()


def delete_doc(doc_id):
    store.delete_doc(doc_id)
    d = _doc_dir(doc_id)
    if os.path.isdir(d):
        for name in os.listdir(d):
            os.remove(os.path.join(d, name))
        os.rmdir(d)
    ACTIVE.pop(doc_id, None)


def stop_doc(doc_id):
    """Request cancellation of a running ingestion. If the job's worker thread is
    live, flag it to stop at the next checkpoint; if it's an orphan (no thread,
    e.g. left 'running' after a crash) mark it stopped directly. Returns True if
    the document was running and is now stopping/stopped."""
    ing = ACTIVE.get(doc_id)
    if ing is not None:
        ing.cancelled = True
        return True
    meta = get_doc(doc_id)
    if meta and meta.get("status") == "running":
        meta["status"] = "stopped"
        meta["error"] = "Stopped by user."
        _write_json(_doc_meta_path(doc_id), meta)
        return True
    return False


def reconcile_orphans():
    """Startup reconcile: ingestion runs in a daemon thread tracked only in memory,
    so no job survives a process restart. Any document still marked 'running' on
    disk was interrupted — flag it errored so the UI never waits on a dead job."""
    if not os.path.isdir(DOCS_DIR):
        return
    for doc_id in os.listdir(DOCS_DIR):
        meta = get_doc(doc_id)
        if meta and meta.get("status") == "running":
            meta["status"] = "error"
            meta["error"] = "Ingestion was interrupted by a server restart."
            _write_json(_doc_meta_path(doc_id), meta)


def create_and_ingest(filename, pdf_bytes):
    """Persist the PDF, then kick off the ingestion pipeline in the background."""
    pages = pdf_page_count(pdf_bytes)  # raises if not a valid PDF
    doc_id = uuid.uuid4().hex
    os.makedirs(_doc_dir(doc_id), exist_ok=True)
    with open(_pdf_path(doc_id), "wb") as f:
        f.write(pdf_bytes)
    process_pages = min(pages, config.MAX_PAGES)
    meta = {
        "doc_id": doc_id,
        "filename": filename or "document.pdf",
        "pages": pages,
        "process_pages": process_pages,
        "status": "running",
        "phase": "render",
        "pages_done": 0,
        "chunk_count": 0,
        "created_at": _now(),
        "error": None,
        "page_meta": [
            {"index": i, "page_number": i + 1, "status": "pending", "has_image": False, "markdown": ""}
            for i in range(process_pages)
        ],
    }
    ing = Ingestion(meta)
    ACTIVE[doc_id] = ing
    ing.persist()
    threading.Thread(target=_run, args=(ing,), daemon=True).start()
    return _summary(meta)


# ----------------------------------------------------------------- ingestion

class Ingestion:
    def __init__(self, meta):
        self.meta = meta
        self.lock = threading.Lock()
        self.subscribers: list[queue.Queue] = []
        self.cancelled = False  # set by stop_doc() to request cancellation

    def subscribe(self):
        q = queue.Queue()
        self.subscribers.append(q)
        return q

    def unsubscribe(self, q):
        if q in self.subscribers:
            self.subscribers.remove(q)

    def broadcast(self, evt):
        for q in list(self.subscribers):
            q.put(evt)

    def persist(self):
        with self.lock:
            _write_json(_doc_meta_path(self.meta["doc_id"]), self.meta)

    def set(self, **fields):
        with self.lock:
            self.meta.update(fields)
            _write_json(_doc_meta_path(self.meta["doc_id"]), self.meta)


def _public_page(p):
    return {
        "index": p["index"],
        "page_number": p["page_number"],
        "status": p["status"],
        "has_image": p.get("has_image", False),
        "markdown": p.get("markdown", ""),
    }


def _update_page(ing, index, **fields):
    page_copy = None
    with ing.lock:
        for p in ing.meta["page_meta"]:
            if p["index"] == index:
                p.update(fields)
                page_copy = dict(p)
                break
        _write_json(_doc_meta_path(ing.meta["doc_id"]), ing.meta)
    if page_copy:
        ing.broadcast({"type": "page", "page": _public_page(page_copy)})


def _mark_stopped(ing):
    ing.set(status="stopped", error="Stopped by user.")
    ing.broadcast({"type": "done", "status": "stopped"})


def _run(ing):
    doc_id = ing.meta["doc_id"]
    try:
        with open(_pdf_path(doc_id), "rb") as f:
            pdf_bytes = f.read()
        indices = [p["index"] for p in ing.meta["page_meta"]]
        total = len(indices)

        # Phase 1 — render page images so the UI can show pages immediately.
        ing.set(phase="render")
        ing.broadcast({"type": "phase", "phase": "render", "total": total})
        for i in indices:
            if ing.cancelled:
                break
            png = render_page_png(pdf_bytes, i, config.DEFAULT_DPI)
            with open(page_image_path(doc_id, i), "wb") as f:
                f.write(png)
            _update_page(ing, i, status="queued", has_image=True)
        if ing.cancelled:
            return _mark_stopped(ing)

        # Phase 2 — extract every page with the vision model (in parallel).
        ing.set(phase="extract")
        ing.broadcast({"type": "phase", "phase": "extract", "total": total})
        client = OpenAI()
        done = 0

        def work(i):
            if ing.cancelled:  # short-circuit pages not yet started
                return i, None, None
            try:
                with open(page_image_path(doc_id, i), "rb") as f:
                    png = f.read()
                return i, "done", extract_page(client, config.MODEL, png)
            except Exception as e:  # noqa: BLE001
                return i, "error", f"**⚠️ Extraction failed:** {e}"

        for i in indices:
            _update_page(ing, i, status="extracting")
        with ThreadPoolExecutor(max_workers=config.CONCURRENCY) as pool:
            futures = [pool.submit(work, i) for i in indices]
            for fut in as_completed(futures):
                i, status, md = fut.result()
                if status is None:  # page skipped due to cancellation
                    continue
                _update_page(ing, i, status=status, markdown=md)
                done += 1
                ing.set(pages_done=done)
                ing.broadcast({"type": "progress", "phase": "extract", "done": done, "total": total})
        if ing.cancelled:
            return _mark_stopped(ing)

        # Persist combined markdown (ordered by page).
        ordered = sorted(ing.meta["page_meta"], key=lambda p: p["index"])
        combined = "\n\n---\n\n".join(
            f"## Page {p['page_number']}\n\n{p.get('markdown', '').strip()}" for p in ordered
        )
        with open(_content_path(doc_id), "w") as f:
            f.write(combined)

        # Phase 3 — chunk.
        ing.set(phase="chunk")
        ing.broadcast({"type": "phase", "phase": "chunk", "total": total})
        pages_for_chunk = [
            {"page_number": p["page_number"], "markdown": p.get("markdown", "")} for p in ordered
        ]
        chunks = chunking.chunk_pages(pages_for_chunk)
        ing.set(chunk_count=len(chunks))
        ing.broadcast({"type": "chunked", "chunk_count": len(chunks)})

        # Phase 4 — embed + store in the persistent vector DB.
        ing.set(phase="embed")
        ing.broadcast({"type": "phase", "phase": "embed", "total": len(chunks)})
        stored = store.add_chunks(doc_id, ing.meta["filename"], chunks)

        ing.set(status="ingested", phase="done", chunk_count=stored)
        ing.broadcast({"type": "done", "status": "ingested", "chunk_count": stored})
    except Exception as e:  # noqa: BLE001
        ing.set(status="error", error=str(e))
        ing.broadcast({"type": "done", "status": "error", "error": str(e)})
    finally:
        ACTIVE.pop(doc_id, None)


# ----------------------------------------------------------------- event stream

def _frame(evt):
    return json.dumps(evt) + "\n"


def event_stream(doc_id):
    """NDJSON generator: replay current state, then stream live ingestion events."""
    ing = ACTIVE.get(doc_id)
    q = ing.subscribe() if ing else None
    meta = get_doc(doc_id)
    if meta is None:
        yield _frame({"type": "done", "status": "error", "error": "document not found"})
        return

    # Replay current state so a late/reconnecting client is fully in sync.
    yield _frame({"type": "phase", "phase": meta.get("phase"), "total": meta["process_pages"]})
    for p in meta.get("page_meta", []):
        yield _frame({"type": "page", "page": _public_page(p)})
    yield _frame({"type": "progress", "phase": "extract",
                  "done": meta.get("pages_done", 0), "total": meta["process_pages"]})
    if meta.get("chunk_count"):
        yield _frame({"type": "chunked", "chunk_count": meta["chunk_count"]})

    if meta["status"] in ("ingested", "error", "stopped") or ing is None:
        if q:
            ing.unsubscribe(q)
        yield _frame({"type": "done", "status": meta["status"], "error": meta.get("error"),
                      "chunk_count": meta.get("chunk_count", 0)})
        return

    try:
        while True:
            try:
                evt = q.get(timeout=15)
            except queue.Empty:
                yield _frame({"type": "keepalive"})
                continue
            yield _frame(evt)
            if evt.get("type") == "done":
                break
    finally:
        ing.unsubscribe(q)
