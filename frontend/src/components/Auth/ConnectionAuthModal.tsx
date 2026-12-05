import React from 'react'
import { CheckCircle2, KeyRound, LogOut, Server, ShieldAlert, X } from 'lucide-react'
import {
  clearAuthToken,
  getApiBase,
  getAuthToken,
  isCapacitorNative,
  notifyAuthUpdated,
  setApiBase,
  setAuthToken,
} from '@utils/api'

interface ConnectionAuthModalProps {
  open: boolean
  reason?: string
  onClose: () => void
}

export const ConnectionAuthModal: React.FC<ConnectionAuthModalProps> = ({ open, reason, onClose }) => {
  const [serverUrl, setServerUrl] = React.useState('')
  const [credential, setCredential] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState('')
  const [serverOk, setServerOk] = React.useState<string>('')
  const [hasToken, setHasToken] = React.useState(Boolean(getAuthToken()))

  React.useEffect(() => {
    if (!open) return
    setServerUrl(getApiBase())
    setCredential('')
    setError('')
    setServerOk('')
    setHasToken(Boolean(getAuthToken()))
  }, [open])

  if (!open) return null

  const normalizedUrl = serverUrl.trim().replace(/\/+$/, '')

  const validateServerUrl = (): string | null => {
    if (normalizedUrl && !/^https?:\/\/[^/\s]+/i.test(normalizedUrl)) {
      return 'Server URL must start with http:// or https://'
    }
    if (!normalizedUrl && isCapacitorNative()) {
      return 'Enter your PC backend URL (for example http://192.168.1.10:8080)'
    }
    return null
  }

  const testHealth = async () => {
    const urlErr = validateServerUrl()
    if (urlErr) {
      setError(urlErr)
      return
    }
    setBusy(true)
    setError('')
    setServerOk('')
    try {
      const res = await fetch(`${normalizedUrl}/health/live`)
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`)
      }
      setServerOk(`Reachable (${normalizedUrl || window.location.origin})`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reach server')
    } finally {
      setBusy(false)
    }
  }

  const handleConnect = async (e: React.FormEvent) => {
    e.preventDefault()
    const urlErr = validateServerUrl()
    if (urlErr) {
      setError(urlErr)
      return
    }

    const secret = credential.trim()
    if (!secret) {
      setError('Enter your JARVIS Access Key (JARVIS_API_KEY) or Bearer JWT.')
      return
    }

    setBusy(true)
    setError('')
    try {
      setApiBase(normalizedUrl)

      // Accept either a pasted JWT token (header.payload.sig) or exchange an API key via /api/v1/auth/login
      const looksLikeJwt = secret.split('.').length === 3 && secret.startsWith('eyJ')
      if (looksLikeJwt) {
        const probe = await fetch(`${normalizedUrl}/api/v1/security/status`, {
          headers: { Authorization: `Bearer ${secret}` },
        })
        if (!probe.ok) {
          throw new Error('Bearer JWT rejected by backend')
        }
        setAuthToken(secret)
      } else {
        const loginRes = await fetch(`${normalizedUrl}/api/v1/auth/login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            api_key: secret,
            user_id: 'jarvis_owner',
            role: 'admin',
            ttl_seconds: 86400,
          }),
        })
        const data = await loginRes.json().catch(() => ({}))
        if (!loginRes.ok || !data?.access_token) {
          throw new Error(data?.error || data?.detail || `Authentication failed (HTTP ${loginRes.status})`)
        }
        setAuthToken(String(data.access_token))
      }

      setHasToken(true)
      notifyAuthUpdated()
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to authenticate')
    } finally {
      setBusy(false)
    }
  }

  const handleDisconnect = () => {
    clearAuthToken()
    setHasToken(false)
    notifyAuthUpdated()
    setError('')
    setServerOk('Signed out of local session')
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="jarvis-auth-title"
    >
      <div className="w-full max-w-md rounded-2xl border border-vega-accent/40 bg-[#0d111a]/95 shadow-2xl p-5 text-white">
        <div className="flex items-start justify-between gap-3 mb-4">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-vega-accent/15 border border-vega-accent/35 text-vega-accent">
              <KeyRound className="w-5 h-5" />
            </div>
            <div>
              <h2 id="jarvis-auth-title" className="font-orbitron text-sm font-bold tracking-wider">
                UNLOCK JARVIS OMEGA
              </h2>
              <p className="text-xs text-slate-400">
                {reason || 'Authenticate session & configure desktop or mobile backend URL'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10"
            aria-label="Close authentication modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleConnect} className="space-y-4">
          <div>
            <label className="flex items-center gap-1.5 text-xs font-mono text-vega-accent mb-1.5">
              <Server className="w-3.5 h-3.5" />
              <span>BACKEND SERVER URL {isCapacitorNative() ? '(REQUIRED ON MOBILE)' : '(OPTIONAL)'}</span>
            </label>
            <div className="flex gap-2">
              <input
                type="url"
                value={serverUrl}
                onChange={(e) => setServerUrl(e.target.value)}
                placeholder={isCapacitorNative() ? 'http://10.27.153.64:8080' : 'Blank = same host, or http://10.27.153.64:8080'}
                className="flex-1 rounded-xl border border-vega-border bg-black/50 px-3 py-2 text-xs font-mono text-white placeholder:text-slate-500 focus:border-vega-accent focus:outline-none"
              />
              <button
                type="button"
                onClick={testHealth}
                disabled={busy}
                className="px-3 py-2 rounded-xl border border-vega-border bg-white/5 hover:bg-white/10 text-xs font-mono text-vega-accent disabled:opacity-50"
              >
                Test
              </button>
            </div>
          </div>

          <div>
            <label className="flex items-center gap-1.5 text-xs font-mono text-vega-accent mb-1.5">
              <KeyRound className="w-3.5 h-3.5" />
              <span>ACCESS KEY (JARVIS_API_KEY) OR JWT</span>
            </label>
            <input
              type="password"
              value={credential}
              onChange={(e) => setCredential(e.target.value)}
              placeholder="Paste JARVIS_API_KEY from .env"
              autoFocus
              className="w-full rounded-xl border border-vega-border bg-black/50 px-3 py-2 text-xs font-mono text-white placeholder:text-slate-500 focus:border-vega-accent focus:outline-none"
            />
          </div>

          {error && (
            <div className="flex items-center gap-2 rounded-xl border border-vega-red/40 bg-vega-red/15 px-3 py-2 text-xs text-vega-red">
              <ShieldAlert className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {serverOk && !error && (
            <div className="flex items-center gap-2 rounded-xl border border-vega-green/40 bg-vega-green/15 px-3 py-2 text-xs text-vega-green">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{serverOk}</span>
            </div>
          )}

          <div className="flex items-center justify-between gap-2 pt-1">
            {hasToken ? (
              <button
                type="button"
                onClick={handleDisconnect}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-vega-red/40 bg-vega-red/10 text-xs font-mono text-vega-red hover:bg-vega-red/20"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span>Sign Out</span>
              </button>
            ) : (
              <span className="text-[11px] font-mono text-slate-500">Auth stays enabled (Fail-Closed)</span>
            )}
            <button
              type="submit"
              disabled={busy}
              className="ml-auto px-4 py-2 rounded-xl bg-vega-accent/20 border border-vega-accent/60 hover:bg-vega-accent/30 text-xs font-mono font-bold text-vega-accent disabled:opacity-50"
            >
              {busy ? 'CONNECTING...' : 'SIGN IN & CONNECT'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
