/*
JARVIS OMEGA - Voice Hook
=========================
Custom hook for voice interaction management (STT, TTS, wake word).
*/
import { useState, useEffect, useCallback, useRef } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'
import { useWebSocket } from './useWebSocket'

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
  const { isListening, isSpeaking, isProcessing, voiceVolume, setListening, setSpeaking, setVoiceVolume } = useVegaStore(
    (state) => ({ isListening: state.isListening, isSpeaking: state.isSpeaking, isProcessing: state.isProcessing, voiceVolume: state.voiceVolume, setListening: state.setListening, setSpeaking: state.setSpeaking, setVoiceVolume: state.setVoiceVolume })
  )
  const { settings } = useSettingsStore()
  const { send } = useWebSocket()

  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const audioChunksRef = useRef<Blob[]>([])
  const silenceTimerRef = useRef<NodeJS.Timeout | null>(null)
  const silenceThresholdRef = useRef(0.01)
  const silenceDurationRef = useRef(1500) // ms
  const [isSupported, setIsSupported] = useState(false)
  const [permission, setPermission] = useState<'granted' | 'denied' | 'prompt'>('prompt')

  // Check browser support
  useEffect(() => {
    const supported = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)
    setIsSupported(supported)

    if (supported) {
      navigator.permissions.query({ name: 'microphone' as PermissionName }).then(result => {
        setPermission(result.state)
        result.onchange = () => setPermission(result.state)
      })
    }
  }, [])

  // Initialize audio context
  const initAudioContext = useCallback(() => {
    if (!audioContextRef.current) {
      audioContextRef.current = new (window.AudioContext || (window as any).webkitAudioContext)()
    }
    return audioContextRef.current
  }, [])

  // Initialize VAD
  const initVAD = useCallback(async () => {
    try {
      import('torch').then(({ hub }) => {
        // Silero VAD would be loaded here
        // For now, we'll use a simple Web Audio API based VAD
      }).catch(() => {
        console.warn('VAD not available')
      })
    } catch (e) {
      console.warn('VAD not available:', e)
    }
  }, [])

  // Start listening
  const startListening = useCallback(async () => {
    if (isListening || !isSupported) return

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          sampleRate: 16000,
          channelCount: 1,
        }
      })

      const audioContext = initAudioContext()
      const source = audioContext.createMediaStreamSource(stream)
      const processor = audioContext.createScriptProcessor(4096, 1, 1)

      // Silence detection
      processor.onaudioprocess = (e) => {
        const inputData = e.inputBuffer.getChannelData(0)
        let sum = 0
        for (let i = 0; i < inputData.length; i++) {
          sum += inputData[i] * inputData[i]
        }
        const rms = Math.sqrt(sum / inputData.length)

        if (rms > silenceThresholdRef.current) {
          // Voice detected
          if (silenceTimerRef.current) {
            clearTimeout(silenceTimerRef.current)
            silenceTimerRef.current = null
          }
        } else if (!silenceTimerRef.current) {
          // Start silence timer
          silenceTimerRef.current = window.setTimeout(() => {
            // Silence detected, could auto-stop
            console.log('[Voice] Silence detected, stopping...')
            stopListening()
          }, silenceDurationRef.current)
        }
      }

      source.connect(processor)
      processor.connect(audioContext.destination)

      // Also record for STT
      const recorder = new MediaRecorder(stream, { mimeType: 'audio/webm;codecs=opus' })
      mediaRecorderRef.current = recorder
      audioChunksRef.current = []

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) {
          audioChunksRef.current.push(e.data)
        }
      }

      recorder.onstop = async () => {
        const blob = new Blob(audioChunksRef.current, { type: 'audio/webm' })
        // Send to STT engine via WebSocket
        // wsManager.send('voice_input', { audio: await blob.arrayBuffer() })
      }

      recorder.start(100) // Collect data every 100ms
      setListening(true)
    } catch (error) {
      console.error('[Voice] Failed to start listening:', error)
    }
  }, [])

  const stopListening = useCallback(() => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      mediaRecorderRef.current.stop()
    }

    if (silenceTimerRef.current) {
      clearTimeout(silenceTimerRef.current)
      silenceTimerRef.current = null
    }

    // Clean up audio context
    if (mediaRecorderRef.current?.stream) {
      mediaRecorderRef.current.stream.getTracks().forEach(track => track.stop())
    }

    setListening(false)
  }, [setListening])

  // Speak text using TTS
  const speak = useCallback(async (text: string, options?: { emotion?: string; priority?: number }) => {
    if (!text.trim()) return

    setSpeaking(true)

    try {
      // Use the TTS engine via WebSocket
      const response = await fetch('/api/tts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text,
          voice: settings.voiceId || 'en-US-AriaNeural',
          speed: settings.voiceSpeed,
          emotion: options?.emotion,
        }),
      })

      if (!response.ok) throw new Error('TTS request failed')

      const audioBlob = await response.blob()
      const audioUrl = URL.createObjectURL(audioBlob)
      const audio = new Audio(audioUrl)
      audio.volume = settings.voiceVolume

      audio.onended = () => {
        URL.revokeObjectURL(audioUrl)
        setSpeaking(false)
      }

      audio.onerror = () => {
        URL.revokeObjectURL(audioUrl)
        setSpeaking(false)
      }

      await audio.play()
    } catch (error) {
      console.error('[Voice] Speech synthesis failed:', error)
      setSpeaking(false)

      // Fallback to browser SpeechSynthesis
      if ('speechSynthesis' in window) {
        const utterance = new SpeechSynthesisUtterance(text)
        utterance.rate = settings.voiceSpeed || 1.0
        utterance.pitch = 1 + (settings.voicePitch || 0) / 10
        utterance.volume = settings.voiceVolume
        utterance.onend = () => setSpeaking(false)
        utterance.onerror = () => setSpeaking(false)
        speechSynthesis.speak(utterance)
      }
    } finally {
      if (!('speechSynthesis' in window && !('speechSynthesis' in window && speechSynthesis.speaking))) {
        setSpeaking(false)
      }
    }
  }, [settings, setSpeaking])

  const cancelSpeech = useCallback(() => {
    speechSynthesis.cancel()
    setSpeaking(false)
  }, [setSpeaking])

  const setVolume = useCallback((volume: number) => {
    setVoiceVolume(Math.max(0, Math.min(1, volume)))
  }, [setVoiceVolume])

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      stopListening()
      cancelSpeech()
    }
  }, [stopListening, cancelSpeech])

  return {
    isListening,
    isSpeaking,
    isProcessing,
    volume: voiceVolume,
    startListening,
    stopListening,
    speak,
    cancelSpeech,
    setVolume,
  }
}
