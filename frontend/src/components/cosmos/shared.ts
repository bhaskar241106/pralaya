import * as THREE from "three";

export const DEG2RAD = Math.PI / 180;

/** Consistent sun direction used across Solar System, Earth, India, and Andhra stages. */
export const SUN_DIRECTION = new THREE.Vector3(0.52, 0.32, 0.79).normalize();

/** Core Andhra Pradesh & India reference coordinates. */
export const GEO = {
  indiaCenter: { lat: 21.1458, lon: 79.0882 },
  apCenter: { lat: 16.5062, lon: 80.648 },
  vijayawada: { lat: 16.5062, lon: 80.648, label: "Vijayawada / Amaravati" },
  visakhapatnam: { lat: 17.7105, lon: 83.3168, label: "Visakhapatnam" },
  kakinada: { lat: 16.9522, lon: 82.2485, label: "Kakinada" },
  bayOfBengalCyclone: { lat: 15.8, lon: 85.4 },
} as const;

/** Globe-local unit vector for (lat, lon), +Y = North Pole. */
export function latLonToVec3(
  lat: number,
  lon: number,
  radius = 1,
  out = new THREE.Vector3()
): THREE.Vector3 {
  const phi = lat * DEG2RAD;
  const lambda = lon * DEG2RAD;
  return out
    .set(
      Math.cos(phi) * Math.cos(lambda),
      Math.sin(phi),
      -Math.cos(phi) * Math.sin(lambda)
    )
    .multiplyScalar(radius);
}

/** Quaternion rotating a globe so (lat, lon) faces +Z with North pointing +Y. */
export function orientationForLatLon(lat: number, lon: number): THREE.Quaternion {
  const up = latLonToVec3(lat, lon, 1).normalize();
  const east = new THREE.Vector3(-Math.sin(lon * DEG2RAD), 0, -Math.cos(lon * DEG2RAD)).normalize();
  const north = new THREE.Vector3().crossVectors(up, east).normalize();
  return new THREE.Quaternion().setFromRotationMatrix(
    new THREE.Matrix4().makeBasis(east, north, up).transpose()
  );
}

/** Smooth cubic Hermite interpolation (0..1). */
export function smoothstep(edge0: number, edge1: number, x: number): number {
  const t = THREE.MathUtils.clamp((x - edge0) / (edge1 - edge0 || 1e-6), 0, 1);
  return t * t * (3 - 2 * t);
}

/** Compute smooth cross-fade weight for a stage with overlap transitions. */
export function stageFade(
  progress: number,
  start: number,
  end: number,
  fadeIn = 0.04,
  fadeOut = 0.04
): number {
  const inW = start <= 0 ? 1 : smoothstep(start - fadeIn, start + fadeIn * 0.5, progress);
  const outW = end >= 1 ? 1 : 1 - smoothstep(end - fadeOut * 0.5, end + fadeOut, progress);
  return THREE.MathUtils.clamp(inW * outW, 0, 1);
}

/** Frame-rate independent exponential damping. */
export function damp(current: number, target: number, lambda: number, dt: number): number {
  return THREE.MathUtils.lerp(current, target, 1 - Math.exp(-lambda * dt));
}

export function isMobileViewport(): boolean {
  if (typeof window === "undefined") return false;
  return window.innerWidth < 860 || window.matchMedia("(pointer: coarse)").matches;
}

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined") return false;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function detectWebGL(): boolean {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl"))
    );
  } catch {
    return false;
  }
}

export function disposeObjectTree(root: THREE.Object3D): void {
  root.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    if (mesh.geometry) {
      mesh.geometry.dispose();
    }
    const mat = mesh.material as THREE.Material | THREE.Material[] | undefined;
    if (Array.isArray(mat)) {
      mat.forEach((m) => m.dispose());
    } else if (mat) {
      mat.dispose();
    }
  });
}

export interface CosmosStage {
  readonly id: string;
  readonly group: THREE.Group;
  update(time: number, dt: number, progress: number, weight: number, speed: number): void;
  setFocus?(lat: number, lon: number): void;
  dispose(): void;
}
