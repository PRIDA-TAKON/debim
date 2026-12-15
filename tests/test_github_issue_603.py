"""Regression tests for GitHub Issue #603:
per-edge overhang and inline grid-offset expressions in IfcRoof boundary.
"""

import json
import math
import pytest
from pydantic import ValidationError

from debim.schema import (
    Grids,
    IfcRoof,
    Material,
    ProjectInfo,
    ProjectManifest,
    RoofCoveringConfig,
    RoofOverhang,
    RoofPlacement,
    SpatialStructure,
    Storey,
)
from debim.resolver import resolve_manifest


def _base_manifest(elements, sub_grids=None) -> ProjectManifest:
    return ProjectManifest(
        project=ProjectInfo(id="PRJ-603", name="Issue 603 Roof Test"),
        spatial_structure=SpatialStructure(
            storeys=[
                Storey(id="FL1", name="Floor 1", elevation=0.0, height=3.5),
                Storey(id="FL2", name="Floor 2", elevation=3.5, height=3.0),
            ]
        ),
        grids=Grids(
            axes_x={"X2": 2.0, "X5": 5.0, "X8": 8.0},
            axes_y={"Y2_7": 2.7, "Y5": 5.0, "Y8": 8.0},
            sub_grids=sub_grids,
        ),
        materials=[
            Material(
                id="ROOF_TILE",
                name="Concrete Roof Tile",
                category="finish",
                unit_cost_ref="MAT-ROOF-TILE",
            )
        ],
        elements=elements,
    )


def test_roof_inline_grid_offset_expressions_rectangular():
    """Issue #603: resolve_roof parses inline grid-offset arithmetic in boundary."""
    manifest = _base_manifest(
        elements=[
            IfcRoof(
                tag="ROOF-PORCH",
                material="ROOF_TILE",
                roof_type="GABLE",
                pitch_deg=25.0,
                placement=RoofPlacement(
                    storey="FL2",
                    overhang=0.0,
                    ridge_orientation="Y",
                    boundary=[
                        ("X2 + 0.50", "Y2_7"),
                        ("X8", "Y2_7"),
                        ("X8", "Y8 - 0.68"),
                        ("X2 + 0.50", "Y8 - 0.68"),
                    ],
                ),
            )
        ]
    )
    resolved = resolve_manifest(manifest)
    assert len(resolved.roofs) == 1
    r = resolved.roofs[0]

    xs = [p[0] for p in r.footprint_polygon]
    ys = [p[1] for p in r.footprint_polygon]
    assert min(xs) == pytest.approx(2.50)
    assert max(xs) == pytest.approx(8.00)
    assert min(ys) == pytest.approx(2.70)
    assert max(ys) == pytest.approx(7.32)
    assert r.total_footprint_area == pytest.approx(5.50 * 4.62)


def test_roof_inline_grid_offset_expressions_l_shape():
    """Issue #603: L_SHAPE / composite roof boundary supports inline grid-offset arithmetic."""
    manifest = _base_manifest(
        elements=[
            IfcRoof(
                tag="ROOF-L-OFFSET",
                material="ROOF_TILE",
                roof_type="L_SHAPE_HIP",
                pitch_deg=30.0,
                placement=RoofPlacement(
                    storey="FL2",
                    overhang={"front": 0.5, "rear": 0.0, "left": 0.5, "right": 0.5},
                    boundary=[
                        ("X2", "Y2_7"),
                        ("X5", "Y2_7"),
                        ("X5", "Y5"),
                        ("X8", "Y5"),
                        ("X8", "Y8 - 0.50"),
                        ("X2", "Y8 - 0.50"),
                    ],
                ),
            )
        ]
    )
    resolved = resolve_manifest(manifest)
    assert len(resolved.roofs) == 1
    r = resolved.roofs[0]
    ys = [p[1] for p in r.footprint_polygon]
    xs = [p[0] for p in r.footprint_polygon]
    assert min(xs) == pytest.approx(1.5)
    assert max(xs) == pytest.approx(8.5)
    assert min(ys) == pytest.approx(2.2)
    # Rear edge at Y = 8.0 - 0.50 = 7.50 has rear overhang = 0.0
    assert max(ys) == pytest.approx(7.5)


def test_roof_per_edge_overhang_gable_abutting_wall():
    """Issue #603: per-edge overhang prevents rear protrusion into upper-storey wall."""
    manifest = _base_manifest(
        elements=[
            IfcRoof(
                tag="ROOF-FRONT-GABLE",
                material="ROOF_TILE",
                roof_type="GABLE",
                pitch_deg=25.0,
                placement=RoofPlacement(
                    storey="FL2",
                    offset_z=0.30,
                    overhang={"front": 0.6, "rear": 0.0, "left": 0.6, "right": 0.6},
                    ridge_orientation="Y",
                    boundary=[
                        ("X2", "Y2_7"),
                        ("X8", "Y2_7"),
                        ("X8", "Y8"),
                        ("X2", "Y8"),
                    ],
                ),
            )
        ]
    )
    resolved = resolve_manifest(manifest)
    r = resolved.roofs[0]

    # X: [2.0 - 0.6, 8.0 + 0.6] = [1.4, 8.6] -> width = 7.2m
    # Y: [2.7 - 0.6, 8.0 + 0.0] = [2.1, 8.0] -> length = 5.9m (no rear protrusion!)
    xs = [p[0] for p in r.footprint_polygon]
    ys = [p[1] for p in r.footprint_polygon]
    assert min(xs) == pytest.approx(1.4)
    assert max(xs) == pytest.approx(8.6)
    assert min(ys) == pytest.approx(2.1)
    assert max(ys) == pytest.approx(8.0)

    assert r.total_footprint_area == pytest.approx(7.2 * 5.9)
    assert r.total_eaves_length == pytest.approx(2.0 * (7.2 + 5.9))
    assert r.total_sloped_area == pytest.approx((7.2 * 5.9) / math.cos(math.radians(25.0)), rel=1e-3)

    ridge = next(rg for rg in r.ridges if rg.ridge_type == "RIDGE")
    assert ridge.start_point[0] == pytest.approx(5.0)
    assert ridge.start_point[1] == pytest.approx(2.1)
    assert ridge.end_point[1] == pytest.approx(8.0)
    assert ridge.length == pytest.approx(5.9)


@pytest.mark.parametrize("roof_type", ["HIP", "GABLE_HIP", "SHED", "FLAT"])
def test_roof_per_edge_overhang_all_rectangular_types(roof_type: str):
    """Per-edge overhang works consistently across HIP, GABLE_HIP, SHED, and FLAT roofs."""
    manifest = _base_manifest(
        elements=[
            IfcRoof(
                tag=f"ROOF-{roof_type}",
                material="ROOF_TILE",
                roof_type=roof_type,
                pitch_deg=0.0 if roof_type == "FLAT" else 20.0,
                placement=RoofPlacement(
                    storey="FL2",
                    overhang={"west": 0.4, "east": 0.8, "south": 1.0, "north": 0.0},
                    boundary=[("X2", "Y2_7"), ("X8", "Y2_7"), ("X8", "Y8"), ("X2", "Y8")],
                ),
            )
        ]
    )
    resolved = resolve_manifest(manifest)
    r = resolved.roofs[0]
    xs = [p[0] for p in r.footprint_polygon]
    ys = [p[1] for p in r.footprint_polygon]
    assert min(xs) == pytest.approx(2.0 - 0.4)
    assert max(xs) == pytest.approx(8.0 + 0.8)
    assert min(ys) == pytest.approx(2.7 - 1.0)
    assert max(ys) == pytest.approx(8.0 + 0.0)
    assert r.total_footprint_area == pytest.approx(7.2 * 6.3)


def test_roof_overhang_schema_aliases_and_validation():
    """Verify RoofOverhang aliases, default fallback, omitted=0, and validation errors."""
    oh_default = RoofOverhang.model_validate({"default": 0.6, "rear": 0.0})
    assert oh_default.as_edges() == (0.6, 0.6, 0.6, 0.0)

    oh_bounds = RoofOverhang.model_validate({"min_x": 0.2, "max_x": 0.4, "min_y": 0.8, "max_y": 0.0})
    assert oh_bounds.as_edges() == (0.2, 0.4, 0.8, 0.0)

    oh_partial = RoofOverhang.model_validate({"front": 0.7, "back": 0.0})
    assert oh_partial.as_edges() == (0.0, 0.0, 0.7, 0.0)

    with pytest.raises(ValidationError):
        RoofOverhang.model_validate({"front": 0.6, "unknown_side": 0.5})

    with pytest.raises(ValidationError):
        RoofOverhang.model_validate({"front": 0.6, "south": 0.2})


def test_issue_603_rust_core_validation_and_ir():
    """Rust debim._core accepts per-edge overhang and inline grid offsets in IfcRoof."""
    import debim._core as core

    yaml_str = """
project:
  id: P-603-RS
  name: Rust Core Roof Test
spatial_structure:
  storeys:
    - { id: FL2, name: Floor 2, elevation: 3.5, height: 3.0 }
grids:
  axes_x: { "X2": 2.0, "X8": 8.0 }
  axes_y: { "Y2_7": 2.7, "Y8": 8.0 }
materials:
  - { id: ROOF_TILE, name: "Concrete Roof Tile", category: finish }
elements:
  - class: IfcRoof
    tag: ROOF-PORCH
    material: ROOF_TILE
    roof_type: GABLE
    pitch_deg: 25.0
    placement:
      storey: FL2
      overhang: { front: 0.6, rear: 0.0, left: 0.6, right: 0.6 }
      ridge_orientation: Y
      boundary:
        - ["X2", "Y2_7"]
        - ["X8", "Y2_7"]
        - ["X8", "Y8 - 0.68"]
        - ["X2", "Y8 - 0.68"]
"""
    raw_diag = core.validate_yaml(yaml_str, False)
    report = json.loads(raw_diag) if isinstance(raw_diag, str) else raw_diag
    assert report.get("valid") is True, f"Diagnostics: {report.get('diagnostics')}"

    raw_ir = core.ir_yaml(yaml_str, False)
    ir = json.loads(raw_ir)
    roofs = ir["resolved"]["roofs"]
    assert len(roofs) == 1
    roof = roofs[0]
    assert roof["boundary"][2][1] == pytest.approx(7.32)
    assert roof["overhang_edges"] == {
        "left": pytest.approx(0.6),
        "right": pytest.approx(0.6),
        "front": pytest.approx(0.6),
        "rear": pytest.approx(0.0),
    }
