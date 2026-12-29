import * as THREE from "three";
import { smoothstep, stageFade } from "./shared";

export type CosmosChapterId =
  | "galaxy"
  | "solar"
  | "earth"
  | "india"
  | "andhra"
  | "deploy";

export interface CosmosChapter {
  id: CosmosChapterId;
  index: string;
  label: string;
  shortLabel: string;
  start: number;
  end: number;
  /** Progress value where the chapter card sits squarely in view. */
  holdProgress: number;
}

/**
 * Single source of truth for every scroll progress range and camera pacing hold.
 * Edit these numbers to tune the exact timing of the unbroken zoom shot.
 */
export const COSMOS_OVERLAP = 0.04;

export const COSMOS_CHAPTERS: CosmosChapter[] = [
  {
    id: "galaxy",
    index: "01",
    label: "Galaxy",
    shortLabel: "Milky Way",
    start: 0.0,
    end: 0.18,
    holdProgress: 0.0,
  },
  {
    id: "solar",
    index: "02",
    label: "Solar System",
    shortLabel: "Solar",
    start: 0.18,
    end: 0.38,
    holdProgress: 0.27,
  },
  {
    id: "earth",
    index: "03",
    label: "Earth",
    shortLabel: "Earth",
    start: 0.38,
    end: 0.58,
    holdProgress: 0.48,
  },
  {
    id: "india",
    index: "04",
    label: "India",
    shortLabel: "India",
    start: 0.58,
    end: 0.74,
    holdProgress: 0.66,
  },
  {
    id: "andhra",
    index: "05",
    label: "Andhra",
    shortLabel: "Andhra",
    start: 0.74,
    end: 0.92,
    holdProgress: 0.83,
  },
  {
    id: "deploy",
    index: "06",
    label: "Deploy",
    shortLabel: "Deploy",
    start: 0.92,
    end: 1.0,
    holdProgress: 0.99,
  },
];

export interface StageWeights {
  galaxy: number;
  solar: number;
  earth: number;
  india: number;
  andhra: number;
  deploy: number;
  /** 0 = deep dark space, 1 = crisp Arctic light sky (for Deploy). */
  skyLightness: number;
  /** Normalized progress within each stage (0..1). */
  localGalaxy: number;
  localSolar: number;
  localEarth: number;
  localIndia: number;
  localAndhra: number;
}

export function getStageWeights(p: number): StageWeights {
  const clamped = THREE.MathUtils.clamp(p, 0, 1);
  return {
    galaxy: stageFade(clamped, 0.0, 0.18, 0.0, COSMOS_OVERLAP),
    solar: stageFade(clamped, 0.18, 0.38, COSMOS_OVERLAP, COSMOS_OVERLAP),
    earth: stageFade(clamped, 0.38, 0.76, COSMOS_OVERLAP, COSMOS_OVERLAP * 1.4),
    india: stageFade(clamped, 0.58, 0.76, COSMOS_OVERLAP, COSMOS_OVERLAP),
    andhra: stageFade(clamped, 0.74, 1.0, COSMOS_OVERLAP, 0.0),
    deploy: smoothstep(0.89, 0.98, clamped),
    skyLightness: smoothstep(0.88, 0.99, clamped),
    localGalaxy: THREE.MathUtils.clamp(clamped / 0.2, 0, 1),
    localSolar: THREE.MathUtils.clamp((clamped - 0.14) / 0.26, 0, 1),
    localEarth: THREE.MathUtils.clamp((clamped - 0.34) / 0.28, 0, 1),
    localIndia: THREE.MathUtils.clamp((clamped - 0.56) / 0.2, 0, 1),
    localAndhra: THREE.MathUtils.clamp((clamped - 0.72) / 0.26, 0, 1),
  };
}

export function getActiveChapter(p: number): CosmosChapter {
  const clamped = THREE.MathUtils.clamp(p, 0, 1);
  for (let i = COSMOS_CHAPTERS.length - 1; i >= 0; i -= 1) {
    if (clamped >= COSMOS_CHAPTERS[i].start - 0.01) return COSMOS_CHAPTERS[i];
  }
  return COSMOS_CHAPTERS[0];
}

export interface CameraKeyframe {
  t: number;
  pos: [number, number, number];
  look: [number, number, number];
  fov: number;
}

/**
 * Logarithmic-feeling camera keyframes for each nested local coordinate space.
 * Each stage sits around origin in its own units (avoiding float jitter).
 */
export const GALAXY_CAMERA_CURVE = new THREE.CatmullRomCurve3(
  [
    new THREE.Vector3(-4.2, 6.4, 13.5),
    new THREE.Vector3(-2.1, 4.4, 9.2),
    new THREE.Vector3(1.1, 2.5, 6.1),
    new THREE.Vector3(2.85, 0.65, 3.1),
    new THREE.Vector3(3.15, 0.18, 1.35),
  ],
  false,
  "catmullrom",
  0.45
);

export const GALAXY_LOOK_CURVE = new THREE.CatmullRomCurve3(
  [
    new THREE.Vector3(-1.4, -0.2, 0.0),
    new THREE.Vector3(-0.3, -0.1, 0.0),
    new THREE.Vector3(1.4, 0.0, 0.2),
    new THREE.Vector3(3.0, 0.0, 0.65),
    new THREE.Vector3(3.2, 0.0, 0.9),
  ],
  false,
  "catmullrom",
  0.45
);

export const SOLAR_CAMERA_CURVE = new THREE.CatmullRomCurve3(
  [
    new THREE.Vector3(-2.8, 5.2, 13.5),
    new THREE.Vector3(-1.6, 3.2, 8.6),
    new THREE.Vector3(0.4, 1.8, 6.2),
    new THREE.Vector3(1.9, 0.9, 4.35),
    new THREE.Vector3(2.55, 0.28, 3.1),
  ],
  false,
  "catmullrom",
  0.45
);

export const SOLAR_LOOK_CURVE = new THREE.CatmullRomCurve3(
  [
    new THREE.Vector3(-0.6, 0.0, 0.0),
    new THREE.Vector3(0.0, 0.0, 0.0),
    new THREE.Vector3(0.9, 0.0, 0.15),
    new THREE.Vector3(1.8, 0.0, 0.3),
    new THREE.Vector3(2.25, 0.0, 0.35),
  ],
  false,
  "catmullrom",
  0.45
);

/**
 * Logarithmic distance readout transitioning cleanly:
 * light years (Galaxy) → AU (Solar System) → km (Earth / India / Andhra / Deploy).
 */
export function formatScaleReadout(p: number): {
  kicker: string;
  value: string;
  stageLabel: string;
} {
  const clamped = THREE.MathUtils.clamp(p, 0, 1);

  if (clamped < 0.18) {
    const t = clamped / 0.18;
    const ly = Math.round(52000 * Math.pow(0.002, t));
    return {
      kicker: "GALACTIC SCALE",
      value: `${ly.toLocaleString()} ly`,
      stageLabel: "MILKY WAY · ORION ARM",
    };
  }

  if (clamped < 0.38) {
    const t = (clamped - 0.18) / 0.2;
    const au = 40 * Math.pow(0.025, t);
    return {
      kicker: "HELIOCENTRIC RANGE",
      value: `${au.toFixed(au >= 10 ? 1 : 2)} AU`,
      stageLabel: "SOLAR SYSTEM · 3RD ORBIT",
    };
  }

  const t = (clamped - 0.38) / 0.62;
  const km = Math.round(14500 * Math.pow(0.011, t));
  let stageLabel = "ORBITAL EARTH · BAY OF BENGAL";
  if (clamped >= 0.92) stageLabel = "DEPLOY · ARCTIC COMMAND READY";
  else if (clamped >= 0.74) stageLabel = "ANDHRA PRADESH · 3D RELIEF";
  else if (clamped >= 0.58) stageLabel = "INDIA · RADAR & CYCLONE TRACK";

  return {
    kicker: "ORBITAL ALTITUDE",
    value: `${Math.max(km, 160).toLocaleString()} km`,
    stageLabel,
  };
}
