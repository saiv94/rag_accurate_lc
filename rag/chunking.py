"""Markdown-aware, token-based chunking.

Each page's extracted Markdown is split independently so every chunk keeps its
page number for citations. Splitting is recursive and prefers heading/paragraph
boundaries, falling back to lines/words for very dense blocks.
"""
from langchain_text_splitters import RecursiveCharacterTextSplitter

from config import CHUNK_OVERLAP_TOKENS, CHUNK_TOKENS

# Prefer to break on markdown structure first, then paragraphs, lines, words.
_SEPARATORS = ["\n## ", "\n### ", "\n#### ", "\n\n", "\n", ". ", " ", ""]

_splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
    encoding_name="cl100k_base",
    chunk_size=CHUNK_TOKENS,
    chunk_overlap=CHUNK_OVERLAP_TOKENS,
    separators=_SEPARATORS,
)


def chunk_pages(pages: list[dict]) -> list[dict]:
    """Turn extracted pages into embeddable chunks.

    `pages` is a list of {"page_number": int, "markdown": str}.
    Returns a list of {"text", "page", "chunk_index"} dicts in reading order.
    """
    chunks: list[dict] = []
    for page in pages:
        md = (page.get("markdown") or "").strip()
        if not md or md == "[BLANK PAGE]":
            continue
        page_no = page["page_number"]
        for piece in _splitter.split_text(md):
            piece = piece.strip()
            if not piece:
                continue
            chunks.append(
                {
                    "text": piece,
                    "page": page_no,
                    "chunk_index": len(chunks),
                }
            )
    return chunks
