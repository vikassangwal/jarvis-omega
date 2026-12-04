/**
 * JARVIS OMEGA - Settings Store
 * ==============================
 * User settings and preferences store.
 */

import { create } from 'zustand';
import { createJSONStorage, persist, type StateStorage } from 'zustand/middleware';

const memoryStorage: StateStorage = {
  getItem: () => null,
  setItem: () => {},
  removeItem: () => {},
};

const safeStorage = createJSONStorage(() => {
  try {
    if (
      typeof window !== 'undefined' &&
      window.localStorage &&
      typeof window.localStorage.setItem === 'function'
    ) {
      return window.localStorage;
    }
  } catch {
    // Ignore unavailable storage
  }
  return memoryStorage;
});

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
  autoListen: boolean;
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

export interface AppSettings {
  language: string;
  theme: 'dark' | 'light' | 'system';
  proactiveSuggestions: boolean;
  wakeWord: string;
  autoListen: boolean;
  voiceProvider: string;
  voiceId: string;
  voiceSpeed: number;
  voicePitch: number;
  voiceVolume: number;
  clapDetection: boolean;
  bargeInEnabled: boolean;
  visionEnabled: boolean;
  faceRecognitionEnabled: boolean;
  objectDetectionEnabled: boolean;
  autoStart: boolean;
  startMinimized: boolean;
}

interface SettingsState {
  voice: VoiceSettings;
  ui: UISettings;
  system: SystemSettings;
  privacy: PrivacySettings;
  plugins: PluginSettings;
  settings: AppSettings;

  // Actions
  updateSettings: (partial: Partial<AppSettings>) => void;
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
  autoListen: true,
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

const defaultAppSettings: AppSettings = {
  language: defaultUISettings.language,
  theme: defaultUISettings.theme,
  proactiveSuggestions: true,
  wakeWord: defaultVoiceSettings.wakeWord,
  autoListen: defaultVoiceSettings.autoListen,
  voiceProvider: defaultVoiceSettings.ttsEngine,
  voiceId: 'en-US-AriaNeural',
  voiceSpeed: defaultVoiceSettings.ttsSpeed,
  voicePitch: defaultVoiceSettings.ttsPitch,
  voiceVolume: defaultVoiceSettings.ttsVolume,
  clapDetection: defaultVoiceSettings.clapDetection,
  bargeInEnabled: true,
  visionEnabled: true,
  faceRecognitionEnabled: false,
  objectDetectionEnabled: false,
  autoStart: defaultSystemSettings.autoStart,
  startMinimized: defaultSystemSettings.startMinimized,
};

export const useSettingsStore = create<SettingsState>()(
  persist(
    (set, get) => ({
      voice: defaultVoiceSettings,
      ui: defaultUISettings,
      system: defaultSystemSettings,
      privacy: defaultPrivacySettings,
      plugins: defaultPluginSettings,
      settings: defaultAppSettings,

      updateSettings: (partial) => set(state => {
        const nextSettings = { ...state.settings, ...partial };
        return {
          settings: nextSettings,
          ui: {
            ...state.ui,
            ...(partial.language !== undefined ? { language: partial.language } : {}),
            ...(partial.theme !== undefined ? { theme: partial.theme } : {}),
          },
          voice: {
            ...state.voice,
            ...(partial.wakeWord !== undefined ? { wakeWord: partial.wakeWord } : {}),
            ...(partial.autoListen !== undefined ? { autoListen: partial.autoListen } : {}),
            ...(partial.voiceProvider !== undefined ? { ttsEngine: partial.voiceProvider } : {}),
            ...(partial.voiceSpeed !== undefined ? { ttsSpeed: partial.voiceSpeed } : {}),
            ...(partial.voicePitch !== undefined ? { ttsPitch: partial.voicePitch } : {}),
            ...(partial.voiceVolume !== undefined ? { ttsVolume: partial.voiceVolume } : {}),
            ...(partial.clapDetection !== undefined ? { clapDetection: partial.clapDetection } : {}),
          },
          system: {
            ...state.system,
            ...(partial.autoStart !== undefined ? { autoStart: partial.autoStart } : {}),
            ...(partial.startMinimized !== undefined ? { startMinimized: partial.startMinimized } : {}),
          },
        };
      }),

      updateVoiceSettings: (settings) => set(state => ({
        voice: { ...state.voice, ...settings },
        settings: {
          ...state.settings,
          ...(settings.wakeWord !== undefined ? { wakeWord: settings.wakeWord } : {}),
          ...(settings.autoListen !== undefined ? { autoListen: settings.autoListen } : {}),
          ...(settings.ttsEngine !== undefined ? { voiceProvider: settings.ttsEngine } : {}),
          ...(settings.ttsSpeed !== undefined ? { voiceSpeed: settings.ttsSpeed } : {}),
          ...(settings.ttsPitch !== undefined ? { voicePitch: settings.ttsPitch } : {}),
          ...(settings.ttsVolume !== undefined ? { voiceVolume: settings.ttsVolume } : {}),
          ...(settings.clapDetection !== undefined ? { clapDetection: settings.clapDetection } : {}),
        },
      })),

      updateUISettings: (settings) => set(state => ({
        ui: { ...state.ui, ...settings },
        settings: {
          ...state.settings,
          ...(settings.language !== undefined ? { language: settings.language } : {}),
          ...(settings.theme !== undefined ? { theme: settings.theme } : {}),
        },
      })),

      updateSystemSettings: (settings) => set(state => ({
        system: { ...state.system, ...settings },
        settings: {
          ...state.settings,
          ...(settings.autoStart !== undefined ? { autoStart: settings.autoStart } : {}),
          ...(settings.startMinimized !== undefined ? { startMinimized: settings.startMinimized } : {}),
        },
      })),

      updatePrivacySettings: (settings) => set(state => ({
        privacy: { ...state.privacy, ...settings },
      })),

      updatePluginSettings: (settings) => set(state => ({
        plugins: { ...state.plugins, ...settings },
      })),

      resetVoiceSettings: () => set(state => ({
        voice: defaultVoiceSettings,
        settings: {
          ...state.settings,
          wakeWord: defaultVoiceSettings.wakeWord,
          autoListen: defaultVoiceSettings.autoListen,
          voiceProvider: defaultVoiceSettings.ttsEngine,
          voiceSpeed: defaultVoiceSettings.ttsSpeed,
          voicePitch: defaultVoiceSettings.ttsPitch,
          voiceVolume: defaultVoiceSettings.ttsVolume,
          clapDetection: defaultVoiceSettings.clapDetection,
        },
      })),
      resetUISettings: () => set(state => ({
        ui: defaultUISettings,
        settings: {
          ...state.settings,
          language: defaultUISettings.language,
          theme: defaultUISettings.theme,
        },
      })),
      resetAllSettings: () => set({
        voice: defaultVoiceSettings,
        ui: defaultUISettings,
        system: defaultSystemSettings,
        privacy: defaultPrivacySettings,
        plugins: defaultPluginSettings,
        settings: defaultAppSettings,
      }),

      exportSettings: () => {
        const state = get();
        return JSON.stringify({
          voice: state.voice,
          ui: state.ui,
          system: state.system,
          privacy: state.privacy,
          plugins: state.plugins,
          settings: state.settings,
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
            settings: { ...state.settings, ...data.settings },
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
      storage: safeStorage,
      migrate: (persistedState: any, _version: number) => {
        // Handle migrations if needed
        return {
          ...persistedState,
          voice: { ...defaultVoiceSettings, ...persistedState?.voice },
          ui: { ...defaultUISettings, ...persistedState?.ui },
          system: { ...defaultSystemSettings, ...persistedState?.system },
          privacy: { ...defaultPrivacySettings, ...persistedState?.privacy },
          plugins: { ...defaultPluginSettings, ...persistedState?.plugins },
          settings: { ...defaultAppSettings, ...persistedState?.settings },
        };
      },
    }
  )
);

export default useSettingsStore;