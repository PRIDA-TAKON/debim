import json
import math
from pathlib import Path
import yaml

from debim.cli import main as cli_main
from debim.mesh_parity import (
    _estimate_html_element_mesh,
    _normalize_html_parent_tag,
    compare_3way_ifc_html,
    compare_html_ifc_parity,
    extract_rust_ir_element_polygons,
)


def test_mesh_parity_1_to_1_match_and_detail(tmp_path: Path):
    manifest_path = tmp_path / "parity_house.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-PARITY", "name": "Parity Test"},
                "spatial_structure": {
                    "storeys": [{"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}]
                },
                "grids": {"axes_x": {"1": 0.0, "2": 4.0}, "axes_y": {"A": 0.0, "B": 4.0}},
                "materials": [
                    {"id": "CONC", "name": "Concrete", "category": "concrete"},
                    {"id": "BRICK", "name": "Brick", "category": "masonry"},
                ],
                "elements": [
                    {
                        "class": "IfcColumn",
                        "tag": "C1",
                        "material": "CONC",
                        "profile": {"shape": "BOX", "width": 0.25, "depth": 0.25},
                        "placement": {"grid": ["1", "A"], "base_storey": "FL1", "top_storey": "FL1"},
                    },
                    {
                        "class": "IfcWall",
                        "tag": "W1",
                        "material": "BRICK",
                        "thickness": 0.15,
                        "height": 3.0,
                        "placement": {"from_grid": ["1", "A"], "to_grid": ["2", "A"], "storey": "FL1"},
                        "children": [
                            {
                                "class": "IfcDoor",
                                "tag": "D1",
                                "dimensions": {"width": 0.90, "height": 2.0},
                                "offset_distance": 2.0,
                            }
                        ],
                    },
                ],
            },
            f,
            allow_unicode=True,
            sort_keys=False,
        )

    report = compare_html_ifc_parity(manifest_path)
    by_tag = {e.tag: e for e in report.entries}

    assert by_tag["C1"].status == "MATCH"
    assert by_tag["C1"].html_triangles == 12
    assert by_tag["C1"].ifc_triangles == 12

    assert by_tag["D1"].status == "MATCH"
    assert by_tag["D1"].html_triangles == 48
    assert by_tag["D1"].ifc_triangles == 48

    assert by_tag["W1"].status == "MATCH"


def test_cli_parity_json(tmp_path: Path, capsys):
    manifest_path = tmp_path / "cli_parity.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-CLI-PAR", "name": "CLI Parity"},
                "spatial_structure": {"storeys": [{"id": "FL1", "name": "FL1", "elevation": 0.0, "height": 3.0}]},
                "grids": {"axes_x": {"1": 0.0}, "axes_y": {"A": 0.0}},
                "materials": [{"id": "CONC", "name": "Concrete", "category": "concrete"}],
                "elements": [
                    {
                        "class": "IfcColumn",
                        "tag": "C1",
                        "material": "CONC",
                        "profile": {"shape": "BOX", "width": 0.25, "depth": 0.25},
                        "placement": {"grid": ["1", "A"], "base_storey": "FL1", "top_storey": "FL1"},
                    }
                ],
            },
            f,
        )

    cli_main(["parity", "-m", str(manifest_path), "--format", "json"])
    out = capsys.readouterr().out
    data = json.loads(out)
    assert data["summary"]["status_counts"]["MATCH"] == 1
    assert data["entries"][0]["tag"] == "C1"


def test_normalize_html_parent_tag_sub_elements():
    known = {"STAIR-01", "RL-BALC1", "ROOF-HIP", "CIV-01"}

    # IfcStair sub-elements
    for sub in (
        "STAIR-01-F1",
        "STAIR-01-F2",
        "STAIR-01-Flight-1",
        "STAIR-01-Step-1",
        "STAIR-01-TreadFinish-12",
        "STAIR-01-Landing",
        "STAIR-01-LandingBeam-1",
        "STAIR-01-WaistSlab",
        "STAIR-01-Railing-Post-1",
        "STAIR-01-Railing-Rail-2",
    ):
        assert _normalize_html_parent_tag(sub, known) == "STAIR-01"

    # IfcRailing sub-elements
    for sub in (
        "RL-BALC1-Post-1",
        "RL-BALC1-BasePlate-1",
        "RL-BALC1-Rail-1",
        "RL-BALC1-Joint-2",
        "RL-BALC1-ChildRail-1",
        "RL-BALC1-Glass-1",
        "RL-BALC1-BottomRail-1",
        "RL-BALC1-Baluster-1-3",
        "RL-BALC1-Cable-1-2",
        "RL-BALC1-MidRail-1-1",
    ):
        assert _normalize_html_parent_tag(sub, known) == "RL-BALC1"

    # Standalone stair-railing tag takes precedence when itself is in known_tags
    assert _normalize_html_parent_tag("STAIR-01-Railing-Post-1", {"STAIR-01", "STAIR-01-Railing"}) == "STAIR-01-Railing"

    # IfcRoof sub-elements (RoofFraming, RoofRidge, FasciaBoard, RoofCovering)
    for sub in (
        "ROOF-HIP-Purlin-1",
        "ROOF-HIP-Rafter-2",
        "ROOF-HIP-JackRafter-1",
        "ROOF-HIP-VergeRafter-1",
        "ROOF-HIP-KingPost-1",
        "ROOF-HIP-RidgeBeam",
        "ROOF-HIP-TieBeam",
        "ROOF-HIP-WP-East",
        "ROOF-HIP-Fascia-1",
        "ROOF-HIP-Eave-1",
        "ROOF-HIP-Verge-1",
        "ROOF-HIP-Ridge",
        "ROOF-HIP-EastSlope",
        "ROOF-HIP-NorthHip",
    ):
        assert _normalize_html_parent_tag(sub, known) == "ROOF-HIP"

    # Unrelated tag is left unchanged
    assert _normalize_html_parent_tag("OTHER-Post-1", known) == "OTHER-Post-1"

    # Civil sub-elements
    for sub in (
        "CIV-01-Deck",
        "CIV-01-Pier-1",
        "CIV-01-Footing",
        "CIV-01-Stem",
        "CIV-01-LeftRail",
        "CIV-01-RightRail",
        "CIV-01-Sleeper-1",
        "CIV-01-carriageway",
    ):
        assert _normalize_html_parent_tag(sub, known) == "CIV-01"


def test_curved_slab_polygon_count_in_dimensions_and_parity(tmp_path: Path):
    # Direct unit test for _estimate_html_element_mesh when polygon is stored under dimensions.polygon
    pts_64 = [[round(5.0 * math.cos(2 * math.pi * i / 64), 4), round(5.0 * math.sin(2 * math.pi * i / 64), 4)] for i in range(64)]
    faces, tris = _estimate_html_element_mesh(
        {"class": "IfcSlab", "dimensions": {"width": 10.0, "depth": 10.0, "height": 0.2, "polygon": pts_64}}
    )
    assert faces == 66
    assert tris == 252

    # Closed polygon (last == first) should yield the same count
    faces_closed, tris_closed = _estimate_html_element_mesh(
        {"class": "IfcSlab", "dimensions": {"polygon": pts_64 + [pts_64[0]]}}
    )
    assert faces_closed == 66
    assert tris_closed == 252

    # End-to-end parity check with a 64-vertex polygonal IfcSlab
    manifest_path = tmp_path / "curved_slab.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-CURVED", "name": "Curved Slab Parity"},
                "spatial_structure": {
                    "storeys": [{"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}]
                },
                "grids": {"axes_x": {"1": 0.0}, "axes_y": {"A": 0.0}},
                "materials": [{"id": "CONC", "name": "Concrete", "category": "concrete"}],
                "elements": [
                    {
                        "class": "IfcSlab",
                        "tag": "SPACE-1-FLOOR",
                        "material": "CONC",
                        "thickness": 0.20,
                        "placement": {"storey": "FL1", "boundary": pts_64},
                    }
                ],
            },
            f,
            sort_keys=False,
        )

    report = compare_html_ifc_parity(manifest_path)
    by_tag = {e.tag: e for e in report.entries}
    slab = by_tag["SPACE-1-FLOOR"]
    assert slab.status == "MATCH"
    assert slab.html_faces == 66
    assert slab.html_triangles == 252
    assert slab.ifc_faces == 66
    assert slab.ifc_triangles == 252


def test_ifcspace_matches_by_name_not_longname(tmp_path: Path):
    manifest_path = tmp_path / "space_parity.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-SPACE", "name": "Space Parity"},
                "spatial_structure": {
                    "storeys": [{"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}]
                },
                "grids": {"axes_x": {"1": 0.0, "2": 4.0}, "axes_y": {"A": 0.0, "B": 4.0}},
                "materials": [],
                "elements": [
                    {
                        "class": "IfcSpace",
                        "tag": "SPACE-L1-HALL",
                        "name": "สเปสโถงกลาง (Central Hall)",
                        "placement": {
                            "storey": "FL1",
                            "boundary_points": [[0.0, 0.0], [4.0, 0.0], [4.0, 4.0], [0.0, 4.0]],
                            "height": 3.0,
                        },
                    }
                ],
            },
            f,
            allow_unicode=True,
            sort_keys=False,
        )

    report = compare_html_ifc_parity(manifest_path)
    by_tag = {e.tag: e for e in report.entries}
    assert "SPACE-L1-HALL" in by_tag
    assert "สเปสโถงกลาง (Central Hall)" not in by_tag
    sp = by_tag["SPACE-L1-HALL"]
    assert sp.status == "MATCH"
    assert sp.ifc_class == "IFCSPACE"
    assert sp.html_triangles == sp.ifc_triangles


def test_pipe_segment_multi_waypoint_parity(tmp_path: Path):
    faces, tris = _estimate_html_element_mesh(
        {"class": "IfcPipeSegment", "points": [[0.0, 0.0, 1.0], [2.0, 0.0, 1.0], [2.0, 0.0, 0.0]]}
    )
    assert faces == 68
    assert tris == 256

    manifest_path = tmp_path / "pipe_parity.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-PIPE", "name": "Pipe Parity"},
                "spatial_structure": {
                    "storeys": [{"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0}]
                },
                "grids": {"axes_x": {"1": 0.0}, "axes_y": {"A": 0.0}},
                "materials": [{"id": "PVC", "name": "PVC", "category": "plastic"}],
                "elements": [
                    {
                        "class": "IfcPipeSegment",
                        "tag": "PIPE-MULTI-01",
                        "material": "PVC",
                        "nominal_diameter": 0.05,
                        "placement": {
                            "storey": "FL1",
                            "from_grid": ["1", "A"],
                            "to_grid": ["1", "A"],
                            "from_offset": [0.0, 0.0, 1.0],
                            "to_offset": [2.0, 0.0, 0.0],
                            "routing": "ORTHOGONAL",
                        },
                    }
                ],
            },
            f,
            sort_keys=False,
        )

    report = compare_html_ifc_parity(manifest_path)
    by_tag = {e.tag: e for e in report.entries}
    pipe = by_tag["PIPE-MULTI-01"]
    assert pipe.status == "MATCH"
    assert pipe.html_triangles == 256
    assert pipe.ifc_triangles == 256


def test_ifcstair_html_triangles_gte_ifc_triangles(tmp_path: Path):
    from debim.docs.exemplar import generate_exemplar_manifest

    manifest = generate_exemplar_manifest(class_name="IfcStair")
    data = manifest.model_dump(by_alias=True, exclude_none=True)
    data.setdefault("schema", "IFC4-Minimal")

    manifest_path = tmp_path / "stair_parity.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)

    report = compare_html_ifc_parity(manifest_path)
    by_tag = {e.tag: e for e in report.entries}
    stair = by_tag["STR-01"]
    assert stair.ifc_class == "IFCSTAIR"
    assert stair.html_triangles >= stair.ifc_triangles
    assert stair.status == "MATCH"


def test_3way_parity_orig_ifc_vs_new_ifc_vs_html(tmp_path: Path, capsys):
    manifest_path = tmp_path / "model.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-3WAY", "name": "3-Way Test"},
                "spatial_structure": {"storeys": [{"id": "FL1", "name": "FL1", "elevation": 0.0, "height": 3.0}]},
                "grids": {"axes_x": {"1": 0.0, "2": 4.0}, "axes_y": {"A": 0.0}},
                "materials": [{"id": "CONC", "name": "Concrete", "category": "concrete"}],
                "elements": [
                    {
                        "class": "IfcColumn",
                        "tag": "C1",
                        "material": "CONC",
                        "profile": {"shape": "BOX", "width": 0.25, "depth": 0.25},
                        "placement": {"grid": ["1", "A"], "base_storey": "FL1", "top_storey": "FL1"},
                    }
                ],
            },
            f,
        )

    orig_ifc = tmp_path / "orig.ifc"
    cli_main(["compile", "-m", str(manifest_path), "-o", str(orig_ifc)])
    capsys.readouterr()

    rep3 = compare_3way_ifc_html(orig_ifc, manifest_path)
    assert rep3.counts_by_status["MATCH_3WAY"] == 1
    assert rep3.total_orig_ifc_triangles == 12
    assert rep3.total_new_ifc_triangles == 12
    assert rep3.total_html_triangles == 12

    cli_main(["parity", "-m", str(manifest_path), "--orig-ifc", str(orig_ifc), "--format", "json"])
    out = json.loads(capsys.readouterr().out)
    assert out["summary"]["status_counts"]["MATCH_3WAY"] == 1


def test_rust_ir_fast_path_parity(tmp_path: Path):
    manifest_path = tmp_path / "ir_fast.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-IR", "name": "IR Fast"},
                "spatial_structure": {"storeys": [{"id": "FL1", "name": "FL1", "elevation": 0.0, "height": 3.0}]},
                "grids": {"axes_x": {"1": 0.0, "2": 4.0}, "axes_y": {"A": 0.0}},
                "materials": [{"id": "CONC", "name": "Concrete", "category": "concrete"}],
                "elements": [
                    {
                        "class": "IfcColumn",
                        "tag": "C1",
                        "material": "CONC",
                        "profile": {"shape": "BOX", "width": 0.25, "depth": 0.25},
                        "placement": {"grid": ["1", "A"], "base_storey": "FL1", "top_storey": "FL1"},
                    }
                ],
            },
            f,
        )

    ir_map = extract_rust_ir_element_polygons(manifest_path)
    assert ir_map["C1"].triangles == 12
    rep = compare_html_ifc_parity(manifest_path, use_rust_ir=True)
    assert rep.counts_by_status["MATCH"] == 1


def test_3way_parity_unnamed_sanitary_terminal_matches_by_global_id(tmp_path: Path, capsys):
    import re

    gid = "2O2Fr$t4X7Zf8NOew3FLOH"
    gid8 = gid[:8]
    imported_tag = f"TERM-{gid8}"

    manifest_path = tmp_path / "sanitary.debim"
    with open(manifest_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            {
                "schema": "IFC4-Minimal",
                "project": {"id": "PRJ-SAN", "name": "Sanitary 3-Way Test"},
                "spatial_structure": {
                    "storeys": [{"id": "FL1", "name": "FL1", "elevation": 0.0, "height": 3.0}]
                },
                "grids": {"axes_x": {"1": 0.0}, "axes_y": {"A": 0.0}},
                "materials": [{"id": "CERAMIC", "name": "Ceramic", "category": "ceramic"}],
                "elements": [
                    {
                        "class": "IfcSanitaryTerminal",
                        "tag": imported_tag,
                        "material": "CERAMIC",
                        "dimensions": {"width": 0.45, "depth": 0.65, "height": 0.75},
                        "placement": {"grid": ["1", "A"], "storey": "FL1"},
                    }
                ],
            },
            f,
            sort_keys=False,
        )

    orig_ifc = tmp_path / "orig.ifc"
    cli_main(["compile", "-m", str(manifest_path), "-o", str(orig_ifc)])
    capsys.readouterr()

    # Simulate an external buildingSMART IFC where IFCSANITARYTERMINAL has Name=$ and Tag=$
    ifc_text = orig_ifc.read_text(encoding="utf-8")
    ifc_text_unnamed = re.sub(
        r"(IFCSANITARYTERMINAL\()'[^']*'((?:,[^,]*){1}),'[^']*'((?:,[^,]*){4}),[^,]*((?:,[^)]*)\);)",
        rf"\g<1>'{gid}'\g<2>,$\g<3>,$\g<4>",
        ifc_text,
        count=1,
    )
    assert ifc_text_unnamed != ifc_text
    orig_ifc.write_text(ifc_text_unnamed, encoding="utf-8")

    rep3 = compare_3way_ifc_html(orig_ifc, manifest_path)
    assert rep3.counts_by_status["LOST_IN_IMPORT"] == 0
    assert rep3.counts_by_status["EXTRA_IN_DERIVED"] == 0
    assert rep3.counts_by_status["MATCH_3WAY"] == 1
    assert rep3.entries[0].tag == imported_tag
    assert rep3.entries[0].status == "MATCH_3WAY"
