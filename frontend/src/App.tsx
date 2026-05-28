import { useCallback, useEffect, useRef, useState } from 'react'
import { getConfig, listDocuments, type AppConfig, type DocSummary } from './api'
import { Chat } from './components/Chat'
import { JobsPanel } from './components/JobsPanel'
import { Library } from './components/Library'

export default function App() {
  const [config, setConfig] = useState<AppConfig | null>(null)
  const [docs, setDocs] = useState<DocSummary[]>([])
  const [view, setView] = useState<'library' | 'chat' | 'jobs'>('library')
  const [chatDocIds, setChatDocIds] = useState<string[]>([])
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const refresh = useCallback(async () => {
    try {
      setDocs(await listDocuments())
    } catch {
      /* ignore transient errors */
    }
  }, [])

  useEffect(() => {
    getConfig().then(setConfig).catch(() => {})
    refresh()
  }, [refresh])

  // Poll while anything is still ingesting so the library stays in sync.
  useEffect(() => {
    const anyRunning = docs.some((d) => d.status === 'running')
    if (anyRunning && !pollRef.current) {
      pollRef.current = setInterval(refresh, 4000)
    } else if (!anyRunning && pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
    return () => {
      if (pollRef.current) {
        clearInterval(pollRef.current)
        pollRef.current = null
      }
    }
  }, [docs, refresh])

  function startChat(ids: string[]) {
    setChatDocIds(ids)
    setView('chat')
  }

  return (
    <div className="min-h-full">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/80 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4">
          <button
            onClick={() => setView('library')}
            className="flex items-center gap-2 font-semibold text-slate-800"
          >
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-600 text-sm text-white">
              R
            </span>
            Accurate RAG
          </button>
          <nav className="flex items-center gap-1 text-sm">
            <button
              onClick={() => setView('library')}
              className={`rounded-lg px-3 py-1.5 ${
                view === 'library'
                  ? 'bg-slate-100 font-medium text-slate-800'
                  : 'text-slate-500 hover:bg-slate-50'
              }`}
            >
              Library
            </button>
            <button
              onClick={() => setView('jobs')}
              className={`rounded-lg px-3 py-1.5 ${
                view === 'jobs'
                  ? 'bg-slate-100 font-medium text-slate-800'
                  : 'text-slate-500 hover:bg-slate-50'
              }`}
            >
              Jobs
            </button>
          </nav>
        </div>
      </header>

      <main className="pb-24">
        {view === 'chat' ? (
          <Chat docIds={chatDocIds} onBack={() => { setView('library'); refresh() }} />
        ) : view === 'jobs' ? (
          <JobsPanel docs={docs} onRefresh={refresh} />
        ) : (
          <Library docs={docs} onRefresh={refresh} onStartChat={startChat} maxPages={config?.max_pages ?? null} />
        )}
      </main>
    </div>
  )
}
