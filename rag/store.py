"""Persistent vector store (Chroma) with OpenAI embeddings.

Embeddings are computed explicitly with the OpenAI SDK and passed to Chroma, so
the store never silently falls back to a different embedding function. The DB is
persisted on disk, so ingested documents survive restarts and new chat sessions.
"""
import os
import threading

import chromadb
from chromadb.config import Settings
from openai import OpenAI

from config import EMBEDDING_MODEL

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROMA_DIR = os.path.join(PROJECT_ROOT, "data", "chroma")
os.makedirs(CHROMA_DIR, exist_ok=True)

COLLECTION = "documents"
_EMBED_BATCH = 64

_lock = threading.Lock()
_client = None
_collection = None
_openai = None


def _oai() -> OpenAI:
    global _openai
    if _openai is None:
        _openai = OpenAI()
    return _openai


def collection():
    """Return the singleton persistent Chroma collection."""
    global _client, _collection
    if _collection is None:
        with _lock:
            if _collection is None:
                _client = chromadb.PersistentClient(
                    path=CHROMA_DIR,
                    settings=Settings(anonymized_telemetry=False, allow_reset=False),
                )
                _collection = _client.get_or_create_collection(
                    name=COLLECTION,
                    metadata={"hnsw:space": "cosine"},
                )
    return _collection


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a list of texts with the configured OpenAI embedding model."""
    out: list[list[float]] = []
    client = _oai()
    for i in range(0, len(texts), _EMBED_BATCH):
        batch = texts[i : i + _EMBED_BATCH]
        resp = client.embeddings.create(model=EMBEDDING_MODEL, input=batch)
        out.extend(d.embedding for d in resp.data)
    return out


def add_chunks(doc_id: str, filename: str, chunks: list[dict]) -> int:
    """Embed and upsert chunks for a document. Returns the number stored."""
    if not chunks:
        return 0
    texts = [c["text"] for c in chunks]
    embeddings = embed_texts(texts)
    ids = [f"{doc_id}:{c['chunk_index']}" for c in chunks]
    metadatas = [
        {
            "doc_id": doc_id,
            "filename": filename,
            "page": c["page"],
            "chunk_index": c["chunk_index"],
        }
        for c in chunks
    ]
    collection().upsert(ids=ids, documents=texts, embeddings=embeddings, metadatas=metadatas)
    return len(chunks)


def delete_doc(doc_id: str) -> None:
    """Remove all chunks for a document from the store."""
    collection().delete(where={"doc_id": doc_id})


def search(query: str, doc_ids: list[str], k: int) -> list[dict]:
    """Semantic search restricted to the given document ids.

    Returns hits as {text, page, doc_id, filename, score} ordered best-first.
    """
    if not doc_ids:
        return []
    q_emb = embed_texts([query])[0]
    where = {"doc_id": doc_ids[0]} if len(doc_ids) == 1 else {"doc_id": {"$in": doc_ids}}
    res = collection().query(
        query_embeddings=[q_emb],
        n_results=k,
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]
    hits = []
    for text, meta, dist in zip(docs, metas, dists):
        hits.append(
            {
                "text": text,
                "page": meta.get("page"),
                "doc_id": meta.get("doc_id"),
                "filename": meta.get("filename"),
                "score": round(1.0 - float(dist), 4),  # cosine similarity
            }
        )
    return hits
