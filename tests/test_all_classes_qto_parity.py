"""
Automated All-Classes & Geometry-Options QTO Parity Suite (IFC4 + IFC4.3).

Mirrors `tests/test_all_classes_parity.py` for Quantitative Take-Off (QTO):
1. Generates a valid .debim manifest for each of the 143 supported exemplar IFC
   classes, runs `debim qto --format json`, compiles to IFC4 STEP, and runs
   `compare_qto_parity(..., compute_mesh_gt=True)` verifying `LOST_IN_QTO == 0`
   and `QTO_DIFF == 0`.
2. Tests key geometry variants (circular column, curved wall, sloped gable wall,
   sloped 3D beam, polygon slab, polygon space, and wall with hosted door/window
   openings) against both analytical ground-truth formulas and `ifcopenshell.geom`
   mesh ground truth.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest
import yaml

from debim.docs.exemplar import generate_exemplar_manifest, get_supported_exemplar_classes
from debim.qto_parity import (
    _AREA_CLASSES,
    _VOLUMETRIC_CLASSES,
    _is_non_element_qto_class,
    compare_qto_parity,
)


ALL_CLASSES = get_supported_exemplar_classes()

RUST_BIN = Path(__file__).resolve().parent.parent / "src" / "debim" / "_bin" / (
    "debim.exe" if sys.platform == "win32" else "debim"
)


def _run_rust_qto(debim_path: Path) -> Dict[str, Any]:
    proc = subprocess.run(
        [str(RUST_BIN), "qto", "-m", str(debim_path), "--format", "json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return json.loads(proc.stdout)


def _run_rust_compile(debim_path: Path, ifc_path: Path) -> None:
    subprocess.run(
        [str(RUST_BIN), "compile", "-m", str(debim_path), "-o", str(ifc_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )


def _item_volume(item: Dict[str, Any]) -> float:
    for key in ("net_volume_m3", "concrete_m3"):
        val = float(item.get(key) or 0.0)
        if val > 0.0:
            return val
    return 0.0


def _item_area(item: Dict[str, Any]) -> float:
    for key in ("net_area_m2", "area_m2"):
        val = float(item.get(key) or 0.0)
        if val > 0.0:
            return val
    return 0.0


@pytest.mark.parametrize("ifc_class", ALL_CLASSES)
def test_exemplar_class_qto_parity(ifc_class: str, tmp_path: Path):
    manifest = generate_exemplar_manifest(class_name=ifc_class)
    data = manifest.model_dump(by_alias=True, exclude_none=True)
    data.setdefault("schema", "IFC4-Minimal")

    debim_path = tmp_path / f"{ifc_class}.debim"
    ifc_path = tmp_path / f"{ifc_class}.ifc"
    debim_path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")

    # 1. Verify Rust `debim qto --format json` emits a QtoItem for every element tag
    qto_payload = _run_rust_qto(debim_path)
    qto_items: List[Dict[str, Any]] = qto_payload.get("items") or []
    qto_by_tag = {str(it["tag"]): it for it in qto_items if it.get("tag")}

    expected_tags = [
        str(el["tag"])
        for el in (data.get("elements") or [])
        if el.get("tag") and not _is_non_element_qto_class(el.get("class"))
    ]
    for tag in expected_tags:
        assert tag in qto_by_tag, f"{ifc_class} tag '{tag}' missing from `debim qto --format json`"
        item = qto_by_tag[tag]
        cls_upper = str(item.get("class") or ifc_class).upper()
        if cls_upper in _VOLUMETRIC_CLASSES:
            assert _item_volume(item) > 0.0, f"{ifc_class} ({tag}) has non-positive volume: {item}"
        if cls_upper in _AREA_CLASSES:
            assert _item_area(item) > 0.0, f"{ifc_class} ({tag}) has non-positive area: {item}"

    # 2. Compile to IFC and verify `compare_qto_parity(..., compute_mesh_gt=True)`
    _run_rust_compile(debim_path, ifc_path)
    report = compare_qto_parity(ifc_path, debim_path, compute_mesh_gt=True, rust_bin=RUST_BIN)
    counts = report.counts_by_status

    assert counts["LOST_IN_QTO"] == 0, f"{ifc_class} has LOST_IN_QTO entries: {report.entries}"
    assert counts["QTO_DIFF"] == 0, f"{ifc_class} has QTO_DIFF entries: {report.entries}"


GEOMETRY_VARIANTS: Dict[str, Dict[str, Any]] = {
    "circular_column": {
        "elements": [
            {
                "class": "IfcColumn",
                "tag": "COL-CIRC-01",
                "material": "CONC",
                "profile": {"shape": "CIRCULAR", "diameter": 0.40},
                "placement": {"grid": ["1", "A"], "base_storey": "FL1", "top_storey": "FL1"},
            }
        ],
        "expected": {
            "COL-CIRC-01": {
                "volume": math.pi * 0.20 * 0.20 * 3.0,
                "length": 3.0,
            }
        },
        "rel_tol": 0.02,
    },
    "curved_wall": {
        "elements": [
            {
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
                    "arc_segments": 24,
                },
            }
        ],
        "expected": {
            "W-CURVED-01": {
                # chord = sqrt(32) = 5.6568542, theta = 2*asin(chord/(2*4))
                "length": 2.0 * 4.0 * math.asin(math.hypot(4.0, 4.0) / 8.0),
                "area": (2.0 * 4.0 * math.asin(math.hypot(4.0, 4.0) / 8.0)) * 3.0,
                "volume": (2.0 * 4.0 * math.asin(math.hypot(4.0, 4.0) / 8.0)) * 3.0 * 0.15,
            }
        },
        "rel_tol": 0.02,
    },
    "sloped_gable_wall": {
        "elements": [
            {
                "class": "IfcWall",
                "tag": "W-GABLE-01",
                "material": "BRICK",
                "thickness": 0.15,
                "height": 2.5,
                "top_profile": [[0.0, 2.5], [2.5, 4.0], [5.0, 2.5]],
                "placement": {"storey": "FL1", "from_grid": ["1", "A"], "to_grid": ["2", "A"]},
            }
        ],
        "expected": {
            "W-GABLE-01": {
                "length": 5.0,
                "area": 16.25,
                "volume": 16.25 * 0.15,
            }
        },
        "rel_tol": 0.01,
    },
    "sloped_beam": {
        "elements": [
            {
                "class": "IfcBeam",
                "tag": "B-SLOPED-01",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.25, "depth": 0.50},
                "placement": {
                    "storey": "FL1",
                    "from_pos": [0.0, 0.0, 3.0],
                    "to_pos": [4.0, 0.0, 6.0],
                },
            }
        ],
        "expected": {
            "B-SLOPED-01": {
                "length": 5.0,
                "volume": 0.25 * 0.50 * 5.0,
            }
        },
        "rel_tol": 0.01,
    },
    "polygon_slab": {
        "elements": [
            {
                "class": "IfcSlab",
                "tag": "SLAB-POLY-01",
                "material": "CONC",
                "thickness": 0.20,
                "placement": {
                    "storey": "FL1",
                    "boundary": [
                        [0.0, 0.0],
                        [5.0, 0.0],
                        [5.0, 3.0],
                        [2.0, 3.0],
                        [2.0, 5.0],
                        [0.0, 5.0],
                    ],
                },
            }
        ],
        "expected": {
            "SLAB-POLY-01": {
                "area": 19.0,
                "volume": 19.0 * 0.20,
            }
        },
        "rel_tol": 0.01,
    },
    "polygon_space": {
        "elements": [
            {
                "class": "IfcSpace",
                "tag": "SPC-POLY-01",
                "name": "L-Shaped Room",
                "height": 3.0,
                "placement": {
                    "storey": "FL1",
                    "boundary_points": [
                        [0.0, 0.0],
                        [5.0, 0.0],
                        [5.0, 3.0],
                        [2.0, 3.0],
                        [2.0, 5.0],
                        [0.0, 5.0],
                    ],
                },
            }
        ],
        "expected": {
            "SPC-POLY-01": {
                "area": 19.0,
                "volume": 19.0 * 3.0,
            }
        },
        "rel_tol": 0.01,
    },
    "wall_with_openings": {
        "elements": [
            {
                "class": "IfcWall",
                "tag": "W-HOST-01",
                "material": "BRICK",
                "thickness": 0.15,
                "height": 3.0,
                "placement": {"storey": "FL1", "from_grid": ["1", "A"], "to_grid": ["2", "A"]},
            },
            {
                "class": "IfcDoor",
                "tag": "D-01",
                "material": "WOOD",
                "width": 0.90,
                "height": 2.10,
                "placement": {"host_wall": "W-HOST-01", "offset_distance": 1.0, "sill_height": 0.0},
            },
            {
                "class": "IfcWindow",
                "tag": "WIN-01",
                "material": "GLASS",
                "width": 1.20,
                "height": 1.20,
                "placement": {"host_wall": "W-HOST-01", "offset_distance": 3.0, "sill_height": 0.90},
            },
        ],
        "expected": {
            "W-HOST-01": {
                "length": 5.0,
                "area": 15.0 - (0.90 * 2.10) - (1.20 * 1.20),
                "volume": (15.0 - (0.90 * 2.10) - (1.20 * 1.20)) * 0.15,
            },
            "D-01": {
                "area": 0.90 * 2.10,
            },
            "WIN-01": {
                "area": 1.20 * 1.20,
            },
        },
        "rel_tol": 0.01,
    },
}


@pytest.mark.parametrize("variant_name", list(GEOMETRY_VARIANTS.keys()))
def test_geometry_variant_qto_parity(variant_name: str, tmp_path: Path):
    spec = GEOMETRY_VARIANTS[variant_name]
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
            {"id": "WOOD", "name": "Wood", "category": "timber"},
            {"id": "GLASS", "name": "Glass", "category": "glazing"},
        ],
        "elements": spec["elements"],
    }

    debim_path = tmp_path / f"{variant_name}.debim"
    ifc_path = tmp_path / f"{variant_name}.ifc"
    debim_path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")

    # 1. Verify analytical QTO from `debim qto --format json`
    qto_payload = _run_rust_qto(debim_path)
    qto_by_tag = {str(it["tag"]): it for it in (qto_payload.get("items") or []) if it.get("tag")}
    rel_tol = float(spec.get("rel_tol", 0.01))

    for tag, exp in spec["expected"].items():
        assert tag in qto_by_tag, f"{variant_name} missing tag '{tag}' in `debim qto --format json`"
        item = qto_by_tag[tag]
        if "volume" in exp:
            got_vol = _item_volume(item)
            assert got_vol == pytest.approx(exp["volume"], rel=rel_tol), (
                f"{variant_name} ({tag}) volume mismatch: got={got_vol}, expected={exp['volume']}"
            )
        if "area" in exp:
            got_area = _item_area(item)
            assert got_area == pytest.approx(exp["area"], rel=rel_tol), (
                f"{variant_name} ({tag}) area mismatch: got={got_area}, expected={exp['area']}"
            )
        if "length" in exp:
            got_len = float(item.get("length_m") or 0.0)
            assert got_len == pytest.approx(exp["length"], rel=rel_tol), (
                f"{variant_name} ({tag}) length mismatch: got={got_len}, expected={exp['length']}"
            )

    # 2. Compile to IFC and verify mesh/embedded QTO parity
    _run_rust_compile(debim_path, ifc_path)
    report = compare_qto_parity(ifc_path, debim_path, compute_mesh_gt=True, rust_bin=RUST_BIN)
    counts = report.counts_by_status
    assert counts["LOST_IN_QTO"] == 0, f"{variant_name} has LOST_IN_QTO: {report.entries}"
    assert counts["QTO_DIFF"] == 0, f"{variant_name} has QTO_DIFF: {report.entries}"
