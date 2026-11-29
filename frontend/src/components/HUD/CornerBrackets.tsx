/*
JARVIS OMEGA - Corner Brackets
==============================
Animated corner brackets for HUD framing.
*/
import { useFrame, useThree } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

export function CornerBrackets() {
  const { scene } = useThree()
  const { hudMode, hudVisible } = useVegaStore()
  const { settings } = useSettingsStore()

  const bracketsRef = useMemo(() => {
    const bracketSize = 0.3
    const bracketThickness = 0.02
    const bracketLength = 0.5
    const distance = 1.5

    const corners = [
      { x: -distance, y: distance, rotation: 0 },      // Top-left
      { x: distance, y: distance, rotation: -Math.PI / 2 },  // Top-right
      { x: -distance, y: -distance, rotation: Math.PI / 2 }, // Bottom-left
      { x: distance, y: -distance, rotation: Math.PI },      // Bottom-right
    ]

    const positions: number[] = []

    corners.forEach((corner, i) => {
      const { x, y, rotation } = corner
      const cos = Math.cos(rotation)
      const sin = Math.sin(rotation)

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
  useFrame((state, delta) => {
    const brackets = bracketsRef.current
    if (!brackets || !hudVisible) return

    const time = state.clock.getElapsedTime()
    const lines = brackets.children[0]

    if (lines && lines.material) {
      // Pulse opacity
      lines.material.opacity = 0.5 + Math.sin(time * 2) * 0.3

      // Rotate subtly
      const bracketGroup = bracketsRef.current
      bracketGroup.rotation.z = Math.sin(time * 0.5) * 0.02
    }
  }, [])

  if (!hudVisible || hudMode !== 'full') return null

  return <group ref={bracketsRef} />
}
