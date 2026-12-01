/*
JARVIS OMEGA - Particle Field
=============================
Ambient particle system for HUD atmosphere.
*/
import { useFrame, useThree } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import * as THREE from 'three'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

export function ParticleField({ count = 500 }: { count?: number }) {
  const { hudMode, hudVisible } = useVegaStore()
  useSettingsStore()

  const particlePoints = useMemo(() => {
    const positions = new Float32Array(count * 3)
    const sizes = new Float32Array(count)
    const colors = new Float32Array(count * 3)
    const alphas = new Float32Array(count)
    const velocities = new Float32Array(count * 3)

    for (let i = 0; i < count; i++) {
      // Spherical distribution
      const radius = 2 + Math.random() * 3
      const theta = Math.random() * Math.PI * 2
      const phi = Math.acos(2 * Math.random() - 1)

      const x = radius * Math.sin(phi) * Math.cos(theta)
      const y = radius * Math.sin(phi) * Math.sin(theta)
      const z = radius * Math.cos(phi)

      positions[i * 3] = x
      positions[i * 3 + 1] = y
      positions[i * 3 + 2] = z

      // Velocity for subtle movement
      velocities[i * 3] = (Math.random() - 0.5) * 0.0005
      velocities[i * 3 + 1] = (Math.random() - 0.5) * 0.0005
      velocities[i * 3 + 2] = (Math.random() - 0.5) * 0.0005

      // Size variation
      sizes[i] = Math.random() * 2 + 0.5

      // Color - cyan/gold gradient
      const hue = 0.55 + Math.random() * 0.1
      const color = new THREE.Color().setHSL(hue, 1, 0.5 + Math.random() * 0.3)
      colors[i * 3] = color.r
      colors[i * 3 + 1] = color.g
      colors[i * 3 + 2] = color.b

      alphas[i] = 0.3 + Math.random() * 0.4
    }

    const geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
    geometry.setAttribute('size', new THREE.BufferAttribute(sizes, 1))
    geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3))
    geometry.setAttribute('alpha', new THREE.BufferAttribute(alphas, 1))
    geometry.setAttribute('velocity', new THREE.BufferAttribute(velocities, 3))

    const material = new THREE.PointsMaterial({
      size: 1,
      vertexColors: true,
      transparent: true,
      opacity: 1,
      sizeAttenuation: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    })

    const points = new THREE.Points(geometry, material)
    points.name = 'particle-field'
    return points
  }, [count])

  useFrame((state, delta) => {
    const particles = particlePoints
    if (!particles || !hudVisible) return

    const positions = particles.geometry.attributes.position.array as Float32Array
    const velocities = particles.geometry.attributes.velocity.array as Float32Array
    const alphas = particles.geometry.attributes.alpha.array as Float32Array
    void state.clock.getElapsedTime()

    for (let i = 0; i < count; i++) {
      const i3 = i * 3

      // Update position
      positions[i3] += velocities[i3] * delta * 60
      positions[i3 + 1] += velocities[i3 + 1] * delta * 60
      positions[i3 + 2] += velocities[i3 + 2] * delta * 60

      // Boundary wrap - keep particles in sphere
      const x = positions[i3]
      const y = positions[i3 + 1]
      const z = positions[i3 + 2]
      const dist = Math.sqrt(x * x + y * y + z * z)

      if (dist > 5) {
        // Respawn near center with new velocity
        const radius = 0.5 + Math.random() * 1
        const theta = Math.random() * Math.PI * 2
        const phi = Math.acos(2 * Math.random() - 1)

        positions[i3] = radius * Math.sin(phi) * Math.cos(theta)
        positions[i3 + 1] = radius * Math.sin(phi) * Math.sin(theta)
        positions[i3 + 2] = radius * Math.cos(phi)

        velocities[i3] = (Math.random() - 0.5) * 0.0005
        velocities[i3 + 1] = (Math.random() - 0.5) * 0.0005
        velocities[i3 + 2] = (Math.random() - 0.5) * 0.0005
      }

      // Pulse alpha based on HUD mode
      if (hudMode === 'full') {
        alphas[i] = Math.min(1, alphas[i] + delta * 2)
      } else {
        alphas[i] = Math.max(0, alphas[i] - delta)
      }
    }

    particles.geometry.attributes.position.needsUpdate = true
    particles.geometry.attributes.alpha.needsUpdate = true
  })

  if (!hudVisible) return null

  return <primitive object={particlePoints} />
}
