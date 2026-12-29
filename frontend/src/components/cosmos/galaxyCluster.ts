import * as THREE from "three";

// Seeded random, so the sky looks the same on every visit
function seeded(seed: number) {
  return () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };
}

function cloud(pos: Float32Array, tint: Float32Array) {
  return new THREE.BufferGeometry()
    .setAttribute("position", new THREE.BufferAttribute(pos, 3))
    .setAttribute("tint", new THREE.BufferAttribute(tint, 3));
}

export function addCluster(
  scene: THREE.Scene,
  gp: Float32Array,
  gc: Float32Array,
  material: THREE.ShaderMaterial,
  glowMap: THREE.Texture,
  aspect: number
) {
  const rnd = seeded(1913);
  const bell = () => (rnd() + rnd() + rnd() - 1.5) / 1.5;

  // Spirals: an odd stride keeps all four arms of the main galaxy
  const sample = (a: Float32Array, step: number) =>
    a.filter((_, i) => Math.floor(i / 3) % step === 0);
  const spiral = cloud(sample(gp, 31), sample(gc, 31));
  const faint = cloud(sample(gp, 91), sample(gc, 91));

  // Ellipticals: soft golden balls, common in real cluster centres
  const ep = new Float32Array(1800 * 3);
  const ec = new Float32Array(1800 * 3);
  const gold = new THREE.Color(1, 0.8, 0.55);
  for (let i = 0; i < 1800; i++) {
    ep.set([bell() * 6, bell() * 4, bell() * 5], i * 3);
    gold
      .clone()
      .multiplyScalar(0.3 + rnd() * 0.6)
      .toArray(ec, i * 3);
  }
  const elliptical = cloud(ep, ec);

  const eye = new THREE.Vector3(0, 0.6, 0.8).multiplyScalar(24 * (aspect < 1 ? 1.5 : 1));
  const ahead = eye.clone().negate().normalize();
  const right = new THREE.Vector3(1, 0, 0);
  const top = new THREE.Vector3(0, 0.8, -0.6);
  // screen x and y run from -1 to 1
  const place = (x: number, y: number, depth: number) =>
    eye
      .clone()
      .addScaledVector(ahead, depth)
      .addScaledVector(right, x * depth * 0.364 * aspect)
      .addScaledVector(top, y * depth * 0.364);

  const glow = (color: number, size: number, at: THREE.Vector3, opacity = 1) => {
    const s = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: glowMap,
        color,
        opacity,
        blending: THREE.AdditiveBlending,
        transparent: true,
        depthWrite: false,
      })
    );
    s.scale.setScalar(size);
    s.position.copy(at);
    scene.add(s);
  };

  const galaxy = (geometry: THREE.BufferGeometry, at: THREE.Vector3, size: number) => {
    const g = new THREE.Points(geometry, material);
    g.position.copy(at);
    g.scale.setScalar(size);
    g.rotation.set(rnd() * 6.28, rnd() * 6.28, rnd() * 6.28);
    scene.add(g);
    const colors = [0xffd9a0, 0x9fc0ff, 0xffb0c0];
    glow(geometry === elliptical ? 0xffd9a0 : colors[Math.floor(rnd() * 3)], 5 * size, at);
  };

  // Three clusters around the home galaxy: x, y, depth, members
  const clusters: [number, number, number, number][] = [
    [-0.62, 0.52, 120, 22],
    [0.68, 0.34, 170, 18],
    [0.45, -0.64, 100, 12],
  ];
  for (const [cx, cy, depth, members] of clusters) {
    glow(0x6a5cff, depth * 0.32, place(cx, cy, depth + 25), 0.18);
    galaxy(elliptical, place(cx, cy, depth), 0.9); // bright central galaxy
    for (let i = 0; i < members; i++) {
      const at = place(cx + bell() * 0.42, cy + bell() * 0.48, depth + bell() * 40);
      const shape = rnd() < 0.3 ? elliptical : spiral;
      galaxy(shape, at, 0.18 + rnd() * rnd() * 0.5);
    }
  }

  // Far field, to fill the gaps between clusters
  for (let i = 0; i < 45; i++) {
    galaxy(faint, place(rnd() * 2 - 1, rnd() * 2 - 1, 220 + rnd() * 200), 0.3 + rnd() * 0.4);
  }
}
