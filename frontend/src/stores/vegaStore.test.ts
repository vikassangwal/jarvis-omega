import { describe, it, expect, beforeEach } from 'vitest'
import { useVegaStore } from './vegaStore'
import { useSettingsStore } from './settingsStore'
import { getRamPressureInfo } from '../utils/api'

describe('useVegaStore', () => {
  beforeEach(() => {
    useVegaStore.getState().reset()
  })

  it('tracks chat messages and streaming state', () => {
    const store = useVegaStore.getState()
    expect(store.messages).toHaveLength(0)

    store.addMessage({
      id: 'msg-1',
      role: 'user',
      content: 'Hello JARVIS',
      timestamp: Date.now(),
    })
    store.setStreaming(true)

    const updated = useVegaStore.getState()
    expect(updated.messages).toHaveLength(1)
    expect(updated.messages[0].content).toBe('Hello JARVIS')
    expect(updated.isStreaming).toBe(true)

    updated.clearMessages()
    expect(useVegaStore.getState().messages).toHaveLength(0)
  })

  it('tracks notifications read and dismiss actions', () => {
    const store = useVegaStore.getState()
    store.addNotification({
      type: 'warning',
      title: 'High CPU',
      message: 'CPU above 90%',
    })

    let state = useVegaStore.getState()
    expect(state.notifications).toHaveLength(1)
    expect(state.unreadCount).toBe(1)

    const id = state.notifications[0].id
    state.markAsRead(id)
    expect(useVegaStore.getState().unreadCount).toBe(0)

    useVegaStore.getState().dismissNotification(id)
    expect(useVegaStore.getState().notifications).toHaveLength(0)
  })

  it('updates agent statuses and command palette visibility', () => {
    const store = useVegaStore.getState()
    store.updateAgentStatus('executor', { status: 'running' })
    store.openCommandPalette()

    const state = useVegaStore.getState()
    expect(state.agents.executor.status).toBe('running')
    expect(state.isCommandPaletteOpen).toBe(true)

    state.closeCommandPalette()
    expect(useVegaStore.getState().isCommandPaletteOpen).toBe(false)
  })

  it('exposes compatible flat settings and updateSettings on useSettingsStore', () => {
    const store = useSettingsStore.getState()
    expect(store.settings).toBeDefined()
    expect(store.settings.language).toBe('en')
    store.updateSettings({ language: 'hi', voiceSpeed: 1.25 })
    const updated = useSettingsStore.getState()
    expect(updated.settings.language).toBe('hi')
    expect(updated.ui.language).toBe('hi')
    expect(updated.settings.voiceSpeed).toBe(1.25)
    expect(updated.voice.ttsSpeed).toBe(1.25)
  })

  it('tracks workspace tabs, backend status, audio input, and approval queue', () => {
    const store = useVegaStore.getState()
    store.setActiveWorkspaceTab('agents')
    store.setBackendStatus('degraded')
    store.setSelectedAudioInputId('mic-usb-1')
    store.setPendingApproval({
      approval_id: 'appr-1',
      task: 'delete_data',
      message: 'Confirm deletion',
      timeout: 60,
    })

    const state = useVegaStore.getState()
    expect(state.activeWorkspaceTab).toBe('agents')
    expect(state.backendStatus).toBe('degraded')
    expect(state.selectedAudioInputId).toBe('mic-usb-1')
    expect(state.approvalQueue).toHaveLength(1)
    expect(state.pendingApproval?.approval_id).toBe('appr-1')

    state.resolveApproval('appr-1')
    expect(useVegaStore.getState().approvalQueue).toHaveLength(0)
    expect(useVegaStore.getState().pendingApproval).toBeNull()
  })

  it('classifies RAM pressure thresholds accurately', () => {
    expect(getRamPressureInfo(45).statusLabel).toBe('NORMAL')
    expect(getRamPressureInfo(69.9).level).toBe('normal')
    expect(getRamPressureInfo(70).statusLabel).toBe('ELEVATED')
    expect(getRamPressureInfo(84.9).level).toBe('elevated')
    expect(getRamPressureInfo(85).statusLabel).toBe('HIGH RAM PRESSURE')
    expect(getRamPressureInfo(92).level).toBe('high')
  })
})
