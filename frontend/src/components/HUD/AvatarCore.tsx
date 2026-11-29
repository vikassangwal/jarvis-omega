import { useFrame, useThree } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

export function AvatarCore() {
  const { scene, camera } = useThree()
  const { hudMode } = useVegaStore()
  const { settings } = useSettingsStore()

  const avatarRef = useMemo(() => {
    const group = new THREE.Group()

    // Core orb
    const orbGeometry = new THREE.SphereGeometry(0.8, 64, 64)
    const orbMaterial = new THREE.MeshPhysicalMaterial({
      color: 0x00d4ff,
      metalness: 0.3,
      roughness: 0.1,
      transmission: 0.8,
      thickness: 0.5,
      clearcoat: 1.0,
      clearcoatRoughness: 0.1,
      ior: 1.5,
    })
    const orb = new THREE.Mesh(orbGeometry, orbMaterial)
    orb.name = 'avatar-orb'
    group.add(orb)

    // Inner glow core
    const coreGeometry = new THREE.SphereGeometry(0.3, 32, 32)
    const coreMaterial = new THREE.MeshBasicMaterial({
      color: 0x00ffff,
      transparent: true,
      opacity: 0.6,
    })
    const core = new THREE.Mesh(coreGeometry, coreMaterial)
    core.name = 'avatar-core'
    group.add(core)

    // Outer pulse ring
    const ringGeometry = new THREE.RingGeometry(1.2, 1.3, 64)
    const ringMaterial = new THREE.MeshBasicMaterial({
      color: 0x00d4ff,
      transparent: true,
      opacity: 0.3,
      side: THREE.DoubleSide,
    })
    const ring = new THREE.Mesh(ringGeometry, ringMaterial)
    ring.name = 'pulse-ring'
    ring.rotation.x = -Math.PI / 2
    group.add(ring)

    // Particle field around avatar
    const particlesGeometry = new THREE.BufferGeometry()
    const particleCount = 200
    const positions = new Float32Array(particleCount * 3)
    const sizes = new Float32Array(particleCount)
    const colors = new Float32Array(particleCount * 3)

    for (let i = 0; i < particleCount; i++) {
      const radius = 1.5 + Math.random() * 1.5
      const theta = Math.random() * Math.PI * 2
      const phi = Math.acos(2 * Math.random() - 1)

      positions[i * 3] = radius * Math.sin(phi) * Math.cos(theta)
      positions[i * 3 + 1] = radius * Math.sin(phi) * Math.sin(theta)
      positions[i * 3 + 2] = radius * Math.cos(phi)

      sizes[i] = Math.random() * 2 + 0.5

      const color = new THREE.Color()
      color.setHSL(0.55 + Math.random() * 0.1, 1.0, 0.6 + Math.random() * 0.2)
      colors[i * 3] = color.r
      colors[i * 3 + 1] = color.g
      colors[i * 3 + 2] = color.b
    }

    particlesGeometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
    particlesGeometry.setAttribute('size', new THREE.BufferAttribute(sizes, 1))
    particlesGeometry.setAttribute('color', new THREE.BufferAttribute(colors, 3))

    const particlesMaterial = new THREE.PointsMaterial({
      size: 2,
      vertexColors: true,
      transparent: true,
      opacity: 0.6,
      sizeAttenuation: true,
    })

    const particles = new THREE.Points(particlesGeometry, particlesMaterial)
    particles.name = 'avatar-particles'
    group.add(particles)

    // Store references for animation
    group.userData = { core, ring, particles, orb }

    return group
  }, [])

  // Animation
  useFrame((state, delta) => {
    const group = avatarRef.current
    if (!group) return

    const time = state.clock.getElapsedTime()
    const { core, ring, particles, orb } = group.userData

    // Core pulse
    if (core) {
      const pulseScale = 1 + Math.sin(time * 3) * 0.1
      core.scale.setScalar(pulseScale)
      core.material.opacity = 0.4 + Math.sin(time * 4) * 0.2
    }

    // Ring rotation and pulse
    if (ring) {
      ring.rotation.z += delta * 0.3
      const pulseScale = 1 + Math.sin(time * 2) * 0.15
      ring.scale.setScalar(pulseScale)
      ring.material.opacity = 0.2 + Math.sin(time * 1.5) * 0.15
    }

    // Particle rotation and float
    if (particles) {
      particles.rotation.y += delta * 0.02
      particles.rotation.x += delta * 0.01

      const positions = particles.geometry.attributes.position.array
      const time = state.clock.getElapsedTime()
      for (let i = 0; i < particles.geometry.attributes.position.count; i++) {
        const i3 = i * 3
        positions[i3 + 1] += Math.sin(time * 2 + i) * 0.001
      }
      particles.geometry.attributes.position.needsUpdate = true
    }

    // Orb subtle rotation
    if (orb) {
      orb.rotation.y += delta * 0.05
      orb.rotation.x += delta * 0.02
    }

    // State-based color changes
    const { hudMode } = useVegaStore()
    if (orb) {
      const colors = {
        idle: 0x00d4ff,
        listening: 0x00ff88,
        processing: 0xffaa00,
        speaking: 0xff3366,
        interrupted: 0xff0044,
      }
      const targetColor = colors[hudMode] || colors.idle
      orb.material.color.lerp(new THREE.Color(targetColor), 0.05)
    }
  })

  if (!hudVisible) return null

  return (
    <group ref={avatarRef}>
      <AvatarCore />
    </group>
  )
}

// HUD Camera rig for orthographic overlay
export function HUDCamera() {
  const { camera } = useThree()

  const hudCamera = useMemo(() => {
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

// Utility: World to screen coordinates
export function worldToScreen(vector: THREE.Vector3, camera: THREE.Camera, renderer: THREE.WebGLRenderer) {
  const vector2 = new THREE.Vector2()
  vector.project(camera)
  vector2.x = (vector.x * 0.5 + 0.5) * renderer.domElement.width
  vector2.y = (-(vector.y - 1) * 0.5) * renderer.domElement.height
  return vector2
}

// Utility: Screen to world coordinates
export function screenToWorld(x: number, y: number, camera: THREE.Camera, renderer: THREE.WebGLRenderer) {
  const mouse = new THREE.Vector2(
    (x / renderer.domElement.width) * 2 - 1,
    -(y / renderer.domElement.height) * 2 + 1
  )
  const ray = new THREE.Raycaster()
  ray.setFromCamera(mouse, camera)
  return ray
}