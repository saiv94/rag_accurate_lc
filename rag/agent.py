"""ReAct chat agent (LangGraph) that answers over ingested documents.

A fresh agent is built per chat turn with a retrieval tool bound to the session's
selected documents. The agent reasons, calls the tool to fetch relevant chunks
from the persistent Chroma store, and answers with page citations.
"""
from typing import AsyncIterator

from langchain_core.messages import AIMessage, AIMessageChunk, SystemMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from config import CHAT_MODEL, CHAT_REASONING_EFFORT, RETRIEVAL_K
from rag import store

SYSTEM_PROMPT = """You are a precise research assistant that answers questions strictly from the user's uploaded documents.

RULES:
- ALWAYS call the `search_documents` tool to gather evidence before answering — even if you think you know the answer. Search again with reworded queries if the first results are thin.
- Answer ONLY from the retrieved chunks. Do not use outside knowledge or guess.
- If the documents do not contain the answer, say so plainly: "I couldn't find that in the document(s)."
- Cite the page(s) you used inline, like (p. 3). Quote exact figures, names, and table/chart values when relevant.
- Be clear and well-structured (use bullets/tables when it aids the answer). Do not pad."""


def _build_model() -> ChatOpenAI:
    # GPT-5.x reasoning models require the Responses API when combining
    # function tools with reasoning_effort (chat/completions rejects it).
    kwargs = {"model": CHAT_MODEL, "use_responses_api": True}
    if CHAT_REASONING_EFFORT:
        kwargs["reasoning_effort"] = CHAT_REASONING_EFFORT
    return ChatOpenAI(**kwargs)


def _content_text(content) -> str:
    """Extract plain text from a message content that may be a string or a list
    of content blocks (the Responses API returns structured blocks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") in ("text", "output_text"):
                parts.append(block.get("text", ""))
        return "".join(parts)
    return ""


def _make_tool(doc_ids: list[str], sink: list[dict]):
    @tool
    def search_documents(query: str) -> str:
        """Search the user's uploaded document(s) for passages relevant to `query`.
        Returns the most relevant chunks with their page numbers."""
        hits = store.search(query, doc_ids, RETRIEVAL_K)
        if not hits:
            return "No relevant passages found."
        for h in hits:
            sink.append(h)
        blocks = []
        for i, h in enumerate(hits, 1):
            blocks.append(
                f"[{i}] (p. {h['page']} — {h['filename']})\n{h['text']}"
            )
        return "\n\n---\n\n".join(blocks)

    return search_documents


async def stream_chat(
    history: list[dict],
    doc_ids: list[str],
) -> AsyncIterator[dict]:
    """Run one chat turn and stream events.

    `history` is a list of {"role": "user"|"assistant", "content": str}.
    Yields dicts: {"type": "tool", ...}, {"type": "token", "text": ...},
    {"type": "sources", "sources": [...]}, {"type": "done"}.
    """
    sink: list[dict] = []
    search_tool = _make_tool(doc_ids, sink)
    agent = create_react_agent(_build_model(), [search_tool])

    messages = [SystemMessage(content=SYSTEM_PROMPT)]
    for m in history:
        messages.append({"role": m["role"], "content": m["content"]})

    streamed_any = False
    final_text = ""

    async for mode, chunk in agent.astream(
        {"messages": messages},
        stream_mode=["updates", "messages"],
    ):
        if mode == "messages":
            msg = chunk[0] if isinstance(chunk, tuple) else chunk
            if isinstance(msg, AIMessageChunk):
                text = _content_text(msg.content)
                if text:
                    streamed_any = True
                    final_text += text
                    yield {"type": "token", "text": text}
        elif mode == "updates":
            if not isinstance(chunk, dict):
                continue
            for update in chunk.values():
                if not isinstance(update, dict):
                    continue
                for m in update.get("messages", []) or []:
                    if isinstance(m, AIMessage):
                        for tc in (m.tool_calls or []):
                            yield {
                                "type": "tool",
                                "name": tc.get("name", "search_documents"),
                                "query": (tc.get("args") or {}).get("query", ""),
                            }
                        if not m.tool_calls:
                            txt = _content_text(m.content)
                            if txt:
                                final_text = txt  # full final answer (fallback)

    if not streamed_any and final_text:
        yield {"type": "token", "text": final_text}

    # Deduplicate sources by (doc_id, page, chunk text head), best score first.
    seen = set()
    sources = []
    for h in sorted(sink, key=lambda x: x.get("score", 0), reverse=True):
        key = (h["doc_id"], h["page"], h["text"][:60])
        if key in seen:
            continue
        seen.add(key)
        sources.append({"page": h["page"], "filename": h["filename"], "score": h["score"]})
    yield {"type": "sources", "sources": sources}
    yield {"type": "done"}
