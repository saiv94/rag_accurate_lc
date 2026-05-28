import { useEffect, useRef, useState } from 'react'
import { streamIngestEvents } from '../api'
import { Spinner } from './ui'

type Phase = 'render' | 'extract' | 'chunk' | 'embed' | 'done' | null

const STEPS: { key: Exclude<Phase, null>; label: string }[] = [
  { key: 'render', label: 'Rendering pages' },
  { key: 'extract', label: 'Extracting content' },
  { key: 'chunk', label: 'Chunking' },
  { key: 'embed', label: 'Embedding' },
  { key: 'done', label: 'Ready' },
]

const ORDER = ['render', 'extract', 'chunk', 'embed', 'done']

export function IngestPanel({
  docId,
  filename,
  onDone,
}: {
  docId: string
  filename: string
  onDone: () => void
}) {
  const [phase, setPhase] = useState<Phase>('render')
  const [total, setTotal] = useState(0)
  const [extractDone, setExtractDone] = useState(0)
  const [chunkCount, setChunkCount] = useState(0)
  const [status, setStatus] = useState<'running' | 'ingested' | 'error' | 'stopped'>('running')
  const [error, setError] = useState<string | null>(null)
  const [pageStatus, setPageStatus] = useState<Record<number, string>>({})
  const onDoneRef = useRef(onDone)
  onDoneRef.current = onDone

  useEffect(() => {
    const ctrl = new AbortController()
    let cancelled = false
    ;(async () => {
      try {
        for await (const evt of streamIngestEvents(docId, ctrl.signal)) {
          if (cancelled) return
          switch (evt.type) {
            case 'phase':
              if (evt.phase) setPhase(evt.phase)
              if (evt.total != null && evt.phase !== 'embed') setTotal(evt.total)
              break
            case 'page':
              setPageStatus((m) => ({ ...m, [evt.page.index]: evt.page.status }))
              break
            case 'progress':
              if (evt.phase === 'extract') setExtractDone(evt.done)
              break
            case 'chunked':
              setChunkCount(evt.chunk_count)
              break
            case 'done':
              setStatus(evt.status)
              if (evt.error) setError(evt.error)
              if (evt.chunk_count != null) setChunkCount(evt.chunk_count)
              setPhase('done')
              onDoneRef.current()
              break
          }
        }
      } catch (e) {
        if (!cancelled) {
          setStatus('error')
          setError(e instanceof Error ? e.message : String(e))
        }
      }
    })()
    return () => {
      cancelled = true
      ctrl.abort()
    }
  }, [docId])

  const currentIdx = phase ? ORDER.indexOf(phase) : 0

  return (
    <div className="rounded-2xl border border-indigo-100 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 truncate">
          {status === 'running' && <Spinner className="h-4 w-4 text-indigo-500" />}
          {status === 'ingested' && <span className="text-emerald-500">✓</span>}
          {status === 'error' && <span className="text-red-500">✕</span>}
          {status === 'stopped' && <span className="text-amber-500">■</span>}
          <span className="truncate font-medium text-slate-800" title={filename}>
            {filename}
          </span>
        </div>
        {status === 'ingested' && (
          <span className="shrink-0 text-sm font-medium text-emerald-600">
            {chunkCount} chunks ingested
          </span>
        )}
      </div>

      {/* Stepper */}
      <ol className="mt-4 flex flex-wrap items-center gap-2">
        {STEPS.map((s, i) => {
          const done = i < currentIdx || status === 'ingested'
          const active = i === currentIdx && status === 'running'
          return (
            <li key={s.key} className="flex items-center gap-2">
              <span
                className={`flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                  done
                    ? 'bg-emerald-50 text-emerald-700'
                    : active
                      ? 'bg-indigo-50 text-indigo-700'
                      : 'bg-slate-100 text-slate-400'
                }`}
              >
                {active ? (
                  <Spinner className="h-3 w-3" />
                ) : done ? (
                  <span>✓</span>
                ) : (
                  <span className="text-[10px]">●</span>
                )}
                {s.label}
                {s.key === 'extract' && (active || done) && total > 0 && (
                  <span className="tabular-nums">
                    {' '}
                    {Math.min(extractDone, total)}/{total}
                  </span>
                )}
              </span>
              {i < STEPS.length - 1 && <span className="text-slate-300">→</span>}
            </li>
          )
        })}
      </ol>

      {/* Per-page status grid while extracting */}
      {status === 'running' && (phase === 'render' || phase === 'extract') && total > 0 && (
        <div className="mt-4 flex flex-wrap gap-1.5">
          {Array.from({ length: total }).map((_, i) => {
            const st = pageStatus[i] ?? 'pending'
            const cls =
              st === 'done'
                ? 'bg-emerald-500 text-white'
                : st === 'error'
                  ? 'bg-red-500 text-white'
                  : st === 'extracting'
                    ? 'bg-indigo-500 text-white animate-pulse'
                    : st === 'queued'
                      ? 'bg-indigo-100 text-indigo-600'
                      : 'bg-slate-100 text-slate-400'
            return (
              <span
                key={i}
                className={`flex h-7 w-7 items-center justify-center rounded-md text-[11px] font-medium tabular-nums ${cls}`}
                title={`Page ${i + 1}: ${st}`}
              >
                {i + 1}
              </span>
            )
          })}
        </div>
      )}

      {chunkCount > 0 && status === 'running' && phase === 'embed' && (
        <p className="mt-3 text-sm text-slate-600">
          <Spinner className="mr-1 inline h-3.5 w-3.5 text-indigo-500" />
          Embedding {chunkCount} chunks into the vector DB…
        </p>
      )}

      {chunkCount > 0 && status === 'running' && phase === 'chunk' && (
        <p className="mt-3 text-sm text-slate-600">Created {chunkCount} chunks…</p>
      )}

      {status === 'error' && (
        <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">
          {error || 'Ingestion failed.'}
        </p>
      )}

      {status === 'stopped' && (
        <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-700">
          {error || 'Ingestion stopped.'}
        </p>
      )}
    </div>
  )
}
