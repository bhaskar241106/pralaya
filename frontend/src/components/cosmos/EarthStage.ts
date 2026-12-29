import * as THREE from "three";
import {
  type CosmosStage,
  disposeObjectTree,
  GEO,
  latLonToVec3,
  orientationForLatLon,
  SUN_DIRECTION,
  smoothstep,
} from "./shared";

interface BordersPayload {
  borders?: [number, number][][];
}

export class EarthStage implements CosmosStage {
  readonly id = "earth";
  readonly group = new THREE.Group();

  private earthMat: THREE.ShaderMaterial;
  private atmosMat: THREE.ShaderMaterial;
  private cloudMat: THREE.ShaderMaterial;
  private borderMat: THREE.LineBasicMaterial;
  private beaconGroup = new THREE.Group();
  private userBeacon: THREE.Mesh;
  private vizagBeacon: THREE.Mesh;
  private kakinadaBeacon: THREE.Mesh;
  private targetQuat: THREE.Quaternion;
  private invQuat = new THREE.Quaternion();
  private spinQuat = new THREE.Quaternion();
  private tiltQuat = new THREE.Quaternion();
  private northAxis = new THREE.Vector3(0, 1, 0);
  private xAxis = new THREE.Vector3(1, 0, 0);
  private textures: THREE.Texture[] = [];
  private disposed = false;

  readonly radius = 1.0;

  constructor(maxAniso: number, focusLat: number, focusLon: number) {
    const loader = new THREE.TextureLoader();
    const loadMap = (url: string) => {
      const t = loader.load(url);
      t.flipY = false;
      t.colorSpace = THREE.SRGBColorSpace;
      t.anisotropy = Math.min(maxAniso, 16);
      t.minFilter = THREE.LinearMipmapLinearFilter;
      t.magFilter = THREE.LinearFilter;
      t.wrapS = THREE.RepeatWrapping;
      this.textures.push(t);
      return t;
    };

    const texDay = loadMap("/assets/cosmos/8k_earth_daymap.jpg");
    const texNight = loadMap("/assets/cosmos/8k_earth_nightmap.jpg");
    const texClouds = loadMap("/assets/cosmos/8k_earth_clouds.jpg");

    const siteU = latLonToVec3(focusLat, focusLon, 1).normalize();
    const cycloneU = latLonToVec3(
      GEO.bayOfBengalCyclone.lat,
      GEO.bayOfBengalCyclone.lon,
      1
    ).normalize();
    const eastVec = new THREE.Vector3(
      -Math.sin((focusLon * Math.PI) / 180),
      0,
      -Math.cos((focusLon * Math.PI) / 180)
    ).normalize();
    const northVec = new THREE.Vector3().crossVectors(siteU, eastVec).normalize();

    this.targetQuat = orientationForLatLon(focusLat, focusLon);

    this.earthMat = new THREE.ShaderMaterial({
      transparent: true,
      toneMapped: true,
      uniforms: {
        uOpacity: { value: 1.0 },
        uDay: { value: texDay },
        uNight: { value: texNight },
        uCloud: { value: texClouds },
        uSunL: { value: SUN_DIRECTION.clone() },
        uCamL: { value: new THREE.Vector3(0, 0, 3) },
        uTime: { value: 0 },
        uStormMix: { value: 0 },
        uRing: { value: 0 },
        uRingKm: { value: 620.0 },
        uSite: { value: siteU },
        uCyclone: { value: cycloneU },
        uE: { value: eastVec },
        uN: { value: northVec },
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
        uniform vec3 uSunL, uCamL, uSite, uCyclone, uE, uN;
        uniform float uOpacity, uTime, uStormMix, uRing, uRingKm;
        varying vec3 vN;
        varying vec2 vUv;

        void main() {
          vec3 n = normalize(vN);
          float ndl = dot(n, uSunL);
          vec3 view = normalize(uCamL - n);

          vec3 day = texture2D(uDay, vUv).rgb;
          float water = smoothstep(0.012, 0.055, day.b - day.r);
          day = pow(max(day, vec3(0.0)), vec3(1.08)) * 1.18 + water * vec3(0.002, 0.025, 0.075);

          float lit = smoothstep(-0.16, 0.54, ndl);

          // Moving ocean sunlight glint
          vec3 h = normalize(uSunL + view);
          float glintWave = 0.85 + 0.15 * sin(vUv.x * 420.0 + uTime * 1.6) * cos(vUv.y * 280.0 - uTime * 1.1);
          float spec = pow(max(dot(n, h), 0.0), 86.0) * water * 0.42 * glintWave;

          // Drifting cloud layer + soft ground shadow
          float cl = texture2D(uCloud, vUv + vec2(uTime * 0.0024, 0.0)).r;
          float shade = texture2D(uCloud, vUv + vec2(uTime * 0.0024 + 0.0024, 0.001)).r;
          cl = smoothstep(0.18, 0.86, cl);

          // Animated anticlockwise cyclone swirling over the Bay of Bengal with a clear eye
          vec3 dCyc = n - uCyclone;
          float cycKm = length(dCyc) * 6371.0;
          float cycMask = 1.0 - smoothstep(140.0, 680.0, cycKm);
          float eye = smoothstep(18.0, 62.0, cycKm);
          vec3 cEast = normalize(cross(vec3(0.0, 1.0, 0.0), uCyclone));
          vec3 cNorth = normalize(cross(uCyclone, cEast));
          float ang = atan(dot(dCyc, cNorth), dot(dCyc, cEast));
          // Anticlockwise spiral bands (Northern Hemisphere)
          float spiral = 0.5 + 0.5 * sin(ang * 4.0 + cycKm * 0.028 - uTime * 1.65);
          float spiral2 = 0.5 + 0.5 * cos(ang * 2.0 + cycKm * 0.017 - uTime * 1.1);
          float cycloneCloud = cycMask * eye * (0.35 + 0.65 * mix(spiral, spiral2, 0.45)) * (0.28 + 0.72 * uStormMix);

          vec3 col = day * (1.0 - 0.34 * shade) * (0.04 + 1.16 * lit) + spec * vec3(1.0, 0.92, 0.78) * lit;
          col = mix(col, vec3(0.95, 0.97, 1.0) * (0.05 + 0.96 * lit), clamp(cl * 0.38 + cycloneCloud * 0.82, 0.0, 0.92));

          // Dusk rim + Black Marble night city lights
          float dusk = smoothstep(-0.18, 0.02, ndl) * (1.0 - smoothstep(0.02, 0.32, ndl));
          col *= mix(vec3(1.0), vec3(1.18, 0.86, 0.66), dusk * 0.42);
          float nightMask = 1.0 - smoothstep(-0.22, 0.06, ndl);
          float city = max(texture2D(uNight, vUv).r - 0.045, 0.0) * 1.25;
          col += nightMask * (1.0 - cl * 0.6) * (city * vec3(1.0, 0.66, 0.32) * 1.6 + day * vec3(0.012, 0.024, 0.055));

          // Atmospheric Rayleigh limb glow
          float rim = pow(1.0 - max(dot(n, view), 0.0), 4.4);
          col += rim * vec3(0.18, 0.56, 1.0) * smoothstep(-0.28, 0.5, ndl) * 0.72;

          // Signal-blue radar sweep over Andhra / Bay of Bengal
          float km = length(n - uSite) * 6371.0;
          if (uRing > 0.01) {
            float ring = 1.0 - smoothstep(9.0, 26.0, abs(km - uRingKm));
            float inner = (1.0 - smoothstep(8.0, 22.0, abs(km - uRingKm * 0.5))) * 0.42;
            float pr = fract(uTime * 0.28);
            float pulse = (1.0 - smoothstep(10.0, 38.0, abs(km - uRingKm * pr))) * (1.0 - pr) * 0.82;
            float a = atan(dot(n, uE), dot(n, uN)) / 6.2831853;
            float sweep = km < uRingKm ? pow(1.0 - fract(uTime * 0.2 - a), 6.5) * 0.42 : 0.0;
            col += uRing * (ring * 0.95 + inner + pulse + sweep) * vec3(0.22, 0.64, 1.0);
          }

          gl_FragColor = vec4(col, uOpacity);
        }
      `,
    });

    const earthMesh = new THREE.Mesh(
      new THREE.SphereGeometry(this.radius, 128, 96),
      this.earthMat
    );
    this.group.add(earthMesh);

    // Subtle elevated cloud shell for parallax depth
    this.cloudMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      uniforms: {
        uOpacity: { value: 0.2 },
        uCloud: { value: texClouds },
        uTime: { value: 0 },
      },
      vertexShader: /* glsl */ `
        varying vec2 vUv;
        varying float vRim;
        void main() {
          vUv = vec2(uv.x, 1.0 - uv.y);
          vec3 vn = normalize(normalMatrix * normal);
          vRim = pow(1.0 - max(dot(vn, vec3(0.0, 0.0, 1.0)), 0.0), 2.2);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform sampler2D uCloud;
        uniform float uOpacity, uTime;
        varying vec2 vUv;
        varying float vRim;
        void main() {
          float c = smoothstep(0.35, 0.92, texture2D(uCloud, vUv + vec2(uTime * 0.0038, 0.0)).r);
          gl_FragColor = vec4(vec3(0.95, 0.98, 1.0), c * uOpacity * (0.4 + 0.6 * vRim));
        }
      `,
    });
    this.group.add(
      new THREE.Mesh(new THREE.SphereGeometry(this.radius * 1.011, 72, 54), this.cloudMat)
    );

    // Atmospheric scattering shell
    this.atmosMat = new THREE.ShaderMaterial({
      side: THREE.BackSide,
      transparent: true,
      depthWrite: false,
      uniforms: { uOpacity: { value: 1.0 } },
      vertexShader: /* glsl */ `
        varying vec3 vN;
        void main() {
          vN = normalize(normalMatrix * normal);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uOpacity;
        varying vec3 vN;
        void main() {
          float intensity = pow(0.66 - dot(vN, vec3(0.0, 0.0, 1.0)), 4.6);
          float alpha = clamp(intensity * 0.52, 0.0, 0.48) * uOpacity;
          gl_FragColor = vec4(0.22, 0.60, 1.0, alpha);
        }
      `,
    });
    this.group.add(
      new THREE.Mesh(new THREE.SphereGeometry(this.radius * 1.065, 64, 48), this.atmosMat)
    );

    // Coastal AP Sentinel Beacons
    const addBeacon = (lat: number, lon: number, color: string, size: number) => {
      const mesh = new THREE.Mesh(
        new THREE.SphereGeometry(size, 14, 14),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 1 })
      );
      mesh.position.copy(latLonToVec3(lat, lon, this.radius + 0.011));
      this.beaconGroup.add(mesh);
      return mesh;
    };
    this.userBeacon = addBeacon(focusLat, focusLon, "#38bdf8", 0.0085);
    this.vizagBeacon = addBeacon(GEO.visakhapatnam.lat, GEO.visakhapatnam.lon, "#fb923c", 0.006);
    this.kakinadaBeacon = addBeacon(GEO.kakinada.lat, GEO.kakinada.lon, "#fb923c", 0.006);
    this.group.add(this.beaconGroup);

    // Vector borders (loaded asynchronously from existing borders.json)
    this.borderMat = new THREE.LineBasicMaterial({
      color: "#7cc4ff",
      transparent: true,
      opacity: 0.25,
      depthWrite: false,
    });
    fetch("/assets/earth/borders.json")
      .then((res) => (res.ok ? res.json() : null))
      .then((data: BordersPayload | null) => {
        if (!data?.borders || this.disposed) return;
        const pts: number[] = [];
        const a = new THREE.Vector3();
        const b = new THREE.Vector3();
        for (const poly of data.borders) {
          for (let i = 1; i < poly.length; i += 1) {
            latLonToVec3(poly[i - 1][1], poly[i - 1][0], this.radius + 0.0035, a);
            latLonToVec3(poly[i][1], poly[i][0], this.radius + 0.0035, b);
            pts.push(a.x, a.y, a.z, b.x, b.y, b.z);
          }
        }
        const geo = new THREE.BufferGeometry();
        geo.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
        const segs = new THREE.LineSegments(geo, this.borderMat);
        segs.renderOrder = 2;
        this.group.add(segs);
      })
      .catch(() => {
        // Optional border layer
      });
  }

  setFocus(lat: number, lon: number): void {
    const u = latLonToVec3(lat, lon, 1).normalize();
    const e = new THREE.Vector3(
      -Math.sin((lon * Math.PI) / 180),
      0,
      -Math.cos((lon * Math.PI) / 180)
    ).normalize();
    const n = new THREE.Vector3().crossVectors(u, e).normalize();
    this.earthMat.uniforms.uSite.value.copy(u);
    this.earthMat.uniforms.uE.value.copy(e);
    this.earthMat.uniforms.uN.value.copy(n);
    this.userBeacon.position.copy(u.clone().multiplyScalar(this.radius + 0.011));
    this.targetQuat.copy(orientationForLatLon(lat, lon));
  }

  update(time: number, _dt: number, progress: number, weight: number, _speed: number): void {
    this.group.visible = weight > 0.003;
    if (!this.group.visible) return;

    this.earthMat.uniforms.uOpacity.value = weight;
    this.earthMat.uniforms.uTime.value = time;
    this.atmosMat.uniforms.uOpacity.value = weight;
    this.cloudMat.uniforms.uOpacity.value = 0.22 * weight;
    this.cloudMat.uniforms.uTime.value = time;
    this.borderMat.opacity = THREE.MathUtils.lerp(0.18, 0.58, smoothstep(0.5, 0.72, progress)) * weight;

    // Gentle orbital rotation during Earth beat, locks tightly onto India/AP as we dive in
    const lockFactor = smoothstep(0.38, 0.62, progress);
    const spin = (1 - lockFactor) * (Math.sin(time * 0.14) * 0.24 - 0.16);
    this.spinQuat.setFromAxisAngle(this.northAxis, spin);
    this.tiltQuat.setFromAxisAngle(this.xAxis, smoothstep(0.45, 0.76, progress) * 0.12);
    this.group.quaternion.copy(this.tiltQuat).multiply(this.targetQuat).multiply(this.spinQuat);

    this.invQuat.copy(this.group.quaternion).invert();
    this.earthMat.uniforms.uSunL.value.copy(SUN_DIRECTION).applyQuaternion(this.invQuat);
    this.earthMat.uniforms.uStormMix.value = smoothstep(0.42, 0.72, progress);
    this.earthMat.uniforms.uRing.value = smoothstep(0.5, 0.68, progress) * (1 - smoothstep(0.76, 0.86, progress));
    this.earthMat.uniforms.uRingKm.value = THREE.MathUtils.lerp(720.0, 260.0, smoothstep(0.48, 0.76, progress));

    // Constant alive pulse on pins
    this.userBeacon.scale.setScalar(1 + Math.sin(time * 3.4) * 0.25);
    this.vizagBeacon.scale.setScalar(1 + Math.cos(time * 2.8) * 0.2);
    this.kakinadaBeacon.scale.setScalar(1 + Math.sin(time * 3.0 + 1.0) * 0.2);
    (this.userBeacon.material as THREE.MeshBasicMaterial).opacity = weight;
    (this.vizagBeacon.material as THREE.MeshBasicMaterial).opacity = weight;
    (this.kakinadaBeacon.material as THREE.MeshBasicMaterial).opacity = weight;
  }

  setCameraLocalPosition(camWorldPos: THREE.Vector3): void {
    this.invQuat.copy(this.group.quaternion).invert();
    this.earthMat.uniforms.uCamL.value.copy(camWorldPos).applyQuaternion(this.invQuat);
  }

  dispose(): void {
    this.disposed = true;
    this.textures.forEach((t) => t.dispose());
    disposeObjectTree(this.group);
  }
}
