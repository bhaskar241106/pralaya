import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { AndhraStage } from "./AndhraStage";
import {
  GALAXY_CAMERA_CURVE,
  GALAXY_LOOK_CURVE,
  getStageWeights,
  SOLAR_CAMERA_CURVE,
  SOLAR_LOOK_CURVE,
} from "./cameraTimeline";
import { EarthStage } from "./EarthStage";
import { GalaxyStage } from "./GalaxyStage";
import { IndiaStage } from "./IndiaStage";
import {
  damp,
  detectWebGL,
  isMobileViewport,
  prefersReducedMotion,
  smoothstep,
} from "./shared";
import { SolarSystemStage } from "./SolarSystemStage";
import { TransitEffects } from "./TransitEffects";

interface CosmosCanvasProps {
  /** Ref holding target scroll progress (0..1) — NEVER React state. */
  progressRef: React.MutableRefObject<number>;
  focusLat?: number;
  focusLon?: number;
  /** Direct DOM updater called inside rAF without triggering React re-renders. */
  onFrameUpdate?: (dampedProgress: number, skyLightness: number) => void;
}

export function CosmosCanvas({
  progressRef,
  focusLat = 16.5062,
  focusLon = 80.648,
  onFrameUpdate,
}: CosmosCanvasProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [noWebGL, setNoWebGL] = useState(false);

  const focusRef = useRef({ lat: focusLat, lon: focusLon });
  focusRef.current = { lat: focusLat, lon: focusLon };
  const onFrameRef = useRef(onFrameUpdate);
  onFrameRef.current = onFrameUpdate;

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    if (!detectWebGL()) {
      setNoWebGL(true);
      return;
    }

    const reducedMotion = prefersReducedMotion();
    const renderer = new THREE.WebGLRenderer({
      antialias: !isMobileViewport(),
      alpha: true,
      powerPreference: "high-performance",
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(container.clientWidth, Math.max(container.clientHeight, 1));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.06;

    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(
      38,
      container.clientWidth / Math.max(container.clientHeight, 1),
      0.05,
      120
    );

    const maxAniso = renderer.capabilities.getMaxAnisotropy();

    // Create all nested local-unit stages once (zero pop-in, instant reversible scroll)
    const galaxy = new GalaxyStage();
    const solar = new SolarSystemStage();
    const earth = new EarthStage(maxAniso, focusRef.current.lat, focusRef.current.lon);
    const india = new IndiaStage();
    const andhra = new AndhraStage(maxAniso);
    const transit = new TransitEffects();

    scene.add(galaxy.group);
    scene.add(solar.group);
    scene.add(earth.group);
    scene.add(india.group);
    scene.add(andhra.group);
    // Attach transit fly-through effects directly to the camera rig
    camera.add(transit.group);
    scene.add(camera);

    let lastFocusKey = `${focusRef.current.lat},${focusRef.current.lon}`;

    // Smooth pointer parallax
    const pointerTarget = { x: 0, y: 0 };
    const pointerSmooth = { x: 0, y: 0 };
    const onPointerMove = (e: PointerEvent) => {
      if (reducedMotion) return;
      pointerTarget.x = (e.clientX / Math.max(window.innerWidth, 1) - 0.5) * 2;
      pointerTarget.y = (e.clientY / Math.max(window.innerHeight, 1) - 0.5) * 2;
    };
    window.addEventListener("pointermove", onPointerMove, { passive: true });

    // Background color smoothly blends from deep cosmos (#050814) → Arctic sky (#eef4fb)
    const spaceBg = new THREE.Color("#040711");
    const arcticBg = new THREE.Color("#e8f0f9");
    const tmpBg = new THREE.Color();

    // Camera blending vectors
    const camPos = new THREE.Vector3();
    const camLook = new THREE.Vector3();
    const gPos = new THREE.Vector3();
    const gLook = new THREE.Vector3();
    const sPos = new THREE.Vector3();
    const sLook = new THREE.Vector3();
    const ePos = new THREE.Vector3();
    const eLook = new THREE.Vector3();
    const aPos = new THREE.Vector3();
    const aLook = new THREE.Vector3();

    let dampedProgress = progressRef.current;
    let prevProgress = dampedProgress;
    let currentFov = 38;
    let currentRoll = 0;
    const baseDpr = Math.min(window.devicePixelRatio || 1, 2);
    let activeDpr = baseDpr;
    let slowFrameCount = 0;
    let time = 0;
    let lastNow = performance.now();
    let rafId = 0;
    let hidden = document.hidden;

    const onVisibility = () => {
      hidden = document.hidden;
      if (!hidden) lastNow = performance.now();
    };
    document.addEventListener("visibilitychange", onVisibility);

    const onResize = () => {
      if (!container) return;
      const rw = container.clientWidth;
      const rh = Math.max(container.clientHeight, 1);
      camera.aspect = rw / rh;
      camera.updateProjectionMatrix();
      renderer.setSize(rw, rh);
    };
    window.addEventListener("resize", onResize);

    const renderLoop = (now: number) => {
      rafId = requestAnimationFrame(renderLoop);
      if (hidden) return;

      const dt = Math.min((now - lastNow) / 1000, 0.05);
      lastNow = now;
      if (!reducedMotion) time += dt;

      // Adaptive DPR: lower gently only if sustained frame rate drops below ~42fps
      if (dt > 0.024) {
        slowFrameCount += 1;
        if (slowFrameCount > 35 && activeDpr > 1.0) {
          activeDpr = Math.max(1.0, activeDpr - 0.25);
          renderer.setPixelRatio(activeDpr);
          slowFrameCount = 0;
        }
      } else {
        slowFrameCount = Math.max(0, slowFrameCount - 1);
      }

      // Update live GPS / GeoIP sector pin if resolved asynchronously
      const fKey = `${focusRef.current.lat},${focusRef.current.lon}`;
      if (fKey !== lastFocusKey) {
        lastFocusKey = fKey;
        earth.setFocus(focusRef.current.lat, focusRef.current.lon);
      }

      // Frame-rate independent damping toward target scroll progress
      prevProgress = dampedProgress;
      dampedProgress = reducedMotion
        ? progressRef.current
        : damp(dampedProgress, progressRef.current, 6.2, dt);
      const speed = Math.abs(dampedProgress - prevProgress) / Math.max(dt, 0.008);

      pointerSmooth.x = damp(pointerSmooth.x, pointerTarget.x, 4.0, dt);
      pointerSmooth.y = damp(pointerSmooth.y, pointerTarget.y, 4.0, dt);

      const w = getStageWeights(dampedProgress);
      const mobile = isMobileViewport();

      // Update stages
      galaxy.update(time, dt, dampedProgress, w.galaxy, speed);
      solar.update(time, dt, dampedProgress, w.solar, speed);
      earth.update(time, dt, dampedProgress, w.earth * (1 - smoothstep(0.76, 0.86, dampedProgress)), speed);
      india.update(time, dt, dampedProgress, w.india, speed);
      andhra.update(time, dt, dampedProgress, w.andhra, speed);

      // Compute continuous camera position & target across nested spaces
      GALAXY_CAMERA_CURVE.getPoint(w.localGalaxy, gPos);
      GALAXY_LOOK_CURVE.getPoint(w.localGalaxy, gLook);

      SOLAR_CAMERA_CURVE.getPoint(w.localSolar, sPos);
      SOLAR_LOOK_CURVE.getPoint(w.localSolar, sLook);

      // Earth → India logarithmic dive
      const eDive = smoothstep(0.38, 0.74, dampedProgress);
      ePos.set(
        mobile ? 0.0 : THREE.MathUtils.lerp(-0.62, -0.22, eDive),
        THREE.MathUtils.lerp(0.14, 0.02, eDive),
        THREE.MathUtils.lerp(mobile ? 3.55 : 3.05, mobile ? 2.15 : 1.72, eDive)
      );
      eLook.set(mobile ? 0.0 : THREE.MathUtils.lerp(-0.56, -0.18, eDive), 0.0, 0.0);

      // Andhra 3D relief → Deploy pull-back slightly into bright Arctic sky
      const aDive = smoothstep(0.74, 0.96, dampedProgress);
      aPos.set(
        mobile ? 0.0 : THREE.MathUtils.lerp(-0.34, -0.18, aDive),
        THREE.MathUtils.lerp(1.45, 2.05, aDive),
        THREE.MathUtils.lerp(mobile ? 2.75 : 2.32, mobile ? 3.1 : 2.8, aDive)
      );
      aLook.set(mobile ? 0.0 : -0.2, -0.05, 0.0);

      // Smoothly blend camera frames across stage overlaps (zero cuts or pops)
      const tSolar = smoothstep(0.14, 0.24, dampedProgress);
      const tEarth = smoothstep(0.34, 0.44, dampedProgress);
      const tAndhra = smoothstep(0.72, 0.82, dampedProgress);

      camPos.copy(gPos).lerp(sPos, tSolar).lerp(ePos, tEarth).lerp(aPos, tAndhra);
      camLook.copy(gLook).lerp(sLook, tSolar).lerp(eLook, tEarth).lerp(aLook, tAndhra);

      // Subtle living handheld drift + mouse/touch parallax
      const driftX = reducedMotion ? 0 : Math.sin(time * 0.42) * 0.032 + pointerSmooth.x * 0.14;
      const driftY = reducedMotion ? 0 : Math.cos(time * 0.34) * 0.022 - pointerSmooth.y * 0.09;
      camera.position.set(camPos.x + driftX, camPos.y + driftY, camPos.z);
      camera.lookAt(camLook.x, camLook.y, camLook.z);

      // Spacecraft motion feel: widen FOV slightly at peak speed, stay tack-sharp on arrival
      const targetFov = reducedMotion ? 38 : 38 + Math.min(speed * 26.0, 16.0);
      currentFov = damp(currentFov, targetFov, 5.5, dt);
      if (Math.abs(camera.fov - currentFov) > 0.05) {
        camera.fov = currentFov;
        camera.updateProjectionMatrix();
      }

      // Gentle banking roll into lateral turns
      const signedVel = (dampedProgress - prevProgress) / Math.max(dt, 0.008);
      const targetRoll = reducedMotion ? 0 : THREE.MathUtils.clamp(-signedVel * 0.12 - pointerSmooth.x * 0.035, -0.09, 0.09);
      currentRoll = damp(currentRoll, targetRoll, 5.0, dt);
      camera.rotateZ(currentRoll);

      // Update camera-attached fly-through transit effects (star rush, dust, flare, re-entry, clouds)
      transit.update(time, dampedProgress, speed);

      earth.setCameraLocalPosition(camera.position);

      // Blend sky color smoothly from deep space → crisp Arctic light at Deploy
      tmpBg.copy(spaceBg).lerp(arcticBg, w.skyLightness);
      renderer.setClearColor(tmpBg, 1);

      onFrameRef.current?.(dampedProgress, w.skyLightness);
      renderer.render(scene, camera);
    };

    rafId = requestAnimationFrame(renderLoop);

    return () => {
      cancelAnimationFrame(rafId);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("pointermove", onPointerMove);
      galaxy.dispose();
      solar.dispose();
      earth.dispose();
      india.dispose();
      andhra.dispose();
      transit.dispose();
      renderer.dispose();
    };
  }, [progressRef]);

  if (noWebGL) {
    return (
      <div
        className="globe-stage cosmos-fallback"
        style={{
          backgroundImage: "url(/assets/earth/region-clear.webp)",
          backgroundSize: "cover",
          backgroundPosition: "center",
        }}
        aria-hidden="true"
      />
    );
  }

  return <div ref={mountRef} className="globe-stage" aria-hidden="true" />;
}
