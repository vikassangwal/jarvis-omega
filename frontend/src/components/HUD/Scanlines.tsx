/*
JARVIS OMEGA - Scanlines Effect
===============================
CRT-style scanline overlay for retro-futuristic HUD aesthetic.
*/
import { useFrame, useThree } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

export function Scanlines() {
  const { scene } = useThree()
  const { hudMode, hudVisible } = useVegaStore()
  const { settings } = useSettingsStore()

  const scanlinesRef = useMemo(() => {
    // Create scanline geometry - horizontal lines
    const lineCount = 540 // 1080p / 2
    const positions = new Float32Array(lineCount * 6) // 2 vertices per line * 3 coords
    const opacities = new Float32Array(lineCount)

    for (let i = 0; i < lineCount; i++) {
      const y = -1 + (i / lineCount) * 2 // -1 to 1
      const y1 = y - 1 / 1080
      const y2 = y

      // Each line: 2 vertices * 3 coords
      positions[i * 6] = -1
      positions[i * 6 + 1] = y1
      positions[i * 6 + 2] = 0

      positions[i * 6 + 3] = 1
      positions[i * 6 + 4] = y2
      positions[i * 6 + 5] = 0

      opacities[i] = Math.random() * 0.05 + 0.01
    }

    const geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
    geometry.setAttribute('opacity', new THREE.BufferAttribute(opacities, 1))

    const material = new THREE.LineBasicMaterial({
      color: 0x00d4ff,
      transparent: true,
      opacity: 0.03,
      depthWrite: false,
      depthTest: false,
    })

    const lines = new THREE.LineSegments(geometry, material)
    lines.renderOrder = 999 // Render on top
    lines.position.z = 100 // In front of everything

    const group = new THREE.Group()
    group.add(lines)
    group.name = 'scanlines'

    return group
  }, [])

  // Animation
  useFrame((state, delta) => {
    const scanlines = scanlinesRef.current
    if (!scanlines || !hudVisible) return

    const time = state.clock.getElapsedTime()
    const lines = scanlines.children[0]
    if (!lines) return

    const positions = lines.geometry.attributes.position.array
    const opacities = lines.geometry.attributes.opacity.array

    // Scrolling scanlines
    const scrollSpeed = 0.3
    const lineHeight = 2 / 540

    for (let i = 0; i < 540; i++) {
      const y1 = positions[i * 6 + 1]
      const y2 = positions[i * 6 + 4]

      let newY1 = (positions[i * 6 + 1] - delta * 0.5) % 2 - 1
      let newY2 = (positions[i * 6 + 4] - delta * 0.5) % 2 - 1

      if (newY1 < -1) newY1 += 2
      if (newY2 < -1) newY2 += 2

      positions[i * 6 + 1] = newY1
      positions[i * 6 + 4] = newY2

      // Pulse opacity based on HUD mode
      const baseOpacity = hudMode === 'full' ? 0.03 : 0.01
      opacities[i] = baseOpacity + Math.sin(time * 2 + i * 0.1) * 0.01
    }

    lines.geometry.attributes.position.needsUpdate = true
    lines.geometry.attributes.opacity.needsUpdate = true
  }, [])

  if (!hudVisible) return null

  return (
    <group ref={scanlinesRef}>
      <lineSegments ref={linesRef} />
    </group>
  )
}

// Alternative: Shader-based scanlines for better performance
export function ScanlinesShader() {
  const { scene } = useThree()
  const { hudVisible, hudMode } = useVegaStore()

  const scanlineMaterial = useMemo(() => {
    return new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uResolution: { value: new THREE.Vector2(1920, 1080) },
        uIntensity: { value: 0.03 },
        uColor: { value: new THREE.Color(0x00d4ff) },
        uScrollSpeed: { value: 0.3 },
      },
      vertexShader: `
        varying vec2 vUv;
        void main() {
          vUv = uv;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        uniform float uTime;
        uniform vec2 uResolution;
        uniform float uIntensity;
        uniform vec3 uColor;
        uniform float uScrollSpeed;

        void main() {
          float y = gl_FragCoord.y / uResolution.y;
          float scanline = fract(y * 540.0 + uTime * uScrollSpeed);
          float line = step(0.5, scanline) * uIntensity;
          vec3 color = uColor * line;
          float alpha = line * 0.5;
          gl_FragColor = vec4(color, alpha);
        }
      `,
      transparent: true,
      depthWrite: false,
      depthTest: false,
    })
  }, [])

  const quadRef = useMemo(() => {
    const geometry = new THREE.PlaneGeometry(2, 2)
    const mesh = new THREE.Mesh(geometry, scanlineMaterial)
    mesh.renderOrder = 999
    mesh.position.z = 100
    return mesh
  }, [])

  useFrame((state, delta) => {
    if (!hudVisible) return
    scanlineMaterial.uniforms.uTime.value = state.clock.getElapsedTime()
    scanlineMaterial.uniforms.uIntensity.value = hudMode === 'full' ? 0.05 : 0.02
  }, [])

  if (!hudVisible) return null

  return <mesh ref={quadRef} />
}
