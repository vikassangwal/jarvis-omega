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
  const { scene } = useThree()
  const { isSpeaking, isListening } = useVegaStore()
  const { settings } = useSettingsStore()

  const visualizerRef = useMemo(() => {
    const group = new THREE.Group()
    group.name = 'audio-visualizer'

    // Waveform bars
    const barCount = 64
    const barGeometry = new THREE.BoxGeometry(0.02, 1, 0.02)
    const bars: THREE.Mesh[] = []

    for (let i = 0; i < barCount; i++) {
      const material = new THREE.MeshPhysicalMaterial({
        color: new THREE.Color().setHSL(0.55 + (i / 120), 1, 0.5),
        metalness: 0.2,
        roughness: 0.3,
        transparent: true,
        opacity: 0.8,
      })

      const mesh = new THREE.Mesh(
        new THREE.BoxGeometry(0.02, 1, 0.02),
        material
      )
      mesh.position.x = (i - 31.5) * 0.03
      mesh.userData = { baseY: 0, index: i }
      group.add(mesh)
      bars.push(mesh)
    }

    // Circular waveform
    const ringGeometry = new THREE.RingGeometry(1.5, 1.8, 64)
    const ringMaterial = new THREE.MeshBasicMaterial({
      color: 0x00d4ff,
      transparent: true,
      opacity: 0.3,
      side: THREE.DoubleSide,
    })
    const ring = new THREE.Mesh(
      new THREE.RingGeometry(1.5, 1.8, 128),
      ringMaterial
    )
    ring.rotation.x = -Math.PI / 2
    group.add(ring)

    return group
  }, [])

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
  useFrame((state, delta) => {
    const group = visualizerRef.current
    if (!group) return

    const time = state.clock.getElapsedTime()
    const audioData = audioDataRef.current

    // Get bars
    const bars = group.children.filter(obj => obj.userData.index !== undefined)

    bars.forEach((bar, index) => {
      let height = 0.1
      if (visualizerRef.current && visualizerRef.current.audioData) {
        const dataIndex = Math.floor(index / visualizerRef.current.length * visualizerRef.current.audioData.length)
        height = Math.max(0.1, visualizerRef.current.audioData[dataIndex] * 3)
      } else {
        // Idle animation
        height = 0.1 + Math.sin(time * 3 + index * 0.3) * 0.3
      }

      bar.scale.y = THREE.MathUtils.lerp(bar.scale.y, height, 0.3)
      bar.position.y = bar.scale.y / 2
    })

    // Ring pulse
    const ring = group.children.find(obj => obj.geometry instanceof THREE.RingGeometry)
    if (ring) {
      const pulse = 1 + Math.sin(time * 4) * 0.1
      ring.scale.setScalar(1 + Math.sin(time * 2) * 0.05)
      ring.material.opacity = 0.2 + Math.sin(time * 3) * 0.1
    }

    // Speaking/Listening state indicators
    const core = group.children.find(obj => obj.name === 'voice-core')
    if (core) {
      if (isSpeaking) {
        core.material.color.setHex(0x00ff88)
        core.scale.setScalar(1 + Math.sin(time * 8) * 0.2)
      } else if (isListening) {
        core.material.color.setHex(0x00d4ff)
        core.scale.setScalar(1 + Math.sin(time * 4) * 0.1)
      } else {
        core.material.color.setHex(0x00d4ff)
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

// =============================================================================
// EXPORTS
// =============================================================================

__all__ = [
    "AudioVisualizer",
]
