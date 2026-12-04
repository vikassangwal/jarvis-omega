import { useState, useMemo, useEffect, useRef, useCallback } from 'react'
import { useVegaStore, type Notification as StoreNotification } from '@stores/vegaStore'
import { Bell, X, Check, AlertCircle, AlertTriangle, Info, CheckCircle, XCircle, Trash2, Settings, ChevronDown } from 'lucide-react'

type Notification = StoreNotification

interface NotificationPrefs {
  desktopNotifications: boolean
  soundAlerts: boolean
  securityOnly: boolean
  onlyWhenFocused: boolean
}

const PREFS_STORAGE_KEY = 'jarvis-notification-prefs'

const DEFAULT_PREFS: NotificationPrefs = {
  desktopNotifications: false,
  soundAlerts: false,
  securityOnly: false,
  onlyWhenFocused: false,
}

const getApiBase = () =>
  typeof window !== 'undefined' &&
  Boolean((window as any).__TAURI_INTERNALS__ || (window as any).__TAURI__)
    ? 'http://127.0.0.1:8080'
    : ''

function loadNotificationPrefs(): NotificationPrefs {
  try {
    const raw = localStorage.getItem(PREFS_STORAGE_KEY)
    if (!raw) return DEFAULT_PREFS
    const parsed = JSON.parse(raw)
    return {
      desktopNotifications: Boolean(parsed?.desktopNotifications),
      soundAlerts: Boolean(parsed?.soundAlerts),
      securityOnly: Boolean(parsed?.securityOnly),
      onlyWhenFocused: Boolean(parsed?.onlyWhenFocused),
    }
  } catch {
    return DEFAULT_PREFS
  }
}

function playAlertTone() {
  try {
    const AudioCtx = window.AudioContext || (window as any).webkitAudioContext
    if (!AudioCtx) return
    const ctx = new AudioCtx()
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.type = 'sine'
    osc.frequency.value = 880
    gain.gain.setValueAtTime(0.06, ctx.currentTime)
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.18)
    osc.connect(gain)
    gain.connect(ctx.destination)
    osc.start()
    osc.stop(ctx.currentTime + 0.18)
  } catch {
    // Ignore audio context restrictions
  }
}

function normalizeNotification(raw: any): Notification {
  const rawType = raw?.level || raw?.type || 'info'
  const type: Notification['type'] =
    rawType in TYPE_CONFIG ? (rawType as Notification['type']) : 'info'
  const rawTs = raw?.timestamp
  const timestamp =
    typeof rawTs === 'number' ? (rawTs < 1e12 ? rawTs * 1000 : rawTs) : Date.now()

  return {
    id: String(raw?.id || crypto.randomUUID()),
    type,
    title: String(raw?.title || 'Notification'),
    message: String(raw?.message || ''),
    timestamp,
    read: Boolean(raw?.read),
    acknowledged: Boolean(raw?.acknowledged),
    source: raw?.source ? String(raw.source) : 'system',
    data: raw?.data && typeof raw.data === 'object' ? raw.data : undefined,
    metadata:
      raw?.metadata && typeof raw.metadata === 'object'
        ? raw.metadata
        : raw?.data && typeof raw.data === 'object'
        ? raw.data
        : undefined,
    actions: Array.isArray(raw?.actions) ? raw.actions : undefined,
  }
}

interface NotificationStats {
  total: number
  unread: number
  unacknowledged: number
  byType: Record<string, number>
}

const TYPE_CONFIG = {
  info: { icon: Info, color: 'text-vega-accent', bg: 'bg-vega-accent/10', label: 'Info' },
  warning: { icon: AlertTriangle, color: 'text-vega-amber', bg: 'bg-vega-amber/10', label: 'Warning' },
  error: { icon: XCircle, color: 'text-vega-red', bg: 'bg-vega-red/10', label: 'Error' },
  success: { icon: CheckCircle, color: 'text-vega-green', bg: 'bg-vega-green/10', label: 'Success' },
  security: { icon: AlertTriangle, color: 'text-vega-red', bg: 'bg-vega-red/10', label: 'Security' },
}

const formatTime = (timestamp: number) => {
  const diff = Date.now() - timestamp
  if (diff < 60000) return 'Just now'
  if (diff < 3600000) return `${Math.floor(diff / 60000)}m ago`
  if (diff < 86400000) return `${Math.floor(diff / 3600000)}h ago`
  if (diff < 604800000) return `${Math.floor(diff / 86400000)}d ago`
  return new Date(timestamp).toLocaleDateString()
}

export function NotificationPanel() {
  const {
    notifications,
    setNotifications,
    markAsRead,
    markAllAsRead,
    acknowledgeNotification,
    dismissNotification,
    clearAll,
  } = useVegaStore((state) => ({
    notifications: state.notifications,
    setNotifications: state.setNotifications,
    markAsRead: state.markAsRead,
    markAllAsRead: state.markAllAsRead,
    acknowledgeNotification: state.acknowledgeNotification,
    dismissNotification: state.dismissNotification,
    clearAll: state.clearAll,
  }))

  const [filter, setFilter] = useState<'all' | 'unread' | 'unacknowledged'>('all')
  const [groupBy, setGroupBy] = useState<'none' | 'type' | 'source' | 'time'>('time')
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set())
  const [showSettings, setShowSettings] = useState(false)
  const [prefs, setPrefs] = useState<NotificationPrefs>(loadNotificationPrefs)
  const seenIdsRef = useRef<Set<string>>(new Set())
  const hydratedRef = useRef(false)

  useEffect(() => {
    let cancelled = false
    fetch(`${getApiBase()}/api/v1/notifications`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (cancelled || !data || !Array.isArray(data.notifications)) return
        const normalized = data.notifications.map(normalizeNotification)
        normalized.forEach((n: Notification) => seenIdsRef.current.add(n.id))
        hydratedRef.current = true
        setNotifications(normalized)
      })
      .catch(() => {
        hydratedRef.current = true
      })

    return () => {
      cancelled = true
    }
  }, [setNotifications])

  useEffect(() => {
    if (!hydratedRef.current) {
      notifications.forEach((n) => seenIdsRef.current.add(n.id))
      return
    }

    const newItems = notifications.filter((n) => !seenIdsRef.current.has(n.id))
    if (newItems.length === 0) return
    newItems.forEach((n) => seenIdsRef.current.add(n.id))

    if (prefs.onlyWhenFocused && typeof document !== 'undefined' && !document.hasFocus()) {
      return
    }

    const eligible = newItems.filter((n) => !prefs.securityOnly || n.type === 'security')
    if (eligible.length === 0) return

    if (prefs.soundAlerts) {
      playAlertTone()
    }
    if (
      prefs.desktopNotifications &&
      typeof window !== 'undefined' &&
      'Notification' in window &&
      window.Notification.permission === 'granted'
    ) {
      eligible.slice(0, 3).forEach((n) => {
        try {
          new window.Notification(n.title, { body: n.message })
        } catch {
          // Ignore browser notification errors
        }
      })
    }
  }, [notifications, prefs])

  const updatePref = useCallback((key: keyof NotificationPrefs, value: boolean) => {
    setPrefs((prev) => {
      const next = { ...prev, [key]: value }
      try {
        localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(next))
      } catch {
        // Ignore storage errors
      }
      return next
    })
    if (
      key === 'desktopNotifications' &&
      value &&
      typeof window !== 'undefined' &&
      'Notification' in window &&
      window.Notification.permission !== 'granted'
    ) {
      void window.Notification.requestPermission().catch(() => {})
    }
  }, [])

  const savePrefsAndClose = useCallback(() => {
    try {
      localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(prefs))
    } catch {
      // Ignore storage errors
    }
    setShowSettings(false)
  }, [prefs])

  const stats = useMemo(() => {
    const stats: NotificationStats = {
      total: notifications.length,
      unread: notifications.filter(n => !n.read).length,
      unacknowledged: notifications.filter(n => !n.acknowledged).length,
      byType: {},
    }
    notifications.forEach(n => {
      stats.byType[n.type] = (stats.byType[n.type] || 0) + 1
    })
    return stats
  }, [notifications])

  const filteredNotifications = useMemo(() => {
    let filtered = notifications
    if (filter !== 'all') {
      filtered = notifications.filter(n => {
        if (filter === 'unread') return !n.read
        if (filter === 'unacknowledged') return !n.acknowledged
        return true
      })
    }
    return filtered
  }, [notifications, filter])

  const groupedNotifications = useMemo(() => {
    if (groupBy === 'none') return { 'All': filteredNotifications }

    const groups: Record<string, Notification[]> = {}
    filteredNotifications.forEach(n => {
      let key = ''
      switch (groupBy) {
        case 'type': key = n.type; break
        case 'source': key = n.source || 'system'; break
        case 'time': {
          const date = new Date(n.timestamp)
          key = date.toLocaleDateString()
          break
        }
        default: key = 'All'
      }
      if (!groups[key]) groups[key] = []
      groups[key].push(n)
    })
    return groups
  }, [filteredNotifications, groupBy])

  const toggleExpand = (id: string) => {
    setExpandedIds(prev => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const handleMarkRead = (id: string) => {
    markAsRead(id)
    void fetch(`${getApiBase()}/api/v1/notifications/${encodeURIComponent(id)}/read`, {
      method: 'PATCH',
    }).catch(() => {})
  }

  const handleAcknowledge = (id: string) => {
    acknowledgeNotification(id)
    void fetch(`${getApiBase()}/api/v1/notifications/${encodeURIComponent(id)}/read`, {
      method: 'PATCH',
    }).catch(() => {})
  }

  const handleMarkAllRead = () => {
    markAllAsRead()
    void fetch(`${getApiBase()}/api/v1/notifications/read-all`, {
      method: 'POST',
    }).catch(() => {})
  }

  const handleDismiss = (id: string) => {
    dismissNotification(id)
    void fetch(`${getApiBase()}/api/v1/notifications/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }).catch(() => {})
  }

  const handleClearAll = () => {
    clearAll()
    void fetch(`${getApiBase()}/api/v1/notifications`, {
      method: 'DELETE',
    }).catch(() => {})
  }

  const handleAction = (action: () => void) => {
    action()
  }

  return (
    <div className="flex flex-col h-full glass-panel overflow-hidden">
      {/* Header */}
      <div className="panel-header flex-col items-stretch gap-2">
        <div className="flex items-center justify-between gap-2 min-w-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="p-2 rounded-lg bg-vega-accent/20 shrink-0">
              <Bell className="w-4 h-4 text-vega-accent" />
            </div>
            <div className="min-w-0">
              <h3 className="panel-title">Notifications</h3>
              <p className="text-[11px] text-vega-accent/60 truncate">{stats.total} total • {stats.unread} unread • {stats.unacknowledged} unack</p>
            </div>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <button
              onClick={handleMarkAllRead}
              className="p-1.5 rounded-lg hover:bg-vega-panel hover:text-vega-accent text-vega-accent/60 transition-colors"
              title="Mark all as read"
            >
              <Check className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={handleClearAll}
              className="p-1.5 rounded-lg hover:bg-vega-panel hover:text-vega-red text-vega-red/60 transition-colors"
              title="Clear all"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setShowSettings(!showSettings)}
              className="p-1.5 rounded-lg hover:bg-vega-panel hover:text-vega-accent text-vega-accent/60 transition-colors"
              title="Settings"
            >
              <Settings className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
          <select
            value={filter}
            onChange={(e) => setFilter(e.target.value as 'all' | 'unread' | 'unacknowledged')}
            className="input-primary text-xs py-1 px-2 rounded-lg min-w-0 flex-1"
          >
            <option value="all">All</option>
            <option value="unread">Unread</option>
            <option value="unacknowledged">Unacknowledged</option>
          </select>
          <select
            value={groupBy}
            onChange={(e) => setGroupBy(e.target.value as 'none' | 'type' | 'source' | 'time')}
            className="input-primary text-xs py-1 px-2 rounded-lg min-w-0 flex-1"
          >
            <option value="time">Group by Time</option>
            <option value="type">Group by Type</option>
            <option value="source">Group by Source</option>
            <option value="none">No Grouping</option>
          </select>
        </div>
      </div>

      {/* Settings Modal */}
      {showSettings && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
          <div className="bg-vega-panel rounded-2xl p-6 w-full max-w-md animate-slide-up">
            <div className="flex items-center justify-between mb-6">
              <h3 className="font-semibold">Notification Settings</h3>
              <button onClick={() => setShowSettings(false)} className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="space-y-4">
              <div>
                <label className="flex items-center gap-3 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={prefs.desktopNotifications}
                    onChange={(e) => updatePref('desktopNotifications', e.target.checked)}
                    className="w-4 h-4 accent-vega-accent rounded border-vega-border/50"
                  />
                  <span className="text-sm">Desktop notifications</span>
                </label>
              </div>
              <div>
                <label className="flex items-center gap-3 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={prefs.soundAlerts}
                    onChange={(e) => updatePref('soundAlerts', e.target.checked)}
                    className="w-4 h-4 accent-vega-accent rounded border-vega-border/50"
                  />
                  <span className="text-sm">Sound notifications</span>
                </label>
              </div>
              <div>
                <label className="flex items-center gap-3 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={prefs.securityOnly}
                    onChange={(e) => updatePref('securityOnly', e.target.checked)}
                    className="w-4 h-4 accent-vega-accent rounded border-vega-border/50"
                  />
                  <span className="text-sm">Security alerts only</span>
                </label>
              </div>
              <div>
                <label className="flex items-center gap-3 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={prefs.onlyWhenFocused}
                    onChange={(e) => updatePref('onlyWhenFocused', e.target.checked)}
                    className="w-4 h-4 accent-vega-accent rounded border-vega-border/50"
                  />
                  <span className="text-sm">Only when focused</span>
                </label>
              </div>
            </div>
            <div className="flex justify-end gap-2 mt-6">
              <button onClick={() => setShowSettings(false)} className="btn-secondary">Close</button>
              <button onClick={savePrefsAndClose} className="btn-primary">Save</button>
            </div>
          </div>
        </div>
      )}

      {/* Notifications List */}
      <div className="flex-1 overflow-y-auto">
        {Object.keys(groupedNotifications).length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-vega-accent/30">
            <Bell className="w-12 h-12 mb-4 opacity-30" />
            <p className="text-lg">No notifications</p>
            <p className="text-sm mt-1">You're all caught up!</p>
          </div>
        ) : (
          <div className="space-y-3">
            {Object.entries(groupedNotifications).map(([group, notifications]) => (
              <div key={group} className="space-y-2">
                <div className="flex items-center justify-between px-3 py-2 text-xs font-medium text-vega-accent/50 uppercase tracking-wider border-b border-vega-border/50">
                  <span className="capitalize">{group}</span>
                  <span className="text-vega-accent/50 font-mono">{notifications.length}</span>
                </div>
                <div className="space-y-1">
                  {notifications.map((notification) => (
                    <NotificationItem
                      key={notification.id}
                      notification={notification}
                      isExpanded={expandedIds.has(notification.id)}
                      onToggle={() => toggleExpand(notification.id)}
                      onRead={() => handleMarkRead(notification.id)}
                      onAcknowledge={() => handleAcknowledge(notification.id)}
                      onDismiss={() => handleDismiss(notification.id)}
                      onAction={handleAction}
                    />
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

// =============================================================================
// NOTIFICATION ITEM
// =============================================================================

interface NotificationItemProps {
  notification: Notification
  isExpanded: boolean
  onToggle: () => void
  onRead: () => void
  onAcknowledge: () => void
  onDismiss: () => void
  onAction: (action: () => void) => void
}

function NotificationItem({ notification, isExpanded, onToggle, onRead, onAcknowledge, onDismiss, onAction }: NotificationItemProps) {
  const config = TYPE_CONFIG[notification.type] || TYPE_CONFIG.info

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={onToggle}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onToggle() } }}
      className={`group relative w-full text-left cursor-pointer transition-all duration-200 ${
        notification.read ? 'opacity-70' : 'opacity-100'
      } ${isExpanded ? 'bg-vega-accent/5' : 'hover:bg-vega-panel/30'} rounded-xl border border-vega-border/50 p-3`}
    >
      {/* Main Content */}
      <div className="flex gap-3">
        {/* Icon & Type Badge */}
        <div className="relative flex-shrink-0">
          <div className={`p-2 rounded-lg ${config.bg}`}>
            <config.icon className={`w-5 h-5 ${config.color}`} />
          </div>
          {notification.acknowledged && (
            <div className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-vega-green/20 flex items-center justify-center">
              <Check className="w-3 h-3 text-vega-green" />
            </div>
          )}
        </div>

        {/* Content */}
        <div className="flex-1 min-w-0">
          <div className="flex items-start justify-between gap-2 mb-1">
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2 mb-1">
                <span className="font-medium text-white truncate">{notification.title}</span>
                <span className={`px-1.5 py-0.5 rounded text-xs font-medium ${config.bg} ${config.color} uppercase tracking-wider`}>
                  {config.label}
                </span>
              </div>
              <p className="text-sm text-white/80 line-clamp-2">{notification.message}</p>
            </div>
            <div className="flex items-center gap-2 text-xs text-vega-accent/50">
              <span className="font-mono">{formatTime(notification.timestamp)}</span>
              <span className="px-1.5 py-0.5 rounded text-xs bg-vega-bg/50 text-vega-accent/60">
                {notification.source}
              </span>
              {!notification.read && (
                <span className="w-1.5 h-1.5 rounded-full bg-vega-accent animate-pulse" />
              )}
              {!notification.acknowledged && (
                <span className="w-1.5 h-1.5 rounded-full bg-vega-amber animate-pulse" />
              )}
            </div>
          </div>

          {/* Actions */}
          <div className="flex-shrink-0 ml-3 flex flex-col gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
            {!notification.read && (
              <button
                onClick={(e) => { e.stopPropagation(); onRead() }}
                className="p-1.5 rounded hover:bg-vega-accent/20 text-vega-accent/60 hover:text-vega-accent transition-colors"
                title="Mark as read"
              >
                <Check className="w-4 h-4" />
              </button>
            )}
            {!notification.acknowledged && (
              <button
                onClick={(e) => { e.stopPropagation(); onAcknowledge() }}
                className="p-1.5 rounded hover:bg-vega-amber/20 text-vega-amber/60 hover:text-vega-amber transition-colors"
                title="Acknowledge"
              >
                <CheckCircle className="w-4 h-4" />
              </button>
            )}
            <button
              onClick={(e) => { e.stopPropagation(); onDismiss() }}
              className="p-1.5 rounded hover:bg-vega-red/20 text-vega-red/60 hover:text-vega-red transition-colors"
              title="Dismiss"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Expandable Details */}
        <div className={`overflow-hidden transition-all duration-200 ${isExpanded ? 'max-h-64 opacity-100' : 'max-h-0 opacity-0'}`}>
          <div className="pt-3 border-t border-vega-border/50 space-y-2">
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <span className="text-vega-accent/50">Source</span>
                <p className="font-mono text-white truncate">{notification.source}</p>
              </div>
              <div>
                <span className="text-vega-accent/50">Type</span>
                <p className="font-medium capitalize">{notification.type}</p>
              </div>
              <div>
                <span className="text-vega-accent/50">Status</span>
                <p className="flex items-center gap-1">
                  {notification.read ? (
                    <span className="flex items-center gap-1 text-vega-green text-xs">
                      <CheckCircle className="w-3 h-3" /> Read
                    </span>
                  ) : (
                    <span className="flex items-center gap-1 text-vega-amber text-xs">
                      <AlertCircle className="w-3 h-3" /> Unread
                    </span>
                  )}
                  {notification.acknowledged && (
                    <span className="flex items-center gap-1 text-vega-green text-xs">
                      <CheckCircle className="w-3 h-3" /> Acknowledged
                    </span>
                  )}
                </p>
              </div>
            </div>

            {notification.actions && notification.actions.length > 0 && (
              <div className="pt-2 border-t border-vega-border/50 flex flex-wrap gap-2">
                {notification.actions.map((action, i) => (
                  <button
                    key={i}
                    onClick={(e) => { e.stopPropagation(); onAction(action.action) }}
                    className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                      action.variant === 'primary' ? 'bg-vega-accent text-vega-bg hover:bg-vega-accent/80' :
                      action.variant === 'danger' ? 'bg-vega-red/20 text-vega-red hover:bg-vega-red/30' :
                      'bg-vega-panel border border-vega-border/50 text-vega-accent/60 hover:bg-vega-panel/50'
                    }`}
                  >
                    {action.label}
                  </button>
                ))}
              </div>
            )}

            {Object.keys(notification.metadata || {}).length > 0 && (
              <details className="group mt-2">
                <summary className="text-xs text-vega-accent/60 cursor-pointer flex items-center gap-1">
                  <ChevronDown className="w-3 h-3 transition-transform group-open:rotate-180" />
                  Metadata
                </summary>
                <div className="mt-2 p-3 bg-vega-bg/50 rounded-lg text-xs font-mono text-vega-accent/70">
                  <pre>{JSON.stringify(notification.metadata, null, 2)}</pre>
                </div>
              </details>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

export default NotificationPanel