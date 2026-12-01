/*
JARVIS OMEGA - Voice Hook
=========================
Custom hook for voice interaction management (STT, TTS, wake word).
*/
import { useState, useEffect, useCallback, useRef } from 'react'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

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

  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const streamSourceRef = useRef<MediaStreamAudioSourceNode | null>(null)
  const processorRef = useRef<ScriptProcessorNode | null>(null)
  const currentAudioRef = useRef<HTMLAudioElement | null>(null)
  const audioChunksRef = useRef<Blob[]>([])
  const silenceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const silenceThresholdRef = useRef(0.01)
  const silenceDurationRef = useRef(1500) // ms
  const isListeningRef = useRef(isListening)
  isListeningRef.current = isListening
  const [isSupported, setIsSupported] = useState(false)
  const isSupportedRef = useRef(false)

  // Check browser support
  useEffect(() => {
    const supported = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)
    isSupportedRef.current = supported
    setIsSupported(supported)
  }, [])

  // Initialize audio context
  const initAudioContext = useCallback(() => {
    if (!audioContextRef.current) {
      audioContextRef.current = new (window.AudioContext || (window as any).webkitAudioContext)()
    }
    return audioContextRef.current
  }, [])

  const stopListening = useCallback(() => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      mediaRecorderRef.current.stop()
    }

    if (processorRef.current) {
      processorRef.current.onaudioprocess = null
      processorRef.current.disconnect()
      processorRef.current = null
    }
    if (streamSourceRef.current) {
      streamSourceRef.current.disconnect()
      streamSourceRef.current = null
    }

    if (silenceTimerRef.current) {
      clearTimeout(silenceTimerRef.current)
      silenceTimerRef.current = null
    }

    if (mediaRecorderRef.current?.stream) {
      mediaRecorderRef.current.stream.getTracks().forEach(track => track.stop())
    }

    setListening(false)
  }, [setListening])

  // Start listening
  const startListening = useCallback(async () => {
    if (isListeningRef.current || !isSupportedRef.current) return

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
      streamSourceRef.current = source
      processorRef.current = processor

      // Silence detection
      processor.onaudioprocess = (e) => {
        const inputData = e.inputBuffer.getChannelData(0)
        let sum = 0
        for (let i = 0; i < inputData.length; i++) {
          sum += inputData[i] * inputData[i]
        }
        const rms = Math.sqrt(sum / inputData.length)

        if (rms > silenceThresholdRef.current) {
          if (silenceTimerRef.current) {
            clearTimeout(silenceTimerRef.current)
            silenceTimerRef.current = null
          }
        } else if (!silenceTimerRef.current) {
          silenceTimerRef.current = setTimeout(() => {
            stopListening()
          }, silenceDurationRef.current)
        }
      }

      source.connect(processor)
      processor.connect(audioContext.destination)

      // Also record for STT using supported MIME type
      const mimeType = typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : undefined
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
      mediaRecorderRef.current = recorder
      audioChunksRef.current = []

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) {
          audioChunksRef.current.push(e.data)
        }
      }

      recorder.onstop = async () => {
        const _blob = new Blob(audioChunksRef.current, { type: mimeType || 'audio/webm' })
        void _blob
      }

      recorder.start(100)
      setListening(true)
    } catch (error) {
      console.error('[Voice] Failed to start listening:', error)
    }
  }, [initAudioContext, setListening, stopListening])

  // Speak text using TTS
  const speak = useCallback(async (text: string, _options?: { emotion?: string; priority?: number }) => {
    if (!text.trim()) return

    setSpeaking(true)
    const isTauri = Boolean((window as any).__TAURI_INTERNALS__ || (window as any).__TAURI__)
    const ttsUrl = isTauri ? 'http://127.0.0.1:8080/api/voice/synthesize' : '/api/voice/synthesize'

    try {
      const response = await fetch(ttsUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text,
          voice: settings.voiceId || 'en-US-AriaNeural',
          speed: settings.voiceSpeed,
        }),
      })

      if (!response.ok) throw new Error('TTS request failed')

      const data = await response.json()
      if (!data.audio_base64) throw new Error('No audio returned')
      const binary = atob(data.audio_base64)
      const bytes = new Uint8Array(binary.length)
      for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
      const audioBlob = new Blob([bytes], { type: 'audio/mp3' })
      const audioUrl = URL.createObjectURL(audioBlob)
      const audio = new Audio(audioUrl)
      currentAudioRef.current = audio
      audio.volume = settings.voiceVolume

      audio.onended = () => {
        URL.revokeObjectURL(audioUrl)
        if (currentAudioRef.current === audio) currentAudioRef.current = null
        setSpeaking(false)
      }

      audio.onerror = () => {
        URL.revokeObjectURL(audioUrl)
        if (currentAudioRef.current === audio) currentAudioRef.current = null
        setSpeaking(false)
      }

      await audio.play()
    } catch (error) {
      console.error('[Voice] Speech synthesis failed:', error)

      // Fallback to browser SpeechSynthesis
      if ('speechSynthesis' in window) {
        const utterance = new SpeechSynthesisUtterance(text)
        utterance.rate = settings.voiceSpeed || 1.0
        utterance.pitch = 1 + (settings.voicePitch || 0) / 10
        utterance.volume = settings.voiceVolume
        utterance.onend = () => setSpeaking(false)
        utterance.onerror = () => setSpeaking(false)
        speechSynthesis.speak(utterance)
      } else {
        setSpeaking(false)
      }
    }
  }, [settings, setSpeaking])

  const cancelSpeech = useCallback(() => {
    if (currentAudioRef.current) {
      currentAudioRef.current.pause()
      currentAudioRef.current = null
    }
    if ('speechSynthesis' in window) {
      speechSynthesis.cancel()
    }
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
    voiceVolume,
    startListening,
    stopListening,
    speak,
    cancelSpeech,
    setVolume,
  }
}
