/**
 * JARVIS OMEGA - Settings Store
 * ==============================
 * User settings and preferences store.
 */

import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface VoiceSettings {
  voicePreset: string;
  voiceProfileId: string;
  ttsSpeed: number;
  ttsPitch: number;
  ttsVolume: number;
  ttsStability?: number;
  ttsSimilarityBoost?: number;
  ttsStyleExaggeration?: number;
  ttsNormalize: boolean;
  ttsAddPadding: boolean;
  ttsEngine: string;
  sttEnabled: boolean;
  sttModel: string;
  sttLanguage: string;
  wakeWord: string;
  wakeWordThreshold: number;
  clapDetection: boolean;
  clapThreshold: number;
}

interface UISettings {
  theme: 'dark' | 'light' | 'system';
  language: string;
  animationsEnabled: boolean;
  reducedMotion: boolean;
  compactMode: boolean;
  sidebarWidth: number;
  fontSize: number;
  hapticFeedback: boolean;
}

interface SystemSettings {
  autoStart: boolean;
  minimizeToTray: boolean;
  startMinimized: boolean;
  checkUpdates: boolean;
  telemetryEnabled: boolean;
  crashReporting: boolean;
  logLevel: 'debug' | 'info' | 'warn' | 'error';
}

interface PrivacySettings {
  localOnly: boolean;
  anonymizeData: boolean;
  saveHistory: boolean;
  historyRetentionDays: number;
  allowAnalytics: boolean;
  shareUsageData: boolean;
}

interface PluginSettings {
  enabledPlugins: string[];
  pluginConfigs: Record<string, any>;
}

interface SettingsState {
  voice: VoiceSettings;
  ui: UISettings;
  system: SystemSettings;
  privacy: PrivacySettings;
  plugins: PluginSettings;

  // Actions
  updateVoiceSettings: (settings: Partial<VoiceSettings>) => void;
  updateUISettings: (settings: Partial<UISettings>) => void;
  updateSystemSettings: (settings: Partial<SystemSettings>) => void;
  updatePrivacySettings: (settings: Partial<PrivacySettings>) => void;
  updatePluginSettings: (settings: Partial<PluginSettings>) => void;

  // Reset
  resetVoiceSettings: () => void;
  resetUISettings: () => void;
  resetAllSettings: () => void;

  // Import/Export
  exportSettings: () => string;
  importSettings: (json: string) => boolean;
}

const defaultVoiceSettings: VoiceSettings = {
  voicePreset: 'jarvis_classic',
  voiceProfileId: 'jarvis_prime',
  ttsSpeed: 0.95,
  ttsPitch: -2.0,
  ttsVolume: 1.0,
  ttsStability: 0.6,
  ttsSimilarityBoost: 0.8,
  ttsStyleExaggeration: 0.2,
  ttsNormalize: true,
  ttsAddPadding: true,
  ttsEngine: 'edge',
  sttEnabled: true,
  sttModel: 'large-v3',
  sttLanguage: 'en',
  wakeWord: 'hey jarvis',
  wakeWordThreshold: 0.7,
  clapDetection: true,
  clapThreshold: 0.8,
};

const defaultUISettings: UISettings = {
  theme: 'dark',
  language: 'en',
  animationsEnabled: true,
  reducedMotion: false,
  compactMode: false,
  sidebarWidth: 280,
  fontSize: 14,
  hapticFeedback: true,
};

const defaultSystemSettings: SystemSettings = {
  autoStart: false,
  minimizeToTray: true,
  startMinimized: true,
  checkUpdates: true,
  telemetryEnabled: false,
  crashReporting: true,
  logLevel: 'info',
};

const defaultPrivacySettings: PrivacySettings = {
  localOnly: true,
  anonymizeData: true,
  saveHistory: true,
  historyRetentionDays: 30,
  allowAnalytics: false,
  shareUsageData: false,
};

const defaultPluginSettings: PluginSettings = {
  enabledPlugins: [],
  pluginConfigs: {},
};

export const useSettingsStore = create<SettingsState>()(
  persist(
    (set, get) => ({
      voice: defaultVoiceSettings,
      ui: defaultUISettings,
      system: defaultSystemSettings,
      privacy: defaultPrivacySettings,
      plugins: defaultPluginSettings,

      updateVoiceSettings: (settings) => set(state => ({
        voice: { ...state.voice, ...settings },
      })),

      updateUISettings: (settings) => set(state => ({
        ui: { ...state.ui, ...settings },
      })),

      updateSystemSettings: (settings) => set(state => ({
        system: { ...state.system, ...settings },
      })),

      updatePrivacySettings: (settings) => set(state => ({
        privacy: { ...state.privacy, ...settings },
      })),

      updatePluginSettings: (settings) => set(state => ({
        plugins: { ...state.plugins, ...settings },
      })),

      resetVoiceSettings: () => set({ voice: defaultVoiceSettings }),
      resetUISettings: () => set({ ui: defaultUISettings }),
      resetAllSettings: () => set({
        voice: defaultVoiceSettings,
        ui: defaultUISettings,
        system: defaultSystemSettings,
        privacy: defaultPrivacySettings,
        plugins: defaultPluginSettings,
      }),

      exportSettings: () => {
        const state = get();
        return JSON.stringify({
          voice: state.voice,
          ui: state.ui,
          system: state.system,
          privacy: state.privacy,
          plugins: state.plugins,
        }, null, 2);
      },

      importSettings: (json) => {
        try {
          const data = JSON.parse(json);
          set(state => ({
            voice: { ...state.voice, ...data.voice },
            ui: { ...state.ui, ...data.ui },
            system: { ...state.system, ...data.system },
            privacy: { ...state.privacy, ...data.privacy },
            plugins: { ...state.plugins, ...data.plugins },
          }));
          return true;
        } catch {
          return false;
        }
      },
    }),
    {
      name: 'jarvis-settings',
      version: 1,
      migrate: (persistedState: any, version: number) => {
        // Handle migrations if needed
        return {
          ...persistedState,
          voice: { ...defaultVoiceSettings, ...persistedState.voice },
          ui: { ...defaultUISettings, ...persistedState.ui },
          system: { ...defaultSystemSettings, ...persistedState.system },
          privacy: { ...defaultPrivacySettings, ...persistedState.privacy },
          plugins: { ...defaultPluginSettings, ...persistedState.plugins },
        };
      },
    }
  )
);

export default useSettingsStore;