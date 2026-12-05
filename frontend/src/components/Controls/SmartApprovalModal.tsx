import React, { useEffect, useState } from 'react'
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  Eye,
  Lock,
  ShieldAlert,
  ShieldCheck,
  X,
} from 'lucide-react'
import { useVegaStore, type PendingApproval } from '@stores/vegaStore'
import { useWebSocket } from '@hooks/useWebSocket'
import { apiFetchJson } from '@utils/api'

const RISK_BADGE_STYLES: Record<number, { label: string; cls: string }> = {
  0: { label: 'LEVEL 0 · LOW RISK', cls: 'border-vega-green/40 bg-vega-green/15 text-vega-green' },
  1: { label: 'LEVEL 1 · REVERSIBLE', cls: 'border-vega-accent/40 bg-vega-accent/15 text-vega-accent' },
  2: { label: 'LEVEL 2 · SENSITIVE', cls: 'border-vega-amber/50 bg-vega-amber/15 text-vega-amber' },
  3: { label: 'LEVEL 3 · CONSEQUENTIAL', cls: 'border-orange-500/50 bg-orange-500/15 text-orange-300' },
  4: { label: 'LEVEL 4 · CRITICAL', cls: 'border-vega-red/60 bg-vega-red/20 text-vega-red' },
}

export const SmartApprovalModal: React.FC<{ approvalOverride?: PendingApproval | null }> = ({
  approvalOverride,
}) => {
  const storePending = useVegaStore((s) => s.pendingApproval)
  const pendingApproval = approvalOverride !== undefined ? approvalOverride : storePending
  const approvalQueue = useVegaStore((s) => s.approvalQueue)
  const resolveApproval = useVegaStore((s) => s.resolveApproval)
  const setActiveWorkspaceTab = useVegaStore((s) => s.setActiveWorkspaceTab)
  const { sendApprovalResponse } = useWebSocket()
  const [showDetails, setShowDetails] = useState(false)
  const [submitting, setSubmitting] = useState<string | null>(null)
  const [nowSec, setNowSec] = useState(() => Math.floor(Date.now() / 1000))

  const hasPending = Boolean(pendingApproval)
  const activeApprovalId = pendingApproval?.approval_id

  useEffect(() => {
    setShowDetails(false)
    setSubmitting(null)
    if (!hasPending) return
    const timer = window.setInterval(() => setNowSec(Math.floor(Date.now() / 1000)), 1000)
    return () => window.clearInterval(timer)
  }, [hasPending, activeApprovalId])

  if (!pendingApproval) return null

  const item: PendingApproval = pendingApproval
  const riskLevel = typeof item.risk_level === 'number' ? item.risk_level : 2
  const riskMeta = RISK_BADGE_STYLES[riskLevel] ?? RISK_BADGE_STYLES[2]
  const expiresAtSec = item.expires_at
    ? Math.floor(item.expires_at)
    : Math.floor(((item.timestamp ?? Date.now()) + (item.timeout ?? 300) * 1000) / 1000)
  const remainingSec = Math.max(0, expiresAtSec - nowSec)

  const handleDecision = async (approved: boolean, grantMode: 'once' | 'session' | 'scope') => {
    setSubmitting(`${approved}-${grantMode}`)
    try {
      await sendApprovalResponse(item.approval_id, approved, grantMode)
    } catch {
      try {
        await apiFetchJson(`/api/v1/security/approvals/${encodeURIComponent(item.approval_id)}/resolve`, {
          method: 'POST',
          body: JSON.stringify({ approved: Boolean(approved), grant_mode: grantMode }),
        })
      } catch {
        // Approval expires cleanly / fails closed if backend is unreachable
      }
      resolveApproval(item.approval_id)
    } finally {
      setSubmitting(null)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="smart-approval-title"
    >
      <div className="glass-panel border border-vega-amber/50 rounded-2xl w-full max-w-2xl shadow-[0_0_40px_rgba(255,170,0,0.2)] overflow-hidden">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 px-5 py-4 border-b border-vega-border/70 bg-vega-panel/70">
          <div className="flex items-start gap-3">
            <div className="p-2.5 rounded-xl bg-vega-amber/15 border border-vega-amber/40 text-vega-amber shrink-0">
              <ShieldAlert className="w-5 h-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 id="smart-approval-title" className="text-sm font-semibold text-white">
                  Permission Request — User Authorization Required
                </h2>
                {approvalQueue.length > 1 && (
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-vega-accent/20 text-vega-accent border border-vega-accent/40">
                    +{approvalQueue.length - 1} queued
                  </span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2 mt-1.5">
                <span className={`px-2 py-0.5 rounded-md border text-[10px] font-mono ${riskMeta.cls}`}>
                  {riskMeta.label}
                </span>
                {item.category && (
                  <span className="px-2 py-0.5 rounded-md border border-vega-border bg-black/30 text-[10px] font-mono text-vega-accent uppercase">
                    {item.category.replace(/_/g, ' ')}
                  </span>
                )}
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md border border-vega-border bg-black/30 text-[10px] font-mono text-white/75">
                  <Clock className="w-3 h-3 text-vega-amber" />
                  Fails closed in {remainingSec}s
                </span>
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => void handleDecision(false, 'once')}
            className="p-1.5 rounded-lg text-white/60 hover:text-white hover:bg-white/10 transition-colors"
            title="Deny and close"
            aria-label="Deny approval request"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Structured Inspection Body */}
        <div className="p-5 space-y-3 text-xs max-h-[65vh] overflow-y-auto">
          <div className="p-3 rounded-xl border border-vega-border/80 bg-black/30 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-mono uppercase text-vega-accent/80">
                Requested Action
              </span>
              <span className="text-[10px] font-mono text-white/60">
                {item.recurring_eligible ? 'One-time or recurring scope' : 'Single-use authorization'}
              </span>
            </div>
            <p className="text-sm font-medium text-white">{item.what || item.task || item.message}</p>
            {(item.why || item.message) && (
              <p className="text-white/75 leading-relaxed">
                <span className="font-mono text-white/50">Why: </span>
                {item.why || item.message}
              </p>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="p-3 rounded-xl border border-vega-border/70 bg-black/25">
              <div className="text-[10px] font-mono uppercase text-vega-accent/80 mb-1">
                Target Scope / Destination
              </div>
              <p className="font-mono text-[11px] text-white break-all">
                {item.target_scope || item.task || 'Explicit action target'}
              </p>
            </div>
            <div className="p-3 rounded-xl border border-vega-border/70 bg-black/25">
              <div className="text-[10px] font-mono uppercase text-vega-accent/80 mb-1">
                Data Accessed or Transmitted
              </div>
              <p className="text-[11px] text-white/85">
                {item.data_accessed || 'Action-scoped parameters only'}
              </p>
            </div>
          </div>

          {item.risks && item.risks.length > 0 && (
            <div className="p-3 rounded-xl border border-vega-red/35 bg-vega-red/10 space-y-1.5">
              <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase text-vega-red">
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>Potential Risks</span>
              </div>
              <ul className="list-disc pl-4 space-y-1 text-white/85 text-[11px]">
                {item.risks.map((risk, idx) => (
                  <li key={idx}>{risk}</li>
                ))}
              </ul>
            </div>
          )}

          {showDetails && (
            <div className="p-3 rounded-xl border border-vega-border bg-black/45 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-mono uppercase text-vega-accent">
                  Cryptographic Approval Token Metadata
                </span>
                <button
                  type="button"
                  onClick={() => setActiveWorkspaceTab('security')}
                  className="text-[11px] text-vega-accent hover:underline font-mono"
                >
                  Open Security & Privacy Center →
                </button>
              </div>
              <div className="text-[11px] font-mono text-white/75 space-y-1">
                <div>Approval ID: {item.approval_id}</div>
                <div>Action ID: {item.action || item.task || 'unknown'}</div>
                <div>
                  Binding: Single-use HMAC token bound to exact action + canonical parameters + user + session
                </div>
              </div>
              {item.context && Object.keys(item.context).length > 0 && (
                <pre className="p-2 rounded-lg bg-black/60 text-[10px] text-vega-green/90 overflow-x-auto max-h-36">
                  {JSON.stringify(item.context, null, 2)}
                </pre>
              )}
            </div>
          )}
        </div>

        {/* Action Footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-4 border-t border-vega-border/70 bg-vega-panel/70">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowDetails((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-vega-border bg-black/30 text-xs text-white/80 hover:text-white transition-colors"
            >
              <Eye className="w-3.5 h-3.5 text-vega-accent" />
              <span>Review Details</span>
              {showDetails ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={submitting !== null}
              onClick={() => void handleDecision(false, 'once')}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-vega-red/50 bg-vega-red/15 text-xs font-medium text-vega-red hover:bg-vega-red/25 transition-colors disabled:opacity-50"
            >
              <X className="w-3.5 h-3.5" />
              <span>Deny</span>
            </button>

            <button
              type="button"
              disabled={submitting !== null}
              onClick={() => void handleDecision(true, 'once')}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-vega-accent/60 bg-vega-accent/20 text-xs font-medium text-white hover:bg-vega-accent/30 transition-colors disabled:opacity-50"
            >
              <Check className="w-3.5 h-3.5 text-vega-accent" />
              <span>Approve Once</span>
            </button>

            <button
              type="button"
              disabled={submitting !== null}
              onClick={() => void handleDecision(true, 'session')}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-vega-green/50 bg-vega-green/15 text-xs font-medium text-vega-green hover:bg-vega-green/25 transition-colors disabled:opacity-50"
            >
              <Lock className="w-3.5 h-3.5" />
              <span>Approve for Session</span>
            </button>

            <button
              type="button"
              disabled={submitting !== null || !item.recurring_eligible}
              onClick={() => void handleDecision(true, 'scope')}
              title={
                item.recurring_eligible
                  ? 'Add this target scope to allowed scopes for this permission category'
                  : 'This critical action requires explicit per-action or session approval'
              }
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-vega-amber/50 bg-vega-amber/15 text-xs font-medium text-vega-amber hover:bg-vega-amber/25 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>Always Allow for This Scope</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

export default SmartApprovalModal
