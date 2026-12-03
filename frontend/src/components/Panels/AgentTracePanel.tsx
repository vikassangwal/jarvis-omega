import { useState, useEffect, useCallback, useMemo } from 'react'
import {
  Activity,
  Bot,
  Check,
  Clock,
  Cpu,
  Gauge,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  X,
  Zap,
} from 'lucide-react'
import { useVegaStore, type PendingApproval } from '@stores/vegaStore'
import { useWebSocket } from '@hooks/useWebSocket'
import { apiFetchJson } from '@utils/api'

type NormalizedAgentState = 'active' | 'idle' | 'error' | 'offline'

interface SpecialistRoleDef {
  id: string
  label: string
  specialty: string
  aliases?: string[]
}

interface RosterAgentItem {
  id: string
  label: string
  specialty: string
  status: NormalizedAgentState
  rawStatus: string
  model: string
  currentTask?: string
}

interface TraceEntry {
  id: string
  kind: string
  promptPreview: string
  provider: string
  model: string
  latencyMs: number
  tokensPerSec: number
  success: boolean
  error?: string | null
  skillUsed?: string | null
  timestampMs: number
}

interface EfficiencySummary {
  totalRuns: number
  successRatePct: number
  avgLatencyMs: number
  avgTokensPerSec: number
  totalTokensEst: number
}

const SPECIALIST_ROSTER: readonly SpecialistRoleDef[] = [
  { id: 'orchestrator', label: 'Orchestrator', specialty: 'Master coordination & routing' },
  { id: 'research', label: 'Research', specialty: 'Web search & synthesis', aliases: ['researcher'] },
  { id: 'coding', label: 'Coding', specialty: 'Code generation & refactoring', aliases: ['executor'] },
  { id: 'debugger', label: 'Debugger', specialty: 'Diagnostics & root-cause fix' },
  { id: 'browser', label: 'Browser', specialty: 'Web navigation & extraction' },
  { id: 'computer_automation', label: 'Computer Auto', specialty: 'Desktop UI & OS control' },
  { id: 'file_management', label: 'File Mgmt', specialty: 'Workspace & file operations' },
  { id: 'system_monitoring', label: 'Sys Monitor', specialty: 'Telemetry & resource health' },
  { id: 'security', label: 'Security', specialty: 'Policy, auth & threat guard', aliases: ['guardian'] },
  { id: 'data_analysis', label: 'Data Analysis', specialty: 'Metrics & structured analytics' },
  { id: 'voice', label: 'Voice', specialty: 'Speech recognition & TTS' },
  { id: 'vision', label: 'Vision', specialty: 'Camera, screen & OCR vision' },
  { id: 'memory', label: 'Memory', specialty: 'Multi-tier recall & context' },
  { id: 'planning', label: 'Planning', specialty: 'Goal & roadmap decomposition', aliases: ['planner'] },
  { id: 'personal_assistant', label: 'Assistant', specialty: 'Briefings, tasks & reminders', aliases: ['creative'] },
  { id: 'automation', label: 'Automation', specialty: 'Workflows & triggers', aliases: ['toolsmith'] },
]

const STATUS_BADGE_MAP: Record<NormalizedAgentState, { label: string; classes: string; dot: string }> = {
  active: {
    label: 'ACTIVE',
    classes: 'bg-vega-green/15 border-vega-green/40 text-vega-green',
    dot: 'bg-vega-green animate-pulse',
  },
  idle: {
    label: 'IDLE',
    classes: 'bg-vega-accent/15 border-vega-accent/35 text-vega-accent',
    dot: 'bg-vega-accent',
  },
  error: {
    label: 'ERROR',
    classes: 'bg-vega-red/15 border-vega-red/40 text-vega-red',
    dot: 'bg-vega-red',
  },
  offline: {
    label: 'OFFLINE',
    classes: 'bg-white/5 border-vega-border text-vega-accent/50',
    dot: 'bg-vega-accent/35',
  },
}

const DEFAULT_SUMMARY: EfficiencySummary = {
  totalRuns: 0,
  successRatePct: 100,
  avgLatencyMs: 0,
  avgTokensPerSec: 0,
  totalTokensEst: 0,
}

function normalizeAgentState(rawStatus?: string, registered?: boolean): NormalizedAgentState {
  const s = (rawStatus || '').toLowerCase().trim()
  if (s === 'running' || s === 'processing' || s === 'active' || s === 'busy') return 'active'
  if (s === 'idle' || s === 'ready' || s === 'online' || s === 'waiting') return 'idle'
  if (s === 'error' || s === 'failed') return 'error'
  if (registered) return 'idle'
  return 'offline'
}

function normalizeTimestampMs(raw: unknown): number {
  const num = Number(raw)
  if (!Number.isFinite(num) || num <= 0) return Date.now()
  return num < 1e12 ? Math.round(num * 1000) : Math.round(num)
}

function normalizeTrace(raw: unknown, idx: number): TraceEntry | null {
  if (!raw || typeof raw !== 'object') return null
  const r = raw as Record<string, unknown>
  return {
    id: String(r.id || r.trace_id || `trace-${idx}`),
    kind: String(r.kind || r.action || r.agent || 'chat'),
    promptPreview: String(r.prompt_preview || r.task || r.message || r.event || '(no preview)'),
    provider: String(r.provider || 'local'),
    model: String(r.model || r.model_name || 'default'),
    latencyMs: Number.isFinite(Number(r.latency_ms)) ? Number(r.latency_ms) : 0,
    tokensPerSec: Number.isFinite(Number(r.tokens_per_sec)) ? Number(r.tokens_per_sec) : 0,
    success: r.success !== undefined ? Boolean(r.success) : r.status !== 'error' && r.status !== 'failed',
    error: r.error ? String(r.error) : null,
    skillUsed: r.skill_used ? String(r.skill_used) : null,
    timestampMs: normalizeTimestampMs(r.timestamp),
  }
}

function extractTraceList(payload: unknown): TraceEntry[] {
  if (!payload) return []
  const rawList = Array.isArray(payload)
    ? payload
    : typeof payload === 'object'
      ? ((payload as Record<string, unknown>).traces ??
          (payload as Record<string, unknown>).recent ??
          (payload as Record<string, unknown>).audit ??
          (payload as Record<string, unknown>).entries ??
          (payload as Record<string, unknown>).events)
      : null
  if (!Array.isArray(rawList)) return []
  return rawList
    .map((item, idx) => normalizeTrace(item, idx))
    .filter((item): item is TraceEntry => item !== null)
}

function formatTimeAgo(tsMs: number): string {
  const diffSec = Math.max(0, Math.floor((Date.now() - tsMs) / 1000))
  if (diffSec < 60) return `${diffSec}s ago`
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`
  return new Date(tsMs).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

/**
 * Displays the 16 specialist agent roster, live execution traces/audit metrics,
 * and pending Human-in-the-Loop (HITL) approval actions.
 */
export function AgentTracePanel() {
  const { storeAgents, pendingApproval, approvalQueue, activeModelTier } = useVegaStore((state) => ({
    storeAgents: state.agents,
    pendingApproval: state.pendingApproval,
    approvalQueue: state.approvalQueue,
    activeModelTier: state.activeModelTier,
  }))
  const { isConnected, sendApprovalResponse } = useWebSocket()

  const [remoteAgents, setRemoteAgents] = useState<
    Record<string, { status?: string; model?: string; registered?: boolean }>
  >({})
  const [traces, setTraces] = useState<TraceEntry[]>([])
  const [auditEntries, setAuditEntries] = useState<TraceEntry[]>([])
  const [summary, setSummary] = useState<EfficiencySummary>(DEFAULT_SUMMARY)
  const [loading, setLoading] = useState(false)
  const [statusFilter, setStatusFilter] = useState<'all' | NormalizedAgentState>('all')
  const [searchQuery, setSearchQuery] = useState('')
  const [feedMode, setFeedMode] = useState<'traces' | 'audit'>('traces')
  const [notice, setNotice] = useState<string | null>(null)
  const [busyApprovalIds, setBusyApprovalIds] = useState<Record<string, boolean>>({})

  const refreshTelemetry = useCallback(async () => {
    setLoading(true)
    const [agentsRes, efficiencyRes, tracesRes, auditRes] = await Promise.allSettled([
      apiFetchJson<{ agents?: unknown }>('/api/v1/agents'),
      apiFetchJson<{ summary?: Record<string, unknown>; recent?: unknown[] }>('/api/v1/efficiency'),
      apiFetchJson<{ traces?: unknown[] }>('/api/v1/traces?limit=30'),
      apiFetchJson<unknown>('/api/v1/agents/audit'),
    ])

    let liveReachable = false

    if (agentsRes.status === 'fulfilled' && agentsRes.value) {
      liveReachable = true
      const rawAgents = agentsRes.value.agents
      const mapped: Record<string, { status?: string; model?: string; registered?: boolean }> = {}
      if (Array.isArray(rawAgents)) {
        for (const entry of rawAgents) {
          if (entry && typeof entry === 'object' && 'name' in entry) {
            const rec = entry as Record<string, unknown>
            mapped[String(rec.name)] = {
              status: rec.status ? String(rec.status) : undefined,
              model: rec.model ? String(rec.model) : undefined,
              registered: Boolean(rec.registered),
            }
          }
        }
      } else if (rawAgents && typeof rawAgents === 'object') {
        for (const [key, val] of Object.entries(rawAgents as Record<string, unknown>)) {
          if (val && typeof val === 'object') {
            const rec = val as Record<string, unknown>
            mapped[key] = {
              status: rec.status ? String(rec.status) : undefined,
              model: rec.model ? String(rec.model) : undefined,
              registered: Boolean(rec.registered),
            }
          }
        }
      }
      setRemoteAgents(mapped)
    }

    if (efficiencyRes.status === 'fulfilled' && efficiencyRes.value) {
      liveReachable = true
      const s = efficiencyRes.value.summary
      if (s && typeof s === 'object') {
        setSummary({
          totalRuns: Number(s.total_runs) || 0,
          successRatePct:
            s.success_rate_pct !== undefined ? Number(s.success_rate_pct) : 100,
          avgLatencyMs: Number(s.avg_latency_ms) || 0,
          avgTokensPerSec: Number(s.avg_tokens_per_sec) || 0,
          totalTokensEst: Number(s.total_tokens_est) || 0,
        })
      }
      const recent = extractTraceList(efficiencyRes.value)
      if (recent.length > 0) {
        setTraces(recent)
      }
    }

    if (tracesRes.status === 'fulfilled' && tracesRes.value) {
      liveReachable = true
      const parsedTraces = extractTraceList(tracesRes.value)
      if (parsedTraces.length > 0 || tracesRes.value.traces?.length === 0) {
        setTraces(parsedTraces)
      }
    }

    if (auditRes.status === 'fulfilled' && auditRes.value) {
      liveReachable = true
      setAuditEntries(extractTraceList(auditRes.value))
    }

    setNotice(
      liveReachable
        ? null
        : 'Backend telemetry unreachable — showing canonical 16-role fallback roster.'
    )
    setLoading(false)
  }, [])

  useEffect(() => {
    void refreshTelemetry()
  }, [refreshTelemetry])

  const rosterItems = useMemo<RosterAgentItem[]>(() => {
    return SPECIALIST_ROSTER.map((role) => {
      const candidateKeys = [role.id, ...(role.aliases ?? [])]
      const remoteMatch = candidateKeys
        .map((k) => remoteAgents[k])
        .find((val) => val !== undefined)
      const storeMatch = candidateKeys
        .map((k) => storeAgents[k])
        .find((val) => val !== undefined)

      const rawStatus = storeMatch?.status || remoteMatch?.status || 'offline'
      const normalizedStatus = normalizeAgentState(rawStatus, remoteMatch?.registered)

      return {
        id: role.id,
        label: role.label,
        specialty: role.specialty,
        status: normalizedStatus,
        rawStatus,
        model: remoteMatch?.model || activeModelTier || 'local',
        currentTask: storeMatch?.currentTask,
      }
    })
  }, [remoteAgents, storeAgents, activeModelTier])

  const counts = useMemo(() => {
    const result = { active: 0, idle: 0, error: 0, offline: 0 }
    for (const item of rosterItems) {
      result[item.status] += 1
    }
    return result
  }, [rosterItems])

  const filteredRoster = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    return rosterItems.filter((item) => {
      if (statusFilter !== 'all' && item.status !== statusFilter) return false
      if (!q) return true
      return (
        item.id.toLowerCase().includes(q) ||
        item.label.toLowerCase().includes(q) ||
        item.specialty.toLowerCase().includes(q)
      )
    })
  }, [rosterItems, statusFilter, searchQuery])

  const pendingApprovals = useMemo<PendingApproval[]>(() => {
    const seen = new Set<string>()
    const merged: PendingApproval[] = []
    for (const item of [...(pendingApproval ? [pendingApproval] : []), ...approvalQueue]) {
      if (!item || !item.approval_id || seen.has(item.approval_id)) continue
      seen.add(item.approval_id)
      merged.push(item)
    }
    return merged
  }, [pendingApproval, approvalQueue])

  const handleApprovalDecision = async (approvalId: string, approved: boolean) => {
    setBusyApprovalIds((prev) => ({ ...prev, [approvalId]: true }))
    try {
      await sendApprovalResponse(approvalId, approved)
      setNotice(`Approval ${approvalId.slice(0, 8)} ${approved ? 'approved' : 'denied'}.`)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to send approval response'
      setNotice(`Cleared locally (${msg}).`)
    } finally {
      setBusyApprovalIds((prev) => {
        const next = { ...prev }
        delete next[approvalId]
        return next
      })
    }
  }

  const activeFeed = feedMode === 'traces' ? traces : auditEntries

  return (
    <div className="flex flex-col h-full glass-panel overflow-hidden">
      {/* Header */}
      <div className="panel-header flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-vega-accent/20">
            <Bot className="w-5 h-5 text-vega-accent" />
          </div>
          <div>
            <h3 className="panel-title">Agents &amp; Execution Traces</h3>
            <p className="text-xs text-vega-accent/60">
              {SPECIALIST_ROSTER.length} specialist roles · {counts.active} active · {counts.idle} idle
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`px-2 py-1 rounded-md border text-[11px] font-mono ${
              isConnected
                ? 'bg-vega-green/15 border-vega-green/35 text-vega-green'
                : 'bg-vega-amber/15 border-vega-amber/35 text-vega-amber'
            }`}
          >
            {isConnected ? 'WS STREAM LIVE' : 'REST POLL'}
          </span>
          <button
            type="button"
            onClick={() => void refreshTelemetry()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-vega-border text-xs text-vega-accent/80 hover:text-white hover:border-vega-accent disabled:opacity-50 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-4">
        {notice && (
          <div className="px-3 py-2 rounded-lg border border-vega-amber/35 bg-vega-amber/10 text-xs text-vega-amber">
            {notice}
          </div>
        )}

        {/* Efficiency KPI Summary */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="p-3 rounded-xl bg-vega-bg/60 border border-vega-border">
            <div className="flex items-center justify-between text-[11px] text-vega-accent/60 uppercase tracking-wider">
              <span>Total Runs</span>
              <Terminal className="w-3.5 h-3.5 text-vega-accent" />
            </div>
            <p className="mt-1 text-lg font-mono font-semibold text-white">{summary.totalRuns}</p>
          </div>
          <div className="p-3 rounded-xl bg-vega-bg/60 border border-vega-border">
            <div className="flex items-center justify-between text-[11px] text-vega-accent/60 uppercase tracking-wider">
              <span>Avg Latency</span>
              <Clock className="w-3.5 h-3.5 text-vega-gold" />
            </div>
            <p className="mt-1 text-lg font-mono font-semibold text-white">
              {summary.avgLatencyMs.toFixed(0)} <span className="text-xs text-vega-accent/60">ms</span>
            </p>
          </div>
          <div className="p-3 rounded-xl bg-vega-bg/60 border border-vega-border">
            <div className="flex items-center justify-between text-[11px] text-vega-accent/60 uppercase tracking-wider">
              <span>Throughput</span>
              <Zap className="w-3.5 h-3.5 text-vega-green" />
            </div>
            <p className="mt-1 text-lg font-mono font-semibold text-white">
              {summary.avgTokensPerSec.toFixed(1)}{' '}
              <span className="text-xs text-vega-accent/60">tok/s</span>
            </p>
          </div>
          <div className="p-3 rounded-xl bg-vega-bg/60 border border-vega-border">
            <div className="flex items-center justify-between text-[11px] text-vega-accent/60 uppercase tracking-wider">
              <span>Success Rate</span>
              <Gauge className="w-3.5 h-3.5 text-vega-purple" />
            </div>
            <p className="mt-1 text-lg font-mono font-semibold text-white">
              {summary.successRatePct.toFixed(1)}
              <span className="text-xs text-vega-accent/60">%</span>
            </p>
          </div>
        </div>

        {/* Main Split: 16 Specialist Roster + Approvals/Traces */}
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          {/* Specialist Roster (16 roles) */}
          <section className="xl:col-span-7 flex flex-col gap-3 rounded-xl bg-vega-bg/45 border border-vega-border p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Cpu className="w-4 h-4 text-vega-accent" />
                <h4 className="text-xs font-orbitron tracking-wider uppercase text-white">
                  16 Specialist Agent Roles
                </h4>
              </div>
              <div className="relative w-full sm:w-48">
                <Search className="w-3.5 h-3.5 text-vega-accent/50 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter role..."
                  className="w-full pl-8 pr-2.5 py-1 rounded-lg bg-vega-bg border border-vega-border text-xs text-white placeholder-vega-accent/40 focus:outline-none focus:border-vega-accent"
                />
              </div>
            </div>

            {/* Filter Chips */}
            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  { id: 'all', label: `All (${rosterItems.length})` },
                  { id: 'active', label: `Active (${counts.active})` },
                  { id: 'idle', label: `Idle (${counts.idle})` },
                  { id: 'offline', label: `Offline (${counts.offline})` },
                ] as const
              ).map((chip) => (
                <button
                  key={chip.id}
                  type="button"
                  onClick={() => setStatusFilter(chip.id)}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-mono border transition-colors ${
                    statusFilter === chip.id
                      ? 'bg-vega-accent/20 border-vega-accent/45 text-vega-accent'
                      : 'bg-transparent border-vega-border/60 text-vega-accent/60 hover:text-white'
                  }`}
                >
                  {chip.label}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {filteredRoster.map((agent) => {
                const badge = STATUS_BADGE_MAP[agent.status]
                return (
                  <div
                    key={agent.id}
                    className="p-2.5 rounded-xl bg-vega-panel/70 border border-vega-border/80 hover:border-vega-accent/35 transition-colors"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="text-xs font-semibold text-white truncate">{agent.label}</p>
                        <p className="text-[10px] font-mono text-vega-accent/55 truncate">
                          {agent.id}
                        </p>
                      </div>
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-mono shrink-0 ${badge.classes}`}
                      >
                        <span className={`w-1.5 h-1.5 rounded-full ${badge.dot}`} />
                        {badge.label}
                      </span>
                    </div>
                    <p className="mt-1.5 text-[11px] text-vega-accent/70 line-clamp-1">
                      {agent.currentTask || agent.specialty}
                    </p>
                    <p className="mt-1 text-[10px] font-mono text-vega-accent/45 truncate">
                      model: {agent.model}
                    </p>
                  </div>
                )
              })}
            </div>
          </section>

          {/* Right Column: HITL Approvals + Trace Feed */}
          <div className="xl:col-span-5 flex flex-col gap-4">
            {/* Pending HITL Approvals */}
            <section className="rounded-xl bg-vega-bg/45 border border-vega-border p-3.5 space-y-2.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <ShieldAlert className="w-4 h-4 text-vega-amber" />
                  <h4 className="text-xs font-orbitron tracking-wider uppercase text-white">
                    Pending HITL Approvals
                  </h4>
                </div>
                <span className="px-2 py-0.5 rounded-full text-[11px] font-mono bg-vega-amber/15 text-vega-amber border border-vega-amber/35">
                  {pendingApprovals.length}
                </span>
              </div>

              {pendingApprovals.length === 0 ? (
                <div className="flex items-center gap-2 p-3 rounded-lg bg-vega-panel/50 border border-vega-border/60 text-xs text-vega-accent/60">
                  <ShieldCheck className="w-4 h-4 text-vega-green shrink-0" />
                  <span>No sensitive actions awaiting confirmation.</span>
                </div>
              ) : (
                <div className="space-y-2 max-h-52 overflow-y-auto pr-1">
                  {pendingApprovals.map((item) => {
                    const isBusy = Boolean(busyApprovalIds[item.approval_id])
                    return (
                      <div
                        key={item.approval_id}
                        className="p-3 rounded-xl bg-vega-amber/10 border border-vega-amber/35 space-y-2"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="text-xs font-semibold text-white truncate">
                              {item.task || 'Sensitive Action'}
                            </p>
                            <p className="text-[11px] text-white/80 mt-0.5">{item.message}</p>
                          </div>
                          {item.timeout !== undefined && (
                            <span className="text-[10px] font-mono text-vega-amber shrink-0">
                              {item.timeout}s
                            </span>
                          )}
                        </div>
                        <div className="flex items-center justify-end gap-2">
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleApprovalDecision(item.approval_id, false)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-vega-red/15 border border-vega-red/40 text-xs text-vega-red hover:bg-vega-red/25 disabled:opacity-50"
                          >
                            <X className="w-3.5 h-3.5" />
                            <span>Deny</span>
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleApprovalDecision(item.approval_id, true)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-vega-green/20 border border-vega-green/45 text-xs text-vega-green hover:bg-vega-green/30 disabled:opacity-50"
                          >
                            <Check className="w-3.5 h-3.5" />
                            <span>Approve</span>
                          </button>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </section>

            {/* Execution Trace & Audit Feed */}
            <section className="flex-1 flex flex-col rounded-xl bg-vega-bg/45 border border-vega-border p-3.5 space-y-3 min-h-[260px]">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Activity className="w-4 h-4 text-vega-accent" />
                  <h4 className="text-xs font-orbitron tracking-wider uppercase text-white">
                    Execution Feed
                  </h4>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setFeedMode('traces')}
                    className={`px-2 py-0.5 rounded text-[11px] font-mono border ${
                      feedMode === 'traces'
                        ? 'bg-vega-accent/20 border-vega-accent/40 text-vega-accent'
                        : 'border-transparent text-vega-accent/60 hover:text-white'
                    }`}
                  >
                    Traces ({traces.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setFeedMode('audit')}
                    className={`px-2 py-0.5 rounded text-[11px] font-mono border ${
                      feedMode === 'audit'
                        ? 'bg-vega-accent/20 border-vega-accent/40 text-vega-accent'
                        : 'border-transparent text-vega-accent/60 hover:text-white'
                    }`}
                  >
                    Audit ({auditEntries.length})
                  </button>
                </div>
              </div>

              {activeFeed.length === 0 ? (
                <div className="flex-1 flex flex-col items-center justify-center text-center p-6 text-xs text-vega-accent/55">
                  <Activity className="w-7 h-7 mb-2 opacity-40" />
                  <p>
                    {feedMode === 'traces'
                      ? 'No execution traces recorded yet. Run a chat or agent task to populate latency & tok/s metrics.'
                      : 'No audit log entries returned by /api/v1/agents/audit.'}
                  </p>
                </div>
              ) : (
                <div className="space-y-2 max-h-[360px] overflow-y-auto pr-1">
                  {activeFeed.map((trace) => (
                    <div
                      key={trace.id}
                      className="p-2.5 rounded-xl bg-vega-panel/70 border border-vega-border/80 space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-mono border ${
                              trace.success
                                ? 'bg-vega-green/15 border-vega-green/35 text-vega-green'
                                : 'bg-vega-red/15 border-vega-red/35 text-vega-red'
                            }`}
                          >
                            {trace.success ? 'OK' : 'ERR'}
                          </span>
                          <span className="text-[11px] font-mono text-vega-accent truncate">
                            {trace.kind}
                          </span>
                          {trace.skillUsed && (
                            <span className="px-1.5 py-0.5 rounded bg-vega-purple/15 text-vega-purple text-[10px] font-mono truncate">
                              {trace.skillUsed}
                            </span>
                          )}
                        </div>
                        <span className="text-[10px] font-mono text-vega-accent/50 shrink-0">
                          {formatTimeAgo(trace.timestampMs)}
                        </span>
                      </div>

                      <p className="text-xs text-white/90 line-clamp-2">{trace.promptPreview}</p>

                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] font-mono text-vega-accent/65">
                        <span>model: {trace.model}</span>
                        <span>provider: {trace.provider}</span>
                        <span>{trace.latencyMs.toFixed(0)} ms</span>
                        <span>{trace.tokensPerSec.toFixed(1)} tok/s</span>
                      </div>

                      {trace.error && (
                        <p className="text-[11px] text-vega-red font-mono truncate">{trace.error}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        </div>
      </div>
    </div>
  )
}

export default AgentTracePanel
