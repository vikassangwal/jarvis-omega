/*
JARVIS OMEGA - Corner Brackets
==============================
Animated corner brackets for HUD framing.
*/
import { useFrame } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

export function CornerBrackets() {
  const { hudMode, hudVisible } = useVegaStore()
  useSettingsStore()

  const bracketsGroup = useMemo(() => {
    const bracketLength = 0.5
    const distance = 1.5

    const corners = [
      { x: -distance, y: distance },      // Top-left
      { x: distance, y: distance },       // Top-right
      { x: -distance, y: -distance },     // Bottom-left
      { x: distance, y: -distance },      // Bottom-right
    ]

    const positions: number[] = []

    corners.forEach((corner) => {
      const { x, y } = corner

      // Horizontal arm
      positions.push(
        x - bracketLength / 2, y, 0,
        x + bracketLength / 2, y, 0,
        x, y - bracketLength / 2, 0,
        x, y + bracketLength / 2, 0
      )
    })

    const geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))

    const material = new THREE.LineBasicMaterial({
      color: 0x00d4ff,
      transparent: true,
      opacity: 0.8,
      linewidth: 2,
    })

    const lines = new THREE.LineSegments(geometry, material)
    lines.name = 'corner-brackets'

    const group = new THREE.Group()
    group.add(lines)
    group.name = 'corner-brackets'

    return group
  }, [])

  // Animation
  useFrame((state) => {
    const brackets = bracketsGroup
    if (!brackets || !hudVisible) return

    const time = state.clock.getElapsedTime()
    const lines = brackets.children[0] as THREE.LineSegments | undefined

    if (lines && lines.material) {
      (lines.material as THREE.LineBasicMaterial).opacity = 0.5 + Math.sin(time * 2) * 0.3
      brackets.rotation.z = Math.sin(time * 0.5) * 0.02
    }
  })

  if (!hudVisible || hudMode !== 'full') return null

  return <primitive object={bracketsGroup} />
}
