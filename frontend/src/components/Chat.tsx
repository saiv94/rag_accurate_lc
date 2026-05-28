import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { createSession, streamChat, type DocSummary, type Source } from '../api'
import { Badge, Spinner } from './ui'

type Msg = {
  role: 'user' | 'assistant'
  content: string
  sources?: Source[]
  searching?: string | null
  streaming?: boolean
}

export function Chat({ docIds, onBack }: { docIds: string[]; onBack: () => void }) {
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [sessionDocs, setSessionDocs] = useState<DocSummary[]>([])
  const [starting, setStarting] = useState(true)
  const [startErr, setStartErr] = useState<string | null>(null)
  const [messages, setMessages] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)

  async function start() {
    setStarting(true)
    setStartErr(null)
    setMessages([])
    try {
      const r = await createSession(docIds)
      setSessionId(r.session_id)
      setSessionDocs(r.documents)
    } catch (e) {
      setStartErr(e instanceof Error ? e.message : String(e))
    } finally {
      setStarting(false)
    }
  }

  useEffect(() => {
    start()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [docIds.join(',')])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages])

  async function send() {
    const text = input.trim()
    if (!text || !sessionId || busy) return
    setInput('')
    setBusy(true)
    setMessages((m) => [
      ...m,
      { role: 'user', content: text },
      { role: 'assistant', content: '', streaming: true, searching: null, sources: [] },
    ])

    const patchLast = (patch: Partial<Msg> | ((prev: Msg) => Partial<Msg>)) =>
      setMessages((m) => {
        const next = [...m]
        const i = next.length - 1
        const p = typeof patch === 'function' ? patch(next[i]) : patch
        next[i] = { ...next[i], ...p }
        return next
      })

    try {
      for await (const evt of streamChat(sessionId, text)) {
        switch (evt.type) {
          case 'tool':
            patchLast({ searching: evt.query || 'documents' })
            break
          case 'token':
            patchLast((prev) => ({ content: prev.content + evt.text, searching: null }))
            break
          case 'sources':
            patchLast({ sources: evt.sources })
            break
          case 'error':
            patchLast((prev) => ({
              content: prev.content + `\n\n_⚠️ ${evt.error}_`,
              searching: null,
            }))
            break
          case 'done':
            patchLast({ streaming: false, searching: null })
            break
        }
      }
    } catch (e) {
      patchLast({
        content: `⚠️ ${e instanceof Error ? e.message : String(e)}`,
        streaming: false,
        searching: null,
      })
    } finally {
      patchLast({ streaming: false })
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto flex h-[calc(100vh-3.5rem)] max-w-3xl flex-col px-4">
      {/* Session header */}
      <div className="flex items-center gap-3 py-3">
        <button
          onClick={onBack}
          className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-50"
        >
          ← Library
        </button>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            {sessionDocs.map((d) => (
              <Badge key={d.doc_id} tone="indigo" title={d.filename}>
                {d.filename}
              </Badge>
            ))}
          </div>
        </div>
        <button
          onClick={start}
          disabled={starting || busy}
          className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-50 disabled:opacity-50"
        >
          New session
        </button>
      </div>

      {/* Messages */}
      <div ref={scrollRef} className="flex-1 space-y-4 overflow-y-auto rounded-2xl py-2">
        {starting && (
          <p className="flex items-center justify-center gap-2 py-10 text-sm text-slate-500">
            <Spinner className="h-4 w-4" /> Starting chat session…
          </p>
        )}
        {startErr && (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{startErr}</p>
        )}
        {!starting && !startErr && messages.length === 0 && (
          <div className="py-10 text-center text-sm text-slate-500">
            <p className="text-base font-medium text-slate-700">Ask anything about your documents</p>
            <p className="mt-1">
              The agent searches the ingested content and answers with page citations.
            </p>
          </div>
        )}

        {messages.map((m, i) => (
          <div key={i} className={m.role === 'user' ? 'flex justify-end' : 'flex justify-start'}>
            <div
              className={
                m.role === 'user'
                  ? 'max-w-[85%] rounded-2xl rounded-br-sm bg-indigo-600 px-4 py-2.5 text-sm text-white'
                  : 'max-w-[90%] rounded-2xl rounded-bl-sm bg-white px-4 py-3 text-sm text-slate-800 shadow-sm ring-1 ring-slate-100'
              }
            >
              {m.role === 'assistant' ? (
                <>
                  {m.searching && (
                    <p className="mb-2 flex items-center gap-2 text-xs font-medium text-indigo-600">
                      <Spinner className="h-3.5 w-3.5" /> Searching documents
                      {m.searching !== 'documents' ? `: "${m.searching}"` : '…'}
                    </p>
                  )}
                  {m.content ? (
                    <div className="md leading-relaxed">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
                    </div>
                  ) : m.streaming && !m.searching ? (
                    <p className="flex items-center gap-2 text-slate-400">
                      <Spinner className="h-3.5 w-3.5" /> Thinking…
                    </p>
                  ) : null}
                  {m.sources && m.sources.length > 0 && (
                    <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-2">
                      <span className="text-xs text-slate-400">Sources:</span>
                      {m.sources.map((s, j) => (
                        <span
                          key={j}
                          className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600"
                          title={`${s.filename} · similarity ${s.score}`}
                        >
                          p. {s.page}
                        </span>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <span className="whitespace-pre-wrap">{m.content}</span>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Composer */}
      <div className="py-3">
        <div className="flex items-end gap-2 rounded-2xl border border-slate-200 bg-white p-2 shadow-sm">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                send()
              }
            }}
            rows={1}
            placeholder={sessionId ? 'Ask a question…' : 'Starting session…'}
            disabled={!sessionId || busy}
            className="max-h-40 min-h-[2.5rem] flex-1 resize-none bg-transparent px-2 py-1.5 text-sm outline-none disabled:opacity-60"
          />
          <button
            onClick={send}
            disabled={!sessionId || busy || !input.trim()}
            className="flex h-9 items-center gap-2 rounded-xl bg-indigo-600 px-4 text-sm font-medium text-white transition hover:bg-indigo-700 disabled:opacity-40"
          >
            {busy ? <Spinner className="h-4 w-4" /> : 'Send'}
          </button>
        </div>
      </div>
    </div>
  )
}
