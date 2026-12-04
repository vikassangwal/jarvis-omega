import React, { useCallback, useEffect, useState } from 'react'
import {
  X,
  Settings as SettingsIcon,
  Volume2,
  Eye,
  Cpu,
  Info,
  Plug,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  Trash2,
  Key,
  ChevronDown,
  ChevronUp,
  Clock,
  Zap,
  Play,
  Plus,
} from 'lucide-react'
import { useVegaStore } from '../../stores/vegaStore'
import { useSettingsStore } from '../../stores/settingsStore'
import { getAuthHeaders } from '../../utils/api'

const API_BASE =
  typeof window !== 'undefined' &&
  ((window as any).__TAURI__ !== undefined || (window as any).__TAURI_INTERNALS__ !== undefined)
    ? 'http://127.0.0.1:8080'
    : ''

type SettingsTab = 'general' | 'voice' | 'vision' | 'system' | 'inference' | 'automation' | 'about'
type InferenceProtocol = 'openai_compatible' | 'anthropic' | 'gemini' | 'ollama' | 'custom_http'

interface InferenceProvider {
  id: string
  name: string
  protocol: InferenceProtocol | string
  base_url: string
  default_model: string
  has_api_key?: boolean
  is_active?: boolean
  active?: boolean
  circuit_breaker?: string | { state?: string; failure_count?: number }
  circuit_state?: string
  circuit_breaker_state?: string
  response_path?: string
  response_json_path?: string
  headers?: Record<string, string>
  custom_headers?: Record<string, string>
  request_template?: Record<string, unknown> | string
  request_body_template?: Record<string, unknown> | string
}

interface InferencePreset {
  id: string
  name: string
  protocol: InferenceProtocol
  base_url: string
  default_model: string
  response_path?: string
  response_json_path?: string
  headers?: Record<string, string>
  custom_headers?: Record<string, string>
  request_template?: Record<string, unknown>
  request_body_template?: Record<string, unknown>
}

interface TestConnectionResult {
  ok?: boolean
  success?: boolean
  latency_ms?: number
  models?: string[]
  sample_response?: string | null
  output?: string
  message?: string
  error?: string | null
}

interface ProviderFormState {
  id: string
  name: string
  protocol: InferenceProtocol
  baseUrl: string
  apiKey: string
  defaultModel: string
  responseJsonPath: string
  customHeadersJson: string
  requestBodyTemplateJson: string
}

const PROTOCOL_OPTIONS: Array<{ value: InferenceProtocol; label: string }> = [
  { value: 'openai_compatible', label: 'OpenAI-Compatible (openai_compatible)' },
  { value: 'anthropic', label: 'Anthropic (anthropic)' },
  { value: 'gemini', label: 'Google Gemini (gemini)' },
  { value: 'ollama', label: 'Ollama (ollama)' },
  { value: 'custom_http', label: 'Custom HTTP JSON API (custom_http)' },
]

const DEFAULT_PRESETS: InferencePreset[] = [
  {
    id: 'openai',
    name: 'OpenAI',
    protocol: 'openai_compatible',
    base_url: 'https://api.openai.com/v1',
    default_model: 'gpt-4o-mini',
  },
  {
    id: 'anthropic',
    name: 'Anthropic Claude',
    protocol: 'anthropic',
    base_url: 'https://api.anthropic.com/v1',
    default_model: 'claude-3-5-sonnet-latest',
  },
  {
    id: 'gemini',
    name: 'Google Gemini',
    protocol: 'gemini',
    base_url: 'https://generativelanguage.googleapis.com/v1beta',
    default_model: 'gemini-2.0-flash',
  },
  {
    id: 'openrouter',
    name: 'OpenRouter',
    protocol: 'openai_compatible',
    base_url: 'https://openrouter.ai/api/v1',
    default_model: 'openai/gpt-4o-mini',
  },
  {
    id: 'groq',
    name: 'Groq',
    protocol: 'openai_compatible',
    base_url: 'https://api.groq.com/openai/v1',
    default_model: 'llama-3.3-70b-versatile',
  },
  {
    id: 'deepseek',
    name: 'DeepSeek',
    protocol: 'openai_compatible',
    base_url: 'https://api.deepseek.com/v1',
    default_model: 'deepseek-chat',
  },
  {
    id: 'mistral',
    name: 'Mistral',
    protocol: 'openai_compatible',
    base_url: 'https://api.mistral.ai/v1',
    default_model: 'mistral-large-latest',
  },
  {
    id: 'xai',
    name: 'xAI Grok',
    protocol: 'openai_compatible',
    base_url: 'https://api.x.ai/v1',
    default_model: 'grok-2-latest',
  },
  {
    id: 'together',
    name: 'Together AI',
    protocol: 'openai_compatible',
    base_url: 'https://api.together.xyz/v1',
    default_model: 'meta-llama/Llama-3.3-70B-Instruct-Turbo',
  },
  {
    id: 'ollama',
    name: 'Ollama (Local)',
    protocol: 'ollama',
    base_url: 'http://localhost:11434',
    default_model: 'llama3.2',
  },
  {
    id: 'lmstudio',
    name: 'LM Studio',
    protocol: 'openai_compatible',
    base_url: 'http://localhost:1234/v1',
    default_model: 'local-model',
  },
  {
    id: 'vllm',
    name: 'vLLM',
    protocol: 'openai_compatible',
    base_url: 'http://localhost:8000/v1',
    default_model: 'default',
  },
  {
    id: 'custom_openai',
    name: 'Custom OpenAI-Compatible API',
    protocol: 'openai_compatible',
    base_url: 'https://api.example.com/v1',
    default_model: 'gpt-4o-mini',
  },
  {
    id: 'custom_http',
    name: 'Custom HTTP JSON API',
    protocol: 'custom_http',
    base_url: 'https://api.example.com/v1/generate',
    default_model: 'custom-model',
    response_json_path: 'choices.0.message.content',
    custom_headers: { 'X-API-Key': '{api_key}' },
  },
]

const EMPTY_FORM: ProviderFormState = {
  id: '',
  name: '',
  protocol: 'openai_compatible',
  baseUrl: '',
  apiKey: '',
  defaultModel: '',
  responseJsonPath: '',
  customHeadersJson: '',
  requestBodyTemplateJson: '',
}

function getErrorMessage(err: unknown): string {
  if (err instanceof Error) return err.message
  if (typeof err === 'string') return err
  return 'Unexpected error'
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
      ...(init?.headers ?? {}),
    },
  })

  const rawText = await response.text()
  let parsed: any = null
  if (rawText) {
    try {
      parsed = JSON.parse(rawText)
    } catch {
      parsed = rawText
    }
  }

  if (!response.ok) {
    const detail =
      (parsed && typeof parsed === 'object' && (parsed.detail || parsed.error || parsed.message)) ||
      (typeof parsed === 'string' && parsed) ||
      `HTTP ${response.status}`
    throw new Error(String(detail))
  }

  return parsed as T
}

function normalizeProviders(raw: unknown): { providers: InferenceProvider[]; activeId?: string } {
  if (Array.isArray(raw)) {
    return { providers: raw as InferenceProvider[] }
  }
  if (raw && typeof raw === 'object') {
    const obj = raw as Record<string, unknown>
    const list = Array.isArray(obj.providers)
      ? obj.providers
      : Array.isArray(obj.items)
        ? obj.items
        : Array.isArray(obj.data)
          ? obj.data
          : []
    const activeId =
      typeof obj.active_provider === 'string'
        ? obj.active_provider
        : typeof obj.active_provider_id === 'string'
          ? obj.active_provider_id
          : typeof obj.active_id === 'string'
            ? obj.active_id
            : typeof obj.active === 'string'
              ? obj.active
              : undefined
    return { providers: list as InferenceProvider[], activeId }
  }
  return { providers: [] }
}

function normalizePresets(raw: unknown): InferencePreset[] {
  const rawList = Array.isArray(raw)
    ? raw
    : raw && typeof raw === 'object' && Array.isArray((raw as Record<string, unknown>).presets)
      ? ((raw as Record<string, unknown>).presets as unknown[])
      : []

  if (rawList.length === 0) return DEFAULT_PRESETS

  const byId = new Map<string, InferencePreset>()
  for (const preset of DEFAULT_PRESETS) {
    byId.set(preset.id, preset)
  }
  for (const item of rawList) {
    if (!item || typeof item !== 'object') continue
    const candidate = item as Partial<InferencePreset>
    if (!candidate.id || !candidate.name) continue
    byId.set(candidate.id, {
      id: candidate.id,
      name: candidate.name,
      protocol: (candidate.protocol as InferenceProtocol) || 'openai_compatible',
      base_url: candidate.base_url ?? '',
      default_model: candidate.default_model ?? '',
      response_path: candidate.response_path ?? candidate.response_json_path,
      headers: candidate.headers ?? candidate.custom_headers,
      request_template: candidate.request_template ?? candidate.request_body_template,
    })
  }
  return Array.from(byId.values())
}

function parseOptionalJsonObject(text: string, label: string): Record<string, unknown> | undefined {
  const trimmed = text.trim()
  if (!trimmed) return undefined
  let parsed: unknown
  try {
    parsed = JSON.parse(trimmed)
  } catch {
    throw new Error(`${label} must be valid JSON`)
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error(`${label} must be a JSON object`)
  }
  return parsed as Record<string, unknown>
}

function getCircuitStateLabel(provider: InferenceProvider): string | null {
  if (typeof provider.circuit_state === 'string' && provider.circuit_state) {
    return provider.circuit_state
  }
  if (typeof provider.circuit_breaker_state === 'string' && provider.circuit_breaker_state) {
    return provider.circuit_breaker_state
  }
  if (typeof provider.circuit_breaker === 'string' && provider.circuit_breaker) {
    return provider.circuit_breaker
  }
  if (provider.circuit_breaker && typeof provider.circuit_breaker === 'object' && provider.circuit_breaker.state) {
    return provider.circuit_breaker.state
  }
  return null
}

function formatJsonField(value: unknown): string {
  if (!value) return ''
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return ''
  }
}

export function SettingsModal({ initialTab = 'general' }: { initialTab?: SettingsTab }) {
  const { panelOpen, setPanelOpen } = useVegaStore((state) => ({
    panelOpen: state.panelOpen,
    setPanelOpen: state.setPanelOpen,
  }))
  const { settings, updateSettings } = useSettingsStore()
  const [activeTab, setActiveTab] = useState<SettingsTab>(initialTab)
  const [voiceSyncStatus, setVoiceSyncStatus] = useState<{ type: 'success' | 'error'; message: string } | null>(null)

  const isTauri =
    typeof window !== 'undefined' &&
    Boolean((window as any).__TAURI__ || (window as any).__TAURI_INTERNALS__)

  useEffect(() => {
    setActiveTab(initialTab)
  }, [initialTab])

  useEffect(() => {
    const onOpenSettingsTab = (event: Event) => {
      const tab = (event as CustomEvent<{ tab?: SettingsTab }>).detail?.tab
      if (tab) {
        setActiveTab(tab)
      }
      setPanelOpen('settings', true)
    }
    window.addEventListener('jarvis:open-settings-tab', onOpenSettingsTab)
    return () => window.removeEventListener('jarvis:open-settings-tab', onOpenSettingsTab)
  }, [setPanelOpen])

  const syncVoiceSettings = useCallback(async (patch: { tts_engine?: string; tts_speed?: number }) => {
    try {
      await apiRequest('/api/voice/settings', {
        method: 'PATCH',
        body: JSON.stringify(patch),
      })
      setVoiceSyncStatus({ type: 'success', message: 'Voice settings synced with backend.' })
    } catch (err) {
      setVoiceSyncStatus({
        type: 'error',
        message: `Saved locally; backend voice sync failed (${getErrorMessage(err)}).`,
      })
    }
  }, [])

  const isOpen = panelOpen && panelOpen['settings']

  if (!isOpen) return null

  const closeModal = () => setPanelOpen('settings', false)

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-md p-4">
      <div className="bg-vega-panel border border-vega-border rounded-2xl w-full max-w-2xl max-h-[85vh] flex flex-col shadow-2xl overflow-hidden animate-slide-up">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-vega-border">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-vega-accent/10 text-vega-accent">
              <SettingsIcon className="w-5 h-5" />
            </div>
            <div>
              <h2 className="font-semibold text-lg text-white">Settings</h2>
              <p className="text-xs text-vega-accent/60">Configure your JARVIS OMEGA environment</p>
            </div>
          </div>
          <button
            onClick={closeModal}
            className="p-1.5 rounded-lg text-vega-accent/60 hover:text-white hover:bg-vega-border/50 transition-colors"
            aria-label="Close settings"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content with Sidebar */}
        <div className="flex flex-col sm:flex-row flex-1 overflow-hidden">
          {/* Navigation */}
          <div className="sm:w-48 border-b sm:border-b-0 sm:border-r border-vega-border p-3 flex sm:flex-col gap-1 overflow-x-auto sm:overflow-y-auto bg-vega-bg/50 shrink-0">
            <button
              onClick={() => setActiveTab('general')}
              className={`shrink-0 sm:w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'general' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <SettingsIcon className="w-4 h-4" />
              General
            </button>
            <button
              onClick={() => setActiveTab('voice')}
              className={`shrink-0 sm:w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'voice' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <Volume2 className="w-4 h-4" />
              Voice & Audio
            </button>
            <button
              onClick={() => setActiveTab('vision')}
              className={`shrink-0 sm:w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'vision' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <Eye className="w-4 h-4" />
              Vision
            </button>
            <button
              onClick={() => setActiveTab('system')}
              className={`shrink-0 sm:w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'system' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <Cpu className="w-4 h-4" />
              System
            </button>
            <button
              onClick={() => setActiveTab('inference')}
              className={`shrink-0 sm:w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'inference' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <Plug className="w-4 h-4" />
              Inference / APIs
            </button>
            <button
              onClick={() => setActiveTab('automation')}
              className={`shrink-0 sm:w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'automation' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <Clock className="w-4 h-4" />
              Automation & Skills
            </button>
            <button
              onClick={() => setActiveTab('about')}
              className={`shrink-0 sm:w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'about' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <Info className="w-4 h-4" />
              About
            </button>
          </div>

          {/* Tab Content */}
          <div className="flex-1 p-6 overflow-y-auto space-y-6">
            {activeTab === 'general' && (
              <Section title="General Preferences" description="Language, Hinglish auto-detection, and system behavior">
                <SettingSelect
                  label="AI & Voice Language"
                  value={settings.language || 'auto'}
                  options={[
                    { value: 'auto', label: 'Auto / Hinglish (Match User Language)' },
                    { value: 'hi', label: 'Hindi (हिन्दी)' },
                    { value: 'en-IN', label: 'English (India / Hinglish)' },
                    { value: 'en', label: 'English (US / Global)' },
                    { value: 'pa', label: 'Punjabi (ਪੰਜਾਬੀ)' },
                    { value: 'bn', label: 'Bengali (বাংলা)' },
                    { value: 'mr', label: 'Marathi (मराठी)' },
                    { value: 'gu', label: 'Gujarati (ગુજરાતી)' },
                    { value: 'ta', label: 'Tamil (தமிழ்)' },
                    { value: 'te', label: 'Telugu (తెలుగు)' },
                    { value: 'kn', label: 'Kannada (ಕನ್ನಡ)' },
                    { value: 'ml', label: 'Malayalam (മലയാളം)' },
                    { value: 'ur', label: 'Urdu (اردو)' },
                    { value: 'ar', label: 'Arabic (العربية)' },
                    { value: 'es', label: 'Spanish (Español)' },
                    { value: 'fr', label: 'French (Français)' },
                    { value: 'de', label: 'German (Deutsch)' },
                    { value: 'ja', label: 'Japanese (日本語)' },
                    { value: 'zh', label: 'Chinese (中文)' },
                  ]}
                  onChange={(val) => updateSettings({ language: val })}
                />
                <SettingToggle
                  label="Proactive Suggestions"
                  description="Allow JARVIS to suggest actions automatically"
                  value={settings.proactiveSuggestions ?? true}
                  onChange={(val) => updateSettings({ proactiveSuggestions: val })}
                />
              </Section>
            )}

            {activeTab === 'voice' && (
              <Section title="Voice Settings" description="Configure TTS, STT and wake word detection">
                {voiceSyncStatus && (
                  <div
                    className={`flex items-center gap-2 px-3 py-2 rounded-lg border text-xs ${
                      voiceSyncStatus.type === 'error'
                        ? 'bg-vega-amber/10 border-vega-amber/40 text-vega-amber'
                        : 'bg-vega-green/10 border-vega-green/40 text-vega-green'
                    }`}
                  >
                    {voiceSyncStatus.type === 'error' ? (
                      <AlertCircle className="w-4 h-4 shrink-0" />
                    ) : (
                      <CheckCircle2 className="w-4 h-4 shrink-0" />
                    )}
                    <span>{voiceSyncStatus.message}</span>
                  </div>
                )}
                <SettingToggle
                  label="Auto-Listen (Hands-Free Mode)"
                  description="Keep microphone active after replies and auto-restart continuous voice listening once mic permission is granted"
                  value={settings.autoListen ?? true}
                  onChange={(val) => {
                    updateSettings({ autoListen: val })
                    if (val) {
                      const store = useVegaStore.getState()
                      if (store.mediaConsent.microphone) {
                        window.dispatchEvent(new CustomEvent('jarvis:voice-start'))
                      } else {
                        store.requestMediaConsent('microphone')
                      }
                    } else {
                      window.dispatchEvent(new CustomEvent('jarvis:voice-stop'))
                    }
                  }}
                />
                <SettingInput
                  label="Wake Word"
                  value={settings.wakeWord || 'hey jarvis'}
                  onChange={(val) => {
                    updateSettings({ wakeWord: val })
                    setVoiceSyncStatus({ type: 'success', message: 'Wake word preference saved locally.' })
                  }}
                />
                <SettingSelect
                  label="Voice Provider"
                  value={settings.voiceProvider || 'edge'}
                  options={[
                    { value: 'edge', label: 'Edge TTS (Free / Fast)' },
                    { value: 'elevenlabs', label: 'ElevenLabs (Premium)' },
                    { value: 'coqui', label: 'Coqui TTS (Local)' },
                    { value: 'openai', label: 'OpenAI TTS (API)' },
                    { value: 'pyttsx3', label: 'System TTS (Offline)' },
                  ]}
                  onChange={(val) => {
                    updateSettings({ voiceProvider: val })
                    void syncVoiceSettings({ tts_engine: val })
                  }}
                />
                <SettingSlider
                  label="Voice Speed"
                  value={settings.voiceSpeed || 1.0}
                  min={0.5}
                  max={2.0}
                  step={0.1}
                  onChange={(val) => {
                    updateSettings({ voiceSpeed: val })
                    void syncVoiceSettings({ tts_speed: val })
                  }}
                />
              </Section>
            )}

            {activeTab === 'vision' && (
              <Section title="Vision System" description="Camera and screen analysis settings">
                <SettingToggle
                  label="Enable Vision"
                  description="Enable camera and optical perception"
                  value={settings.visionEnabled ?? true}
                  onChange={(val) => updateSettings({ visionEnabled: val })}
                />
                <SettingToggle
                  label="Face Recognition"
                  description="Recognize known people in camera view"
                  value={settings.faceRecognitionEnabled ?? false}
                  onChange={(val) => updateSettings({ faceRecognitionEnabled: val })}
                />
                <SettingToggle
                  label="Object Detection"
                  description="Highlight and detect real-time objects"
                  value={settings.objectDetectionEnabled ?? false}
                  onChange={(val) => updateSettings({ objectDetectionEnabled: val })}
                />
              </Section>
            )}

            {activeTab === 'system' && (
              <Section title="System & Startup" description="Background and autostart configuration">
                {!isTauri && (
                  <div className="flex items-start gap-2 px-3 py-2.5 rounded-lg bg-vega-accent/10 border border-vega-accent/30 text-xs text-vega-accent/90">
                    <Info className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>
                      Web browser mode detected. Auto Start on Boot and Start Minimized apply only to the Tauri desktop app.
                    </span>
                  </div>
                )}
                <SettingToggle
                  label="Auto Start on Boot"
                  description={
                    isTauri
                      ? 'Launch JARVIS OMEGA automatically on Windows startup'
                      : 'Tauri desktop only — unavailable in web browser mode'
                  }
                  value={settings.autoStart ?? false}
                  onChange={(val) => updateSettings({ autoStart: val })}
                />
                <SettingToggle
                  label="Start Minimized"
                  description={
                    isTauri
                      ? 'Start in system tray without opening window'
                      : 'Tauri desktop only — unavailable in web browser mode'
                  }
                  value={settings.startMinimized ?? true}
                  onChange={(val) => updateSettings({ startMinimized: val })}
                />
              </Section>
            )}

            {activeTab === 'inference' && <InferenceSettingsTab />}

            {activeTab === 'automation' && <AutomationSkillsTab />}

            {activeTab === 'about' && (
              <Section title="About JARVIS OMEGA" description="System information and credits">
                <div className="space-y-3">
                  <h4 className="font-medium text-white">Credits</h4>
                  <ul className="space-y-1 text-sm text-vega-accent/60">
                    <li>Based on VISION-1.2 by shaikhtaha258</li>
                    <li>Powered by Ollama, FastAPI, React, Three.js, Tauri</li>
                    <li>Icons by Lucide</li>
                    <li>Fonts: Inter, JetBrains Mono, Orbitron</li>
                  </ul>
                </div>
              </Section>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-3 border-t border-vega-border flex justify-end gap-3 bg-vega-bg/30">
          <button
            onClick={closeModal}
            className="px-4 py-2 rounded-lg text-sm bg-vega-accent text-black font-semibold hover:bg-vega-accent/90 transition-colors"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  )
}

/**
 * Manages LLM and third-party inference API profiles: listing, testing, activating,
 * deleting, and creating/updating providers with preset auto-fill and custom HTTP JSON options.
 */
function InferenceSettingsTab() {
  const [providers, setProviders] = useState<InferenceProvider[]>([])
  const [activeProviderId, setActiveProviderId] = useState<string | undefined>(undefined)
  const [presets, setPresets] = useState<InferencePreset[]>(DEFAULT_PRESETS)
  const [selectedPresetId, setSelectedPresetId] = useState<string>('')
  const [form, setForm] = useState<ProviderFormState>(EMPTY_FORM)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [statusBanner, setStatusBanner] = useState<{ type: 'error' | 'success' | 'info'; message: string } | null>(null)
  const [testResult, setTestResult] = useState<TestConnectionResult | null>(null)

  const loadInferenceData = useCallback(async () => {
    setLoading(true)
    const [providersRes, presetsRes] = await Promise.allSettled([
      apiRequest<unknown>('/api/v1/inference/providers'),
      apiRequest<unknown>('/api/v1/inference/presets'),
    ])

    const errors: string[] = []
    if (providersRes.status === 'fulfilled') {
      const normalized = normalizeProviders(providersRes.value)
      setProviders(normalized.providers)
      setActiveProviderId(normalized.activeId)
    } else {
      errors.push(`Providers unavailable (${getErrorMessage(providersRes.reason)})`)
    }

    if (presetsRes.status === 'fulfilled') {
      setPresets(normalizePresets(presetsRes.value))
    } else {
      setPresets(DEFAULT_PRESETS)
      errors.push(`Using built-in presets (${getErrorMessage(presetsRes.reason)})`)
    }

    if (errors.length > 0) {
      setStatusBanner({
        type: 'error',
        message: `Backend inference service unreachable or returned an error: ${errors.join('; ')}.`,
      })
    } else {
      setStatusBanner(null)
    }
    setLoading(false)
  }, [])

  useEffect(() => {
    void loadInferenceData()
  }, [loadInferenceData])

  const handlePresetChange = (presetId: string) => {
    setSelectedPresetId(presetId)
    if (!presetId) return
    const preset = presets.find((p) => p.id === presetId)
    if (!preset) return

    setForm((prev) => ({
      ...prev,
      id: preset.id,
      name: preset.name,
      protocol: preset.protocol,
      baseUrl: preset.base_url,
      defaultModel: preset.default_model,
      responseJsonPath: preset.response_path ?? preset.response_json_path ?? '',
      customHeadersJson: formatJsonField(preset.headers ?? preset.custom_headers),
      requestBodyTemplateJson: formatJsonField(preset.request_template ?? preset.request_body_template),
    }))
    if (preset.protocol === 'custom_http') {
      setShowAdvanced(true)
    }
    setTestResult(null)
  }

  const handlePopulateFromProvider = (provider: InferenceProvider) => {
    const protocol = (PROTOCOL_OPTIONS.some((opt) => opt.value === provider.protocol)
      ? provider.protocol
      : 'openai_compatible') as InferenceProtocol

    const responsePath = provider.response_path ?? provider.response_json_path ?? ''
    const headersVal = provider.headers ?? provider.custom_headers
    const templateVal = provider.request_template ?? provider.request_body_template

    setSelectedPresetId('')
    setForm({
      id: provider.id,
      name: provider.name,
      protocol,
      baseUrl: provider.base_url || '',
      apiKey: '',
      defaultModel: provider.default_model || '',
      responseJsonPath: responsePath,
      customHeadersJson: formatJsonField(headersVal),
      requestBodyTemplateJson: formatJsonField(templateVal),
    })
    if (protocol === 'custom_http' || responsePath || headersVal || templateVal) {
      setShowAdvanced(true)
    }
    setTestResult(null)
  }

  const buildFormPayload = (): Record<string, unknown> => {
    const id = form.id.trim()
    const name = form.name.trim()
    const baseUrl = form.baseUrl.trim()
    const defaultModel = form.defaultModel.trim()

    if (!id) throw new Error('Profile ID is required')
    if (!name) throw new Error('Display Name is required')
    if (!baseUrl) throw new Error('Base URL is required')
    if (!defaultModel) throw new Error('Default Model is required')

    const parsedHeaders = parseOptionalJsonObject(form.customHeadersJson, 'Custom Headers JSON')
    const parsedBodyTemplate = parseOptionalJsonObject(form.requestBodyTemplateJson, 'Request Body Template JSON')

    const payload: Record<string, unknown> = {
      id,
      name,
      protocol: form.protocol,
      base_url: baseUrl,
      default_model: defaultModel,
    }
    if (form.apiKey.trim()) {
      payload.api_key = form.apiKey.trim()
    }
    if (form.responseJsonPath.trim()) {
      payload.response_path = form.responseJsonPath.trim()
    }
    if (parsedHeaders) {
      payload.headers = parsedHeaders
    }
    if (parsedBodyTemplate) {
      payload.request_template = parsedBodyTemplate
    }
    return payload
  }

  const runConnectionTest = async (path: string, payload: Record<string, unknown> | undefined, label: string) => {
    setBusyAction(label)
    setTestResult(null)
    setStatusBanner(null)
    try {
      const res = await apiRequest<TestConnectionResult>(path, {
        method: 'POST',
        ...(payload ? { body: JSON.stringify(payload) } : {}),
      })
      const isOk = Boolean(res?.ok ?? res?.success ?? !res?.error)
      const normalized: TestConnectionResult = {
        success: isOk,
        latency_ms: res?.latency_ms,
        models: Array.isArray(res?.models) ? res.models : undefined,
        output: res?.sample_response ?? res?.output ?? undefined,
        message: res?.message,
        error: res?.error ?? undefined,
      }
      setTestResult(normalized)
      if (!isOk) {
        setStatusBanner({
          type: 'error',
          message: normalized.error || normalized.message || 'Connection test failed.',
        })
      }
    } catch (err) {
      const message = getErrorMessage(err)
      setTestResult({ success: false, error: message })
      setStatusBanner({ type: 'error', message: `Connection test failed: ${message}` })
    } finally {
      setBusyAction(null)
    }
  }

  const handleTestFormConnection = async () => {
    try {
      const payload = buildFormPayload()
      await runConnectionTest('/api/v1/inference/providers/test', payload, 'test-form')
    } catch (err) {
      setStatusBanner({ type: 'error', message: getErrorMessage(err) })
    }
  }

  const handleTestSavedProvider = async (provider: InferenceProvider) => {
    await runConnectionTest(
      `/api/v1/inference/providers/${encodeURIComponent(provider.id)}/test`,
      undefined,
      `test-${provider.id}`
    )
  }

  const handleActivateProvider = async (providerId: string) => {
    setBusyAction(`activate-${providerId}`)
    setStatusBanner(null)
    try {
      await apiRequest(`/api/v1/inference/providers/${encodeURIComponent(providerId)}/activate`, {
        method: 'POST',
      })
      setStatusBanner({ type: 'success', message: `Activated provider "${providerId}".` })
      await loadInferenceData()
    } catch (err) {
      setStatusBanner({ type: 'error', message: `Failed to activate provider: ${getErrorMessage(err)}` })
    } finally {
      setBusyAction(null)
    }
  }

  const handleDeleteProvider = async (providerId: string) => {
    setBusyAction(`delete-${providerId}`)
    setStatusBanner(null)
    try {
      await apiRequest(`/api/v1/inference/providers/${encodeURIComponent(providerId)}`, {
        method: 'DELETE',
      })
      setStatusBanner({ type: 'success', message: `Deleted provider "${providerId}".` })
      await loadInferenceData()
    } catch (err) {
      setStatusBanner({ type: 'error', message: `Failed to delete provider: ${getErrorMessage(err)}` })
    } finally {
      setBusyAction(null)
    }
  }

  const handleSaveAndActivate = async () => {
    setBusyAction('save-activate')
    setStatusBanner(null)
    try {
      const payload = buildFormPayload()
      const providerId = String(payload.id)
      await apiRequest('/api/v1/inference/providers', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      await apiRequest(`/api/v1/inference/providers/${encodeURIComponent(providerId)}/activate`, {
        method: 'POST',
      })
      setForm((prev) => ({ ...prev, apiKey: '' }))
      setStatusBanner({ type: 'success', message: `Saved and activated "${providerId}".` })
      await loadInferenceData()
    } catch (err) {
      setStatusBanner({ type: 'error', message: `Save & Activate failed: ${getErrorMessage(err)}` })
    } finally {
      setBusyAction(null)
    }
  }

  const showCustomOptions = form.protocol === 'custom_http' || showAdvanced

  return (
    <div className="space-y-6">
      {statusBanner && (
        <div
          className={`flex items-start gap-2.5 px-3.5 py-2.5 rounded-lg border text-xs ${
            statusBanner.type === 'error'
              ? 'bg-vega-red/10 border-vega-red/40 text-vega-red'
              : statusBanner.type === 'success'
                ? 'bg-vega-green/10 border-vega-green/40 text-vega-green'
                : 'bg-vega-accent/10 border-vega-accent/40 text-vega-accent'
          }`}
        >
          {statusBanner.type === 'error' ? (
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          ) : (
            <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
          )}
          <span className="flex-1 break-words">{statusBanner.message}</span>
        </div>
      )}

      <Section
        title="Configured Providers"
        description="Saved LLM and external inference endpoints with active routing and circuit status"
      >
        <div className="flex items-center justify-between">
          <span className="text-xs text-vega-accent/60">
            {loading ? 'Loading providers...' : `${providers.length} provider(s) configured`}
          </span>
          <button
            type="button"
            onClick={() => void loadInferenceData()}
            disabled={loading || busyAction !== null}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs border border-vega-border text-vega-accent/80 hover:text-white hover:border-vega-accent/50 disabled:opacity-50 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>

        {!loading && providers.length === 0 ? (
          <div className="p-4 rounded-xl bg-vega-bg/60 border border-vega-border/60 text-xs text-vega-accent/60">
            No inference providers configured yet. Select a preset or fill out the form below to add one.
          </div>
        ) : (
          <div className="space-y-2.5">
            {providers.map((provider) => {
              const isActive = Boolean(provider.is_active || provider.active || (activeProviderId && activeProviderId === provider.id))
              const circuitState = getCircuitStateLabel(provider)
              const isBusy = busyAction !== null

              return (
                <div
                  key={provider.id}
                  className={`p-3.5 rounded-xl border transition-colors ${
                    isActive ? 'bg-vega-accent/5 border-vega-accent/50' : 'bg-vega-bg/60 border-vega-border'
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1 min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-white">{provider.name}</span>
                        <span className="px-1.5 py-0.5 rounded bg-vega-border/70 text-[10px] font-mono text-vega-accent/80">
                          {provider.protocol}
                        </span>
                        {isActive && (
                          <span className="px-2 py-0.5 rounded-full bg-vega-green/15 border border-vega-green/40 text-[10px] font-semibold text-vega-green">
                            Active
                          </span>
                        )}
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] border ${
                            provider.has_api_key
                              ? 'bg-vega-accent/10 border-vega-accent/30 text-vega-accent'
                              : 'bg-vega-border/40 border-vega-border text-vega-accent/50'
                          }`}
                        >
                          <Key className="w-2.5 h-2.5" />
                          {provider.has_api_key ? 'API Key Set' : 'No Key'}
                        </span>
                        {circuitState && (
                          <span className="px-2 py-0.5 rounded-full bg-vega-amber/10 border border-vega-amber/30 text-[10px] font-mono text-vega-amber">
                            Circuit: {circuitState}
                          </span>
                        )}
                      </div>
                      <p className="text-xs font-mono text-vega-accent/60 truncate">{provider.base_url}</p>
                      <p className="text-xs text-white/70">
                        Model: <span className="font-mono text-vega-accent/90">{provider.default_model}</span>
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => handlePopulateFromProvider(provider)}
                        disabled={isBusy}
                        className="px-2.5 py-1 rounded-lg text-xs border border-vega-border text-vega-accent/80 hover:text-white hover:border-vega-accent/50 disabled:opacity-50 transition-colors"
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleTestSavedProvider(provider)}
                        disabled={isBusy}
                        className="px-2.5 py-1 rounded-lg text-xs border border-vega-border text-white hover:border-vega-accent/60 disabled:opacity-50 transition-colors"
                      >
                        {busyAction === `test-${provider.id}` ? 'Testing...' : 'Test'}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleActivateProvider(provider.id)}
                        disabled={isBusy || isActive}
                        className="px-2.5 py-1 rounded-lg text-xs bg-vega-accent/20 border border-vega-accent/40 text-vega-accent hover:bg-vega-accent/30 disabled:opacity-40 transition-colors"
                      >
                        {busyAction === `activate-${provider.id}` ? 'Activating...' : 'Activate'}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDeleteProvider(provider.id)}
                        disabled={isBusy}
                        aria-label={`Delete ${provider.name}`}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs border border-vega-red/30 text-vega-red hover:bg-vega-red/10 disabled:opacity-50 transition-colors"
                      >
                        <Trash2 className="w-3 h-3" />
                        Delete
                      </button>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </Section>

      {testResult && (
        <div
          className={`p-3.5 rounded-xl border space-y-2 text-xs ${
            testResult.success
              ? 'bg-vega-green/5 border-vega-green/40 text-white'
              : 'bg-vega-red/5 border-vega-red/40 text-vega-red'
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-semibold">
              {testResult.success ? (
                <CheckCircle2 className="w-4 h-4 text-vega-green" />
              ) : (
                <AlertCircle className="w-4 h-4 text-vega-red" />
              )}
              <span>{testResult.success ? 'Connection Test Passed' : 'Connection Test Failed'}</span>
            </div>
            {typeof testResult.latency_ms === 'number' && (
              <span className="font-mono text-vega-accent">{Math.round(testResult.latency_ms)} ms</span>
            )}
          </div>
          {testResult.error && <p className="text-vega-red break-words">{testResult.error}</p>}
          {testResult.output && (
            <p className="text-white/80 font-mono bg-vega-bg/70 p-2 rounded border border-vega-border/60 break-words">
              {testResult.output}
            </p>
          )}
          {testResult.message && !testResult.output && (
            <p className="text-white/80 break-words">{testResult.message}</p>
          )}
          {testResult.models && testResult.models.length > 0 && (
            <div className="space-y-1">
              <span className="text-[11px] text-vega-accent/70">
                Available models ({testResult.models.length}) — click to select:
              </span>
              <div className="flex flex-wrap gap-1">
                {testResult.models.slice(0, 12).map((model) => (
                  <button
                    key={model}
                    type="button"
                    onClick={() => setForm((prev) => ({ ...prev, defaultModel: model }))}
                    className="px-1.5 py-0.5 rounded bg-vega-bg border border-vega-border hover:border-vega-accent font-mono text-[10px] text-vega-accent transition-colors"
                  >
                    {model}
                  </button>
                ))}
                {testResult.models.length > 12 && (
                  <span className="text-[10px] text-vega-accent/60">+{testResult.models.length - 12} more</span>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      <Section
        title="Add / Configure Provider"
        description="Choose a preset or enter any OpenAI-compatible, native, or custom HTTP JSON API"
      >
        <SettingSelect
          label="Provider Preset"
          value={selectedPresetId}
          options={[
            { value: '', label: 'Select a preset to auto-fill...' },
            ...presets.map((preset) => ({ value: preset.id, label: preset.name })),
          ]}
          onChange={handlePresetChange}
        />

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <SettingInput
            label="Profile ID"
            value={form.id}
            onChange={(val) => setForm((prev) => ({ ...prev, id: val }))}
            placeholder="e.g. openai, my-custom-llm"
          />
          <SettingInput
            label="Display Name"
            value={form.name}
            onChange={(val) => setForm((prev) => ({ ...prev, name: val }))}
            placeholder="e.g. OpenAI Production"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <SettingSelect
            label="Protocol"
            value={form.protocol}
            options={PROTOCOL_OPTIONS}
            onChange={(val) => setForm((prev) => ({ ...prev, protocol: val as InferenceProtocol }))}
          />
          <SettingInput
            label="Default Model"
            value={form.defaultModel}
            onChange={(val) => setForm((prev) => ({ ...prev, defaultModel: val }))}
            placeholder="e.g. gpt-4o-mini, llama3.2"
          />
        </div>

        <SettingInput
          label="Base URL"
          value={form.baseUrl}
          onChange={(val) => setForm((prev) => ({ ...prev, baseUrl: val }))}
          placeholder="https://api.openai.com/v1"
        />

        <SettingInput
          label="API Key"
          type="password"
          value={form.apiKey}
          onChange={(val) => setForm((prev) => ({ ...prev, apiKey: val }))}
          placeholder="Leave blank to keep existing key"
        />

        <div className="pt-1">
          <button
            type="button"
            onClick={() => setShowAdvanced((prev) => !prev)}
            className="inline-flex items-center gap-1.5 text-xs text-vega-accent/80 hover:text-vega-accent transition-colors"
          >
            {showCustomOptions ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            Advanced Custom API Options
          </button>

          {showCustomOptions && (
            <div className="mt-3 p-3.5 rounded-xl bg-vega-bg/50 border border-vega-border space-y-3">
              <SettingInput
                label="Response JSON Path"
                value={form.responseJsonPath}
                onChange={(val) => setForm((prev) => ({ ...prev, responseJsonPath: val }))}
                placeholder="choices.0.message.content"
              />
              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-white">Custom Headers JSON</label>
                <textarea
                  rows={2}
                  value={form.customHeadersJson}
                  onChange={(e) => setForm((prev) => ({ ...prev, customHeadersJson: e.target.value }))}
                  placeholder='{"X-API-Key": "{api_key}"}'
                  className="w-full px-3 py-1.5 rounded-lg bg-vega-bg border border-vega-border text-white font-mono text-xs focus:outline-none focus:border-vega-accent transition-colors"
                />
              </div>
              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-white">Request Body Template JSON (Optional)</label>
                <textarea
                  rows={3}
                  value={form.requestBodyTemplateJson}
                  onChange={(e) => setForm((prev) => ({ ...prev, requestBodyTemplateJson: e.target.value }))}
                  placeholder='{"model": "{model}", "messages": [{"role": "user", "content": "{prompt}"}]}'
                  className="w-full px-3 py-1.5 rounded-lg bg-vega-bg border border-vega-border text-white font-mono text-xs focus:outline-none focus:border-vega-accent transition-colors"
                />
              </div>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2.5 pt-2">
          <button
            type="button"
            onClick={() => void handleTestFormConnection()}
            disabled={busyAction !== null}
            className="px-3.5 py-2 rounded-lg text-xs font-medium border border-vega-border text-white hover:border-vega-accent/60 disabled:opacity-50 transition-colors"
          >
            {busyAction === 'test-form' ? 'Testing...' : 'Test Connection'}
          </button>
          <button
            type="button"
            onClick={() => void handleSaveAndActivate()}
            disabled={busyAction !== null}
            className="px-4 py-2 rounded-lg text-xs font-semibold bg-vega-accent text-black hover:bg-vega-accent/90 disabled:opacity-50 transition-colors"
          >
            {busyAction === 'save-activate' ? 'Saving...' : 'Save & Activate'}
          </button>
        </div>
      </Section>
    </div>
  )
}

function Section({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <div className="space-y-4">
      <div className="border-b border-vega-border/40 pb-2">
        <h3 className="font-semibold text-white text-base">{title}</h3>
        {description && <p className="text-xs text-vega-accent/50 mt-0.5">{description}</p>}
      </div>
      <div className="space-y-4">{children}</div>
    </div>
  )
}

function SettingToggle({ label, description, value, onChange }: { label: string; description?: string; value: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="flex items-center justify-between py-2">
      <div className="flex-1 pr-4">
        <p className="text-sm font-medium text-white">{label}</p>
        {description && <p className="text-xs text-vega-accent/50 mt-0.5">{description}</p>}
      </div>
      <label className="relative inline-flex items-center cursor-pointer">
        <input
          type="checkbox"
          checked={value}
          onChange={(e) => onChange(e.target.checked)}
          className="sr-only peer"
        />
        <div className="w-10 h-5 bg-vega-border/60 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:bg-vega-accent after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-4 after:w-4 after:transition-all"></div>
      </label>
    </div>
  )
}

function SettingInput({ label, value, onChange, placeholder, type = 'text' }: { label: string; value: string; onChange: (v: string) => void; placeholder?: string; type?: string }) {
  return (
    <div className="space-y-1.5">
      <label className="block text-xs font-medium text-white">{label}</label>
      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="w-full px-3 py-1.5 rounded-lg bg-vega-bg border border-vega-border text-white text-sm focus:outline-none focus:border-vega-accent transition-colors"
      />
    </div>
  )
}

function SettingSelect({ label, value, options, onChange }: { label: string; value: string; options: Array<{ value: string; label: string }>; onChange: (v: string) => void }) {
  return (
    <div className="space-y-1.5">
      <label className="block text-xs font-medium text-white">{label}</label>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full px-3 py-1.5 rounded-lg bg-vega-bg border border-vega-border text-white text-sm focus:outline-none focus:border-vega-accent transition-colors"
      >
        {options.map((opt) => (
          <option key={opt.value} value={opt.value} className="bg-vega-panel text-white">
            {opt.label}
          </option>
        ))}
      </select>
    </div>
  )
}

function SettingSlider({ label, value, onChange, min, max, step = 1 }: { label: string; value: number; onChange: (v: number) => void; min: number; max: number; step?: number }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between">
        <label className="block text-xs font-medium text-white">{label}</label>
        <span className="text-xs font-mono text-vega-accent">{value}</span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full h-1.5 bg-vega-border rounded-lg appearance-none accent-vega-accent cursor-pointer"
      />
    </div>
  )
}

interface ScheduledRoutineItem {
  id: string
  name: string
  description?: string
  preset_type?: string
  interval_seconds: number
  prompt?: string
  enabled: boolean
  last_status?: string
  last_output?: string
  run_count?: number
}

interface SkillItem {
  id: string
  name: string
  description?: string
  category?: string
  triggers?: string[]
  instructions?: string
  source?: string
}

interface EfficiencySummary {
  total_runs: number
  success_count: number
  success_rate_pct: number
  avg_latency_ms: number
  avg_tokens_per_sec: number
  total_tokens_est: number
}

function AutomationSkillsTab() {
  const [schedules, setSchedules] = useState<ScheduledRoutineItem[]>([])
  const [skills, setSkills] = useState<SkillItem[]>([])
  const [efficiency, setEfficiency] = useState<EfficiencySummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [banner, setBanner] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)
  const [newSkillName, setNewSkillName] = useState('')
  const [newSkillTrigger, setNewSkillTrigger] = useState('')
  const [newSkillInstructions, setNewSkillInstructions] = useState('')

  const loadAll = useCallback(async () => {
    setLoading(true)
    try {
      const [schedData, skillData, effData] = await Promise.all([
        apiRequest<{ schedules?: ScheduledRoutineItem[] }>('/api/v1/schedules'),
        apiRequest<{ skills?: SkillItem[] }>('/api/v1/skills'),
        apiRequest<{ summary?: EfficiencySummary }>('/api/v1/efficiency'),
      ])
      setSchedules(schedData.schedules ?? [])
      setSkills(skillData.skills ?? [])
      setEfficiency(effData.summary ?? null)
    } catch (err) {
      setBanner({ type: 'err', text: err instanceof Error ? err.message : 'Failed loading automation data' })
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const handleToggleSchedule = async (item: ScheduledRoutineItem) => {
    setBusyId(item.id)
    setBanner(null)
    try {
      const res = await apiRequest<{ schedule: ScheduledRoutineItem }>(`/api/v1/schedules/${encodeURIComponent(item.id)}`, {
        method: 'PATCH',
        body: JSON.stringify({ enabled: !item.enabled }),
      })
      setSchedules((prev) => prev.map((s) => (s.id === item.id ? res.schedule : s)))
    } catch (err) {
      setBanner({ type: 'err', text: err instanceof Error ? err.message : 'Failed updating schedule' })
    } finally {
      setBusyId(null)
    }
  }

  const handleRunNow = async (item: ScheduledRoutineItem) => {
    setBusyId(`run-${item.id}`)
    setBanner(null)
    try {
      const res = await apiRequest<{ schedule: ScheduledRoutineItem }>(`/api/v1/schedules/${encodeURIComponent(item.id)}/run`, {
        method: 'POST',
      })
      setSchedules((prev) => prev.map((s) => (s.id === item.id ? res.schedule : s)))
      setBanner({ type: 'ok', text: `${item.name} completed: ${res.schedule.last_output || 'OK'}` })
      void loadAll()
    } catch (err) {
      setBanner({ type: 'err', text: err instanceof Error ? err.message : 'Routine execution failed' })
    } finally {
      setBusyId(null)
    }
  }

  const handleAddSkill = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newSkillName.trim()) return
    setBusyId('add-skill')
    setBanner(null)
    try {
      const res = await apiRequest<{ skill: SkillItem }>('/api/v1/skills', {
        method: 'POST',
        body: JSON.stringify({
          name: newSkillName.trim(),
          triggers: newSkillTrigger
            .split(',')
            .map((t) => t.trim())
            .filter(Boolean),
          instructions: newSkillInstructions.trim(),
          description: newSkillInstructions.trim().slice(0, 120) || 'Custom user skill',
        }),
      })
      setSkills((prev) => [...prev.filter((s) => s.id !== res.skill.id), res.skill])
      setNewSkillName('')
      setNewSkillTrigger('')
      setNewSkillInstructions('')
      setBanner({ type: 'ok', text: `Skill "${res.skill.name}" saved.` })
    } catch (err) {
      setBanner({ type: 'err', text: err instanceof Error ? err.message : 'Failed saving skill' })
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs text-vega-accent/80">
          <Zap className="w-4 h-4 text-vega-accent" />
          <span>Scheduled Agent Routines, Modular Skills &amp; Trace Efficiency</span>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-vega-border text-xs text-vega-accent hover:border-vega-accent disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {banner && (
        <div
          className={`px-3 py-2 rounded-lg border text-xs ${
            banner.type === 'err'
              ? 'bg-vega-red/10 border-vega-red/40 text-vega-red'
              : 'bg-vega-green/10 border-vega-green/40 text-vega-green'
          }`}
        >
          {banner.text}
        </div>
      )}

      {efficiency && (
        <Section title="Efficiency &amp; Trace Metrics" description="Real-time throughput and latency tracked across CLI, WebSocket, and HTTP runs">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            <div className="p-3 rounded-lg bg-vega-bg border border-vega-border">
              <div className="text-[11px] text-vega-accent/60">Total Traces</div>
              <div className="text-lg font-mono font-semibold text-white">{efficiency.total_runs}</div>
            </div>
            <div className="p-3 rounded-lg bg-vega-bg border border-vega-border">
              <div className="text-[11px] text-vega-accent/60">Success Rate</div>
              <div className="text-lg font-mono font-semibold text-vega-green">{efficiency.success_rate_pct}%</div>
            </div>
            <div className="p-3 rounded-lg bg-vega-bg border border-vega-border">
              <div className="text-[11px] text-vega-accent/60">Avg Latency</div>
              <div className="text-lg font-mono font-semibold text-vega-accent">{Math.round(efficiency.avg_latency_ms)} ms</div>
            </div>
            <div className="p-3 rounded-lg bg-vega-bg border border-vega-border">
              <div className="text-[11px] text-vega-accent/60">Throughput</div>
              <div className="text-lg font-mono font-semibold text-white">{efficiency.avg_tokens_per_sec} tok/s</div>
            </div>
          </div>
        </Section>
      )}

      <Section title="Scheduled Agents" description="Background routines like Morning Digest &amp; Monitor Operative">
        <div className="space-y-2.5">
          {schedules.map((item) => (
            <div key={item.id} className="p-3 rounded-xl bg-vega-bg/70 border border-vega-border space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium text-white">{item.name}</span>
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-vega-panel border border-vega-border text-vega-accent/80">
                      every {item.interval_seconds}s
                    </span>
                    {item.run_count ? (
                      <span className="text-[10px] font-mono text-vega-accent/60">runs: {item.run_count}</span>
                    ) : null}
                  </div>
                  {item.description && <p className="text-xs text-vega-accent/60 mt-0.5">{item.description}</p>}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void handleRunNow(item)}
                    disabled={busyId !== null}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-vega-accent/15 border border-vega-accent/40 text-xs text-vega-accent hover:bg-vega-accent/25 disabled:opacity-50"
                  >
                    <Play className="w-3 h-3" />
                    {busyId === `run-${item.id}` ? 'Running...' : 'Run Now'}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleToggleSchedule(item)}
                    disabled={busyId !== null}
                    className={`px-2.5 py-1 rounded-lg text-xs border transition-colors ${
                      item.enabled
                        ? 'bg-vega-green/15 border-vega-green/40 text-vega-green'
                        : 'bg-vega-panel border-vega-border text-vega-accent/60'
                    }`}
                  >
                    {item.enabled ? 'Enabled' : 'Paused'}
                  </button>
                </div>
              </div>
              {item.last_output && (
                <p className="text-xs font-mono text-white/80 bg-vega-panel/70 p-2 rounded border border-vega-border/60 break-words">
                  {item.last_output}
                </p>
              )}
            </div>
          ))}
        </div>
      </Section>

      <Section title="Loaded Skills" description="Automatic prompt-triggered skills loaded from built-ins &amp; skills/*.md">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          {skills.map((skill) => (
            <div key={skill.id} className="p-3 rounded-lg bg-vega-bg border border-vega-border space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-white">{skill.name}</span>
                <span className="text-[10px] font-mono text-vega-accent/70">{skill.category || 'skill'}</span>
              </div>
              {skill.description && <p className="text-[11px] text-vega-accent/60">{skill.description}</p>}
              {skill.triggers && skill.triggers.length > 0 && (
                <div className="flex flex-wrap gap-1 pt-1">
                  {skill.triggers.slice(0, 4).map((trig) => (
                    <span key={trig} className="px-1.5 py-0.5 rounded bg-vega-panel border border-vega-border text-[10px] font-mono text-vega-accent/80">
                      {trig}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        <form onSubmit={(e) => void handleAddSkill(e)} className="pt-3 border-t border-vega-border/60 space-y-2.5">
          <div className="text-xs font-medium text-white">Add Custom Skill</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <input
              type="text"
              value={newSkillName}
              onChange={(e) => setNewSkillName(e.target.value)}
              placeholder="Skill name (e.g. Deploy Reviewer)"
              className="px-3 py-1.5 rounded-lg bg-vega-bg border border-vega-border text-white text-xs focus:outline-none focus:border-vega-accent"
            />
            <input
              type="text"
              value={newSkillTrigger}
              onChange={(e) => setNewSkillTrigger(e.target.value)}
              placeholder="Triggers (comma separated, e.g. deploy, release)"
              className="px-3 py-1.5 rounded-lg bg-vega-bg border border-vega-border text-white text-xs focus:outline-none focus:border-vega-accent"
            />
          </div>
          <textarea
            rows={2}
            value={newSkillInstructions}
            onChange={(e) => setNewSkillInstructions(e.target.value)}
            placeholder="Instructions for JARVIS when triggered..."
            className="w-full px-3 py-1.5 rounded-lg bg-vega-bg border border-vega-border text-white text-xs focus:outline-none focus:border-vega-accent"
          />
          <button
            type="submit"
            disabled={busyId !== null || !newSkillName.trim()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-vega-accent text-black text-xs font-semibold hover:bg-vega-accent-bright disabled:opacity-50"
          >
            <Plus className="w-3.5 h-3.5" />
            Save Skill
          </button>
        </form>
      </Section>
    </div>
  )
}