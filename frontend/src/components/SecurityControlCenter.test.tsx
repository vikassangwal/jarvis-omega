import { renderToStaticMarkup } from 'react-dom/server'
import { describe, it, expect, beforeEach } from 'vitest'
import { SmartApprovalModal } from './Controls/SmartApprovalModal'
import { SecurityControlCenter } from './Panels/SecurityControlCenter'
import { useVegaStore } from '@stores/vegaStore'

describe('Security & Privacy Control Center + SmartApprovalModal', () => {
  beforeEach(() => {
    useVegaStore.getState().reset()
  })

  it('tracks security alerts, autonomy modes, and rich approval metadata in store', () => {
    const store = useVegaStore.getState()
    expect(store.autonomyMode).toBe('balanced')

    store.setActiveWorkspaceTab('security')
    store.setAutonomyMode('maximum_protection')
    store.addSecurityAlert({
      id: 'sec-1',
      timestamp: Date.now(),
      event_type: 'ssrf_blocked',
      severity: 'high',
      message: 'Blocked request to 169.254.169.254',
      recommendation: 'Verify webhook URL',
    })

    const state = useVegaStore.getState()
    expect(state.activeWorkspaceTab).toBe('security')
    expect(state.autonomyMode).toBe('maximum_protection')
    expect(state.securityAlerts).toHaveLength(1)
    expect(state.securityAlerts[0].event_type).toBe('ssrf_blocked')
  })

  it('renders SmartApprovalModal with full structured risk context and all 5 controls', () => {
    const sampleApproval = {
      approval_id: 'appr_ui_1',
      task: 'email_send',
      action: 'email_send',
      category: 'email',
      risk_level: 2,
      target_scope: 'external@example.com',
      what: 'Send email to external recipient',
      why: 'User requested summary email delivery',
      data_accessed: 'Email subject and body text',
      risks: ['Transmits content outside local device'],
      recurring_eligible: true,
      expires_at: Math.floor(Date.now() / 1000) + 120,
      message: 'Confirm sending email',
    }
    useVegaStore.getState().setPendingApproval(sampleApproval)

    const html = renderToStaticMarkup(<SmartApprovalModal approvalOverride={sampleApproval} />)
    expect(html).toContain('Send email to external recipient')
    expect(html).toContain('external@example.com')
    expect(html).toContain('LEVEL 2 · SENSITIVE')
    expect(html).toContain('Email subject and body text')
    expect(html).toContain('Transmits content outside local device')
    expect(html).toContain('Approve Once')
    expect(html).toContain('Approve for Session')
    expect(html).toContain('Always Allow for This Scope')
    expect(html).toContain('Deny')
    expect(html).toContain('Review Details')
  })

  it('renders SecurityControlCenter panel with 3 autonomy modes and tabs', () => {
    const html = renderToStaticMarkup(<SecurityControlCenter />)
    expect(html).toContain('JARVIS SECURITY &amp; PRIVACY CONTROL CENTER')
    expect(html).toContain('Maximum Protection')
    expect(html).toContain('Intelligent Balanced Autonomy')
    expect(html).toContain('Advanced Autonomous Mode')
    expect(html).toContain('Permissions &amp; Autonomy Modes')
    expect(html).toContain('Privacy Dashboard')
    expect(html).toContain('Security Monitoring')
  })
})
