import React, { useState } from 'react'
import { X, Settings as SettingsIcon, Volume2, Eye, Cpu, Info } from 'lucide-react'
import { useVegaStore } from '../../stores/vegaStore'
import { useSettingsStore } from '../../stores/settingsStore'

export function SettingsModal() {
  const { panelOpen, setPanelOpen } = useVegaStore((state) => ({
    panelOpen: state.panelOpen,
    setPanelOpen: state.setPanelOpen,
  }))
  const { settings, updateSettings } = useSettingsStore()
  const [activeTab, setActiveTab] = useState<'general' | 'voice' | 'vision' | 'system' | 'about'>('general')

  const isOpen = panelOpen && panelOpen['settings']

  if (!isOpen) return null

  const closeModal = () => setPanelOpen('settings', false)

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-md">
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
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content with Sidebar */}
        <div className="flex flex-1 overflow-hidden">
          {/* Navigation */}
          <div className="w-48 border-r border-vega-border p-3 space-y-1 bg-vega-bg/50">
            <button
              onClick={() => setActiveTab('general')}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'general' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <SettingsIcon className="w-4 h-4" />
              General
            </button>
            <button
              onClick={() => setActiveTab('voice')}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'voice' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <Volume2 className="w-4 h-4" />
              Voice & Audio
            </button>
            <button
              onClick={() => setActiveTab('vision')}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'vision' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <Eye className="w-4 h-4" />
              Vision
            </button>
            <button
              onClick={() => setActiveTab('system')}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                activeTab === 'system' ? 'bg-vega-accent/20 text-vega-accent' : 'text-vega-accent/60 hover:text-white hover:bg-vega-border/30'
              }`}
            >
              <Cpu className="w-4 h-4" />
              System
            </button>
            <button
              onClick={() => setActiveTab('about')}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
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
              <Section title="General Preferences" description="Basic system and behavior preferences">
                <SettingInput
                  label="Language"
                  value={settings.language || 'en'}
                  onChange={(val) => updateSettings({ language: val })}
                  placeholder="en, hi, es..."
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
                <SettingInput
                  label="Wake Word"
                  value={settings.wakeWord || 'Jarvis'}
                  onChange={(val) => updateSettings({ wakeWord: val })}
                />
                <SettingSelect
                  label="Voice Provider"
                  value={settings.voiceProvider || 'edge'}
                  options={[
                    { value: 'edge', label: 'Edge TTS (Free / Fast)' },
                    { value: 'elevenlabs', label: 'ElevenLabs (Premium)' },
                    { value: 'coqui', label: 'Coqui TTS (Local)' },
                    { value: 'piper', label: 'Piper TTS (Local Fast)' },
                  ]}
                  onChange={(val: any) => updateSettings({ voiceProvider: val })}
                />
                <SettingSlider
                  label="Voice Speed"
                  value={settings.voiceSpeed || 1.0}
                  min={0.5}
                  max={2.0}
                  step={0.1}
                  onChange={(val) => updateSettings({ voiceSpeed: val })}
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
                <SettingToggle
                  label="Auto Start on Boot"
                  description="Launch JARVIS OMEGA automatically on Windows startup"
                  value={settings.autoStart ?? false}
                  onChange={(val) => updateSettings({ autoStart: val })}
                />
                <SettingToggle
                  label="Start Minimized"
                  description="Start in system tray without opening window"
                  value={settings.startMinimized ?? true}
                  onChange={(val) => updateSettings({ startMinimized: val })}
                />
              </Section>
            )}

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