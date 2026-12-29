import { useEffect, useRef } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { buildHero, type HeroModel } from "./heroModel";
import { HEROES } from "./heroes";
import type { AgentState } from "./usePipeline";

const FRAME_MS = 1000 / 31;

/**
 * Draws every toy with one WebGL canvas laid over the page. Any element with
 * data-hero="<agent id>" becomes a window onto that hero.
 */
export function HeroStage({ stateOf }: { stateOf: (agentId: string) => AgentState }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef(stateOf);
  stateRef.current = stateOf;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    } catch {
      return; // Names, states and messages are normal text and still work.
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
    renderer.toneMapping = THREE.NeutralToneMapping;
    renderer.toneMappingExposure = 0.95;

    const scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(renderer);
    const environment = pmrem.fromScene(new RoomEnvironment(), 0.04);
    scene.environment = environment.texture;
    scene.environmentIntensity = 0.42;
    const key = new THREE.DirectionalLight("#ffffff", 1.9);
    key.position.set(2.5, 4, 4);
    const rim = new THREE.DirectionalLight("#9fd0ff", 1.6);
    rim.position.set(-3, 3, -3);
    scene.add(key, rim);

    const camera = new THREE.PerspectiveCamera(24, 1, 0.1, 50);
    const models = new Map<string, HeroModel>();
    Object.values(HEROES).forEach((hero) => {
      const model = buildHero(hero);
      model.root.visible = false;
      scene.add(model.root);
      models.set(hero.agentId, model);
    });

    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let frame = 0;
    let last = performance.now();
    // Drawing takes graphics power away from the AI, so only draw while something changes.
    let layout = "";
    let settledAt = last + 1500;
    const draw = (now: number) => {
      frame = requestAnimationFrame(draw);
      if (now - last < FRAME_MS) return;
      const states = Object.keys(HEROES).map((id) => stateRef.current(id));
      const slots = document.querySelectorAll<HTMLElement>("[data-hero]");
      const first = slots[0]?.getBoundingClientRect();
      const seen = `${states}|${slots.length}|${slots[0]?.dataset.hero}|${first?.top}|${first?.width}|${window.innerWidth}x${window.innerHeight}|${document.body.scrollHeight}`;
      if (seen !== layout || states.includes("running")) {
        layout = seen;
        settledAt = now + 1500;
      }
      if (now > settledAt) return;
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const width = window.innerWidth;
      const height = window.innerHeight;
      const size = renderer.getSize(new THREE.Vector2());
      if (size.x !== width || size.y !== height) renderer.setSize(width, height, false);
      renderer.setScissorTest(false);
      renderer.clear();
      renderer.setScissorTest(true);

      const posed = new Set<string>(); // One hero can fill two slots; move it once per frame
      slots.forEach((slot) => {
        const id = slot.dataset.hero!;
        const model = models.get(id);
        const box = slot.getBoundingClientRect();
        if (!model || box.bottom < 0 || box.top > height || box.width < 2) return;
        // Reduced motion: hold each pose, but still show which state it is.
        if (!posed.has(id)) model.pose(stateRef.current(id), still ? 0 : now / 1000, still ? 1 : dt);
        posed.add(id);
        const y = height - box.bottom;
        renderer.setViewport(box.left, y, box.width, box.height);
        renderer.setScissor(box.left, y, box.width, box.height);
        camera.aspect = box.width / box.height;
        // Fit the figure's height, or its raised arms when the slot is narrow.
        const distance = 7.5 * Math.max(1, 0.86 / camera.aspect);
        camera.position.set(0, 1.75, distance);
        camera.lookAt(0, 1.3, 0);
        camera.updateProjectionMatrix();
        model.root.visible = true;
        renderer.render(scene, camera);
        model.root.visible = false;
      });
    };
    renderer.autoClear = false;
    frame = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(frame);
      scene.traverse((node) => {
        if (node instanceof THREE.Mesh) {
          node.geometry.dispose();
          (node.material as THREE.Material).dispose();
        }
      });
      environment.dispose();
      pmrem.dispose();
      renderer.dispose();
    };
  }, []);

  return <canvas ref={canvasRef} className="hero-canvas" aria-hidden="true" />;
}
