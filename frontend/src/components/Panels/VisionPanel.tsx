import { useState, useEffect, useMemo } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import { Eye, Zap, User, Hand, MousePointer, Trash2, Download, RefreshCw, FileText, Monitor } from 'lucide-react'

interface Detection {
  id: string
  type: 'object' | 'face' | 'gesture' | 'hand' | 'pose' | 'text' | 'screen_ui'
  label: string
  confidence: number
  bbox: { x: number; y: number; width: number; height: number }
  metadata?: {
    identity?: string
    emotion?: string
    age?: number
    gender?: string
    keypoints?: Array<{ x: number; y: number; z: number }>
    text_content?: string
  }
  source: 'webcam' | 'screen'
  timestamp: number
}

interface VisionStats {
  totalDetections: number
  objectsDetected: number
  facesRecognized: number
  gesturesDetected: number
  fps: number
  latency: number
}

export function VisionPanel() {
  const { detections, visionStats } = useVegaStore(
    (state) => ({ detections: state.detections, visionStats: state.visionStats })
  )
  const safeDetections = Array.isArray(detections) ? detections : []
  const [selectedDetection, setSelectedDetection] = useState<string | null>(null)
  const [filterType, setFilterType] = useState<string>('all')
  const [showOverlay, setShowOverlay] = useState(true)
  const [autoScroll, setAutoScroll] = useState(true)

  const filteredDetections = useMemo(() => {
    if (filterType === 'all') return safeDetections
    return safeDetections.filter(d => d.type === filterType)
  }, [safeDetections, filterType])

  const stats = useMemo(() => {
    const detections = filteredDetections
    return {
      total: detections.length,
      objects: detections.filter(d => d.type === 'object').length,
      faces: detections.filter(d => d.type === 'face').length,
      gestures: detections.filter(d => d.type === 'gesture').length,
      hands: detections.filter(d => d.type === 'hand').length,
      poses: detections.filter(d => d.type === 'pose').length,
      text: detections.filter(d => d.type === 'text').length,
      screenUI: detections.filter(d => d.type === 'screen_ui').length,
    }
  }, [filteredDetections])

  const TYPE_CONFIG = {
    object: { label: 'Objects', icon: Zap, color: 'text-vega-accent', bg: 'bg-vega-accent/10' },
    face: { label: 'Faces', icon: User, color: 'text-vega-green', bg: 'bg-vega-green/10' },
    gesture: { label: 'Gestures', icon: MousePointer, color: 'text-vega-gold', bg: 'bg-vega-gold/10' },
    hand: { label: 'Hands', icon: Hand, color: 'text-vega-amber', bg: 'bg-vega-amber/10' },
    pose: { label: 'Poses', icon: User, color: 'text-vega-purple', bg: 'bg-vega-purple/10' },
    text: { label: 'Text', icon: FileText, color: 'text-vega-amber', bg: 'bg-vega-amber/10' },
    screen_ui: { label: 'UI Elements', icon: Monitor, color: 'text-vega-pink', bg: 'bg-vega-pink/10' },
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
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1">
            <Eye className="w-4 h-4 text-vega-green" />
            <span className="text-xs text-vega-green font-mono">{stats?.fps || 0} FPS</span>
          </div>
          <div className="flex items-center gap-1 ml-4">
            <Zap className="w-4 h-4 text-vega-gold" />
            <span className="text-xs font-mono text-vega-gold">{stats?.latency || 0}ms</span>
          </div>
        </div>
      </div>

      {/* Toolbar */}
      <div className="flex items-center gap-2 px-4 py-2 border-b border-vega-border/50">
        {/* Filter Tabs */}
        <div className="flex items-center gap-1 flex-1 overflow-x-auto pb-1">
          {['all', 'object', 'face', 'gesture', 'hand', 'pose', 'text', 'screen_ui'].map((type) => {
            const config = TYPE_CONFIG[type as keyof typeof TYPE_CONFIG]
            const count = stats[type as keyof typeof stats] || 0
            return (
              <button
                key={type}
                onClick={() => setFilterType(type)}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
                  filterType === type
                    ? `bg-${config.bg} text-${config.color} shadow-lg shadow-${config.color}/20`
                    : 'text-vega-accent/60 hover:bg-vega-panel/50'
                }`}
              >
                <config.icon className="w-3 h-3 mr-1" />
                <span>{config.label}</span>
                <span className="px-1.5 py-0.5 rounded-full text-xs bg-vega-bg/50 text-vega-accent/60">
                  {detections.filter(d => d.type === type).length}
                </span>
              </button>
            )
          })}
        </div>

        <div className="flex items-center gap-2">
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
              // clearDetections()
            }}
            className="p-1.5 rounded-lg hover:bg-vega-panel/50 text-vega-accent/60 hover:text-vega-accent transition-colors"
            title="Clear detections"
          >
            <Trash2 className="w-4 h-4" />
          </button>
          <button
            onClick={() => {
              // refreshDetections()
            }}
            className="p-1.5 rounded-lg hover:bg-vega-panel/50 text-vega-accent/60 hover:text-vega-accent transition-colors"
            title="Refresh"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Detection List */}
      <div className="flex-1 overflow-y-auto p-4 space-y-2">
        {filteredDetections.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-vega-accent/30">
            <Eye className="w-12 h-12 mb-4 opacity-30" />
            <p className="text-sm">No detections</p>
            <p className="text-xs mt-1">Start the vision engine to see detections</p>
          </div>
        ) : (
          <div className="space-y-2">
            {filteredDetections.slice().reverse().map((detection) => (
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
      {selectedDetection && (
        <div className="border-t border-vega-border/50 p-4 animate-slide-up">
          <div className="flex items-center justify-between mb-3">
            <h4 className="font-medium">Detection Details</h4>
            <button onClick={() => setSelectedDetection(null)} className="p-1 rounded hover:bg-vega-panel hover:text-vega-accent">
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div>
              <span className="text-vega-accent/50">Type</span>
              <p className="font-mono capitalize">{selectedDetection.type}</p>
            </div>
            <div>
              <span className="text-vega-accent/50">Confidence</span>
              <p className="font-mono">{Math.round(selectedDetection.confidence * 100)}%</p>
            </div>
            <div>
              <span className="text-vega-accent/50">Source</span>
              <p className="font-mono capitalize">{selectedDetection.source}</p>
            </div>
            <div>
              <span className="text-vega-accent/50">Time</span>
              <p className="font-mono">{new Date(selectedDetection.timestamp).toLocaleTimeString()}</p>
            </div>
            {selectedDetection.metadata?.identity && (
              <div className="col-span-2">
                <span className="text-vega-accent/50">Identity</span>
                <p className="font-medium text-vega-green">{selectedDetection.metadata.identity}</p>
              </div>
            )}
            {selectedDetection.metadata?.emotion && (
              <div className="col-span-2">
                <span className="text-vega-accent/50">Emotion</span>
                <p className="font-medium capitalize text-vega-gold">{selectedDetection.metadata.emotion}</p>
              </div>
            )}
            {selectedDetection.metadata?.age && (
              <div>
                <span className="text-vega-accent/50">Age</span>
                <p className="font-mono">{selectedDetection.metadata.age}</p>
              </div>
            )}
            {selectedDetection.metadata?.gender && (
              <div>
                <span className="text-vega-accent/50">Gender</span>
                <p className="font-mono capitalize">{selectedDetection.metadata.gender}</p>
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

function DetectionCard({ detection, isSelected, onClick }: { detection: Detection; isSelected: boolean; onClick: () => void }) {
  const config = TYPE_CONFIG[detection.type as keyof typeof TYPE_CONFIG] || TYPE_CONFIG.object

  return (
    <button
      onClick={onClick}
      className={`group relative p-3 rounded-xl transition-all duration-200 cursor-pointer ${
        isSelected
          ? 'bg-vega-accent/10 border-vega-accent/50 ring-1 ring-vega-accent/50'
          : 'bg-vega-panel/50 border border-vega-border/50 hover:bg-vega-panel/50'
      }`}
    >
      <div className="flex items-start gap-3">
        <div className={`p-2 rounded-lg ${config.bg} flex-shrink-0`}>
          <config.icon className={`w-5 h-5 ${config.color}`} />
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="font-medium text-white truncate">{config.label}</span>
            <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${config.bg} ${config.color}`}>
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
              <span className="text-xs text-vega-gold">😊</span>
              <span className="text-sm capitalize text-vega-gold">{detection.metadata.emotion}</span>
            </div>
          )}
        </div>
      </div>
    </button>
  )
}