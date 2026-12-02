import React from 'react'
import { Canvas } from '@react-three/fiber'
import { Settings as SettingsIcon, Command as CommandIcon } from 'lucide-react'
import { HolographicHUD } from './components/HUD/HolographicHUD'
import { VoiceButton } from './components/Controls/VoiceButton'
import { CommandPalette } from './components/Controls/CommandPalette'
import { SettingsModal } from './components/Controls/SettingsModal'
import { useWebSocket } from './hooks/useWebSocket'
import { useVoice } from './hooks/useVoice'
import { useVegaStore } from './stores/vegaStore'
import { useSettingsStore } from './stores/settingsStore'
import { SystemPanel, VisionPanel, ChatPanel, TaskPanel, NotificationPanel } from './components/Panels'
import './styles/globals.css'

type SettingsTab = 'general' | 'voice' | 'vision' | 'system' | 'inference' | 'automation' | 'about'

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
  } = useVegaStore((state) => ({
    setPanelOpen: state.setPanelOpen,
    openCommandPalette: state.openCommandPalette,
    closeCommandPalette: state.closeCommandPalette,
    isCommandPaletteOpen: state.isCommandPaletteOpen,
    setTheme: state.setTheme,
  }))
  const themeSetting = useSettingsStore((state) => state.settings.theme)
  const [resolvedTheme, setResolvedTheme] = React.useState<'dark' | 'light'>('dark')
  const [settingsTab, setSettingsTab] = React.useState<SettingsTab>('general')

  // Initialize WebSocket connection
  React.useEffect(() => {
    connect()
    return () => disconnect()
  }, [connect, disconnect])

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

  const handleVoiceToggle = () => {
    if (isListening) {
      stopListening()
    } else {
      void startListening()
    }
  }

  const canvasBg = resolvedTheme === 'light' ? '#dfe8f2' : '#0a0a0f'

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
        <header className="relative z-30 flex flex-wrap items-center justify-between gap-2 px-4 md:px-6 pt-3 pb-2 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="w-2.5 h-2.5 rounded-full bg-vega-accent shadow-glow shrink-0" />
            <h1 className="font-orbitron text-sm md:text-base font-bold tracking-widest text-white truncate">
              JARVIS OMEGA
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => openCommandPalette()}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg glass-panel text-xs font-mono text-vega-accent/80 hover:text-vega-accent transition-all"
              title="Command Palette (Ctrl+K)"
            >
              <CommandIcon className="w-3.5 h-3.5" />
              <span>Ctrl+K</span>
            </button>
            <button
              onClick={() => setPanelOpen('settings', true)}
              className="p-1.5 rounded-lg glass-panel text-vega-accent/80 hover:text-vega-accent transition-all"
              title="Settings (Ctrl+,)"
              aria-label="Open Settings"
            >
              <SettingsIcon className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg glass-panel transition-all duration-300">
              <span className={`status-dot ${isConnected ? 'status-online' : 'status-offline'}`} />
              <span className="text-xs font-mono text-vega-accent/80">
                {isConnected ? 'CONNECTED' : 'DISCONNECTED'}
              </span>
            </div>
          </div>
        </header>

        {/* Responsive Workspace Panels */}
        <div className="relative z-20 flex-1 min-h-0 flex flex-col lg:flex-row gap-4 px-4 md:px-6 pb-24 lg:pb-20 overflow-y-auto lg:overflow-hidden">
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
        </div>

        {/* Bottom Voice Dock */}
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 flex items-center gap-4 z-30 pointer-events-none">
          <div className="pointer-events-auto">
            <VoiceButton onClick={handleVoiceToggle} />
          </div>
        </div>

        {/* Modals */}
        <CommandPalette />
        <SettingsModal initialTab={settingsTab} />
      </div>
    </ErrorBoundary>
  )
}

export default App
