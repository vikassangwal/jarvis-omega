import { useState, useEffect, useCallback, useMemo } from 'react'
import {
  Camera,
  Home,
  Laptop,
  Lightbulb,
  Lock,
  Mic,
  Monitor,
  RefreshCw,
  ShieldAlert,
  Smartphone,
  Sparkles,
  Thermometer,
  Unlock,
  Volume2,
  Wifi,
  WifiOff,
} from 'lucide-react'
import { useVegaStore } from '@stores/vegaStore'
import { apiFetchJson } from '@utils/api'

interface EnumeratedDeviceItem {
  deviceId: string
  kind: MediaDeviceKind
  label: string
}

interface PairedDeviceNode {
  id: string
  name: string
  kind: string
  online: boolean
  platform?: string
  lastSeen?: string
}

interface DemoLightState {
  id: string
  name: string
  room: string
  on: boolean
  brightness: number
}

interface DemoLockState {
  id: string
  name: string
  locked: boolean
}

const DEMO_SCENES = [
  { id: 'focus', label: 'Focus Mode', detail: 'Desk 80% · 21°C · Locks armed' },
  { id: 'relax', label: 'Evening Relax', detail: 'Warm 35% · 22°C' },
  { id: 'lockdown', label: 'Night Lockdown', detail: 'Lights off · All locks secured' },
  { id: 'morning', label: 'Morning Brief', detail: 'Lights 70% · 21°C' },
] as const

function detectClientPlatform(): { label: string; isDesktop: boolean; isMobile: boolean } {
  if (typeof window === 'undefined') {
    return { label: 'Headless / Test Runtime', isDesktop: false, isMobile: false }
  }
  const win = window as unknown as {
    __TAURI__?: unknown
    __TAURI_INTERNALS__?: unknown
    Capacitor?: unknown
  }
  if (win.__TAURI__ || win.__TAURI_INTERNALS__) {
    return { label: 'Tauri Desktop Node', isDesktop: true, isMobile: false }
  }
  if (win.Capacitor || /Android|iPhone|iPad|Mobile/i.test(navigator.userAgent)) {
    return { label: 'Mobile Companion', isDesktop: false, isMobile: true }
  }
  return { label: 'Web Browser Client', isDesktop: true, isMobile: false }
}

/**
 * Displays local audio/video device selectors, paired desktop/mobile node status,
 * and smart-home control cards with explicit Demo Mode vs Live Bridge honesty.
 */
export function DeviceControlPanel() {
  const {
    selectedAudioInputId,
    setSelectedAudioInputId,
    mediaConsent,
    requestMediaConsent,
    revokeMediaConsent,
    isListening,
    activeVisionSource,
    isConnected,
    backendStatus,
    activeModelTier,
  } = useVegaStore((state) => ({
    selectedAudioInputId: state.selectedAudioInputId,
    setSelectedAudioInputId: state.setSelectedAudioInputId,
    mediaConsent: state.mediaConsent,
    requestMediaConsent: state.requestMediaConsent,
    revokeMediaConsent: state.revokeMediaConsent,
    isListening: state.isListening,
    activeVisionSource: state.activeVisionSource,
    isConnected: state.isConnected,
    backendStatus: state.backendStatus,
    activeModelTier: state.activeModelTier,
  }))

  const [mediaDevices, setMediaDevices] = useState<EnumeratedDeviceItem[]>([])
  const [mediaScanError, setMediaScanError] = useState<string | null>(null)
  const [scanningMedia, setScanningMedia] = useState(false)

  const [pairedNodes, setPairedNodes] = useState<PairedDeviceNode[]>([])
  const [bridgeConfigured, setBridgeConfigured] = useState(false)
  const [bridgeName, setBridgeName] = useState<string | null>(null)
  const [bridgeNotice, setBridgeNotice] = useState<string | null>(null)
  const [browserOnline, setBrowserOnline] = useState<boolean>(() =>
    typeof navigator !== 'undefined' ? navigator.onLine : true
  )

  // Local preview smart-home state (clearly marked Demo Mode unless live bridge is configured)
  const [lights, setLights] = useState<DemoLightState[]>([
    { id: 'light-living', name: 'Main Ceiling', room: 'Living Room', on: false, brightness: 75 },
    { id: 'light-desk', name: 'Workstation Bias', room: 'Studio Desk', on: true, brightness: 60 },
  ])
  const [thermostatTemp, setThermostatTemp] = useState<number>(21)
  const [thermostatMode, setThermostatMode] = useState<'auto' | 'cool' | 'heat' | 'eco'>('auto')
  const [locks, setLocks] = useState<DemoLockState[]>([
    { id: 'lock-front', name: 'Front Entry', locked: true },
    { id: 'lock-lab', name: 'Lab Vault', locked: true },
  ])
  const [activeScene, setActiveScene] = useState<string>('focus')

  const clientInfo = useMemo(() => detectClientPlatform(), [])

  const scanLocalMediaDevices = useCallback(async () => {
    if (
      typeof navigator === 'undefined' ||
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.enumerateDevices !== 'function'
    ) {
      setMediaScanError('Media device enumeration is unavailable in this runtime.')
      return
    }
    setScanningMedia(true)
    setMediaScanError(null)
    try {
      const list = await navigator.mediaDevices.enumerateDevices()
      let micIndex = 0
      let camIndex = 0
      let spkIndex = 0
      const normalized: EnumeratedDeviceItem[] = list.map((dev) => {
        let fallbackLabel = 'Audio/Video Device'
        if (dev.kind === 'audioinput') {
          micIndex += 1
          fallbackLabel = `Microphone ${micIndex}`
        } else if (dev.kind === 'videoinput') {
          camIndex += 1
          fallbackLabel = `Camera ${camIndex}`
        } else if (dev.kind === 'audiooutput') {
          spkIndex += 1
          fallbackLabel = `Speaker ${spkIndex}`
        }
        return {
          deviceId: dev.deviceId || `${dev.kind}-${micIndex + camIndex + spkIndex}`,
          kind: dev.kind,
          label: dev.label?.trim() || fallbackLabel,
        }
      })
      setMediaDevices(normalized)
    } catch (err) {
      setMediaScanError(err instanceof Error ? err.message : 'Failed to enumerate media devices.')
    } finally {
      setScanningMedia(false)
    }
  }, [])

  const fetchPairedDevices = useCallback(async () => {
    try {
      const data = await apiFetchJson<Record<string, unknown>>('/api/v1/devices')
      const rawDevices = Array.isArray(data)
        ? data
        : Array.isArray(data?.devices)
          ? data.devices
          : []
      const parsed: PairedDeviceNode[] = rawDevices
        .filter((d): d is Record<string, unknown> => Boolean(d && typeof d === 'object'))
        .map((d, idx) => ({
          id: String(d.id || d.device_id || `device-${idx}`),
          name: String(d.name || d.label || `Device ${idx + 1}`),
          kind: String(d.kind || d.type || 'node'),
          online: d.online !== undefined ? Boolean(d.online) : d.status === 'online',
          platform: d.platform ? String(d.platform) : undefined,
          lastSeen: d.last_seen ? String(d.last_seen) : undefined,
        }))

      const smartHomeList = parsed.filter((d) =>
        ['light', 'thermostat', 'lock', 'switch', 'smart_home', 'bridge'].includes(
          d.kind.toLowerCase()
        )
      )
      const smartHomeMeta =
        !Array.isArray(data) &&
        data?.smart_home_bridge &&
        typeof data.smart_home_bridge === 'object'
          ? (data.smart_home_bridge as Record<string, unknown>)
          : null
      const explicitBridge = Boolean(
        !Array.isArray(data) &&
          (data?.bridge_configured === true || smartHomeMeta?.configured === true)
      )

      setPairedNodes(parsed)
      setBridgeConfigured(explicitBridge || smartHomeList.length > 0)
      setBridgeName(
        !Array.isArray(data) && data?.bridge_name ? String(data.bridge_name) : null
      )
      setBridgeNotice(null)
    } catch {
      setPairedNodes([])
      setBridgeConfigured(false)
      setBridgeName(null)
    }
  }, [])

  useEffect(() => {
    void scanLocalMediaDevices()
    void fetchPairedDevices()

    const onOnline = () => setBrowserOnline(true)
    const onOffline = () => setBrowserOnline(false)
    window.addEventListener('online', onOnline)
    window.addEventListener('offline', onOffline)

    const md = typeof navigator !== 'undefined' ? navigator.mediaDevices : undefined
    const onDeviceChange = () => void scanLocalMediaDevices()
    if (md && typeof md.addEventListener === 'function') {
      md.addEventListener('devicechange', onDeviceChange)
    }

    return () => {
      window.removeEventListener('online', onOnline)
      window.removeEventListener('offline', onOffline)
      if (md && typeof md.removeEventListener === 'function') {
        md.removeEventListener('devicechange', onDeviceChange)
      }
    }
  }, [scanLocalMediaDevices, fetchPairedDevices])

  const audioInputs = useMemo(
    () => mediaDevices.filter((d) => d.kind === 'audioinput'),
    [mediaDevices]
  )
  const videoInputs = useMemo(
    () => mediaDevices.filter((d) => d.kind === 'videoinput'),
    [mediaDevices]
  )
  const audioOutputs = useMemo(
    () => mediaDevices.filter((d) => d.kind === 'audiooutput'),
    [mediaDevices]
  )

  const sendBridgeCommand = async (target: string, action: string, value?: unknown) => {
    if (!bridgeConfigured) {
      setBridgeNotice(
        `Demo preview updated (${target}: ${action}). Configure a smart-home bridge via /api/v1/devices for real hardware control.`
      )
      return
    }
    try {
      await apiFetchJson('/api/v1/devices/command', {
        method: 'POST',
        body: JSON.stringify({ target, action, value }),
      })
      setBridgeNotice(`Sent command ${action} to ${target}.`)
    } catch (err) {
      setBridgeNotice(
        err instanceof Error ? err.message : `Failed to send ${action} command to ${target}.`
      )
    }
  }

  const toggleLight = (id: string) => {
    setLights((prev) =>
      prev.map((item) => {
        if (item.id !== id) return item
        const nextOn = !item.on
        void sendBridgeCommand(item.name, nextOn ? 'turn_on' : 'turn_off')
        return { ...item, on: nextOn }
      })
    )
  }

  const setLightBrightness = (id: string, brightness: number) => {
    setLights((prev) =>
      prev.map((item) => (item.id === id ? { ...item, brightness, on: brightness > 0 } : item))
    )
    void sendBridgeCommand(id, 'set_brightness', brightness)
  }

  const adjustTemp = (delta: number) => {
    setThermostatTemp((prev) => {
      const next = Math.max(15, Math.min(30, prev + delta))
      void sendBridgeCommand('Thermostat', 'set_temperature', next)
      return next
    })
  }

  const toggleLock = (id: string) => {
    setLocks((prev) =>
      prev.map((item) => {
        if (item.id !== id) return item
        const nextLocked = !item.locked
        void sendBridgeCommand(item.name, nextLocked ? 'lock' : 'unlock')
        return { ...item, locked: nextLocked }
      })
    )
  }

  const applyScene = (sceneId: string) => {
    setActiveScene(sceneId)
    if (sceneId === 'lockdown') {
      setLights((prev) => prev.map((l) => ({ ...l, on: false })))
      setLocks((prev) => prev.map((l) => ({ ...l, locked: true })))
    } else if (sceneId === 'focus') {
      setLights((prev) =>
        prev.map((l) =>
          l.id === 'light-desk' ? { ...l, on: true, brightness: 80 } : { ...l, on: false }
        )
      )
      setThermostatTemp(21)
    } else if (sceneId === 'relax') {
      setLights((prev) => prev.map((l) => ({ ...l, on: true, brightness: 35 })))
      setThermostatTemp(22)
    } else if (sceneId === 'morning') {
      setLights((prev) => prev.map((l) => ({ ...l, on: true, brightness: 70 })))
      setThermostatTemp(21)
    }
    void sendBridgeCommand('Scene', 'activate', sceneId)
  }

  return (
    <div className="flex flex-col h-full glass-panel overflow-hidden">
      {/* Header */}
      <div className="panel-header flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-vega-accent/20">
            <Home className="w-5 h-5 text-vega-accent" />
          </div>
          <div>
            <h3 className="panel-title">Devices &amp; Smart Home</h3>
            <p className="text-xs text-vega-accent/60">
              Local A/V peripherals, paired nodes &amp; home automation
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`px-2.5 py-1 rounded-full border text-[11px] font-mono ${
              bridgeConfigured
                ? 'bg-vega-green/15 border-vega-green/40 text-vega-green'
                : 'bg-vega-amber/15 border-vega-amber/40 text-vega-amber'
            }`}
          >
            {bridgeConfigured
              ? `Live Bridge${bridgeName ? `: ${bridgeName}` : ''}`
              : 'Bridge Unconfigured — Demo Mode'}
          </span>
          <button
            type="button"
            onClick={() => {
              void scanLocalMediaDevices()
              void fetchPairedDevices()
            }}
            disabled={scanningMedia}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-vega-border text-xs text-vega-accent/80 hover:text-white hover:border-vega-accent disabled:opacity-50 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${scanningMedia ? 'animate-spin' : ''}`} />
            <span>Scan Devices</span>
          </button>
        </div>
      </div>

      {/* Body */}
      <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-4">
        {/* Top Row: Audio/Video Peripherals + Desktop/Mobile Node Status */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {/* Audio/Video Device Selector */}
          <section className="rounded-xl bg-vega-bg/45 border border-vega-border p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Mic className="w-4 h-4 text-vega-accent" />
                <h4 className="text-xs font-orbitron uppercase tracking-wider text-white">
                  Local Audio &amp; Video Devices
                </h4>
              </div>
              <span className="text-[11px] font-mono text-vega-accent/60">
                {audioInputs.length} mic · {videoInputs.length} cam · {audioOutputs.length} out
              </span>
            </div>

            {/* Microphone Selector */}
            <div className="space-y-1.5">
              <label
                htmlFor="device-panel-mic-select"
                className="block text-[11px] font-mono uppercase tracking-wider text-vega-accent/70"
              >
                Preferred Microphone Input
              </label>
              <select
                id="device-panel-mic-select"
                value={selectedAudioInputId}
                onChange={(e) => setSelectedAudioInputId(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-vega-bg border border-vega-border text-xs text-white focus:outline-none focus:border-vega-accent"
              >
                <option value="default">System Default Microphone</option>
                {audioInputs
                  .filter((d) => d.deviceId !== 'default')
                  .map((device) => (
                    <option key={device.deviceId} value={device.deviceId}>
                      {device.label}
                    </option>
                  ))}
              </select>
            </div>

            {mediaScanError && (
              <p className="text-xs text-vega-amber bg-vega-amber/10 border border-vega-amber/30 rounded-lg px-2.5 py-1.5">
                {mediaScanError}
              </p>
            )}

            {/* Detected Cameras & Outputs */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
              <div className="p-2.5 rounded-lg bg-vega-panel/70 border border-vega-border/70 space-y-1">
                <div className="flex items-center gap-1.5 text-[11px] font-mono text-vega-accent/70">
                  <Camera className="w-3.5 h-3.5" />
                  <span>Cameras ({videoInputs.length})</span>
                </div>
                {videoInputs.length === 0 ? (
                  <p className="text-[11px] text-vega-accent/50">No cameras detected</p>
                ) : (
                  <ul className="space-y-0.5 text-[11px] text-white/85">
                    {videoInputs.slice(0, 3).map((cam) => (
                      <li key={cam.deviceId} className="truncate">
                        • {cam.label}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="p-2.5 rounded-lg bg-vega-panel/70 border border-vega-border/70 space-y-1">
                <div className="flex items-center gap-1.5 text-[11px] font-mono text-vega-accent/70">
                  <Volume2 className="w-3.5 h-3.5" />
                  <span>Audio Outputs ({audioOutputs.length})</span>
                </div>
                {audioOutputs.length === 0 ? (
                  <p className="text-[11px] text-vega-accent/50">Default system output</p>
                ) : (
                  <ul className="space-y-0.5 text-[11px] text-white/85">
                    {audioOutputs.slice(0, 3).map((spk) => (
                      <li key={spk.deviceId} className="truncate">
                        • {spk.label}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>

            {/* Hardware Consent & Capture State */}
            <div className="pt-1 flex flex-wrap items-center gap-2">
              {(
                [
                  {
                    kind: 'microphone' as const,
                    label: 'Microphone',
                    active: isListening,
                    icon: Mic,
                  },
                  {
                    kind: 'webcam' as const,
                    label: 'Webcam',
                    active: activeVisionSource === 'webcam',
                    icon: Camera,
                  },
                  {
                    kind: 'screen' as const,
                    label: 'Screen Share',
                    active: activeVisionSource === 'screen',
                    icon: Monitor,
                  },
                ] as const
              ).map(({ kind, label, active, icon: Icon }) => {
                const granted = mediaConsent[kind]
                return (
                  <button
                    key={kind}
                    type="button"
                    onClick={() =>
                      granted ? revokeMediaConsent(kind) : requestMediaConsent(kind)
                    }
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-mono transition-colors ${
                      active
                        ? 'bg-vega-red/20 border-vega-red/50 text-vega-red'
                        : granted
                          ? 'bg-vega-green/15 border-vega-green/35 text-vega-green'
                          : 'bg-vega-panel border-vega-border text-vega-accent/70 hover:text-white'
                    }`}
                  >
                    <Icon className="w-3 h-3" />
                    <span>
                      {label}: {active ? 'LIVE' : granted ? 'Allowed' : 'Locked'}
                    </span>
                  </button>
                )
              })}
            </div>
          </section>

          {/* Local & Paired Desktop / Mobile Status */}
          <section className="rounded-xl bg-vega-bg/45 border border-vega-border p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                {clientInfo.isMobile ? (
                  <Smartphone className="w-4 h-4 text-vega-accent" />
                ) : (
                  <Laptop className="w-4 h-4 text-vega-accent" />
                )}
                <h4 className="text-xs font-orbitron uppercase tracking-wider text-white">
                  Local &amp; Paired Device Status
                </h4>
              </div>
              <span
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-mono border ${
                  browserOnline
                    ? 'bg-vega-green/15 border-vega-green/35 text-vega-green'
                    : 'bg-vega-red/15 border-vega-red/35 text-vega-red'
                }`}
              >
                {browserOnline ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
                {browserOnline ? 'NETWORK UP' : 'OFFLINE'}
              </span>
            </div>

            <div className="p-3 rounded-xl bg-vega-panel/70 border border-vega-border/80 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <p className="text-xs font-semibold text-white">{clientInfo.label}</p>
                  <p className="text-[11px] font-mono text-vega-accent/60">
                    Tier: {activeModelTier}
                  </p>
                </div>
                <span
                  className={`px-2 py-0.5 rounded text-[10px] font-mono border ${
                    isConnected
                      ? 'bg-vega-green/15 border-vega-green/35 text-vega-green'
                      : backendStatus === 'degraded'
                        ? 'bg-vega-amber/15 border-vega-amber/35 text-vega-amber'
                        : 'bg-vega-red/15 border-vega-red/35 text-vega-red'
                  }`}
                >
                  {isConnected ? 'WS PAIRED' : backendStatus.toUpperCase()}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 text-[11px] text-vega-accent/70 pt-1 border-t border-vega-border/50">
                <div>
                  <span className="text-vega-accent/50">Desktop Shell: </span>
                  <span className="text-white">{clientInfo.isDesktop ? 'Active' : 'Standby'}</span>
                </div>
                <div>
                  <span className="text-vega-accent/50">Mobile Sync: </span>
                  <span className="text-white">
                    {pairedNodes.some((n) => n.kind.toLowerCase().includes('mobile'))
                      ? 'Paired'
                      : clientInfo.isMobile
                        ? 'Active'
                        : 'No mobile paired'}
                  </span>
                </div>
              </div>
            </div>

            {/* Paired Remote Nodes from /api/v1/devices */}
            <div className="space-y-1.5">
              <p className="text-[11px] font-mono uppercase tracking-wider text-vega-accent/60">
                Paired Endpoint Roster ({pairedNodes.length})
              </p>
              {pairedNodes.length === 0 ? (
                <p className="text-xs text-vega-accent/55 p-2.5 rounded-lg bg-vega-panel/40 border border-vega-border/60">
                  No external desktop/mobile companion nodes reported by <code>/api/v1/devices</code>.
                </p>
              ) : (
                <div className="space-y-1.5 max-h-28 overflow-y-auto">
                  {pairedNodes.map((node) => (
                    <div
                      key={node.id}
                      className="flex items-center justify-between px-2.5 py-1.5 rounded-lg bg-vega-panel/70 border border-vega-border/70 text-xs"
                    >
                      <div className="min-w-0">
                        <span className="text-white font-medium truncate">{node.name}</span>
                        <span className="ml-2 text-[10px] font-mono text-vega-accent/60">
                          {node.kind}
                        </span>
                      </div>
                      <span
                        className={`text-[10px] font-mono ${
                          node.online ? 'text-vega-green' : 'text-vega-red'
                        }`}
                      >
                        {node.online ? 'ONLINE' : 'OFFLINE'}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>

        {/* Smart-Home Controls Section */}
        <section className="rounded-xl bg-vega-bg/45 border border-vega-border p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Home className="w-4 h-4 text-vega-accent" />
              <h4 className="text-xs font-orbitron uppercase tracking-wider text-white">
                Smart-Home Controls
              </h4>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] font-mono ${
                bridgeConfigured
                  ? 'bg-vega-green/15 border-vega-green/40 text-vega-green'
                  : 'bg-vega-amber/15 border-vega-amber/40 text-vega-amber'
              }`}
            >
              <ShieldAlert className="w-3.5 h-3.5" />
              {bridgeConfigured
                ? 'Live Smart-Home Bridge Connected'
                : 'Bridge Unconfigured — Demo Mode'}
            </span>
          </div>

          {!bridgeConfigured && (
            <div className="px-3 py-2 rounded-lg bg-vega-amber/10 border border-vega-amber/30 text-xs text-vega-amber">
              {bridgeNotice ||
                'Demo Mode active: no live Home Assistant / Matter bridge is paired via /api/v1/devices. Toggles update local preview state only and do not control physical hardware.'}
            </div>
          )}

          {bridgeConfigured && bridgeNotice && (
            <div className="px-3 py-2 rounded-lg bg-vega-accent/10 border border-vega-accent/30 text-xs text-vega-accent">
              {bridgeNotice}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
            {/* Lights Card */}
            <div className="p-3.5 rounded-xl bg-vega-panel/75 border border-vega-border space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Lightbulb className="w-4 h-4 text-vega-gold" />
                  <span className="text-xs font-semibold text-white">Lights</span>
                </div>
                <span className="text-[10px] font-mono text-vega-accent/60">
                  {bridgeConfigured ? 'LIVE' : 'DEMO'}
                </span>
              </div>
              <div className="space-y-2.5">
                {lights.map((light) => (
                  <div key={light.id} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-white/90 truncate">{light.name}</span>
                      <button
                        type="button"
                        onClick={() => toggleLight(light.id)}
                        className={`px-2 py-0.5 rounded text-[10px] font-mono border transition-colors ${
                          light.on
                            ? 'bg-vega-gold/20 border-vega-gold/50 text-vega-gold'
                            : 'bg-vega-bg border-vega-border text-vega-accent/60'
                        }`}
                      >
                        {light.on ? 'ON' : 'OFF'}
                      </button>
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        type="range"
                        min={0}
                        max={100}
                        value={light.on ? light.brightness : 0}
                        onChange={(e) => setLightBrightness(light.id, Number(e.target.value))}
                        aria-label={`${light.name} brightness`}
                        className="flex-1 h-1.5 bg-vega-bg rounded-full accent-vega-gold cursor-pointer"
                      />
                      <span className="text-[10px] font-mono text-vega-accent/60 w-8 text-right">
                        {light.on ? `${light.brightness}%` : '0%'}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Thermostat Card */}
            <div className="p-3.5 rounded-xl bg-vega-panel/75 border border-vega-border space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Thermometer className="w-4 h-4 text-vega-accent" />
                  <span className="text-xs font-semibold text-white">Thermostat</span>
                </div>
                <span className="text-[10px] font-mono text-vega-accent/60">
                  {bridgeConfigured ? 'LIVE' : 'DEMO'}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-2xl font-mono font-semibold text-white">{thermostatTemp}°C</p>
                  <p className="text-[11px] text-vega-accent/60">Target ({thermostatMode})</p>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => adjustTemp(-1)}
                    className="w-8 h-8 rounded-lg bg-vega-bg border border-vega-border text-white hover:border-vega-accent"
                    aria-label="Decrease target temperature"
                  >
                    -
                  </button>
                  <button
                    type="button"
                    onClick={() => adjustTemp(1)}
                    className="w-8 h-8 rounded-lg bg-vega-bg border border-vega-border text-white hover:border-vega-accent"
                    aria-label="Increase target temperature"
                  >
                    +
                  </button>
                </div>
              </div>
              <div className="grid grid-cols-4 gap-1">
                {(['auto', 'cool', 'heat', 'eco'] as const).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => {
                      setThermostatMode(mode)
                      void sendBridgeCommand('Thermostat', 'set_mode', mode)
                    }}
                    className={`py-1 rounded text-[10px] font-mono uppercase border ${
                      thermostatMode === mode
                        ? 'bg-vega-accent/20 border-vega-accent/45 text-vega-accent'
                        : 'border-vega-border text-vega-accent/60 hover:text-white'
                    }`}
                  >
                    {mode}
                  </button>
                ))}
              </div>
            </div>

            {/* Locks Card */}
            <div className="p-3.5 rounded-xl bg-vega-panel/75 border border-vega-border space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Lock className="w-4 h-4 text-vega-green" />
                  <span className="text-xs font-semibold text-white">Locks</span>
                </div>
                <span className="text-[10px] font-mono text-vega-accent/60">
                  {bridgeConfigured ? 'LIVE' : 'DEMO'}
                </span>
              </div>
              <div className="space-y-2">
                {locks.map((lockItem) => (
                  <div
                    key={lockItem.id}
                    className="flex items-center justify-between p-2 rounded-lg bg-vega-bg/70 border border-vega-border/70"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      {lockItem.locked ? (
                        <Lock className="w-3.5 h-3.5 text-vega-green shrink-0" />
                      ) : (
                        <Unlock className="w-3.5 h-3.5 text-vega-amber shrink-0" />
                      )}
                      <span className="text-xs text-white truncate">{lockItem.name}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => toggleLock(lockItem.id)}
                      className={`px-2 py-0.5 rounded text-[10px] font-mono border ${
                        lockItem.locked
                          ? 'bg-vega-green/15 border-vega-green/40 text-vega-green'
                          : 'bg-vega-amber/15 border-vega-amber/40 text-vega-amber'
                      }`}
                    >
                      {lockItem.locked ? 'LOCKED' : 'UNLOCKED'}
                    </button>
                  </div>
                ))}
              </div>
            </div>

            {/* Scenes Card */}
            <div className="p-3.5 rounded-xl bg-vega-panel/75 border border-vega-border space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-vega-purple" />
                  <span className="text-xs font-semibold text-white">Scenes</span>
                </div>
                <span className="text-[10px] font-mono text-vega-accent/60">
                  {bridgeConfigured ? 'LIVE' : 'DEMO'}
                </span>
              </div>
              <div className="space-y-1.5">
                {DEMO_SCENES.map((scene) => {
                  const isActive = activeScene === scene.id
                  return (
                    <button
                      key={scene.id}
                      type="button"
                      onClick={() => applyScene(scene.id)}
                      className={`w-full text-left px-2.5 py-1.5 rounded-lg border transition-colors ${
                        isActive
                          ? 'bg-vega-purple/20 border-vega-purple/50 text-white'
                          : 'bg-vega-bg/60 border-vega-border/70 text-vega-accent/75 hover:text-white'
                      }`}
                    >
                      <p className="text-xs font-medium">{scene.label}</p>
                      <p className="text-[10px] text-vega-accent/55">{scene.detail}</p>
                    </button>
                  )
                })}
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>
  )
}

export default DeviceControlPanel
