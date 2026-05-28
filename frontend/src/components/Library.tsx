import { useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  deleteDocument,
  getDocument,
  uploadDocument,
  type DocDetail,
  type DocSummary,
} from '../api'
import { IngestPanel } from './IngestPanel'
import { Badge, Dot, Spinner } from './ui'

function fmtDate(iso: string) {
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return iso
  }
}

export function Library({
  docs,
  onRefresh,
  onStartChat,
  maxPages,
}: {
  docs: DocSummary[]
  onRefresh: () => void
  onStartChat: (docIds: string[]) => void
  maxPages?: number | null
}) {
  const [uploading, setUploading] = useState(false)
  const [uploadErr, setUploadErr] = useState<string | null>(null)
  const [dragOver, setDragOver] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [viewing, setViewing] = useState<DocDetail | null>(null)
  const [loadingDoc, setLoadingDoc] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)

  const running = docs.filter((d) => d.status === 'running')
  const ready = docs.filter((d) => d.status === 'ingested')
  const errored = docs.filter((d) => d.status === 'error')

  async function handleFiles(files: FileList | null) {
    if (!files || files.length === 0) return
    setUploadErr(null)
    setUploading(true)
    try {
      for (const f of Array.from(files)) {
        if (!f.name.toLowerCase().endsWith('.pdf')) {
          throw new Error(`${f.name} is not a PDF`)
        }
        await uploadDocument(f)
      }
      onRefresh()
    } catch (e) {
      setUploadErr(e instanceof Error ? e.message : String(e))
    } finally {
      setUploading(false)
      if (fileInput.current) fileInput.current.value = ''
    }
  }

  function toggle(id: string) {
    setSelected((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  }

  async function openDoc(id: string) {
    setLoadingDoc(true)
    try {
      setViewing(await getDocument(id))
    } finally {
      setLoadingDoc(false)
    }
  }

  async function removeDoc(id: string) {
    if (!confirm('Delete this document and its ingested data?')) return
    await deleteDocument(id)
    setSelected((s) => {
      const n = new Set(s)
      n.delete(id)
      return n
    })
    onRefresh()
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      {/* Uploader */}
      <div
        onDragOver={(e) => {
          e.preventDefault()
          setDragOver(true)
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragOver(false)
          handleFiles(e.dataTransfer.files)
        }}
        className={`rounded-2xl border-2 border-dashed p-10 text-center transition ${
          dragOver ? 'border-indigo-400 bg-indigo-50/60' : 'border-slate-300 bg-white'
        }`}
      >
        <input
          ref={fileInput}
          type="file"
          accept="application/pdf"
          multiple
          className="hidden"
          onChange={(e) => handleFiles(e.target.files)}
        />
        <div className="flex flex-col items-center gap-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-indigo-100 text-2xl text-indigo-600">
            ⬆
          </div>
          <div>
            <p className="font-medium text-slate-800">Drop a PDF here, or</p>
            <button
              type="button"
              disabled={uploading}
              onClick={() => fileInput.current?.click()}
              className="mt-2 inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-indigo-700 disabled:opacity-60"
            >
              {uploading && <Spinner className="h-4 w-4" />}
              {uploading ? 'Uploading…' : 'Choose PDF'}
            </button>
          </div>
          <p className="text-xs text-slate-500">
            Note: only the first {maxPages ?? 10} pages of each document are processed —
            extracted page-by-page with a vision model, then chunked and embedded.
          </p>
        </div>
        {uploadErr && (
          <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{uploadErr}</p>
        )}
      </div>

      {/* In-progress ingestions */}
      {running.length > 0 && (
        <section className="mt-8 space-y-4">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
            Ingesting
          </h2>
          {running.map((d) => (
            <IngestPanel key={d.doc_id} docId={d.doc_id} filename={d.filename} onDone={onRefresh} />
          ))}
        </section>
      )}

      {/* Ready library */}
      <section className="mt-8">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
            Your documents
          </h2>
          <span className="text-xs text-slate-400">{ready.length} ingested</span>
        </div>

        {ready.length === 0 && running.length === 0 ? (
          <p className="rounded-xl border border-slate-200 bg-white p-6 text-center text-sm text-slate-500">
            No documents yet. Upload a PDF to get started.
          </p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {ready.map((d) => {
              const isSel = selected.has(d.doc_id)
              return (
                <div
                  key={d.doc_id}
                  className={`group rounded-2xl border bg-white p-4 shadow-sm transition ${
                    isSel ? 'border-indigo-400 ring-2 ring-indigo-100' : 'border-slate-200'
                  }`}
                >
                  <div className="flex items-start gap-3">
                    <label className="mt-0.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={isSel}
                        onChange={() => toggle(d.doc_id)}
                        className="h-4 w-4 accent-indigo-600"
                      />
                    </label>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium text-slate-800" title={d.filename}>
                        {d.filename}
                      </p>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                        <Badge tone="green">
                          <Dot tone="green" /> ingested
                        </Badge>
                        <Badge>
                          {d.process_pages}
                          {d.pages > d.process_pages ? `/${d.pages}` : ''} pages
                        </Badge>
                        <Badge tone="indigo">{d.chunk_count} chunks</Badge>
                      </div>
                      <p className="mt-2 text-xs text-slate-400">{fmtDate(d.created_at)}</p>
                    </div>
                  </div>
                  <div className="mt-3 flex items-center gap-2">
                    <button
                      onClick={() => onStartChat([d.doc_id])}
                      className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-indigo-700"
                    >
                      Chat
                    </button>
                    <button
                      onClick={() => openDoc(d.doc_id)}
                      className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 transition hover:bg-slate-50"
                    >
                      View extracted
                    </button>
                    <button
                      onClick={() => removeDoc(d.doc_id)}
                      className="ml-auto rounded-lg px-2 py-1.5 text-xs font-medium text-slate-400 transition hover:bg-red-50 hover:text-red-600"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      {/* Errored */}
      {errored.length > 0 && (
        <section className="mt-8">
          <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">
            Failed
          </h2>
          <div className="space-y-2">
            {errored.map((d) => (
              <div
                key={d.doc_id}
                className="flex items-center justify-between rounded-xl border border-red-100 bg-red-50/50 p-3"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-slate-700">{d.filename}</p>
                  <p className="truncate text-xs text-red-600">{d.error}</p>
                </div>
                <button
                  onClick={() => removeDoc(d.doc_id)}
                  className="rounded-lg px-2 py-1 text-xs text-slate-500 hover:text-red-600"
                >
                  Remove
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Sticky chat bar */}
      {selected.size > 0 && (
        <div className="fixed inset-x-0 bottom-0 z-20 border-t border-slate-200 bg-white/90 backdrop-blur">
          <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
            <span className="text-sm text-slate-600">
              {selected.size} document{selected.size > 1 ? 's' : ''} selected
            </span>
            <div className="flex gap-2">
              <button
                onClick={() => setSelected(new Set())}
                className="rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-600 hover:bg-slate-50"
              >
                Clear
              </button>
              <button
                onClick={() => onStartChat(Array.from(selected))}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
              >
                Chat over selection →
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Extracted content drawer */}
      {(viewing || loadingDoc) && (
        <div
          className="fixed inset-0 z-30 flex justify-end bg-slate-900/30"
          onClick={() => {
            setViewing(null)
            setLoadingDoc(false)
          }}
        >
          <div
            className="h-full w-full max-w-2xl overflow-y-auto bg-white shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="sticky top-0 flex items-center justify-between border-b border-slate-200 bg-white px-5 py-3">
              <h3 className="truncate font-medium text-slate-800">
                {viewing ? viewing.filename : 'Loading…'}
              </h3>
              <button
                onClick={() => {
                  setViewing(null)
                  setLoadingDoc(false)
                }}
                className="rounded-lg px-2 py-1 text-slate-400 hover:bg-slate-100"
              >
                ✕
              </button>
            </div>
            <div className="px-5 py-4">
              {loadingDoc && (
                <p className="flex items-center gap-2 text-sm text-slate-500">
                  <Spinner className="h-4 w-4" /> Loading extracted content…
                </p>
              )}
              {viewing && (
                <div className="md text-sm leading-relaxed text-slate-700">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{viewing.content}</ReactMarkdown>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
