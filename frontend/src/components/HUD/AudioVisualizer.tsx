/*
JARVIS OMEGA - Audio Visualizer
================================
Real-time audio waveform and frequency visualization for voice feedback.
*/
import { useFrame, useThree } from '@react-three/fiber'
import { useMemo, useRef, useEffect } from 'react'
import * as THREE from 'three'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

export function AudioVisualizer() {
  const { isSpeaking, isListening } = useVegaStore()
  useSettingsStore()

  const visualizerRef = useRef<THREE.Group>(null)

  // Audio data from WebSocket/VoiceManager would come here
  const audioDataRef = useRef<Float32Array>(new Float32Array(64))

  // Listen for audio data from voice engine
  useEffect(() => {
    const handleAudioData = (data: Float32Array) => {
      audioDataRef.current = data
    }

    // Subscribe to audio data events
    // This would be connected via WebSocket/event bus
    return () => {}
  }, [])

  // Animation
  useFrame((state) => {
    const group = visualizerRef.current
    if (!group) return

    const time = state.clock.getElapsedTime()
    const audioData = audioDataRef.current

    // Get bars
    const barsGroup = group.getObjectByName('waveform-bars')
    const bars = barsGroup ? barsGroup.children : group.children.filter(obj => obj.userData.index !== undefined)

    bars.forEach((bar, index) => {
      let height = 0.1
      if (audioData && audioData.length > 0 && audioData.some(v => v > 0)) {
        const dataIndex = Math.floor((index / Math.max(1, bars.length)) * audioData.length)
        height = Math.max(0.1, audioData[dataIndex] * 3)
      } else {
        // Idle animation
        height = 0.1 + Math.sin(time * 3 + index * 0.3) * 0.3
      }

      bar.scale.y = THREE.MathUtils.lerp(bar.scale.y, height, 0.3)
      bar.position.y = bar.scale.y / 2
    })

    // Ring pulse
    const ring = group.children.find(
      (obj): obj is THREE.Mesh => (obj as THREE.Mesh).geometry instanceof THREE.RingGeometry
    )
    if (ring) {
      ring.scale.setScalar(1 + Math.sin(time * 2) * 0.05)
      ;(ring.material as THREE.Material).opacity = 0.2 + Math.sin(time * 3) * 0.1
    }

    // Speaking/Listening state indicators
    const core = group.children.find((obj): obj is THREE.Mesh => obj.name === 'voice-core')
    if (core) {
      const mat = core.material as THREE.MeshPhysicalMaterial
      if (isSpeaking) {
        mat.color.setHex(0x00ff88)
        core.scale.setScalar(1 + Math.sin(time * 8) * 0.2)
      } else if (isListening) {
        mat.color.setHex(0x00d4ff)
        core.scale.setScalar(1 + Math.sin(time * 4) * 0.1)
      } else {
        mat.color.setHex(0x00d4ff)
        core.scale.setScalar(1)
      }
    }
  })

  if (!isListening && !isSpeaking) return null

  return (
    <group ref={visualizerRef}>
      {/* Central core */}
      <mesh name="voice-core">
        <sphereGeometry args={[0.3, 32, 32]} />
        <meshPhysicalMaterial
          color={isSpeaking ? 0x00ff88 : isListening ? 0x00d4ff : 0x00d4ff}
          transmission={0.5}
          thickness={0.5}
          roughness={0.2}
          metalness={0.1}
        />
      </mesh>

      {/* Waveform bars */}
      <group name="waveform-bars">
        {Array.from({ length: 64 }).map((_, i) => (
          <mesh key={i} userData={{ index: i }}>
            <boxGeometry args={[0.02, 1, 0.02]} />
            <meshPhysicalMaterial
              color={`hsl(${180 + i * 2}, 100%, 50%)`}
              metalness={0.2}
              roughness={0.3}
              transparent
              opacity={0.8}
            />
          </mesh>
        ))}
      </group>

      {/* Outer ring */}
      <mesh>
        <ringGeometry args={[1.5, 1.8, 128]} />
        <meshBasicMaterial
          color={0x00d4ff}
          transparent
          opacity={0.3}
          side={2}
        />
      </mesh>
    </group>
  )
}

export default AudioVisualizer
