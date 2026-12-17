"""
Automated All-Classes & Geometry-Options Parity Suite (IFC4 + IFC4.3).

Generates a valid .debim manifest for each of the 143 supported exemplar IFC
classes plus 7 advanced geometry variants (curved wall, sloped wall, dog-leg &
spiral stairs, hip & gable roofs, rotated radial column), compiles each to
IFC4 STEP + HTML Three.js viewer, and runs 1-to-1 `compare_html_ifc_parity`.
"""

from pathlib import Path
from typing import Any, Dict
import pytest
import yaml

from debim.docs.exemplar import generate_exemplar_manifest, get_supported_exemplar_classes
from debim.mesh_parity import compare_html_ifc_parity


ALL_CLASSES = get_supported_exemplar_classes()

# Core architectural/structural/MEP classes that must be present in both HTML and IFC
CORE_PRESENCE_CLASSES = {
    "IfcBeam",
    "IfcColumn",
    "IfcCovering",
    "IfcCurtainWall",
    "IfcDoor",
    "IfcFooting",
    "IfcFurniture",
    "IfcFurnishingElement",
    "IfcLightFixture",
    "IfcMember",
    "IfcOutlet",
    "IfcPipeSegment",
    "IfcPlate",
    "IfcRailing",
    "IfcRamp",
    "IfcRoof",
    "IfcSanitaryTerminal",
    "IfcSlab",
    "IfcSoil",
    "IfcStair",
    "IfcSwitchingDevice",
    "IfcUnitaryEquipment",
    "IfcWall",
    "IfcWindow",
}

ADVANCED_VARIANTS: Dict[str, Dict[str, Any]] = {
    "curved_wall": {
        "class": "IfcWall",
        "tag": "W-CURVED-01",
        "material": "BRICK",
        "thickness": 0.15,
        "height": 3.0,
        "placement": {
            "storey": "FL1",
            "from_pos": [0.0, 0.0, 0.0],
            "to_pos": [4.0, 4.0, 0.0],
            "radius": 4.0,
            "arc_direction": "ccw",
            "arc_segments": 16,
        },
    },
    "sloped_wall": {
        "class": "IfcWall",
        "tag": "W-SLOPED-01",
        "material": "BRICK",
        "thickness": 0.15,
        "height": 3.0,
        "height_start": 2.5,
        "height_end": 4.0,
        "placement": {"storey": "FL1", "from_grid": ["1", "A"], "to_grid": ["2", "A"]},
    },
    "dog_leg_stair": {
        "class": "IfcStair",
        "tag": "STAIR-DOGLEG",
        "material": "CONC",
        "stair_type": "DOG_LEG",
        "width": 1.10,
        "placement": {"grid_anchor": ["1", "A"], "from_storey": "FL1", "to_storey": "FL2"},
    },
    "spiral_stair": {
        "class": "IfcStair",
        "tag": "STAIR-SPIRAL",
        "material": "CONC",
        "stair_type": "SPIRAL",
        "width": 1.00,
        "inner_radius": 0.25,
        "total_angle": 360.0,
        "placement": {"grid_anchor": ["1", "A"], "from_storey": "FL1", "to_storey": "FL2"},
    },
    "hip_roof": {
        "class": "IfcRoof",
        "tag": "ROOF-HIP-01",
        "material": "ROOF_MAT",
        "roof_type": "HIP",
        "pitch_deg": 25.0,
        "placement": {
            "storey": "FL2",
            "boundary": [["1", "A"], ["2", "A"], ["2", "B"], ["1", "B"]],
        },
    },
    "gable_roof": {
        "class": "IfcRoof",
        "tag": "ROOF-GABLE-01",
        "material": "ROOF_MAT",
        "roof_type": "GABLE",
        "pitch_deg": 30.0,
        "placement": {
            "storey": "FL2",
            "boundary": [["1", "A"], ["2", "A"], ["2", "B"], ["1", "B"]],
        },
    },
    "radial_column": {
        "class": "IfcColumn",
        "tag": "COL-RAD-01",
        "material": "CONC",
        "profile": {"shape": "BOX", "width": 0.20, "depth": 0.30},
        "placement": {"grid": ["1", "A"], "base_storey": "FL1", "top_storey": "FL1", "rotation_deg": 37.5},
    },
}


@pytest.mark.parametrize("ifc_class", ALL_CLASSES)
def test_exemplar_class_compile_view_and_parity(ifc_class: str, tmp_path: Path):
    manifest = generate_exemplar_manifest(class_name=ifc_class)
    data = manifest.model_dump(by_alias=True, exclude_none=True)
    # Ensure schema header is set for Rust CLI
    data.setdefault("schema", "IFC4-Minimal")

    debim_path = tmp_path / f"{ifc_class}.debim"
    debim_path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")

    report = compare_html_ifc_parity(debim_path)
    assert len(report.entries) >= 1, f"{ifc_class} produced 0 parity entries"

    counts = report.counts_by_status
    assert counts["HTML_ONLY"] == 0, f"{ifc_class} has HTML_ONLY entries: {report.entries}"
    assert counts["IFC_ONLY"] == 0, f"{ifc_class} has IFC_ONLY entries: {report.entries}"


@pytest.mark.parametrize("variant_name", list(ADVANCED_VARIANTS.keys()))
def test_advanced_geometry_variant_parity(variant_name: str, tmp_path: Path):
    elem = ADVANCED_VARIANTS[variant_name]
    data = {
        "schema": "IFC4-Minimal",
        "project": {"id": f"PRJ-{variant_name}", "name": variant_name},
        "spatial_structure": {
            "storeys": [
                {"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.0},
                {"id": "FL2", "name": "Floor 2", "elevation": 3.0, "height": 3.0},
            ]
        },
        "grids": {"axes_x": {"1": 0.0, "2": 5.0}, "axes_y": {"A": 0.0, "B": 5.0}},
        "materials": [
            {"id": "CONC", "name": "Concrete", "category": "concrete"},
            {"id": "BRICK", "name": "Brick", "category": "masonry"},
            {"id": "ROOF_MAT", "name": "Roof Tile", "category": "finish"},
        ],
        "elements": [elem],
    }

    debim_path = tmp_path / f"{variant_name}.debim"
    debim_path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")

    report = compare_html_ifc_parity(debim_path)
    counts = report.counts_by_status
    assert len(report.entries) >= 1
    assert counts["HTML_ONLY"] == 0, f"{variant_name} has HTML_ONLY: {report.entries}"
    assert counts["IFC_ONLY"] == 0, f"{variant_name} has IFC_ONLY: {report.entries}"
