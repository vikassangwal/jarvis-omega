import { useFrame } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

export function AvatarCore() {
  const hudMode = useVegaStore((s) => s.hudMode)
  const hudVisible = useVegaStore((s) => s.hudVisible)
  const uiTheme = useVegaStore((s) => s.uiTheme)
  const hologramShape = uiTheme.hologram_shape || 'sphere_rings'
  useSettingsStore()

  const avatarGroup = useMemo(() => {
    const group = new THREE.Group()
    const primaryHex = /^#[0-9a-fA-F]{6}$/.test(uiTheme.primary_color) ? uiTheme.primary_color : '#00d4ff'
    const primaryInt = parseInt(primaryHex.slice(1), 16)

    // Core geometry swaps cleanly between v5 hologram shapes (sphere_rings | arc_reactor | dna_helix | matrix_cube)
    const orbGeometry =
      hologramShape === 'matrix_cube'
        ? new THREE.BoxGeometry(1.15, 1.15, 1.15)
        : hologramShape === 'arc_reactor'
        ? new THREE.TorusGeometry(0.85, 0.16, 20, 64)
        : hologramShape === 'dna_helix'
        ? new THREE.OctahedronGeometry(0.75, 1)
        : new THREE.SphereGeometry(0.8, 64, 64)

    const orbMaterial = new THREE.MeshPhysicalMaterial({
      color: primaryInt,
      metalness: 0.3,
      roughness: 0.1,
      transmission: hologramShape === 'matrix_cube' ? 0.35 : 0.8,
      wireframe: hologramShape === 'matrix_cube',
      thickness: 0.5,
      clearcoat: 1.0,
      clearcoatRoughness: 0.1,
      ior: 1.5,
    })
    const orb = new THREE.Mesh(orbGeometry, orbMaterial)
    orb.name = 'avatar-orb'
    group.add(orb)

    // Inner glow core
    const coreGeometry =
      hologramShape === 'arc_reactor'
        ? new THREE.CylinderGeometry(0.32, 0.32, 0.2, 32)
        : new THREE.SphereGeometry(0.3, 32, 32)
    const coreMaterial = new THREE.MeshBasicMaterial({
      color: primaryInt,
      transparent: true,
      opacity: 0.65,
    })
    const core = new THREE.Mesh(coreGeometry, coreMaterial)
    core.name = 'avatar-core'
    group.add(core)

    // Outer pulse ring
    const ringGeometry = new THREE.RingGeometry(1.2, 1.32, 64)
    const ringMaterial = new THREE.MeshBasicMaterial({
      color: primaryInt,
      transparent: true,
      opacity: 0.35,
      side: THREE.DoubleSide,
    })
    const ring = new THREE.Mesh(ringGeometry, ringMaterial)
    ring.name = 'pulse-ring'
    ring.rotation.x = hologramShape === 'arc_reactor' ? 0 : -Math.PI / 2
    group.add(ring)

    // Particle field / DNA double helix around avatar
    const particlesGeometry = new THREE.BufferGeometry()
    const particleCount = 240
    const positions = new Float32Array(particleCount * 3)
    const sizes = new Float32Array(particleCount)
    const colors = new Float32Array(particleCount * 3)
    const baseColor = new THREE.Color(primaryHex)

    for (let i = 0; i < particleCount; i++) {
      if (hologramShape === 'dna_helix') {
        const strand = i % 2 === 0 ? 0 : Math.PI
        const t = ((Math.floor(i / 2) / (particleCount / 2)) * Math.PI * 5) + strand
        const y = ((Math.floor(i / 2) / (particleCount / 2)) * 2.8) - 1.4
        positions[i * 3] = Math.cos(t) * 0.95
        positions[i * 3 + 1] = y
        positions[i * 3 + 2] = Math.sin(t) * 0.95
      } else if (hologramShape === 'arc_reactor') {
        const angle = (i / particleCount) * Math.PI * 2
        const r = i % 3 === 0 ? 1.45 : i % 3 === 1 ? 1.05 : 0.65
        positions[i * 3] = Math.cos(angle) * r
        positions[i * 3 + 1] = Math.sin(angle) * r
        positions[i * 3 + 2] = (i % 5 - 2) * 0.08
      } else {
        const radius = 1.5 + Math.random() * 1.5
        const theta = Math.random() * Math.PI * 2
        const phi = Math.acos(2 * Math.random() - 1)
        positions[i * 3] = radius * Math.sin(phi) * Math.cos(theta)
        positions[i * 3 + 1] = radius * Math.sin(phi) * Math.sin(theta)
        positions[i * 3 + 2] = radius * Math.cos(phi)
      }

      sizes[i] = Math.random() * 2 + 0.6
      colors[i * 3] = baseColor.r
      colors[i * 3 + 1] = baseColor.g
      colors[i * 3 + 2] = baseColor.b
    }

    particlesGeometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
    particlesGeometry.setAttribute('size', new THREE.BufferAttribute(sizes, 1))
    particlesGeometry.setAttribute('color', new THREE.BufferAttribute(colors, 3))

    const particlesMaterial = new THREE.PointsMaterial({
      size: 2,
      vertexColors: true,
      transparent: true,
      opacity: 0.7,
      sizeAttenuation: true,
    })

    const particles = new THREE.Points(particlesGeometry, particlesMaterial)
    particles.name = 'avatar-particles'
    group.add(particles)

    group.userData = { core, ring, particles, orb, primaryInt }
    return group
  }, [hologramShape, uiTheme.primary_color])

  // Animation
  useFrame((state, delta) => {
    const group = avatarGroup
    if (!group || !hudVisible) return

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

      const modeColors: Record<string, number> = {
        idle: 0x00d4ff,
        listening: 0x00ff88,
        processing: 0xffaa00,
        speaking: 0xff3366,
        interrupted: 0xff0044,
        full: 0x00d4ff,
        compact: 0x00ff88,
        minimal: 0x0099cc,
      }
      const targetColor = modeColors[hudMode] || modeColors.idle
      orb.material.color.lerp(new THREE.Color(targetColor), 0.05)
    }
  })

  if (!hudVisible) return null

  return <primitive object={avatarGroup} />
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