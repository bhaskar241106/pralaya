# PRALAYA-X Blender PBR Asset Pipeline

This directory contains reproducible scripts to generate `.glb` models with PBR materials for the cosmos fly-through landing page.

## 1. Generate `.glb` models in Blender (3.6+ or 4.x)
```bash
blender --background --python scripts/blender/build_cosmos_assets.py -- \
  --out frontend/public/assets/models \
  --dem path/to/ap_copernicus_dem_16bit.png \
  --sat path/to/ap_sentinel2_8k.png
```

## 2. Compress geometry with Meshopt & textures with KTX2 (BasisU)
```bash
# Compress each exported GLB with Meshopt + KTX2 (requires @gltf-transform/cli or gltfpack + toktx)
gltfpack -i frontend/public/assets/models/andhra_terrain.glb \
  -o frontend/public/assets/models/andhra_terrain.opt.glb -cc -tc
```

## 3. Recommended Open/Licensed Source Assets
- **Earth (8K):** NASA Blue Marble (Day) & Black Marble (Night) — public domain.
- **Planets (2K):** Solar System Scope textures (CC BY 4.0).
- **Galaxy skybox:** NASA Deep Star Maps — public domain.
- **Andhra Pradesh Elevation:** Copernicus DEM (GLO-30 / GLO-90).
- **Andhra Pradesh Imagery:** Sentinel-2 cloudless mosaic (ESA / EOX CC BY 4.0).
- **Boundaries:** Official Survey of India shapefile/GeoJSON for India (incl. J&K and Ladakh) & current AP district boundaries.
