import { useState, useEffect, useMemo, useRef, useCallback } from 'react'
import { useVegaStore, type VisionDetection as Detection } from '@stores/vegaStore'
import {
  Eye,
  Zap,
  User,
  Hand,
  MousePointer,
  Trash2,
  RefreshCw,
  FileText,
  Monitor,
  X,
  Camera,
  Square,
  Scan,
  AlertCircle,
  ShieldOff,
} from 'lucide-react'

const API_BASE =
  typeof window !== 'undefined' &&
  ((window as any).__TAURI__ !== undefined || (window as any).__TAURI_INTERNALS__ !== undefined)
    ? 'http://127.0.0.1:8080'
    : ''

const VALID_DETECTION_TYPES = new Set<Detection['type']>([
  'object',
  'face',
  'gesture',
  'hand',
  'pose',
  'text',
  'screen',
  'screen_ui',
])

const TYPE_CONFIG = {
  all: { label: 'All', icon: Eye, color: 'text-vega-accent', bg: 'bg-vega-accent/10' },
  object: { label: 'Objects', icon: Zap, color: 'text-vega-accent', bg: 'bg-vega-accent/10' },
  face: { label: 'Faces', icon: User, color: 'text-vega-green', bg: 'bg-vega-green/10' },
  gesture: { label: 'Gestures', icon: MousePointer, color: 'text-vega-gold', bg: 'bg-vega-gold/10' },
  hand: { label: 'Hands', icon: Hand, color: 'text-vega-amber', bg: 'bg-vega-amber/10' },
  pose: { label: 'Poses', icon: User, color: 'text-vega-purple', bg: 'bg-vega-purple/10' },
  text: { label: 'Text', icon: FileText, color: 'text-vega-amber', bg: 'bg-vega-amber/10' },
  screen: { label: 'Screen', icon: Monitor, color: 'text-vega-pink', bg: 'bg-vega-pink/10' },
  screen_ui: { label: 'UI Elements', icon: Monitor, color: 'text-vega-pink', bg: 'bg-vega-pink/10' },
}

function normalizeBBox(raw: unknown): { x: number; y: number; width: number; height: number } {
  if (Array.isArray(raw) && raw.length >= 4) {
    return {
      x: Number(raw[0]) || 0,
      y: Number(raw[1]) || 0,
      width: Number(raw[2]) || 0,
      height: Number(raw[3]) || 0,
    }
  }
  if (raw && typeof raw === 'object') {
    const obj = raw as Record<string, unknown>
    return {
      x: Number(obj.x) || 0,
      y: Number(obj.y) || 0,
      width: Number(obj.width ?? obj.w) || 0,
      height: Number(obj.height ?? obj.h) || 0,
    }
  }
  return { x: 0, y: 0, width: 0, height: 0 }
}

function normalizeTimestampMs(ts: unknown): number {
  const num = Number(ts)
  if (!Number.isFinite(num) || num <= 0) return Date.now()
  return num < 1e12 ? Math.round(num * 1000) : Math.round(num)
}

function normalizeVisionResponse(
  data: any,
  source: 'webcam' | 'screen'
): Detection[] {
  const results: Detection[] = []
  const baseTs = normalizeTimestampMs(data?.timestamp)

  if (Array.isArray(data?.detections)) {
    for (const item of data.detections) {
      if (!item || typeof item !== 'object') continue
      const rawType = String(item.type || '').toLowerCase()
      const mappedType: Detection['type'] = VALID_DETECTION_TYPES.has(rawType as Detection['type'])
        ? (rawType as Detection['type'])
        : source === 'screen'
          ? 'screen'
          : 'object'

      results.push({
        id: String(item.id || crypto.randomUUID()),
        type: mappedType,
        label: String(item.label || rawType || 'Detection'),
        confidence: typeof item.confidence === 'number' ? item.confidence : 1,
        bbox: normalizeBBox(item.bbox),
        metadata: item.metadata && typeof item.metadata === 'object' ? item.metadata : undefined,
        source: item.source === 'screen' || item.source === 'webcam' ? item.source : source,
        timestamp: normalizeTimestampMs(item.timestamp ?? baseTs),
      })
    }
  }

  if (Array.isArray(data?.objects)) {
    for (const obj of data.objects) {
      results.push({
        id: crypto.randomUUID(),
        type: 'object',
        label: String(obj.class_name || obj.label || 'Object'),
        confidence: typeof obj.confidence === 'number' ? obj.confidence : 0.9,
        bbox: normalizeBBox(obj.bbox),
        metadata: obj.center ? { center: obj.center } : undefined,
        source,
        timestamp: baseTs,
      })
    }
  }

  if (Array.isArray(data?.faces)) {
    for (const face of data.faces) {
      results.push({
        id: crypto.randomUUID(),
        type: 'face',
        label: face.identity ? String(face.identity) : 'Face',
        confidence: typeof face.confidence === 'number' ? face.confidence : 0.9,
        bbox: normalizeBBox(face.bbox),
        metadata: {
          identity: face.identity,
          age: face.age,
          gender: face.gender,
          emotion: face.emotion,
        },
        source,
        timestamp: baseTs,
      })
    }
  }

  if (Array.isArray(data?.gestures)) {
    for (const gesture of data.gestures) {
      results.push({
        id: crypto.randomUUID(),
        type: 'gesture',
        label: String(gesture.gesture_name || 'Gesture'),
        confidence: typeof gesture.confidence === 'number' ? gesture.confidence : 0.9,
        bbox: normalizeBBox(gesture.bbox),
        metadata: gesture.handedness ? { handedness: gesture.handedness } : undefined,
        source,
        timestamp: baseTs,
      })
    }
  }

  if (Array.isArray(data?.text_regions)) {
    for (const region of data.text_regions) {
      results.push({
        id: crypto.randomUUID(),
        type: 'text',
        label: String(region.text || region.label || 'Text'),
        confidence: typeof region.confidence === 'number' ? region.confidence : 0.9,
        bbox: normalizeBBox(region.bbox),
        source,
        timestamp: baseTs,
      })
    }
  }

  return results
}

export function VisionPanel() {
  const {
    detections,
    addDetection,
    clearDetections,
    mediaConsent,
    requestMediaConsent,
    revokeMediaConsent,
    setActiveVisionSource,
  } = useVegaStore((state) => ({
    detections: state.detections,
    addDetection: state.addDetection,
    clearDetections: state.clearDetections,
    mediaConsent: state.mediaConsent,
    requestMediaConsent: state.requestMediaConsent,
    revokeMediaConsent: state.revokeMediaConsent,
    setActiveVisionSource: state.setActiveVisionSource,
  }))
  const safeDetections = useMemo(
    () => (Array.isArray(detections) ? detections : []),
    [detections]
  )
  const [selectedDetection, setSelectedDetection] = useState<string | null>(null)
  const [filterType, setFilterType] = useState<string>('all')
  const [showOverlay, setShowOverlay] = useState(true)
  const [autoScroll, setAutoScroll] = useState(true)
  const [autoAnalyze, setAutoAnalyze] = useState(true)

  const [activeSource, setActiveSource] = useState<'webcam' | 'screen' | null>(null)
  const [isAnalyzing, setIsAnalyzing] = useState(false)
  const [fps, setFps] = useState(0)
  const [latencyMs, setLatencyMs] = useState(0)
  const [visionError, setVisionError] = useState<string | null>(null)
  const [statusNotice, setStatusNotice] = useState<string | null>(null)
  const [latestFrameDetections, setLatestFrameDetections] = useState<Detection[]>([])
  const [frameSize, setFrameSize] = useState<{ width: number; height: number }>({ width: 640, height: 360 })

  const videoRef = useRef<HTMLVideoElement | null>(null)
  const overlayCanvasRef = useRef<HTMLCanvasElement | null>(null)
  const captureCanvasRef = useRef<HTMLCanvasElement | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const listRef = useRef<HTMLDivElement | null>(null)
  const analyzingRef = useRef(false)
  const frameTimestampsRef = useRef<number[]>([])
  const pendingVisionActionRef = useRef<'webcam' | 'screen' | null>(null)

  const filteredDetections = useMemo(() => {
    if (filterType === 'all') return safeDetections
    return safeDetections.filter((d) => d.type === filterType)
  }, [safeDetections, filterType])

  const activeDetection = useMemo(
    () => safeDetections.find((d) => d.id === selectedDetection) || null,
    [safeDetections, selectedDetection]
  )

  const stopStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop())
      streamRef.current = null
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null
    }
    frameTimestampsRef.current = []
    setActiveSource(null)
    setActiveVisionSource(null)
    setFps(0)
    setLatestFrameDetections([])
  }, [setActiveVisionSource])

  const startCamera = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setVisionError('Camera capture (getUserMedia) is not supported in this browser.')
      return
    }
    stopStream()
    setVisionError(null)
    setStatusNotice(null)

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true })
      streamRef.current = stream
      stream.getVideoTracks().forEach((track) => {
        track.onended = () => stopStream()
      })
      setActiveSource('webcam')
      setActiveVisionSource('webcam')
    } catch (err) {
      setVisionError(err instanceof Error ? err.message : 'Unable to access camera.')
    }
  }, [setActiveVisionSource, stopStream])

  const startScreenCapture = useCallback(async () => {
    if (!navigator.mediaDevices?.getDisplayMedia) {
      setVisionError('Screen capture (getDisplayMedia) is not supported in this browser.')
      return
    }
    stopStream()
    setVisionError(null)
    setStatusNotice(null)

    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({ video: true })
      streamRef.current = stream
      stream.getVideoTracks().forEach((track) => {
        track.onended = () => stopStream()
      })
      setActiveSource('screen')
      setActiveVisionSource('screen')
    } catch (err) {
      setVisionError(err instanceof Error ? err.message : 'Screen capture was cancelled or denied.')
    }
  }, [setActiveVisionSource, stopStream])

  const handleCameraClick = useCallback(() => {
    if (!useVegaStore.getState().mediaConsent.webcam) {
      pendingVisionActionRef.current = 'webcam'
      requestMediaConsent('webcam')
      return
    }
    void startCamera()
  }, [requestMediaConsent, startCamera])

  const handleScreenClick = useCallback(() => {
    if (!useVegaStore.getState().mediaConsent.screen) {
      pendingVisionActionRef.current = 'screen'
      requestMediaConsent('screen')
      return
    }
    void startScreenCapture()
  }, [requestMediaConsent, startScreenCapture])

  useEffect(() => {
    const onConsentGranted = (event: Event) => {
      const kind = (event as CustomEvent<{ kind?: string }>).detail?.kind
      if (kind === 'webcam' && pendingVisionActionRef.current === 'webcam') {
        pendingVisionActionRef.current = null
        void startCamera()
      } else if (kind === 'screen' && pendingVisionActionRef.current === 'screen') {
        pendingVisionActionRef.current = null
        void startScreenCapture()
      }
    }
    const onConsentRevoked = (event: Event) => {
      const kind = (event as CustomEvent<{ kind?: string }>).detail?.kind
      if ((kind === 'webcam' && activeSource === 'webcam') || (kind === 'screen' && activeSource === 'screen')) {
        stopStream()
      }
    }
    window.addEventListener('jarvis:media-consent-granted', onConsentGranted)
    window.addEventListener('jarvis:media-consent-revoked', onConsentRevoked)
    return () => {
      window.removeEventListener('jarvis:media-consent-granted', onConsentGranted)
      window.removeEventListener('jarvis:media-consent-revoked', onConsentRevoked)
    }
  }, [activeSource, startCamera, startScreenCapture, stopStream])

  // Attach MediaStream to <video> whenever stream becomes active
  useEffect(() => {
    const video = videoRef.current
    const stream = streamRef.current
    if (video && stream && activeSource) {
      video.srcObject = stream
      void video.play().catch(() => {})
    }
  }, [activeSource])

  const analyzeCurrentFrame = useCallback(async () => {
    if (analyzingRef.current) return
    const video = videoRef.current
    if (!video || !activeSource || video.readyState < 2 || video.videoWidth === 0 || video.videoHeight === 0) {
      return
    }

    analyzingRef.current = true
    setIsAnalyzing(true)
    const t0 = performance.now()

    try {
      const width = video.videoWidth
      const height = video.videoHeight
      setFrameSize({ width, height })

      if (!captureCanvasRef.current) {
        captureCanvasRef.current = document.createElement('canvas')
      }
      const canvas = captureCanvasRef.current
      canvas.width = width
      canvas.height = height
      const ctx = canvas.getContext('2d')
      if (!ctx) return

      ctx.drawImage(video, 0, 0, width, height)
      const frameData = canvas.toDataURL('image/jpeg', 0.8)

      const resp = await fetch(`${API_BASE}/api/v1/vision/analyze`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          frame_data: frameData,
          source: activeSource,
          width,
          height,
          timestamp: Date.now(),
        }),
      })

      if (!resp.ok) {
        throw new Error(`Vision analyze HTTP ${resp.status}`)
      }

      const data = await resp.json()
      const elapsed = performance.now() - t0
      const measuredLatency =
        typeof data?.latency_ms === 'number'
          ? data.latency_ms
          : typeof data?.processing_time === 'number'
            ? data.processing_time * 1000
            : elapsed

      setLatencyMs(Math.round(measuredLatency))

      const now = performance.now()
      frameTimestampsRef.current = [...frameTimestampsRef.current.filter((t) => now - t <= 4000), now]
      const stamps = frameTimestampsRef.current
      if (stamps.length >= 2) {
        const spanSec = (stamps[stamps.length - 1] - stamps[0]) / 1000
        setFps(spanSec > 0 ? Number(((stamps.length - 1) / spanSec).toFixed(1)) : 0)
      } else {
        setFps(measuredLatency > 0 ? Number(Math.min(30, 1000 / measuredLatency).toFixed(1)) : 1)
      }

      const parsed = normalizeVisionResponse(data, activeSource)
      setLatestFrameDetections(parsed)
      for (const det of parsed) {
        addDetection(det)
      }
      setVisionError(null)
    } catch (err) {
      setVisionError(err instanceof Error ? err.message : 'Frame analysis failed.')
    } finally {
      analyzingRef.current = false
      setIsAnalyzing(false)
    }
  }, [activeSource, addDetection])

  // Continuous frame analysis interval while streaming
  useEffect(() => {
    if (!activeSource || !autoAnalyze) return
    const timer = window.setInterval(() => {
      void analyzeCurrentFrame()
    }, 1200)
    // Run first analysis shortly after stream starts
    const initialTimer = window.setTimeout(() => {
      void analyzeCurrentFrame()
    }, 300)

    return () => {
      clearInterval(timer)
      clearTimeout(initialTimer)
    }
  }, [activeSource, autoAnalyze, analyzeCurrentFrame])

  // Draw bounding box overlay onto canvas
  useEffect(() => {
    const canvas = overlayCanvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    canvas.width = frameSize.width || 640
    canvas.height = frameSize.height || 360
    ctx.clearRect(0, 0, canvas.width, canvas.height)

    if (!showOverlay || !activeSource || latestFrameDetections.length === 0) return

    for (const det of latestFrameDetections) {
      const { x, y, width, height } = det.bbox
      if (width <= 0 || height <= 0) continue

      const isNormalized = x <= 1 && y <= 1 && width <= 1 && height <= 1
      const rx = isNormalized ? x * canvas.width : x
      const ry = isNormalized ? y * canvas.height : y
      const rw = isNormalized ? width * canvas.width : width
      const rh = isNormalized ? height * canvas.height : height

      ctx.strokeStyle = det.type === 'face' ? '#00ff88' : det.type === 'gesture' ? '#ffd700' : '#00d4ff'
      ctx.lineWidth = 2
      ctx.strokeRect(rx, ry, rw, rh)

      const labelText = `${det.label} (${Math.round(det.confidence * 100)}%)`
      ctx.font = '12px JetBrains Mono, monospace'
      const textWidth = ctx.measureText(labelText).width
      const labelY = Math.max(16, ry)
      ctx.fillStyle = 'rgba(10, 10, 15, 0.8)'
      ctx.fillRect(rx, labelY - 16, textWidth + 10, 18)
      ctx.fillStyle = '#00d4ff'
      ctx.fillText(labelText, rx + 5, labelY - 3)
    }
  }, [showOverlay, activeSource, latestFrameDetections, frameSize])

  // Auto-scroll newest detection into view (newest is at top due to reverse())
  useEffect(() => {
    if (autoScroll && listRef.current) {
      listRef.current.scrollTo({ top: 0, behavior: 'smooth' })
    }
  }, [filteredDetections.length, autoScroll])

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((track) => track.stop())
        streamRef.current = null
      }
      useVegaStore.getState().setActiveVisionSource(null)
    }
  }, [])

  const handleRefresh = async () => {
    if (activeSource) {
      await analyzeCurrentFrame()
      return
    }
    setVisionError(null)
    try {
      const resp = await fetch(`${API_BASE}/api/v1/status`)
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
      const data = await resp.json()
      const visionReady = Boolean(data?.features?.vision)
      setStatusNotice(
        visionReady
          ? 'Vision engine online. Start Camera or Capture Screen to begin.'
          : 'Lightweight frame inspector ready. Start Camera or Capture Screen to analyze frames.'
      )
    } catch (err) {
      setVisionError(err instanceof Error ? err.message : 'Unable to reach vision service.')
    }
  }

  return (
    <div className="flex flex-col h-full glass-panel overflow-hidden">
      {/* Header */}
      <div className="panel-header">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-vega-accent/20">
            <Eye className="w-5 h-5 text-vega-accent" />
          </div>
          <div>
            <h3 className="panel-title">Vision</h3>
            <p className="text-xs text-vega-accent/60">Real-time perception</p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1">
            <Eye className="w-4 h-4 text-vega-green" />
            <span className="text-xs text-vega-green font-mono">{fps.toFixed(1)} FPS</span>
          </div>
          <div className="flex items-center gap-1">
            <Zap className="w-4 h-4 text-vega-gold" />
            <span className="text-xs font-mono text-vega-gold">{latencyMs}ms</span>
          </div>
        </div>
      </div>

      {/* Capture Controls & Live Preview */}
      <div className="px-4 py-2.5 border-b border-vega-border/50 space-y-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleCameraClick}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
              activeSource === 'webcam'
                ? 'bg-vega-accent/20 border-vega-accent text-vega-accent'
                : 'border-vega-border text-vega-accent/80 hover:border-vega-accent/50 hover:text-white'
            }`}
          >
            <Camera className="w-3.5 h-3.5" />
            <span>Start Camera</span>
          </button>

          <button
            type="button"
            onClick={handleScreenClick}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
              activeSource === 'screen'
                ? 'bg-vega-accent/20 border-vega-accent text-vega-accent'
                : 'border-vega-border text-vega-accent/80 hover:border-vega-accent/50 hover:text-white'
            }`}
          >
            <Monitor className="w-3.5 h-3.5" />
            <span>Capture Screen</span>
          </button>

          {mediaConsent.webcam && (
            <button
              type="button"
              onClick={() => revokeMediaConsent('webcam')}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-vega-red/30 bg-vega-red/10 text-[11px] text-vega-red hover:bg-vega-red/20 transition-colors"
              title="Revoke camera session consent"
            >
              <ShieldOff className="w-3 h-3" />
              <span>Revoke Cam</span>
            </button>
          )}

          {mediaConsent.screen && (
            <button
              type="button"
              onClick={() => revokeMediaConsent('screen')}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-vega-red/30 bg-vega-red/10 text-[11px] text-vega-red hover:bg-vega-red/20 transition-colors"
              title="Revoke screen capture session consent"
            >
              <ShieldOff className="w-3 h-3" />
              <span>Revoke Screen</span>
            </button>
          )}

          {activeSource && (
            <>
              <button
                type="button"
                onClick={() => void analyzeCurrentFrame()}
                disabled={isAnalyzing}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-vega-accent/20 border border-vega-accent/40 text-vega-accent hover:bg-vega-accent/30 disabled:opacity-50 transition-colors"
              >
                <Scan className="w-3.5 h-3.5" />
                <span>{isAnalyzing ? 'Analyzing...' : 'Analyze Frame'}</span>
              </button>

              <button
                type="button"
                onClick={stopStream}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-vega-red/40 text-vega-red hover:bg-vega-red/10 transition-colors"
              >
                <Square className="w-3 h-3" />
                <span>Stop</span>
              </button>

              <label className="flex items-center gap-1.5 text-xs text-vega-accent/70 cursor-pointer ml-auto">
                <input
                  type="checkbox"
                  checked={autoAnalyze}
                  onChange={(e) => setAutoAnalyze(e.target.checked)}
                  className="w-3.5 h-3.5 accent-vega-accent rounded border-vega-border/50"
                />
                <span>Auto</span>
              </label>
            </>
          )}
        </div>

        {activeSource && (
          <div className="relative rounded-xl overflow-hidden bg-black/70 border border-vega-border/60 aspect-video max-h-44 w-full">
            <video
              ref={videoRef}
              autoPlay
              playsInline
              muted
              className="w-full h-full object-contain"
            />
            {showOverlay && (
              <canvas
                ref={overlayCanvasRef}
                className="absolute inset-0 w-full h-full pointer-events-none"
              />
            )}
            <span className="absolute top-2 left-2 px-2 py-0.5 rounded bg-black/70 text-[10px] font-mono uppercase text-vega-accent border border-vega-accent/30">
              {activeSource === 'webcam' ? 'Webcam Live' : 'Screen Live'}
            </span>
          </div>
        )}

        {visionError && (
          <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-vega-red/10 border border-vega-red/30 text-xs text-vega-red">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            <span className="truncate">{visionError}</span>
          </div>
        )}

        {statusNotice && !visionError && (
          <p className="text-xs text-vega-accent/70">{statusNotice}</p>
        )}
      </div>

      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-2 px-4 py-2 border-b border-vega-border/50">
        {/* Filter Tabs */}
        <div className="flex items-center gap-1 flex-1 min-w-0 overflow-x-auto pb-1">
          {['all', 'object', 'face', 'gesture', 'hand', 'pose', 'text', 'screen_ui'].map((type) => {
            const config = TYPE_CONFIG[type as keyof typeof TYPE_CONFIG]
            const count = type === 'all' ? safeDetections.length : safeDetections.filter((d) => d.type === type).length
            return (
              <button
                key={type}
                onClick={() => setFilterType(type)}
                className={`shrink-0 flex items-center px-2.5 py-1 rounded-lg text-xs font-medium transition-all ${
                  filterType === type
                    ? `${config.bg} ${config.color} ring-1 ring-vega-accent/30`
                    : 'text-vega-accent/60 hover:bg-vega-panel/50'
                }`}
              >
                <config.icon className="w-3 h-3 mr-1" />
                <span>{config.label}</span>
                <span className="ml-1.5 px-1.5 py-0.5 rounded-full text-xs bg-vega-bg/50 text-vega-accent/60">
                  {count}
                </span>
              </button>
            )
          })}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <label className="flex items-center gap-1.5 text-xs text-vega-accent/60 cursor-pointer">
            <input
              type="checkbox"
              checked={showOverlay}
              onChange={(e) => setShowOverlay(e.target.checked)}
              className="w-4 h-4 accent-vega-accent rounded border-vega-border/50"
            />
            <span>Overlay</span>
          </label>
          <label className="flex items-center gap-1.5 text-xs text-vega-accent/60 cursor-pointer">
            <input
              type="checkbox"
              checked={autoScroll}
              onChange={(e) => setAutoScroll(e.target.checked)}
              className="w-4 h-4 accent-vega-accent rounded border-vega-border/50"
            />
            <span>Auto-scroll</span>
          </label>
          <button
            onClick={() => {
              clearDetections()
              setLatestFrameDetections([])
            }}
            className="p-1.5 rounded-lg hover:bg-vega-panel/50 text-vega-accent/60 hover:text-vega-accent transition-colors"
            title="Clear detections"
          >
            <Trash2 className="w-4 h-4" />
          </button>
          <button
            onClick={() => void handleRefresh()}
            className="p-1.5 rounded-lg hover:bg-vega-panel/50 text-vega-accent/60 hover:text-vega-accent transition-colors"
            title="Refresh / Analyze now"
          >
            <RefreshCw className={`w-4 h-4 ${isAnalyzing ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Detection List */}
      <div ref={listRef} className="flex-1 overflow-y-auto p-4 space-y-2 min-h-[120px]">
        {filteredDetections.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-vega-accent/30 py-6">
            <Eye className="w-10 h-10 mb-3 opacity-30" />
            <p className="text-sm">No detections</p>
            <p className="text-xs mt-1 text-center">Start Camera or Capture Screen to analyze frames</p>
          </div>
        ) : (
          <div className="space-y-2">
            {filteredDetections
              .slice()
              .reverse()
              .map((detection) => (
                <DetectionCard
                  key={detection.id}
                  detection={detection}
                  isSelected={selectedDetection === detection.id}
                  onClick={() => setSelectedDetection(selectedDetection === detection.id ? null : detection.id)}
                />
              ))}
          </div>
        )}
      </div>

      {/* Detail Panel */}
      {activeDetection && (
        <div className="border-t border-vega-border/50 p-4 animate-slide-up">
          <div className="flex items-center justify-between mb-3">
            <h4 className="font-medium">Detection Details</h4>
            <button
              onClick={() => setSelectedDetection(null)}
              className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div>
              <span className="text-vega-accent/50">Type</span>
              <p className="font-mono capitalize">{activeDetection.type}</p>
            </div>
            <div>
              <span className="text-vega-accent/50">Confidence</span>
              <p className="font-mono">{Math.round(activeDetection.confidence * 100)}%</p>
            </div>
            <div>
              <span className="text-vega-accent/50">Source</span>
              <p className="font-mono capitalize">{activeDetection.source}</p>
            </div>
            <div>
              <span className="text-vega-accent/50">Time</span>
              <p className="font-mono">{new Date(activeDetection.timestamp).toLocaleTimeString()}</p>
            </div>
            {activeDetection.metadata?.identity && (
              <div className="col-span-2">
                <span className="text-vega-accent/50">Identity</span>
                <p className="font-medium text-vega-green">{activeDetection.metadata.identity}</p>
              </div>
            )}
            {activeDetection.metadata?.emotion && (
              <div className="col-span-2">
                <span className="text-vega-accent/50">Emotion</span>
                <p className="font-medium capitalize text-vega-gold">{activeDetection.metadata.emotion}</p>
              </div>
            )}
            {activeDetection.metadata?.age && (
              <div>
                <span className="text-vega-accent/50">Age</span>
                <p className="font-mono">{activeDetection.metadata.age}</p>
              </div>
            )}
            {activeDetection.metadata?.gender && (
              <div>
                <span className="text-vega-accent/50">Gender</span>
                <p className="font-mono capitalize">{activeDetection.metadata.gender}</p>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

// =============================================================================
// DETECTION CARD
// =============================================================================

function DetectionCard({
  detection,
  isSelected,
  onClick,
}: {
  detection: Detection
  isSelected: boolean
  onClick: () => void
}) {
  const config = TYPE_CONFIG[detection.type as keyof typeof TYPE_CONFIG] || TYPE_CONFIG.object

  return (
    <button
      onClick={onClick}
      className={`w-full text-left group relative p-3 rounded-xl transition-all duration-200 cursor-pointer ${
        isSelected
          ? 'bg-vega-accent/10 border border-vega-accent/50 ring-1 ring-vega-accent/50'
          : 'bg-vega-panel/50 border border-vega-border/50 hover:bg-vega-panel/70'
      }`}
    >
      <div className="flex items-start gap-3">
        <div className={`p-2 rounded-lg ${config.bg} flex-shrink-0`}>
          <config.icon className={`w-5 h-5 ${config.color}`} />
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="font-medium text-white truncate">{config.label}</span>
            <span className={`px-2 py-0.5 rounded-full text-xs font-medium truncate ${config.bg} ${config.color}`}>
              {detection.label}
            </span>
          </div>
          <div className="flex items-center gap-2 text-xs text-vega-accent/50">
            <span className="font-mono">{Math.round(detection.confidence * 100)}%</span>
            <span className="px-1.5 py-0.5 rounded text-xs bg-vega-bg/50 text-vega-accent/60">
              {detection.source}
            </span>
            <span className="text-vega-accent/40 font-mono">
              {new Date(detection.timestamp).toLocaleTimeString()}
            </span>
          </div>
          {detection.metadata?.identity && (
            <div className="mt-1.5 flex items-center gap-1.5">
              <User className="w-3 h-3 text-vega-green" />
              <span className="text-sm font-medium text-vega-green">{detection.metadata.identity}</span>
              <span className="text-xs text-vega-green/60">({Math.round(detection.confidence * 100)}%)</span>
            </div>
          )}
          {detection.metadata?.emotion && (
            <div className="mt-1 flex items-center gap-1.5">
              <span className="text-sm capitalize text-vega-gold">{detection.metadata.emotion}</span>
            </div>
          )}
        </div>
      </div>
    </button>
  )
}
