/**
 * JARVIS OMEGA - Voice API Service
 * =================================
 * Frontend service to communicate with backend voice system
 */

import { getAuthHeaders, getWebSocketProtocols } from '../utils/api'

const isTauriEnv =
  typeof window !== 'undefined' &&
  Boolean((window as any).__TAURI__ || (window as any).__TAURI_INTERNALS__)

const API_BASE =
  import.meta.env.VITE_API_URL || (isTauriEnv ? 'http://127.0.0.1:8080' : '')

function resolveWsBase(): string {
  if (import.meta.env.VITE_WS_URL) return import.meta.env.VITE_WS_URL
  if (isTauriEnv || typeof window === 'undefined' || !window.location.host) {
    return 'ws://127.0.0.1:8080'
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}`
}

const WS_BASE = resolveWsBase()

// =============================================================================
// TYPES
// =============================================================================

export interface VoiceProfile {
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

export interface VoicePreset {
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

export interface VoiceSettings {
  voice_preset: string
  voice_profile_id: string
  tts_speed: number
  tts_pitch: number
  tts_volume: number
  tts_stability?: number
  tts_similarity_boost?: number
  tts_style_exaggeration?: number
  tts_normalize: boolean
  tts_add_padding: boolean
  tts_engine: string
}

export interface SynthesizeRequest {
  text: string
  language?: string
  voice?: string
  preset?: string
  speed?: number
  pitch?: number
  volume?: number
  stability?: number
  similarity_boost?: number
  style_exaggeration?: number
  normalize?: boolean
  add_padding?: boolean
  engine?: string
}

export interface SynthesizeResponse {
  audio_base64: string
  sample_rate: number
  duration: number
  voice_id: string
  engine: string
}

export interface VoiceStatus {
  state: 'sleeping' | 'listening' | 'processing' | 'speaking' | 'barge_in'
  running: boolean
  config: VoiceSettings
  components: {
    wake_word: any
    stt: any
    tts: any
  }
}

export interface VoiceEnginesResponse {
  primary_engine: string
  fallback_engines: string[]
  available_engines: string[]
  supported_languages: number
}

export interface TranscribeRequest {
  audio_base64: string
  mime_type?: string
  language?: string
}

export interface TranscribeResponse {
  ok: boolean
  text: string
  engine?: string
  language?: string
  error?: string
}

// =============================================================================
// API CLIENT
// =============================================================================

class VoiceApiClient {
  private baseUrl: string
  private wsUrl: string
  private ws: WebSocket | null = null
  private messageHandlers: Map<string, (data: any) => void> = new Map()
  private reconnectAttempts = 0
  private maxReconnectAttempts = 5
  private reconnectDelay = 1000

  constructor(baseUrl: string = API_BASE, wsUrl: string = WS_BASE) {
    this.baseUrl = baseUrl
    this.wsUrl = wsUrl
  }

  // -------------------------------------------------------------------------
  // HTTP METHODS
  // -------------------------------------------------------------------------

  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const url = `${this.baseUrl}/api/voice${endpoint}`
    const response = await fetch(url, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...getAuthHeaders(),
        ...options.headers,
      },
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Unknown error' }))
      throw new Error(error.detail || `HTTP ${response.status}`)
    }

    return response.json()
  }

  // Voice Profiles
  async getProfiles(language?: string): Promise<VoiceProfile[]> {
    const params = language ? `?language=${encodeURIComponent(language)}` : ''
    return this.request<VoiceProfile[]>(`/profiles${params}`)
  }

  async getProfile(voiceId: string): Promise<VoiceProfile> {
    return this.request<VoiceProfile>(`/profiles/${encodeURIComponent(voiceId)}`)
  }

  async searchProfiles(params: {
    query?: string
    language?: string
    gender?: string
    style?: string
    quality?: string
    premium_only?: boolean
    free_only?: boolean
  }): Promise<VoiceProfile[]> {
    const searchParams = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined) searchParams.append(key, String(value))
    })
    return this.request<VoiceProfile[]>(`/profiles/search?${searchParams}`)
  }

  // Voice Presets
  async getPresets(): Promise<VoicePreset[]> {
    return this.request<VoicePreset[]>('/presets')
  }

  async getPreset(presetId: string): Promise<VoicePreset> {
    return this.request<VoicePreset>(`/presets/${encodeURIComponent(presetId)}`)
  }

  // Synthesis & Transcription
  async synthesize(request: SynthesizeRequest): Promise<SynthesizeResponse> {
    return this.request<SynthesizeResponse>('/synthesize', {
      method: 'POST',
      body: JSON.stringify(request),
    })
  }

  async synthesizeWithProfile(
    text: string,
    profileId: string,
    options: Partial<SynthesizeRequest> = {}
  ): Promise<SynthesizeResponse> {
    const searchParams = new URLSearchParams({ text })
    if (options.language) searchParams.set('language', options.language)
    if (options.speed !== undefined) searchParams.set('speed', String(options.speed))
    if (options.pitch !== undefined) searchParams.set('pitch', String(options.pitch))
    if (options.volume !== undefined) searchParams.set('volume', String(options.volume))

    return this.request<SynthesizeResponse>(
      `/synthesize/profile/${encodeURIComponent(profileId)}?${searchParams.toString()}`,
      { method: 'POST' }
    )
  }

  async transcribe(request: TranscribeRequest): Promise<TranscribeResponse> {
    return this.request<TranscribeResponse>('/transcribe', {
      method: 'POST',
      body: JSON.stringify(request),
    })
  }

  // Voice Manager Settings
  async getSettings(): Promise<VoiceSettings> {
    return this.request<VoiceSettings>('/settings')
  }

  async updateSettings(settings: Partial<VoiceSettings>): Promise<VoiceSettings> {
    return this.request<VoiceSettings>('/settings', {
      method: 'PATCH',
      body: JSON.stringify(settings),
    })
  }

  async setPreset(presetId: string): Promise<{ success: boolean }> {
    return this.request<{ success: boolean }>(`/settings/preset/${encodeURIComponent(presetId)}`, {
      method: 'POST',
    })
  }

  async setProfile(profileId: string): Promise<{ success: boolean }> {
    return this.request<{ success: boolean }>(`/settings/profile/${encodeURIComponent(profileId)}`, {
      method: 'POST',
    })
  }

  // Status
  async getStatus(): Promise<VoiceStatus> {
    return this.request<VoiceStatus>('/status')
  }

  // TTS Engines
  async getEngines(): Promise<VoiceEnginesResponse> {
    return this.request<VoiceEnginesResponse>('/engines')
  }

  // Health
  async healthCheck(): Promise<{ status: string; engines: string[] }> {
    return this.request<{ status: string; engines: string[] }>('/health')
  }

  // -------------------------------------------------------------------------
  // WEBSOCKET (Real-time Audio Streaming)
  // -------------------------------------------------------------------------

  private manualDisconnect = false

  connectWebSocket(onMessage: (data: any) => void, onOpen?: () => void, onClose?: () => void): void {
    if (this.ws?.readyState === WebSocket.OPEN || this.ws?.readyState === WebSocket.CONNECTING) {
      return
    }

    this.manualDisconnect = false
    const protocols = getWebSocketProtocols()
    this.ws = protocols.length > 0
      ? new WebSocket(`${this.wsUrl}/api/voice/ws`, protocols)
      : new WebSocket(`${this.wsUrl}/api/voice/ws`)

    this.ws.onopen = () => {
      console.log('[VoiceAPI] WebSocket connected')
      this.reconnectAttempts = 0
      onOpen?.()
    }

    this.ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)
        onMessage(data)

        // Handle specific message types
        const handler = this.messageHandlers.get(data.type)
        if (handler) {
          handler(data)
        }
      } catch (error) {
        console.error('[VoiceAPI] WebSocket message parse error:', error)
      }
    }

    this.ws.onclose = () => {
      console.log('[VoiceAPI] WebSocket disconnected')
      onClose?.()
      if (!this.manualDisconnect) {
        this.attemptReconnect(onMessage, onOpen, onClose)
      }
    }

    this.ws.onerror = (error) => {
      console.error('[VoiceAPI] WebSocket error:', error)
    }
  }

  private attemptReconnect(onMessage: (data: any) => void, onOpen?: () => void, onClose?: () => void): void {
    if (this.reconnectAttempts >= this.maxReconnectAttempts) {
      console.error('[VoiceAPI] Max reconnect attempts reached')
      return
    }

    this.reconnectAttempts++
    const delay = this.reconnectDelay * Math.pow(2, this.reconnectAttempts - 1)

    console.log(`[VoiceAPI] Reconnecting in ${delay}ms (attempt ${this.reconnectAttempts})`)
    setTimeout(() => {
      this.connectWebSocket(onMessage, onOpen, onClose)
    }, delay)
  }

  disconnectWebSocket(): void {
    this.manualDisconnect = true
    if (this.ws) {
      this.ws.close()
      this.ws = null
    }
  }

  // Send audio chunk for STT
  sendAudioChunk(audioData: ArrayBuffer): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(audioData)
    }
  }

  // Send text for TTS streaming
  sendTextForTTS(text: string, options: Partial<SynthesizeRequest> = {}): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({
        type: 'synthesize',
        text,
        ...options,
      }))
    }
  }

  // Subscribe to specific message types
  onMessageType(type: string, handler: (data: any) => void): () => void {
    this.messageHandlers.set(type, handler)
    return () => this.messageHandlers.delete(type)
  }

  // -------------------------------------------------------------------------
  // AUDIO PLAYBACK HELPERS
  // -------------------------------------------------------------------------

  private audioContext: AudioContext | null = null

  private getAudioContext(): AudioContext {
    if (!this.audioContext) {
      this.audioContext = new (window.AudioContext || (window as any).webkitAudioContext)()
    }
    return this.audioContext
  }

  async playAudioBase64(base64: string, _sampleRate: number = 24000): Promise<void> {
    const binaryString = atob(base64)
    const bytes = new Uint8Array(binaryString.length)
    for (let i = 0; i < binaryString.length; i++) {
      bytes[i] = binaryString.charCodeAt(i)
    }

    // Assume WAV format, decode
    const audioContext = this.getAudioContext()
    const audioBuffer = await audioContext.decodeAudioData(bytes.buffer)
    await this.playAudioBuffer(audioBuffer)
  }

  async playAudioBuffer(audioBuffer: AudioBuffer): Promise<void> {
    return new Promise((resolve) => {
      const audioContext = this.getAudioContext()
      const source = audioContext.createBufferSource()
      source.buffer = audioBuffer
      source.connect(audioContext.destination)
      source.onended = () => resolve()
      source.start(0)
    })
  }

  async playAudioStream(stream: ReadableStream<Uint8Array>): Promise<void> {
    // For streaming playback, use MediaSource or AudioWorklet
    // This is a simplified version
    const reader = stream.getReader()
    const chunks: Uint8Array[] = []

    let reading = true
    while (reading) {
      const { done, value } = await reader.read()
      if (done) {
        reading = false
      } else if (value) {
        chunks.push(value)
      }
    }

    const allData = new Uint8Array(chunks.reduce((acc, chunk) => acc + chunk.length, 0))
    let offset = 0
    for (const chunk of chunks) {
      allData.set(chunk, offset)
      offset += chunk.length
    }

    let binary = ''
    const chunkSize = 0x8000
    for (let i = 0; i < allData.length; i += chunkSize) {
      binary += String.fromCharCode(...allData.subarray(i, i + chunkSize))
    }
    await this.playAudioBase64(btoa(binary))
  }

  // Cleanup
  destroy(): void {
    this.disconnectWebSocket()
    if (this.audioContext) {
      this.audioContext.close()
      this.audioContext = null
    }
  }
}

// =============================================================================
// SINGLETON INSTANCE
// =============================================================================

let voiceApiInstance: VoiceApiClient | null = null

export function getVoiceApi(): VoiceApiClient {
  if (!voiceApiInstance) {
    voiceApiInstance = new VoiceApiClient()
  }
  return voiceApiInstance
}

export function destroyVoiceApi(): void {
  if (voiceApiInstance) {
    voiceApiInstance.destroy()
    voiceApiInstance = null
  }
}

// =============================================================================
// REACT HOOKS
// =============================================================================

import { useState, useEffect, useCallback } from 'react'

export function useVoiceProfiles(language?: string) {
  const [profiles, setProfiles] = useState<VoiceProfile[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchProfiles = useCallback(async () => {
    try {
      setLoading(true)
      const api = getVoiceApi()
      const data = await api.getProfiles(language)
      setProfiles(data)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to fetch profiles')
    } finally {
      setLoading(false)
    }
  }, [language])

  useEffect(() => {
    fetchProfiles()
  }, [fetchProfiles])

  return { profiles, loading, error, refetch: fetchProfiles }
}

export function useVoicePresets() {
  const [presets, setPresets] = useState<VoicePreset[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchPresets = useCallback(async () => {
    try {
      setLoading(true)
      const api = getVoiceApi()
      const data = await api.getPresets()
      setPresets(data)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to fetch presets')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchPresets()
  }, [fetchPresets])

  return { presets, loading, error, refetch: fetchPresets }
}

export function useVoiceSettings() {
  const [settings, setSettings] = useState<VoiceSettings | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchSettings = useCallback(async () => {
    try {
      setLoading(true)
      const api = getVoiceApi()
      const data = await api.getSettings()
      setSettings(data)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to fetch settings')
    } finally {
      setLoading(false)
    }
  }, [])

  const updateSettings = useCallback(async (partial: Partial<VoiceSettings>) => {
    try {
      const api = getVoiceApi()
      const data = await api.updateSettings(partial)
      setSettings(data)
      return data
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update settings')
      throw err
    }
  }, [])

  const setPreset = useCallback(async (presetId: string) => {
    try {
      const api = getVoiceApi()
      await api.setPreset(presetId)
      await fetchSettings()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to set preset')
      throw err
    }
  }, [fetchSettings])

  const setProfile = useCallback(async (profileId: string) => {
    try {
      const api = getVoiceApi()
      await api.setProfile(profileId)
      await fetchSettings()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to set profile')
      throw err
    }
  }, [fetchSettings])

  useEffect(() => {
    fetchSettings()
  }, [fetchSettings])

  return { settings, loading, error, updateSettings, setPreset, setProfile, refetch: fetchSettings }
}

export function useVoiceStatus() {
  const [status, setStatus] = useState<VoiceStatus | null>(null)
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    const api = getVoiceApi()

    const handleMessage = (data: any) => {
      if (data.type === 'status') {
        setStatus(data.payload)
      }
    }

    const handleOpen = () => setConnected(true)
    const handleClose = () => setConnected(false)

    api.connectWebSocket(handleMessage, handleOpen, handleClose)

    // Initial status fetch
    api.getStatus().then(setStatus).catch(console.error)

    return () => {
      api.disconnectWebSocket()
    }
  }, [])

  return { status, connected }
}

export function useVoiceSynthesis() {
  const [synthesizing, setSynthesizing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const synthesize = useCallback(async (request: SynthesizeRequest): Promise<SynthesizeResponse | null> => {
    try {
      setSynthesizing(true)
      setError(null)
      const api = getVoiceApi()
      const result = await api.synthesize(request)
      return result
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Synthesis failed')
      return null
    } finally {
      setSynthesizing(false)
    }
  }, [])

  const synthesizeWithProfile = useCallback(async (
    text: string,
    profileId: string,
    options: Partial<SynthesizeRequest> = {}
  ): Promise<SynthesizeResponse | null> => {
    try {
      setSynthesizing(true)
      setError(null)
      const api = getVoiceApi()
      const result = await api.synthesizeWithProfile(text, profileId, options)
      return result
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Synthesis failed')
      return null
    } finally {
      setSynthesizing(false)
    }
  }, [])

  const playAudio = useCallback(async (base64: string, sampleRate?: number) => {
    const api = getVoiceApi()
    await api.playAudioBase64(base64, sampleRate)
  }, [])

  return { synthesize, synthesizeWithProfile, playAudio, synthesizing, error }
}