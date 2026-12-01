/*
JARVIS OMEGA - HUD Grid
=======================
Perspective grid floor with glow lines for spatial reference.
*/
import { useFrame, useThree } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { useVegaStore } from '@stores/vegaStore'
import { useSettingsStore } from '@stores/settingsStore'

export function HUDGrid() {
  const { hudMode, hudVisible } = useVegaStore()
  useSettingsStore()

  const gridGroup = useMemo(() => {
    // Main grid
    const gridSize = 50
    const divisions = 50
    const gridHelper = new THREE.GridHelper(gridSize, divisions, 0x00d4ff, 0x003366)
    gridHelper.material.transparent = true
    gridHelper.material.opacity = 0.15
    gridHelper.position.y = -2.5
    gridHelper.name = 'main-grid'

    // Sub-grid for detail
    const subGridHelper = new THREE.GridHelper(gridSize, divisions * 5, 0x00ffff, 0x001133)
    subGridHelper.material.transparent = true
    subGridHelper.material.opacity = 0.05
    subGridHelper.position.y = -2.5
    subGridHelper.name = 'sub-grid'

    // Axis lines
    const axisGroup = new THREE.Group()

    // X axis (red)
    const xAxis = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(0, 0, 0),
        new THREE.Vector3(25, 0, 0)
      ]),
      new THREE.LineBasicMaterial({ color: 0xff3366, transparent: true, opacity: 0.5 })
    )
    xAxis.name = 'x-axis'

    // Y axis (green)
    const yAxis = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(0, 0, 0),
        new THREE.Vector3(0, 25, 0)
      ]),
      new THREE.LineBasicMaterial({ color: 0x00ff88, transparent: true, opacity: 0.5 })
    )
    yAxis.name = 'y-axis'

    // Z axis (blue)
    const zAxis = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(0, 0, 0),
        new THREE.Vector3(0, 0, 25)
      ]),
      new THREE.LineBasicMaterial({ color: 0x0088ff, transparent: true, opacity: 0.5 })
    )
    zAxis.name = 'z-axis'

    axisGroup.add(xAxis, yAxis, zAxis)

    const group = new THREE.Group()
    group.name = 'hud-grid'
    group.add(gridHelper, subGridHelper, axisGroup)
    group.position.y = -2.5

    return group
  }, [])

  // Animation
  useFrame((state) => {
    const grid = gridGroup
    if (!grid || !hudVisible || hudMode !== 'full') return

    const time = state.clock.getElapsedTime()

    // Subtle grid pulse
    const mainGrid = grid.children[0] as THREE.GridHelper | undefined
    if (mainGrid && mainGrid.material) {
      ;(mainGrid.material as THREE.Material).opacity = 0.1 + Math.sin(time * 2) * 0.05
    }

    const subGrid = grid.children[1] as THREE.GridHelper | undefined
    if (subGrid && subGrid.material) {
      ;(subGrid.material as THREE.Material).opacity = 0.03 + Math.sin(time * 3) * 0.02
    }

    // Axis pulse
    const axisGroup = grid.children[2]
    if (axisGroup) {
      axisGroup.children.forEach((axis, i) => {
        const line = axis as THREE.Line
        if (line.material) {
          ;(line.material as THREE.Material).opacity = 0.3 + Math.sin(time * 4 + i) * 0.2
        }
      })
    }
  })

  if (!hudVisible || hudMode !== 'full') return null

  return <primitive object={gridGroup} />
}
