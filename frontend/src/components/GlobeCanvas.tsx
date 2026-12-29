import { useEffect, useRef } from "react";
import * as THREE from "three";

interface GlobeCanvasProps {
  scrollProgress: number; // 0..1 across landing scroll story
}

interface BordersPayload {
  borders?: [number, number][][];
  india?: [number, number][][];
}

const D = Math.PI / 180;
const AP_LAT = 16.5062;
const AP_LON = 80.648;
const VIZAG_LAT = 17.7105;
const VIZAG_LON = 83.3168;
const KAKINADA_LAT = 16.9522;
const KAKINADA_LON = 82.2485;

/** Exact H-E-R-O globe-local unit vector for (lat, lon), +y = North Pole. */
function ll(lat: number, lon: number, out = new THREE.Vector3()): THREE.Vector3 {
  const p = lat * D;
  const l = lon * D;
  return out.set(Math.cos(p) * Math.cos(l), Math.sin(p), -Math.cos(p) * Math.sin(l));
}

export function GlobeCanvas({ scrollProgress }: GlobeCanvasProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const progressRef = useRef(scrollProgress);
  progressRef.current = scrollProgress;

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(container.clientWidth, Math.max(container.clientHeight, 1));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(
      36,
      container.clientWidth / Math.max(container.clientHeight, 1),
      0.08,
      100
    );

    const EARTH_R = 1.0;
    const globeGroup = new THREE.Group();
    scene.add(globeGroup);

    const loader = new THREE.TextureLoader();
    const loadMap = (url: string) => {
      const t = loader.load(url);
      t.flipY = false;
      t.colorSpace = THREE.SRGBColorSpace;
      t.anisotropy = 4;
      t.wrapS = THREE.RepeatWrapping;
      return t;
    };

    const texDay = loadMap("/assets/earth/day-4096.webp");
    const texNight = loadMap("/assets/earth/night-4096.webp");
    const texClouds = loadMap("/assets/earth/clouds-4096.webp");

    const siteU = ll(AP_LAT, AP_LON).normalize();
    const siteE = new THREE.Vector3(-Math.sin(AP_LON * D), 0, -Math.cos(AP_LON * D)).normalize();
    const siteN = new THREE.Vector3().crossVectors(siteU, siteE).normalize();

    const sunDir = new THREE.Vector3(0.76, 0.28, 0.58).normalize();

    const earthMat = new THREE.ShaderMaterial({
      toneMapped: false,
      uniforms: {
        uDay: { value: texDay },
        uNight: { value: texNight },
        uCloud: { value: texClouds },
        uSunL: { value: sunDir.clone() },
        uCamL: { value: new THREE.Vector3(0, 0, 3) },
        uTime: { value: 0 },
        uStormMix: { value: 0 },
        uRing: { value: 0 },
        uRingKm: { value: 520.0 },
        uSite: { value: siteU },
        uE: { value: siteE },
        uN: { value: siteN },
      },
      vertexShader: /* glsl */ `
        varying vec3 vN;
        varying vec2 vUv;
        void main() {
          vN = normalize(position);
          vUv = vec2(uv.x, 1.0 - uv.y);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform sampler2D uDay, uNight, uCloud;
        uniform vec3 uSunL, uCamL, uSite, uE, uN;
        uniform float uTime, uStormMix, uRing, uRingKm;
        varying vec3 vN;
        varying vec2 vUv;

        void main() {
          vec3 n = normalize(vN);
          float ndl = dot(n, uSunL);
          vec3 view = normalize(uCamL - n);

          vec3 day = texture2D(uDay, vUv).rgb;
          float water = smoothstep(0.012, 0.05, day.b - day.r);
          day = day * 1.18 + water * vec3(0.004, 0.018, 0.048);

          float lit = smoothstep(-0.14, 0.55, ndl);
          vec3 h = normalize(uSunL + view);
          float spec = pow(max(dot(n, h), 0.0), 60.0) * water * 0.30;

          float cl = texture2D(uCloud, vUv + vec2(uTime * 0.0018, 0.0)).r;
          float shade = texture2D(uCloud, vUv + vec2(uTime * 0.0018 + 0.0022, 0.0009)).r;
          cl = smoothstep(0.08, 0.85, cl);

          // Procedural Bay of Bengal cyclone spiral emphasis when zooming in
          float km = length(n - uSite) * 6371.0;
          float stormBand = (1.0 - smoothstep(140.0, 760.0, km)) * uStormMix;
          vec3 col = day * (1.0 - 0.38 * shade) * (0.015 + 1.12 * lit) + spec * vec3(1.0, 0.86, 0.68) * lit;
          col = mix(col, col * vec3(0.68, 0.80, 0.96), stormBand * 0.45);
          col = mix(col, vec3(0.92, 0.95, 1.0) * (0.02 + 0.96 * lit), cl * (0.78 + 0.16 * stormBand));

          // Dusk rim + Night city lights
          float dusk = smoothstep(-0.16, 0.02, ndl) * (1.0 - smoothstep(0.02, 0.32, ndl));
          col *= mix(vec3(1.0), vec3(1.22, 0.84, 0.66), dusk * 0.48);

          float nightMask = 1.0 - smoothstep(-0.22, 0.06, ndl);
          float city = max(texture2D(uNight, vUv).r - 0.05, 0.0) * 1.12;
          col += nightMask * (1.0 - cl * 0.78) * (city * vec3(1.0, 0.66, 0.32) * 1.4 + day * vec3(0.01, 0.018, 0.036));

          // Atmospheric Fresnel blue horizon
          float rim = pow(1.0 - max(dot(n, view), 0.0), 3.1);
          col += rim * vec3(0.22, 0.56, 1.0) * smoothstep(-0.35, 0.48, ndl) * 0.95;

          // H-E-R-O Signal-Blue Radar Sweep centered over Andhra Pradesh coast
          if (uRing > 0.01) {
            float ring = 1.0 - smoothstep(9.0, 26.0, abs(km - uRingKm));
            float inner = (1.0 - smoothstep(8.0, 22.0, abs(km - uRingKm * 0.5))) * 0.42;
            float p = fract(uTime * 0.24);
            float pulse = (1.0 - smoothstep(10.0, 38.0, abs(km - uRingKm * p))) * (1.0 - p) * 0.8;
            float a = atan(dot(n, uE), dot(n, uN)) / 6.2831853;
            float sweep = km < uRingKm ? pow(1.0 - fract(uTime * 0.16 - a), 6.5) * 0.36 : 0.0;
            col += uRing * (ring * 0.95 + inner + pulse + sweep) * vec3(0.28, 0.66, 1.0);
          }

          gl_FragColor = vec4(col, 1.0);
          #include <colorspace_fragment>
        }
      `,
    });

    const earthMesh = new THREE.Mesh(new THREE.SphereGeometry(EARTH_R, 128, 96), earthMat);
    globeGroup.add(earthMesh);

    // Outer BackSide atmospheric scattering shell
    const atmosMat = new THREE.ShaderMaterial({
      side: THREE.BackSide,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: /* glsl */ `
        varying vec3 vN;
        void main() {
          vN = normalize(normalMatrix * normal);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        varying vec3 vN;
        void main() {
          float intensity = pow(0.67 - dot(vN, vec3(0.0, 0.0, 1.0)), 3.2);
          gl_FragColor = vec4(0.24, 0.58, 1.0, 1.0) * max(intensity, 0.0) * 0.92;
        }
      `,
    });
    const atmosMesh = new THREE.Mesh(new THREE.SphereGeometry(EARTH_R * 1.13, 64, 48), atmosMat);
    globeGroup.add(atmosMesh);

    // Coastal AP Sentinel Beacons (Vijayawada HQ, Vizag Port, Kakinada Delta)
    const addBeacon = (lat: number, lon: number, color: string, size: number) => {
      const mesh = new THREE.Mesh(
        new THREE.SphereGeometry(size, 16, 16),
        new THREE.MeshBasicMaterial({ color })
      );
      mesh.position.copy(ll(lat, lon).multiplyScalar(EARTH_R + 0.011));
      globeGroup.add(mesh);
      return mesh;
    };
    const vijayawadaPin = addBeacon(AP_LAT, AP_LON, "#48a8ff", 0.0075);
    const vizagPin = addBeacon(VIZAG_LAT, VIZAG_LON, "#fb923c", 0.0055);
    const kakinadaPin = addBeacon(KAKINADA_LAT, KAKINADA_LON, "#fb923c", 0.0055);

    // Async load crisp vector coastlines & India state outlines from H-E-R-O borders.json
    const borderMatWorld = new THREE.LineBasicMaterial({
      color: "#769ec9",
      transparent: true,
      opacity: 0.12,
      depthWrite: false,
      toneMapped: false,
    });
    const borderMatIndia = new THREE.LineBasicMaterial({
      color: "#7cc4ff",
      transparent: true,
      opacity: 0.25,
      depthWrite: false,
      toneMapped: false,
    });

    let cancelled = false;
    fetch("/assets/earth/borders.json")
      .then((res) => (res.ok ? res.json() : null))
      .then((data: BordersPayload | null) => {
        if (!data || cancelled) return;
        const buildLines = (lists: [number, number][][] | undefined, mat: THREE.LineBasicMaterial) => {
          if (!lists || lists.length === 0) return;
          const pts: number[] = [];
          const a = new THREE.Vector3();
          const b = new THREE.Vector3();
          for (const poly of lists) {
            for (let i = 1; i < poly.length; i += 1) {
              ll(poly[i - 1][1], poly[i - 1][0], a).multiplyScalar(EARTH_R + 0.0035);
              ll(poly[i][1], poly[i][0], b).multiplyScalar(EARTH_R + 0.0035);
              pts.push(a.x, a.y, a.z, b.x, b.y, b.z);
            }
          }
          const geo = new THREE.BufferGeometry();
          geo.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
          const segs = new THREE.LineSegments(geo, mat);
          segs.renderOrder = 2;
          globeGroup.add(segs);
        };
        buildLines(data.borders, borderMatWorld);
        buildLines(data.india, borderMatIndia);
      })
      .catch(() => {
        // Optional border vector layer
      });

    // Clean deep-space starfield
    const starCount = 1100;
    const starPos = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i += 1) {
      const r = 14 + Math.random() * 22;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      starPos[i * 3] = r * Math.sin(phi) * Math.cos(theta);
      starPos[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
      starPos[i * 3 + 2] = r * Math.cos(phi);
    }
    const starGeo = new THREE.BufferGeometry();
    starGeo.setAttribute("position", new THREE.BufferAttribute(starPos, 3));
    const stars = new THREE.Points(
      starGeo,
      new THREE.PointsMaterial({ color: "#dbeafe", size: 0.052, transparent: true, opacity: 0.65 })
    );
    scene.add(stars);

    // Orient globe cleanly so India & Andhra Pradesh (siteU) face +Z
    const northAxis = new THREE.Vector3(0, 1, 0);
    const rotBasis = new THREE.Matrix4().makeBasis(siteE, siteN, siteU).transpose();
    const apQuat = new THREE.Quaternion().setFromRotationMatrix(rotBasis);

    const invGroupQuat = new THREE.Quaternion();
    const spinQuat = new THREE.Quaternion();
    const tiltQuat = new THREE.Quaternion();
    const xAxis = new THREE.Vector3(1, 0, 0);

    let rafId = 0;
    const clock = new THREE.Clock();

    const renderFrame = () => {
      rafId = requestAnimationFrame(renderFrame);
      const t = clock.getElapsedTime();
      const p = THREE.MathUtils.clamp(progressRef.current, 0, 1);
      const w = container.clientWidth;
      const mobile = w < 860;

      // Camera choreography:
      // Top of page: global view on right side so left editorial hero shines
      // Scroll 0.2 -> 1.0: dive smoothly toward AP coastline + gentle horizon tilt
      const zoomEase = THREE.MathUtils.smoothstep(p, 0.04, 0.92);
      const camZ = THREE.MathUtils.lerp(mobile ? 3.55 : 2.95, mobile ? 2.1 : 1.54, zoomEase);
      const camY = THREE.MathUtils.lerp(0.14, -0.18, zoomEase);
      const camX = THREE.MathUtils.lerp(mobile ? 0.0 : -0.34, mobile ? 0.0 : -0.16, zoomEase);
      camera.position.set(camX, camY, camZ);

      const lookX = THREE.MathUtils.lerp(mobile ? 0.0 : -0.36, mobile ? 0.0 : -0.12, zoomEase);
      const lookY = THREE.MathUtils.lerp(0.0, 0.08, zoomEase);
      camera.lookAt(lookX, lookY, 0);

      // Gentle orbital spin at p=0 that locks cleanly onto Andhra Pradesh on scroll
      const autoSpin = (1 - Math.min(p * 2.4, 1.0)) * Math.sin(t * 0.18) * 0.22 - (1 - zoomEase) * 0.18;
      spinQuat.setFromAxisAngle(northAxis, autoSpin);
      tiltQuat.setFromAxisAngle(xAxis, zoomEase * 0.14);
      globeGroup.quaternion.copy(tiltQuat).multiply(apQuat).multiply(spinQuat);

      invGroupQuat.copy(globeGroup.quaternion).invert();
      earthMat.uniforms.uTime.value = t;
      earthMat.uniforms.uSunL.value.copy(sunDir).applyQuaternion(invGroupQuat);
      earthMat.uniforms.uCamL.value.copy(camera.position).applyQuaternion(invGroupQuat);
      earthMat.uniforms.uStormMix.value = THREE.MathUtils.smoothstep(p, 0.16, 0.65);
      earthMat.uniforms.uRing.value = THREE.MathUtils.smoothstep(p, 0.05, 0.32);
      earthMat.uniforms.uRingKm.value = THREE.MathUtils.lerp(620.0, 210.0, zoomEase);

      borderMatWorld.opacity = THREE.MathUtils.lerp(0.14, 0.32, zoomEase);
      borderMatIndia.opacity = THREE.MathUtils.lerp(0.28, 0.72, zoomEase);

      const pulseScale = 1 + Math.sin(t * 3.2) * 0.22;
      vijayawadaPin.scale.setScalar(pulseScale);
      vizagPin.scale.setScalar(1 + Math.cos(t * 2.7) * 0.18);
      kakinadaPin.scale.setScalar(1 + Math.sin(t * 2.9 + 1.0) * 0.18);

      stars.rotation.y = t * 0.008;
      renderer.render(scene, camera);
    };
    renderFrame();

    const handleResize = () => {
      if (!container) return;
      const rw = container.clientWidth;
      const rh = Math.max(container.clientHeight, 1);
      camera.aspect = rw / rh;
      camera.updateProjectionMatrix();
      renderer.setSize(rw, rh);
    };
    window.addEventListener("resize", handleResize);

    return () => {
      cancelled = true;
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", handleResize);
      renderer.dispose();
    };
  }, []);

  return <div ref={mountRef} className="globe-stage" aria-hidden="true" />;
}
