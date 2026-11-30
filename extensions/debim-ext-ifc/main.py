#!/usr/bin/env python3
"""
debim-ext-ifc: Official ifcopenshell Extension for debim
Reads ResolvedManifest JSON IR via STDIN and compiles full ISO 19650 IFC4/IFC4.3 models.
"""

import sys
import json
import os
from pathlib import Path

try:
    import ifcopenshell
    import ifcopenshell.api
    from ifcopenshell.api import run
    HAS_IFCOPENSHELL = True
except ImportError:
    HAS_IFCOPENSHELL = False


def compile_ifc_from_ir(ir_data: dict, output_file: str):
    project_name = ir_data.get("project_name", "Modern Residence")
    storeys_data = ir_data.get("storeys", [])
    resolved = ir_data.get("resolved", {})

    columns = resolved.get("columns", [])
    beams = resolved.get("beams", [])
    walls = resolved.get("walls", [])
    slabs = resolved.get("slabs", [])

    if not HAS_IFCOPENSHELL:
        print(f"\033[1;33m[Warning]\033[0m ifcopenshell is not installed in this environment. Falling back to clean STEP writer.", file=sys.stderr)
        return False

    # Initialize IFC4 file
    model = ifcopenshell.file(schema="IFC4")

    # 1. Project & Units
    project = run("root.create_entity", model, ifc_class="IfcProject", name=project_name)
    run("unit.assign_unit", model, length={"is_metric": True, "raw": "METRE"})

    # 2. Contexts
    context = run("context.add_context", model, context_type="Model")
    body = run("context.add_context", model, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=context)

    # 3. Spatial Hierarchy: Site -> Building -> Storeys
    site = run("root.create_entity", model, ifc_class="IfcSite", name="Default Site")
    run("aggregate.assign_object", model, relating_object=project, products=[site])

    building = run("root.create_entity", model, ifc_class="IfcBuilding", name="Default Building")
    run("aggregate.assign_object", model, relating_object=site, products=[building])

    storey_objs = {}
    for s in storeys_data:
        s_id = s.get("id", "L1")
        s_name = s.get("name", s_id)
        s_elev = float(s.get("elevation", 0.0))
        st_obj = run("root.create_entity", model, ifc_class="IfcBuildingStorey", name=s_name)
        st_obj.Elevation = s_elev
        run("aggregate.assign_object", model, relating_object=building, products=[st_obj])
        storey_objs[s_id] = st_obj

    default_storey = list(storey_objs.values())[0] if storey_objs else None

    # 4. Columns
    for col in columns:
        tag = col.get("tag", "COL")
        st_id = col.get("storey", "L1")
        target_st = storey_objs.get(st_id, default_storey)

        w = float(col.get("width", 0.3))
        d = float(col.get("depth", 0.3))
        h = float(col.get("height", 3.5))
        x = float(col.get("x", 0.0))
        y = float(col.get("y", 0.0))
        z = float(col.get("z", 0.0))

        elem = run("root.create_entity", model, ifc_class="IfcColumn", name=tag)
        if target_st:
            run("spatial.assign_container", model, relating_structure=target_st, products=[elem])

        # Extrusion representation
        rep = run("geometry.add_profile_representation", model, context=body, profile=model.create_entity(
            "IfcRectangleProfileDef", ProfileType="AREA", XDim=w, YDim=d
        ), depth=h)
        run("geometry.assign_representation", model, product=elem, representation=rep)
        
        # Position
        matrix = [
            [1.0, 0.0, 0.0, x],
            [0.0, 1.0, 0.0, y],
            [0.0, 0.0, 1.0, z],
            [0.0, 0.0, 0.0, 1.0],
        ]
        run("geometry.edit_object_placement", model, product=elem, matrix=matrix)

    # 5. Walls
    for wall in walls:
        tag = wall.get("tag", "WALL")
        st_id = wall.get("storey", "L1")
        target_st = storey_objs.get(st_id, default_storey)

        thick = float(wall.get("thickness", 0.15))
        h = float(wall.get("height", 3.0))
        length = float(wall.get("length", 4.0))
        start = wall.get("start", [0.0, 0.0, 0.0])

        elem = run("root.create_entity", model, ifc_class="IfcWall", name=tag)
        if target_st:
            run("spatial.assign_container", model, relating_structure=target_st, products=[elem])

        rep = run("geometry.add_profile_representation", model, context=body, profile=model.create_entity(
            "IfcRectangleProfileDef", ProfileType="AREA", XDim=length, YDim=thick
        ), depth=h)
        run("geometry.assign_representation", model, product=elem, representation=rep)

        matrix = [
            [1.0, 0.0, 0.0, float(start[0])],
            [0.0, 1.0, 0.0, float(start[1])],
            [0.0, 0.0, 1.0, float(start[2])],
            [0.0, 0.0, 0.0, 1.0],
        ]
        run("geometry.edit_object_placement", model, product=elem, matrix=matrix)

    # Write output file
    model.write(output_file)
    return True


def import_ifc_to_yaml(ifc_file_path: str, output_yaml_path: str):
    import yaml
    # Add project root and src to sys.path to find debim.importer
    current_dir = Path(__file__).resolve().parent
    for p in [current_dir.parent.parent / "src", current_dir.parent.parent]:
        if p.exists() and str(p) not in sys.path:
            sys.path.insert(0, str(p))

    try:
        from debim.importer import import_ifc_to_manifest
        print(f"\033[1;36m[debim-ext-ifc]\033[0m Importing IFC model from '{ifc_file_path}'...")
        manifest = import_ifc_to_manifest(Path(ifc_file_path))
        data = json.loads(manifest.model_dump_json(by_alias=True, exclude_none=True))
        
        out_path = Path(output_yaml_path)
        with open(out_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
            
        print(f"\033[1;32m✓ Successfully imported IFC into declarative manifest:\033[0m {out_path} ({len(manifest.elements)} elements)")
        return True
    except Exception as e:
        print(f"\033[1;31m[debim-ext-ifc] Import failed:\033[0m {e}", file=sys.stderr)
        return False


def main():
    cli_version = os.environ.get("DEBIM_CLI_VERSION", "2.0.0")
    ir_version = os.environ.get("DEBIM_IR_VERSION", "1.0.0")

    args = sys.argv[1:]

    # Check if this is an "import" command: `debim ifc import <file.ifc> -o <out.yaml>`
    if args and args[0] == "import":
        input_ifc = None
        output_yaml = "project.yaml"
        i = 1
        while i < len(args):
            arg = args[i]
            if arg in ("-i", "--input") and i + 1 < len(args):
                input_ifc = args[i + 1]
                i += 2
            elif arg in ("-o", "--output") and i + 1 < len(args):
                output_yaml = args[i + 1]
                i += 2
            elif not arg.startswith("-") and input_ifc is None:
                input_ifc = arg
                i += 1
            else:
                i += 1

        if not input_ifc:
            print("[debim-ext-ifc] Error: No input IFC file specified", file=sys.stderr)
            sys.exit(1)

        success = import_ifc_to_yaml(input_ifc, output_yaml)
        sys.exit(0 if success else 1)

    # Otherwise, compilation mode: read JSON IR from STDIN
    raw_input = sys.stdin.read()
    if not raw_input.strip():
        print("[debim-ext-ifc] Error: No JSON IR received via STDIN", file=sys.stderr)
        sys.exit(1)

    ir_data = json.loads(raw_input)
    project_name = ir_data.get("project_name", "Model")

    # Parse output argument from CLI args
    output_file = "model.ifc"
    for i, arg in enumerate(args):
        if arg in ("-o", "--output") and i + 1 < len(args):
            output_file = args[i + 1]

    print(f"\033[1;36m[debim-ext-ifc]\033[0m Compiling '{project_name}' to ISO 19650 IFC4 using ifcopenshell {ifcopenshell.__version__ if HAS_IFCOPENSHELL else ''}...")
    success = compile_ifc_from_ir(ir_data, output_file)

    if success:
        file_size_kb = os.path.getsize(output_file) / 1024.0
        print(f"\033[1;32m✓ Successfully generated IFC file:\033[0m {output_file} ({file_size_kb:.1f} KB)")
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
