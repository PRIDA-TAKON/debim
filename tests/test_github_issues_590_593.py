"""Regression tests for GitHub issues #590, #591, #592, and #593."""

from debim.resolver import resolve_manifest
from debim.schema import ProjectManifest


def test_issue_590_curtain_wall_schema_and_resolve():
    """IfcCurtainWall should be accepted by ProjectManifest and resolved cleanly."""
    data = {
        "project": {"id": "P-590", "name": "Curtain Wall Repro"},
        "spatial_structure": {
            "storeys": [{"id": "L0", "name": "Ground", "elevation": 0.0, "height": 5.6}]
        },
        "grids": {
            "axes_x": {"A": 0.0, "B": 10.0},
            "axes_y": {"1": 0.0, "2": 10.0},
        },
        "materials": [
            {"id": "GLASS", "name": "Clear Glass", "category": "glass"},
            {"id": "ALUM", "name": "Aluminum", "category": "steel"},
        ],
        "elements": [
            {
                "class": "IfcCurtainWall",
                "tag": "CW1",
                "material": "GLASS",
                "frame_material": "ALUM",
                "predefined_type": "POST_AND_BEAM",
                "height": 5.60,
                "placement": {"from_grid": ["A", "1"], "to_grid": ["B", "1"], "storey": "L0"},
            }
        ],
    }
    manifest = ProjectManifest.model_validate(data)
    resolved = resolve_manifest(manifest)
    assert len(resolved.curtain_walls) == 1
    assert resolved.curtain_walls[0].tag == "CW1"
    assert resolved.curtain_walls[0].length == 10.0


def test_issue_593_slab_numeric_coordinate_boundary_and_wall_surface_detail():
    """IfcSlab.placement.boundary should accept numeric [x, y] coordinate pairs, and IfcWall should accept surface_detail."""
    data = {
        "project": {"id": "P-593", "name": "Church on the Water"},
        "spatial_structure": {
            "storeys": [{"id": "L0", "name": "Ground", "elevation": 0.0, "height": 4.0}]
        },
        "grids": {
            "axes_x": {"A": 0.0, "B": 10.0},
            "axes_y": {"1": 0.0, "2": 10.0},
        },
        "materials": [
            {"id": "CONC", "name": "Architectural Concrete", "category": "concrete"},
            {"id": "WATER", "name": "Reflecting Pond Water", "category": "water"},
        ],
        "elements": [
            {
                "class": "IfcSlab",
                "tag": "POND_1",
                "material": "WATER",
                "thickness": 0.15,
                "placement": {
                    "boundary": [[1.5, 2.0], [8.5, 2.0], [8.5, 9.0], [1.5, 9.0]],
                    "storey": "L0",
                    "offset_z": -0.30,
                },
            },
            {
                "class": "IfcWall",
                "tag": "W_ANDO_1",
                "material": "CONC",
                "thickness": 0.30,
                "height": 4.0,
                "surface_detail": {
                    "pattern": "architectural_concrete",
                    "panel_width": 1.80,
                    "panel_height": 0.90,
                    "tie_rod_cones": True,
                },
                "placement": {"from_grid": ["A", "1"], "to_grid": ["B", "1"], "storey": "L0"},
            },
        ],
    }
    manifest = ProjectManifest.model_validate(data)
    resolved = resolve_manifest(manifest)
    assert len(resolved.slabs) == 1
    assert resolved.slabs[0].area == 49.0
    assert resolved.slabs[0].polygon == [
        (1.5, 2.0, -0.3),
        (8.5, 2.0, -0.3),
        (8.5, 9.0, -0.3),
        (1.5, 9.0, -0.3),
    ]
    assert len(resolved.walls) == 1


def test_issue_596_rust_qto_covers_all_15_validated_classes():
    """Rust core qto() must emit QtoItem entries for all 15 previously-validated classes."""
    from debim.document import Document

    manifest = {
        "project": {"id": "P-596", "name": "QTO Coverage Matrix"},
        "spatial_structure": {
            "storeys": [
                {"id": "L0", "name": "Ground", "elevation": 0.0, "height": 3.5},
                {"id": "L1", "name": "Roof", "elevation": 3.5, "height": 3.0},
            ]
        },
        "grids": {
            "axes_x": {"A": 0.0, "B": 6.0},
            "axes_y": {"1": 0.0, "2": 4.0},
        },
        "materials": [
            {"id": "CONC", "name": "Concrete", "category": "concrete"},
            {"id": "GLASS", "name": "Glass", "category": "glass"},
        ],
        "elements": [
            {"class": "IfcColumn", "tag": "C1", "material": "CONC", "profile": {"width": 0.3, "depth": 0.3}, "placement": {"grid": ["A", "1"], "storey": "L0"}},
            {"class": "IfcBeam", "tag": "B1", "material": "CONC", "profile": {"width": 0.25, "depth": 0.4}, "placement": {"from_grid": ["A", "1"], "to_grid": ["B", "1"], "storey": "L0"}},
            {
                "class": "IfcWall",
                "tag": "W1",
                "material": "CONC",
                "thickness": 0.15,
                "height": 3.5,
                "placement": {"from_grid": ["A", "1"], "to_grid": ["B", "1"], "storey": "L0"},
                "children": [
                    {"class": "IfcDoor", "tag": "D1", "dimensions": {"width": 1.0, "height": 2.1}, "offset_distance": 1.5},
                    {"class": "IfcWindow", "tag": "WIN1", "dimensions": {"width": 1.2, "height": 1.2}, "sill_height": 0.9, "offset_distance": 3.5},
                ],
            },
            {"class": "IfcSlab", "tag": "S1", "material": "CONC", "thickness": 0.15, "placement": {"boundary": [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]], "storey": "L0"}},
            {"class": "IfcSpace", "tag": "SP1", "name": "Room1", "height": 3.0, "placement": {"boundary": [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]], "storey": "L0"}},
            {"class": "IfcRoof", "tag": "R1", "material": "CONC", "roof_type": "FLAT", "pitch_deg": 0.0, "placement": {"boundary": [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]], "storey": "L1"}},
            {"class": "IfcStair", "tag": "ST1", "material": "CONC", "stair_type": "STRAIGHT", "width": 1.2, "placement": {"grid_anchor": ["A", "1"], "from_storey": "L0", "to_storey": "L1"}},
            {"class": "IfcCurtainWall", "tag": "CW1", "material": "GLASS", "height": 3.5, "placement": {"from_grid": ["A", "2"], "to_grid": ["B", "2"], "storey": "L0"}},
            {"class": "IfcFooting", "tag": "F1", "material": "CONC", "profile": {"width": 1.2, "depth": 1.2, "thickness": 0.4}, "placement": {"grid": ["A", "1"], "storey": "L0"}},
            {"class": "IfcCovering", "tag": "COV1", "material": "CONC", "thickness": 0.02, "placement": {"boundary": [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]], "storey": "L0"}},
            {"class": "IfcFurniture", "tag": "FURN1", "name": "Table", "dimensions": {"width": 1.6, "depth": 0.8, "height": 0.75}, "placement": {"position": [2.0, 2.0, 0.0], "storey": "L0"}},
            {"class": "IfcFurnishingElement", "tag": "FURN2", "name": "Chair", "width": 0.5, "depth": 0.5, "height": 0.8, "placement": {"position": [3.0, 2.0, 0.0], "storey": "L0"}},
            {"class": "IfcBuildingElementProxy", "tag": "PX1", "name": "Proxy", "dimensions": {"width": 1.0, "depth": 1.0, "height": 1.0}, "placement": {"position": [4.0, 2.0, 0.0], "storey": "L0"}},
        ],
    }
    doc = Document(manifest)
    qto = doc.qto()
    classes = {item["class"] for item in qto["items"]}
    expected = {
        "IfcColumn", "IfcBeam", "IfcWall", "IfcSlab", "IfcStair", "IfcRoof", "IfcCurtainWall",
        "IfcSpace", "IfcDoor", "IfcWindow", "IfcFooting", "IfcCovering",
        "IfcFurniture", "IfcFurnishingElement", "IfcBuildingElementProxy",
    }
    assert expected.issubset(classes), f"Missing classes from qto.items: {expected - classes}"

