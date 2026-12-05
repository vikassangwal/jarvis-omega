/**
 * Shared frontend API, telemetry, and formatting utilities.
 */

export function getApiBase(): string {
  if (
    typeof window !== 'undefined' &&
    Boolean((window as unknown as { __TAURI__?: unknown; __TAURI_INTERNALS__?: unknown }).__TAURI__ ||
      (window as unknown as { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__)
  ) {
    return 'http://127.0.0.1:8080'
  }
  return ''
}

export function getAuthHeaders(): Record<string, string> {
  const headers: Record<string, string> = {}
  try {
    const token =
      localStorage.getItem('jarvis-auth-token') ||
      localStorage.getItem('vega-auth-token') ||
      localStorage.getItem('access_token')
    if (token && token.trim()) {
      headers.Authorization = `Bearer ${token.trim()}`
    }
  } catch {
    // Ignore unavailable localStorage in non-browser test environments
  }
  return headers
}

export function getWebSocketProtocols(): string[] {
  try {
    const token =
      localStorage.getItem('jarvis-auth-token') ||
      localStorage.getItem('vega-auth-token') ||
      localStorage.getItem('access_token')
    if (token && token.trim()) {
      return [`bearer.${token.trim()}`]
    }
  } catch {
    // Ignore unavailable localStorage in non-browser test environments
  }
  return []
}

export async function apiFetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${getApiBase()}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
      ...(init?.headers ?? {}),
    },
  })

  const rawText = await response.text()
  let parsed: unknown = null
  if (rawText) {
    try {
      parsed = JSON.parse(rawText)
    } catch {
      parsed = rawText
    }
  }

  if (!response.ok) {
    const obj = parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : null
    const detail =
      (obj && (obj.detail || obj.error || obj.message)) ||
      (typeof parsed === 'string' && parsed) ||
      `HTTP ${response.status}`
    throw new Error(String(detail))
  }

  return parsed as T
}

export function getCurrentUserId(): string {
  try {
    const stored = localStorage.getItem('jarvis-user-id') || localStorage.getItem('vega-user-id')
    if (stored && stored.trim()) return stored.trim()
  } catch {
    // Ignore unavailable localStorage
  }
  return 'jarvis_user'
}

export type RamPressureLevel = 'normal' | 'elevated' | 'high'

export interface RamPressureInfo {
  percent: number
  level: RamPressureLevel
  statusLabel: 'NORMAL' | 'ELEVATED' | 'HIGH RAM PRESSURE'
  label: string
  summary: string
  badgeClass: string
}

/**
 * Derive RAM pressure tier, display labels, and guidance from memory usage percent.
 */
export function getRamPressureInfo(memoryPercent: number | null | undefined): RamPressureInfo {
  const pct = typeof memoryPercent === 'number' && Number.isFinite(memoryPercent) ? memoryPercent : 0
  if (pct >= 85) {
    return {
      percent: pct,
      level: 'high',
      statusLabel: 'HIGH RAM PRESSURE',
      label: `HIGH RAM PRESSURE · ${pct.toFixed(0)}%`,
      summary: 'Critical RAM pressure (>=85%). Unload unused models or close heavy processes.',
      badgeClass: 'bg-vega-red/20 border-vega-red/50 text-vega-red',
    }
  }
  if (pct >= 70) {
    return {
      percent: pct,
      level: 'elevated',
      statusLabel: 'ELEVATED',
      label: `ELEVATED · ${pct.toFixed(0)}%`,
      summary: 'Elevated RAM usage (70-85%). Local inference headroom is tightening.',
      badgeClass: 'bg-vega-amber/20 border-vega-amber/50 text-vega-amber',
    }
  }
  return {
    percent: pct,
    level: 'normal',
    statusLabel: 'NORMAL',
    label: `NORMAL · ${pct.toFixed(0)}%`,
    summary: 'Memory headroom is healthy (<70%).',
    badgeClass: 'bg-vega-green/15 border-vega-green/40 text-vega-green',
  }
}

/**
 * Safely read a string value from localStorage in browser or test runtimes.
 */
export function getStoredValue(key: string, fallback = ''): string {
  try {
    if (
      typeof window !== 'undefined' &&
      window.localStorage &&
      typeof window.localStorage.getItem === 'function'
    ) {
      const value = window.localStorage.getItem(key)
      return value !== null ? value : fallback
    }
  } catch {
    // Ignore unavailable localStorage
  }
  return fallback
}

/**
 * Safely persist a string value to localStorage in browser or test runtimes.
 */
export function setStoredValue(key: string, value: string): void {
  try {
    if (
      typeof window !== 'undefined' &&
      window.localStorage &&
      typeof window.localStorage.setItem === 'function'
    ) {
      window.localStorage.setItem(key, value)
    }
  } catch {
    // Ignore unavailable localStorage
  }
}

export function triggerFileDownload(content: string, filename: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
