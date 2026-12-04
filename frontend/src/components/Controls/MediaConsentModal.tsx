import { ShieldAlert, Mic, Camera, Monitor, Lock, Cloud, CheckCircle2, X, ShieldOff } from 'lucide-react'
import { useVegaStore, type MediaConsentKind } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

interface ConsentCopy {
  title: string
  deviceLabel: string
  dataScope: string
  icon: typeof Mic
}

const CONSENT_DETAILS: Record<MediaConsentKind, ConsentCopy> = {
  microphone: {
    title: 'Microphone & Voice Listening Consent',
    deviceLabel: 'System Microphone (Audio Input + Speech Recognition)',
    dataScope:
      'Captures live microphone audio for voice commands and wake-word detection while active.',
    icon: Mic,
  },
  webcam: {
    title: 'Camera (Webcam) Access Consent',
    deviceLabel: 'Local Webcam Video Stream',
    dataScope:
      'Captures live camera frames in-browser and sends snapshots to the Vision analyzer when enabled.',
    icon: Camera,
  },
  screen: {
    title: 'Screen Capture Consent',
    deviceLabel: 'Display / Window Video Stream',
    dataScope:
      'Captures frames from the selected screen or window for UI and OCR analysis while sharing is active.',
    icon: Monitor,
  },
}

export function MediaConsentModal() {
  const {
    pendingConsentKind,
    mediaConsent,
    activeModelTier,
    grantMediaConsent,
    cancelMediaConsent,
    revokeMediaConsent,
  } = useVegaStore((state) => ({
    pendingConsentKind: state.pendingConsentKind,
    mediaConsent: state.mediaConsent,
    activeModelTier: state.activeModelTier,
    grantMediaConsent: state.grantMediaConsent,
    cancelMediaConsent: state.cancelMediaConsent,
    revokeMediaConsent: state.revokeMediaConsent,
  }))

  const { privacy, settings } = useSettingsStore((state) => ({
    privacy: state.privacy,
    settings: state.settings,
  }))

  if (!pendingConsentKind) return null

  const details = CONSENT_DETAILS[pendingConsentKind]
  const Icon = details.icon
  const isCloudTier = activeModelTier.toLowerCase().includes('cloud')
  const staysLocal =
    pendingConsentKind === 'microphone'
      ? Boolean(privacy.localOnly) && settings.voiceProvider !== 'elevenlabs'
      : Boolean(privacy.localOnly) && !isCloudTier

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="media-consent-title"
    >
      <div className="w-full max-w-lg rounded-2xl glass-panel-strong border border-vega-accent/40 shadow-2xl overflow-hidden animate-scale-in">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-vega-border/70">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-vega-amber/15 border border-vega-amber/30 text-vega-amber">
              <ShieldAlert className="w-5 h-5" />
            </div>
            <div>
              <h2 id="media-consent-title" className="font-orbitron text-sm font-semibold text-white">
                {details.title}
              </h2>
              <p className="text-xs text-vega-accent/60">Explicit session permission required</p>
            </div>
          </div>
          <button
            type="button"
            onClick={cancelMediaConsent}
            className="p-1.5 rounded-lg text-vega-accent/60 hover:text-white hover:bg-white/5 transition-colors"
            aria-label="Close consent dialog"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="p-5 space-y-4 text-sm">
          <div className="flex items-start gap-3 p-3.5 rounded-xl bg-vega-bg/70 border border-vega-border">
            <Icon className="w-5 h-5 text-vega-accent shrink-0 mt-0.5" />
            <div className="space-y-1">
              <p className="text-xs uppercase tracking-wider text-vega-accent/60 font-mono">
                Device Requested
              </p>
              <p className="text-white font-medium">{details.deviceLabel}</p>
              <p className="text-xs text-vega-accent/70 leading-relaxed">{details.dataScope}</p>
            </div>
          </div>

          {/* Local vs Cloud Processing Disclosure */}
          <div
            className={`flex items-start gap-3 p-3.5 rounded-xl border ${
              staysLocal
                ? 'bg-vega-green/10 border-vega-green/35 text-vega-green'
                : 'bg-vega-amber/10 border-vega-amber/35 text-vega-amber'
            }`}
          >
            {staysLocal ? (
              <Lock className="w-4 h-4 shrink-0 mt-0.5" />
            ) : (
              <Cloud className="w-4 h-4 shrink-0 mt-0.5" />
            )}
            <div className="space-y-1 text-xs leading-relaxed">
              <p className="font-semibold uppercase tracking-wider">
                {staysLocal ? 'Local Processing Mode' : 'Hybrid / Cloud Processing Possible'}
              </p>
              <p className="text-white/85">
                {staysLocal
                  ? `Audio/frames are processed on your local backend (${activeModelTier}) with local-only privacy enabled.`
                  : pendingConsentKind === 'microphone'
                    ? `Browser speech recognition or configured provider (${settings.voiceProvider}) may send audio/transcripts to external services. Active tier: ${activeModelTier}.`
                    : `Frames are sent to the configured vision endpoint; current inference tier is ${activeModelTier}.`}
              </p>
            </div>
          </div>

          {/* Active Session Consents */}
          {(mediaConsent.microphone || mediaConsent.webcam || mediaConsent.screen) && (
            <div className="p-3 rounded-xl bg-vega-bg/50 border border-vega-border space-y-2">
              <p className="text-[11px] font-mono uppercase tracking-wider text-vega-accent/60">
                Active Session Consents
              </p>
              <div className="flex flex-wrap gap-2">
                {(['microphone', 'webcam', 'screen'] as const).map((kind) =>
                  mediaConsent[kind] ? (
                    <button
                      key={kind}
                      type="button"
                      onClick={() => revokeMediaConsent(kind)}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-vega-red/15 border border-vega-red/35 text-xs text-vega-red hover:bg-vega-red/25 transition-colors"
                    >
                      <ShieldOff className="w-3 h-3" />
                      <span>Revoke {kind}</span>
                    </button>
                  ) : null
                )}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-end gap-2.5 px-5 py-3.5 border-t border-vega-border/70 bg-vega-bg/40">
          <button
            type="button"
            onClick={cancelMediaConsent}
            className="px-4 py-2 rounded-lg border border-vega-border text-xs font-medium text-vega-accent/80 hover:text-white hover:border-vega-accent/40 transition-colors"
          >
            Deny
          </button>
          <button
            type="button"
            onClick={() => {
              const kind = pendingConsentKind
              grantMediaConsent(kind)
              if (kind === 'microphone') {
                window.setTimeout(() => {
                  window.dispatchEvent(new CustomEvent('jarvis:voice-start'))
                }, 60)
              }
            }}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-vega-accent text-black text-xs font-semibold hover:bg-vega-accent/90 transition-colors"
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span>Allow for Session</span>
          </button>
        </div>
      </div>
    </div>
  )
}
