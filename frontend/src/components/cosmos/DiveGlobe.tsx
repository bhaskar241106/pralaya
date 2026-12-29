import { useEffect, useRef } from "react";
import * as THREE from "three";
import { addCluster } from "./galaxyCluster";

type Props = {
  /** Scroll progress ref (0..1) — zero React re-renders on scroll. */
  progressRef: React.MutableRefObject<number>;
  lat?: number;
  lon?: number;
  /** Optional direct DOM HUD updater called inside animation loop. */
  onFrameUpdate?: (dampedProgress: number, skyLightness: number) => void;
};

const R = Math.PI / 180;
const geo = (lat: number, lon: number, r = 1) =>
  new THREE.Vector3(
    Math.cos(lat * R) * Math.cos(lon * R),
    Math.sin(lat * R),
    -Math.cos(lat * R) * Math.sin(lon * R)
  ).multiplyScalar(r);
const smooth = (a: number, b: number, x: number) => THREE.MathUtils.smoothstep(x, a, b);

const tx = (lon: number, z: number) => ((lon + 180) / 360) * 2 ** z;
const ty = (lat: number, z: number) =>
  ((1 - Math.asinh(Math.tan(lat * R)) / Math.PI) / 2) * 2 ** z;
const BOX = { w: 76.5, e: 85, s: 12.4, n: 19.5 };

const PLANET_TEXTURES: Record<string, string> = {
  sun: "8k_sun.jpg",
  mercury: "2k_mercury.jpg",
  venus: "2k_venus_surface.jpg",
  mars: "2k_mars.jpg",
  jupiter: "2k_jupiter.jpg",
  saturn: "2k_saturn.jpg",
  saturn_ring: "2k_saturn_ring_alpha.png",
  uranus: "2k_uranus.jpg",
  neptune: "2k_neptune.jpg",
};

async function mosaic(z: number, url: (x: number, y: number) => string) {
  const x0 = Math.floor(tx(BOX.w, z));
  const x1 = Math.floor(tx(BOX.e, z));
  const y0 = Math.floor(ty(BOX.n, z));
  const y1 = Math.floor(ty(BOX.s, z));
  const canvas = document.createElement("canvas");
  canvas.width = (x1 - x0 + 1) * 256;
  canvas.height = (y1 - y0 + 1) * 256;
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
  const jobs: Promise<void>[] = [];
  for (let x = x0; x <= x1; x++) {
    for (let y = y0; y <= y1; y++) {
      jobs.push(
        new Promise((done, fail) => {
          const img = new Image();
          img.crossOrigin = "anonymous";
          img.onload = () => {
            ctx.drawImage(img, (x - x0) * 256, (y - y0) * 256);
            done();
          };
          img.onerror = () => fail(new Error("Tile failed: " + img.src));
          img.src = url(x, y);
        })
      );
    }
  }
  await Promise.all(jobs);
  return { canvas, ctx, x0, y0, nx: x1 - x0 + 1, ny: y1 - y0 + 1 };
}

async function buildAP(sun: THREE.Vector3, maxAniso: number) {
  // Local-first real Sentinel-2 cloudless + AWS Terrarium DEM tiles (instant load, zero network stall)
  const [img, dem] = await Promise.all([
    mosaic(7, (x, y) => `/assets/ap_tiles/sat/7_${x}_${y}.jpg`),
    mosaic(7, (x, y) => `/assets/ap_tiles/dem/7_${x}_${y}.png`),
  ]);

  const imgZoom = 7;
  const scaleToDem = 1;
  const tilesPerAxis = 2 ** imgZoom;

  const px = dem.ctx.getImageData(0, 0, dem.canvas.width, dem.canvas.height).data;
  const N = 128;
  const g = new THREE.PlaneGeometry(1, 1, N, N);
  const pos = g.attributes.position;
  const uv = g.attributes.uv;

  for (let i = 0; i < pos.count; i++) {
    const u = uv.getX(i);
    const v = 1 - uv.getY(i);
    const X = img.x0 + u * img.nx;
    const Y = img.y0 + v * img.ny;
    const lon = (X / tilesPerAxis) * 360 - 180;
    const lat = Math.atan(Math.sinh(Math.PI * (1 - (2 * Y) / tilesPerAxis))) / R;
    const dx = Math.min(
      dem.canvas.width - 1,
      Math.max(0, Math.floor((X / scaleToDem - dem.x0) * 256))
    );
    const dy = Math.min(
      dem.canvas.height - 1,
      Math.max(0, Math.floor((Y / scaleToDem - dem.y0) * 256))
    );
    const k = (dy * dem.canvas.width + dx) * 4;
    const h = Math.max(0, px[k] * 256 + px[k + 1] + px[k + 2] / 256 - 32768);
    const p = geo(lat, lon, 1.0006 + (h / 6371000) * 10);
    pos.setXYZ(i, p.x, p.y, p.z);
  }
  g.computeVertexNormals();

  const map = new THREE.CanvasTexture(img.canvas);
  map.anisotropy = Math.min(maxAniso, 4);
  const m = new THREE.ShaderMaterial({
    transparent: true,
    uniforms: { map: { value: map }, sun: { value: sun }, fade: { value: 0 } },
    vertexShader: `varying vec2 vUv; varying vec3 n; varying vec3 up;
      void main(){ vUv=uv; n=normal; up=normalize(position);
      gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`,
    fragmentShader: `uniform sampler2D map; uniform vec3 sun; uniform float fade;
      varying vec2 vUv; varying vec3 n; varying vec3 up;
      void main(){ vec2 e=smoothstep(0.,.08,vUv)*smoothstep(0.,.08,1.-vUv);
      float shade=1.+2.*(dot(normalize(n),sun)-dot(up,sun));
      gl_FragColor=vec4(texture2D(map,vUv).rgb*clamp(shade,.6,1.4)*1.1, e.x*e.y*fade); }`,
  });
  return new THREE.Mesh(g, m);
}

function puffTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const x = c.getContext("2d")!;
  for (let i = 0; i < 90; i++) {
    const a = Math.random() * 6.28;
    const d = Math.random() * 70;
    const r = 18 + Math.random() * 40;
    const cx = 128 + Math.cos(a) * d;
    const cy = 128 + Math.sin(a) * d * 0.7;
    const g = x.createRadialGradient(cx, cy, 0, cx, cy, r);
    g.addColorStop(0, "rgba(255,255,255,.14)");
    g.addColorStop(1, "rgba(255,255,255,0)");
    x.fillStyle = g;
    x.fillRect(0, 0, 256, 256);
  }
  return new THREE.CanvasTexture(c);
}

export default function DiveGlobe({
  progressRef,
  lat = 16.51,
  lon = 80.65,
  onFrameUpdate,
}: Props) {
  const host = useRef<HTMLDivElement>(null);
  const flare = useRef<HTMLDivElement>(null);
  const onFrameRef = useRef(onFrameUpdate);
  onFrameRef.current = onFrameUpdate;

  useEffect(() => {
    const el = host.current!;
    const isMobile = el.clientWidth < 860;
    const renderer = new THREE.WebGLRenderer({ antialias: !isMobile, powerPreference: "high-performance" });
    // Cap DPR to keep integrated GPUs silky smooth
    renderer.setPixelRatio(Math.min(devicePixelRatio, isMobile ? 1.25 : 1.5));
    renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
    el.appendChild(renderer.domElement);

    const maxAniso = Math.min(renderer.capabilities.getMaxAnisotropy(), 4);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, 1, 0.002, 2000);
    const loader = new THREE.TextureLoader();
    const loadCosmos = (file: string) => {
      const t = loader.load(`/assets/cosmos/${file}`);
      t.anisotropy = maxAniso;
      return t;
    };
    // Use fast 4K WebP Earth textures (~2.1 MB total vs 18.4 MB 8K JPEGs = 4x less VRAM!)
    const loadEarth = (file: string) => {
      const t = loader.load(`/assets/earth/${file}`);
      t.anisotropy = maxAniso;
      return t;
    };

    const AP = geo(15.9, 80.5);
    const sun = AP.clone().add(new THREE.Vector3(0.5, 0.35, 0.3)).normalize();

    const earth = new THREE.Mesh(
      new THREE.SphereGeometry(1, 96, 64),
      new THREE.ShaderMaterial({
        uniforms: {
          day: { value: loadEarth("day-4096.webp") },
          night: { value: loadEarth("night-4096.webp") },
          sun: { value: sun },
        },
        vertexShader: `varying vec2 vUv; varying vec3 n; varying vec3 w;
          void main(){ vUv=uv; n=normalize(position); w=(modelMatrix*vec4(position,1.)).xyz;
          gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`,
        fragmentShader: `uniform sampler2D day, night; uniform vec3 sun;
          varying vec2 vUv; varying vec3 n; varying vec3 w;
          void main(){ float d=dot(n,sun);
          vec3 c=mix(texture2D(night,vUv).rgb, texture2D(day,vUv).rgb, smoothstep(-.1,.25,d));
          float rim=pow(1.-max(dot(n,normalize(cameraPosition-w)),0.),3.);
          gl_FragColor=vec4(c+vec3(.25,.5,1.)*rim*.7,1.); }`,
      })
    );
    scene.add(earth);

    const clouds = new THREE.Mesh(
      new THREE.SphereGeometry(1.012, 64, 48),
      new THREE.MeshBasicMaterial({
        color: 0xffffff,
        alphaMap: loadEarth("clouds-4096.webp"),
        transparent: true,
        depthWrite: false,
      })
    );
    scene.add(clouds);

    const stars = new Float32Array(9000);
    for (let i = 0; i < stars.length; i += 3) {
      new THREE.Vector3()
        .randomDirection()
        .multiplyScalar(40 + Math.random() * 60)
        .toArray(stars, i);
    }
    const starGeo = new THREE.BufferGeometry().setAttribute(
      "position",
      new THREE.BufferAttribute(stars, 3)
    );
    scene.add(
      new THREE.Points(starGeo, new THREE.PointsMaterial({ size: 1.2, sizeAttenuation: false }))
    );

    const start = geo(12, 35);
    const turn = new THREE.Quaternion().setFromUnitVectors(start, AP);
    const north = new THREE.Vector3(0, 1, 0).addScaledVector(AP, -AP.y).normalize();

    const puffMap = puffTexture();
    const puffs = Array.from({ length: isMobile ? 36 : 64 }, () => {
      const s = new THREE.Sprite(
        new THREE.SpriteMaterial({ map: puffMap, transparent: true, depthWrite: false })
      );
      const dir = AP.clone()
        .addScaledVector(new THREE.Vector3().randomDirection(), 0.22)
        .normalize();
      s.position.copy(dir.multiplyScalar(1.22 + Math.random() * 0.35));
      s.scale.setScalar(0.04 + Math.random() * 0.09);
      scene.add(s);
      return s;
    });

    const pin = new THREE.Mesh(
      new THREE.SphereGeometry(0.0012, 16, 16),
      new THREE.MeshBasicMaterial({ color: 0x48a8ff })
    );
    scene.add(pin);

    // 1. Galaxy Scene (90k desktop / 30k mobile GPU points)
    const gScene = new THREE.Scene();
    const S = new THREE.Vector3(Math.cos(3.3) * 6, 0, Math.sin(3.3) * 6);
    const count = isMobile ? 12000 : 28000;
    const gp = new Float32Array(count * 3);
    const gc = new Float32Array(count * 3);
    const warm = new THREE.Color(1, 0.82, 0.55);
    const blue = new THREE.Color(0.45, 0.62, 1);
    const pink = new THREE.Color(1, 0.45, 0.6);
    const col = new THREE.Color();
    const bell = () => (Math.random() + Math.random() + Math.random() - 1.5) / 1.5;

    for (let i = 0; i < count; i++) {
      const core = i < count * 0.2;
      const r = core ? Math.abs(bell()) * 3 : Math.pow(Math.random(), 0.9) * 11;
      const a = core ? Math.random() * 6.283 : ((i % 4) * Math.PI) / 2 + r * 0.55 + bell() * 0.8;
      gp.set([Math.cos(a) * r, bell() * (core ? 1.2 : 0.35), Math.sin(a) * r], i * 3);
      col.copy(warm).lerp(blue, smooth(1.5, 7, r));
      if (!core && Math.random() < 0.03) col.copy(pink);
      col.multiplyScalar(0.35 + Math.random() * 0.65).toArray(gc, i * 3);
    }
    const gGeo = new THREE.BufferGeometry()
      .setAttribute("position", new THREE.BufferAttribute(gp, 3))
      .setAttribute("tint", new THREE.BufferAttribute(gc, 3));
    const gMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: { time: { value: 0 }, dpr: { value: renderer.getPixelRatio() } },
      vertexShader: `attribute vec3 tint; uniform float time, dpr; varying vec3 c;
        void main(){ float r=length(position.xz);
        float a=time*(.06/(1.+r*.3)-.06/2.8), k=cos(a), q=sin(a);
        vec3 p=vec3(position.x*k-position.z*q, position.y, position.x*q+position.z*k);
        vec4 mv=modelViewMatrix*vec4(p,1.); c=tint;
        gl_PointSize=clamp(36./-mv.z,1.,7.)*dpr; gl_Position=projectionMatrix*mv; }`,
      fragmentShader: `varying vec3 c; void main(){
        float a=smoothstep(.5,0.,length(gl_PointCoord-.5));
        gl_FragColor=vec4(c,a*.75); }`,
    });
    gScene.add(new THREE.Points(gGeo, gMat));

    const glow = (color: number, size: number, at: THREE.Vector3, parent: THREE.Scene) => {
      const g = new THREE.Sprite(
        new THREE.SpriteMaterial({
          map: puffMap,
          color,
          blending: THREE.AdditiveBlending,
          transparent: true,
          depthWrite: false,
        })
      );
      g.scale.setScalar(size);
      g.position.copy(at);
      parent.add(g);
    };
    glow(0xffd9a0, 7, new THREE.Vector3(), gScene);
    glow(0xfff2cc, 0.35, S, gScene);

    // Galaxy clusters + deep far-field galaxies around the Milky Way
    const aspect = el.clientWidth / Math.max(el.clientHeight, 1);
    addCluster(gScene, gp, gc, gMat, puffMap, aspect);

    // Real 8K Milky Way sky sphere behind Galaxy particles
    gScene.add(
      new THREE.Mesh(
        new THREE.SphereGeometry(85, 48, 32),
        new THREE.MeshBasicMaterial({
          map: loadCosmos("8k_stars_milky_way.jpg"),
          side: THREE.BackSide,
          depthWrite: false,
        })
      )
    );

    // 2. Solar System Scene — built so Earth aligns EXACTLY with Earth scene
    const sScene = new THREE.Scene();
    const E = sun.clone().multiplyScalar(-60);
    const twin = new THREE.Mesh(earth.geometry, earth.material);
    const twinClouds = new THREE.Mesh(clouds.geometry, clouds.material);
    twin.position.copy(E);
    twinClouds.position.copy(E);
    sScene.add(
      twin,
      twinClouds,
      new THREE.AmbientLight(0xffffff, 0.08),
      new THREE.PointLight(0xffffff, 3, 0, 0)
    );
    const sky = new THREE.Points(
      starGeo,
      new THREE.PointsMaterial({ size: 1.2, sizeAttenuation: false })
    );
    sky.scale.setScalar(8);
    sScene.add(sky);

    const sunBall = new THREE.Mesh(
      new THREE.SphereGeometry(8, 40, 28),
      new THREE.MeshBasicMaterial({ map: loadCosmos(PLANET_TEXTURES.sun) })
    );
    sScene.add(sunBall);
    glow(0xff9a30, 40, new THREE.Vector3(), sScene);
    glow(0xffe0a0, 22, new THREE.Vector3(), sScene);

    const flat = new THREE.Vector3(E.x, 0, E.z).normalize();
    const plane = new THREE.Quaternion().setFromUnitVectors(flat, E.clone().normalize());
    const planets = (
      [
        ["mercury", 22, 0.5, 0.5],
        ["venus", 40, 0.95, -0.4],
        ["mars", 82, 0.6, 0.3],
        ["jupiter", 115, 5, -0.25],
        ["saturn", 160, 4, 0.5],
        ["uranus", 205, 2.2, -0.6],
        ["neptune", 250, 2.1, 0.8],
      ] as const
    ).map(([name, dist, size, angle]) => {
      const m = new THREE.Mesh(
        new THREE.SphereGeometry(size, 32, 24),
        new THREE.MeshStandardMaterial({
          map: loadCosmos(PLANET_TEXTURES[name]),
          roughness: 1,
        })
      );
      sScene.add(m);
      if (name === "saturn") {
        const g = new THREE.RingGeometry(size * 1.25, size * 2.3, 128);
        const v = new THREE.Vector3();
        for (let i = 0; i < g.attributes.position.count; i++) {
          v.fromBufferAttribute(g.attributes.position, i);
          g.attributes.uv.setXY(i, (v.length() - size * 1.25) / (size * 1.05), 0.5);
        }
        const ring = new THREE.Mesh(
          g,
          new THREE.MeshBasicMaterial({
            map: loadCosmos(PLANET_TEXTURES.saturn_ring),
            side: THREE.DoubleSide,
            transparent: true,
          })
        );
        ring.rotation.x = -1.2;
        m.add(ring);
      }
      return { m, dist, angle };
    });

    let ap: THREE.Mesh | undefined;
    let dead = false;
    // Defer AP tile stitching briefly so the opening Galaxy frame renders immediately
    const apTimer = window.setTimeout(() => {
      buildAP(sun, maxAniso)
        .then((m) => {
          if (!dead) {
            ap = m;
            scene.add(m);
          }
        })
        .catch((err) => console.error(err));
    }, 60);

    let tabHidden = document.hidden;
    const onVis = () => {
      tabHidden = document.hidden;
    };
    document.addEventListener("visibilitychange", onVis);

    const resize = () => {
      renderer.setSize(el.clientWidth, Math.max(el.clientHeight, 1));
      camera.aspect = el.clientWidth / Math.max(el.clientHeight, 1);
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    resize();

    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const clock = new THREE.Clock();
    let g = progressRef.current;

    renderer.setAnimationLoop(() => {
      if (tabHidden) return;
      const dt = Math.min(clock.getDelta(), 0.05);
      const t = clock.elapsedTime;
      const before = g;
      g = THREE.MathUtils.damp(g, progressRef.current, 4, dt);
      const p = THREE.MathUtils.clamp((g - 0.45) / 0.55, 0, 1);
      const narrow = camera.aspect < 1 ? 1.5 : 1;

      const q = new THREE.Quaternion().slerp(turn, smooth(0, 0.6, p));
      const focus = start.clone().applyQuaternion(q);
      const alt = 2.6 * Math.pow(0.17 / 2.6, smooth(0, 1, p)) * narrow;
      const tilt = 0.75 * smooth(0.65, 1, p);
      const off = focus
        .clone()
        .multiplyScalar(Math.cos(tilt))
        .addScaledVector(north, -Math.sin(tilt));
      camera.position.copy(focus).addScaledVector(off, alt);
      if (!still) camera.position.x += Math.sin(t * 0.4) * alt * 0.004;
      camera.up.set(0, 1, 0);
      camera.lookAt(focus.clone().multiplyScalar(smooth(0.1, 0.6, p)));

      const speed = still || dt === 0 ? 0 : Math.min(Math.abs(g - before) / dt, 1);
      camera.fov = THREE.MathUtils.damp(camera.fov, 40 + speed * 25, 5, dt);
      camera.updateProjectionMatrix();

      if (!still) clouds.rotation.y += dt * 0.004;
      (clouds.material as THREE.MeshBasicMaterial).opacity = 1 - smooth(0.5, 0.72, p);
      const veil = smooth(0.4, 0.55, p) * (1 - smooth(0.78, 0.9, p));
      puffs.forEach((s) => {
        const near = camera.position.distanceTo(s.position);
        s.material.opacity = veil * smooth(0.01, 0.08, near);
        s.visible = veil > 0.01;
      });
      if (ap) (ap.material as THREE.ShaderMaterial).uniforms.fade.value = smooth(0.45, 0.65, p);

      pin.position.copy(geo(lat, lon, 1.004));
      pin.visible = p > 0.75;
      pin.scale.setScalar(1 + 0.3 * Math.sin(t * 4));
      twinClouds.rotation.copy(clouds.rotation);

      let view = scene;
      if (g < 0.25) {
        view = gScene;
        const u = g / 0.25;
        const at = S.clone().multiplyScalar(smooth(0, 0.55, u));
        const dist = 24 * narrow * Math.pow(0.1 / (24 * narrow), smooth(0, 1, u));
        camera.position.set(0, 0.6, 0.8).multiplyScalar(dist).add(at);
        camera.lookAt(at);
        gMat.uniforms.time.value = still ? 0 : t;
      } else if (g < 0.45) {
        view = sScene;
        const u = smooth(0, 1, (g - 0.25) / 0.2);
        const from = E.clone().setLength(13).add(new THREE.Vector3(0, 3, 0));
        const to = E.clone().addScaledVector(start, 1 + 2.6 * narrow);
        const via = E.clone().addScaledVector(start, 35);
        camera.position.copy(new THREE.QuadraticBezierCurve3(from, via, to).getPoint(u));
        camera.lookAt(E.clone().multiplyScalar(smooth(0, 0.55, u)));
        if (!still) sunBall.rotation.y += dt * 0.03;
        planets.forEach(({ m, dist, angle }, i) => {
          const a = angle + (still ? 0 : (t * 0.25) / Math.sqrt(dist));
          m.position
            .copy(flat)
            .multiplyScalar(dist)
            .applyAxisAngle(new THREE.Vector3(0, 1, 0), a)
            .applyQuaternion(plane);
          if (!still) m.rotation.y += dt * (0.1 + i * 0.01);
        });
      }

      // Sun glare covers the jump from galaxy to solar system
      if (flare.current) {
        flare.current.style.opacity = String(
          smooth(0.2, 0.25, g) * (1 - smooth(0.25, 0.31, g))
        );
      }

      onFrameRef.current?.(g, 0);
      renderer.render(view, camera);
    });

    return () => {
      dead = true;
      window.clearTimeout(apTimer);
      document.removeEventListener("visibilitychange", onVis);
      renderer.setAnimationLoop(null);
      ro.disconnect();
      [scene, gScene, sScene].forEach((sc) =>
        sc.traverse((o) => {
          const m = o as THREE.Mesh;
          m.geometry?.dispose();
          (m.material as THREE.Material | undefined)?.dispose();
        })
      );
      renderer.dispose();
      el.replaceChildren();
    };
  }, [lat, lon, progressRef]);

  return (
    <div style={{ position: "fixed", inset: 0, background: "#000" }}>
      <div ref={host} style={{ position: "absolute", inset: 0 }} />
      <div
        ref={flare}
        style={{
          position: "absolute",
          inset: 0,
          opacity: 0,
          pointerEvents: "none",
          background: "radial-gradient(circle, #fff 20%, #ffe2a8 55%, #ff9a30 100%)",
        }}
      />
      <small
        style={{
          position: "absolute",
          right: 8,
          top: 72,
          color: "#fff",
          opacity: 0.6,
          fontSize: 10,
        }}
      >
        Sentinel-2 cloudless (s2maps.eu) by EOX, contains modified Copernicus Sentinel data 2016
        &amp; 2017. Elevation: Mapzen Terrain Tiles. Planets: Solar System Scope, CC BY 4.0.
      </small>
    </div>
  );
}
