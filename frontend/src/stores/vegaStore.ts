/**
 * JARVIS OMEGA - Vega Store
 * ==========================
 * Global UI state store using Zustand.
 */

import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export interface Notification {
  id: string;
  type: 'info' | 'success' | 'warning' | 'error' | 'security';
  title: string;
  message: string;
  timestamp: number;
  read?: boolean;
  acknowledged?: boolean;
  source?: string;
  duration?: number;
  actions?: Array<{ label: string; action: () => void; variant: 'primary' | 'secondary' | 'danger' }>;
  metadata?: Record<string, any>;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  timestamp: number;
  streaming?: boolean;
  metadata?: Record<string, any>;
}

export interface TaskItem {
  id: string;
  title: string;
  description?: string;
  status: 'pending' | 'in_progress' | 'completed' | 'blocked';
  priority: 'low' | 'medium' | 'high' | 'urgent';
  goalId?: string;
  projectId?: string;
  dueDate?: number;
  createdAt: number;
  updatedAt: number;
  tags: string[];
  estimatedDuration: number;
  actualDuration: number;
}

export interface DetectionItem {
  id: string;
  type: 'object' | 'face' | 'gesture' | 'hand' | 'pose' | 'text' | 'screen_ui';
  label: string;
  confidence: number;
  bbox: { x: number; y: number; width: number; height: number };
  metadata?: Record<string, any>;
  source: 'webcam' | 'screen';
  timestamp: number;
}

export interface SystemMetricsState {
  cpu_percent: number;
  cpu_per_core: number[];
  cpu_freq_mhz: number;
  load_avg: [number, number, number];
  memory_total: number;
  memory_available: number;
  memory_used: number;
  memory_percent: number;
  swap_percent: number;
  disk_total: number;
  disk_used: number;
  disk_free: number;
  disk_percent: number;
  disk_io_read_mb: number;
  disk_io_write_mb: number;
  net_bytes_sent: number;
  net_bytes_recv: number;
  net_packets_sent: number;
  net_packets_recv: number;
  net_errors: number;
  net_drop: number;
  interfaces: Record<string, { addresses?: Array<{ family: string; address: string }>; is_up: boolean; speed: number; bytes_recv?: number; bytes_sent?: number }>;
  battery_percent: number | null;
  battery_plugged: boolean | null;
  battery_time_left: number | null;
  process_count: number;
  top_processes: Array<{ pid: number; name: string; username?: string; cpu_percent: number; memory_percent: number; status: string; started?: number; cmdline?: string[] }>;
  gpu_percent: number | null;
  gpu_memory_percent: number | null;
  gpu_temp_c: number | null;
  custom_metrics: Record<string, number>;
}

export interface SystemStatus {
  cpu: number;
  memory: number;
  disk: number;
  network: 'connected' | 'disconnected' | 'limited';
  battery?: number;
  uptime: number;
  agents: Record<string, 'idle' | 'running' | 'error'>;
}

const defaultSystemMetrics: SystemMetricsState = {
  cpu_percent: 0,
  cpu_per_core: [],
  cpu_freq_mhz: 0,
  load_avg: [0, 0, 0],
  memory_total: 0,
  memory_available: 0,
  memory_used: 0,
  memory_percent: 0,
  swap_percent: 0,
  disk_total: 0,
  disk_used: 0,
  disk_free: 0,
  disk_percent: 0,
  disk_io_read_mb: 0,
  disk_io_write_mb: 0,
  net_bytes_sent: 0,
  net_bytes_recv: 0,
  net_packets_sent: 0,
  net_packets_recv: 0,
  net_errors: 0,
  net_drop: 0,
  interfaces: {},
  battery_percent: null,
  battery_plugged: null,
  battery_time_left: null,
  process_count: 0,
  top_processes: [],
  gpu_percent: null,
  gpu_memory_percent: null,
  gpu_temp_c: null,
  custom_metrics: {}
};

interface VegaState {
  // HUD
  hudVisible: boolean;
  hudMode: 'full' | 'minimal' | 'off';
  setHUDVisible: (visible: boolean) => void;
  setHUDMode: (mode: 'full' | 'minimal' | 'off') => void;
  toggleHUD: () => void;

  // Panel Management
  panelOpen: string | null;
  setPanelOpen: (panel: string | null) => void;
  togglePanel: (panel: string) => void;

  // Sidebar
  leftSidebarOpen: boolean;
  rightSidebarOpen: boolean;
  toggleLeftSidebar: () => void;
  toggleRightSidebar: () => void;

  // Theme
  theme: 'dark' | 'light' | 'system';
  setTheme: (theme: 'dark' | 'light' | 'system') => void;

  // Notifications
  notifications: Notification[];
  addNotification: (notification: Omit<Notification, 'id' | 'timestamp'> | any) => void;
  removeNotification: (id: string) => void;
  markAsRead: (id: string) => void;
  markAllAsRead: () => void;
  dismissNotification: (id: string) => void;
  clearNotifications: () => void;
  clearAll: () => void;

  // Chat
  messages: ChatMessage[];
  chatHistory: ChatMessage[];
  isStreaming: boolean;
  setIsStreaming: (streaming: boolean) => void;
  addMessage: (message: ChatMessage | any) => void;
  addChatMessage: (message: ChatMessage) => void;
  clearMessages: () => void;
  clearChatHistory: () => void;

  // Tasks
  tasks: TaskItem[];
  addTask: (task: Partial<TaskItem> | any) => void;
  updateTask: (task: Partial<TaskItem> | any) => void;
  completeTask: (id: string) => void;
  deleteTask: (id: string) => void;

  // Vision
  detections: DetectionItem[];
  visionStats: {
    totalDetections: number;
    objectsDetected: number;
    facesRecognized: number;
    gesturesDetected: number;
    fps: number;
    latency: number;
  };
  setDetections: (detections: DetectionItem[]) => void;
  clearDetections: () => void;

  // System
  systemMetrics: SystemMetricsState;
  setSystemMetrics: (metrics: Partial<SystemMetricsState>) => void;
  systemStatus: SystemStatus;
  updateSystemStatus: (status: Partial<SystemStatus>) => void;
}

export const useVegaStore = create<VegaState>()(
  persist(
    (set, get) => ({
      // HUD
      hudVisible: true,
      hudMode: 'full',
      setHUDVisible: (visible) => set({ hudVisible: visible }),
      setHUDMode: (mode) => set({ hudMode: mode }),
      toggleHUD: () => set((state) => ({ hudVisible: !state.hudVisible })),

      // Panels
      panelOpen: null,
      setPanelOpen: (panel) => set({ panelOpen: panel }),
      togglePanel: (panel) =>
        set((state) => ({
          panelOpen: state.panelOpen === panel ? null : panel,
        })),

      // Sidebars
      leftSidebarOpen: true,
      rightSidebarOpen: true,
      toggleLeftSidebar: () => set((state) => ({ leftSidebarOpen: !state.leftSidebarOpen })),
      toggleRightSidebar: () => set((state) => ({ rightSidebarOpen: !state.rightSidebarOpen })),

      // Theme
      theme: 'dark',
      setTheme: (theme) => set({ theme }),

      // Notifications
      notifications: [],
      addNotification: (notification) => {
        const id = `notif_${Date.now()}_${Math.random().toString(36).slice(2)}`;
        const newNotification: Notification = {
          ...notification,
          id,
          timestamp: Date.now(),
          read: false,
          acknowledged: false,
          source: notification.source || 'system',
        };
        set((state) => ({
          notifications: [...state.notifications, newNotification].slice(-50),
        }));
      },
      removeNotification: (id) =>
        set((state) => ({
          notifications: state.notifications.filter((n) => n.id !== id),
        })),
      markAsRead: (id) =>
        set((state) => ({
          notifications: state.notifications.map((n) => (n.id === id ? { ...n, read: true } : n)),
        })),
      markAllAsRead: () =>
        set((state) => ({
          notifications: state.notifications.map((n) => ({ ...n, read: true })),
        })),
      dismissNotification: (id) =>
        set((state) => ({
          notifications: state.notifications.filter((n) => n.id !== id),
        })),
      clearNotifications: () => set({ notifications: [] }),
      clearAll: () => set({ notifications: [] }),

      // Chat
      messages: [],
      chatHistory: [],
      isStreaming: false,
      setIsStreaming: (streaming) => set({ isStreaming: streaming }),
      addMessage: (message) => {
        const msg = {
          ...message,
          id: message.id || `msg_${Date.now()}`,
          timestamp: message.timestamp || Date.now(),
        };
        set((state) => ({
          messages: [...state.messages, msg].slice(-200),
          chatHistory: [...state.chatHistory, msg].slice(-200),
        }));
      },
      addChatMessage: (message) => {
        get().addMessage(message);
      },
      clearMessages: () => set({ messages: [], chatHistory: [] }),
      clearChatHistory: () => set({ messages: [], chatHistory: [] }),

      // Tasks
      tasks: [],
      addTask: (task) => {
        const newTask: TaskItem = {
          id: task.id || `task_${Date.now()}`,
          title: task.title || 'Untitled Task',
          description: task.description || '',
          status: task.status || 'pending',
          priority: task.priority || 'medium',
          tags: task.tags || [],
          createdAt: Date.now(),
          updatedAt: Date.now(),
          estimatedDuration: task.estimatedDuration || 0,
          actualDuration: task.actualDuration || 0,
          ...task,
        };
        set((state) => ({ tasks: [...state.tasks, newTask] }));
      },
      updateTask: (task) =>
        set((state) => ({
          tasks: state.tasks.map((t) => (t.id === task.id ? { ...t, ...task, updatedAt: Date.now() } : t)),
        })),
      completeTask: (id) =>
        set((state) => ({
          tasks: state.tasks.map((t) => (t.id === id ? { ...t, status: 'completed', updatedAt: Date.now() } : t)),
        })),
      deleteTask: (id) =>
        set((state) => ({
          tasks: state.tasks.filter((t) => t.id !== id),
        })),

      // Vision
      detections: [],
      visionStats: {
        totalDetections: 0,
        objectsDetected: 0,
        facesRecognized: 0,
        gesturesDetected: 0,
        fps: 0,
        latency: 0,
      },
      setDetections: (detections) => set({ detections }),
      clearDetections: () => set({ detections: [] }),

      // System
      systemMetrics: defaultSystemMetrics,
      setSystemMetrics: (metrics) =>
        set((state) => ({
          systemMetrics: { ...state.systemMetrics, ...metrics },
        })),
      systemStatus: {
        cpu: 0,
        memory: 0,
        disk: 0,
        network: 'connected',
        uptime: 0,
        agents: {},
      },
      updateSystemStatus: (status) =>
        set((state) => ({
          systemStatus: { ...state.systemStatus, ...status },
        })),
    }),
    {
      name: 'vega-store',
      partialize: (state) => ({
        theme: state.theme,
        leftSidebarOpen: state.leftSidebarOpen,
        rightSidebarOpen: state.rightSidebarOpen,
      }),
    }
  )
);

export default useVegaStore;