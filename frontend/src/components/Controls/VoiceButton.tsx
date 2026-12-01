/*
JARVIS OMEGA - Voice Button
===========================
Animated voice activation button with real-time state visualization.
*/
import { useState, useEffect, useRef } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'
import { Mic, MicOff, Volume2, VolumeX, Loader2, CheckCircle, AlertCircle, Waves } from 'lucide-react'

interface VoiceButtonProps {
  size?: 'sm' | 'md' | 'lg'
  onClick?: () => void
  showLabel?: boolean
}

export function VoiceButton({ size = 'md', onClick, showLabel = true }: VoiceButtonProps) {
  const { isListening, isSpeaking, isProcessing, voiceVolume } = useVegaStore(
    (state) => ({ isListening: state.isListening, isSpeaking: state.isSpeaking, isProcessing: state.isProcessing, voiceVolume: state.voiceVolume })
  )
  const { settings } = useSettingsStore()

  const [, setIsHovered] = useState(false)
  const [pulseScale, setPulseScale] = useState(1)
  const pulseRef = useRef<number | null>(null)

  // Pulse animation when listening
  useEffect(() => {
    if (isListening) {
      pulseRef.current = window.setInterval(() => {
        setPulseScale(prev => prev === 1 ? 1.1 : 1)
      }, 500)
    } else {
      if (pulseRef.current !== null) {
        clearInterval(pulseRef.current)
        pulseRef.current = null
      }
      setPulseScale(1)
    }
    return () => {
      if (pulseRef.current !== null) clearInterval(pulseRef.current)
    }
  }, [isListening])

  const sizeClasses = {
    sm: 'w-12 h-12',
    md: 'w-16 h-16',
    lg: 'w-20 h-20',
  }

  const getButtonState = () => {
    if (isSpeaking) return 'speaking'
    if (isListening) return 'listening'
    if (isProcessing) return 'processing'
    return 'idle'
  }

  const state = getButtonState()

  const handleClick = () => {
    if (onClick) {
      onClick()
    } else {
      // Default toggle behavior would be handled by voice manager
    }
  }

  const getStateConfig = () => {
    switch (state) {
      case 'listening':
        return {
          bg: 'bg-vega-accent/20',
          border: 'border-vega-accent/50',
          icon: <Waves className="w-6 h-6" />,
          color: 'text-vega-accent',
          pulse: true,
          label: 'Listening...',
          ariaLabel: 'Stop listening'
        }
      case 'speaking':
        return {
          bg: 'bg-vega-green/20',
          border: 'border-vega-green/50',
          icon: <Volume2 className="w-6 h-6" />,
          color: 'text-vega-green',
          pulse: true,
          label: 'Speaking...',
          ariaLabel: 'Stop speaking'
        }
      case 'processing':
        return {
          bg: 'bg-vega-gold/20',
          border: 'border-vega-gold/50',
          icon: <Loader2 className="w-6 h-6 animate-spin" />,
          color: 'text-vega-gold',
          pulse: false,
          label: 'Thinking...',
          ariaLabel: 'Processing'
        }
      default:
        return {
          bg: 'bg-vega-panel/50',
          border: 'border-vega-border/50',
          icon: <Mic className="w-6 h-6" />,
          color: 'text-vega-accent/60',
          pulse: false,
          label: showLabel ? 'Tap to speak' : '',
          ariaLabel: 'Start listening'
        }
    }
  }

  const config = getStateConfig()

  return (
    <button
      onClick={handleClick}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      className={`
        relative flex items-center justify-center rounded-2xl transition-all duration-300
        ${config.bg} ${config.border} ${config.pulse ? 'animate-pulse-ring' : ''}
        ${sizeClasses[size]} focus:outline-none focus:ring-2 focus:ring-vega-accent/50
        hover:shadow-lg hover:shadow-vega-accent/20
        active:scale-95
        flex items-center justify-center
        group
      `}
      aria-label={config.ariaLabel}
      title={config.label}
    >
      {/* Main Icon */}
      <div className="flex items-center justify-center transition-transform duration-300 group-hover:scale-110">
        <span className={config.color} style={{ transform: `scale(${pulseScale})` }}>
          {config.icon}
        </span>
      </div>

      {/* Pulse Ring Animation */}
      {config.pulse && (
        <div className="absolute inset-0 rounded-full border-2 border-current animate-pulse-ring opacity-50" />
      )}

      {/* Status Ring */}
      <div className="absolute -inset-0 rounded-full border border-current opacity-20" />

      {/* Status Label */}
      {showLabel && (
        <span className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2 py-1 rounded bg-vega-bg/90 backdrop-blur-sm text-xs font-medium text-vega-accent/80 whitespace-nowrap opacity-0 group-hover:opacity-100 transition-opacity duration-200">
          {config.label}
        </span>
      )}

      {/* Volume Indicator */}
      {(isSpeaking || isListening) && (
        <div className="absolute bottom-full right-0 mb-1 mr-1 flex items-center gap-1 px-2 py-1 rounded-lg bg-vega-bg/90 backdrop-blur-sm border border-vega-border/50">
          <Volume2 className="w-3 h-3 text-vega-accent/60" />
          <div className="w-16 h-1.5 bg-vega-bg/50 rounded-full overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-vega-accent to-vega-gold rounded-full transition-all duration-100"
              style={{ width: `${voiceVolume * 100}%` }}
            />
          </div>
        </div>
      )}

      {/* Status Tooltip */}
      <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2 py-1 rounded bg-vega-bg/90 backdrop-blur-sm text-xs font-medium text-vega-accent/80 whitespace-nowrap opacity-0 group-hover:opacity-100 transition-opacity duration-200">
        {config.label}
      </div>
    </button>
  )
}

// =============================================================================
// VOLUME SLIDER COMPONENT (for settings)
// =============================================================================

export function VolumeSlider({ value, onChange, label = 'Volume' }: { value: number; onChange: (v: number) => void; label?: string }) {
  return (
    <div className="flex items-center gap-3">
      <label className="text-sm text-vega-accent/70 min-w-[80px]">{label}</label>
      <div className="flex items-center gap-2">
        <Volume2 className="w-4 h-4 text-vega-accent/60" />
        <input
          type="range"
          min="0"
          max="1"
          step="0.01"
          value={value}
          onChange={(e) => onChange(parseFloat(e.target.value))}
          className="flex-1 h-2 bg-vega-bg/50 rounded-full appearance-none accent-vega-accent cursor-pointer"
        />
        <span className="text-sm font-mono text-vega-accent/60 w-10 text-right">
          {Math.round(value * 100)}%
        </span>
      </div>
    </div>
  )
}

// =============================================================================
// MICROPHONE SELECTOR
// =============================================================================

export function MicrophoneSelector({ selectedDevice, onChange, devices }: { selectedDevice: string; onChange: (id: string) => void; devices: Array<{ id: string; label: string }> }) {
  return (
    <div className="space-y-2">
      <label className="text-sm text-vega-accent/70">Microphone</label>
      <select
        value={selectedDevice}
        onChange={(e) => onChange(e.target.value)}
        className="w-full input-primary"
      >
        {devices.map(device => (
          <option key={device.id} value={device.id}>
            {device.label}
          </option>
        ))}
      </select>
    </div>
  )
}

// =============================================================================
// VOICE PROFILE TYPES (matching backend)
// =============================================================================

interface VoiceProfile {
  voice_id: string
  name: string
  display_name: string
  description: string
  language: string
  locale: string
  gender: 'male' | 'female' | 'neutral'
  style: 'neutral' | 'cheerful' | 'calm' | 'professional' | 'friendly' | 'serious' | 'whisper' | 'energetic'
  quality: 'standard' | 'high' | 'premium' | 'ultra'
  sample_rate: number
  speed: number
  pitch: number
  volume: number
  stability?: number
  similarity_boost?: number
  style_exaggeration?: number
  engine: string
  engine_voice_id: string
  is_premium: boolean
  is_cloned: boolean
  tags: string[]
}

interface VoicePreset {
  id: string
  name: string
  description: string
  voice_id: string
  speed: number
  pitch: number
  volume: number
  stability?: number
  similarity_boost?: number
}

// =============================================================================
// ENHANCED VOICE SETTINGS PANEL
// =============================================================================

export function VoiceSettingsPanel() {
  const { settings } = useSettingsStore()
  const { isListening, isSpeaking, isProcessing, voiceVolume } = useVegaStore(
    (state) => ({ isListening: state.isListening, isSpeaking: state.isSpeaking, isProcessing: state.isProcessing, voiceVolume: state.voiceVolume })
  )

  const [selectedPreset, setSelectedPreset] = useState<string>('jarvis_classic')
  const [selectedProfile, setSelectedProfile] = useState<string>('jarvis_prime')
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [speed, setSpeed] = useState(1.0)
  const [pitch, setPitch] = useState(0)
  const [volume, setVolume] = useState(1.0)
  const [stability, setStability] = useState(0.5)
  const [similarityBoost, setSimilarityBoost] = useState(0.75)
  const [profiles, setProfiles] = useState<VoiceProfile[]>([])
  const [presets, setPresets] = useState<VoicePreset[]>([])
  const [loading, setLoading] = useState(true)

  // Load profiles and presets on mount
  useEffect(() => {
    async function loadVoiceData() {
      try {
        // In a real app, fetch from API
        // For now, use mock data matching backend profiles
        const mockProfiles: VoiceProfile[] = [
          {
            voice_id: 'jarvis_prime',
            name: 'JARVIS Prime',
            display_name: 'JARVIS Prime (Male, Professional)',
            description: 'The iconic JARVIS voice - professional, calm, authoritative',
            language: 'en', locale: 'en-US',
            gender: 'male', style: 'professional', quality: 'premium',
            sample_rate: 24000, speed: 0.95, pitch: -2, volume: 1.0,
            stability: 0.6, similarity_boost: 0.8, style_exaggeration: 0.1,
            engine: 'elevenlabs', engine_voice_id: 'pNInz6obpgDQGcFmaJgB',
            is_premium: true, is_cloned: false,
            tags: ['jarvis', 'iconic', 'professional', 'male']
          },
          {
            voice_id: 'jarvis_vision',
            name: 'JARVIS Vision',
            display_name: 'JARVIS Vision (Male, Warm)',
            description: 'Warm, approachable JARVIS variant for daily use',
            language: 'en', locale: 'en-US',
            gender: 'male', style: 'friendly', quality: 'high',
            sample_rate: 24000, speed: 1.0, pitch: -1, volume: 1.0,
            stability: 0.5, similarity_boost: 0.75,
            engine: 'elevenlabs', engine_voice_id: 'VR6AewLTigWG4xSOukaG',
            is_premium: true, is_cloned: false,
            tags: ['jarvis', 'friendly', 'warm', 'male']
          },
          {
            voice_id: 'friday',
            name: 'FRIDAY',
            display_name: 'FRIDAY (Female, Efficient)',
            description: 'FRIDAY - Tony Stark\'s second AI, efficient and sharp',
            language: 'en', locale: 'en-US',
            gender: 'female', style: 'professional', quality: 'premium',
            sample_rate: 24000, speed: 1.05, pitch: 1, volume: 1.0,
            stability: 0.55, similarity_boost: 0.78,
            engine: 'elevenlabs', engine_voice_id: 'EXAVITQu4vr4xnSDxMaL',
            is_premium: true, is_cloned: false,
            tags: ['friday', 'female', 'efficient', 'sharp']
          },
          {
            voice_id: 'edith',
            name: 'E.D.I.T.H.',
            display_name: 'E.D.I.T.H. (Female, Tactical)',
            description: 'Tactical, precise, military-grade assistant voice',
            language: 'en', locale: 'en-US',
            gender: 'female', style: 'serious', quality: 'premium',
            sample_rate: 24000, speed: 1.0, pitch: 0, volume: 1.0,
            stability: 0.7, similarity_boost: 0.85,
            engine: 'elevenlabs', engine_voice_id: 'MF3mGyEYCl7XYWbV9V6O',
            is_premium: true, is_cloned: false,
            tags: ['edith', 'tactical', 'military', 'precise']
          },
          {
            voice_id: 'edge_aria',
            name: 'Aria (Edge)',
            display_name: 'Aria - Natural Female (Free)',
            description: 'Microsoft\'s best neural female voice - natural and expressive',
            language: 'en', locale: 'en-US',
            gender: 'female', style: 'neutral', quality: 'high',
            sample_rate: 24000, speed: 1.0, pitch: 0, volume: 1.0,
            engine: 'edge_tts', engine_voice_id: 'en-US-AriaNeural',
            is_premium: false, is_cloned: false,
            tags: ['free', 'natural', 'female', 'microsoft']
          },
          {
            voice_id: 'edge_guy',
            name: 'Guy (Edge)',
            display_name: 'Guy - Natural Male (Free)',
            description: 'Microsoft\'s best neural male voice - clear and professional',
            language: 'en', locale: 'en-US',
            gender: 'male', style: 'neutral', quality: 'high',
            sample_rate: 24000, speed: 1.0, pitch: 0, volume: 1.0,
            engine: 'edge_tts', engine_voice_id: 'en-US-GuyNeural',
            is_premium: false, is_cloned: false,
            tags: ['free', 'natural', 'male', 'microsoft']
          },
          {
            voice_id: 'edge_jenny',
            name: 'Jenny (Edge)',
            display_name: 'Jenny - Cheerful Female (Free)',
            description: 'Bright, cheerful voice for casual interactions',
            language: 'en', locale: 'en-US',
            gender: 'female', style: 'cheerful', quality: 'high',
            sample_rate: 24000, speed: 1.05, pitch: 2, volume: 1.0,
            engine: 'edge_tts', engine_voice_id: 'en-US-JennyNeural',
            is_premium: false, is_cloned: false,
            tags: ['free', 'cheerful', 'female', 'casual']
          },
          {
            voice_id: 'edge_davis',
            name: 'Davis (Edge)',
            display_name: 'Davis - Calm Male (Free)',
            description: 'Calm, measured male voice for professional use',
            language: 'en', locale: 'en-US',
            gender: 'male', style: 'calm', quality: 'high',
            sample_rate: 24000, speed: 0.95, pitch: -1, volume: 1.0,
            engine: 'edge_tts', engine_voice_id: 'en-US-DavisNeural',
            is_premium: false, is_cloned: false,
            tags: ['free', 'calm', 'male', 'professional']
          },
        ]

        const mockPresets: VoicePreset[] = [
          { id: 'default', name: 'Default (Balanced)', description: 'Balanced settings for general use', voice_id: 'edge_aria', speed: 1.0, pitch: 0, volume: 1.0 },
          { id: 'jarvis_classic', name: 'JARVIS Classic', description: 'The classic JARVIS experience - professional male voice', voice_id: 'jarvis_prime', speed: 0.95, pitch: -2, volume: 1.0, stability: 0.6, similarity_boost: 0.8 },
          { id: 'jarvis_warm', name: 'JARVIS Warm', description: 'Friendly, approachable JARVIS variant', voice_id: 'jarvis_vision', speed: 1.0, pitch: -1, volume: 1.0, stability: 0.5, similarity_boost: 0.75 },
          { id: 'friday_mode', name: 'FRIDAY Mode', description: 'Sharp, efficient female assistant', voice_id: 'friday', speed: 1.05, pitch: 1, volume: 1.0, stability: 0.55, similarity_boost: 0.78 },
          { id: 'tactical', name: 'Tactical (E.D.I.T.H.)', description: 'Military-grade precision voice', voice_id: 'edith', speed: 1.0, pitch: 0, volume: 1.0, stability: 0.7, similarity_boost: 0.85 },
          { id: 'casual', name: 'Casual Friendly', description: 'Cheerful, conversational tone', voice_id: 'edge_jenny', speed: 1.05, pitch: 2, volume: 1.0 },
          { id: 'professional', name: 'Professional', description: 'Calm, measured for business use', voice_id: 'edge_davis', speed: 0.95, pitch: -1, volume: 1.0 },
          { id: 'british', name: 'British Gentleman', description: 'Distinguished British male voice', voice_id: 'edge_ryan', speed: 0.98, pitch: -1, volume: 1.0 },
          { id: 'whisper', name: 'Whisper Mode', description: 'Quiet, intimate for late night', voice_id: 'edge_aria', speed: 0.85, pitch: -3, volume: 0.5 },
          { id: 'energetic', name: 'Energetic', description: 'High energy for motivation', voice_id: 'edge_jenny', speed: 1.15, pitch: 3, volume: 1.0 },
          { id: 'accessibility', name: 'Accessibility (Slow & Clear)', description: 'Slower, clearer for accessibility needs', voice_id: 'edge_guy', speed: 0.8, pitch: 0, volume: 1.0 },
        ]

        setProfiles(mockProfiles)
        setPresets(mockPresets)
        setLoading(false)
      } catch (error) {
        console.error('Failed to load voice data:', error)
        setLoading(false)
      }
    }

    loadVoiceData()
  }, [])

  // Update settings when preset changes
  useEffect(() => {
    const preset = presets.find(p => p.id === selectedPreset)
    if (preset) {
      setSpeed(preset.speed)
      setPitch(preset.pitch)
      setVolume(preset.volume)
      if (preset.stability !== undefined) setStability(preset.stability)
      if (preset.similarity_boost !== undefined) setSimilarityBoost(preset.similarity_boost)
      setSelectedProfile(preset.voice_id)
    }
  }, [selectedPreset, presets])

  // Update settings when profile changes
  useEffect(() => {
    const profile = profiles.find(p => p.voice_id === selectedProfile)
    if (profile) {
      setSpeed(profile.speed)
      setPitch(profile.pitch)
      setVolume(profile.volume)
      if (profile.stability !== undefined) setStability(profile.stability)
      if (profile.similarity_boost !== undefined) setSimilarityBoost(profile.similarity_boost)
    }
  }, [selectedProfile, profiles])

  const getQualityColor = (quality: string) => {
    switch (quality) {
      case 'ultra': return 'text-vega-purple'
      case 'premium': return 'text-vega-gold'
      case 'high': return 'text-vega-green'
      default: return 'text-vega-accent'
    }
  }

  const getQualityBadge = (quality: string) => {
    switch (quality) {
      case 'ultra': return 'bg-vega-purple/20 text-vega-purple'
      case 'premium': return 'bg-vega-gold/20 text-vega-gold'
      case 'high': return 'bg-vega-green/20 text-vega-green'
      default: return 'bg-vega-accent/20 text-vega-accent'
    }
  }

  if (loading) {
    return (
      <div className="glass-panel p-6 space-y-6">
        <h3 className="panel-title">Voice Settings</h3>
        <div className="flex items-center justify-center py-8">
          <div className="animate-spin rounded-full h-8 w-8 border-2 border-vega-accent border-t-transparent" />
        </div>
      </div>
    )
  }

  return (
    <div className="glass-panel p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h3 className="panel-title">Voice Settings</h3>
        <button
          onClick={() => setShowAdvanced(!showAdvanced)}
          className="btn-secondary text-sm"
        >
          {showAdvanced ? 'Hide Advanced' : 'Show Advanced'}
        </button>
      </div>

      {/* Status Indicator */}
      <div className="flex items-center gap-3 p-4 rounded-xl bg-vega-panel/50 border border-vega-border/50">
        <div className={`w-3 h-3 rounded-full ${
          isListening ? 'bg-vega-accent animate-pulse' :
          isSpeaking ? 'bg-vega-green animate-pulse' :
          isProcessing ? 'bg-vega-gold animate-pulse' :
          'bg-vega-border/50'
        }`} />
        <div>
          <p className="font-medium">
            {isListening ? 'Listening...' : isSpeaking ? 'Speaking...' : isProcessing ? 'Processing...' : 'Idle'}
          </p>
          <p className="text-xs text-vega-accent/60">
            {isListening ? 'Say "Hey Jarvis" or click the mic button' : 'Ready'}
          </p>
        </div>
      </div>

      {/* Voice Presets - Quick Select */}
      <div className="space-y-4">
        <h4 className="font-medium text-vega-accent/70 flex items-center gap-2">
          <span className="text-lg">ðŸŽ­</span> Voice Presets
        </h4>
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
          {presets.map(preset => (
            <button
              key={preset.id}
              onClick={() => setSelectedPreset(preset.id)}
              className={`
                p-4 rounded-xl border-2 transition-all duration-200 text-left
                ${selectedPreset === preset.id
                  ? 'border-vega-accent bg-vega-accent/10'
                  : 'border-vega-border/50 hover:border-vega-accent/50'
                }
                group
              `}
            >
              <div className="font-medium text-vega-text">{preset.name}</div>
              <div className="text-xs text-vega-accent/60 mt-1 line-clamp-2">{preset.description}</div>
              {selectedPreset === preset.id && (
                <div className="mt-2 text-xs text-vega-accent">âœ“ Active</div>
              )}
            </button>
          ))}
        </div>
      </div>

      {/* Voice Profiles - Detailed Selection */}
      <div className="space-y-4 pt-4 border-t border-vega-border/50">
        <h4 className="font-medium text-vega-accent/70 flex items-center gap-2">
          <span className="text-lg">ðŸŽ¤</span> Voice Profiles
        </h4>
        <div className="space-y-3 max-h-96 overflow-y-auto">
          {profiles.map(profile => (
            <button
              key={profile.voice_id}
              onClick={() => setSelectedProfile(profile.voice_id)}
              className={`
                w-full p-4 rounded-xl border-2 transition-all duration-200 text-left flex items-center gap-4
                ${selectedProfile === profile.voice_id
                  ? 'border-vega-accent bg-vega-accent/10'
                  : 'border-vega-border/50 hover:border-vega-accent/50'
                }
                group
              `}
            >
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="font-medium text-vega-text">{profile.display_name}</span>
                  {profile.is_premium && (
                    <span className="px-2 py-0.5 rounded text-xs font-medium bg-vega-gold/20 text-vega-gold">PREMIUM</span>
                  )}
                  <span className={`px-2 py-0.5 rounded text-xs font-medium ${getQualityBadge(profile.quality)}`}>
                    {profile.quality.toUpperCase()}
                  </span>
                  <span className="px-2 py-0.5 rounded text-xs text-vega-accent/60 bg-vega-panel/50">
                    {profile.engine.toUpperCase()}
                  </span>
                </div>
                <div className="text-sm text-vega-accent/60 mt-1 line-clamp-1">{profile.description}</div>
                <div className="flex flex-wrap gap-1 mt-2">
                  {profile.tags.slice(0, 4).map(tag => (
                    <span key={tag} className="px-2 py-0.5 rounded text-xs text-vega-border/50 bg-vega-bg/50">
                      {tag}
                    </span>
                  ))}
                </div>
              </div>
              {selectedProfile === profile.voice_id && (
                <div className="text-vega-accent">âœ“</div>
              )}
            </button>
          ))}
        </div>
      </div>

      {/* Advanced Settings */}
      {showAdvanced && (
        <div className="space-y-4 pt-4 border-t border-vega-border/50 bg-vega-panel/30 rounded-xl p-4">
          <h4 className="font-medium text-vega-accent/70 flex items-center gap-2">
            <span className="text-lg">âš™ï¸</span> Advanced Audio Settings
          </h4>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Speed */}
            <div className="space-y-2">
              <label className="flex items-center justify-between text-sm text-vega-accent/70">
                <span>Speed</span>
                <span className="font-mono text-vega-accent">{speed.toFixed(2)}x</span>
              </label>
              <input
                type="range"
                min="0.5"
                max="2.0"
                step="0.05"
                value={speed}
                onChange={(e) => setSpeed(parseFloat(e.target.value))}
                className="w-full h-2 bg-vega-bg/50 rounded-full appearance-none accent-vega-accent cursor-pointer"
              />
            </div>

            {/* Pitch */}
            <div className="space-y-2">
              <label className="flex items-center justify-between text-sm text-vega-accent/70">
                <span>Pitch</span>
                <span className="font-mono text-vega-accent">{pitch >= 0 ? '+' : ''}{pitch.toFixed(1)} st</span>
              </label>
              <input
                type="range"
                min="-12"
                max="12"
                step="0.5"
                value={pitch}
                onChange={(e) => setPitch(parseFloat(e.target.value))}
                className="w-full h-2 bg-vega-bg/50 rounded-full appearance-none accent-vega-accent cursor-pointer"
              />
            </div>

            {/* Volume */}
            <div className="space-y-2">
              <label className="flex items-center justify-between text-sm text-vega-accent/70">
                <span>Volume</span>
                <span className="font-mono text-vega-accent">{Math.round(volume * 100)}%</span>
              </label>
              <input
                type="range"
                min="0"
                max="2"
                step="0.05"
                value={volume}
                onChange={(e) => setVolume(parseFloat(e.target.value))}
                className="w-full h-2 bg-vega-bg/50 rounded-full appearance-none accent-vega-accent cursor-pointer"
              />
            </div>

            {/* Stability (ElevenLabs) */}
            <div className="space-y-2">
              <label className="flex items-center justify-between text-sm text-vega-accent/70">
                <span>Stability</span>
                <span className="font-mono text-vega-accent">{stability.toFixed(2)}</span>
              </label>
              <input
                type="range"
                min="0"
                max="1"
                step="0.05"
                value={stability}
                onChange={(e) => setStability(parseFloat(e.target.value))}
                className="w-full h-2 bg-vega-bg/50 rounded-full appearance-none accent-vega-accent cursor-pointer"
              />
              <p className="text-xs text-vega-border/50">Higher = more consistent, less expressive</p>
            </div>

            {/* Similarity Boost (ElevenLabs) */}
            <div className="space-y-2">
              <label className="flex items-center justify-between text-sm text-vega-accent/70">
                <span>Similarity Boost</span>
                <span className="font-mono text-vega-accent">{similarityBoost.toFixed(2)}</span>
              </label>
              <input
                type="range"
                min="0"
                max="1"
                step="0.05"
                value={similarityBoost}
                onChange={(e) => setSimilarityBoost(parseFloat(e.target.value))}
                className="w-full h-2 bg-vega-bg/50 rounded-full appearance-none accent-vega-accent cursor-pointer"
              />
              <p className="text-xs text-vega-border/50">Higher = closer to original voice</p>
            </div>

            {/* Test Button */}
            <div className="md:col-span-2">
              <button className="btn-primary w-full py-3">
                ðŸ”Š Test Current Settings
              </button>
            </div>

            {/* Apply Button */}
            <div className="md:col-span-2">
              <button className="btn-secondary w-full py-3">
                âœ… Apply & Save Settings
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Wake Word Settings */}
      <div className="pt-4 border-t border-vega-border/50 space-y-4">
        <h4 className="font-medium text-vega-accent/70">Wake Word</h4>
        <div className="flex items-center gap-3">
          <input
            type="text"
            value="hey jarvis"
            className="input-primary flex-1"
            readOnly
          />
          <button className="btn-secondary text-sm px-3 py-1">Change</button>
        </div>

        <div className="flex items-center gap-3">
          <input
            type="checkbox"
            id="clap-detection"
            checked={settings.clapDetection}
            className="w-4 h-4 accent-vega-accent rounded border-vega-border/50"
          />
          <label htmlFor="clap-detection" className="text-sm text-vega-accent/70">
            Clap Detection
          </label>
        </div>

        <div className="flex items-center gap-3">
          <input
            type="checkbox"
            id="barge-in"
            checked={settings.bargeInEnabled}
            className="w-4 h-4 accent-vega-accent rounded border-vega-border/50"
          />
          <label htmlFor="barge-in" className="text-sm text-vega-accent/70">
            Barge-in (interrupt while speaking)
          </label>
        </div>
      </div>
    </div>
  )
}
