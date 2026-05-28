import { useState } from 'react'
import { deleteDocument, stopDocument, type DocStatus, type DocSummary } from '../api'
import { Badge, Spinner } from './ui'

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

const STATUS_TONE: Record<DocStatus, string> = {
  uploaded: 'slate',
  running: 'indigo',
  ingested: 'green',
  error: 'red',
  stopped: 'amber',
}

export function JobsPanel({ docs, onRefresh }: { docs: DocSummary[]; onRefresh: () => void }) {
  const [busyId, setBusyId] = useState<string | null>(null)

  async function stop(id: string) {
    setBusyId(id)
    try {
      await stopDocument(id)
      onRefresh()
    } finally {
      setBusyId(null)
    }
  }

  async function remove(id: string) {
    if (!confirm('Delete this job and any ingested data?')) return
    setBusyId(id)
    try {
      await deleteDocument(id)
      onRefresh()
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">All jobs</h2>
        <button
          onClick={onRefresh}
          className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
        >
          Refresh
        </button>
      </div>

      {docs.length === 0 ? (
        <p className="rounded-xl border border-slate-200 bg-white p-6 text-center text-sm text-slate-500">
          No jobs yet. Upload a PDF from the Library to start one.
        </p>
      ) : (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
          {docs.map((d, i) => {
            const isRunning = d.status === 'running'
            const busy = busyId === d.doc_id
            return (
              <div
                key={d.doc_id}
                className={`flex items-center gap-3 px-4 py-3 ${i > 0 ? 'border-t border-slate-100' : ''}`}
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-slate-800" title={d.filename}>
                    {d.filename}
                  </p>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5">
                    <Badge tone={STATUS_TONE[d.status]}>{d.status}</Badge>
                    {isRunning && (
                      <Badge tone="slate">
                        {d.phase ?? 'render'} · {d.pages_done}/{d.process_pages} pages
                      </Badge>
                    )}
                    {d.status === 'ingested' && <Badge tone="indigo">{d.chunk_count} chunks</Badge>}
                    {d.error && (
                      <span className="truncate text-xs text-red-600" title={d.error}>
                        {d.error}
                      </span>
                    )}
                    <span className="text-xs text-slate-400">{fmtDate(d.created_at)}</span>
                  </div>
                </div>

                {isRunning && (
                  <button
                    onClick={() => stop(d.doc_id)}
                    disabled={busy}
                    className="flex items-center gap-1.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-700 hover:bg-amber-100 disabled:opacity-50"
                  >
                    {busy ? <Spinner className="h-3.5 w-3.5" /> : '■'} Stop
                  </button>
                )}
                <button
                  onClick={() => remove(d.doc_id)}
                  disabled={busy}
                  className="rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-400 hover:bg-red-50 hover:text-red-600 disabled:opacity-50"
                >
                  Delete
                </button>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
