import * as THREE from "three";
import { type CosmosStage, disposeObjectTree } from "./shared";

interface PlanetSpec {
  name: string;
  radius: number;
  orbit: number;
  speed: number;
  spinSpeed: number;
  texture: string;
  phase: number;
  hasRings?: boolean;
  atmosphereTex?: string;
}

const PLANETS: PlanetSpec[] = [
  { name: "Mercury", radius: 0.07,  orbit: 1.45, speed: 0.72, spinSpeed: 0.35,  texture: "/assets/cosmos/2k_mercury.jpg", phase: 0.4 },
  { name: "Venus",   radius: 0.115, orbit: 1.95, speed: 0.52, spinSpeed: -0.22, texture: "/assets/cosmos/2k_venus_surface.jpg", atmosphereTex: "/assets/cosmos/2k_venus_atmosphere.jpg", phase: 2.1 },
  { name: "Earth",   radius: 0.145, orbit: 2.55, speed: 0.34, spinSpeed: 0.85,  texture: "/assets/cosmos/8k_earth_daymap.jpg", phase: 0.18 },
  { name: "Mars",    radius: 0.1,   orbit: 3.25, speed: 0.25, spinSpeed: 0.78,  texture: "/assets/cosmos/2k_mars.jpg", phase: 3.9 },
  { name: "Jupiter", radius: 0.34,  orbit: 4.35, speed: 0.13, spinSpeed: 1.55,  texture: "/assets/cosmos/2k_jupiter.jpg", phase: 1.2 },
  { name: "Saturn",  radius: 0.275, orbit: 5.55, speed: 0.095, spinSpeed: 1.38, texture: "/assets/cosmos/2k_saturn.jpg", phase: 4.7, hasRings: true },
  { name: "Uranus",  radius: 0.18,  orbit: 6.65, speed: 0.07, spinSpeed: -1.1,  texture: "/assets/cosmos/2k_uranus.jpg", phase: 2.8 },
  { name: "Neptune", radius: 0.175, orbit: 7.55, speed: 0.055, spinSpeed: 1.0,  texture: "/assets/cosmos/2k_neptune.jpg", phase: 5.4 },
];

/**
 * Photorealistic Solar System Stage using real Solar System Scope (CC BY 4.0)
 * 8K Sun + 2K/8K Planet textures + real Saturn ring alpha texture.
 */
export class SolarSystemStage implements CosmosStage {
  readonly id = "solar";
  readonly group = new THREE.Group();

  private sunMat: THREE.ShaderMaterial;
  private coronaMat: THREE.ShaderMaterial;
  private orbitMats: THREE.LineBasicMaterial[] = [];
  private textures: THREE.Texture[] = [];
  private planetNodes: {
    mesh: THREE.Mesh;
    spec: PlanetSpec;
    mat: THREE.MeshStandardMaterial;
    ringMat?: THREE.MeshBasicMaterial;
  }[] = [];

  constructor() {
    const loader = new THREE.TextureLoader();
    const loadTex = (url: string) => {
      const t = loader.load(url);
      t.colorSpace = THREE.SRGBColorSpace;
      t.anisotropy = 8;
      this.textures.push(t);
      return t;
    };

    const sunTex = loadTex("/assets/cosmos/8k_sun.jpg");
    sunTex.wrapS = THREE.RepeatWrapping;

    // Point light radiating from the Sun illuminates all real planet textures physically
    const sunLight = new THREE.PointLight("#fff5e0", 48, 36, 1.15);
    this.group.add(sunLight);
    this.group.add(new THREE.AmbientLight("#1a243b", 0.35));

    // Real 8K Sun texture with gentle animated plasma scroll
    this.sunMat = new THREE.ShaderMaterial({
      transparent: true,
      uniforms: {
        uTex: { value: sunTex },
        uTime: { value: 0 },
        uOpacity: { value: 1 },
      },
      vertexShader: /* glsl */ `
        varying vec2 vUv;
        void main() {
          vUv = uv;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform sampler2D uTex;
        uniform float uTime, uOpacity;
        varying vec2 vUv;
        void main() {
          vec2 uv = vUv + vec2(uTime * 0.008, sin(uTime * 0.25 + vUv.y * 8.0) * 0.003);
          vec3 col = texture2D(uTex, uv).rgb * 1.42;
          gl_FragColor = vec4(col, uOpacity);
        }
      `,
    });
    this.group.add(new THREE.Mesh(new THREE.SphereGeometry(0.76, 56, 42), this.sunMat));

    // Flickering volumetric-style corona halo
    this.coronaMat = new THREE.ShaderMaterial({
      side: THREE.BackSide,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: { uTime: { value: 0 }, uOpacity: { value: 1 } },
      vertexShader: /* glsl */ `
        varying vec3 vN;
        void main() {
          vN = normalize(normalMatrix * normal);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uTime, uOpacity;
        varying vec3 vN;
        void main() {
          float flicker = 0.88 + 0.12 * sin(uTime * 4.0 + vN.x * 7.0) * cos(uTime * 3.1 + vN.y * 6.0);
          float rim = pow(max(0.0, 0.7 - dot(vN, vec3(0.0, 0.0, 1.0))), 3.2);
          gl_FragColor = vec4(vec3(1.0, 0.56, 0.18) * flicker, rim * 0.82 * uOpacity);
        }
      `,
    });
    this.group.add(new THREE.Mesh(new THREE.SphereGeometry(1.24, 40, 30), this.coronaMat));

    // Real Saturn ring alpha map
    const saturnRingTex = loadTex("/assets/cosmos/2k_saturn_ring_alpha.png");

    PLANETS.forEach((spec) => {
      const orbitPts: THREE.Vector3[] = [];
      for (let i = 0; i <= 96; i += 1) {
        const a = (i / 96) * Math.PI * 2;
        orbitPts.push(new THREE.Vector3(Math.cos(a) * spec.orbit, 0, Math.sin(a) * spec.orbit));
      }
      const orbitMat = new THREE.LineBasicMaterial({
        color: spec.name === "Earth" ? "#38bdf8" : "#94a3b8",
        transparent: true,
        opacity: spec.name === "Earth" ? 0.38 : 0.14,
      });
      this.orbitMats.push(orbitMat);
      this.group.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(orbitPts), orbitMat));

      const map = loadTex(spec.texture);
      const mat = new THREE.MeshStandardMaterial({
        map,
        roughness: 0.78,
        metalness: 0.04,
        transparent: true,
        opacity: 1,
      });
      const mesh = new THREE.Mesh(new THREE.SphereGeometry(spec.radius, 48, 36), mat);

      if (spec.atmosphereTex) {
        const atmMap = loadTex(spec.atmosphereTex);
        const atm = new THREE.Mesh(
          new THREE.SphereGeometry(spec.radius * 1.025, 36, 28),
          new THREE.MeshStandardMaterial({
            map: atmMap,
            transparent: true,
            opacity: 0.72,
            roughness: 0.85,
          })
        );
        mesh.add(atm);
      }

      let ringMat: THREE.MeshBasicMaterial | undefined;
      if (spec.hasRings) {
        const rGeo = new THREE.RingGeometry(spec.radius * 1.35, spec.radius * 2.48, 96);
        // Remap radial UVs so the 1D ring texture wraps smoothly around the disk
        const pos = rGeo.attributes.position;
        const uv = rGeo.attributes.uv;
        const v3 = new THREE.Vector3();
        for (let i = 0; i < pos.count; i += 1) {
          v3.fromBufferAttribute(pos, i);
          const u = (v3.length() - spec.radius * 1.35) / (spec.radius * 1.13);
          uv.setXY(i, u, 0.5);
        }
        ringMat = new THREE.MeshBasicMaterial({
          map: saturnRingTex,
          transparent: true,
          opacity: 0.9,
          side: THREE.DoubleSide,
          depthWrite: false,
        });
        const ring = new THREE.Mesh(rGeo, ringMat);
        ring.rotation.x = Math.PI / 2 - 0.42;
        mesh.add(ring);
      }

      this.planetNodes.push({ mesh, spec, mat, ringMat });
      this.group.add(mesh);
    });

    this.group.rotation.x = 0.14;
  }

  update(time: number, _dt: number, _progress: number, weight: number, _speed: number): void {
    this.group.visible = weight > 0.003;
    if (!this.group.visible) return;

    this.sunMat.uniforms.uTime.value = time;
    this.sunMat.uniforms.uOpacity.value = weight;
    this.coronaMat.uniforms.uTime.value = time;
    this.coronaMat.uniforms.uOpacity.value = weight;

    this.orbitMats.forEach((m, i) => {
      m.opacity = (PLANETS[i].name === "Earth" ? 0.36 : 0.14) * weight;
    });

    this.planetNodes.forEach(({ mesh, spec, mat, ringMat }) => {
      const a = spec.phase + time * spec.speed * 0.42;
      mesh.position.set(Math.cos(a) * spec.orbit, 0, Math.sin(a) * spec.orbit);
      mesh.rotation.y = time * spec.spinSpeed;
      mat.opacity = weight;
      if (ringMat) ringMat.opacity = 0.9 * weight;
    });
  }

  dispose(): void {
    this.textures.forEach((t) => t.dispose());
    disposeObjectTree(this.group);
  }
}
