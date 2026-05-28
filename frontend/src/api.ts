export type DocStatus = 'uploaded' | 'running' | 'ingested' | 'error' | 'stopped'

export type DocSummary = {
  doc_id: string
  filename: string
  pages: number
  process_pages: number
  status: DocStatus
  phase: string | null
  pages_done: number
  chunk_count: number
  created_at: string
  error: string | null
}

export type PageDetail = {
  index: number
  page_number: number
  status: 'pending' | 'queued' | 'extracting' | 'done' | 'error'
  has_image: boolean
  markdown: string
}

export type DocDetail = DocSummary & {
  pages_detail: PageDetail[]
  content: string
}

export type AppConfig = {
  extraction_model: string
  embedding_model: string
  chat_model: string
  max_pages: number
  concurrency: number
}

export type Source = { page: number; filename: string; score: number }

async function asJson<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let detail = r.statusText
    try {
      detail = (await r.json()).detail ?? detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return (await r.json()) as T
}

export const getConfig = () => fetch('/api/config').then((r) => asJson<AppConfig>(r))
export const listDocuments = () => fetch('/api/documents').then((r) => asJson<DocSummary[]>(r))
export const getDocument = (id: string) =>
  fetch(`/api/documents/${id}`).then((r) => asJson<DocDetail>(r))

export async function uploadDocument(file: File): Promise<DocSummary> {
  const fd = new FormData()
  fd.append('file', file)
  return asJson<DocSummary>(await fetch('/api/documents', { method: 'POST', body: fd }))
}

export async function deleteDocument(id: string): Promise<void> {
  const r = await fetch(`/api/documents/${id}`, { method: 'DELETE' })
  if (!r.ok) throw new Error('Delete failed')
}

export async function stopDocument(id: string): Promise<void> {
  const r = await fetch(`/api/documents/${id}/stop`, { method: 'POST' })
  if (!r.ok) throw new Error('Stop failed')
}

export async function createSession(
  docIds: string[],
): Promise<{ session_id: string; documents: DocSummary[] }> {
  return asJson(
    await fetch('/api/sessions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ doc_ids: docIds }),
    }),
  )
}

/** Read a streaming NDJSON response body and yield parsed objects. */
async function* readNDJSON(res: Response): AsyncGenerator<any> {
  if (!res.ok || !res.body) {
    let detail = res.statusText
    try {
      detail = (await res.json()).detail ?? detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buf = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })
    let nl: number
    while ((nl = buf.indexOf('\n')) >= 0) {
      const line = buf.slice(0, nl).trim()
      buf = buf.slice(nl + 1)
      if (line) yield JSON.parse(line)
    }
  }
  const tail = buf.trim()
  if (tail) yield JSON.parse(tail)
}

/** Stream live ingestion events for a document. */
export async function* streamIngestEvents(
  docId: string,
  signal?: AbortSignal,
): AsyncGenerator<any> {
  const res = await fetch(`/api/documents/${docId}/events`, { signal })
  yield* readNDJSON(res)
}

/** Send a chat message and stream the agent's events. */
export async function* streamChat(
  sessionId: string,
  message: string,
  signal?: AbortSignal,
): AsyncGenerator<any> {
  const res = await fetch(`/api/sessions/${sessionId}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
    signal,
  })
  yield* readNDJSON(res)
}
