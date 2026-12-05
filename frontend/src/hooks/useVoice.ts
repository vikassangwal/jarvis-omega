/*
JARVIS OMEGA - Voice Hook
=========================
Custom hook for voice interaction management (STT, TTS, mic RMS metering).
*/
import { useEffect, useCallback, useRef } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'
import { getVoiceApi } from '@/services/voiceApi'

interface SpeechRecognitionResultItem {
  transcript: string
  confidence: number
}

interface SpeechRecognitionResultEntry {
  isFinal: boolean
  length: number
  [index: number]: SpeechRecognitionResultItem
}

interface SpeechRecognitionEventLike extends Event {
  results: {
    length: number
    [index: number]: SpeechRecognitionResultEntry
  }
}

interface SpeechRecognitionErrorEventLike extends Event {
  error: string
  message?: string
}

interface SpeechRecognitionLike extends EventTarget {
  lang: string
  continuous: boolean
  interimResults: boolean
  maxAlternatives: number
  onresult: ((event: SpeechRecognitionEventLike) => void) | null
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
  abort: () => void
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') return null
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor
    webkitSpeechRecognition?: SpeechRecognitionCtor
  }
  return win.SpeechRecognition || win.webkitSpeechRecognition || null
}

function normalizeRecognitionLang(lang?: string, sampleText?: string): string {
  if (!lang || lang.toLowerCase() === 'auto' || lang.toLowerCase() === 'hinglish') {
    if (sampleText && /[\u0900-\u097F]/.test(sampleText)) {
      return 'hi-IN'
    }
    return 'en-IN'
  }
  if (lang.includes('-')) return lang
  const map: Record<string, string> = {
    en: 'en-US',
    'en-in': 'en-IN',
    hi: 'hi-IN',
    pa: 'pa-IN',
    bn: 'bn-IN',
    mr: 'mr-IN',
    gu: 'gu-IN',
    ta: 'ta-IN',
    te: 'te-IN',
    kn: 'kn-IN',
    ml: 'ml-IN',
    ur: 'ur-PK',
    ar: 'ar-SA',
    es: 'es-ES',
    fr: 'fr-FR',
    de: 'de-DE',
    ja: 'ja-JP',
    zh: 'zh-CN',
  }
  return map[lang.toLowerCase()] || lang
}

function getEdgeVoiceForLang(langCode: string, fallbackVoice?: string): string {
  const voiceMap: Record<string, string> = {
    'hi-IN': 'hi-IN-SwaraNeural',
    'en-IN': 'en-IN-NeerjaNeural',
    'en-US': 'en-US-AriaNeural',
    'pa-IN': 'pa-IN-OjasNeural',
    'bn-IN': 'bn-IN-TanishaaNeural',
    'mr-IN': 'mr-IN-AarohiNeural',
    'gu-IN': 'gu-IN-DhwaniNeural',
    'ta-IN': 'ta-IN-PallaviNeural',
    'te-IN': 'te-IN-ShrutiNeural',
    'kn-IN': 'kn-IN-SapnaNeural',
    'ml-IN': 'ml-IN-SobhanaNeural',
    'ur-PK': 'ur-PK-UzmaNeural',
    'ar-SA': 'ar-SA-ZariyahNeural',
    'es-ES': 'es-ES-ElviraNeural',
    'fr-FR': 'fr-FR-DeniseNeural',
    'de-DE': 'de-DE-KatjaNeural',
    'ja-JP': 'ja-JP-NanamiNeural',
    'zh-CN': 'zh-CN-XiaoxiaoNeural',
  }
  return voiceMap[langCode] || fallbackVoice || 'en-US-AriaNeural'
}

function cleanTextForSpeech(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, ' code block ')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/https?:\/\/\S+/g, '')
    .replace(/[*_~>#]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer)
  let binary = ''
  const chunkSize = 0x8000
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize))
  }
  return btoa(binary)
}

interface UseVoiceReturn {
  isListening: boolean
  isSpeaking: boolean
  isProcessing: boolean
  voiceVolume: number
  startListening: () => Promise<void>
  stopListening: () => void
  speak: (text: string, options?: { emotion?: string; priority?: number }) => Promise<void>
  cancelSpeech: () => void
  setVolume: (volume: number) => void
}

export function useVoice(): UseVoiceReturn {
  const {
    isListening,
    isSpeaking,
    isProcessing,
    voiceVolume,
    setListening,
    setSpeaking,
    setProcessing,
    setVoiceVolume,
  } = useVegaStore((state) => ({
    isListening: state.isListening,
    isSpeaking: state.isSpeaking,
    isProcessing: state.isProcessing,
    voiceVolume: state.voiceVolume,
    setListening: state.setListening,
    setSpeaking: state.setSpeaking,
    setProcessing: state.setProcessing,
    setVoiceVolume: state.setVoiceVolume,
  }))
  const { settings } = useSettingsStore()

  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const mediaStreamRef = useRef<MediaStream | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const streamSourceRef = useRef<MediaStreamAudioSourceNode | null>(null)
  const analyserRef = useRef<AnalyserNode | null>(null)
  const meterRafRef = useRef<number | null>(null)
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null)
  const currentAudioRef = useRef<HTMLAudioElement | null>(null)
  const currentAudioUrlRef = useRef<string | null>(null)
  const audioChunksRef = useRef<Blob[]>([])
  const silenceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const silenceThresholdRef = useRef(0.015)
  const silenceDurationRef = useRef(2500)
  const transcriptDispatchedRef = useRef(false)
  const recognitionErroredRef = useRef(false)
  const speechRecOfflineRef = useRef(false)
  const heardSpeechInChunkRef = useRef(false)
  const isListeningRef = useRef(isListening)
  isListeningRef.current = isListening
  const isSpeakingRef = useRef(isSpeaking)
  isSpeakingRef.current = isSpeaking
  const autoListenEnabled = settings.autoListen ?? true
  const autoListenRef = useRef(autoListenEnabled)
  autoListenRef.current = autoListenEnabled
  const micConsent = useVegaStore((state) => state.mediaConsent.microphone)
  const manualStopRef = useRef(false)
  const pausedForSpeechRef = useRef(false)
  const autoRestartTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const speechFallbackTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const startListeningRef = useRef<() => Promise<void>>(async () => {})

  const initAudioContext = useCallback(() => {
    if (!audioContextRef.current) {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
      audioContextRef.current = new AudioCtx()
    }
    if (audioContextRef.current.state === 'suspended') {
      void audioContextRef.current.resume().catch(() => {})
    }
    return audioContextRef.current
  }, [])

  const dispatchTranscript = useCallback((text: string) => {
    const trimmed = text.trim()
    if (!trimmed) return
    transcriptDispatchedRef.current = true
    window.dispatchEvent(new CustomEvent('jarvis:voice-transcript', { detail: { text: trimmed } }))
  }, [])

  const releaseListeningSession = useCallback(() => {
    if (autoRestartTimerRef.current) {
      clearTimeout(autoRestartTimerRef.current)
      autoRestartTimerRef.current = null
    }
    if (meterRafRef.current !== null) {
      cancelAnimationFrame(meterRafRef.current)
      meterRafRef.current = null
    }

    if (silenceTimerRef.current) {
      clearTimeout(silenceTimerRef.current)
      silenceTimerRef.current = null
    }

    if (recognitionRef.current) {
      const rec = recognitionRef.current
      recognitionRef.current = null
      rec.onresult = null
      rec.onerror = null
      rec.onend = null
      try {
        rec.stop()
      } catch {
        // Ignore already-stopped recognition
      }
    }

    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
        mediaRecorderRef.current.stop()
      } catch {
        // Ignore already-stopped recorder
      }
    }

    if (analyserRef.current) {
      analyserRef.current.disconnect()
      analyserRef.current = null
    }

    if (streamSourceRef.current) {
      streamSourceRef.current.disconnect()
      streamSourceRef.current = null
    }

    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((track) => track.stop())
      mediaStreamRef.current = null
    }

    setVoiceVolume(0)
    setListening(false)
  }, [setListening, setVoiceVolume])

  const stopListening = useCallback(() => {
    manualStopRef.current = true
    pausedForSpeechRef.current = false
    releaseListeningSession()
  }, [releaseListeningSession])

  const scheduleAutoRestart = useCallback((delayMs = 400) => {
    if (autoRestartTimerRef.current) {
      clearTimeout(autoRestartTimerRef.current)
      autoRestartTimerRef.current = null
    }
    if (!autoListenRef.current) return
    if (!useVegaStore.getState().mediaConsent.microphone) return
    if (manualStopRef.current || isSpeakingRef.current || isListeningRef.current) return

    autoRestartTimerRef.current = setTimeout(() => {
      autoRestartTimerRef.current = null
      if (
        autoListenRef.current &&
        useVegaStore.getState().mediaConsent.microphone &&
        !manualStopRef.current &&
        !isSpeakingRef.current &&
        !isListeningRef.current
      ) {
        void startListeningRef.current()
      }
    }, delayMs)
  }, [])

  const startListening = useCallback(async () => {
    if (isListeningRef.current) return
    manualStopRef.current = false
    pausedForSpeechRef.current = false

    const SpeechRecognitionCtor = getSpeechRecognitionCtor()
    const hasMediaCapture = Boolean(
      typeof navigator !== 'undefined' &&
      navigator.mediaDevices &&
      typeof navigator.mediaDevices.getUserMedia === 'function'
    )

    if (!SpeechRecognitionCtor && !hasMediaCapture) {
      useVegaStore.getState().addNotification({
        type: 'warning',
        title: 'Voice Input Unavailable',
        message: 'Speech recognition and microphone capture are not supported in this browser.',
      })
      return
    }

    transcriptDispatchedRef.current = false
    recognitionErroredRef.current = false
    heardSpeechInChunkRef.current = false

    try {
      // 1. Set up microphone stream + AnalyserNode for RMS volume metering & fallback recording
      if (hasMediaCapture) {
        const selectedDeviceId = useVegaStore.getState().selectedAudioInputId
        const audioConstraints: MediaTrackConstraints = {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
          ...(selectedDeviceId && selectedDeviceId !== 'default'
            ? { deviceId: { ideal: selectedDeviceId } }
            : {}),
        }
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: audioConstraints,
        })
        mediaStreamRef.current = stream

        const audioContext = initAudioContext()
        const source = audioContext.createMediaStreamSource(stream)
        const analyser = audioContext.createAnalyser()
        analyser.fftSize = 512
        analyser.smoothingTimeConstant = 0.8
        source.connect(analyser)

        streamSourceRef.current = source
        analyserRef.current = analyser

        const timeData = new Uint8Array(analyser.fftSize)
        const updateMeter = () => {
          if (!analyserRef.current) return
          analyserRef.current.getByteTimeDomainData(timeData)
          let sum = 0
          for (let i = 0; i < timeData.length; i++) {
            const sample = (timeData[i] - 128) / 128
            sum += sample * sample
          }
          const rms = Math.sqrt(sum / timeData.length)
          setVoiceVolume(Math.min(1, rms * 4))

          if (rms > silenceThresholdRef.current) {
            heardSpeechInChunkRef.current = true
            if (silenceTimerRef.current) {
              clearTimeout(silenceTimerRef.current)
              silenceTimerRef.current = null
            }
          } else if (
            (!autoListenRef.current ||
              (heardSpeechInChunkRef.current &&
                (!SpeechRecognitionCtor || recognitionErroredRef.current || speechRecOfflineRef.current))) &&
            !silenceTimerRef.current
          ) {
            silenceTimerRef.current = setTimeout(() => {
              releaseListeningSession()
              if (autoListenRef.current && !manualStopRef.current && !isSpeakingRef.current) {
                scheduleAutoRestart(300)
              }
            }, silenceDurationRef.current)
          }

          meterRafRef.current = requestAnimationFrame(updateMeter)
        }
        meterRafRef.current = requestAnimationFrame(updateMeter)

        // Record audio so we can fall back to POST /api/voice/transcribe if browser STT is unavailable or fails
        if (typeof MediaRecorder !== 'undefined') {
          const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
            ? 'audio/webm;codecs=opus'
            : MediaRecorder.isTypeSupported('audio/webm')
              ? 'audio/webm'
              : ''
          const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
          mediaRecorderRef.current = recorder
          audioChunksRef.current = []

          recorder.ondataavailable = (event) => {
            if (event.data.size > 0) {
              audioChunksRef.current.push(event.data)
            }
          }

          recorder.onstop = async () => {
            const chunks = audioChunksRef.current
            audioChunksRef.current = []
            if (transcriptDispatchedRef.current || chunks.length === 0) return

            // Send to backend offline Faster-Whisper STT when WebSpeech is unavailable, offline, or errored
            if (SpeechRecognitionCtor && !recognitionErroredRef.current && !speechRecOfflineRef.current) return

            const blob = new Blob(chunks, { type: mimeType || 'audio/webm' })
            if (blob.size === 0) return

            setProcessing(true)
            try {
              const buffer = await blob.arrayBuffer()
              const audioBase64 = arrayBufferToBase64(buffer)
              const result = await getVoiceApi().transcribe({
                audio_base64: audioBase64,
                mime_type: blob.type || 'audio/webm',
                language: settings.language || 'en',
              })

              if (result.ok && result.text?.trim()) {
                dispatchTranscript(result.text)
              } else {
                useVegaStore.getState().addNotification({
                  type: 'warning',
                  title: 'Speech Recognition Unavailable',
                  message:
                    result.error ||
                    'Could not transcribe voice input. Please use Chrome/Edge or configure backend STT.',
                })
              }
            } catch (err) {
              useVegaStore.getState().addNotification({
                type: 'warning',
                title: 'Speech Transcription Failed',
                message: err instanceof Error ? err.message : 'Unable to reach voice transcription endpoint.',
              })
            } finally {
              setProcessing(false)
            }
          }

          recorder.start(150)
        }
      }

      // 2. Start browser Web Speech API when available and not known offline
      if (SpeechRecognitionCtor && !speechRecOfflineRef.current) {
        const recognition = new SpeechRecognitionCtor()
        recognition.lang = normalizeRecognitionLang(settings.language)
        recognition.continuous = true
        recognition.interimResults = false
        recognition.maxAlternatives = 1

        recognition.onresult = (event) => {
          const transcripts: string[] = []
          const startIdx = typeof (event as any).resultIndex === 'number' ? (event as any).resultIndex : 0
          for (let i = startIdx; i < event.results.length; i++) {
            const entry = event.results[i]
            if (entry.isFinal && entry[0]?.transcript) {
              transcripts.push(entry[0].transcript)
            }
          }
          let combined = transcripts.join(' ').trim()
          if (combined) {
            const wakePhrase = (settings.wakeWord || 'hey jarvis').trim().toLowerCase()
            const lowerCombined = combined.toLowerCase()
            if (wakePhrase && lowerCombined === wakePhrase) {
              // Wake word alone: stay active and wait cleanly for command
              return
            }
            if (wakePhrase && lowerCombined.startsWith(`${wakePhrase} `)) {
              combined = combined.slice(wakePhrase.length).trim()
            } else if (/^jarvis[\s,]+/i.test(combined)) {
              combined = combined.replace(/^jarvis[\s,]+/i, '').trim()
            }
            if (combined) {
              dispatchTranscript(combined)
              if (!autoListenRef.current) {
                stopListening()
              }
            }
          }
        }

        recognition.onerror = (event) => {
          if (event.error === 'network' || event.error === 'service-not-allowed') {
            speechRecOfflineRef.current = true
            recognitionErroredRef.current = true
          } else if (event.error !== 'aborted' && event.error !== 'no-speech') {
            recognitionErroredRef.current = true
            console.warn('[Voice] SpeechRecognition error:', event.error)
          }
          if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
            manualStopRef.current = true
            if (!mediaRecorderRef.current) {
              useVegaStore.getState().addNotification({
                type: 'warning',
                title: 'Speech Recognition Blocked',
                message: `Browser speech recognition error: ${event.error}`,
              })
            }
          }
        }

        recognition.onend = () => {
          if (recognitionRef.current === recognition && isListeningRef.current) {
            releaseListeningSession()
            if (autoListenRef.current && !manualStopRef.current && !isSpeakingRef.current) {
              scheduleAutoRestart(400)
            }
          }
        }

        recognitionRef.current = recognition
        recognition.start()
      }

      setListening(true)
    } catch (error) {
      console.error('[Voice] Failed to start listening:', error)
      releaseListeningSession()
      useVegaStore.getState().addNotification({
        type: 'error',
        title: 'Microphone Access Failed',
        message: error instanceof Error ? error.message : 'Unable to access microphone.',
      })
    }
  }, [dispatchTranscript, initAudioContext, releaseListeningSession, scheduleAutoRestart, setListening, setProcessing, setVoiceVolume, settings.language, settings.wakeWord, stopListening])

  startListeningRef.current = startListening

  const cancelSpeech = useCallback(() => {
    if (speechFallbackTimerRef.current) {
      clearTimeout(speechFallbackTimerRef.current)
      speechFallbackTimerRef.current = null
    }
    if (currentAudioRef.current) {
      currentAudioRef.current.pause()
      currentAudioRef.current = null
    }
    if (currentAudioUrlRef.current) {
      URL.revokeObjectURL(currentAudioUrlRef.current)
      currentAudioUrlRef.current = null
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
    setSpeaking(false)
  }, [setSpeaking])

  const finishSpeakingAndResume = useCallback(() => {
    if (speechFallbackTimerRef.current) {
      clearTimeout(speechFallbackTimerRef.current)
      speechFallbackTimerRef.current = null
    }
    setSpeaking(false)
    if (pausedForSpeechRef.current || (autoListenRef.current && !manualStopRef.current)) {
      pausedForSpeechRef.current = false
      scheduleAutoRestart(350)
    }
  }, [scheduleAutoRestart, setSpeaking])

  const speakWithBrowserFallback = useCallback(
    (text: string) => {
      const cleaned = cleanTextForSpeech(text)
      if (!cleaned) {
        finishSpeakingAndResume()
        return
      }
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel()
        const utterance = new SpeechSynthesisUtterance(cleaned)
        const targetLang = normalizeRecognitionLang(settings.language, cleaned)
        utterance.lang = targetLang
        const voices = window.speechSynthesis.getVoices()
        const matchedVoice =
          voices.find((v) => v.lang.toLowerCase() === targetLang.toLowerCase()) ||
          voices.find((v) => v.lang.toLowerCase().startsWith(targetLang.split('-')[0].toLowerCase()))
        if (matchedVoice) {
          utterance.voice = matchedVoice
        }
        utterance.rate = settings.voiceSpeed || 1.0
        utterance.pitch = Math.max(0.5, Math.min(2, 1 + (settings.voicePitch || 0) / 10))
        utterance.volume = Math.max(0, Math.min(1, settings.voiceVolume ?? 1))
        utterance.onend = () => finishSpeakingAndResume()
        utterance.onerror = () => finishSpeakingAndResume()
        const safetyMs = Math.min(30000, Math.max(4000, cleaned.length * 110))
        speechFallbackTimerRef.current = setTimeout(() => {
          finishSpeakingAndResume()
        }, safetyMs)
        window.speechSynthesis.speak(utterance)
      } else {
        finishSpeakingAndResume()
      }
    },
    [finishSpeakingAndResume, settings.language, settings.voicePitch, settings.voiceSpeed, settings.voiceVolume]
  )

  const speak = useCallback(
    async (text: string, _options?: { emotion?: string; priority?: number }) => {
      const cleaned = cleanTextForSpeech(text)
      if (!cleaned) return

      // Pause active listening briefly while speaking so mic does not capture JARVIS's own TTS
      if (isListeningRef.current) {
        pausedForSpeechRef.current = true
        releaseListeningSession()
      }

      cancelSpeech()
      setSpeaking(true)

      const resolvedLocale = normalizeRecognitionLang(settings.language, cleaned)
      const shortLang = resolvedLocale.split('-')[0] || 'en'
      const edgeVoice = getEdgeVoiceForLang(resolvedLocale, settings.voiceId)

      try {
        const data = await getVoiceApi().synthesize({
          text: cleaned,
          language: shortLang,
          voice: edgeVoice,
          speed: settings.voiceSpeed,
          pitch: settings.voicePitch,
          volume: settings.voiceVolume,
          engine: settings.voiceProvider,
        })

        if (!data.audio_base64) {
          throw new Error('No audio returned from synthesis service')
        }

        const binary = atob(data.audio_base64)
        const bytes = new Uint8Array(binary.length)
        for (let i = 0; i < binary.length; i++) {
          bytes[i] = binary.charCodeAt(i)
        }

        const isWav =
          bytes.length >= 4 &&
          bytes[0] === 0x52 &&
          bytes[1] === 0x49 &&
          bytes[2] === 0x46 &&
          bytes[3] === 0x46
        const audioBlob = new Blob([bytes], { type: isWav ? 'audio/wav' : 'audio/mpeg' })
        const audioUrl = URL.createObjectURL(audioBlob)
        const audio = new Audio(audioUrl)
        currentAudioRef.current = audio
        currentAudioUrlRef.current = audioUrl
        audio.volume = Math.max(0, Math.min(1, settings.voiceVolume ?? 1))

        const cleanupAudio = () => {
          if (currentAudioUrlRef.current === audioUrl) {
            URL.revokeObjectURL(audioUrl)
            currentAudioUrlRef.current = null
          }
          if (currentAudioRef.current === audio) {
            currentAudioRef.current = null
          }
        }

        audio.onended = () => {
          cleanupAudio()
          finishSpeakingAndResume()
        }
        audio.onerror = () => {
          cleanupAudio()
          speakWithBrowserFallback(text)
        }

        await audio.play()
      } catch (error) {
        console.warn('[Voice] Backend TTS failed, falling back to browser speechSynthesis:', error)
        speakWithBrowserFallback(text)
      }
    },
    [cancelSpeech, finishSpeakingAndResume, releaseListeningSession, setSpeaking, settings.language, settings.voiceId, settings.voicePitch, settings.voiceProvider, settings.voiceSpeed, settings.voiceVolume, speakWithBrowserFallback]
  )

  const setVolume = useCallback(
    (volume: number) => {
      setVoiceVolume(Math.max(0, Math.min(1, volume)))
    },
    [setVoiceVolume]
  )

  // Unlock Web Audio playback on first user gesture so async TTS responses are never blocked
  useEffect(() => {
    const unlock = () => {
      try {
        initAudioContext()
      } catch {
        // Ignore locked audio context until next gesture
      }
    }
    window.addEventListener('pointerdown', unlock, { once: true, passive: true })
    window.addEventListener('keydown', unlock, { once: true, passive: true })
    return () => {
      window.removeEventListener('pointerdown', unlock)
      window.removeEventListener('keydown', unlock)
    }
  }, [initAudioContext])

  // Auto-activate continuous voice listening once microphone session consent is granted
  useEffect(() => {
    if (micConsent && autoListenEnabled && !isListeningRef.current && !isSpeakingRef.current && !manualStopRef.current) {
      scheduleAutoRestart(250)
    }
  }, [micConsent, autoListenEnabled, scheduleAutoRestart])

  useEffect(() => {
    return () => {
      manualStopRef.current = true
      releaseListeningSession()
      cancelSpeech()
      if (audioContextRef.current) {
        void audioContextRef.current.close().catch(() => {})
        audioContextRef.current = null
      }
    }
  }, [releaseListeningSession, cancelSpeech])

  return {
    isListening,
    isSpeaking,
    isProcessing,
    voiceVolume,
    startListening,
    stopListening,
    speak,
    cancelSpeech,
    setVolume,
  }
}
