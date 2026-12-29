import * as THREE from "three";
import { type CosmosStage, disposeObjectTree, isMobileViewport } from "./shared";

/**
 * Milky Way Galaxy Stage:
 * - 60,000 GPU points on desktop / 15,000 on mobile
 * - 4 spiral arms, warm amber-white core, blue outer arms, soft dust clouds
 * - Differential rotation (inner stars faster than outer), twinkling
 * - Pulsing marker indicating the Sun's location in the Orion arm
 * - Deep parallax background starfield
 */
export class GalaxyStage implements CosmosStage {
  readonly id = "galaxy";
  readonly group = new THREE.Group();

  private starMat: THREE.ShaderMaterial;
  private coreGlowMat: THREE.ShaderMaterial;
  private bgStarMat: THREE.ShaderMaterial;
  private skyMat: THREE.MeshBasicMaterial;
  private skyTex: THREE.Texture;
  private sunMarker: THREE.Mesh;
  private sunRing: THREE.Mesh;
  private sunMarkerPos = new THREE.Vector3(3.2, 0.0, 0.9);

  constructor() {
    const mobile = isMobileViewport();
    const count = mobile ? 15000 : 60000;
    const arms = 4;
    const radius = 8.4;

    const positions = new Float32Array(count * 3);
    const colors = new Float32Array(count * 3);
    const scales = new Float32Array(count);
    const phases = new Float32Array(count);
    const radii = new Float32Array(count);

    const coreColor = new THREE.Color("#ffe0b2");
    const warmColor = new THREE.Color("#ff9d57");
    const armBlue = new THREE.Color("#73b8ff");
    const outerViolet = new THREE.Color("#9fb8ff");
    const dustColor = new THREE.Color("#5c3a2d");
    const tmp = new THREE.Color();

    // Deterministic seeded PRNG for consistent beauty across renders
    let seed = 4219;
    const rand = () => {
      seed = (seed * 16807) % 2147483647;
      return (seed - 1) / 2147483646;
    };

    for (let i = 0; i < count; i += 1) {
      const i3 = i * 3;
      const rNorm = Math.pow(rand(), 1.65);
      const r = rNorm * radius;
      const armIndex = i % arms;
      const branchAngle = (armIndex / arms) * Math.PI * 2;
      const spinAngle = r * 0.72;

      const spread = (0.18 + rNorm * 0.75) * (rand() < 0.16 ? 2.2 : 1.0);
      const randomX = (rand() - 0.5) * spread * 1.45;
      const randomY = (rand() - 0.5) * (0.28 + (1 - rNorm) * 0.55) * 0.7;
      const randomZ = (rand() - 0.5) * spread * 1.45;

      const angle = branchAngle + spinAngle;
      positions[i3] = Math.cos(angle) * r + randomX;
      positions[i3 + 1] = randomY;
      positions[i3 + 2] = Math.sin(angle) * r + randomZ;

      if (rNorm < 0.16) {
        tmp.copy(coreColor).lerp(warmColor, rNorm / 0.16);
      } else if (rand() < 0.08 && rNorm > 0.2 && rNorm < 0.72) {
        tmp.copy(dustColor);
      } else {
        tmp.copy(warmColor).lerp(armBlue, Math.min(1, (rNorm - 0.12) * 1.45));
        if (rNorm > 0.72) tmp.lerp(outerViolet, (rNorm - 0.72) / 0.28);
      }
      colors[i3] = tmp.r;
      colors[i3 + 1] = tmp.g;
      colors[i3 + 2] = tmp.b;

      scales[i] = (0.65 + Math.pow(rand(), 3.0) * 3.8) * (rNorm < 0.18 ? 1.3 : 1.0);
      phases[i] = rand() * Math.PI * 2;
      radii[i] = r;
    }

    const starGeo = new THREE.BufferGeometry();
    starGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    starGeo.setAttribute("aColor", new THREE.BufferAttribute(colors, 3));
    starGeo.setAttribute("aScale", new THREE.BufferAttribute(scales, 1));
    starGeo.setAttribute("aPhase", new THREE.BufferAttribute(phases, 1));
    starGeo.setAttribute("aRadius", new THREE.BufferAttribute(radii, 1));

    this.starMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: {
        uTime: { value: 0 },
        uOpacity: { value: 1 },
        uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 2) },
        uStreak: { value: 0 },
      },
      vertexShader: /* glsl */ `
        attribute vec3 aColor;
        attribute float aScale;
        attribute float aPhase;
        attribute float aRadius;
        uniform float uTime, uPixelRatio, uStreak;
        varying vec3 vColor;
        varying float vTwinkle;
        void main() {
          // Differential rotation: inner stars orbit faster than outer arms
          float angSpeed = 0.032 / (0.65 + aRadius * 0.42);
          float angle = uTime * angSpeed;
          float c = cos(angle);
          float s = sin(angle);
          vec3 p = position;
          p.xz = mat2(c, -s, s, c) * p.xz;

          vec4 mvPosition = modelViewMatrix * vec4(p, 1.0);
          gl_Position = projectionMatrix * mvPosition;
          gl_PointSize = clamp((aScale * 18.0 * uPixelRatio) / max(-mvPosition.z, 0.8), 1.0, 26.0);
          gl_PointSize *= (1.0 + uStreak * 0.55);

          vColor = aColor;
          vTwinkle = 0.68 + 0.32 * sin(uTime * 2.1 + aPhase);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uOpacity;
        varying vec3 vColor;
        varying float vTwinkle;
        void main() {
          float d = length(gl_PointCoord - vec2(0.5));
          float alpha = pow(max(0.0, 1.0 - d * 2.0), 2.1);
          gl_FragColor = vec4(vColor * (1.15 * vTwinkle), alpha * uOpacity * 0.85);
        }
      `,
    });

    this.group.add(new THREE.Points(starGeo, this.starMat));

    // Soft warm galactic core haze plane
    this.coreGlowMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: { uOpacity: { value: 1 } },
      vertexShader: /* glsl */ `
        varying vec2 vUv;
        void main() {
          vUv = uv;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uOpacity;
        varying vec2 vUv;
        void main() {
          float d = length(vUv - vec2(0.5)) * 2.0;
          float glow = exp(-d * d * 5.2);
          vec3 col = mix(vec3(1.0, 0.62, 0.28), vec3(1.0, 0.92, 0.78), glow);
          gl_FragColor = vec4(col, glow * 0.62 * uOpacity);
        }
      `,
    });
    const corePlane = new THREE.Mesh(new THREE.PlaneGeometry(5.6, 5.6), this.coreGlowMat);
    corePlane.rotation.x = -Math.PI / 2;
    this.group.add(corePlane);

    // Pulsing Sun-Arm marker (resolves into the Solar System Sun on scroll)
    this.sunMarker = new THREE.Mesh(
      new THREE.SphereGeometry(0.11, 20, 20),
      new THREE.MeshBasicMaterial({ color: "#ffd27d", transparent: true, opacity: 0.95 })
    );
    this.sunMarker.position.copy(this.sunMarkerPos);
    this.group.add(this.sunMarker);

    this.sunRing = new THREE.Mesh(
      new THREE.RingGeometry(0.18, 0.24, 40),
      new THREE.MeshBasicMaterial({
        color: "#ffbe5c",
        transparent: true,
        opacity: 0.85,
        side: THREE.DoubleSide,
        depthWrite: false,
      })
    );
    this.sunRing.position.copy(this.sunMarkerPos);
    this.sunRing.rotation.x = -Math.PI / 2;
    this.group.add(this.sunRing);

    // Deep parallax background starfield shell
    const bgCount = mobile ? 900 : 2200;
    const bgPos = new Float32Array(bgCount * 3);
    for (let i = 0; i < bgCount; i += 1) {
      const r = 22 + rand() * 34;
      const theta = rand() * Math.PI * 2;
      const phi = Math.acos(2 * rand() - 1);
      bgPos[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      bgPos[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
      bgPos[i * 3 + 2] = r * Math.cos(phi);
    }
    const bgGeo = new THREE.BufferGeometry();
    bgGeo.setAttribute("position", new THREE.BufferAttribute(bgPos, 3));
    this.bgStarMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      uniforms: { uOpacity: { value: 0.72 }, uTime: { value: 0 } },
      vertexShader: /* glsl */ `
        void main() {
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          gl_Position = projectionMatrix * mv;
          gl_PointSize = 1.6;
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uOpacity;
        void main() {
          float d = length(gl_PointCoord - vec2(0.5));
          gl_FragColor = vec4(0.84, 0.9, 1.0, (1.0 - smoothstep(0.15, 0.5, d)) * uOpacity);
        }
      `,
    });
    this.group.add(new THREE.Points(bgGeo, this.bgStarMat));

    // Real 8K Milky Way sky sphere (Solar System Scope, CC BY 4.0)
    const loader = new THREE.TextureLoader();
    this.skyTex = loader.load("/assets/cosmos/8k_stars_milky_way.jpg");
    this.skyTex.colorSpace = THREE.SRGBColorSpace;
    this.skyMat = new THREE.MeshBasicMaterial({
      map: this.skyTex,
      side: THREE.BackSide,
      transparent: true,
      opacity: 0.72,
      depthWrite: false,
    });
    this.group.add(new THREE.Mesh(new THREE.SphereGeometry(52, 48, 32), this.skyMat));

    this.group.rotation.x = 0.24;
    this.group.rotation.z = -0.14;
  }

  update(time: number, _dt: number, _progress: number, weight: number, speed: number): void {
    this.group.visible = weight > 0.003;
    if (!this.group.visible) return;

    this.starMat.uniforms.uTime.value = time;
    this.starMat.uniforms.uOpacity.value = weight;
    this.starMat.uniforms.uStreak.value = Math.min(speed * 6.0, 1.6);
    this.coreGlowMat.uniforms.uOpacity.value = weight;
    this.bgStarMat.uniforms.uOpacity.value = 0.72 * weight;
    this.skyMat.opacity = 0.72 * weight;

    const pulse = 1 + Math.sin(time * 3.8) * 0.28;
    this.sunMarker.scale.setScalar(pulse);
    (this.sunMarker.material as THREE.MeshBasicMaterial).opacity = weight;

    const ringPhase = (time * 0.6) % 1;
    this.sunRing.scale.setScalar(0.85 + ringPhase * 1.9);
    (this.sunRing.material as THREE.MeshBasicMaterial).opacity = (1 - ringPhase) * 0.8 * weight;
  }

  dispose(): void {
    this.skyTex.dispose();
    disposeObjectTree(this.group);
  }
}
