"""
Unit and CLI tests for 3D Contact & Load-Path Physics Verification (debim.physics).
"""

import json
from pathlib import Path

import pytest
import yaml
from cli_runner import CliRunner

from debim.cli import app
from debim.physics import check_physics

runner = CliRunner()


def _write_manifest(tmp_path: Path, data: dict, name: str = "project.debim") -> Path:
    p = tmp_path / name
    p.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return p


def _base_manifest(elements: list, storeys: list | None = None) -> dict:
    for el in elements:
        el.setdefault("material", "CONC")
    return {
        "project": {"id": "PHYS-01", "name": "Physics Test"},
        "materials": [
            {"id": "CONC", "name": "Concrete", "category": "CONCRETE", "density": 2400.0},
        ],
        "spatial_structure": {
            "storeys": storeys
            or [
                {"id": "L1", "name": "Ground Floor", "elevation": 0.0, "height": 3.0},
                {"id": "L2", "name": "Upper Floor", "elevation": 3.0, "height": 3.0},
            ]
        },
        "grids": {
            "axes_x": {"A": 0.0, "B": 4.0, "C": 8.0},
            "axes_y": {"1": 0.0, "2": 4.0},
        },
        "elements": elements,
    }


def test_continuous_load_path_ground_to_slab(tmp_path: Path):
    """Ground -> Footing -> Column -> Beam -> Joist (IfcMember) -> Slab must pass."""
    elements = [
        {
            "class": "IfcFooting",
            "tag": "F1",
            "profile": {"width": 1.0, "depth": 1.0, "thickness": 0.5},
            "placement": {"grid": ["A", "1"], "storey": "SUBGRADE"},
        },
        {
            "class": "IfcFooting",
            "tag": "F2",
            "profile": {"width": 1.0, "depth": 1.0, "thickness": 0.5},
            "placement": {"grid": ["B", "1"], "storey": "SUBGRADE"},
        },
        {
            "class": "IfcColumn",
            "tag": "C1",
            "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
            "placement": {"grid": ["A", "1"], "base_storey": "L1", "top_storey": "L2"},
        },
        {
            "class": "IfcColumn",
            "tag": "C2",
            "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
            "placement": {"grid": ["B", "1"], "base_storey": "L1", "top_storey": "L2"},
        },
        {
            "class": "IfcBeam",
            "tag": "B1",
            "profile": {"shape": "BOX", "width": 0.25, "depth": 0.4},
            "placement": {"from_grid": ["A", "1"], "to_grid": ["B", "1"], "storey": "L2"},
        },
        {
            "class": "IfcMember",
            "tag": "J1",
            "profile": {"shape": "BOX", "width": 0.1, "depth": 0.15},
            "placement": {
                "from_grid": ["A + 2.0", "1"],
                "to_grid": ["A + 2.0", "2"],
                "storey": "L2",
                "offset_z": 0.15,
            },
        },
        {
            "class": "IfcSlab",
            "tag": "S1",
            "thickness": 0.15,
            "placement": {
                "storey": "L2",
                "offset_z": 0.30,
                "boundary": [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]],
            },
        },
    ]
    subgrade_storeys = [
        {"id": "SUBGRADE", "name": "SUBGRADE", "elevation": -0.5, "height": 0.5},
        {"id": "L1", "name": "Ground Floor", "elevation": 0.0, "height": 3.0},
        {"id": "L2", "name": "Upper Floor", "elevation": 3.0, "height": 3.0},
    ]
    manifest_path = _write_manifest(tmp_path, _base_manifest(elements, storeys=subgrade_storeys))
    report = check_physics(manifest_path)

    assert report.valid, f"Expected valid load path, got floating: {report.floating_elements}"
    assert report.error_count == 0
    assert "F1" in report.anchored_elements
    assert "S1" in report.supported_elements

    res = runner.invoke(app, ["physics", str(manifest_path)])
    assert res.exit_code == 0
    assert "PASSED" in res.output


def test_floating_beam_20mm_detected_with_gap_and_hint(tmp_path: Path):
    """A beam floating 20 mm above column top must fail with exit code 1 and gap_mm ~ 20.0."""
    elements = [
        {
            "class": "IfcColumn",
            "tag": "C1",
            "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
            "placement": {"grid": ["A", "1"], "base_storey": "L1", "top_storey": "L2"},
        },
        {
            "class": "IfcColumn",
            "tag": "C2",
            "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
            "placement": {"grid": ["B", "1"], "base_storey": "L1", "top_storey": "L2"},
        },
        {
            "class": "IfcBeam",
            "tag": "FB-X-01",
            "profile": {"shape": "BOX", "width": 0.25, "depth": 0.4},
            # Beam top = 3.0 + 0.42 = 3.42 -> beam bottom = 3.02 (20 mm above column top 3.00!)
            "placement": {
                "from_grid": ["A", "1"],
                "to_grid": ["B", "1"],
                "storey": "L2",
                "offset_z": 0.42,
            },
        },
    ]
    manifest_path = _write_manifest(tmp_path, _base_manifest(elements))
    report = check_physics(manifest_path)

    assert not report.valid
    assert report.error_count == 1
    err = report.floating_elements[0]
    assert err.code == "E501_FLOATING_ELEMENT"
    assert err.tag == "FB-X-01"
    assert err.ifc_class == "IfcBeam"
    assert err.nearest_element in ("C1", "C2")
    assert err.vertical_gap_mm == pytest.approx(20.0, abs=0.5)
    assert "offset_z" in err.hint
    assert "-20.0mm" in err.hint

    res = runner.invoke(app, ["physics", str(manifest_path), "--format", "json"])
    assert res.exit_code == 1
    payload = json.loads(res.output)
    assert payload["valid"] is False
    assert payload["error_count"] == 1
    assert payload["errors"][0]["code"] == "E501_FLOATING_ELEMENT"
    assert payload["errors"][0]["vertical_gap_mm"] == pytest.approx(20.0, abs=0.5)
    for required_key in (
        "code",
        "tag",
        "class",
        "storey",
        "z_min",
        "z_max",
        "nearest_element",
        "vertical_gap_mm",
        "hint",
    ):
        assert required_key in payload["errors"][0]


def test_curved_wall_no_false_positive_in_aabb(tmp_path: Path):
    """Curved wall supports its hosted door, but an element inside the chord AABB must NOT touch it."""
    elements = [
        {
            "class": "IfcWall",
            "tag": "W-CURVE",
            "thickness": 0.2,
            "height": 3.0,
            "placement": {
                "from_grid": ["A", "1"],
                "to_grid": ["B", "1"],
                "storey": "L1",
                "radius": 2.5,
                "arc_direction": "ccw",
            },
        },
        {
            "class": "IfcDoor",
            "tag": "D1",
            "width": 0.9,
            "height": 2.1,
            "placement": {
                "host_wall": "W-CURVE",
                "offset_distance": 1.5,
                "sill_height": 0.0,
            },
        },
        # Column at (2.0, -0.2, 3.05): inside curved wall's XY AABB, and 50mm above wall top (3.0)
        # Wait: place at (2.0, 0.0) which is on the chord, far from the arc bulge at y ~ -0.63!
        # Even at z = 1.5 (overlapping wall Z!), it is NOT touching the curved wall footprint!
        {
            "class": "IfcBeam",
            "tag": "B-NO-TOUCH",
            "profile": {"shape": "BOX", "width": 0.2, "depth": 0.3},
            "placement": {
                "from_grid": ["A + 1.5", "1"],
                "to_grid": ["A + 2.5", "1"],
                "storey": "L1",
                "offset_z": 1.5,
            },
        },
    ]
    manifest_path = _write_manifest(tmp_path, _base_manifest(elements))
    report = check_physics(manifest_path)

    assert "W-CURVE" in report.supported_elements
    assert "D1" in report.supported_elements
    assert not report.valid
    assert [e.tag for e in report.floating_elements] == ["B-NO-TOUCH"]


def test_inclined_beam_no_false_positive_from_aabb(tmp_path: Path):
    """An element near an inclined beam's 2D AABB but away from its local Z must be flagged floating."""
    elements = [
        {
            "class": "IfcColumn",
            "tag": "C1",
            "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
            "placement": {"grid": ["A", "1"], "base_storey": "L1", "top_storey": "L2"},
        },
        {
            "class": "IfcBeam",
            "tag": "B-INCLINED",
            "profile": {"shape": "BOX", "width": 0.25, "depth": 0.3},
            # Slopes from (0, 0, 0.3) up to (4, 0, 3.0)
            "placement": {
                "from_grid": ["A", "1"],
                "to_grid": ["B", "1"],
                "storey": "L1",
                "offset_z": 0.3,
                "to_storey": "L2",
                "to_offset_z": 0.0,
            },
        },
        # Floating beam at x=2.0 (where inclined beam is at z ~ 1.65), placed at z=0.5 (does NOT touch!)
        {
            "class": "IfcBeam",
            "tag": "B-FLOAT-UNDER-SLOPE",
            "profile": {"shape": "BOX", "width": 0.2, "depth": 0.2},
            "placement": {
                "from_grid": ["A + 2.0", "1"],
                "to_grid": ["A + 2.0", "2"],
                "storey": "L1",
                "offset_z": 0.5,
            },
        },
    ]
    manifest_path = _write_manifest(tmp_path, _base_manifest(elements))
    report = check_physics(manifest_path)

    assert "B-INCLINED" in report.supported_elements
    assert [e.tag for e in report.floating_elements] == ["B-FLOAT-UNDER-SLOPE"]


def test_custom_anchors_selector_existing_layer(tmp_path: Path):
    """Elements connected to an existing/* layer anchor pass only when --anchors layer:existing/* is given."""
    elements = [
        {
            "class": "IfcWall",
            "tag": "EXISTING-WALL-01",
            "layer": "existing/walls",
            "thickness": 0.2,
            "height": 3.0,
            "placement": {
                "from_grid": ["A", "1"],
                "to_grid": ["B", "1"],
                "storey": "L2",
            },
        },
        {
            "class": "IfcBeam",
            "tag": "NEW-BEAM-01",
            "profile": {"shape": "BOX", "width": 0.2, "depth": 0.3},
            "placement": {
                "from_grid": ["A", "1"],
                "to_grid": ["A", "2"],
                "storey": "L2",
                "offset_z": 3.0,
            },
        },
    ]
    manifest_path = _write_manifest(tmp_path, _base_manifest(elements))

    # Without custom anchor -> both float (z_min = 3.0 > ground_z)
    report_no_anchor = check_physics(manifest_path)
    assert not report_no_anchor.valid
    assert report_no_anchor.error_count == 2

    # With --anchors layer:existing/* -> both are supported!
    res = runner.invoke(
        app,
        ["physics", str(manifest_path), "--anchors", "layer:existing/*", "--format", "json"],
    )
    assert res.exit_code == 0
    payload = json.loads(res.output)
    assert payload["valid"] is True
    assert payload["error_count"] == 0
    assert payload["anchored_count"] == 1


def test_large_overhang_warning(tmp_path: Path):
    """A beam cantilevering > 1.5m and > 35% of span triggers W501_LARGE_OVERHANG."""
    elements = [
        {
            "class": "IfcColumn",
            "tag": "C1",
            "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
            "placement": {"grid": ["A", "1"], "base_storey": "L1", "top_storey": "L2"},
        },
        {
            "class": "IfcBeam",
            "tag": "B-CANTILEVER",
            "profile": {"shape": "BOX", "width": 0.25, "depth": 0.4},
            # Supported only at A (x=0), cantilevers 4m to B (x=4)
            "placement": {
                "from_grid": ["A", "1"],
                "to_grid": ["B", "1"],
                "storey": "L2",
            },
        },
    ]
    manifest_path = _write_manifest(tmp_path, _base_manifest(elements))
    report = check_physics(manifest_path)

    assert report.valid
    assert any(w.code == "W501_LARGE_OVERHANG" and w.tag == "B-CANTILEVER" for w in report.warnings)


def test_audit_physics_flag_cli(tmp_path: Path):
    """debim audit --physics fails with exit code 1 when floating elements exist."""
    elements = [
        {
            "class": "IfcBeam",
            "tag": "B-FLOAT",
            "profile": {"shape": "BOX", "width": 0.25, "depth": 0.4},
            "placement": {"from_grid": ["A", "1"], "to_grid": ["B", "1"], "storey": "L2"},
        },
    ]
    manifest_path = _write_manifest(tmp_path, _base_manifest(elements))
    res = runner.invoke(app, ["audit", str(manifest_path), "--physics", "--log-dir", str(tmp_path / "audit_logs")])
    assert res.exit_code == 1
    assert "E501_FLOATING_ELEMENT" in res.output
