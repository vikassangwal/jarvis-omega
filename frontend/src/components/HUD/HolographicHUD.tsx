/*
JARVIS OMEGA - Holographic HUD
===============================
Main 3D HUD orchestration component that composes all HUD elements.
*/
import * as THREE from 'three'
import { useFrame } from '@react-three/fiber'
import { useMemo } from 'react'
import { AvatarCore } from './AvatarCore'
import { AudioVisualizer } from './AudioVisualizer'
import { ParticleField } from './ParticleField'
import { StatusRings } from './StatusRings'
import { Scanlines } from './Scanlines'
import { HUDGrid } from './HUDGrid'
import { CornerBrackets } from './CornerBrackets'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

export function HolographicHUD() {
  const { hudMode, hudVisible } = useVegaStore()
  useSettingsStore()

  const hudElements = useMemo(() => {
    if (!hudVisible) return []

    const elements = []

    // Always show core elements
    elements.push(<AvatarCore key="avatar" />)
    elements.push(<AudioVisualizer key="audio" />)
    elements.push(<StatusRings key="status-rings" />)

    if (hudMode === 'full') {
      elements.push(<ParticleField key="particles" count={500} />)
      elements.push(<HUDGrid key="grid" />)
      elements.push(<CornerBrackets key="corners" />)
      elements.push(<Scanlines key="scanlines" />)
    }

    return elements
  }, [hudVisible, hudMode])

  // Animation loop for HUD elements
  useFrame((state) => {
    // Global time for shaders
    if (state.clock) {
      // Global time uniform would be set here
    }
  })

  if (!hudVisible) return null

  return (
    <>
      {hudElements}
    </>
  )
}

// HUD Camera rig for orthographic overlay
export function HUDCamera() {
  useMemo(() => {
    const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 1000)
    cam.position.z = 10
    return cam
  }, [])

  useFrame(() => {
    // HUD camera always faces forward
  }, 1)

  return null
}

// HUD Layer for 2D overlay elements
export function HUDLayer({ children }: { children: React.ReactNode }) {
  return (
    <group>
      {children}
    </group>
  )
}
