import * as THREE from "three";
import { type CosmosStage, disposeObjectTree, smoothstep, SUN_DIRECTION } from "./shared";

/**
 * Andhra Pradesh Real 3D Terrain Stage:
 * - Stitches 16 real EOX Sentinel-2 cloudless tiles (z=7, x=91..94, y=56..59)
 * - Stitches 16 real AWS Terrarium DEM elevation tiles (SRTM/GMTED/ETOPO1)
 * - Decodes true elevation in meters: h = (R * 256 + G + B / 256) - 32768
 * - Tilted low-angle perspective showing Eastern Ghats, deltas, coastline & horizon
 * - Animated pulsing pins (Vijayawada/Amaravati, Visakhapatnam, Kakinada, Live User)
 * - Animated 5-node BFS cascade chain on top
 */

const TILE_Z = 7;
const TILE_XS = [91, 92, 93, 94];
const TILE_YS = [56, 57, 58, 59];
const TILE_PX = 256;

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`Failed to load tile: ${url}`));
    img.src = url;
  });
}

async function stitchTileGrid(dir: string, ext: string): Promise<HTMLCanvasElement> {
  const canvas = document.createElement("canvas");
  canvas.width = TILE_XS.length * TILE_PX;
  canvas.height = TILE_YS.length * TILE_PX;
  const ctx = canvas.getContext("2d");
  if (!ctx) return canvas;

  const jobs = TILE_XS.flatMap((x, xi) =>
    TILE_YS.map(async (y, yi) => {
      try {
        const img = await loadImage(`/assets/ap_tiles/${dir}/${TILE_Z}_${x}_${y}.${ext}`);
        ctx.drawImage(img, xi * TILE_PX, yi * TILE_PX, TILE_PX, TILE_PX);
      } catch {
        // Leave transparent if an individual tile fails
      }
    })
  );
  await Promise.all(jobs);
  return canvas;
}

export class AndhraStage implements CosmosStage {
  readonly id = "andhra";
  readonly group = new THREE.Group();

  private terrainMat: THREE.ShaderMaterial;
  private textures: THREE.Texture[] = [];
  private pinMeshes: THREE.Mesh[] = [];
  private pinRingMeshes: THREE.Mesh[] = [];
  private cascadeNodes: THREE.Mesh[] = [];
  private cascadeLineMat: THREE.LineBasicMaterial;
  private coastMat: THREE.LineBasicMaterial;
  private riverMat: THREE.ShaderMaterial;
  private disposed = false;

  constructor(maxAniso: number) {
    // Empty 1x1 fallback until stitched real tile canvases finish (milliseconds locally)
    const blank = new THREE.DataTexture(new Uint8Array([16, 28, 42, 255]), 1, 1);
    blank.needsUpdate = true;

    const geo = new THREE.PlaneGeometry(4.2, 3.2, 180, 140);
    this.terrainMat = new THREE.ShaderMaterial({
      transparent: true,
      uniforms: {
        uOpacity: { value: 0 },
        uSat: { value: blank },
        uDem: { value: blank },
        uHasRealTiles: { value: 0 },
        uSun: { value: SUN_DIRECTION.clone() },
        uTime: { value: 0 },
      },
      vertexShader: /* glsl */ `
        uniform sampler2D uDem;
        uniform float uHasRealTiles;
        varying vec2 vUv;
        varying float vMeters;
        float decodeTerrarium(vec3 rgb) {
          // Terrarium formula: (R*255*256 + G*255 + B*255/256) - 32768
          return (rgb.r * 255.0 * 256.0 + rgb.g * 255.0 + rgb.b * 255.0 / 256.0) - 32768.0;
        }
        void main() {
          vUv = uv;
          float meters = 0.0;
          if (uHasRealTiles > 0.5) {
            vec3 d = texture2D(uDem, uv).rgb;
            meters = max(0.0, decodeTerrarium(d));
          }
          vMeters = meters;
          // Exaggerate real Eastern Ghats elevation gently so relief reads cinematically
          float disp = clamp(meters / 2200.0, 0.0, 1.0) * 0.52;
          vec3 displaced = position + vec3(0.0, 0.0, disp);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(displaced, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform sampler2D uSat;
        uniform float uOpacity, uTime;
        uniform vec3 uSun;
        varying vec2 vUv;
        varying float vMeters;
        void main() {
          vec3 base = texture2D(uSat, vUv).rgb;

          // Subtle topographic sunlight boost on hills (Eastern Ghats)
          float elevBoost = 0.86 + clamp(vMeters / 1600.0, 0.0, 0.55);
          vec3 col = base * elevBoost;

          // Moving ocean sunlight glint over Bay of Bengal (east / lower-right)
          float sea = smoothstep(0.55, 0.85, vUv.x) * (1.0 - smoothstep(0.0, 35.0, vMeters));
          float glint = pow(max(0.0, sin(vUv.x * 120.0 + uTime * 1.4) * cos(vUv.y * 90.0 - uTime * 1.1)), 7.0);
          col += sea * glint * vec3(0.28, 0.68, 1.0) * 0.42;

          // Atmospheric horizon haze at far north edge
          float haze = smoothstep(0.76, 1.0, vUv.y);
          col = mix(col, vec3(0.68, 0.82, 0.96), haze * 0.42);

          // Soft edge feather
          float edge = smoothstep(0.0, 0.08, vUv.x) * smoothstep(1.0, 0.92, vUv.x)
                     * smoothstep(0.0, 0.08, vUv.y) * smoothstep(1.0, 0.92, vUv.y);
          gl_FragColor = vec4(col, uOpacity * edge);
        }
      `,
    });

    const terrain = new THREE.Mesh(geo, this.terrainMat);
    this.group.add(terrain);

    // Stitch real Sentinel-2 cloudless + AWS Terrarium DEM tiles locally
    void Promise.all([stitchTileGrid("sat", "jpg"), stitchTileGrid("dem", "png")]).then(
      ([satCanvas, demCanvas]) => {
        if (this.disposed) return;
        const satTex = new THREE.CanvasTexture(satCanvas);
        satTex.colorSpace = THREE.SRGBColorSpace;
        satTex.anisotropy = Math.min(maxAniso, 16);
        satTex.minFilter = THREE.LinearMipmapLinearFilter;
        satTex.magFilter = THREE.LinearFilter;
        satTex.needsUpdate = true;

        const demTex = new THREE.CanvasTexture(demCanvas);
        demTex.colorSpace = THREE.NoColorSpace;
        demTex.minFilter = THREE.LinearFilter;
        demTex.magFilter = THREE.LinearFilter;
        demTex.needsUpdate = true;

        this.textures.push(satTex, demTex);
        this.terrainMat.uniforms.uSat.value = satTex;
        this.terrainMat.uniforms.uDem.value = demTex;
        this.terrainMat.uniforms.uHasRealTiles.value = 1.0;
      }
    );

    // Glowing Andhra coastline highlight
    const coastPts = [
      new THREE.Vector3(-0.78, -0.95, 0.06),
      new THREE.Vector3(-0.34, -0.52, 0.06),
      new THREE.Vector3(0.08, -0.18, 0.06),
      new THREE.Vector3(0.52, 0.14, 0.06),
      new THREE.Vector3(0.92, 0.44, 0.06),
      new THREE.Vector3(1.26, 0.72, 0.06),
    ];
    this.coastMat = new THREE.LineBasicMaterial({
      color: "#38bdf8",
      transparent: true,
      opacity: 0,
    });
    this.group.add(
      new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(
          new THREE.CatmullRomCurve3(coastPts).getPoints(64)
        ),
        this.coastMat
      )
    );

    // Flowing Krishna river highlight ribbon
    const riverPts = [
      new THREE.Vector3(-1.35, 0.08, 0.12),
      new THREE.Vector3(-0.72, -0.02, 0.09),
      new THREE.Vector3(-0.22, -0.14, 0.07),
      new THREE.Vector3(0.16, -0.24, 0.06),
    ];
    this.riverMat = new THREE.ShaderMaterial({
      transparent: true,
      uniforms: { uTime: { value: 0 }, uOpacity: { value: 0 } },
      vertexShader: /* glsl */ `
        varying vec2 vUv;
        void main() {
          vUv = uv;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uTime, uOpacity;
        varying vec2 vUv;
        void main() {
          float flow = 0.45 + 0.55 * sin(vUv.x * 28.0 - uTime * 3.4);
          gl_FragColor = vec4(vec3(0.18, 0.76, 1.0), flow * uOpacity);
        }
      `,
    });
    this.group.add(
      new THREE.Mesh(
        new THREE.TubeGeometry(new THREE.CatmullRomCurve3(riverPts), 42, 0.013, 8, false),
        this.riverMat
      )
    );

    // Key AP Pins: Vijayawada/Amaravati, Visakhapatnam, Kakinada, Live User Pin
    const pins = [
      { x: -0.12, y: -0.10, color: "#38bdf8", size: 0.048 }, // Vijayawada / Amaravati
      { x: 0.96, y: 0.48, color: "#fb923c", size: 0.038 },   // Visakhapatnam
      { x: 0.46, y: 0.10, color: "#fb923c", size: 0.038 },   // Kakinada
      { x: -0.42, y: -0.26, color: "#22c55e", size: 0.034 }, // Live User Pin
    ];
    pins.forEach((p) => {
      const mesh = new THREE.Mesh(
        new THREE.SphereGeometry(p.size, 16, 16),
        new THREE.MeshBasicMaterial({ color: p.color, transparent: true, opacity: 0 })
      );
      mesh.position.set(p.x, p.y, 0.2);
      this.pinMeshes.push(mesh);
      this.group.add(mesh);

      const ring = new THREE.Mesh(
        new THREE.RingGeometry(p.size * 1.4, p.size * 2.15, 32),
        new THREE.MeshBasicMaterial({
          color: p.color,
          transparent: true,
          opacity: 0,
          side: THREE.DoubleSide,
          depthWrite: false,
        })
      );
      ring.position.set(p.x, p.y, 0.18);
      this.pinRingMeshes.push(ring);
      this.group.add(ring);
    });

    // 5-Node BFS Cascade Chain over Krishna/Godavari corridor
    const cascadePts = [
      new THREE.Vector3(-0.78, 0.24, 0.22),
      new THREE.Vector3(-0.46, 0.08, 0.21),
      new THREE.Vector3(-0.12, -0.10, 0.21),
      new THREE.Vector3(0.22, -0.02, 0.21),
      new THREE.Vector3(0.46, 0.10, 0.21),
    ];
    this.cascadeLineMat = new THREE.LineBasicMaterial({
      color: "#fa500f",
      transparent: true,
      opacity: 0,
    });
    this.group.add(
      new THREE.Line(new THREE.BufferGeometry().setFromPoints(cascadePts), this.cascadeLineMat)
    );
    cascadePts.forEach((pt) => {
      const node = new THREE.Mesh(
        new THREE.SphereGeometry(0.032, 12, 12),
        new THREE.MeshBasicMaterial({ color: "#fa500f", transparent: true, opacity: 0 })
      );
      node.position.copy(pt);
      this.cascadeNodes.push(node);
      this.group.add(node);
    });

    // Tilted low-angle perspective so horizon, Eastern Ghats hills and coast are visible
    this.group.rotation.x = -0.68;
  }

  update(time: number, _dt: number, progress: number, weight: number, _speed: number): void {
    this.group.visible = weight > 0.005;
    if (!this.group.visible) return;

    this.terrainMat.uniforms.uOpacity.value = weight;
    this.terrainMat.uniforms.uTime.value = time;

    this.coastMat.opacity = 0.78 * weight;
    this.riverMat.uniforms.uTime.value = time;
    this.riverMat.uniforms.uOpacity.value = 0.88 * weight;

    this.pinMeshes.forEach((mesh, i) => {
      (mesh.material as THREE.MeshBasicMaterial).opacity = weight;
      mesh.scale.setScalar(1 + Math.sin(time * 3.1 + i * 0.9) * 0.22);
    });
    this.pinRingMeshes.forEach((ring, i) => {
      const ph = (time * 0.52 + i * 0.27) % 1;
      ring.scale.setScalar(0.85 + ph * 2.0);
      (ring.material as THREE.MeshBasicMaterial).opacity = (1 - ph) * 0.58 * weight;
    });

    const cProg = smoothstep(0.74, 0.92, progress);
    this.cascadeLineMat.opacity = 0.82 * weight * cProg;
    this.cascadeNodes.forEach((node, i) => {
      const threshold = i / this.cascadeNodes.length;
      const lit = smoothstep(threshold - 0.06, threshold + 0.08, cProg);
      (node.material as THREE.MeshBasicMaterial).opacity = lit * weight;
      node.scale.setScalar(0.8 + lit * (0.45 + Math.sin(time * 4.5 + i) * 0.14));
    });

    this.group.rotation.z = Math.sin(time * 0.14) * 0.015;
  }

  dispose(): void {
    this.disposed = true;
    this.textures.forEach((t) => t.dispose());
    disposeObjectTree(this.group);
  }
}
