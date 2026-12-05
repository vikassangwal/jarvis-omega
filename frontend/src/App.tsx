import React from 'react'
import { Canvas } from '@react-three/fiber'
import {
  Activity,
  Bot,
  Brain,
  Camera,
  Command as CommandIcon,
  Home,
  KeyRound,
  LayoutDashboard,
  Mic,
  Monitor,
  Settings as SettingsIcon,
  Shield,
} from 'lucide-react'
import { HolographicHUD } from './components/HUD/HolographicHUD'
import { VoiceButton } from './components/Controls/VoiceButton'
import { CommandPalette } from './components/Controls/CommandPalette'
import { SettingsModal } from './components/Controls/SettingsModal'
import { MediaConsentModal } from './components/Controls/MediaConsentModal'
import { SmartApprovalModal } from './components/Controls/SmartApprovalModal'
import { ConnectionAuthModal } from './components/Auth/ConnectionAuthModal'
import { useWebSocket } from './hooks/useWebSocket'
import { useVoice } from './hooks/useVoice'
import { useVegaStore, type WorkspaceTab } from './stores/vegaStore'
import { useSettingsStore } from './stores/settingsStore'
import {
  getApiBase,
  getAuthHeaders,
  getAuthToken,
  getRamPressureInfo,
  isCapacitorNative,
  notifyAuthRequired,
} from '@utils/api'
import {
  AgentTracePanel,
  ChatPanel,
  DeviceControlPanel,
  MemoryPanel,
  NotificationPanel,
  SecurityControlCenter,
  SystemPanel,
  TaskPanel,
  VisionPanel,
} from './components/Panels'
import './styles/globals.css'

type SettingsTab = 'general' | 'voice' | 'vision' | 'system' | 'inference' | 'automation' | 'about'

const WORKSPACE_TABS: ReadonlyArray<{
  id: WorkspaceTab
  label: string
  icon: typeof LayoutDashboard
}> = [
  { id: 'overview', label: 'Live Ops', icon: LayoutDashboard },
  { id: 'memory', label: 'Memory', icon: Brain },
  { id: 'agents', label: 'Agents & Traces', icon: Bot },
  { id: 'devices', label: 'Devices & Home', icon: Home },
  { id: 'security', label: 'Security & Privacy', icon: Shield },
]

class ErrorBoundary extends React.Component<
  { children: React.ReactNode; fallback?: React.ReactNode },
  { hasError: boolean; error: Error | null }
> {
  constructor(props: any) {
    super(props)
    this.state = { hasError: false, error: null }
  }
  static getDerivedStateFromError(error: Error) {
    return { hasError: true, error }
  }
  componentDidCatch(error: Error, errorInfo: any) {
    console.warn('ErrorBoundary caught error:', error, errorInfo)
  }
  render() {
    if (this.state.hasError) {
      return this.props.fallback || null
    }
    return this.props.children
  }
}

function App() {
  const { connect, disconnect, isConnected } = useWebSocket()
  const { startListening, stopListening, speak, cancelSpeech, isListening } = useVoice()
  const {
    setPanelOpen,
    openCommandPalette,
    closeCommandPalette,
    isCommandPaletteOpen,
    setTheme,
    activeWorkspaceTab,
    setActiveWorkspaceTab,
    backendStatus,
    setBackendStatus,
    activeModelTier,
    setActiveModelTier,
    systemMetrics,
    activeVisionSource,
    approvalQueue,
  } = useVegaStore((state) => ({
    setPanelOpen: state.setPanelOpen,
    openCommandPalette: state.openCommandPalette,
    closeCommandPalette: state.closeCommandPalette,
    isCommandPaletteOpen: state.isCommandPaletteOpen,
    setTheme: state.setTheme,
    activeWorkspaceTab: state.activeWorkspaceTab,
    setActiveWorkspaceTab: state.setActiveWorkspaceTab,
    backendStatus: state.backendStatus,
    setBackendStatus: state.setBackendStatus,
    activeModelTier: state.activeModelTier,
    setActiveModelTier: state.setActiveModelTier,
    systemMetrics: state.systemMetrics,
    activeVisionSource: state.activeVisionSource,
    approvalQueue: state.approvalQueue,
  }))
  const themeSetting = useSettingsStore((state) => state.settings.theme)
  const autoListen = useSettingsStore((state) => state.settings.autoListen ?? true)
  const updateSettings = useSettingsStore((state) => state.updateSettings)
  const mediaConsentMic = useVegaStore((state) => state.mediaConsent.microphone)
  const requestMediaConsent = useVegaStore((state) => state.requestMediaConsent)
  const [resolvedTheme, setResolvedTheme] = React.useState<'dark' | 'light'>('dark')
  const [settingsTab, setSettingsTab] = React.useState<SettingsTab>('general')
  const [authModalOpen, setAuthModalOpen] = React.useState(false)
  const [authReason, setAuthReason] = React.useState<string | undefined>(undefined)
  const [authEpoch, setAuthEpoch] = React.useState(0)
  const [hasAuthToken, setHasAuthToken] = React.useState(() => Boolean(getAuthToken()))

  React.useEffect(() => {
    if (isCapacitorNative() && !getApiBase()) {
      setAuthReason('Configure your PC backend URL and Access Key for mobile')
      setAuthModalOpen(true)
    }
    const onAuthRequired = (event: Event) => {
      const detail = (event as CustomEvent<{ reason?: string }>)?.detail
      if (detail?.reason) setAuthReason(detail.reason)
      setHasAuthToken(Boolean(getAuthToken()))
      setAuthModalOpen(true)
    }
    const onAuthUpdated = () => {
      setHasAuthToken(Boolean(getAuthToken()))
      setAuthEpoch((prev) => prev + 1)
    }
    window.addEventListener('jarvis:auth-required', onAuthRequired)
    window.addEventListener('jarvis:auth-updated', onAuthUpdated)
    return () => {
      window.removeEventListener('jarvis:auth-required', onAuthRequired)
      window.removeEventListener('jarvis:auth-updated', onAuthUpdated)
    }
  }, [])

  // Initialize WebSocket connection
  React.useEffect(() => {
    connect()
    return () => disconnect()
  }, [connect, disconnect])

  // Poll backend liveness and active model tier for accurate Online / Degraded / Offline status
  React.useEffect(() => {
    let cancelled = false

    const checkRuntimeHealth = async () => {
      const apiBase = getApiBase()
      let httpReachable = false

      try {
        const res = await fetch(`${apiBase}/health/live`)
        httpReachable = res.ok
      } catch {
        httpReachable = false
      }

      if (cancelled) return

      if (isConnected && httpReachable) {
        setBackendStatus('online')
      } else if (isConnected || httpReachable) {
        setBackendStatus('degraded')
      } else {
        setBackendStatus('offline')
      }

      if (httpReachable) {
        try {
          const provRes = await fetch(`${apiBase}/api/v1/inference/providers`, {
            headers: getAuthHeaders(),
          })
          if (provRes.ok && !cancelled) {
            const payload = (await provRes.json()) as {
              active_provider?: string
              providers?: Array<{ id?: string; name?: string; protocol?: string; is_active?: boolean; active?: boolean }>
            }
            const active = payload.providers?.find(
              (p) => p.is_active || p.active || p.id === payload.active_provider
            )
            if (active?.name || active?.protocol) {
              const isLocal =
                active.protocol === 'ollama' ||
                (active.id || '').toLowerCase().includes('local') ||
                (active.name || '').toLowerCase().includes('ollama')
              setActiveModelTier(isLocal ? 'Local 8GB' : String(active.name))
            }
          } else if (provRes.status === 401 && !cancelled) {
            notifyAuthRequired('Sign in to unlock JARVIS API & WebSocket')
          }
        } catch {
          // Optional authenticated probe; keep current model tier label
        }
      }
    }

    void checkRuntimeHealth()
    const timer = window.setInterval(() => {
      void checkRuntimeHealth()
    }, 15000)

    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [isConnected, setBackendStatus, setActiveModelTier, authEpoch])

  // Apply settings.theme ('dark' | 'light' | 'system') to document root & store
  React.useEffect(() => {
    const applyTheme = () => {
      const prefersDark =
        typeof window !== 'undefined' &&
        window.matchMedia &&
        window.matchMedia('(prefers-color-scheme: dark)').matches
      const next: 'dark' | 'light' =
        themeSetting === 'system' ? (prefersDark ? 'dark' : 'light') : themeSetting || 'dark'

      setResolvedTheme(next)
      setTheme(next)

      const root = document.documentElement
      root.classList.remove('dark', 'light')
      root.classList.add(next)
      root.setAttribute('data-theme', next)
      root.style.colorScheme = next
    }

    applyTheme()

    if (themeSetting === 'system' && window.matchMedia) {
      const media = window.matchMedia('(prefers-color-scheme: dark)')
      media.addEventListener('change', applyTheme)
      return () => media.removeEventListener('change', applyTheme)
    }
  }, [themeSetting, setTheme])

  // Global keyboard shortcuts (Ctrl+K for Command Palette, Ctrl+, for Settings)
  React.useEffect(() => {
    const onGlobalKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        if (isCommandPaletteOpen) {
          closeCommandPalette()
        } else {
          openCommandPalette()
        }
      } else if ((e.ctrlKey || e.metaKey) && e.key === ',') {
        e.preventDefault()
        setPanelOpen('settings', true)
      }
    }
    window.addEventListener('keydown', onGlobalKeyDown)
    return () => window.removeEventListener('keydown', onGlobalKeyDown)
  }, [isCommandPaletteOpen, openCommandPalette, closeCommandPalette, setPanelOpen])

  // Wire jarvis:* voice and settings custom events
  React.useEffect(() => {
    const onVoiceToggle = () => {
      if (useVegaStore.getState().isListening) {
        stopListening()
      } else {
        void startListening()
      }
    }
    const onVoiceStart = () => {
      void startListening()
    }
    const onVoiceStop = () => {
      stopListening()
      cancelSpeech()
    }
    const onVoiceSpeak = (event: Event) => {
      const text = (event as CustomEvent<{ text?: string }>).detail?.text
      if (text) {
        void speak(text)
      }
    }
    const onOpenSettingsTab = (event: Event) => {
      const tab = (event as CustomEvent<{ tab?: SettingsTab }>).detail?.tab
      if (tab) {
        setSettingsTab(tab)
      }
      setPanelOpen('settings', true)
    }

    window.addEventListener('jarvis:voice-toggle', onVoiceToggle)
    window.addEventListener('jarvis:voice-start', onVoiceStart)
    window.addEventListener('jarvis:voice-stop', onVoiceStop)
    window.addEventListener('jarvis:voice-speak', onVoiceSpeak)
    window.addEventListener('jarvis:open-settings-tab', onOpenSettingsTab)

    return () => {
      window.removeEventListener('jarvis:voice-toggle', onVoiceToggle)
      window.removeEventListener('jarvis:voice-start', onVoiceStart)
      window.removeEventListener('jarvis:voice-stop', onVoiceStop)
      window.removeEventListener('jarvis:voice-speak', onVoiceSpeak)
      window.removeEventListener('jarvis:open-settings-tab', onOpenSettingsTab)
    }
  }, [startListening, stopListening, cancelSpeech, speak, setPanelOpen])

  // Load persisted self-evolved UI theme / 3D hologram state & sync explicit mic allow policy
  React.useEffect(() => {
    let active = true
    const syncEvolutionUi = async () => {
      try {
        const res = await fetch(`${getApiBase()}/api/v1/evolution/ui`, { headers: getAuthHeaders() })
        if (res.ok) {
          const body = await res.json()
          if (active && body?.ui_state) {
            useVegaStore.getState().setUiTheme(body.ui_state)
          }
        }
      } catch {
        // Ignore transient offline startup
      }
      try {
        const secRes = await fetch(`${getApiBase()}/api/v1/security/status`, { headers: getAuthHeaders() })
        if (secRes.ok) {
          const secBody = await secRes.json()
          const micRule = Array.isArray(secBody?.permissions)
            ? secBody.permissions.find((r: any) => r?.category === 'microphone')
            : null
          if (
            active &&
            micRule &&
            (micRule.decision === 'allow' || micRule.decision === 'allow_session' || micRule.decision === 'allow_timed')
          ) {
            useVegaStore.getState().grantMediaConsent('microphone')
          }
        }
      } catch {
        // Ignore transient offline startup
      }
    }
    void syncEvolutionUi()
    return () => {
      active = false
    }
  }, [authEpoch])

  const handleVoiceToggle = () => {
    if (isListening) {
      stopListening()
    } else {
      void startListening()
    }
  }

  const canvasBg = resolvedTheme === 'light' ? '#dfe8f2' : '#0a0a0f'
  const ramPressure = getRamPressureInfo(systemMetrics?.memory_percent)

  const healthBadgeConfig =
    backendStatus === 'online'
      ? {
          label: `Online (${activeModelTier})`,
          dot: 'bg-vega-green shadow-[0_0_8px_rgba(0,255,136,0.75)]',
          pill: 'border-vega-green/40 bg-vega-green/10 text-vega-green',
        }
      : backendStatus === 'degraded'
        ? {
            label: `Degraded (${activeModelTier})`,
            dot: 'bg-vega-amber shadow-[0_0_8px_rgba(255,170,0,0.75)]',
            pill: 'border-vega-amber/40 bg-vega-amber/10 text-vega-amber',
          }
        : {
            label: 'Offline',
            dot: 'bg-vega-red shadow-[0_0_8px_rgba(255,51,51,0.75)]',
            pill: 'border-vega-red/40 bg-vega-red/10 text-vega-red',
          }

  return (
    <ErrorBoundary fallback={<div className="p-8 text-red-400 font-mono">App failed to load. Check console.</div>}>
      <div
        data-theme={resolvedTheme}
        className={`grid-bg min-h-screen lg:h-screen flex flex-col relative overflow-x-hidden lg:overflow-hidden ${
          resolvedTheme === 'light' ? 'bg-slate-900/95' : 'bg-[#0a0a0f]'
        }`}
      >
        {/* Scanline overlay */}
        <div className="scanlines" aria-hidden="true" />

        {/* 3D HUD Canvas */}
        <div className="fixed inset-0 z-10 pointer-events-none">
          <ErrorBoundary>
            <Canvas
              camera={{ position: [0, 0, 5], fov: 60 }}
              gl={{ antialias: true, alpha: true, preserveDrawingBuffer: false }}
              style={{ width: '100%', height: '100%' }}
            >
              <color attach="background" args={[canvasBg]} />
              <fog attach="fog" args={[canvasBg, 1, 100]} />
              <HolographicHUD />
            </Canvas>
          </ErrorBoundary>
        </div>

        {/* Top Header Bar (non-overlapping on all viewport widths) */}
        <header className="relative z-30 flex flex-wrap items-center justify-between gap-2 px-4 md:px-6 pt-3 pb-1.5 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="w-2.5 h-2.5 rounded-full bg-vega-accent shadow-glow shrink-0" />
            <h1 className="font-orbitron text-sm md:text-base font-bold tracking-widest text-white truncate">
              JARVIS OMEGA
            </h1>
          </div>

          {/* Live Status, RAM Pressure & Active Recording Badges */}
          <div className="flex flex-wrap items-center gap-2">
            {/* Active Recording Indicators */}
            {isListening && (
              <div
                className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-vega-red/60 bg-vega-red/20 text-xs font-mono text-vega-red shadow-[0_0_14px_rgba(255,51,51,0.35)] animate-pulse"
                role="status"
                aria-label="Microphone recording active"
              >
                <span className="w-2 h-2 rounded-full bg-vega-red animate-ping" />
                <Mic className="w-3.5 h-3.5" />
                <span>MIC ACTIVE</span>
              </div>
            )}
            {activeVisionSource === 'webcam' && (
              <div
                className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-vega-red/60 bg-vega-red/20 text-xs font-mono text-vega-red shadow-[0_0_14px_rgba(255,51,51,0.35)] animate-pulse"
                role="status"
                aria-label="Webcam capture active"
              >
                <span className="w-2 h-2 rounded-full bg-vega-red animate-ping" />
                <Camera className="w-3.5 h-3.5" />
                <span>CAM ACTIVE</span>
              </div>
            )}
            {activeVisionSource === 'screen' && (
              <div
                className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-vega-amber/60 bg-vega-amber/20 text-xs font-mono text-vega-amber shadow-[0_0_14px_rgba(255,170,0,0.3)] animate-pulse"
                role="status"
                aria-label="Screen share active"
              >
                <span className="w-2 h-2 rounded-full bg-vega-amber animate-ping" />
                <Monitor className="w-3.5 h-3.5" />
                <span>SCREEN SHARE</span>
              </div>
            )}

            {/* RAM Pressure Badge */}
            <button
              type="button"
              onClick={() => setActiveWorkspaceTab('overview')}
              className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-mono transition-colors ${
                systemMetrics
                  ? ramPressure.badgeClass
                  : 'border-vega-border bg-vega-panel/60 text-vega-accent/65'
              }`}
              title={systemMetrics ? ramPressure.summary : 'Waiting for system telemetry'}
            >
              <Activity className="w-3.5 h-3.5" />
              <span>{systemMetrics ? ramPressure.label : 'RAM · STANDBY'}</span>
            </button>

            <button
              onClick={() => openCommandPalette()}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg glass-panel text-xs font-mono text-vega-accent/80 hover:text-vega-accent transition-all"
              title="Command Palette (Ctrl+K)"
            >
              <CommandIcon className="w-3.5 h-3.5" />
              <span>Ctrl+K</span>
            </button>
            <button
              onClick={() => {
                setAuthReason(undefined)
                setAuthModalOpen(true)
              }}
              className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-mono transition-all ${
                hasAuthToken
                  ? 'glass-panel border-vega-border text-vega-accent/80 hover:text-vega-accent'
                  : 'border-vega-amber/60 bg-vega-amber/15 text-vega-amber hover:bg-vega-amber/25'
              }`}
              title="Server Connection & Access Key"
              aria-label="Open Server Authentication"
            >
              <KeyRound className="w-3.5 h-3.5" />
              <span>{hasAuthToken ? 'Server' : 'Unlock'}</span>
            </button>
            <button
              onClick={() => setPanelOpen('settings', true)}
              className="p-1.5 rounded-lg glass-panel text-vega-accent/80 hover:text-vega-accent transition-all"
              title="Settings (Ctrl+,)"
              aria-label="Open Settings"
            >
              <SettingsIcon className="w-4 h-4" />
            </button>

            {/* Online / Offline / Degraded + Active Model Tier */}
            <div
              className={`flex items-center gap-2 px-3 py-1 rounded-lg border text-xs font-mono transition-all duration-300 ${healthBadgeConfig.pill}`}
              role="status"
              aria-label={`Backend status: ${healthBadgeConfig.label}`}
            >
              <span className={`w-2 h-2 rounded-full ${healthBadgeConfig.dot}`} />
              <span>{healthBadgeConfig.label}</span>
            </div>
          </div>
        </header>

        {/* Workspace Tab Navigation */}
        <nav
          aria-label="Workspace Views"
          className="relative z-30 flex items-center gap-2 px-4 md:px-6 pb-2.5 shrink-0 overflow-x-auto"
        >
          {WORKSPACE_TABS.map((tab) => {
            const Icon = tab.icon
            const isActive = activeWorkspaceTab === tab.id
            const showApprovalCount = (tab.id === 'agents' || tab.id === 'security') && approvalQueue.length > 0
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveWorkspaceTab(tab.id)}
                className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium border whitespace-nowrap transition-all ${
                  isActive
                    ? 'bg-vega-accent/20 border-vega-accent/50 text-white shadow-glow'
                    : 'glass-panel border-vega-border/70 text-vega-accent/70 hover:text-white hover:border-vega-accent/35'
                }`}
                aria-current={isActive ? 'page' : undefined}
              >
                <Icon className="w-3.5 h-3.5 text-vega-accent" />
                <span>{tab.label}</span>
                {showApprovalCount && (
                  <span className="px-1.5 py-0.2 rounded-full bg-vega-amber/25 border border-vega-amber/50 text-[10px] font-mono text-vega-amber">
                    {approvalQueue.length}
                  </span>
                )}
              </button>
            )
          })}
        </nav>

        {/* Responsive Workspace Panels */}
        <div className="relative z-20 flex-1 min-h-0 flex flex-col lg:flex-row gap-4 px-4 md:px-6 pb-24 lg:pb-20 overflow-y-auto lg:overflow-hidden">
          {activeWorkspaceTab === 'overview' && (
            <>
              {/* Left Sidebar */}
              <aside className="flex flex-col gap-4 w-full lg:w-72 xl:w-80 shrink-0 lg:min-h-0 lg:overflow-y-auto">
                <div className="min-h-[260px] lg:flex-1 lg:min-h-0">
                  <SystemPanel />
                </div>
                <div className="min-h-[260px] lg:flex-1 lg:min-h-0">
                  <VisionPanel />
                </div>
              </aside>

              {/* Main Chat Area */}
              <main className="flex-1 flex flex-col min-w-0 min-h-[420px] lg:min-h-0 order-first lg:order-none">
                <ChatPanel />
              </main>

              {/* Right Sidebar */}
              <aside className="flex flex-col gap-4 w-full lg:w-72 xl:w-80 shrink-0 lg:min-h-0 lg:overflow-y-auto">
                <div className="min-h-[240px] lg:flex-1 lg:min-h-0">
                  <TaskPanel />
                </div>
                <div className="min-h-[240px] lg:flex-1 lg:min-h-0">
                  <NotificationPanel />
                </div>
              </aside>
            </>
          )}

          {activeWorkspaceTab === 'memory' && (
            <main className="flex-1 flex flex-col min-w-0 min-h-[460px] lg:min-h-0 max-w-7xl w-full mx-auto">
              <MemoryPanel />
            </main>
          )}

          {activeWorkspaceTab === 'agents' && (
            <main className="flex-1 flex flex-col min-w-0 min-h-[460px] lg:min-h-0 max-w-7xl w-full mx-auto">
              <AgentTracePanel />
            </main>
          )}

          {activeWorkspaceTab === 'devices' && (
            <main className="flex-1 flex flex-col min-w-0 min-h-[460px] lg:min-h-0 max-w-7xl w-full mx-auto">
              <DeviceControlPanel />
            </main>
          )}

          {activeWorkspaceTab === 'security' && (
            <main className="flex-1 flex flex-col min-w-0 min-h-[460px] lg:min-h-0 max-w-7xl w-full mx-auto">
              <SecurityControlCenter />
            </main>
          )}
        </div>

        {/* Bottom Voice Dock */}
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 flex items-center gap-3 z-30 pointer-events-none">
          <div className="pointer-events-auto">
            <VoiceButton onClick={handleVoiceToggle} />
          </div>
          <button
            type="button"
            onClick={() => {
              const next = !autoListen
              updateSettings({ autoListen: next })
              if (next) {
                if (mediaConsentMic) {
                  window.dispatchEvent(new CustomEvent('jarvis:voice-start'))
                } else {
                  requestMediaConsent('microphone')
                }
              } else {
                stopListening()
              }
            }}
            className={`pointer-events-auto px-2.5 py-1.5 rounded-xl border text-[11px] font-mono transition-all ${
              autoListen && mediaConsentMic
                ? 'border-vega-green/60 bg-vega-green/15 text-vega-green shadow-[0_0_12px_rgba(0,255,136,0.25)]'
                : autoListen
                  ? 'border-vega-amber/50 bg-vega-amber/15 text-vega-amber'
                  : 'glass-panel border-vega-border text-vega-accent/70 hover:text-white'
            }`}
            title={
              autoListen
                ? mediaConsentMic
                  ? 'Auto Voice Active — click to disable hands-free mode'
                  : 'Auto Voice armed — click to grant microphone permission'
                : 'Enable Auto Hands-Free Voice'
            }
          >
            {autoListen ? (mediaConsentMic ? 'AUTO: ON' : 'AUTO: ARM') : 'AUTO: OFF'}
          </button>
        </div>

        {/* Modals */}
        <CommandPalette />
        <SettingsModal initialTab={settingsTab} />
        <MediaConsentModal />
        <SmartApprovalModal />
        <ConnectionAuthModal
          open={authModalOpen}
          reason={authReason}
          onClose={() => setAuthModalOpen(false)}
        />
      </div>
    </ErrorBoundary>
  )
}

export default App
