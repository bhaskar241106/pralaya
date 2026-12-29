import * as THREE from "three";
import { disposeObjectTree, isMobileViewport, smoothstep } from "./shared";

/**
 * Spacecraft Fly-Through Transit Effects (camera-rig attached):
 * 1. 3D Star-Rush streak lines rushing past on all sides during fast travel
 * 2. Soft dust clouds masking the Galaxy → Solar System handoff
 * 3. Solar flare glare as the spacecraft sweeps past the Sun
 * 4. Atmospheric re-entry glow (black sky → blue horizon + warm heat edge)
 * 5. Layered 3D cloud deck the camera punches through on India → AP descent
 *
 * Every effect is 100% deterministic from scroll progress (p) + travel speed,
 * so scrolling backward flies the exact same path in reverse.
 */
export class TransitEffects {
  readonly group = new THREE.Group();

  private streakMat: THREE.ShaderMaterial;
  private reentryMat: THREE.ShaderMaterial;
  private flareMat: THREE.ShaderMaterial;
  private cloudDeckGroup = new THREE.Group();
  private cloudPlanes: { mesh: THREE.Mesh; mat: THREE.ShaderMaterial; zOffset: number }[] = [];
  private dustPlanes: { mesh: THREE.Mesh; mat: THREE.ShaderMaterial }[] = [];

  constructor() {
    const mobile = isMobileViewport();

    // 1. 3D Star-Rush / Warp Streak Lines
    const streakCount = mobile ? 220 : 650;
    const positions = new Float32Array(streakCount * 2 * 3);
    const seeds = new Float32Array(streakCount * 2);

    let s = 9182;
    const rand = () => {
      s = (s * 16807) % 2147483647;
      return (s - 1) / 2147483646;
    };

    for (let i = 0; i < streakCount; i += 1) {
      const angle = rand() * Math.PI * 2;
      const radius = 0.55 + rand() * 3.6;
      const x = Math.cos(angle) * radius;
      const y = Math.sin(angle) * radius;
      const z = -rand() * 14.0 - 0.5;
      const len = 0.35 + rand() * 1.15;

      const idx = i * 6;
      positions[idx] = x;
      positions[idx + 1] = y;
      positions[idx + 2] = z;
      positions[idx + 3] = x;
      positions[idx + 4] = y;
      positions[idx + 5] = z - len;

      seeds[i * 2] = rand();
      seeds[i * 2 + 1] = rand();
    }

    const streakGeo = new THREE.BufferGeometry();
    streakGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    streakGeo.setAttribute("aSeed", new THREE.BufferAttribute(seeds, 1));

    this.streakMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: {
        uOpacity: { value: 0 },
        uPhase: { value: 0 },
      },
      vertexShader: /* glsl */ `
        attribute float aSeed;
        uniform float uPhase;
        varying float vAlpha;
        void main() {
          vec3 p = position;
          // Loop streaks continuously forward/backward with scroll progress
          float z = mod(p.z + uPhase * 22.0 + aSeed * 14.0, 14.0) - 13.0;
          p.z = z;
          vAlpha = smoothstep(-13.0, -7.0, z) * (1.0 - smoothstep(-2.0, -0.4, z));
          gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uOpacity;
        varying float vAlpha;
        void main() {
          gl_FragColor = vec4(0.76, 0.89, 1.0, vAlpha * uOpacity);
        }
      `,
    });
    const streaks = new THREE.LineSegments(streakGeo, this.streakMat);
    streaks.frustumCulled = false;
    this.group.add(streaks);

    // 2. Soft interstellar dust clouds for Galaxy → Solar System pass-through
    for (let i = 0; i < 4; i += 1) {
      const mat = new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: { uOpacity: { value: 0 }, uSeed: { value: i * 1.7 } },
        vertexShader: /* glsl */ `
          varying vec2 vUv;
          void main() {
            vUv = uv;
            gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
          }
        `,
        fragmentShader: /* glsl */ `
          uniform float uOpacity, uSeed;
          varying vec2 vUv;
          void main() {
            float d = length(vUv - vec2(0.5)) * 2.0;
            float wisp = 0.6 + 0.4 * sin(vUv.x * 9.0 + uSeed) * cos(vUv.y * 7.0 - uSeed);
            float alpha = exp(-d * d * 3.8) * wisp * uOpacity;
            vec3 col = mix(vec3(0.45, 0.62, 0.95), vec3(1.0, 0.72, 0.42), vUv.x);
            gl_FragColor = vec4(col, alpha);
          }
        `,
      });
      const mesh = new THREE.Mesh(new THREE.PlaneGeometry(4.2, 4.2), mat);
      mesh.position.set((i - 1.5) * 0.45, (i % 2 === 0 ? 0.18 : -0.18), -1.6 - i * 0.4);
      this.dustPlanes.push({ mesh, mat });
      this.group.add(mesh);
    }

    // 3. Solar flare glare as we sweep past the Sun (Solar → Earth)
    this.flareMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: { uOpacity: { value: 0 } },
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
          vec2 c = vUv - vec2(0.72, 0.46);
          float d = length(c) * 1.9;
          float glow = exp(-d * d * 4.5);
          float streak = exp(-abs(c.y) * 28.0) * exp(-abs(c.x) * 3.2) * 0.65;
          vec3 col = vec3(1.0, 0.82, 0.48) * (glow + streak);
          gl_FragColor = vec4(col, (glow * 0.65 + streak * 0.5) * uOpacity);
        }
      `,
    });
    const flareMesh = new THREE.Mesh(new THREE.PlaneGeometry(4.6, 2.8), this.flareMat);
    flareMesh.position.set(0, 0, -1.5);
    this.group.add(flareMesh);

    // 4. Atmospheric Re-Entry Horizon + Warm Heat Glow (Earth → India)
    this.reentryMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      uniforms: { uOpacity: { value: 0 }, uTime: { value: 0 } },
      vertexShader: /* glsl */ `
        varying vec2 vUv;
        void main() {
          vUv = uv;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uOpacity, uTime;
        varying vec2 vUv;
        void main() {
          vec2 d = vUv - vec2(0.5);
          float edge = smoothstep(0.32, 0.72, length(d));
          float shimmer = 0.85 + 0.15 * sin(vUv.x * 24.0 + uTime * 7.5);
          vec3 horizonBlue = vec3(0.16, 0.54, 1.0) * (1.0 - vUv.y) * 0.55;
          vec3 heatGlow = vec3(1.0, 0.46, 0.16) * edge * shimmer * 0.55;
          vec3 col = horizonBlue + heatGlow;
          float alpha = clamp((edge * 0.48 + (1.0 - vUv.y) * 0.22) * uOpacity, 0.0, 0.72);
          gl_FragColor = vec4(col, alpha);
        }
      `,
    });
    const reentryMesh = new THREE.Mesh(new THREE.PlaneGeometry(3.8, 2.4), this.reentryMat);
    reentryMesh.position.set(0, 0, -1.2);
    this.group.add(reentryMesh);

    // 5. Layered 3D Cloud Deck Dive (India → AP)
    const layers = mobile ? 3 : 5;
    for (let i = 0; i < layers; i += 1) {
      const mat = new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        uniforms: {
          uOpacity: { value: 0 },
          uTime: { value: 0 },
          uSeed: { value: i * 2.3 + 0.5 },
        },
        vertexShader: /* glsl */ `
          varying vec2 vUv;
          void main() {
            vUv = uv;
            gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
          }
        `,
        fragmentShader: /* glsl */ `
          uniform float uOpacity, uTime, uSeed;
          varying vec2 vUv;
          float cloudNoise(vec2 p) {
            float n = sin(p.x * 4.2 + uSeed) * cos(p.y * 3.6 - uSeed * 0.7);
            n += 0.5 * sin(p.x * 9.5 - uTime * 0.4 + p.y * 5.2);
            n += 0.25 * cos(p.x * 16.0 + p.y * 12.0 + uTime * 0.3);
            return smoothstep(-0.35, 0.95, n);
          }
          void main() {
            float d = length(vUv - vec2(0.5)) * 1.95;
            float n = cloudNoise(vUv * 2.4);
            float radial = 1.0 - smoothstep(0.3, 1.05, d);
            float alpha = n * radial * uOpacity;
            vec3 col = mix(vec3(0.76, 0.84, 0.94), vec3(0.98, 0.99, 1.0), n);
            gl_FragColor = vec4(col, alpha);
          }
        `,
      });
      const mesh = new THREE.Mesh(new THREE.PlaneGeometry(4.2, 2.8), mat);
      const zOffset = -0.7 - i * 0.38;
      mesh.position.set((i % 2 === 0 ? -0.18 : 0.18), (i - 2) * 0.08, zOffset);
      this.cloudPlanes.push({ mesh, mat, zOffset });
      this.cloudDeckGroup.add(mesh);
    }
    this.group.add(this.cloudDeckGroup);
  }

  update(time: number, progress: number, speed: number): void {
    // Travel streaks only visible when moving fast in space (0.0 -> 0.52)
    const spaceMask = 1 - smoothstep(0.46, 0.62, progress);
    const streakIntensity = Math.min(speed * 2.8, 0.85) * spaceMask;
    this.streakMat.uniforms.uOpacity.value = streakIntensity;
    this.streakMat.uniforms.uPhase.value = progress;

    // Galaxy → Solar System dust punch-through (peaks around 0.18)
    const dustMask =
      smoothstep(0.11, 0.17, progress) * (1 - smoothstep(0.19, 0.25, progress));
    this.dustPlanes.forEach(({ mesh, mat }, i) => {
      mat.uniforms.uOpacity.value = dustMask * 0.42;
      mesh.rotation.z = time * 0.04 + i * 0.9;
      const push = (progress - 0.18) * 14.0;
      mesh.position.z = -1.6 - i * 0.4 + push;
    });

    // Solar flare sweep (peaks around 0.34 -> 0.39)
    const flareMask =
      smoothstep(0.30, 0.36, progress) * (1 - smoothstep(0.39, 0.45, progress));
    this.flareMat.uniforms.uOpacity.value = flareMask * 0.62;

    // Atmospheric re-entry glow (peaks around 0.54 -> 0.61)
    const reentryMask =
      smoothstep(0.50, 0.56, progress) * (1 - smoothstep(0.60, 0.67, progress));
    this.reentryMat.uniforms.uOpacity.value = reentryMask * 0.88;
    this.reentryMat.uniforms.uTime.value = time;

    // 3D Cloud Deck dive (peaks around 0.72 -> 0.78 as we break out over AP)
    const cloudMask =
      smoothstep(0.69, 0.74, progress) * (1 - smoothstep(0.77, 0.83, progress));
    this.cloudDeckGroup.visible = cloudMask > 0.01;
    if (this.cloudDeckGroup.visible) {
      this.cloudPlanes.forEach(({ mesh, mat, zOffset }) => {
        mat.uniforms.uOpacity.value = cloudMask * 0.74;
        mat.uniforms.uTime.value = time;
        // Layers rush past the camera cleanly in both directions
        mesh.position.z = zOffset + (progress - 0.745) * 18.0;
      });
    }
  }

  dispose(): void {
    disposeObjectTree(this.group);
  }
}
