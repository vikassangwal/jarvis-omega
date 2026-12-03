import { useState, useEffect, useCallback } from 'react'
import {
  Brain,
  Search,
  Download,
  Trash2,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  Plus,
  Database,
  ShieldAlert,
  X,
} from 'lucide-react'
import { apiFetchJson, getCurrentUserId, triggerFileDownload } from '@utils/api'

export interface MemoryItem {
  entry_id: string
  tier: string
  content: string
  metadata: Record<string, unknown>
  timestamp: number
  importance: number
  access_count: number
  source: string
  tags: string[]
  user_id?: string
}

const MEMORY_TIERS = [
  { id: 'all', label: 'All Tiers' },
  { id: 'short_term', label: 'Short-Term' },
  { id: 'working', label: 'Working' },
  { id: 'episodic', label: 'Episodic' },
  { id: 'semantic', label: 'Semantic' },
  { id: 'graph', label: 'Graph' },
  { id: 'procedural', label: 'Procedural' },
  { id: 'reflective', label: 'Reflective' },
] as const

const TIER_BADGE_CLASSES: Record<string, string> = {
  short_term: 'bg-vega-accent/15 text-vega-accent border-vega-accent/30',
  working: 'bg-vega-gold/15 text-vega-gold border-vega-gold/30',
  episodic: 'bg-vega-purple/15 text-vega-purple border-vega-purple/30',
  semantic: 'bg-vega-green/15 text-vega-green border-vega-green/30',
  graph: 'bg-vega-pink/15 text-vega-pink border-vega-pink/30',
  procedural: 'bg-vega-amber/15 text-vega-amber border-vega-amber/30',
  reflective: 'bg-white/10 text-white/90 border-white/20',
}

function normalizeMemoryEntry(raw: unknown, fallbackUserId: string): MemoryItem | null {
  if (!raw || typeof raw !== 'object') return null
  const r = raw as Record<string, unknown>
  const meta =
    r.metadata && typeof r.metadata === 'object' ? (r.metadata as Record<string, unknown>) : {}
  const rawTs = Number(r.timestamp)
  const timestamp =
    Number.isFinite(rawTs) && rawTs > 0
      ? rawTs < 1e12
        ? Math.round(rawTs * 1000)
        : Math.round(rawTs)
      : Date.now()
  const importanceNum = Number(r.importance)
  const importance = Number.isFinite(importanceNum)
    ? Math.max(0, Math.min(1, importanceNum))
    : 0.5

  return {
    entry_id: String(r.entry_id || r.id || crypto.randomUUID()),
    tier: String(r.tier || 'episodic'),
    content: String(r.content || r.text || ''),
    metadata: meta,
    timestamp,
    importance,
    access_count: Number.isFinite(Number(r.access_count)) ? Number(r.access_count) : 0,
    source: String(r.source || meta.source || 'user'),
    tags: Array.isArray(r.tags) ? r.tags.map(String) : [],
    user_id: String(r.user_id || meta.user_id || fallbackUserId),
  }
}

function formatMemoriesAsMarkdown(items: MemoryItem[], userId: string): string {
  const lines = [
    `# JARVIS OMEGA Memory Export`,
    ``,
    `- **User Scope:** \`${userId}\``,
    `- **Exported At:** ${new Date().toISOString()}`,
    `- **Entries:** ${items.length}`,
    ``,
  ]
  for (const item of items) {
    lines.push(`## [${item.tier}] ${item.entry_id}`)
    lines.push(
      `- **Source:** ${item.source} | **Importance:** ${Math.round(item.importance * 100)}% | **Date:** ${new Date(item.timestamp).toISOString()}`
    )
    if (item.tags.length > 0) {
      lines.push(`- **Tags:** ${item.tags.join(', ')}`)
    }
    lines.push(``)
    lines.push(item.content)
    lines.push(``)
  }
  return lines.join('\n')
}

export function MemoryPanel() {
  const [userId, setUserId] = useState<string>(() => getCurrentUserId())
  const [query, setQuery] = useState('')
  const [selectedTier, setSelectedTier] = useState<string>('all')
  const [entries, setEntries] = useState<MemoryItem[]>([])
  const [selectedEntryId, setSelectedEntryId] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [banner, setBanner] = useState<{ type: 'info' | 'success' | 'error'; text: string } | null>(
    null
  )

  // Quick ingest form
  const [showAddForm, setShowAddForm] = useState(false)
  const [newContent, setNewContent] = useState('')
  const [newTier, setNewTier] = useState('episodic')

  // Two-step wipe confirmation
  const [wipeStep, setWipeStep] = useState<'idle' | 'confirm'>('idle')
  const [wipeConfirmText, setWipeConfirmText] = useState('')

  const searchMemories = useCallback(async () => {
    setLoading(true)
    try {
      const params = new URLSearchParams({
        q: query.trim() || '*',
        limit: '30',
        user_id: userId.trim() || 'jarvis_user',
      })
      if (selectedTier !== 'all') {
        params.set('tier', selectedTier)
      }
      const data = await apiFetchJson<{ results?: unknown[] }>(
        `/api/v1/memory/search?${params.toString()}`
      )
      const normalized = Array.isArray(data?.results)
        ? data.results
            .map((item) => normalizeMemoryEntry(item, userId))
            .filter((item): item is MemoryItem => item !== null)
        : []
      setEntries(normalized)
      setBanner(null)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to reach memory service'
      setBanner({
        type: 'info',
        text: `Memory search unavailable (${msg}). Sign in or start backend memory service to query live entries.`,
      })
    } finally {
      setLoading(false)
    }
  }, [query, selectedTier, userId])

  useEffect(() => {
    void searchMemories()
  }, [searchMemories])

  const handleUserIdChange = (nextId: string) => {
    setUserId(nextId)
    try {
      localStorage.setItem('jarvis-user-id', nextId.trim() || 'jarvis_user')
    } catch {
      // Ignore unavailable storage
    }
  }

  const handleIngest = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newContent.trim()) return
    setBusyAction('ingest')
    try {
      await apiFetchJson('/api/v1/memory/ingest', {
        method: 'POST',
        body: JSON.stringify({
          content: newContent.trim(),
          tier: newTier,
          metadata: {
            user_id: userId.trim() || 'jarvis_user',
            source: 'memory_panel',
          },
        }),
      })
      setNewContent('')
      setShowAddForm(false)
      setBanner({ type: 'success', text: `Stored memory entry in ${newTier} tier.` })
      await searchMemories()
    } catch (err) {
      setBanner({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to store memory entry.',
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleExport = async (format: 'json' | 'markdown') => {
    const scopeUser = userId.trim() || 'jarvis_user'
    setBusyAction(`export-${format}`)
    const timestampTag = new Date().toISOString().slice(0, 19).replace(/:/g, '-')
    const ext = format === 'json' ? 'json' : 'md'
    const mime = format === 'json' ? 'application/json' : 'text/markdown'
    const filename = `jarvis-memory-${scopeUser}-${timestampTag}.${ext}`

    try {
      const params = new URLSearchParams({
        user_id: scopeUser,
        format,
      })
      const payload = await apiFetchJson<unknown>(`/api/v1/memory/export?${params.toString()}`)
      const content =
        typeof payload === 'string'
          ? payload
          : format === 'markdown' &&
              payload &&
              typeof payload === 'object' &&
              typeof (payload as Record<string, unknown>).markdown === 'string'
            ? String((payload as Record<string, unknown>).markdown)
            : format === 'json'
              ? JSON.stringify(payload, null, 2)
              : formatMemoriesAsMarkdown(entries, scopeUser)
      triggerFileDownload(content, filename, mime)
      setBanner({
        type: 'success',
        text: `Exported memories for "${scopeUser}" as ${format.toUpperCase()} via /api/v1/memory/export.`,
      })
    } catch (err) {
      const fallbackContent =
        format === 'json'
          ? JSON.stringify({ user_id: scopeUser, exported_at: new Date().toISOString(), entries }, null, 2)
          : formatMemoriesAsMarkdown(entries, scopeUser)
      triggerFileDownload(fallbackContent, filename, mime)
      const reason = err instanceof Error ? err.message : 'backend unavailable'
      setBanner({
        type: 'info',
        text: `Backend /api/v1/memory/export unavailable (${reason}); downloaded ${entries.length} loaded entries locally as ${format.toUpperCase()}.`,
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleDeleteEntry = async (entryId: string) => {
    const scopeUser = userId.trim() || 'jarvis_user'
    setBusyAction(`del-${entryId}`)
    try {
      await apiFetchJson(
        `/api/v1/memory/${encodeURIComponent(entryId)}?user_id=${encodeURIComponent(scopeUser)}`,
        { method: 'DELETE' }
      )
      setEntries((prev) => prev.filter((item) => item.entry_id !== entryId))
      if (selectedEntryId === entryId) setSelectedEntryId(null)
      setBanner({ type: 'success', text: `Deleted memory entry ${entryId}.` })
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Delete failed'
      setBanner({
        type: 'error',
        text: `Could not delete entry on backend (${msg}). Ensure auth token and delete endpoint are available.`,
      })
    } finally {
      setBusyAction(null)
    }
  }

  const handleWipeAllMemories = async () => {
    if (wipeConfirmText.trim().toUpperCase() !== 'DELETE') {
      setBanner({ type: 'error', text: 'Type DELETE to confirm wiping all user memories.' })
      return
    }
    const scopeUser = userId.trim() || 'jarvis_user'
    setBusyAction('wipe-all')
    try {
      await apiFetchJson(`/api/v1/memory/user?user_id=${encodeURIComponent(scopeUser)}`, {
        method: 'DELETE',
      })
      setEntries([])
      setSelectedEntryId(null)
      setWipeStep('idle')
      setWipeConfirmText('')
      setBanner({
        type: 'success',
        text: `All memories scoped to user "${scopeUser}" have been wiped.`,
      })
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Wipe failed'
      setBanner({
        type: 'info',
        text: `Memory wipe unavailable (${msg}). Authenticate or verify /api/v1/memory/user on backend.`,
      })
    } finally {
      setBusyAction(null)
    }
  }

  const selectedEntry = entries.find((item) => item.entry_id === selectedEntryId) ?? null

  return (
    <div className="flex flex-col h-full glass-panel overflow-hidden">
      {/* Header */}
      <div className="panel-header flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-vega-purple/20">
            <Brain className="w-5 h-5 text-vega-purple" />
          </div>
          <div>
            <h3 className="panel-title">Memory Vault</h3>
            <p className="text-xs text-vega-accent/60">
              7-tier scoped memory ({entries.length} loaded)
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowAddForm((prev) => !prev)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-vega-border text-xs text-vega-accent/80 hover:border-vega-accent hover:text-white transition-colors"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Ingest</span>
          </button>
          <button
            type="button"
            onClick={() => void handleExport('json')}
            disabled={busyAction !== null}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-vega-border text-xs text-vega-accent/80 hover:border-vega-accent hover:text-white disabled:opacity-50 transition-colors"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Export JSON</span>
          </button>
          <button
            type="button"
            onClick={() => void handleExport('markdown')}
            disabled={busyAction !== null}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-vega-border text-xs text-vega-accent/80 hover:border-vega-accent hover:text-white disabled:opacity-50 transition-colors"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Export MD</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setWipeStep((prev) => (prev === 'idle' ? 'confirm' : 'idle'))
              setWipeConfirmText('')
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-vega-red/40 bg-vega-red/10 text-xs text-vega-red hover:bg-vega-red/20 transition-colors"
          >
            <Trash2 className="w-3.5 h-3.5" />
            <span>Delete All My Memories</span>
          </button>
        </div>
      </div>

      {/* Controls Bar */}
      <div className="px-4 py-3 border-b border-vega-border/60 space-y-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[180px]">
            <Search className="w-4 h-4 text-vega-accent/50 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void searchMemories()
              }}
              placeholder="Search memories across tiers..."
              className="w-full pl-9 pr-3 py-1.5 rounded-lg bg-vega-bg border border-vega-border text-xs text-white placeholder-vega-accent/40 focus:outline-none focus:border-vega-accent"
            />
          </div>

          <div className="flex items-center gap-1.5">
            <label htmlFor="memory-user-scope" className="text-[11px] font-mono text-vega-accent/60">
              user_id:
            </label>
            <input
              id="memory-user-scope"
              type="text"
              value={userId}
              onChange={(e) => handleUserIdChange(e.target.value)}
              className="w-28 px-2 py-1.5 rounded-lg bg-vega-bg border border-vega-border text-xs font-mono text-white focus:outline-none focus:border-vega-accent"
            />
          </div>

          <button
            type="button"
            onClick={() => void searchMemories()}
            disabled={loading}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-vega-accent/15 border border-vega-accent/40 text-xs text-vega-accent hover:bg-vega-accent/25 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Search</span>
          </button>
        </div>

        {/* Tier Filter Chips */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5">
          {MEMORY_TIERS.map((tier) => (
            <button
              key={tier.id}
              type="button"
              onClick={() => setSelectedTier(tier.id)}
              className={`shrink-0 px-2.5 py-1 rounded-lg text-[11px] font-medium transition-colors ${
                selectedTier === tier.id
                  ? 'bg-vega-accent/20 text-vega-accent border border-vega-accent/40'
                  : 'text-vega-accent/60 border border-transparent hover:bg-vega-panel/70'
              }`}
            >
              {tier.label}
            </button>
          ))}
        </div>

        {/* Two-step Wipe Confirmation Banner */}
        {wipeStep === 'confirm' && (
          <div className="p-3 rounded-xl bg-vega-red/10 border border-vega-red/40 space-y-2">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-start gap-2 text-xs text-vega-red">
                <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold">
                    Confirm Two-Step Memory Wipe for user &ldquo;{userId || 'jarvis_user'}&rdquo;
                  </p>
                  <p className="text-white/75 mt-0.5">
                    This permanently deletes all stored memories for this user across all tiers. Type{' '}
                    <span className="font-mono font-bold text-vega-red">DELETE</span> to proceed.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => {
                  setWipeStep('idle')
                  setWipeConfirmText('')
                }}
                className="p-1 text-vega-red/70 hover:text-vega-red"
                aria-label="Cancel wipe"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={wipeConfirmText}
                onChange={(e) => setWipeConfirmText(e.target.value)}
                placeholder="Type DELETE"
                className="flex-1 px-2.5 py-1.5 rounded-lg bg-vega-bg border border-vega-red/40 text-xs font-mono text-white focus:outline-none focus:border-vega-red"
              />
              <button
                type="button"
                disabled={busyAction === 'wipe-all' || wipeConfirmText.trim().toUpperCase() !== 'DELETE'}
                onClick={() => void handleWipeAllMemories()}
                className="px-3 py-1.5 rounded-lg bg-vega-red text-white text-xs font-semibold hover:bg-vega-red/90 disabled:opacity-40 transition-colors"
              >
                {busyAction === 'wipe-all' ? 'Wiping...' : 'Confirm Wipe'}
              </button>
            </div>
          </div>
        )}

        {/* Quick Ingest Form */}
        {showAddForm && (
          <form
            onSubmit={(e) => void handleIngest(e)}
            className="p-3 rounded-xl bg-vega-bg/70 border border-vega-border space-y-2"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-white">Store New Memory</span>
              <select
                value={newTier}
                onChange={(e) => setNewTier(e.target.value)}
                className="px-2 py-1 rounded bg-vega-panel border border-vega-border text-xs text-white"
              >
                {MEMORY_TIERS.filter((t) => t.id !== 'all').map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.label}
                  </option>
                ))}
              </select>
            </div>
            <textarea
              rows={2}
              value={newContent}
              onChange={(e) => setNewContent(e.target.value)}
              placeholder="Enter memory fact, preference, or episodic note..."
              className="w-full px-3 py-2 rounded-lg bg-vega-panel border border-vega-border text-xs text-white focus:outline-none focus:border-vega-accent"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowAddForm(false)}
                className="px-3 py-1 rounded-lg border border-vega-border text-xs text-vega-accent/70 hover:text-white"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={!newContent.trim() || busyAction === 'ingest'}
                className="px-3 py-1 rounded-lg bg-vega-accent text-black text-xs font-semibold disabled:opacity-40"
              >
                {busyAction === 'ingest' ? 'Saving...' : 'Save Memory'}
              </button>
            </div>
          </form>
        )}

        {/* Status Banner */}
        {banner && (
          <div
            className={`flex items-center gap-2 px-3 py-2 rounded-lg border text-xs ${
              banner.type === 'error'
                ? 'bg-vega-red/10 border-vega-red/40 text-vega-red'
                : banner.type === 'success'
                  ? 'bg-vega-green/10 border-vega-green/40 text-vega-green'
                  : 'bg-vega-accent/10 border-vega-accent/30 text-vega-accent/90'
            }`}
          >
            {banner.type === 'error' ? (
              <AlertTriangle className="w-4 h-4 shrink-0" />
            ) : banner.type === 'success' ? (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            ) : (
              <Database className="w-4 h-4 shrink-0" />
            )}
            <span className="break-words">{banner.text}</span>
          </div>
        )}
      </div>

      {/* Main Split: Entry List + Provenance Inspector */}
      <div className="flex-1 min-h-0 flex flex-col md:flex-row overflow-hidden">
        <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
          {entries.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-full py-10 text-vega-accent/40 text-center">
              <Brain className="w-10 h-10 mb-3 opacity-35" />
              <p className="text-sm">No memories matched for &ldquo;{userId || 'jarvis_user'}&rdquo;</p>
              <p className="text-xs mt-1">
                Try another search query, switch tier filter, or ingest a new memory.
              </p>
            </div>
          ) : (
            entries.map((entry) => {
              const tierCls =
                TIER_BADGE_CLASSES[entry.tier] ||
                'bg-vega-accent/15 text-vega-accent border-vega-accent/30'
              const isSelected = selectedEntryId === entry.entry_id
              return (
                <div
                  key={entry.entry_id}
                  className={`p-3 rounded-xl border transition-all ${
                    isSelected
                      ? 'bg-vega-accent/10 border-vega-accent/50'
                      : 'bg-vega-panel/60 border-vega-border/60 hover:border-vega-accent/35'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        setSelectedEntryId((prev) =>
                          prev === entry.entry_id ? null : entry.entry_id
                        )
                      }
                      className="flex-1 text-left min-w-0 space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-mono uppercase border ${tierCls}`}
                        >
                          {entry.tier}
                        </span>
                        <span className="text-[11px] font-mono text-vega-accent/60">
                          source: {entry.source}
                        </span>
                        <span className="text-[11px] font-mono text-vega-gold">
                          {Math.round(entry.importance * 100)}% imp
                        </span>
                      </div>
                      <p className="text-xs text-white/90 line-clamp-2 break-words">
                        {entry.content}
                      </p>
                      <div className="flex items-center gap-2 text-[10px] font-mono text-vega-accent/45">
                        <span>{new Date(entry.timestamp).toLocaleString()}</span>
                        <span>•</span>
                        <span>hits: {entry.access_count}</span>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() => void handleDeleteEntry(entry.entry_id)}
                      disabled={busyAction === `del-${entry.entry_id}`}
                      className="p-1.5 rounded-lg text-vega-accent/50 hover:text-vega-red hover:bg-vega-red/10 transition-colors shrink-0"
                      title="Delete memory entry"
                      aria-label={`Delete memory ${entry.entry_id}`}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              )
            })
          )}
        </div>

        {/* Provenance & Metadata Inspector */}
        {selectedEntry && (
          <div className="md:w-72 lg:w-80 border-t md:border-t-0 md:border-l border-vega-border/60 p-4 overflow-y-auto bg-vega-bg/40 space-y-3">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-orbitron uppercase tracking-wider text-vega-accent">
                Entry Provenance
              </h4>
              <button
                type="button"
                onClick={() => setSelectedEntryId(null)}
                className="p-1 rounded text-vega-accent/60 hover:text-white"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="space-y-2 text-xs">
              <div>
                <span className="text-vega-accent/50 block">Entry ID</span>
                <span className="font-mono text-white break-all">{selectedEntry.entry_id}</span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <span className="text-vega-accent/50 block">Tier</span>
                  <span className="font-mono text-white">{selectedEntry.tier}</span>
                </div>
                <div>
                  <span className="text-vega-accent/50 block">Importance</span>
                  <span className="font-mono text-vega-gold">
                    {Math.round(selectedEntry.importance * 100)}%
                  </span>
                </div>
                <div>
                  <span className="text-vega-accent/50 block">Source</span>
                  <span className="font-mono text-white">{selectedEntry.source}</span>
                </div>
                <div>
                  <span className="text-vega-accent/50 block">User Scope</span>
                  <span className="font-mono text-white">{selectedEntry.user_id || userId}</span>
                </div>
              </div>
              <div>
                <span className="text-vega-accent/50 block mb-1">Content</span>
                <p className="p-2.5 rounded-lg bg-vega-panel border border-vega-border text-white/90 whitespace-pre-wrap break-words">
                  {selectedEntry.content}
                </p>
              </div>
              {selectedEntry.tags.length > 0 && (
                <div>
                  <span className="text-vega-accent/50 block mb-1">Tags</span>
                  <div className="flex flex-wrap gap-1">
                    {selectedEntry.tags.map((tag) => (
                      <span
                        key={tag}
                        className="px-2 py-0.5 rounded bg-vega-panel border border-vega-border text-[10px] font-mono text-vega-accent/80"
                      >
                        {tag}
                      </span>
                    ))}
                  </div>
                </div>
              )}
              <div>
                <span className="text-vega-accent/50 block mb-1">Metadata</span>
                <pre className="p-2 rounded-lg bg-vega-bg border border-vega-border text-[11px] font-mono text-vega-accent/80 overflow-x-auto">
                  {JSON.stringify(selectedEntry.metadata, null, 2)}
                </pre>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
