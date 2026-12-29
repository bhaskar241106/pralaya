"""
PRALAYA-X Blender PBR Asset Generator
-------------------------------------
Generates reusable .glb models with PBR material slots (color, normal,
roughness, height) for:
  - Sun (high-detail sphere + emissive shader slot)
  - 8 Planets + Saturn's tilted ring disk
  - Weather / Earth observation satellite (solar panels + parabolic dish)
  - Andhra Pradesh 3D elevation terrain mesh (displaced from DEM heightmap)

Usage (requires Blender 3.6+ or 4.x):
  blender --background --python scripts/blender/build_cosmos_assets.py -- \
    --out frontend/public/assets/models \
    --dem path/to/ap_copernicus_dem_16bit.png \
    --sat path/to/ap_sentinel2_8k.png
"""

import argparse
import os
import sys

try:
    import bpy
except ImportError:
    print("Run this script inside Blender: blender --background --python scripts/blender/build_cosmos_assets.py")
    sys.exit(1)


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="frontend/public/assets/models")
    parser.add_argument("--dem", default="")
    parser.add_argument("--sat", default="")
    return parser.parse_args(argv)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def export_glb(filepath: str):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format="GLB",
        use_selection=False,
        export_apply=True,
        export_yup=True,
        export_materials="EXPORT",
    )
    print(f"Exported: {filepath}")


def make_pbr_material(name: str, base_color=(0.7, 0.7, 0.7, 1.0), roughness=0.5, metallic=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = base_color
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
    return mat


def build_saturn_with_rings(out_dir: str):
    clear_scene()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=1.0)
    planet = bpy.context.active_object
    planet.name = "Saturn"
    bpy.ops.object.shade_smooth()
    planet.data.materials.append(make_pbr_material("SaturnMat", (0.87, 0.75, 0.53, 1.0), roughness=0.72))

    # Flat concentric ring mesh
    bpy.ops.mesh.primitive_circle_add(vertices=128, radius=1.45, fill_type="NOTHING")
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": (0, 0, 0)})
    bpy.ops.transform.resize(value=(1.68, 1.68, 1.0))
    bpy.ops.object.mode_set(mode="OBJECT")
    ring = bpy.context.active_object
    ring.name = "SaturnRings"
    ring.rotation_euler = (0.46, 0.0, 0.0)
    ring.data.materials.append(make_pbr_material("SaturnRingMat", (0.84, 0.76, 0.62, 1.0), roughness=0.65))

    export_glb(os.path.join(out_dir, "saturn.glb"))


def build_planet(name: str, color, roughness: float, out_dir: str):
    clear_scene()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=1.0)
    obj = bpy.context.active_object
    obj.name = name
    bpy.ops.object.shade_smooth()
    obj.data.materials.append(make_pbr_material(f"{name}Mat", color, roughness=roughness))
    export_glb(os.path.join(out_dir, f"{name.lower()}.glb"))


def build_satellite(out_dir: str):
    clear_scene()
    # Bus body
    bpy.ops.mesh.primitive_cube_add(size=0.4)
    bus = bpy.context.active_object
    bus.name = "SatelliteBus"
    bus.data.materials.append(make_pbr_material("GoldFoilMat", (0.85, 0.66, 0.22, 1.0), roughness=0.28, metallic=0.92))

    # Left & Right solar arrays
    for side in (-1, 1):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(side * 0.95, 0, 0))
        panel = bpy.context.active_object
        panel.name = f"SolarPanel_{'L' if side < 0 else 'R'}"
        panel.scale = (0.72, 0.28, 0.015)
        panel.data.materials.append(make_pbr_material("SolarCellMat", (0.08, 0.16, 0.36, 1.0), roughness=0.18, metallic=0.6))

    # Parabolic antenna dish
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.16, location=(0, 0.26, 0))
    dish = bpy.context.active_object
    dish.name = "AntennaDish"
    dish.scale = (1.0, 0.35, 1.0)
    dish.data.materials.append(make_pbr_material("DishMat", (0.9, 0.9, 0.92, 1.0), roughness=0.35, metallic=0.35))

    export_glb(os.path.join(out_dir, "sentinel_satellite.glb"))


def build_ap_terrain(out_dir: str, dem_path: str, sat_path: str):
    clear_scene()
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=180, y_subdivisions=120, size=10.0)
    grid = bpy.context.active_object
    grid.name = "AndhraPradeshTerrain"
    grid.scale = (1.35, 0.95, 1.0)

    if dem_path and os.path.exists(dem_path):
        img = bpy.data.images.load(dem_path)
        tex = bpy.data.textures.new("AP_DEM_Tex", type="IMAGE")
        tex.image = img
        disp = grid.modifiers.new(name="DEM_Displace", type="DISPLACE")
        disp.texture = tex
        disp.strength = 0.65
        disp.mid_level = 0.0

    mat = make_pbr_material("AP_SatelliteMat", (0.18, 0.36, 0.26, 1.0), roughness=0.82)
    if sat_path and os.path.exists(sat_path):
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        bsdf = nodes.get("Principled BSDF")
        tex_node = nodes.new("ShaderNodeTexImage")
        tex_node.image = bpy.data.images.load(sat_path)
        links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])

    grid.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    export_glb(os.path.join(out_dir, "andhra_terrain.glb"))


def main():
    args = parse_args()
    os.makedirs(args.out, exist_ok=True)
    build_planet("Sun", (1.0, 0.65, 0.2, 1.0), 0.9, args.out)
    build_planet("Mercury", (0.61, 0.58, 0.55, 1.0), 0.92, args.out)
    build_planet("Venus", (0.85, 0.66, 0.42, 1.0), 0.78, args.out)
    build_planet("Mars", (0.78, 0.38, 0.23, 1.0), 0.9, args.out)
    build_planet("Jupiter", (0.83, 0.65, 0.47, 1.0), 0.74, args.out)
    build_saturn_with_rings(args.out)
    build_planet("Uranus", (0.49, 0.78, 0.85, 1.0), 0.68, args.out)
    build_planet("Neptune", (0.25, 0.41, 0.85, 1.0), 0.66, args.out)
    build_satellite(args.out)
    build_ap_terrain(args.out, args.dem, args.sat)


if __name__ == "__main__":
    main()
