/*
JARVIS OMEGA - Status Rings
============================
Animated status rings showing system health, agent activity, and network status.
*/
import { useFrame, useThree } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

interface StatusRingData {
  label: string
  value: number
  max: number
  color: number
  position: [number, number, number]
  radius: number
}

export function StatusRings() {
  const { systemMetrics, hudVisible } = useVegaStore()
  useSettingsStore()

  const ringData = useMemo((): StatusRingData[] => [
    {
      label: 'CPU',
      value: 0,
      max: 100,
      color: 0x00d4ff,
      position: [-2.5, 2, 0],
      radius: 0.5,
    },
    {
      label: 'RAM',
      value: 0,
      max: 100,
      color: 0x00ff88,
      position: [0, 2, 0],
      radius: 0.5,
    },
    {
      label: 'GPU',
      value: 0,
      max: 100,
      color: 0xffaa00,
      position: [2.5, 2, 0],
      radius: 0.5,
    },
    {
      label: 'NET',
      value: 0,
      max: 100,
      color: 0xff3366,
      position: [-2.5, 1, 0],
      radius: 0.4,
    },
    {
      label: 'DISK',
      value: 0,
      max: 100,
      color: 0xffaa00,
      position: [0, 1, 0],
      radius: 0.4,
    },
    {
      label: 'BAT',
      value: 0,
      max: 100,
      color: 0x00ff88,
      position: [2.5, 1, 0],
      radius: 0.4,
    },
  ], [])

  const ringsGroup = useMemo(() => {
    const group = new THREE.Group()
    group.name = 'status-rings'

    ringData.forEach((data, index) => {
      const ringGroup = new THREE.Group()
      ringGroup.position.set(...data.position)
      group.add(ringGroup)

      // Background ring
      const bgGeometry = new THREE.RingGeometry(
        data.radius - 0.05,
        data.radius,
        64
      )
      const bgMaterial = new THREE.MeshBasicMaterial({
        color: 0x1a1a2e,
        transparent: true,
        opacity: 0.3,
        side: THREE.DoubleSide,
      })
      const bgRing = new THREE.Mesh(bgGeometry, bgMaterial)
      bgRing.rotation.x = -Math.PI / 2
      ringGroup.add(bgRing)

      // Progress ring
      const progressGeometry = new THREE.RingGeometry(
        data.radius - 0.05,
        data.radius,
        64,
        1,
        0,
        Math.PI * 2
      )
      const progressMaterial = new THREE.MeshBasicMaterial({
        color: data.color,
        transparent: true,
        opacity: 0.8,
        side: THREE.DoubleSide,
      })
      const progressRing = new THREE.Mesh(progressGeometry, progressMaterial)
      progressRing.rotation.x = -Math.PI / 2
      progressRing.name = `progress-ring-${ringData[index].label}`
      ringGroup.add(progressRing)

      // Label
      const labelTexture = createLabelTexture(ringData[index].label)
      const labelMaterial = new THREE.SpriteMaterial({
        map: labelTexture,
        transparent: true,
        depthTest: false,
      })
      const labelSprite = new THREE.Sprite(labelMaterial)
      labelSprite.position.set(0, -data.radius - 0.15, 0)
      labelSprite.scale.set(0.5, 0.2, 1)
      ringGroup.add(labelSprite)

      // Value text
      const valueTexture = createValueTexture('0%')
      const valueMaterial = new THREE.SpriteMaterial({
        map: valueTexture,
        transparent: true,
        depthTest: false,
      })
      const valueSprite = new THREE.Sprite(valueMaterial)
      valueSprite.position.set(0, data.radius + 0.15, 0)
      valueSprite.scale.set(0.4, 0.15, 1)
      valueSprite.name = `value-sprite-${ringData[index].label}`
      ringGroup.add(valueSprite)

      group.add(ringGroup)
    })

    return group
  }, [])

  // Update ring progress based on system metrics
  useFrame(() => {
    if (!ringsGroup || !hudVisible) return

    const metrics = systemMetrics

    ringData.forEach((data, index) => {
      let value = 0
      switch (ringData[index].label) {
        case 'CPU':
          value = systemMetrics?.cpu_percent || 0
          break
        case 'RAM':
          value = systemMetrics?.memory_percent || 0
          break
        case 'GPU':
          value = systemMetrics?.gpu_percent || 0
          break
        case 'NET':
          value = Math.min(100, (systemMetrics?.net_bytes_sent || 0) / 1024 / 1024 * 10)
          break
        case 'DISK':
          value = systemMetrics?.disk_percent || 0
          break
        case 'BAT':
          value = systemMetrics?.battery_percent || 0
          break
      }

      const ring = ringsGroup.children[index]
      if (ring) {
        const rounded = Math.round(value)
        if (ring.userData.lastRounded === rounded) return
        ring.userData.lastRounded = rounded

        const progressRing = ring.getObjectByName(`progress-ring-${ringData[index].label}`) as THREE.Mesh | undefined
        const valueSprite = ring.getObjectByName(`value-sprite-${ringData[index].label}`) as THREE.Sprite | undefined

        if (progressRing) {
          const targetAngle = (Math.max(0, Math.min(100, value)) / ringData[index].max) * Math.PI * 2
          progressRing.geometry.dispose()
          progressRing.geometry = new THREE.RingGeometry(
            ringData[index].radius - 0.05,
            ringData[index].radius,
            64,
            1,
            0,
            targetAngle
          )
        }

        if (valueSprite && valueSprite.material) {
          const mat = valueSprite.material as THREE.SpriteMaterial
          mat.map?.dispose()
          const canvas = document.createElement('canvas')
          canvas.width = 128
          canvas.height = 64
          const ctx = canvas.getContext('2d')!
          ctx.fillStyle = '#00d4ff'
          ctx.font = 'bold 24px Orbitron, monospace'
          ctx.textAlign = 'center'
          ctx.fillText(`${rounded}%`, 64, 40)

          const texture = new THREE.CanvasTexture(canvas)
          texture.needsUpdate = true
          mat.map = texture
          mat.needsUpdate = true
        }
      }
    })
  })

  if (!hudVisible) return null

  return <primitive object={ringsGroup} />
}

function createLabelTexture(text: string): THREE.Texture {
  const canvas = document.createElement('canvas')
  canvas.width = 128
  canvas.height = 32
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#00d4ff'
  ctx.font = 'bold 14px Orbitron, monospace'
  ctx.textAlign = 'center'
  ctx.fillText(text, 64, 20)
  const texture = new THREE.CanvasTexture(canvas)
  texture.needsUpdate = true
  return texture
}

function createValueTexture(text: string): THREE.Texture {
  const canvas = document.createElement('canvas')
  canvas.width = 128
  canvas.height = 64
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#00d4ff'
  ctx.font = 'bold 24px Orbitron, monospace'
  ctx.textAlign = 'center'
  ctx.fillText(text, 64, 40)
  const texture = new THREE.CanvasTexture(canvas)
  texture.needsUpdate = true
  return texture
}
