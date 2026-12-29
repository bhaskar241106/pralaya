import { useEffect, useRef } from "react";
import * as THREE from "three";

interface GlobeCanvasProps {
  scrollProgress: number; // 0..1 across landing scroll story
}

const AP_LAT = 16.5062;
const AP_LON = 80.648;

function latLonToVec3(lat: number, lon: number, radius: number): THREE.Vector3 {
  const phi = THREE.MathUtils.degToRad(90 - lat);
  const theta = THREE.MathUtils.degToRad(lon + 180);
  return new THREE.Vector3(
    -radius * Math.sin(phi) * Math.cos(theta),
    radius * Math.cos(phi),
    radius * Math.sin(phi) * Math.sin(theta)
  );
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
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(
      38,
      container.clientWidth / Math.max(container.clientHeight, 1),
      0.1,
      100
    );

    const EARTH_R = 1.0;
    const globeGroup = new THREE.Group();
    scene.add(globeGroup);

    // Load Earth textures copied from H-E-R-O
    const loader = new THREE.TextureLoader();
    const texDay = loader.load("/assets/earth/day-4096.webp");
    const texNight = loader.load("/assets/earth/night-4096.webp");
    const texClouds = loader.load("/assets/earth/clouds-4096.webp");
    const texClear = loader.load("/assets/earth/region-clear.webp");
    const texStorm = loader.load("/assets/earth/region-storm.webp");

    [texDay, texNight, texClouds, texClear, texStorm].forEach((t) => {
      t.colorSpace = THREE.SRGBColorSpace;
      t.anisotropy = 4;
    });

    const siteVec = latLonToVec3(AP_LAT, AP_LON, 1.0).normalize();
    const northAxis = new THREE.Vector3(0, 1, 0);
    const eastVec = new THREE.Vector3().crossVectors(northAxis, siteVec).normalize();
    const northVec = new THREE.Vector3().crossVectors(siteVec, eastVec).normalize();

    const sunDir = new THREE.Vector3(0.7, 0.35, 0.62).normalize();

    const earthMat = new THREE.ShaderMaterial({
      toneMapped: false,
      uniforms: {
        uDay: { value: texDay },
        uNight: { value: texNight },
        uCloud: { value: texClouds },
        uClear: { value: texClear },
        uStorm: { value: texStorm },
        uSunL: { value: sunDir.clone() },
        uCamL: { value: new THREE.Vector3(0, 0, 3) },
        uTime: { value: 0 },
        uStormMix: { value: 0.0 },
        uRing: { value: 0.0 },
        uRingKm: { value: 420.0 },
        uSite: { value: siteVec },
        uE: { value: eastVec },
        uN: { value: northVec },
        uRegOrigin: { value: new THREE.Vector2(AP_LON - 6.0, AP_LAT + 6.0) },
      },
      vertexShader: /* glsl */ `
        varying vec3 vN;
        varying vec2 vUv;
        void main() {
          vN = normalize(position);
          vUv = uv;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform sampler2D uDay, uNight, uCloud, uClear, uStorm;
        uniform vec3 uSunL, uCamL, uSite, uE, uN;
        uniform vec2 uRegOrigin;
        uniform float uTime, uStormMix, uRing, uRingKm;
        varying vec3 vN;
        varying vec2 vUv;

        void main() {
          vec3 n = normalize(vN);
          float ndl = dot(n, uSunL);
          vec3 view = normalize(uCamL - n);

          vec3 day = texture2D(uDay, vUv).rgb;
          float lat = degrees(asin(clamp(n.y, -1.0, 1.0)));
          float lon = degrees(atan(n.z, -n.x)) - 180.0;
          if (lon < -180.0) lon += 360.0;

          vec2 r = vec2((lon - uRegOrigin.x) / 12.0, (uRegOrigin.y - lat) / 12.0);
          vec2 e = min(r, 1.0 - r);
          float edge = smoothstep(0.0, 0.2, min(e.x, e.y));
          float storm = 0.0;
          if (edge > 0.0 && uStormMix > 0.01) {
            day = mix(day, texture2D(uClear, r).rgb, edge * 0.8);
            vec3 s = texture2D(uStorm, r).rgb;
            storm = (1.0 - smoothstep(0.24, 0.49, length(r - vec2(0.5, 0.47)))) * uStormMix;
            day = mix(day, s * 0.95, storm);
          }

          float water = smoothstep(0.012, 0.05, day.b - day.r) * (1.0 - storm);
          day = day * 1.15 + water * vec3(0.005, 0.02, 0.05);
          float lit = smoothstep(-0.15, 0.55, ndl);
          vec3 h = normalize(uSunL + view);
          float spec = pow(max(dot(n, h), 0.0), 54.0) * water * 0.28;

          float cl = texture2D(uCloud, vUv + vec2(uTime * 0.003, 0.0)).r;
          cl = smoothstep(0.08, 0.84, cl) * (1.0 - storm * 0.6);

          vec3 col = day * (0.025 + 1.12 * lit) + spec * vec3(1.0, 0.88, 0.72) * lit;
          col = mix(col, vec3(0.92, 0.95, 1.0) * (0.02 + 0.95 * lit), cl * 0.82);

          float nightMask = 1.0 - smoothstep(-0.22, 0.08, ndl);
          float city = max(texture2D(uNight, vUv).r - 0.05, 0.0) * 1.15;
          col += nightMask * (1.0 - cl * 0.75) * (city * vec3(1.0, 0.65, 0.28) * 1.4 + day * vec3(0.01, 0.018, 0.04));

          // Atmospheric Fresnel rim glow
          float rim = pow(1.0 - max(dot(n, view), 0.0), 3.1);
          col += rim * vec3(0.22, 0.52, 0.98) * 0.92;

          // Pulsing Andhra Pradesh radar sweep ring
          float km = length(n - uSite) * 6371.0;
          if (uRing > 0.01) {
            float ring = 1.0 - smoothstep(10.0, 32.0, abs(km - uRingKm));
            float p = fract(uTime * 0.35);
            float pulse = (1.0 - smoothstep(12.0, 48.0, abs(km - uRingKm * p))) * (1.0 - p) * 0.85;
            float a = atan(dot(n, uE), dot(n, uN)) / 6.2831853;
            float sweep = km < uRingKm ? pow(1.0 - fract(uTime * 0.22 - a), 6.0) * 0.38 : 0.0;
            col += uRing * (ring * 0.95 + pulse + sweep) * vec3(0.98, 0.36, 0.14);
          }

          gl_FragColor = vec4(col, 1.0);
          #include <colorspace_fragment>
        }
      `,
    });

    const earthMesh = new THREE.Mesh(new THREE.SphereGeometry(EARTH_R, 128, 96), earthMat);
    globeGroup.add(earthMesh);

    // Outer atmospheric halo sphere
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
          float intensity = pow(0.68 - dot(vN, vec3(0.0, 0.0, 1.0)), 3.2);
          gl_FragColor = vec4(0.24, 0.56, 1.0, 1.0) * max(intensity, 0.0) * 0.85;
        }
      `,
    });
    const atmosMesh = new THREE.Mesh(new THREE.SphereGeometry(EARTH_R * 1.14, 64, 48), atmosMat);
    globeGroup.add(atmosMesh);

    // Subtle orbital telemetry ring + AP beacon pin
    const beacon = new THREE.Mesh(
      new THREE.SphereGeometry(0.018, 16, 16),
      new THREE.MeshBasicMaterial({ color: "#ff5a1f" })
    );
    beacon.position.copy(siteVec.clone().multiplyScalar(EARTH_R + 0.012));
    globeGroup.add(beacon);

    // Starfield backdrop
    const starCount = 900;
    const starPos = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i += 1) {
      const r = 14 + Math.random() * 20;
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
      new THREE.PointsMaterial({ color: "#cbd5e1", size: 0.055, transparent: true, opacity: 0.7 })
    );
    scene.add(stars);

    // Align globe to face India / Andhra Pradesh smoothly
    const apQuat = new THREE.Quaternion().setFromUnitVectors(
      siteVec.clone().normalize(),
      new THREE.Vector3(0, 0, 1)
    );
    const invGroupQuat = new THREE.Quaternion();
    const spinQuat = new THREE.Quaternion();
    const yAxis = new THREE.Vector3(0, 1, 0);

    let rafId = 0;
    const clock = new THREE.Clock();

    const renderFrame = () => {
      rafId = requestAnimationFrame(renderFrame);
      const t = clock.getElapsedTime();
      const p = THREE.MathUtils.clamp(progressRef.current, 0, 1);

      // Scroll drives camera flight: Orbit -> AP Coastline Focus -> Storm Radar Zoom
      const camZ = THREE.MathUtils.lerp(3.15, 1.72, Math.min(p * 1.45, 1.0));
      const camX = THREE.MathUtils.lerp(-0.35, 0.28, Math.sin(p * Math.PI));
      const camY = THREE.MathUtils.lerp(0.18, 0.08, p);
      camera.position.set(camX, camY, camZ);
      camera.lookAt(THREE.MathUtils.lerp(0.18, 0.0, p), 0, 0);

      // Gentle auto-spin when at top, locking cleanly onto Andhra Pradesh on scroll
      const autoSpin = (1 - Math.min(p * 2.2, 1.0)) * (t * 0.14) - 0.18;
      spinQuat.setFromAxisAngle(yAxis, autoSpin);
      globeGroup.quaternion.copy(apQuat).multiply(spinQuat);

      invGroupQuat.copy(globeGroup.quaternion).invert();
      earthMat.uniforms.uTime.value = t;
      earthMat.uniforms.uSunL.value.copy(sunDir).applyQuaternion(invGroupQuat);
      earthMat.uniforms.uCamL.value.copy(camera.position).applyQuaternion(invGroupQuat);
      earthMat.uniforms.uStormMix.value = THREE.MathUtils.smoothstep(p, 0.18, 0.55);
      earthMat.uniforms.uRing.value = THREE.MathUtils.smoothstep(p, 0.1, 0.35);

      stars.rotation.y = t * 0.01;
      renderer.render(scene, camera);
    };
    renderFrame();

    const handleResize = () => {
      if (!container) return;
      const w = container.clientWidth;
      const h = Math.max(container.clientHeight, 1);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    window.addEventListener("resize", handleResize);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", handleResize);
      renderer.dispose();
    };
  }, []);

  return <div ref={mountRef} className="globe-stage" aria-hidden="true" />;
}
