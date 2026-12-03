import * as THREE from 'three'

/** Project a 3D world-space vector into 2D canvas pixel coordinates. */
export function worldToScreen(vector: THREE.Vector3, camera: THREE.Camera, renderer: THREE.WebGLRenderer) {
  const vector2 = new THREE.Vector2()
  vector.project(camera)
  vector2.x = (vector.x * 0.5 + 0.5) * renderer.domElement.width
  vector2.y = (-(vector.y - 1) * 0.5) * renderer.domElement.height
  return vector2
}

/** Cast a ray into world space from 2D canvas pixel coordinates. */
export function screenToWorld(x: number, y: number, camera: THREE.Camera, renderer: THREE.WebGLRenderer) {
  const mouse = new THREE.Vector2(
    (x / renderer.domElement.width) * 2 - 1,
    -(y / renderer.domElement.height) * 2 + 1
  )
  const ray = new THREE.Raycaster()
  ray.setFromCamera(mouse, camera)
  return ray
}
