import * as THREE from "three";
import type { Hero } from "./heroes";
import type { AgentState } from "./usePipeline";

/** A glossy vinyl toy built from simple shapes, with joints we can pose. */
export interface HeroModel {
  root: THREE.Group;
  pose: (state: AgentState, time: number, dt: number) => void;
}

const RING: Record<AgentState, string> = {
  idle: "#b9c4d4",
  running: "#0071e3",
  done: "#12a37a",
  failed: "#d6294b",
  waiting: "#e08a00",
  skipped: "#d5dbe5",
};

const plastic = (color: string, extra: THREE.MeshPhysicalMaterialParameters = {}) =>
  new THREE.MeshPhysicalMaterial({
    color,
    roughness: 0.38,
    clearcoat: 0.55,
    clearcoatRoughness: 0.25,
    ...extra,
  });

function add(
  parent: THREE.Object3D,
  geometry: THREE.BufferGeometry,
  material: THREE.Material,
  [x, y, z]: [number, number, number] = [0, 0, 0],
  rotation: [number, number, number] = [0, 0, 0],
  scale: [number, number, number] = [1, 1, 1]
) {
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(x, y, z);
  mesh.rotation.set(...rotation);
  mesh.scale.set(...scale);
  parent.add(mesh);
  return mesh;
}

const sphere = (r: number) => new THREE.SphereGeometry(r, 32, 24);
const dome = (r: number, cut = 0.5) =>
  new THREE.SphereGeometry(r, 32, 20, 0, Math.PI * 2, 0, Math.PI * cut);
const pill = (r: number, l: number) => new THREE.CapsuleGeometry(r, l, 8, 20);
const box = (x: number, y: number, z: number) => new THREE.BoxGeometry(x, y, z);
const disc = (r: number, h: number, sides = 32) => new THREE.CylinderGeometry(r, r, h, sides);
const ring = (r: number, t: number) => new THREE.TorusGeometry(r, t, 12, 40);

function boltGeometry(size: number) {
  const s = new THREE.Shape();
  [[0.1, 1], [-0.42, -0.08], [-0.04, -0.08], [-0.16, -1], [0.42, 0.18], [0.04, 0.18], [0.36, 1]].forEach(
    ([x, y], i) => (i ? s.lineTo(x * size, y * size) : s.moveTo(x * size, y * size))
  );
  return new THREE.ExtrudeGeometry(s, { depth: size * 0.22, bevelSize: 0.015, bevelThickness: 0.015 });
}

function plus(parent: THREE.Object3D, size: number, material: THREE.Material, at: [number, number, number]) {
  add(parent, box(size, size * 0.34, 0.06), material, at);
  add(parent, box(size * 0.34, size, 0.06), material, at);
}

export function buildHero(hero: Hero): HeroModel {
  const root = new THREE.Group();
  const suit = plastic(hero.suit);
  const accent = plastic(hero.accent);
  const skin = plastic(hero.skin, { clearcoat: 0.4 });
  const hair = plastic(hero.hair);
  const dark = plastic("#161a22", { roughness: 0.2 });
  const white = plastic("#ffffff");
  const glow = new THREE.MeshStandardMaterial({
    color: hero.accent,
    emissive: hero.accent,
    emissiveIntensity: 0.5,
    roughness: 0.3,
  });

  // Stand, with a light that shows the agent's state.
  const light = new THREE.MeshStandardMaterial({ color: RING.idle, emissive: RING.idle, roughness: 0.4 });
  add(root, disc(0.82, 0.12, 48), plastic("#ffffff"), [0, 0.06, 0]);
  const halo = add(root, ring(0.82, 0.045), light, [0, 0.12, 0], [Math.PI / 2, 0, 0]);

  const body = new THREE.Group();
  body.position.y = 0.12;
  root.add(body);

  for (const side of [-1, 1]) {
    add(body, pill(0.15, 0.22), suit, [side * 0.19, 0.36, 0]);
    add(body, sphere(0.2), accent, [side * 0.2, 0.13, 0.06], [0, 0, 0], [1, 0.7, 1.35]);
  }
  add(body, pill(0.33, 0.3), suit, [0, 0.86, 0], [0, 0, 0], [1, 1, 0.82]);
  add(body, ring(0.31, 0.055), accent, [0, 0.66, 0], [Math.PI / 2, 0, 0], [1, 0.84, 1]);
  const chest: [number, number, number] = [0, 0.98, 0.285];

  const arms = [-1, 1].map((side) => {
    const shoulder = new THREE.Group();
    shoulder.position.set(side * 0.37, 1.1, 0);
    body.add(shoulder);
    add(shoulder, sphere(0.15), accent);
    add(shoulder, pill(0.105, 0.24), suit, [0, -0.22, 0]);
    add(shoulder, sphere(0.145), accent, [0, -0.45, 0]);
    const hand = new THREE.Group();
    hand.position.set(0, -0.45, 0.06);
    shoulder.add(hand);
    return { shoulder, hand };
  });
  const [left, right] = arms;

  const head = new THREE.Group();
  head.position.set(0, 1.3, 0);
  body.add(head);
  add(head, sphere(0.52), skin, [0, 0.42, 0], [0, 0, 0], [1.06, 0.94, 0.96]);
  const eyes = new THREE.Group();
  head.add(eyes);
  for (const side of [-1, 1]) {
    add(eyes, sphere(0.082), dark, [side * 0.19, 0.4, 0.465], [0, side * 0.3, 0], [1, 1.35, 0.5]);
    add(eyes, sphere(0.026), white, [side * 0.19 + 0.025, 0.45, 0.51]);
  }
  add(head, new THREE.TorusGeometry(0.085, 0.017, 8, 20, Math.PI), dark, [0, 0.26, 0.485], [-0.2, 0, Math.PI]);
  const wig = () => add(head, dome(0.555, 0.52), hair, [0, 0.45, -0.045], [-0.32, 0, 0], [1.05, 0.98, 1]);

  let cape: THREE.Mesh | null = null;
  if (hero.cape) {
    const cloth = new THREE.CylinderGeometry(0.3, 0.62, 0.98, 24, 1, true, Math.PI * 0.62, Math.PI * 0.76);
    cape = add(body, cloth, plastic(hero.accent, { side: THREE.DoubleSide }), [0, 0.74, 0.02]);
  }

  // What makes each hero recognisable.
  const spinners: { part: THREE.Object3D; speed: number }[] = [];
  const spin = (part: THREE.Object3D, speed: number) => spinners.push({ part, speed });

  switch (hero.gear) {
    case "shield": {
      add(head, dome(0.6, 0.56), suit, [0, 0.43, -0.02], [-0.12, 0, 0]);
      add(head, box(0.09, 0.2, 0.75), accent, [0, 0.98, -0.02], [-0.12, 0, 0]);
      add(left.hand, disc(0.42, 0.08, 6), suit, [-0.08, 0.04, 0.16], [Math.PI / 2, 0, 0]);
      add(left.hand, disc(0.31, 0.1, 6), accent, [-0.08, 0.04, 0.17], [Math.PI / 2, 0, 0]);
      add(left.hand, disc(0.13, 0.12, 6), suit, [-0.08, 0.04, 0.18], [Math.PI / 2, 0, 0]);
      break;
    }
    case "conductor": {
      wig();
      add(head, ring(0.535, 0.05), accent, [0, 0.62, 0], [Math.PI / 2 - 0.15, 0, 0]);
      add(head, sphere(0.09), glow, [0, 0.66, 0.53]);
      add(right.hand, disc(0.025, 0.6, 12), white, [0, 0.2, 0.12], [0.7, 0, 0]);
      add(right.hand, sphere(0.07), glow, [0, 0.43, 0.32]);
      const orbit = new THREE.Group();
      orbit.position.y = 1.72;
      for (let i = 0; i < 8; i += 1) {
        const a = (i / 8) * Math.PI * 2;
        add(orbit, sphere(0.05), i % 2 ? accent : suit, [Math.cos(a) * 0.8, 0, Math.sin(a) * 0.8]);
      }
      body.add(orbit);
      spin(orbit, 0.6);
      break;
    }
    case "lens": {
      wig();
      eyes.visible = false;
      add(head, disc(0.27, 0.16), suit, [0, 0.42, 0.5], [Math.PI / 2, 0, 0]);
      add(head, disc(0.21, 0.18), dark, [0, 0.42, 0.51], [Math.PI / 2, 0, 0]);
      add(head, sphere(0.12), glow, [0, 0.42, 0.57], [0, 0, 0], [1, 1, 0.5]);
      add(head, ring(0.545, 0.045), suit, [0, 0.42, 0], [Math.PI / 2, 0, 0]);
      const web = new THREE.Group();
      web.position.set(0, 0.05, 0.25);
      ([[0, 0.17, 0], [-0.17, -0.08, 0], [0.17, -0.08, 0]] as [number, number, number][]).forEach((p) =>
        add(web, sphere(0.07), glow, p)
      );
      add(web, ring(0.17, 0.016), white);
      right.hand.add(web);
      spin(web, 1.4);
      break;
    }
    case "wind": {
      for (let i = 0; i < 5; i += 1) {
        const lock = new THREE.ConeGeometry(0.19 - i * 0.012, 0.62, 16);
        add(head, lock, hair, [(i - 2) * 0.2, 0.82 - Math.abs(i - 2) * 0.09, -0.16], [-1.05, 0, (2 - i) * 0.2]);
      }
      wig();
      const gust = new THREE.Group();
      gust.position.y = 0.62;
      [0.5, 0.62, 0.74].forEach((r, i) =>
        add(gust, new THREE.TorusGeometry(r, 0.035 - i * 0.006, 10, 48, Math.PI * 1.45), accent, [0, i * 0.17 - 0.12, 0], [Math.PI / 2 + 0.12, 0, i * 2.1])
      );
      body.add(gust);
      spin(gust, 2.2);
      break;
    }
    case "fin": {
      add(head, dome(0.57, 0.55), suit, [0, 0.44, -0.03], [-0.25, 0, 0]);
      [0, 1, 2, 3].forEach((i) =>
        add(head, new THREE.ConeGeometry(0.15, 0.46 - i * 0.05, 4), accent, [0, 0.98 - i * i * 0.05, 0.12 - i * 0.2], [-0.25 - i * 0.35, 0, 0], [0.4, 1, 1])
      );
      for (const side of [-1, 1])
        add(head, new THREE.ConeGeometry(0.15, 0.34, 4), accent, [side * 0.6, 0.45, -0.02], [0, 0, side * -1.25], [1, 1, 0.35]);
      const shell = new THREE.Group();
      shell.position.set(0, 0.05, 0.2);
      [0.15, 0.12, 0.09, 0.055].forEach((r, i) => add(shell, sphere(r), i % 2 ? white : accent, [0, i * 0.11, 0], [0, 0, 0], [1, 0.62, 1]));
      right.hand.add(shell);
      break;
    }
    case "drop": {
      add(head, dome(0.57, 0.5), hair, [0, 0.45, -0.03], [-0.25, 0, 0]);
      add(head, new THREE.ConeGeometry(0.4, 0.62, 32), hair, [0, 1.12, -0.13], [-0.18, 0, 0]);
      const drop = new THREE.Group();
      const water = plastic(hero.accent, { transmission: 0.35, roughness: 0.08 });
      add(drop, sphere(0.17), water);
      add(drop, new THREE.ConeGeometry(0.145, 0.28, 28), water, [0, 0.19, 0]);
      drop.position.set(0, 0.12, 0.2);
      right.hand.add(drop);
      spin(drop, 1);
      break;
    }
    case "hardhat": {
      add(head, dome(0.585, 0.5), accent, [0, 0.5, 0]);
      add(head, disc(0.7, 0.05, 40), accent, [0, 0.5, 0.07]);
      add(head, box(0.13, 0.1, 1.0), accent, [0, 1.06, 0], [0, 0, 0], [1, 1, 0.55]);
      add(body, box(0.09, 0.44, 0.03), accent, [-0.16, 0.95, 0.27]);
      add(body, box(0.09, 0.44, 0.03), accent, [0.16, 0.95, 0.27]);
      const steel = plastic("#aeb8c4", { metalness: 0.6 });
      add(right.hand, box(0.09, 0.5, 0.06), steel, [0, 0.16, 0.12]);
      add(right.hand, new THREE.TorusGeometry(0.12, 0.05, 10, 24, Math.PI * 1.5), steel, [0, 0.5, 0.12], [0, 0, -Math.PI / 4]);
      break;
    }
    case "racer": {
      add(head, sphere(0.59), suit, [0, 0.45, -0.05]);
      add(head, sphere(0.5), plastic("#7fd4ff", { roughness: 0.05 }), [0, 0.42, 0.15], [0, 0, 0], [0.98, 0.52, 0.98]);
      add(head, box(0.16, 0.04, 0.9), accent, [0, 1.03, -0.05], [0, 0, 0], [1, 1, 0.7]);
      for (const side of [-1, 1])
        for (const z of [-0.12, 0.24]) {
          const wheel = add(body, disc(0.09, 0.4, 20), dark, [side * 0.2, 0.03, z], [0, 0, Math.PI / 2]);
          wheel.scale.y = 0.6;
        }
      add(right.hand, disc(0.022, 0.62, 12), white, [0, 0.12, 0.12]);
      add(right.hand, box(0.36, 0.36, 0.04), accent, [0, 0.52, 0.12], [0, 0, Math.PI / 4]);
      add(right.hand, box(0.05, 0.22, 0.05), dark, [0, 0.52, 0.125]);
      break;
    }
    case "rescue": {
      add(head, dome(0.585, 0.5), suit, [0, 0.47, -0.02], [-0.1, 0, 0]);
      add(head, disc(0.66, 0.05, 40), suit, [0, 0.47, 0.04], [0.05, 0, 0], [1, 1, 1.05]);
      add(head, disc(0.15, 0.05, 6), accent, [0, 0.72, 0.52], [Math.PI / 2 - 0.4, 0, 0]);
      const siren = new THREE.MeshStandardMaterial({ color: "#2f8bff", emissive: "#2f8bff", emissiveIntensity: 0.8 });
      add(head, pill(0.1, 0.06), siren, [0, 1.08, -0.08]);
      add(right.hand, new THREE.CylinderGeometry(0.06, 0.2, 0.36, 28), accent, [0, 0.08, 0.28], [Math.PI / 2 - 0.35, Math.PI, 0]);
      add(right.hand, ring(0.19, 0.03), suit, [0, 0.14, 0.45], [-0.35, 0, 0]);
      break;
    }
    case "healer": {
      wig();
      add(head, sphere(0.24), hair, [0, 0.98, -0.24]);
      for (const side of [-1, 1])
        add(head, sphere(0.14), accent, [side * 0.12 + 0.3, 0.86, 0.16], [0, 0, side * 0.7], [0.5, 1.2, 0.35]);
      plus(body, 0.24, accent, chest);
      add(right.hand, box(0.42, 0.3, 0.17), white, [0.02, -0.12, 0.1]);
      add(right.hand, ring(0.09, 0.022), accent, [0.02, 0.05, 0.1]);
      plus(right.hand, 0.18, accent, [0.02, -0.12, 0.19]);
      break;
    }
    case "bolt": {
      wig();
      [-2, -1, 0, 1, 2].forEach((i) =>
        add(head, new THREE.ConeGeometry(0.14, 0.52 - Math.abs(i) * 0.06, 5), hair, [i * 0.2, 0.99 - Math.abs(i) * 0.11, -0.05], [-0.1, 0, i * -0.33])
      );
      add(body, boltGeometry(0.17), accent, [0, 0.98, 0.265]);
      const spark = new THREE.MeshStandardMaterial({ color: "#ffd21f", emissive: "#ffb300", emissiveIntensity: 0.6 });
      const flash = add(right.hand, boltGeometry(0.4), spark, [0, 0.28, 0.12]);
      spin(flash, 1.8);
      break;
    }
    case "explorer": {
      wig();
      add(head, disc(0.76, 0.05, 40), accent, [0, 0.66, 0], [-0.08, 0, 0]);
      add(head, new THREE.CylinderGeometry(0.4, 0.5, 0.34, 32), accent, [0, 0.83, 0], [-0.08, 0, 0]);
      add(head, disc(0.51, 0.09), suit, [0, 0.72, 0], [-0.08, 0, 0]);
      for (const side of [-1, 1]) add(head, ring(0.13, 0.022), dark, [side * 0.19, 0.4, 0.51], [0, side * 0.25, 0]);
      add(right.hand, disc(0.23, 0.07), accent, [0, 0.12, 0.18], [Math.PI / 2, 0, 0]);
      add(right.hand, disc(0.19, 0.08), white, [0, 0.12, 0.185], [Math.PI / 2, 0, 0]);
      const needle = add(right.hand, box(0.045, 0.3, 0.03), plastic("#d6294b"), [0, 0.12, 0.235]);
      needle.rotation.z = 0.6;
      break;
    }
    case "rings": {
      wig();
      add(head, sphere(0.2), hair, [0, 1.0, -0.18]);
      add(head, sphere(0.045), glow, [0, 0.62, 0.5]);
      const links = new THREE.Group();
      links.position.set(0, 0.2, 0.2);
      ([[0, 0.12], [-0.11, -0.07], [0.11, -0.07]] as [number, number][]).forEach(([x, y], i) =>
        add(links, ring(0.14, 0.03), i ? (i > 1 ? white : suit) : accent, [x, y, i * 0.02], [i * 0.25, i * 0.3, 0])
      );
      right.hand.add(links);
      spin(links, 1);
      break;
    }
  }
  if (!["healer", "bolt", "hardhat"].includes(hero.gear))
    add(body, disc(0.1, 0.05), glow, chest, [Math.PI / 2, 0, 0]);

  const phase = Math.random() * 6;
  const color = new THREE.Color();
  const ease = (from: number, to: number, dt: number) => from + (to - from) * Math.min(1, dt * 9);

  return {
    root,
    pose(state, time, dt) {
      const t = time + phase;
      const running = state === "running";
      let armL = 0.12 + Math.sin(t * 1.6) * 0.04;
      let armR = -0.45 + Math.sin(t * 1.6) * 0.04;
      let spreadL = 0.16;
      let spreadR = 0.16;
      let hop = Math.sin(t * 1.6) * 0.012;
      let nod = 0;
      let turn = Math.sin(t * 0.5) * 0.18;

      if (running) {
        hop = Math.abs(Math.sin(t * 6)) * 0.13;
        armL = Math.sin(t * 6) * 0.9;
        armR = -1.5 + Math.sin(t * 6) * 0.35;
        turn = Math.sin(t * 1.8) * 0.5;
      } else if (state === "done") {
        spreadL = 2.55;
        armL = 0;
        armR = -0.7;
        nod = -0.08;
      } else if (state === "waiting") {
        spreadL = 2.4 + Math.sin(t * 7) * 0.35;
        armL = 0;
      } else if (state === "failed") {
        nod = 0.42;
        armL = 0.05;
        armR = 0.05;
        turn = 0;
      } else if (state === "skipped") {
        nod = 0.16;
        turn = -0.45;
      }

      body.position.y = ease(body.position.y, 0.12 + hop, dt * 2);
      left.shoulder.rotation.x = ease(left.shoulder.rotation.x, armL, dt);
      right.shoulder.rotation.x = ease(right.shoulder.rotation.x, armR, dt);
      left.shoulder.rotation.z = ease(left.shoulder.rotation.z, -spreadL, dt);
      right.shoulder.rotation.z = ease(right.shoulder.rotation.z, spreadR, dt);
      head.rotation.x = ease(head.rotation.x, nod, dt);
      body.rotation.y = ease(body.rotation.y, turn, dt);
      if (cape) cape.rotation.x = 0.1 + Math.sin(t * (running ? 9 : 2)) * (running ? 0.12 : 0.03);
      spinners.forEach(({ part, speed }) => (part.rotation.y += dt * speed * (running ? 3.5 : 0.6)));

      color.set(RING[state]);
      light.color.lerp(color, Math.min(1, dt * 8));
      light.emissive.copy(light.color);
      light.emissiveIntensity = running ? 0.7 + Math.sin(t * 6) * 0.35 : 0.35;
      halo.scale.setScalar(running ? 1.03 + Math.sin(t * 6) * 0.04 : 1);
    },
  };
}
