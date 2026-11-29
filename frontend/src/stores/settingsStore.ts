import { create } from 'zustand'
import { subscribeWithSelector, persist } from 'zustand/middleware'

// =============================================================================
// TYPE DEFINITIONS
// =============================================================================

interface SettingsState {
  settings: Settings
  availableVoices: Record<string, Array<{ id: string; name: string; language: string }>>
  availableModels: string[]
  isLoading: boolean
  error: string | null

  updateSettings: (partial: Partial<Settings>) => void
  resetSettings: () => void
  loadSettings: () => Promise<void>
  saveSettings: () => Promise<void>
  fetchVoices: () => Promise<void>
  fetchModels: () => Promise<void>
  setError: (error: string | null) => void
}

interface Settings {
  // Voice
  wakeWord: string
  wakeWordSensitivity: number
  voiceProvider: 'edge' | 'elevenlabs' | 'coqui' | 'piper'
  voiceId: string
  voiceSpeed: number
  voicePitch: number
  voiceVolume: number
  language: string
  bargeInEnabled: boolean

  // Enhanced Voice (New)
  voicePreset: string
  voiceProfileId: string
  ttsStability: number
  ttsSimilarityBoost: number
  ttsStyleExaggeration: number
  ttsNormalize: boolean
  ttsAddPadding: boolean
  ttsEngine: string

  // Vision
  visionEnabled: boolean
  faceRecognitionEnabled: boolean
  objectDetectionEnabled: boolean
  gestureEnabled: boolean
  detectionConfidence: number
  screenReadingEnabled: boolean

  // System
  autoStart: boolean
  startMinimized: boolean
  sentryMode: boolean
  proactiveSuggestions: boolean
  dailyBriefingTime: string
  briefingEnabled: boolean

  // UI
  hudOpacity: number
  hudScale: number
  showFPS: boolean
  showDebugInfo: boolean
  panelAnimations: boolean
  reducedMotion: boolean
  compactMode: boolean

  // Privacy
  localOnlyMode: boolean
  dataRetentionDays: number
  shareAnalytics: boolean

  // Advanced
  ollamaHost: string
  ollamaModel: string
  customModels: string[]
  developerMode: boolean
}

const defaultSettings: Settings = {
  wakeWord: 'hey jarvis',
  wakeWordSensitivity: 0.5,
  voiceProvider: 'edge',
  voiceId: 'en-US-AriaNeural',
  voiceSpeed: 1.0,
  voicePitch: 0.0,
  voiceVolume: 1.0,
  language: 'en-US',
  bargeInEnabled: true,

  // Enhanced Voice (New)
  voicePreset: 'jarvis_classic',
  voiceProfileId: 'jarvis_prime',
  ttsStability: 0.6,
  ttsSimilarityBoost: 0.8,
  ttsStyleExaggeration: 0.1,
  ttsNormalize: true,
  ttsAddPadding: true,
  ttsEngine: 'edge',
  visionEnabled: true,
  faceRecognitionEnabled: true,
  objectDetectionEnabled: true,
  gestureEnabled: true,
  detectionConfidence: 0.5,
  screenReadingEnabled: true,
  autoStart: false,
  startMinimized: false,
  sentryMode: false,
  proactiveSuggestions: true,
  dailyBriefingTime: '07:00',
  briefingEnabled: true,
  hudOpacity: 0.9,
  hudScale: 1.0,
  showFPS: false,
  showDebugInfo: false,
  panelAnimations: true,
  reducedMotion: false,
  compactMode: false,
  localOnlyMode: false,
  dataRetentionDays: 30,
  shareAnalytics: false,
  ollamaHost: 'http://localhost:11434',
  ollamaModel: 'llama3.1:70b',
  customModels: [],
  developerMode: false,
}

export const useSettingsStore = create<SettingsState>()(
  subscribeWithSelector(
    persist(
      (set, get) => ({
        settings: defaultSettings,
        availableVoices: {},
        availableModels: [],
        isLoading: false,
        error: null,

        updateSettings: (partial) => set((state) => ({ settings: { ...state.settings, ...partial } })),
          resetSettings: () => set({ settings: defaultSettings }),
          loadSettings: async () => {
            set({ isLoading: true, error: null })
            try {
              const saved = localStorage.getItem('vega-settings')
              if (saved) {
                const parsed = JSON.parse(saved)
                set({ settings: { ...defaultSettings, ...parsed }, isLoading: false })
              } else {
                set({ settings: defaultSettings, isLoading: false })
              }
            } catch (error) {
              set({ error: error instanceof Error ? error.message : 'Unknown error', isLoading: false })
            }
          },
          saveSettings: async () => {
            try {
              localStorage.setItem('vega-settings', JSON.stringify(get().settings))
            } catch (error) {
              set({ error: error instanceof Error ? error.message : 'Unknown error' })
            }
          },
          fetchVoices: async () => {
            set({ isLoading: true })
            try {
              set({ availableVoices: {}, isLoading: false })
            } catch (error) {
              set({ error: error instanceof Error ? error.message : 'Unknown error', isLoading: false })
            }
          },
          fetchModels: async () => {
            set({ isLoading: true })
            try {
              set({ availableModels: [], isLoading: false })
            } catch (error) {
              set({ error: error instanceof Error ? error.message : 'Unknown error', isLoading: false })
            }
          },
          setError: (error) => set({ error }),
        }),
        {
          name: 'settings-store',
          version: 1,
          migrate: (persistedState: any, version: number) => {
            if (version === 0) {
              return { ...persistedState, settings: { ...defaultSettings, ...persistedState.settings } }
            }
            return persistedState
          },
        }
      )
    )
  )

// =============================================================================
// SELECTORS
// =============================================================================

export const useVoiceSettings = () => useSettingsStore(s => ({
  provider: s.settings.voiceProvider,
  voiceId: s.settings.voiceId,
  speed: s.settings.voiceSpeed,
  pitch: s.settings.voicePitch,
  volume: s.settings.voiceVolume,
  language: s.settings.language,
  bargeInEnabled: s.settings.bargeInEnabled,
  wakeWord: s.settings.wakeWord,
  wakeWordSensitivity: s.settings.wakeWordSensitivity,

  // Enhanced Voice
  voicePreset: s.settings.voicePreset,
  voiceProfileId: s.settings.voiceProfileId,
  ttsStability: s.settings.ttsStability,
  ttsSimilarityBoost: s.settings.ttsSimilarityBoost,
  ttsStyleExaggeration: s.settings.ttsStyleExaggeration,
  ttsNormalize: s.settings.ttsNormalize,
  ttsAddPadding: s.settings.ttsAddPadding,
  ttsEngine: s.settings.ttsEngine,
}))

export const useVisionSettings = () => useSettingsStore(s => ({
  enabled: s.settings.visionEnabled,
  faceRecognition: s.settings.faceRecognitionEnabled,
  objectDetection: s.settings.objectDetectionEnabled,
  gesture: s.settings.gestureEnabled,
  confidence: s.settings.detectionConfidence,
  screenReading: s.settings.screenReadingEnabled,
}))

export const useUISettings = () => useSettingsStore(s => ({
  hudOpacity: s.settings.hudOpacity,
  hudScale: s.settings.hudScale,
  showFPS: s.settings.showFPS,
  showDebugInfo: s.settings.showDebugInfo,
  panelAnimations: s.settings.panelAnimations,
  reducedMotion: s.settings.reducedMotion,
  compactMode: s.settings.compactMode,
}))

export const usePrivacySettings = () => useSettingsStore(s => ({
  localOnlyMode: s.settings.localOnlyMode,
  dataRetentionDays: s.settings.dataRetentionDays,
  shareAnalytics: s.settings.shareAnalytics,
}))

export const useAdvancedSettings = () => useSettingsStore(s => ({
  ollamaHost: s.settings.ollamaHost,
  ollamaModel: s.settings.ollamaModel,
  customModels: s.settings.customModels,
  developerMode: s.settings.developerMode,
}))

export const useSystemSettings = () => useSettingsStore(s => ({
  autoStart: s.settings.autoStart,
  startMinimized: s.settings.startMinimized,
  sentryMode: s.settings.sentryMode,
  proactiveSuggestions: s.settings.proactiveSuggestions,
  dailyBriefingTime: s.settings.dailyBriefingTime,
  briefingEnabled: s.settings.briefingEnabled,
}))

export default useSettingsStore