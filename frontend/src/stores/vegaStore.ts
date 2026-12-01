import { create } from 'zustand'
import { subscribeWithSelector } from 'zustand/middleware'
import { useShallow } from 'zustand/react/shallow'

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

interface VEGAState {
  // Connection
  isConnected: boolean
  connectionQuality: 'excellent' | 'good' | 'poor' | 'disconnected'

  // HUD State
  hudVisible: boolean
  hudMode: 'full' | 'compact' | 'minimal'

  // Agents
  agents: Record<string, AgentStatus>
  activeAgent: string | null

  // Vision
  detections: VisionDetection[]
  selectedDetection: VisionDetection | null

  // System
  systemMetrics: SystemMetrics | null

  // Chat
  messages: ChatMessage[]
  isStreaming: boolean
  pendingApproval: PendingApproval | null

  // Tasks
  tasks: Task[]
  selectedTask: Task | null

  // Notifications
  notifications: Notification[]
  unreadCount: number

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
  setHUDVisible: (visible: boolean) => void
  setHUDMode: (mode: VEGAState['hudMode']) => void

  // Agent actions
  updateAgentStatus: (name: string, status: Partial<AgentStatus>) => void
  setActiveAgent: (name: string | null) => void

  // Vision actions
  addDetection: (detection: VisionDetection) => void
  clearDetections: () => void
  setSelectedDetection: (detection: VisionDetection | null) => void

  // System actions
  updateSystemMetrics: (metrics: SystemMetrics) => void

  // Chat actions
  addMessage: (message: ChatMessage) => void
  updateMessage: (id: string, content: string, streaming?: boolean) => void
  appendToMessage: (id: string, chunk: string) => void
  setStreaming: (streaming: boolean) => void
  clearMessages: () => void
  setPendingApproval: (approval: PendingApproval | null) => void

  // Task actions
  setTasks: (tasks: Task[]) => void
  addTask: (task: Task) => void
  updateTask: (id: string, updates: Partial<Task>) => void
  removeTask: (id: string) => void
  setSelectedTask: (task: Task | null) => void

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

const initialState: Omit<
  VEGAState,
  | 'setConnected'
  | 'setConnectionQuality'
  | 'setHUDVisible'
  | 'setHUDMode'
  | 'updateAgentStatus'
  | 'setActiveAgent'
  | 'addDetection'
  | 'clearDetections'
  | 'setSelectedDetection'
  | 'updateSystemMetrics'
  | 'addMessage'
  | 'updateMessage'
  | 'appendToMessage'
  | 'setStreaming'
  | 'clearMessages'
  | 'setPendingApproval'
  | 'setTasks'
  | 'addTask'
  | 'updateTask'
  | 'removeTask'
  | 'setSelectedTask'
  | 'setNotifications'
  | 'addNotification'
  | 'markNotificationRead'
  | 'markAsRead'
  | 'markAllAsRead'
  | 'acknowledgeNotification'
  | 'dismissNotification'
  | 'clearNotifications'
  | 'clearAll'
  | 'setListening'
  | 'setSpeaking'
  | 'setProcessing'
  | 'setVoiceVolume'
  | 'openCommandPalette'
  | 'closeCommandPalette'
  | 'togglePanel'
  | 'setPanelOpen'
  | 'closeAllPanels'
  | 'setTheme'
  | 'setAnimationsEnabled'
  | 'setReducedMotion'
  | 'reset'
> = {
  isConnected: false,
  connectionQuality: 'disconnected',
  hudVisible: true,
  hudMode: 'full',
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
  systemMetrics: null,
  messages: [],
  isStreaming: false,
  pendingApproval: null,
  tasks: [],
  selectedTask: null,
  notifications: [],
  unreadCount: 0,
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

    // Connection
    setConnected: (connected) => set({
      isConnected: connected,
      connectionQuality: connected ? 'excellent' : 'disconnected'
    }),

    setConnectionQuality: (quality) => set({ connectionQuality: quality }),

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

    setPendingApproval: (approval) => set({ pendingApproval: approval }),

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