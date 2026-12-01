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
import { SystemPanel, VisionPanel, ChatPanel, TaskPanel, NotificationPanel } from './components/Panels'
import './styles/globals.css'

class ErrorBoundary extends React.Component<{ children: React.ReactNode; fallback?: React.ReactNode }, { hasError: boolean; error: Error | null }> {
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
  const { startListening, stopListening, isListening } = useVoice()
  const { setPanelOpen, openCommandPalette, closeCommandPalette, isCommandPaletteOpen } = useVegaStore((state) => ({
    setPanelOpen: state.setPanelOpen,
    openCommandPalette: state.openCommandPalette,
    closeCommandPalette: state.closeCommandPalette,
    isCommandPaletteOpen: state.isCommandPaletteOpen,
  }))

  // Initialize WebSocket connection
  React.useEffect(() => {
    connect()
    return () => disconnect()
  }, [connect, disconnect])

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

  const handleVoiceToggle = () => {
    if (isListening) {
      stopListening()
    } else {
      startListening()
    }
  }

  return (
    <ErrorBoundary fallback={<div className="p-8 text-red-400 font-mono">App failed to load. Check console.</div>}>
      <div className="vega-bg grid-bg min-h-screen relative overflow-hidden">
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
              <color attach="background" args={['#0a0a0f']} />
              <fog attach="fog" args={['#0a0a0f', 1, 100]} />
              <HolographicHUD />
            </Canvas>
          </ErrorBoundary>
        </div>

      {/* UI Overlay Panels */}
      <div className="fixed inset-0 z-20 pointer-events-auto p-4 md:p-6 lg:p-8">
        <div className="flex h-full w-full gap-4">
          {/* Left Sidebar */}
          <aside className="flex flex-col gap-4 w-full md:w-72 lg:w-80 shrink-0">
            <SystemPanel />
            <VisionPanel />
          </aside>

          {/* Main Chat Area */}
          <main className="flex-1 flex flex-col min-w-0">
            <ChatPanel />
          </main>

          {/* Right Sidebar */}
          <aside className="flex flex-col gap-4 w-full md:w-72 lg:w-80 shrink-0">
            <TaskPanel />
            <NotificationPanel />
          </aside>
        </div>

        {/* Bottom Controls */}
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 flex items-center gap-4 z-30">
          <VoiceButton onClick={handleVoiceToggle} />
          <CommandPalette />
        </div>
      </div>

      {/* Modals */}
      <SettingsModal />

      {/* Connection Status & Quick Actions */}
      <div className="fixed top-4 right-4 z-40 flex items-center gap-2">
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
    </div>
  </ErrorBoundary>
  )
}

export default App