/**
 * JARVIS OMEGA - Voice Hook
 * ==========================
 * React hook for voice interaction (TTS, STT, wake word).
 */

import { useCallback, useRef, useState, useEffect } from 'react';
import { useWebSocket } from './useWebSocket';

interface VoiceState {
  isListening: boolean;
  isSpeaking: boolean;
  transcript: string;
  interimTranscript: string;
  error: string | null;
}

interface VoiceOptions {
  language?: string;
  voice?: string;
  preset?: string;
  autoStart?: boolean;
  onTranscript?: (text: string, isFinal: boolean) => void;
  onWakeWord?: () => void;
  onError?: (error: string) => void;
}

export function useVoice(options: VoiceOptions = {}) {
  const {
    language = 'en',
    voice,
    preset = 'jarvis_classic',
    autoStart = false,
    onTranscript,
    onWakeWord,
    onError,
  } = options;

  const [state, setState] = useState<VoiceState>({
    isListening: false,
    isSpeaking: false,
    transcript: '',
    interimTranscript: '',
    error: null,
  });

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const silenceTimerRef = useRef<NodeJS.Timeout | null>(null);

  const { sendRequest, on, isConnected } = useWebSocket({
    onMessage: (message) => {
      handleWebSocketMessage(message);
    },
  });

  const handleWebSocketMessage = useCallback((message: any) => {
    switch (message.type) {
      case 'transcription':
        if (message.payload.is_final) {
          setState(prev => ({
            ...prev,
            transcript: prev.transcript + ' ' + message.payload.text,
            interimTranscript: '',
          }));
          onTranscript?.(message.payload.text, true);
        } else {
          setState(prev => ({
            ...prev,
            interimTranscript: message.payload.text,
          }));
          onTranscript?.(message.payload.text, false);
        }
        break;

      case 'wake_word':
        onWakeWord?.();
        break;

      case 'synthesis_complete':
        setState(prev => ({ ...prev, isSpeaking: false }));
        break;

      case 'error':
        setState(prev => ({ ...prev, error: message.payload.message }));
        onError?.(message.payload.message);
        break;
    }
  }, [onTranscript, onWakeWord, onError]);

  // Initialize audio context
  const initAudio = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          sampleRate: 16000,
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });

      streamRef.current = stream;
      return stream;
    } catch (e) {
      const error = e instanceof Error ? e.message : 'Microphone access denied';
      setState(prev => ({ ...prev, error }));
      onError?.(error);
      throw e;
    }
  }, [onError]);

  const startListening = useCallback(async () => {
    if (state.isListening) return;

    try {
      await initAudio();

      const stream = streamRef.current!;
      const mediaRecorder = new MediaRecorder(stream, {
        mimeType: 'audio/webm;codecs=opus',
      });

      mediaRecorderRef.current = mediaRecorder;
      audioChunksRef.current = [];

      mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          audioChunksRef.current.push(event.data);
        }
      };

      mediaRecorder.onstop = async () => {
        const audioBlob = new Blob(audioChunksRef.current, { type: 'audio/webm' });
        const arrayBuffer = await audioBlob.arrayBuffer();
        const base64 = btoa(String.fromCharCode(...new Uint8Array(arrayBuffer)));

        // Send to STT via WebSocket
        sendRequest('transcribe', {
          audio: base64,
          language,
        });
      };

      mediaRecorder.start(100); // Send data every 100ms
      setState(prev => ({ ...prev, isListening: true, error: null }));

      // Set silence detection timer
      if (silenceTimerRef.current) {
        clearTimeout(silenceTimerRef.current);
      }

      silenceTimerRef.current = setTimeout(() => {
        stopListening();
      }, 30000); // Auto-stop after 30 seconds of silence

    } catch (e) {
      const error = e instanceof Error ? e.message : 'Failed to start listening';
      setState(prev => ({ ...prev, error }));
      onError?.(error);
    }
  }, [state.isListening, language, initAudio, sendRequest, onError]);

  const stopListening = useCallback(() => {
    if (!state.isListening) return;

    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      mediaRecorderRef.current.stop();
    }

    if (streamRef.current) {
      streamRef.current.getTracks().forEach(track => track.stop());
      streamRef.current = null;
    }

    if (silenceTimerRef.current) {
      clearTimeout(silenceTimerRef.current);
    }

    setState(prev => ({ ...prev, isListening: false }));
  }, [state.isListening]);

  const toggleListening = useCallback(() => {
    if (state.isListening) {
      stopListening();
    } else {
      startListening();
    }
  }, [state.isListening, startListening, stopListening]);

  const speak = useCallback(async (text: string, options: any = {}) => {
    if (!text.trim()) return;

    setState(prev => ({ ...prev, isSpeaking: true }));

    try {
      await sendRequest('synthesize', {
        text,
        language: options.language || language,
        voice: options.voice || voice,
        preset: options.preset || preset,
        speed: options.speed,
        pitch: options.pitch,
        volume: options.volume,
      });
    } catch (e) {
      setState(prev => ({ ...prev, isSpeaking: false, error: e instanceof Error ? e.message : 'TTS failed' }));
    }
  }, [language, voice, preset, sendRequest]);

  const stopSpeaking = useCallback(async () => {
    try {
      await sendRequest('stop_speaking', {});
      setState(prev => ({ ...prev, isSpeaking: false }));
    } catch (e) {
      // Ignore
    }
  }, [sendRequest]);

  const clearTranscript = useCallback(() => {
    setState(prev => ({
      ...prev,
      transcript: '',
      interimTranscript: '',
    }));
  }, []);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      stopListening();
      stopSpeaking();
      if (silenceTimerRef.current) {
        clearTimeout(silenceTimerRef.current);
      }
    };
  }, [stopListening, stopSpeaking]);

  // Auto-start if enabled
  useEffect(() => {
    if (autoStart && isConnected) {
      startListening();
    }
  }, [autoStart, isConnected, startListening]);

  return {
    // State
    ...state,
    isConnected,

    // Actions
    startListening,
    stopListening,
    toggleListening,
    speak,
    stopSpeaking,
    clearTranscript,
  };
}

export default useVoice;