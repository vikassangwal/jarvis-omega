/*
JARVIS OMEGA - Voice Button & Voice Settings Panel
===================================================
Animated voice activation button with real-time state visualization
and live backend-connected voice profile/preset controls.
*/
import { useState, useEffect, useRef, useCallback } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'
import {
  Mic,
  Volume2,
  Loader2,
  Waves,
  Sparkles,
  Sliders,
  Check,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  ShieldOff,
  ShieldCheck,
} from 'lucide-react'
import { getVoiceApi, type VoiceProfile, type VoicePreset } from '@/services/voiceApi'

interface VoiceButtonProps {
  size?: 'sm' | 'md' | 'lg'
  onClick?: () => void
  showLabel?: boolean
}

export function VoiceButton({ size = 'md', onClick, showLabel = true }: VoiceButtonProps) {
  const { isListening, isSpeaking, isProcessing, voiceVolume, mediaConsent, requestMediaConsent } =
    useVegaStore((state) => ({
      isListening: state.isListening,
      isSpeaking: state.isSpeaking,
      isProcessing: state.isProcessing,
      voiceVolume: state.voiceVolume,
      mediaConsent: state.mediaConsent,
      requestMediaConsent: state.requestMediaConsent,
    }))

  const [pulseScale, setPulseScale] = useState(1)
  const pulseRef = useRef<number | null>(null)

  useEffect(() => {
    if (isListening) {
      pulseRef.current = window.setInterval(() => {
        setPulseScale((prev) => (prev === 1 ? 1.1 : 1))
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
    if (!isListening && !mediaConsent.microphone) {
      requestMediaConsent('microphone')
      return
    }
    if (onClick) {
      onClick()
    } else {
      window.dispatchEvent(new CustomEvent('jarvis:voice-toggle'))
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
          ariaLabel: 'Stop listening',
        }
      case 'speaking':
        return {
          bg: 'bg-vega-green/20',
          border: 'border-vega-green/50',
          icon: <Volume2 className="w-6 h-6" />,
          color: 'text-vega-green',
          pulse: true,
          label: 'Speaking...',
          ariaLabel: 'Stop speaking',
        }
      case 'processing':
        return {
          bg: 'bg-vega-gold/20',
          border: 'border-vega-gold/50',
          icon: <Loader2 className="w-6 h-6 animate-spin" />,
          color: 'text-vega-gold',
          pulse: false,
          label: 'Thinking...',
          ariaLabel: 'Processing',
        }
      default:
        return {
          bg: 'bg-vega-panel/50',
          border: 'border-vega-border/50',
          icon: <Mic className="w-6 h-6" />,
          color: 'text-vega-accent/60',
          pulse: false,
          label: showLabel ? 'Tap to speak' : '',
          ariaLabel: 'Start listening',
        }
    }
  }

  const config = getStateConfig()

  return (
    <button
      onClick={handleClick}
      className={`
        relative flex items-center justify-center rounded-2xl border transition-all duration-300
        ${config.bg} ${config.border} ${config.pulse ? 'animate-pulse-ring' : ''}
        ${sizeClasses[size]} focus:outline-none focus:ring-2 focus:ring-vega-accent/50
        hover:shadow-lg hover:shadow-vega-accent/20
        active:scale-95
        group
      `}
      aria-label={config.ariaLabel}
      title={config.label || config.ariaLabel}
    >
      {/* Main Icon */}
      <div className="flex items-center justify-center transition-transform duration-300 group-hover:scale-110">
        <span className={config.color} style={{ transform: `scale(${pulseScale})` }}>
          {config.icon}
        </span>
      </div>

      {/* Pulse Ring Animation */}
      {config.pulse && (
        <div className="absolute inset-0 rounded-2xl border-2 border-current animate-pulse-ring opacity-50" />
      )}

      {/* Status Ring */}
      <div className="absolute inset-0 rounded-2xl border border-current opacity-20" />

      {/* Volume Indicator */}
      {(isSpeaking || isListening) && (
        <div className="absolute bottom-full right-0 mb-2 flex items-center gap-1 px-2 py-1 rounded-lg bg-vega-bg/90 backdrop-blur-sm border border-vega-border/50">
          <Volume2 className="w-3 h-3 text-vega-accent/60" />
          <div className="w-16 h-1.5 bg-vega-bg/50 rounded-full overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-vega-accent to-vega-gold rounded-full transition-all duration-100"
              style={{ width: `${Math.min(100, Math.max(0, voiceVolume * 100))}%` }}
            />
          </div>
        </div>
      )}

      {/* Status Tooltip */}
      {config.label && (
        <span className="pointer-events-none absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2 py-1 rounded bg-vega-bg/90 backdrop-blur-sm text-xs font-medium text-vega-accent/80 whitespace-nowrap opacity-0 group-hover:opacity-100 transition-opacity duration-200">
          {config.label}
        </span>
      )}
    </button>
  )
}

// =============================================================================
// VOLUME SLIDER COMPONENT (for settings)
// =============================================================================

export function VolumeSlider({
  value,
  onChange,
  label = 'Volume',
}: {
  value: number
  onChange: (v: number) => void
  label?: string
}) {
  return (
    <div className="flex items-center gap-3">
      <label className="text-sm text-vega-accent/70 min-w-[80px]">{label}</label>
      <div className="flex items-center gap-2 flex-1">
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

export function MicrophoneSelector({
  selectedDevice,
  onChange,
  devices,
}: {
  selectedDevice: string
  onChange: (id: string) => void
  devices: Array<{ id: string; label: string }>
}) {
  return (
    <div className="space-y-2">
      <label className="text-sm text-vega-accent/70">Microphone</label>
      <select
        value={selectedDevice}
        onChange={(e) => onChange(e.target.value)}
        className="w-full input-primary"
      >
        {devices.map((device) => (
          <option key={device.id} value={device.id}>
            {device.label}
          </option>
        ))}
      </select>
    </div>
  )
}

// =============================================================================
// ENHANCED VOICE SETTINGS PANEL
// =============================================================================

export function VoiceSettingsPanel() {
  const { settings, updateSettings, updateVoiceSettings } = useSettingsStore()
  const {
    isListening,
    isSpeaking,
    isProcessing,
    addNotification,
    mediaConsent,
    requestMediaConsent,
    revokeMediaConsent,
  } = useVegaStore((state) => ({
    isListening: state.isListening,
    isSpeaking: state.isSpeaking,
    isProcessing: state.isProcessing,
    addNotification: state.addNotification,
    mediaConsent: state.mediaConsent,
    requestMediaConsent: state.requestMediaConsent,
    revokeMediaConsent: state.revokeMediaConsent,
  }))

  const [selectedPreset, setSelectedPreset] = useState<string>('jarvis_classic')
  const [selectedProfile, setSelectedProfile] = useState<string>('jarvis_prime')
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [speed, setSpeed] = useState(settings.voiceSpeed || 1.0)
  const [pitch, setPitch] = useState(settings.voicePitch || 0)
  const [volume, setVolume] = useState(settings.voiceVolume ?? 1.0)
  const [stability, setStability] = useState(0.5)
  const [similarityBoost, setSimilarityBoost] = useState(0.75)
  const [wakeWordInput, setWakeWordInput] = useState(settings.wakeWord || 'hey jarvis')
  const [profiles, setProfiles] = useState<VoiceProfile[]>([])
  const [presets, setPresets] = useState<VoicePreset[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [statusMessage, setStatusMessage] = useState<{ type: 'error' | 'success'; text: string } | null>(null)

  useEffect(() => {
    setWakeWordInput(settings.wakeWord || 'hey jarvis')
  }, [settings.wakeWord])

  const loadVoiceData = useCallback(async () => {
    setLoading(true)
    setStatusMessage(null)
    const api = getVoiceApi()

    const [profilesRes, presetsRes, settingsRes] = await Promise.allSettled([
      api.getProfiles(),
      api.getPresets(),
      api.getSettings(),
    ])

    const errors: string[] = []

    if (profilesRes.status === 'fulfilled') {
      setProfiles(profilesRes.value)
    } else {
      errors.push('profiles')
    }

    if (presetsRes.status === 'fulfilled') {
      setPresets(presetsRes.value)
    } else {
      errors.push('presets')
    }

    if (settingsRes.status === 'fulfilled') {
      const s = settingsRes.value
      setSelectedPreset(s.voice_preset)
      setSelectedProfile(s.voice_profile_id)
      setSpeed(s.tts_speed)
      setPitch(s.tts_pitch)
      setVolume(s.tts_volume)
      if (s.tts_stability !== undefined) setStability(s.tts_stability)
      if (s.tts_similarity_boost !== undefined) setSimilarityBoost(s.tts_similarity_boost)
    } else {
      errors.push('settings')
    }

    if (errors.length > 0) {
      setStatusMessage({
        type: 'error',
        text: `Failed to load voice ${errors.join(', ')} from backend.`,
      })
    }

    setLoading(false)
  }, [])

  useEffect(() => {
    void loadVoiceData()
  }, [loadVoiceData])

  const handleSelectPreset = async (preset: VoicePreset) => {
    setSelectedPreset(preset.id)
    setSelectedProfile(preset.voice_id)
    setSpeed(preset.speed)
    setPitch(preset.pitch)
    setVolume(preset.volume)
    if (preset.stability !== undefined) setStability(preset.stability)
    if (preset.similarity_boost !== undefined) setSimilarityBoost(preset.similarity_boost)

    updateVoiceSettings({
      voicePreset: preset.id,
      voiceProfileId: preset.voice_id,
      ttsSpeed: preset.speed,
      ttsPitch: preset.pitch,
      ttsVolume: preset.volume,
    })

    try {
      await getVoiceApi().setPreset(preset.id)
      setStatusMessage({ type: 'success', text: `Activated preset "${preset.name}".` })
    } catch (err) {
      setStatusMessage({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to apply preset on backend.',
      })
    }
  }

  const handleSelectProfile = async (profile: VoiceProfile) => {
    setSelectedProfile(profile.voice_id)
    setSpeed(profile.speed)
    setPitch(profile.pitch)
    setVolume(profile.volume)
    if (profile.stability !== undefined) setStability(profile.stability)
    if (profile.similarity_boost !== undefined) setSimilarityBoost(profile.similarity_boost)

    updateSettings({
      voiceId: profile.voice_id,
      voiceProvider: profile.engine,
      voiceSpeed: profile.speed,
      voicePitch: profile.pitch,
      voiceVolume: profile.volume,
    })

    try {
      await getVoiceApi().setProfile(profile.voice_id)
      setStatusMessage({ type: 'success', text: `Selected voice "${profile.display_name}".` })
    } catch (err) {
      setStatusMessage({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to apply voice profile on backend.',
      })
    }
  }

  const handleTestSettings = async () => {
    setTesting(true)
    setStatusMessage(null)
    const sampleText = 'Hello, I am JARVIS OMEGA. Voice synthesis systems are online.'

    try {
      const api = getVoiceApi()
      const res = await api.synthesizeWithProfile(sampleText, selectedProfile, {
        speed,
        pitch,
        volume,
      })
      if (!res.audio_base64) {
        throw new Error('Empty audio payload returned')
      }
      await api.playAudioBase64(res.audio_base64, res.sample_rate)
      setStatusMessage({ type: 'success', text: `Preview played via ${res.engine}.` })
    } catch (err) {
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel()
        const utterance = new SpeechSynthesisUtterance(sampleText)
        utterance.rate = speed
        utterance.pitch = Math.max(0.5, Math.min(2, 1 + pitch / 10))
        utterance.volume = Math.max(0, Math.min(1, volume))
        window.speechSynthesis.speak(utterance)
        setStatusMessage({
          type: 'success',
          text: 'Backend TTS unavailable; played preview via browser speechSynthesis.',
        })
      } else {
        setStatusMessage({
          type: 'error',
          text: err instanceof Error ? err.message : 'Failed to test voice settings.',
        })
      }
    } finally {
      setTesting(false)
    }
  }

  const handleApplyAndSave = async () => {
    setSaving(true)
    setStatusMessage(null)

    const activeProfile = profiles.find((p) => p.voice_id === selectedProfile)
    updateVoiceSettings({
      voicePreset: selectedPreset,
      voiceProfileId: selectedProfile,
      ttsSpeed: speed,
      ttsPitch: pitch,
      ttsVolume: volume,
      ttsStability: stability,
      ttsSimilarityBoost: similarityBoost,
      ...(activeProfile?.engine ? { ttsEngine: activeProfile.engine } : {}),
    })
    updateSettings({
      voiceId: selectedProfile,
      voiceSpeed: speed,
      voicePitch: pitch,
      voiceVolume: volume,
      ...(activeProfile?.engine ? { voiceProvider: activeProfile.engine } : {}),
    })

    try {
      await getVoiceApi().updateSettings({
        voice_preset: selectedPreset,
        voice_profile_id: selectedProfile,
        tts_speed: speed,
        tts_pitch: pitch,
        tts_volume: volume,
        tts_stability: stability,
        tts_similarity_boost: similarityBoost,
        ...(activeProfile?.engine ? { tts_engine: activeProfile.engine } : {}),
      })
      setStatusMessage({ type: 'success', text: 'Voice settings saved to backend.' })
      addNotification({
        type: 'success',
        title: 'Voice Settings Saved',
        message: `Profile "${selectedProfile}" updated (${speed.toFixed(2)}x speed).`,
      })
    } catch (err) {
      setStatusMessage({
        type: 'error',
        text: err instanceof Error ? err.message : 'Saved locally; backend PATCH /api/voice/settings failed.',
      })
    } finally {
      setSaving(false)
    }
  }

  const handleSaveWakeWord = () => {
    const cleaned = wakeWordInput.trim() || 'hey jarvis'
    setWakeWordInput(cleaned)
    updateSettings({ wakeWord: cleaned })
    setStatusMessage({ type: 'success', text: `Wake word updated to "${cleaned}".` })
  }

  const getQualityBadge = (quality: string) => {
    switch (quality) {
      case 'ultra':
        return 'bg-vega-purple/20 text-vega-purple'
      case 'premium':
        return 'bg-vega-gold/20 text-vega-gold'
      case 'high':
        return 'bg-vega-green/20 text-vega-green'
      default:
        return 'bg-vega-accent/20 text-vega-accent'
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
      <div className="flex items-center justify-between gap-2">
        <h3 className="panel-title">Voice Settings</h3>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadVoiceData()}
            className="btn-secondary text-sm inline-flex items-center gap-1.5"
            title="Reload from backend"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Reload
          </button>
          <button
            type="button"
            onClick={() => setShowAdvanced(!showAdvanced)}
            className="btn-secondary text-sm"
          >
            {showAdvanced ? 'Hide Advanced' : 'Show Advanced'}
          </button>
        </div>
      </div>

      {statusMessage && (
        <div
          className={`flex items-center gap-2 px-3 py-2 rounded-lg border text-xs ${
            statusMessage.type === 'error'
              ? 'bg-vega-red/10 border-vega-red/40 text-vega-red'
              : 'bg-vega-green/10 border-vega-green/40 text-vega-green'
          }`}
        >
          {statusMessage.type === 'error' ? (
            <AlertCircle className="w-4 h-4 shrink-0" />
          ) : (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          )}
          <span>{statusMessage.text}</span>
        </div>
      )}

      {/* Status Indicator */}
      <div className="flex items-center gap-3 p-4 rounded-xl bg-vega-panel/50 border border-vega-border/50">
        <div
          className={`w-3 h-3 rounded-full ${
            isListening
              ? 'bg-vega-accent animate-pulse'
              : isSpeaking
                ? 'bg-vega-green animate-pulse'
                : isProcessing
                  ? 'bg-vega-gold animate-pulse'
                  : 'bg-vega-border/50'
          }`}
        />
        <div>
          <p className="font-medium">
            {isListening ? 'Listening...' : isSpeaking ? 'Speaking...' : isProcessing ? 'Processing...' : 'Idle'}
          </p>
          <p className="text-xs text-vega-accent/60">
            {isListening ? `Listening for "${settings.wakeWord || 'hey jarvis'}" or speech` : 'Ready'}
          </p>
        </div>
      </div>

      {/* Voice Presets - Quick Select */}
      <div className="space-y-4">
        <h4 className="font-medium text-vega-accent/70 flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-vega-accent" />
          <span>Voice Presets</span>
        </h4>
        {presets.length === 0 ? (
          <p className="text-xs text-vega-accent/50">No presets available from backend.</p>
        ) : (
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
            {presets.map((preset) => (
              <button
                type="button"
                key={preset.id}
                onClick={() => void handleSelectPreset(preset)}
                className={`
                  p-4 rounded-xl border-2 transition-all duration-200 text-left
                  ${
                    selectedPreset === preset.id
                      ? 'border-vega-accent bg-vega-accent/10'
                      : 'border-vega-border/50 hover:border-vega-accent/50'
                  }
                  group
                `}
              >
                <div className="font-medium text-white">{preset.name}</div>
                <div className="text-xs text-vega-accent/60 mt-1 line-clamp-2">{preset.description}</div>
                {selectedPreset === preset.id && (
                  <div className="mt-2 text-xs text-vega-accent inline-flex items-center gap-1">
                    <Check className="w-3.5 h-3.5" />
                    <span>Active</span>
                  </div>
                )}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Voice Profiles - Detailed Selection */}
      <div className="space-y-4 pt-4 border-t border-vega-border/50">
        <h4 className="font-medium text-vega-accent/70 flex items-center gap-2">
          <Mic className="w-4 h-4 text-vega-accent" />
          <span>Voice Profiles</span>
        </h4>
        {profiles.length === 0 ? (
          <p className="text-xs text-vega-accent/50">No voice profiles available from backend.</p>
        ) : (
          <div className="space-y-3 max-h-96 overflow-y-auto">
            {profiles.map((profile) => (
              <button
                type="button"
                key={profile.voice_id}
                onClick={() => void handleSelectProfile(profile)}
                className={`
                  w-full p-4 rounded-xl border-2 transition-all duration-200 text-left flex items-center gap-4
                  ${
                    selectedProfile === profile.voice_id
                      ? 'border-vega-accent bg-vega-accent/10'
                      : 'border-vega-border/50 hover:border-vega-accent/50'
                  }
                  group
                `}
              >
                <div className="flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-white">{profile.display_name}</span>
                    {profile.is_premium && (
                      <span className="px-2 py-0.5 rounded text-xs font-medium bg-vega-gold/20 text-vega-gold">
                        PREMIUM
                      </span>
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
                    {profile.tags.slice(0, 4).map((tag) => (
                      <span key={tag} className="px-2 py-0.5 rounded text-xs text-vega-accent/50 bg-vega-bg/50">
                        {tag}
                      </span>
                    ))}
                  </div>
                </div>
                {selectedProfile === profile.voice_id && (
                  <Check className="w-4 h-4 text-vega-accent shrink-0" />
                )}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Advanced Settings */}
      {showAdvanced && (
        <div className="space-y-4 pt-4 border-t border-vega-border/50 bg-vega-panel/30 rounded-xl p-4">
          <h4 className="font-medium text-vega-accent/70 flex items-center gap-2">
            <Sliders className="w-4 h-4 text-vega-accent" />
            <span>Advanced Audio Settings</span>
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
                <span className="font-mono text-vega-accent">
                  {pitch >= 0 ? '+' : ''}
                  {pitch.toFixed(1)} st
                </span>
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
              <p className="text-xs text-vega-accent/40">Higher = more consistent, less expressive</p>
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
              <p className="text-xs text-vega-accent/40">Higher = closer to original voice</p>
            </div>

            {/* Test Button */}
            <div className="md:col-span-2">
              <button
                type="button"
                onClick={() => void handleTestSettings()}
                disabled={testing}
                className="btn-primary w-full py-3 inline-flex items-center justify-center gap-2"
              >
                <Volume2 className="w-4 h-4" />
                <span>{testing ? 'Synthesizing...' : 'Test Current Settings'}</span>
              </button>
            </div>

            {/* Apply Button */}
            <div className="md:col-span-2">
              <button
                type="button"
                onClick={() => void handleApplyAndSave()}
                disabled={saving}
                className="btn-secondary w-full py-3 inline-flex items-center justify-center gap-2"
              >
                <CheckCircle2 className="w-4 h-4" />
                <span>{saving ? 'Saving...' : 'Apply & Save Settings'}</span>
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
            value={wakeWordInput}
            onChange={(e) => setWakeWordInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleSaveWakeWord()
            }}
            className="input-primary flex-1"
            placeholder="hey jarvis"
          />
          <button
            type="button"
            onClick={handleSaveWakeWord}
            className="btn-secondary text-sm px-3 py-1.5"
          >
            Save
          </button>
        </div>

        <div className="flex items-center gap-3">
          <input
            type="checkbox"
            id="clap-detection"
            checked={settings.clapDetection}
            onChange={(e) => updateSettings({ clapDetection: e.target.checked })}
            className="w-4 h-4 accent-vega-accent rounded border-vega-border/50"
          />
          <label htmlFor="clap-detection" className="text-sm text-vega-accent/70 cursor-pointer">
            Clap Detection
          </label>
        </div>

        <div className="flex items-center gap-3">
          <input
            type="checkbox"
            id="barge-in"
            checked={settings.bargeInEnabled}
            onChange={(e) => updateSettings({ bargeInEnabled: e.target.checked })}
            className="w-4 h-4 accent-vega-accent rounded border-vega-border/50"
          />
          <label htmlFor="barge-in" className="text-sm text-vega-accent/70 cursor-pointer">
            Barge-in (interrupt while speaking)
          </label>
        </div>

        <div className="flex items-center justify-between gap-3 pt-2 border-t border-vega-border/40">
          <div className="flex items-center gap-2 text-xs">
            {mediaConsent.microphone ? (
              <>
                <ShieldCheck className="w-4 h-4 text-vega-green" />
                <span className="text-vega-green">Microphone session consent granted</span>
              </>
            ) : (
              <>
                <ShieldOff className="w-4 h-4 text-vega-amber" />
                <span className="text-vega-accent/70">Microphone requires explicit consent</span>
              </>
            )}
          </div>
          {mediaConsent.microphone ? (
            <button
              type="button"
              onClick={() => revokeMediaConsent('microphone')}
              className="px-2.5 py-1 rounded-lg border border-vega-red/40 bg-vega-red/15 text-xs text-vega-red hover:bg-vega-red/25 transition-colors"
            >
              Revoke Mic Consent
            </button>
          ) : (
            <button
              type="button"
              onClick={() => requestMediaConsent('microphone')}
              className="px-2.5 py-1 rounded-lg border border-vega-accent/40 bg-vega-accent/15 text-xs text-vega-accent hover:bg-vega-accent/25 transition-colors"
            >
              Grant Mic Consent
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
