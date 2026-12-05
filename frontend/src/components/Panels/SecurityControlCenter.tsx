import React, { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Download,
  Eye,
  History,
  Lock,
  RefreshCw,
  RotateCcw,
  Search,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Trash2,
} from 'lucide-react'
import { apiFetchJson } from '@utils/api'
import { useVegaStore, type AutonomyMode } from '@stores/vegaStore'

type DecisionValue = 'allow' | 'deny' | 'ask' | 'allow_session' | 'allow_timed' | 'allow_scoped'

interface PermissionRuleItem {
  category: string
  decision: DecisionValue
  expires_at: number | null
  session_id: string | null
  allowed_scopes: string[]
  updated_at: number
  updated_by: string
  note: string
}

interface CategoryMeta {
  label: string
  description: string
  default: DecisionValue
  risk: number
  group: string
}

interface SecurityEventItem {
  id: string
  timestamp: number
  event_type: string
  severity: 'info' | 'medium' | 'high' | 'critical' | string
  category: string
  user_id: string
  message: string
  recommendation: string
}

interface PrivacyActivityItem {
  id: string
  timestamp: number
  kind: string
  target: string
  action: string
  user_id: string
  pii_redacted: boolean
}

interface SecurityStatusResponse {
  autonomy_mode: AutonomyMode
  data_retention_days: number
  data_minimization: boolean
  permissions: PermissionRuleItem[]
  history: Array<{
    id: string
    timestamp: number
    actor: string
    action: string
    category?: string
    decision?: string
    previous_decision?: string
    current?: string
    previous?: string
    approved?: boolean
    grant_mode?: string
    target_scope?: string
  }>
  categories_meta: Record<string, CategoryMeta>
  pending_approvals: Array<any>
  security_events: SecurityEventItem[]
  privacy: {
    data_retention_days: number
    data_minimization: boolean
    summary_counts: Record<string, number>
    recent_activity: PrivacyActivityItem[]
  }
}

const AUTONOMY_MODES: ReadonlyArray<{
  id: AutonomyMode
  badge: string
  title: string
  subtitle: string
  bullets: string[]
}> = [
  {
    id: 'maximum_protection',
    badge: 'MODE A',
    title: 'Maximum Protection',
    subtitle: 'Explicit human approval for sensitive operations & zero silent data access.',
    bullets: [
      'Asks before Level 1+ mutating and sensitive operations',
      'Strict workspace & domain scopes enforced centrally',
      'No unapproved external messaging or background actions',
    ],
  },
  {
    id: 'balanced',
    badge: 'MODE B',
    title: 'Intelligent Balanced Autonomy',
    subtitle: 'Smooth routine execution with smart approval gating on consequential risk.',
    bullets: [
      'Allows pre-authorized low-risk actions automatically',
      'Prompts with Smart Approval Dialog for Level 2–4 actions',
      'Audits file, network, and AI provider activity continuously',
    ],
  },
  {
    id: 'autonomous',
    badge: 'MODE C',
    title: 'Advanced Autonomous Mode',
    subtitle: 'Extensive workflow execution strictly bounded inside your permission scopes.',
    bullets: [
      'Executes approved workflows independently inside granted scopes',
      'Hard security boundaries (SSRF, secrets, symlink escape) never bypassed',
      'Always asks before Level 4 critical or out-of-scope actions',
    ],
  },
]

const DECISION_OPTIONS: ReadonlyArray<{ value: DecisionValue; label: string }> = [
  { value: 'allow', label: 'Allow' },
  { value: 'ask', label: 'Ask Every Time' },
  { value: 'allow_session', label: 'Allow for Session' },
  { value: 'allow_timed', label: 'Allow Timed' },
  { value: 'allow_scoped', label: 'Allow Scoped' },
  { value: 'deny', label: 'Deny' },
]

type ControlTab = 'permissions' | 'history' | 'privacy' | 'monitoring'

export const SecurityControlCenter: React.FC = () => {
  const setAutonomyMode = useVegaStore((s) => s.setAutonomyMode)
  const setPendingApproval = useVegaStore((s) => s.setPendingApproval)
  const securityAlerts = useVegaStore((s) => s.securityAlerts)

  const [subTab, setSubTab] = useState<ControlTab>('permissions')
  const [data, setData] = useState<SecurityStatusResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [groupFilter, setGroupFilter] = useState('all')
  const [severityFilter, setSeverityFilter] = useState('all')
  const [savingKey, setSavingKey] = useState<string | null>(null)
  const [scopeDrafts, setScopeDrafts] = useState<Record<string, string>>({})
  const [timedDurationMap, setTimedDurationMap] = useState<Record<string, number>>({})

  const loadStatus = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await apiFetchJson<SecurityStatusResponse>('/api/v1/security/status')
      setData(res)
      setAutonomyMode(res.autonomy_mode)
      const drafts: Record<string, string> = {}
      res.permissions.forEach((p) => {
        drafts[p.category] = (p.allowed_scopes || []).join(', ')
      })
      setScopeDrafts(drafts)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load security status')
    } finally {
      setLoading(false)
    }
  }, [setAutonomyMode])

  useEffect(() => {
    void loadStatus()
  }, [loadStatus, securityAlerts.length])

  const handleModeChange = async (mode: AutonomyMode) => {
    setSavingKey(`mode:${mode}`)
    try {
      await apiFetchJson('/api/v1/security/autonomy', {
        method: 'PUT',
        body: JSON.stringify({ mode }),
      })
      await loadStatus()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed updating autonomy mode')
    } finally {
      setSavingKey(null)
    }
  }

  const handlePermissionUpdate = async (
    category: string,
    decision: DecisionValue,
    extraScopes?: string[],
    durationSec?: number
  ) => {
    setSavingKey(category)
    try {
      const parsedScopes =
        extraScopes ??
        (scopeDrafts[category] || '')
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean)

      await apiFetchJson(`/api/v1/security/permissions/${encodeURIComponent(category)}`, {
        method: 'PATCH',
        body: JSON.stringify({
          decision,
          duration_seconds: decision === 'allow_timed' ? durationSec ?? timedDurationMap[category] ?? 900 : null,
          allowed_scopes: parsedScopes,
        }),
      })
      await loadStatus()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed updating permission')
    } finally {
      setSavingKey(null)
    }
  }

  const handleRevoke = async (category: string) => {
    setSavingKey(`revoke:${category}`)
    try {
      await apiFetchJson(`/api/v1/security/permissions/${encodeURIComponent(category)}/revoke`, {
        method: 'POST',
      })
      await loadStatus()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed revoking permission')
    } finally {
      setSavingKey(null)
    }
  }

  const handlePrivacyUpdate = async (patch: {
    data_retention_days?: number
    data_minimization?: boolean
  }) => {
    setSavingKey('privacy')
    try {
      await apiFetchJson('/api/v1/security/privacy', {
        method: 'PATCH',
        body: JSON.stringify(patch),
      })
      await loadStatus()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed updating privacy settings')
    } finally {
      setSavingKey(null)
    }
  }

  const handleClearPrivacy = async () => {
    setSavingKey('privacy-clear')
    try {
      await apiFetchJson('/api/v1/security/privacy/history', { method: 'DELETE' })
      await loadStatus()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed clearing privacy ledger')
    } finally {
      setSavingKey(null)
    }
  }

  const handleExportAudit = () => {
    if (!data) return
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `jarvis-security-privacy-export-${new Date().toISOString().slice(0, 10)}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  const groups = useMemo(() => {
    if (!data?.categories_meta) return ['all']
    return ['all', ...Array.from(new Set(Object.values(data.categories_meta).map((m) => m.group)))]
  }, [data])

  const filteredPermissions = useMemo(() => {
    if (!data) return []
    const q = searchQuery.trim().toLowerCase()
    return data.permissions.filter((rule) => {
      const meta = data.categories_meta?.[rule.category]
      if (groupFilter !== 'all' && meta?.group !== groupFilter) return false
      if (!q) return true
      return (
        rule.category.toLowerCase().includes(q) ||
        (meta?.label || '').toLowerCase().includes(q) ||
        (meta?.description || '').toLowerCase().includes(q)
      )
    })
  }, [data, groupFilter, searchQuery])

  const filteredEvents = useMemo(() => {
    const events = data?.security_events || []
    if (severityFilter === 'all') return events
    return events.filter((e) => e.severity.toLowerCase() === severityFilter)
  }, [data, severityFilter])

  return (
    <div className="glass-panel rounded-2xl border border-vega-border/80 flex flex-col h-full overflow-hidden">
      {/* Control Center Header */}
      <div className="px-5 py-4 border-b border-vega-border/70 bg-vega-panel/50 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-vega-accent/15 border border-vega-accent/40 text-vega-accent">
            <Shield className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-sm md:text-base font-bold tracking-wide text-white">
              JARVIS SECURITY & PRIVACY CONTROL CENTER
            </h2>
            <p className="text-xs text-white/65">
              Central enforcement across 25 granular capabilities, Risk Levels 0–4, single-use approvals & live threat telemetry
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleExportAudit}
            disabled={!data}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-vega-border text-xs font-mono text-white/80 hover:text-white disabled:opacity-40"
          >
            <Download className="w-3.5 h-3.5 text-vega-accent" />
            <span>Export JSON</span>
          </button>
          <button
            type="button"
            onClick={() => void loadStatus()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-vega-accent/40 bg-vega-accent/15 text-xs font-mono text-vega-accent hover:bg-vega-accent/25"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Sub-navigation */}
      <div className="px-5 py-2.5 border-b border-vega-border/60 flex flex-wrap items-center gap-2 bg-black/25">
        {(
          [
            { id: 'permissions', label: 'Permissions & Autonomy Modes', icon: Lock },
            { id: 'history', label: `Approvals & History (${data?.pending_approvals?.length ?? 0})`, icon: History },
            { id: 'privacy', label: 'Privacy Dashboard', icon: Eye },
            { id: 'monitoring', label: `Security Monitoring (${data?.security_events?.length ?? 0})`, icon: ShieldAlert },
          ] as const
        ).map((item) => {
          const Icon = item.icon
          const active = subTab === item.id
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setSubTab(item.id)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                active
                  ? 'border-vega-accent/60 bg-vega-accent/20 text-white'
                  : 'border-vega-border/60 text-white/70 hover:text-white hover:border-vega-border'
              }`}
            >
              <Icon className="w-3.5 h-3.5 text-vega-accent" />
              <span>{item.label}</span>
            </button>
          )
        })}
      </div>

      {error && (
        <div className="mx-5 mt-3 px-3 py-2 rounded-lg border border-vega-red/50 bg-vega-red/15 text-xs text-vega-red flex items-center justify-between">
          <span>{error}</span>
          <button type="button" onClick={() => setError(null)} className="underline ml-3">
            Dismiss
          </button>
        </div>
      )}

      {/* Body */}
      <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-5">
        {subTab === 'permissions' && (
          <>
            {/* 3 Intelligent Autonomy Modes */}
            <section aria-label="Intelligent Autonomy Modes" className="space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-mono uppercase tracking-wider text-vega-accent">
                  Intelligent Autonomy Modes (Hard Boundaries Always Enforced)
                </h3>
                <span className="text-[11px] font-mono text-white/60">
                  Active: <strong className="text-white">{data?.autonomy_mode || 'balanced'}</strong>
                </span>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
                {AUTONOMY_MODES.map((mode) => {
                  const isActive = data?.autonomy_mode === mode.id
                  return (
                    <button
                      key={mode.id}
                      type="button"
                      disabled={savingKey !== null}
                      onClick={() => void handleModeChange(mode.id)}
                      className={`text-left p-4 rounded-xl border transition-all ${
                        isActive
                          ? 'border-vega-accent bg-vega-accent/15 shadow-glow'
                          : 'border-vega-border/70 bg-black/25 hover:border-vega-accent/40'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1.5">
                        <span className="px-2 py-0.5 rounded bg-black/40 border border-vega-border text-[10px] font-mono text-vega-accent">
                          {mode.badge}
                        </span>
                        {isActive && (
                          <span className="inline-flex items-center gap-1 text-[10px] font-mono text-vega-green">
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            ACTIVE
                          </span>
                        )}
                      </div>
                      <div className="text-sm font-semibold text-white">{mode.title}</div>
                      <p className="text-[11px] text-white/70 mt-1">{mode.subtitle}</p>
                      <ul className="mt-2.5 space-y-1 text-[11px] text-white/65">
                        {mode.bullets.map((b, idx) => (
                          <li key={idx}>• {b}</li>
                        ))}
                      </ul>
                    </button>
                  )
                })}
              </div>
            </section>

            {/* 25 Granular Permissions */}
            <section aria-label="Permission Controls" className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-mono uppercase tracking-wider text-vega-accent">
                  Granular Backend-Enforced Permissions ({filteredPermissions.length} / {data?.permissions?.length ?? 25})
                </h3>
                <div className="flex flex-wrap items-center gap-2">
                  <div className="relative">
                    <Search className="w-3.5 h-3.5 text-white/50 absolute left-2.5 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Filter permissions..."
                      className="pl-8 pr-3 py-1.5 rounded-lg bg-black/35 border border-vega-border text-xs text-white placeholder-white/40 focus:outline-none focus:border-vega-accent"
                    />
                  </div>
                  <select
                    aria-label="Filter permission group"
                    value={groupFilter}
                    onChange={(e) => setGroupFilter(e.target.value)}
                    className="px-2.5 py-1.5 rounded-lg bg-black/35 border border-vega-border text-xs text-white focus:outline-none focus:border-vega-accent"
                  >
                    {groups.map((g) => (
                      <option key={g} value={g} className="bg-slate-900">
                        {g === 'all' ? 'All Groups' : g}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="space-y-2">
                {filteredPermissions.map((rule) => {
                  const meta = data?.categories_meta?.[rule.category]
                  const expiresLeft =
                    rule.expires_at && rule.decision === 'allow_timed'
                      ? Math.max(0, Math.round(rule.expires_at - Date.now() / 1000))
                      : null

                  return (
                    <div
                      key={rule.category}
                      className="p-3.5 rounded-xl border border-vega-border/75 bg-black/30 flex flex-col gap-2.5"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="space-y-1 max-w-xl">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-xs font-semibold text-white">
                              {meta?.label || rule.category}
                            </span>
                            <span className="px-1.5 py-0.5 rounded bg-black/45 border border-vega-border text-[10px] font-mono text-white/70">
                              RISK L{meta?.risk ?? 2}
                            </span>
                            {meta?.group && (
                              <span className="px-1.5 py-0.5 rounded bg-vega-accent/10 border border-vega-accent/30 text-[10px] font-mono text-vega-accent">
                                {meta.group}
                              </span>
                            )}
                            {expiresLeft !== null && (
                              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-vega-amber/15 border border-vega-amber/40 text-[10px] font-mono text-vega-amber">
                                <Clock className="w-3 h-3" />
                                {expiresLeft}s remaining
                              </span>
                            )}
                          </div>
                          <p className="text-[11px] text-white/65">{meta?.description || rule.category}</p>
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          <select
                            aria-label={`Permission mode for ${meta?.label || rule.category}`}
                            disabled={savingKey === rule.category}
                            value={rule.decision}
                            onChange={(e) => {
                              const nextDec = e.target.value as DecisionValue
                              void handlePermissionUpdate(rule.category, nextDec)
                            }}
                            className="px-2.5 py-1.5 rounded-lg bg-vega-panel border border-vega-border text-xs font-mono text-white focus:outline-none focus:border-vega-accent"
                          >
                            {DECISION_OPTIONS.map((opt) => (
                              <option key={opt.value} value={opt.value} className="bg-slate-900">
                                {opt.label}
                              </option>
                            ))}
                          </select>

                          {rule.decision === 'allow_timed' && (
                            <select
                              aria-label={`Timed duration for ${rule.category}`}
                              value={timedDurationMap[rule.category] ?? 900}
                              onChange={(e) => {
                                const dur = Number(e.target.value)
                                setTimedDurationMap((m) => ({ ...m, [rule.category]: dur }))
                                void handlePermissionUpdate(rule.category, 'allow_timed', undefined, dur)
                              }}
                              className="px-2 py-1.5 rounded-lg bg-black/40 border border-vega-border text-xs font-mono text-vega-amber"
                            >
                              <option value={300}>5 min</option>
                              <option value={900}>15 min</option>
                              <option value={3600}>1 hour</option>
                              <option value={86400}>24 hours</option>
                            </select>
                          )}

                          <button
                            type="button"
                            onClick={() => void handleRevoke(rule.category)}
                            disabled={savingKey === `revoke:${rule.category}` || rule.decision === 'ask'}
                            title="Revoke immediately back to Ask Every Time"
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-vega-red/40 bg-vega-red/10 text-[11px] font-mono text-vega-red hover:bg-vega-red/20 disabled:opacity-40"
                          >
                            <RotateCcw className="w-3 h-3" />
                            <span>Revoke</span>
                          </button>
                        </div>
                      </div>

                      {/* Scoped folder/domain/app input */}
                      {(rule.decision === 'allow_scoped' || rule.allowed_scopes.length > 0) && (
                        <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-vega-border/40">
                          <input
                            type="text"
                            value={scopeDrafts[rule.category] ?? ''}
                            onChange={(e) =>
                              setScopeDrafts((d) => ({ ...d, [rule.category]: e.target.value }))
                            }
                            placeholder="Allowed folders, domains, apps, or services (comma-separated)"
                            className="flex-1 min-w-[220px] px-2.5 py-1 rounded-lg bg-black/45 border border-vega-border text-[11px] font-mono text-white placeholder-white/40"
                          />
                          <button
                            type="button"
                            onClick={() => void handlePermissionUpdate(rule.category, 'allow_scoped')}
                            className="px-2.5 py-1 rounded-lg border border-vega-accent/40 bg-vega-accent/15 text-[11px] font-mono text-vega-accent hover:bg-vega-accent/25"
                          >
                            Save Scopes
                          </button>
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </section>
          </>
        )}

        {subTab === 'history' && (
          <div className="space-y-5">
            <section className="space-y-2">
              <h3 className="text-xs font-mono uppercase tracking-wider text-vega-accent">
                Pending Smart Approvals ({data?.pending_approvals?.length ?? 0})
              </h3>
              {(data?.pending_approvals?.length ?? 0) === 0 ? (
                <div className="p-4 rounded-xl border border-vega-border/60 bg-black/25 text-xs text-white/60">
                  No pending approvals awaiting authorization.
                </div>
              ) : (
                <div className="space-y-2">
                  {data?.pending_approvals.map((req) => (
                    <div
                      key={req.approval_id}
                      className="p-3.5 rounded-xl border border-vega-amber/40 bg-vega-amber/10 flex flex-wrap items-center justify-between gap-3"
                    >
                      <div>
                        <div className="text-xs font-semibold text-white">{req.what || req.task}</div>
                        <div className="text-[11px] font-mono text-white/70">
                          Target: {req.target_scope || 'explicit'} · Risk L{req.risk_level ?? 2}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => setPendingApproval(req)}
                        className="px-3 py-1.5 rounded-lg border border-vega-amber/60 bg-vega-amber/20 text-xs font-medium text-white hover:bg-vega-amber/30"
                      >
                        Review & Decide
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="space-y-2">
              <h3 className="text-xs font-mono uppercase tracking-wider text-vega-accent">
                Permission Change & Approval History
              </h3>
              <div className="space-y-1.5">
                {(data?.history || []).map((entry) => (
                  <div
                    key={entry.id}
                    className="p-3 rounded-lg border border-vega-border/60 bg-black/25 flex flex-wrap items-center justify-between gap-2 text-[11px]"
                  >
                    <div className="space-y-0.5">
                      <span className="font-mono text-vega-accent">{entry.action}</span>
                      {entry.category && <span className="text-white/80"> · {entry.category}</span>}
                      {entry.decision && <span className="text-vega-green"> → {entry.decision}</span>}
                      {entry.current && <span className="text-vega-green"> → {entry.current}</span>}
                      {typeof entry.approved === 'boolean' && (
                        <span className={entry.approved ? 'text-vega-green' : 'text-vega-red'}>
                          {' '}
                          · {entry.approved ? `approved (${entry.grant_mode})` : 'denied'}
                        </span>
                      )}
                    </div>
                    <span className="font-mono text-white/50">
                      {entry.actor} · {new Date(entry.timestamp * 1000).toLocaleTimeString()}
                    </span>
                  </div>
                ))}
              </div>
            </section>
          </div>
        )}

        {subTab === 'privacy' && (
          <div className="space-y-5">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div className="p-4 rounded-xl border border-vega-border/75 bg-black/30 space-y-2">
                <div className="text-[11px] font-mono uppercase text-vega-accent">Data Minimization</div>
                <div className="flex items-center justify-between">
                  <span className="text-xs text-white/80">Automatic PII Redaction & Scoping</span>
                  <button
                    type="button"
                    onClick={() =>
                      void handlePrivacyUpdate({ data_minimization: !data?.privacy?.data_minimization })
                    }
                    className={`px-2.5 py-1 rounded-lg border text-[11px] font-mono ${
                      data?.privacy?.data_minimization
                        ? 'border-vega-green/60 bg-vega-green/15 text-vega-green'
                        : 'border-vega-border bg-black/40 text-white/60'
                    }`}
                  >
                    {data?.privacy?.data_minimization ? 'ENABLED' : 'DISABLED'}
                  </button>
                </div>
              </div>

              <div className="p-4 rounded-xl border border-vega-border/75 bg-black/30 space-y-2">
                <div className="text-[11px] font-mono uppercase text-vega-accent">Data Retention Policy</div>
                <select
                  aria-label="Privacy data retention days"
                  value={data?.privacy?.data_retention_days ?? 30}
                  onChange={(e) =>
                    void handlePrivacyUpdate({ data_retention_days: Number(e.target.value) })
                  }
                  className="w-full px-2.5 py-1.5 rounded-lg bg-vega-panel border border-vega-border text-xs font-mono text-white"
                >
                  <option value={7}>7 days</option>
                  <option value={30}>30 days</option>
                  <option value={90}>90 days</option>
                  <option value={365}>365 days</option>
                </select>
              </div>

              <div className="p-4 rounded-xl border border-vega-border/75 bg-black/30 space-y-2">
                <div className="text-[11px] font-mono uppercase text-vega-accent">Privacy Hygiene</div>
                <button
                  type="button"
                  onClick={() => void handleClearPrivacy()}
                  className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg border border-vega-red/50 bg-vega-red/15 text-xs font-medium text-vega-red hover:bg-vega-red/25"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>Clear Privacy Activity Ledger</span>
                </button>
              </div>
            </div>

            {/* Category Counts */}
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-2.5">
              {[
                { key: 'file', label: 'Files' },
                { key: 'network', label: 'Network' },
                { key: 'ai_provider', label: 'AI Providers' },
                { key: 'memory', label: 'Memory' },
                { key: 'media_device', label: 'Cam / Mic' },
                { key: 'background_task', label: 'Automation' },
              ].map((stat) => (
                <div
                  key={stat.key}
                  className="p-3 rounded-xl border border-vega-border/60 bg-black/25 text-center"
                >
                  <div className="text-lg font-mono font-bold text-white">
                    {data?.privacy?.summary_counts?.[stat.key] ?? 0}
                  </div>
                  <div className="text-[11px] text-white/60">{stat.label}</div>
                </div>
              ))}
            </div>

            {/* Recent Privacy Activity */}
            <div className="space-y-1.5">
              <h3 className="text-xs font-mono uppercase tracking-wider text-vega-accent">
                Audited Data & Device Access Ledger
              </h3>
              {(data?.privacy?.recent_activity || []).length === 0 ? (
                <div className="p-4 rounded-xl border border-vega-border/60 bg-black/25 text-xs text-white/60">
                  No sensitive file, network, device, or external AI access logged yet.
                </div>
              ) : (
                data?.privacy?.recent_activity.map((ev) => (
                  <div
                    key={ev.id}
                    className="p-3 rounded-lg border border-vega-border/60 bg-black/25 flex flex-wrap items-center justify-between gap-2 text-[11px]"
                  >
                    <div className="space-x-2">
                      <span className="px-1.5 py-0.5 rounded bg-vega-accent/15 text-vega-accent font-mono uppercase">
                        {ev.kind}
                      </span>
                      <span className="text-white font-medium">{ev.action}</span>
                      <span className="font-mono text-white/70">{ev.target}</span>
                      {ev.pii_redacted && (
                        <span className="px-1.5 py-0.5 rounded bg-vega-green/15 text-vega-green font-mono text-[10px]">
                          PII MASKED
                        </span>
                      )}
                    </div>
                    <span className="font-mono text-white/50">
                      {new Date(ev.timestamp * 1000).toLocaleTimeString()}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {subTab === 'monitoring' && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-mono uppercase tracking-wider text-vega-accent">
                <Activity className="w-4 h-4" />
                <span>Continuous Security Monitoring & Threat Timeline</span>
              </div>
              <select
                aria-label="Filter security event severity"
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg bg-black/35 border border-vega-border text-xs font-mono text-white"
              >
                <option value="all">All Severities</option>
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="info">Info</option>
              </select>
            </div>

            {filteredEvents.length === 0 ? (
              <div className="p-6 rounded-xl border border-vega-green/35 bg-vega-green/10 flex items-center gap-3 text-xs text-vega-green">
                <ShieldCheck className="w-5 h-5" />
                <span>No suspicious events detected. Authentication, SSRF, symlink, and approval guards are nominal.</span>
              </div>
            ) : (
              <div className="space-y-2">
                {filteredEvents.map((ev) => {
                  const sevCls =
                    ev.severity === 'critical' || ev.severity === 'high'
                      ? 'border-vega-red/50 bg-vega-red/10 text-vega-red'
                      : ev.severity === 'medium'
                        ? 'border-vega-amber/50 bg-vega-amber/10 text-vega-amber'
                        : 'border-vega-border/70 bg-black/25 text-vega-accent'
                  return (
                    <div key={ev.id} className={`p-3.5 rounded-xl border ${sevCls} space-y-1.5`}>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <AlertTriangle className="w-4 h-4 shrink-0" />
                          <span className="text-xs font-mono font-semibold uppercase">
                            {ev.severity} · {ev.event_type}
                          </span>
                        </div>
                        <span className="text-[10px] font-mono opacity-80">
                          {new Date(ev.timestamp * 1000).toLocaleString()}
                        </span>
                      </div>
                      <p className="text-xs text-white/90">{ev.message}</p>
                      {ev.recommendation && (
                        <p className="text-[11px] text-white/70">
                          <strong>Recommended action:</strong> {ev.recommendation}
                        </p>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

export default SecurityControlCenter
