"""PDF rendering + vision extraction.

Same method and limits as the sibling `doc_extraction_visual` tool: render each
page with PyMuPDF, then send the image to an OpenAI vision model for lossless
Markdown extraction.
"""
import base64
import io

import fitz  # PyMuPDF
from openai import BadRequestError, OpenAI
from PIL import Image

from config import (
    EXTRACTION_PROMPT,
    MAX_OUTPUT_TOKENS,
    MAX_SIDE_PX,
    REASONING_EFFORT,
    TEMPERATURE,
)

OPTIONAL_PARAMS = ("reasoning_effort", "temperature")


def pdf_page_count(pdf_bytes: bytes) -> int:
    """Return the number of pages in the PDF (without rendering)."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        return doc.page_count
    finally:
        doc.close()


def render_page_png(pdf_bytes: bytes, page_index: int, dpi: int) -> bytes:
    """Render a single 0-indexed page to PNG bytes, capped at MAX_SIDE_PX."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        pix = doc.load_page(page_index).get_pixmap(dpi=dpi)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        if max(img.size) > MAX_SIDE_PX:
            scale = MAX_SIDE_PX / max(img.size)
            img = img.resize(
                (int(img.width * scale), int(img.height * scale)),
                Image.LANCZOS,
            )
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    finally:
        doc.close()


def extract_page(client: OpenAI, model: str, png_bytes: bytes) -> str:
    """Send one page image to the vision model and return extracted Markdown.

    Uses `max_completion_tokens` and adds optional `temperature`/`reasoning_effort`,
    auto-dropping any param the model rejects.
    """
    b64 = base64.b64encode(png_bytes).decode("ascii")
    params = {
        "model": model,
        "max_completion_tokens": MAX_OUTPUT_TOKENS,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": EXTRACTION_PROMPT},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{b64}",
                            "detail": "high",
                        },
                    },
                ],
            }
        ],
    }
    if TEMPERATURE is not None:
        params["temperature"] = TEMPERATURE
    if REASONING_EFFORT is not None:
        params["reasoning_effort"] = REASONING_EFFORT

    for _ in range(len(OPTIONAL_PARAMS) + 1):
        try:
            resp = client.chat.completions.create(**params)
            return resp.choices[0].message.content or ""
        except BadRequestError as e:
            msg = str(e).lower()
            dropped = [p for p in OPTIONAL_PARAMS if p in params and p in msg]
            if not dropped:
                raise
            for p in dropped:
                params.pop(p)
    return ""
