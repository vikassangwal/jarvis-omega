import { create } from 'zustand'
import { subscribeWithSelector } from 'zustand/middleware'
import { useShallow } from 'zustand/react/shallow'
import { getStoredValue, setStoredValue } from '@utils/api'

export type HologramShape = 'sphere_rings' | 'arc_reactor' | 'dna_helix' | 'matrix_cube'

export interface UiThemeState {
  title: string
  primary_color: string
  accent_color: string
  bg_color: string
  hologram_shape: HologramShape
  preset_name: string
}

export interface AgentStatus {
  name: string
  status: 'idle' | 'running' | 'processing' | 'error' | 'offline'
  progress?: number
  currentTask?: string
  lastUpdate: number
}

export interface VisionDetection {
  id: string
  type: 'object' | 'face' | 'gesture' | 'hand' | 'pose' | 'text' | 'screen' | 'screen_ui'
  label: string
  confidence: number
  bbox: { x: number; y: number; width: number; height: number }
  metadata?: Record<string, any>
  source: 'webcam' | 'screen'
  timestamp: number
}

export interface SystemMetrics {
  cpu: number
  memory: number
  disk: number
  network: { up: number; down: number }
  gpu?: { usage: number; memory: number; temp: number }
  battery?: { level: number; charging: boolean }
  timestamp: number
  // Extended backend metrics fields
  cpu_percent?: number
  cpu_per_core?: number[]
  cpu_freq_mhz?: number
  load_avg?: number[]
  memory_total?: number
  memory_available?: number
  memory_used?: number
  memory_percent?: number
  swap_percent?: number
  disk_total?: number
  disk_used?: number
  disk_free?: number
  disk_percent?: number
  disk_io_read_mb?: number
  disk_io_write_mb?: number
  net_bytes_sent?: number
  net_bytes_recv?: number
  net_packets_sent?: number
  net_packets_recv?: number
  net_errors?: number
  net_drop?: number
  interfaces?: Record<string, { addresses?: Array<{ family: string; address: string }>; is_up?: boolean; speed?: number; bytes_recv?: number; bytes_sent?: number }>
  battery_percent?: number | null
  battery_plugged?: boolean | null
  battery_time_left?: number | null
  process_count?: number
  top_processes?: Array<{ pid: number; name: string; username?: string; cpu_percent?: number; memory_percent?: number; status?: string; started?: number; cmdline?: string[] }>
  gpu_percent?: number | null
  gpu_memory_percent?: number | null
  gpu_temp_c?: number | null
  custom_metrics?: Record<string, unknown>
}

export interface PendingApproval {
  approval_id: string
  task: string
  message: string
  timeout?: number
  timestamp?: number
  action?: string
  category?: string
  risk_level?: number
  target_scope?: string
  what?: string
  why?: string
  data_accessed?: string
  risks?: string[]
  recurring_eligible?: boolean
  expires_at?: number
  context?: Record<string, unknown>
}

export type AutonomyMode = 'maximum_protection' | 'balanced' | 'autonomous'

export interface SecurityAlert {
  id: string
  timestamp: number
  event_type: string
  severity: string
  category?: string
  user_id?: string
  message: string
  recommendation?: string
}

export interface Notification {
  id: string
  type: 'info' | 'warning' | 'error' | 'success' | 'security'
  title: string
  message: string
  timestamp: number
  read: boolean
  acknowledged?: boolean
  source?: string
  data?: Record<string, unknown>
  metadata?: Record<string, unknown>
  actions?: Array<{ label: string; action: () => void; variant?: 'primary' | 'danger' | 'secondary' }>
  action?: { label: string; handler: () => void }
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp: number
  streaming?: boolean
  metadata?: Record<string, unknown>
}

export interface Task {
  id: string
  title: string
  description?: string
  status: 'pending' | 'in_progress' | 'completed' | 'failed' | 'blocked'
  priority: 'low' | 'medium' | 'high' | 'urgent'
  agent?: string
  assignee?: string
  dueDate?: number | string
  tags?: string[]
  createdAt: number
  updatedAt: number
  progress?: number
  agentResult?: string | null
}

export type WorkspaceTab = 'overview' | 'memory' | 'agents' | 'devices' | 'security'
export type MediaConsentKind = 'microphone' | 'webcam' | 'screen'
export type BackendHealthStatus = 'online' | 'degraded' | 'offline'

export interface MediaConsentState {
  microphone: boolean
  webcam: boolean
  screen: boolean
}

interface VEGAState {
  // Connection & Runtime Health
  isConnected: boolean
  connectionQuality: 'excellent' | 'good' | 'poor' | 'disconnected'
  backendStatus: BackendHealthStatus
  activeModelTier: string

  // Workspace View
  activeWorkspaceTab: WorkspaceTab

  // HUD State
  hudVisible: boolean
  hudMode: 'full' | 'compact' | 'minimal'
  uiTheme: UiThemeState

  // Agents
  agents: Record<string, AgentStatus>
  activeAgent: string | null

  // Vision
  detections: VisionDetection[]
  selectedDetection: VisionDetection | null
  activeVisionSource: 'webcam' | 'screen' | null

  // Media Consent & Device Selection
  mediaConsent: MediaConsentState
  pendingConsentKind: MediaConsentKind | null
  selectedAudioInputId: string

  // System
  systemMetrics: SystemMetrics | null

  // Chat
  messages: ChatMessage[]
  isStreaming: boolean
  pendingApproval: PendingApproval | null
  approvalQueue: PendingApproval[]

  // Tasks
  tasks: Task[]
  selectedTask: Task | null

  // Notifications
  notifications: Notification[]
  unreadCount: number

  // Security & Governance
  autonomyMode: AutonomyMode
  securityAlerts: SecurityAlert[]

  // Voice
  isListening: boolean
  isSpeaking: boolean
  isProcessing: boolean
  voiceVolume: number

  // Command Palette
  isCommandPaletteOpen: boolean

  // Panels
  panelOpen: Record<string, boolean>

  // Settings
  theme: 'dark' | 'light'
  animationsEnabled: boolean
  reducedMotion: boolean

  // Actions
  setConnected: (connected: boolean) => void
  setConnectionQuality: (quality: VEGAState['connectionQuality']) => void
  setBackendStatus: (status: BackendHealthStatus) => void
  setActiveModelTier: (tier: string) => void
  setActiveWorkspaceTab: (tab: WorkspaceTab) => void
  setHUDVisible: (visible: boolean) => void
  setHUDMode: (mode: VEGAState['hudMode']) => void
  setUiTheme: (patch: Partial<UiThemeState>) => void

  // Agent actions
  updateAgentStatus: (name: string, status: Partial<AgentStatus>) => void
  setActiveAgent: (name: string | null) => void

  // Vision actions
  addDetection: (detection: VisionDetection) => void
  clearDetections: () => void
  setSelectedDetection: (detection: VisionDetection | null) => void
  setActiveVisionSource: (source: 'webcam' | 'screen' | null) => void

  // Media consent & audio device actions
  requestMediaConsent: (kind: MediaConsentKind) => void
  cancelMediaConsent: () => void
  grantMediaConsent: (kind: MediaConsentKind) => void
  revokeMediaConsent: (kind: MediaConsentKind) => void
  revokeAllMediaConsent: () => void
  setSelectedAudioInputId: (deviceId: string) => void

  // System actions
  updateSystemMetrics: (metrics: SystemMetrics) => void

  // Chat actions
  addMessage: (message: ChatMessage) => void
  updateMessage: (id: string, content: string, streaming?: boolean) => void
  appendToMessage: (id: string, chunk: string) => void
  setStreaming: (streaming: boolean) => void
  clearMessages: () => void
  setPendingApproval: (approval: PendingApproval | null) => void
  resolveApproval: (approvalId: string) => void

  // Task actions
  setTasks: (tasks: Task[]) => void
  addTask: (task: Task) => void
  updateTask: (id: string, updates: Partial<Task>) => void
  removeTask: (id: string) => void
  setSelectedTask: (task: Task | null) => void

  // Security & Governance actions
  setAutonomyMode: (mode: AutonomyMode) => void
  addSecurityAlert: (alert: SecurityAlert) => void

  // Notification actions
  setNotifications: (notifications: Notification[]) => void
  addNotification: (notification: Omit<Notification, 'id' | 'timestamp' | 'read'> & { id?: string; timestamp?: number; read?: boolean }) => void
  markNotificationRead: (id: string) => void
  markAsRead: (id: string) => void
  markAllAsRead: () => void
  acknowledgeNotification: (id: string) => void
  dismissNotification: (id: string) => void
  clearNotifications: () => void
  clearAll: () => void

  // Voice actions
  setListening: (listening: boolean) => void
  setSpeaking: (speaking: boolean) => void
  setProcessing: (processing: boolean) => void
  setVoiceVolume: (volume: number) => void

  // Command palette actions
  openCommandPalette: () => void
  closeCommandPalette: () => void

  // Panel actions
  togglePanel: (panel: string) => void
  setPanelOpen: (panel: string, open: boolean) => void
  closeAllPanels: () => void

  // Settings
  setTheme: (theme: 'dark' | 'light') => void
  setAnimationsEnabled: (enabled: boolean) => void
  setReducedMotion: (enabled: boolean) => void

  // Reset
  reset: () => void
}

const initialState: Pick<
  VEGAState,
  | 'isConnected'
  | 'connectionQuality'
  | 'backendStatus'
  | 'activeModelTier'
  | 'activeWorkspaceTab'
  | 'hudVisible'
  | 'hudMode'
  | 'uiTheme'
  | 'agents'
  | 'activeAgent'
  | 'detections'
  | 'selectedDetection'
  | 'activeVisionSource'
  | 'mediaConsent'
  | 'pendingConsentKind'
  | 'selectedAudioInputId'
  | 'systemMetrics'
  | 'messages'
  | 'isStreaming'
  | 'pendingApproval'
  | 'approvalQueue'
  | 'tasks'
  | 'selectedTask'
  | 'notifications'
  | 'unreadCount'
  | 'autonomyMode'
  | 'securityAlerts'
  | 'isListening'
  | 'isSpeaking'
  | 'isProcessing'
  | 'voiceVolume'
  | 'isCommandPaletteOpen'
  | 'panelOpen'
  | 'theme'
  | 'animationsEnabled'
  | 'reducedMotion'
> = {
  isConnected: false,
  connectionQuality: 'disconnected',
  backendStatus: 'offline',
  activeModelTier: 'Local 8GB CPU',
  activeWorkspaceTab: 'overview',
  hudVisible: true,
  hudMode: 'full',
  uiTheme: {
    title: 'JARVIS OMEGA',
    primary_color: '#00d4ff',
    accent_color: '#0099cc',
    bg_color: '#0a0a0f',
    hologram_shape: 'sphere_rings',
    preset_name: 'default_cyan',
  },
  agents: {
    orchestrator: { name: 'orchestrator', status: 'offline', lastUpdate: 0 },
    executor: { name: 'executor', status: 'offline', lastUpdate: 0 },
    researcher: { name: 'researcher', status: 'offline', lastUpdate: 0 },
    creative: { name: 'creative', status: 'offline', lastUpdate: 0 },
    guardian: { name: 'guardian', status: 'offline', lastUpdate: 0 },
    planner: { name: 'planner', status: 'offline', lastUpdate: 0 },
    toolsmith: { name: 'toolsmith', status: 'offline', lastUpdate: 0 },
  },
  activeAgent: null,
  detections: [],
  selectedDetection: null,
  activeVisionSource: null,
  mediaConsent: {
    microphone: false,
    webcam: false,
    screen: false,
  },
  pendingConsentKind: null,
  selectedAudioInputId: getStoredValue('jarvis-audio-input-id', 'default') || 'default',
  systemMetrics: null,
  messages: [],
  isStreaming: false,
  pendingApproval: null,
  approvalQueue: [],
  tasks: [],
  selectedTask: null,
  notifications: [],
  unreadCount: 0,
  autonomyMode: 'balanced',
  securityAlerts: [],
  isListening: false,
  isSpeaking: false,
  isProcessing: false,
  voiceVolume: 1,
  isCommandPaletteOpen: false,
  panelOpen: {
    chat: true,
    tasks: true,
    vision: true,
    system: true,
    notifications: true,
    settings: false,
  },
  theme: 'dark',
  animationsEnabled: true,
  reducedMotion: false,
}

const countUnread = (notifications: Notification[]) =>
  notifications.reduce((count, n) => count + (n.read ? 0 : 1), 0)

export const useVegaStore = create<VEGAState>()(
  subscribeWithSelector((set) => ({
    ...initialState,

    // Connection & Runtime Health
    setConnected: (connected) => set((state) => ({
      isConnected: connected,
      connectionQuality: connected ? 'excellent' : 'disconnected',
      backendStatus: connected
        ? 'online'
        : state.backendStatus === 'online'
          ? 'degraded'
          : state.backendStatus,
    })),

    setConnectionQuality: (quality) => set({ connectionQuality: quality }),
    setBackendStatus: (status) => set({ backendStatus: status }),
    setActiveModelTier: (tier) => set({ activeModelTier: tier }),
    setActiveWorkspaceTab: (tab) => set({ activeWorkspaceTab: tab }),

    // HUD
    setHUDVisible: (visible) => set({ hudVisible: visible }),
    setHUDMode: (mode) => set({ hudMode: mode }),

    // Agents
    updateAgentStatus: (name, status) => set((state) => {
      const existing = state.agents[name] || { name, status: 'offline' as const, lastUpdate: 0 }
      return {
        agents: {
          ...state.agents,
          [name]: { ...existing, ...status, name, lastUpdate: Date.now() },
        },
      }
    }),

    setActiveAgent: (name) => set({ activeAgent: name }),

    // Vision
    addDetection: (detection) => set((state) => ({
      detections: [...state.detections.slice(-99), detection]
    })),

    clearDetections: () => set({ detections: [] }),

    setSelectedDetection: (detection) => set({ selectedDetection: detection }),

    setActiveVisionSource: (source) => set({ activeVisionSource: source }),

    // Media Consent & Device Selection
    requestMediaConsent: (kind) => set({ pendingConsentKind: kind }),

    cancelMediaConsent: () => set({ pendingConsentKind: null }),

    grantMediaConsent: (kind) => set((state) => {
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('jarvis:media-consent-granted', { detail: { kind } }))
      }
      return {
        mediaConsent: { ...state.mediaConsent, [kind]: true },
        pendingConsentKind: state.pendingConsentKind === kind ? null : state.pendingConsentKind,
      }
    }),

    revokeMediaConsent: (kind) => set((state) => {
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('jarvis:media-consent-revoked', { detail: { kind } }))
      }
      return {
        mediaConsent: { ...state.mediaConsent, [kind]: false },
        ...(kind === 'webcam' && state.activeVisionSource === 'webcam' ? { activeVisionSource: null } : {}),
        ...(kind === 'screen' && state.activeVisionSource === 'screen' ? { activeVisionSource: null } : {}),
        ...(kind === 'microphone' ? { isListening: false } : {}),
      }
    }),

    revokeAllMediaConsent: () => set((state) => {
      if (typeof window !== 'undefined') {
        const kinds: Array<'microphone' | 'webcam' | 'screen'> = ['microphone', 'webcam', 'screen']
        kinds.forEach((kind) => {
          if (state.mediaConsent[kind]) {
            window.dispatchEvent(new CustomEvent('jarvis:media-consent-revoked', { detail: { kind } }))
          }
        })
      }
      return {
        mediaConsent: { microphone: false, webcam: false, screen: false },
        pendingConsentKind: null,
        activeVisionSource: null,
        isListening: false,
      }
    }),

    setSelectedAudioInputId: (deviceId) => {
      const normalized = deviceId || 'default'
      setStoredValue('jarvis-audio-input-id', normalized)
      set({ selectedAudioInputId: normalized })
    },

    // System
    updateSystemMetrics: (metrics) => set({ systemMetrics: metrics }),

    // Chat
    addMessage: (message) => set((state) => ({
      messages: [...state.messages, message]
    })),

    updateMessage: (id, content, streaming) => set((state) => ({
      messages: state.messages.map(m =>
        m.id === id ? { ...m, content, ...(streaming !== undefined ? { streaming } : {}) } : m
      )
    })),

    appendToMessage: (id, chunk) => set((state) => ({
      messages: state.messages.map(m =>
        m.id === id ? { ...m, content: m.content + chunk, streaming: true } : m
      )
    })),

    setStreaming: (streaming) => set({ isStreaming: streaming }),

    clearMessages: () => set({ messages: [] }),

    setPendingApproval: (approval) => set((state) => {
      if (!approval) {
        return { pendingApproval: null }
      }
      const nextQueue = [
        approval,
        ...state.approvalQueue.filter((item) => item.approval_id !== approval.approval_id),
      ]
      return {
        pendingApproval: approval,
        approvalQueue: nextQueue,
      }
    }),

    resolveApproval: (approvalId) => set((state) => {
      const nextQueue = state.approvalQueue.filter((item) => item.approval_id !== approvalId)
      const nextPending =
        state.pendingApproval?.approval_id === approvalId
          ? nextQueue[0] ?? null
          : state.pendingApproval
      return {
        approvalQueue: nextQueue,
        pendingApproval: nextPending,
      }
    }),

    // Tasks
    setTasks: (tasks) => set({ tasks }),

    addTask: (task) => set((state) => ({
      tasks: [task, ...state.tasks]
    })),

    updateTask: (id, updates) => set((state) => ({
      tasks: state.tasks.map(t => t.id === id ? { ...t, ...updates, updatedAt: Date.now() } : t),
      selectedTask: state.selectedTask?.id === id ? { ...state.selectedTask, ...updates } : state.selectedTask
    })),

    removeTask: (id) => set((state) => ({
      tasks: state.tasks.filter(t => t.id !== id),
      selectedTask: state.selectedTask?.id === id ? null : state.selectedTask
    })),

    setSelectedTask: (task) => set({ selectedTask: task }),

    // Security & Governance
    setAutonomyMode: (mode) => set({ autonomyMode: mode }),

    setUiTheme: (patch) => set((state) => {
      const next: UiThemeState = {
        ...state.uiTheme,
        ...patch,
      }
      if (typeof document !== 'undefined') {
        const root = document.documentElement.style
        if (/^#[0-9a-fA-F]{6}$/.test(next.primary_color)) {
          root.setProperty('--vega-accent', next.primary_color)
          root.setProperty('--color-accent', next.primary_color)
        }
        if (/^#[0-9a-fA-F]{6}$/.test(next.accent_color)) {
          root.setProperty('--vega-accent-dim', next.accent_color)
          root.setProperty('--color-accent-dim', next.accent_color)
        }
        if (/^#[0-9a-fA-F]{6}$/.test(next.bg_color)) {
          root.setProperty('--vega-bg', next.bg_color)
          root.setProperty('--color-bg-primary', next.bg_color)
        }
      }
      return { uiTheme: next }
    }),

    addSecurityAlert: (alert) => set((state) => ({
      securityAlerts: [alert, ...state.securityAlerts.filter((a) => a.id !== alert.id)].slice(0, 100),
    })),

    // Notifications
    setNotifications: (notifications) => set({
      notifications,
      unreadCount: countUnread(notifications),
    }),

    addNotification: (notification) => set((state) => {
      const id = notification.id || crypto.randomUUID()
      const item: Notification = {
        ...notification,
        id,
        timestamp: notification.timestamp ?? Date.now(),
        read: notification.read ?? false,
      }
      const next = [item, ...state.notifications.filter(n => n.id !== id)].slice(0, 100)
      return {
        notifications: next,
        unreadCount: countUnread(next),
      }
    }),

    markNotificationRead: (id) => set((state) => {
      const next = state.notifications.map(n => n.id === id ? { ...n, read: true } : n)
      return { notifications: next, unreadCount: countUnread(next) }
    }),

    markAsRead: (id) => set((state) => {
      const next = state.notifications.map(n => n.id === id ? { ...n, read: true } : n)
      return { notifications: next, unreadCount: countUnread(next) }
    }),

    markAllAsRead: () => set((state) => ({
      notifications: state.notifications.map(n => ({ ...n, read: true })),
      unreadCount: 0,
    })),

    acknowledgeNotification: (id) => set((state) => {
      const next = state.notifications.map(n => n.id === id ? { ...n, acknowledged: true, read: true } : n)
      return { notifications: next, unreadCount: countUnread(next) }
    }),

    dismissNotification: (id) => set((state) => {
      const next = state.notifications.filter(n => n.id !== id)
      return { notifications: next, unreadCount: countUnread(next) }
    }),

    clearNotifications: () => set({ notifications: [], unreadCount: 0 }),

    clearAll: () => set({ notifications: [], unreadCount: 0 }),

    // Voice
    setListening: (listening) => set({ isListening: listening }),
    setSpeaking: (speaking) => set({ isSpeaking: speaking }),
    setProcessing: (processing) => set({ isProcessing: processing }),
    setVoiceVolume: (volume) => set({ voiceVolume: Math.max(0, Math.min(1, volume)) }),

    // Command Palette
    openCommandPalette: () => set({ isCommandPaletteOpen: true }),
    closeCommandPalette: () => set({ isCommandPaletteOpen: false }),

    // Panels
    togglePanel: (panel) => set((state) => ({
      panelOpen: { ...state.panelOpen, [panel]: !state.panelOpen[panel] }
    })),

    setPanelOpen: (panel, open) => set((state) => ({
      panelOpen: { ...state.panelOpen, [panel]: open }
    })),

    closeAllPanels: () => set((state) => {
      const closed = { ...state.panelOpen }
      Object.keys(closed).forEach(k => closed[k] = false)
      return { panelOpen: closed }
    }),

    // Settings
    setTheme: (theme) => set({ theme }),
    setAnimationsEnabled: (enabled) => set({ animationsEnabled: enabled }),
    setReducedMotion: (enabled) => set({ reducedMotion: enabled }),

    // Reset
    reset: () => set(initialState),
  }))
)

export const useConnected = () => useVegaStore(s => s.isConnected)
export const useAgents = () => useVegaStore(s => s.agents)
export const useDetections = () => useVegaStore(s => s.detections)
export const useSystemMetrics = () => useVegaStore(s => s.systemMetrics)
export const useMessages = () => useVegaStore(s => s.messages)
export const useTasks = () => useVegaStore(s => s.tasks)
export const useNotifications = () => useVegaStore(s => s.notifications)
export const useUnreadCount = () => useVegaStore(s => s.unreadCount)
export const useVoiceState = () => useVegaStore(useShallow(s => ({
  isListening: s.isListening,
  isSpeaking: s.isSpeaking,
  volume: s.voiceVolume
})))
export const usePanelState = () => useVegaStore(s => s.panelOpen)
export const useHUDState = () => useVegaStore(useShallow(s => ({
  visible: s.hudVisible,
  mode: s.hudMode
})))