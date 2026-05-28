"""Tunable settings for the accurate RAG app.

Extraction settings mirror the sibling `doc_extraction_visual` tool (same method,
same limits). RAG settings (chunking / embeddings / chat agent) are added on top.
"""

# ----------------------------------------------------------------- extraction
# Page processing (same limits as doc_extraction_visual).
MAX_PAGES = 10      # hard cap on pages processed per document
CONCURRENCY = 6     # pages extracted in parallel (vision API calls)

# Rendering
DEFAULT_DPI = 170   # default page render DPI
MAX_SIDE_PX = 2048  # cap longest image side to control cost / API limits

# Vision model used for extraction.
MODEL = "gpt-5.4"

# Generation parameters for extraction.
TEMPERATURE = None          # GPT-5.x reasoning models only allow the default
MAX_OUTPUT_TOKENS = 16000   # generous budget so dense pages never truncate
REASONING_EFFORT = "medium" # balanced: solid chart/table reading, ~2-3x faster than "high"

# ----------------------------------------------------------------- rag
# OpenAI embedding model for ingestion + query.
EMBEDDING_MODEL = "text-embedding-3-large"

# OpenAI chat model that powers the ReAct chat agent.
CHAT_MODEL = "gpt-5.4"
# Reasoning effort for the chat agent (None = don't send). "medium" keeps the
# agent snappy while still reasoning over retrieved context.
CHAT_REASONING_EFFORT = "medium"

# Chunking (token-based, markdown-aware). Pages are split individually so every
# chunk keeps its page provenance.
CHUNK_TOKENS = 700        # target chunk size in tokens
CHUNK_OVERLAP_TOKENS = 120  # overlap between adjacent chunks

# Retrieval
RETRIEVAL_K = 6           # chunks returned per search tool call

# Vision extraction prompt — exhaustive and TEXT-FIRST: every element captured as
# plain prose + bullet sentences (no Markdown tables/grids), since flattened,
# self-contained text embeds and retrieves far better in the vector store than
# pipe tables do. Nothing is summarized away.
EXTRACTION_PROMPT = """You are a meticulous OCR and document-understanding engine. You receive an image of a SINGLE PDF page. Extract EVERYTHING on the page as clean, plain prose and bullet lists, in natural reading order, losing NOTHING. This output is embedded into a vector search index for RAG, so it must be TEXT that retrieves well — write full, self-contained sentences, NOT grids or tables.

GOLDEN RULE — capture every detail, never skip, never summarize:
- Transcribe ALL text verbatim: titles, headings, subheadings, body, captions, labels, footnotes, endnotes, headers/footers, page numbers, sidebars, callouts, pull-quotes, stamps, watermarks, signatures, form fields, checkboxes (state them as "checked"/"unchecked"), and any handwriting.
- Do NOT paraphrase, translate, abbreviate, or omit anything — including fine print, disclaimers, legalese, and boilerplate.
- For multi-column layouts, read each column top-to-bottom, left column first.
- If text is partially unreadable, give your best reading and mark uncertain parts as "[unclear: ...]". Never silently drop content.
- You MAY use Markdown headings (#, ##) and bullet lists to organize the page. Do NOT output Markdown tables, pipe `|` grids, or any columnar/tabular layout — they fragment and embed poorly. Express every tabular fact as sentences instead.

TABLES — flatten into searchable sentences (NO table syntax):
- First state the table's title/caption (if any) and what it lists, in a sentence.
- Then write ONE self-contained bullet sentence per data row that names the row and EVERY column it intersects, pairing each value with its column header and unit. Example: "- For <row label>: <column 1 header> is <value> <unit>; <column 2 header> is <value> <unit>; <column 3 header> is <value> <unit>."
- Repeat the row label and units in every sentence so each one stands alone out of context. For merged/spanning cells, repeat the value across each affected row. State any totals or subtotals as their own explicit sentence.

GRAPHS & CHARTS — describe in words, then list every data point as a sentence:
- Begin with a sentence giving the chart's title and type (bar / grouped bar / stacked bar / line / pie / scatter / area / combo / etc.).
- State the axes in words: the X axis label with its unit and range/ticks, the Y axis label with its unit and range/ticks, and each legend series with its color/marker.
- Then, for EVERY data point, write a full bullet sentence pairing the series, the x value, and the y value with units. Example: "- In <chart title>, for series <series name>, at <x label> = <x value>, <y label> = <y value> <unit>." Read concrete values off axes, gridlines, data labels, and the legend; if an exact value is not printed, give your best estimate and mark it approximate with "~".
- End with one sentence stating the key trend or comparison the chart conveys.

IMAGES, LOGOS, DIAGRAMS & MAPS — describe AND transcribe their text, in prose:
- For every photo, illustration, icon, logo, seal, diagram, flowchart, screenshot, or map, write: its type, a detailed description of what it depicts, and a verbatim transcription of ALL text inside it (company names in logos, labels on diagrams, words on signs, axis/legend text).
- For diagrams/flowcharts, state every node label and describe every connection in a sentence, e.g. "<node A> leads to <node B>, labeled '<edge label>'." For maps, list every place name, legend entry, and annotation as sentences.

KEY-VALUE / FORMS: write each field as a bullet "- <field label>: <value>". Capture every field, even blank ones (value = "[blank]").

MATH: write equations in LaTeX — $...$ inline, $$...$$ for display — AND describe each non-trivial equation in words so its meaning is searchable as text.

OUTPUT:
- Output ONLY the page content as prose, headings, and bullet lists. No Markdown tables. No preamble, no commentary about what you did.
- If the page is genuinely blank, output exactly: [BLANK PAGE]"""
