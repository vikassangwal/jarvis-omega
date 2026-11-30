/**
 * JARVIS OMEGA - Vega Store
 * ==========================
 * Global UI state store using Zustand.
 */

import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface VegaState {
  // HUD Visibility
  hudVisible: boolean;
  setHUDVisible: (visible: boolean) => void;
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
  addNotification: (notification: Omit<Notification, 'id' | 'timestamp'>) => void;
  removeNotification: (id: string) => void;
  clearNotifications: () => void;

  // Chat
  chatHistory: ChatMessage[];
  addChatMessage: (message: ChatMessage) => void;
  clearChatHistory: () => void;

  // System status
  systemStatus: SystemStatus;
  updateSystemStatus: (status: Partial<SystemStatus>) => void;
}

export interface Notification {
  id: string;
  type: 'info' | 'success' | 'warning' | 'error';
  title: string;
  message: string;
  timestamp: number;
  duration?: number;
  action?: {
    label: string;
    onClick: () => void;
  };
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  timestamp: number;
  metadata?: Record<string, any>;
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

export const useVegaStore = create<VegaState>()(
  persist(
    (set, get) => ({
      // HUD
      hudVisible: true,
      setHUDVisible: (visible) => set({ hudVisible: visible }),
      toggleHUD: () => set(state => ({ hudVisible: !state.hudVisible })),

      // Panels
      panelOpen: null,
      setPanelOpen: (panel) => set({ panelOpen: panel }),
      togglePanel: (panel) => set(state => ({
        panelOpen: state.panelOpen === panel ? null : panel,
      })),

      // Sidebars
      leftSidebarOpen: true,
      rightSidebarOpen: true,
      toggleLeftSidebar: () => set(state => ({ leftSidebarOpen: !state.leftSidebarOpen })),
      toggleRightSidebar: () => set(state => ({ rightSidebarOpen: !state.rightSidebarOpen })),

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
        };
        set(state => ({
          notifications: [...state.notifications, newNotification].slice(-50),
        }));

        // Auto-remove after duration
        if (notification.duration !== 0) {
          setTimeout(() => {
            get().removeNotification(id);
          }, notification.duration ?? 5000);
        }
      },
      removeNotification: (id) => set(state => ({
        notifications: state.notifications.filter(n => n.id !== id),
      })),
      clearNotifications: () => set({ notifications: [] }),

      // Chat
      chatHistory: [],
      addChatMessage: (message) => set(state => ({
        chatHistory: [...state.chatHistory, { ...message, id: message.id || `msg_${Date.now()}` }].slice(-200),
      })),
      clearChatHistory: () => set({ chatHistory: [] }),

      // System status
      systemStatus: {
        cpu: 0,
        memory: 0,
        disk: 0,
        network: 'connected',
        uptime: 0,
        agents: {},
      },
      updateSystemStatus: (status) => set(state => ({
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