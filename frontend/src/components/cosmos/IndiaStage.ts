import * as THREE from "three";
import { type CosmosStage, disposeObjectTree, smoothstep } from "./shared";

/**
 * India overlay stage: self-drawing luminous outline (stylized Survey of India
 * silhouette placeholder ready to swap with official GeoJSON), pulsing radar
 * rings, and animated Bay of Bengal cyclone approach arc.
 */
const INDIA_OUTLINE_XY: [number, number][] = [
  [-0.08, 0.76], [0.06, 0.78], [0.16, 0.71], [0.22, 0.62],
  [0.14, 0.52], [0.24, 0.44], [0.36, 0.36], [0.56, 0.32],
  [0.64, 0.24], [0.54, 0.14], [0.46, 0.16], [0.4, 0.08],
  [0.34, -0.02], [0.26, -0.18], [0.12, -0.38], [0.04, -0.58],
  [-0.02, -0.68], [-0.1, -0.54], [-0.18, -0.32], [-0.24, -0.1],
  [-0.36, 0.02], [-0.46, 0.12], [-0.34, 0.2], [-0.32, 0.32],
  [-0.22, 0.44], [-0.18, 0.58], [-0.14, 0.68], [-0.08, 0.76],
];

export class IndiaStage implements CosmosStage {
  readonly id = "india";
  readonly group = new THREE.Group();

  private outlineGeo: THREE.BufferGeometry;
  private outlineMat: THREE.LineBasicMaterial;
  private trackLineMat: THREE.LineBasicMaterial;
  private radarRings: THREE.Mesh[] = [];
  private cycloneMarker: THREE.Mesh;
  private cycloneCurve: THREE.CatmullRomCurve3;

  constructor() {
    // 1. Self-drawing India boundary polyline
    const pts = INDIA_OUTLINE_XY.map(([x, y]) => new THREE.Vector3(x * 1.15, y * 1.15, 0.02));
    this.outlineGeo = new THREE.BufferGeometry().setFromPoints(pts);
    this.outlineMat = new THREE.LineBasicMaterial({
      color: "#38bdf8",
      transparent: true,
      opacity: 0,
      depthWrite: false,
    });
    const outline = new THREE.Line(this.outlineGeo, this.outlineMat);
    outline.renderOrder = 5;
    this.group.add(outline);

    // 2. Pulsing concentric radar rings centered over Andhra Pradesh coast
    for (let i = 0; i < 3; i += 1) {
      const ringGeo = new THREE.RingGeometry(0.18, 0.195, 64);
      const ringMat = new THREE.MeshBasicMaterial({
        color: i === 0 ? "#38bdf8" : "#0ea5e9",
        transparent: true,
        opacity: 0,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      const ring = new THREE.Mesh(ringGeo, ringMat);
      ring.position.set(0.12, -0.22, 0.025);
      ring.renderOrder = 4;
      this.radarRings.push(ring);
      this.group.add(ring);
    }

    // 3. Animated Bay of Bengal cyclone approach path
    this.cycloneCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0.68, -0.44, 0.03),
      new THREE.Vector3(0.54, -0.34, 0.03),
      new THREE.Vector3(0.36, -0.26, 0.03),
      new THREE.Vector3(0.16, -0.21, 0.03),
    ]);
    const trackGeo = new THREE.BufferGeometry().setFromPoints(this.cycloneCurve.getPoints(48));
    this.trackLineMat = new THREE.LineBasicMaterial({
      color: "#fb923c",
      transparent: true,
      opacity: 0,
      depthWrite: false,
    });
    this.group.add(new THREE.Line(trackGeo, this.trackLineMat));

    this.cycloneMarker = new THREE.Mesh(
      new THREE.RingGeometry(0.032, 0.062, 32),
      new THREE.MeshBasicMaterial({
        color: "#ff6b35",
        transparent: true,
        opacity: 0,
        side: THREE.DoubleSide,
        depthWrite: false,
      })
    );
    this.cycloneMarker.renderOrder = 6;
    this.group.add(this.cycloneMarker);

    // Position gently in front of the Earth globe when India faces camera
    this.group.position.set(0.06, 0.04, 1.06);
  }

  update(time: number, _dt: number, progress: number, weight: number, _speed: number): void {
    this.group.visible = weight > 0.005;
    if (!this.group.visible) return;

    const drawT = smoothstep(0.56, 0.71, progress);
    this.outlineGeo.setDrawRange(0, Math.max(2, Math.floor(drawT * INDIA_OUTLINE_XY.length)));
    this.outlineMat.opacity = 0.72 * weight;
    this.trackLineMat.opacity = 0.78 * weight * smoothstep(0.58, 0.7, progress);

    // Concentric expanding radar pulses
    this.radarRings.forEach((ring, idx) => {
      const phase = (time * 0.42 + idx / this.radarRings.length) % 1;
      ring.scale.setScalar(0.4 + phase * 2.2);
      (ring.material as THREE.MeshBasicMaterial).opacity = (1 - phase) * 0.55 * weight;
    });

    // Moving cyclone eye marker along track
    const cycT = (time * 0.18) % 1;
    const pos = this.cycloneCurve.getPoint(cycT);
    this.cycloneMarker.position.copy(pos);
    this.cycloneMarker.rotation.z = time * 2.6; // anticlockwise swirl
    (this.cycloneMarker.material as THREE.MeshBasicMaterial).opacity = 0.92 * weight;
  }

  dispose(): void {
    disposeObjectTree(this.group);
  }
}
