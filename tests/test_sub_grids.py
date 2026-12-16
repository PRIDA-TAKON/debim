"""Tests for sub_grids and grid-offset arithmetic in schema, resolver, and cheatsheet."""

from debim.docs.ai_cheatsheet import render_ai_cheatsheet
from debim.resolver import SpatialResolver
from debim.schema import ProjectManifest


def test_sub_grids_and_inline_offset_in_python_resolver():
    data = {
        "project": {"id": "P-SUB", "name": "SubGrid Python Test"},
        "spatial_structure": {
            "storeys": [{"id": "L1", "name": "Ground", "elevation": 0.0, "height": 3.2}]
        },
        "grids": {
            "axes_x": {"1": 0.0, "2": 3.0},
            "axes_y": {"B": 5.5, "A": 10.5},
            "sub_grids": {
                "axes_x": {"1A": "1 + 1.50", "1B": 0.75},
                "axes_y": {"B1": "B + 2.20", "A1": "A + 1.00"},
            },
        },
        "materials": [{"id": "CONC", "name": "Concrete 240ksc", "category": "concrete"}],
        "elements": [
            {
                "class": "IfcColumn",
                "tag": "C-SUB",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.2, "depth": 0.2},
                "placement": {"grid": ["1A", "B1"], "base_storey": "L1", "height": 3.2},
            },
            {
                "class": "IfcColumn",
                "tag": "C-INLINE",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.2, "depth": 0.2},
                "placement": {"grid": ["1 - 0.20", "A + 1.00"], "base_storey": "L1", "height": 3.2},
            },
        ],
    }
    manifest = ProjectManifest.model_validate(data)
    resolver = SpatialResolver(manifest)
    resolved = resolver.resolve()

    assert abs(resolver.axes_x["1A"] - 1.50) < 1e-6
    assert abs(resolver.axes_x["1B"] - 0.75) < 1e-6
    assert abs(resolver.axes_y["B1"] - 7.70) < 1e-6
    assert abs(resolver.axes_y["A1"] - 11.50) < 1e-6

    c_sub = next(c for c in resolved.columns if c.tag == "C-SUB")
    assert abs(c_sub.start_point[0] - 1.50) < 1e-6
    assert abs(c_sub.start_point[1] - 7.70) < 1e-6

    c_inl = next(c for c in resolved.columns if c.tag == "C-INLINE")
    assert abs(c_inl.start_point[0] - (-0.20)) < 1e-6
    assert abs(c_inl.start_point[1] - 11.50) < 1e-6


def test_ai_cheatsheet_documents_sub_grids_and_offsets():
    text = render_ai_cheatsheet("all")
    assert "sub_grids" in text
    assert "A + 1.00" in text
    assert "offset_x" in text
    assert "axes_r" in text
    assert "axes_theta" in text


def test_radial_sub_grids_in_schema_and_python_resolver():
    import math
    import pytest
    from pydantic import ValidationError

    data = {
        "project": {"id": "P-RAD-SUB", "name": "Radial SubGrid Test"},
        "spatial_structure": {
            "storeys": [{"id": "L1", "name": "Ground", "elevation": 0.0, "height": 3.5}]
        },
        "grids": {
            "axes_x": {"1": 0.0, "2": 10.0},
            "axes_y": {"A": 0.0, "B": 10.0},
            "radial": {
                "origin": [2.0, 3.0],
                "axes_r": {"R1": 4.0, "R2": 8.0},
                "axes_theta": {"G01": 0.0, "G04": 90.0},
                "sub_grids": {
                    "axes_r": {"R1_NESTED": "R1 + 0.50"},
                    "axes_theta": {"G04_NESTED": "G04 - 15.0"},
                },
            },
            "sub_grids": {
                "axes_r": {
                    "R1_WALL": "R1 + 0.075",
                    "R1_CHAIN": "R1_WALL + 0.025",
                    "R_CONST": 2.5,
                },
                "axes_theta": {
                    "G04_OFF": "G04 + 2.5",
                    "T_CONST": 45.0,
                },
            },
        },
        "materials": [{"id": "CONC", "name": "Concrete 240ksc", "category": "concrete"}],
        "elements": [
            {
                "class": "IfcColumn",
                "tag": "C-RAD-SUB",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
                "placement": {"grid": ["R1_WALL", "G04_OFF"], "base_storey": "L1", "height": 3.5},
            },
            {
                "class": "IfcColumn",
                "tag": "C-RAD-CHAIN",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
                "placement": {"grid": ["R1_CHAIN", "T_CONST"], "base_storey": "L1", "height": 3.5},
            },
            {
                "class": "IfcColumn",
                "tag": "C-RAD-EXPR",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
                "placement": {"grid": ["R1 + 0.075", "G04 + 2.5"], "base_storey": "L1", "height": 3.5},
            },
            {
                "class": "IfcColumn",
                "tag": "C-RAD-NESTED",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
                "placement": {"grid": ["R1_NESTED", "G04_NESTED"], "base_storey": "L1", "height": 3.5},
            },
        ],
    }

    manifest = ProjectManifest.model_validate(data)
    resolver = SpatialResolver(manifest)
    resolved = resolver.resolve()

    assert resolver.radial_origin == (2.0, 3.0)
    assert resolver.radial_main_axes_r == {"R1": 4.0, "R2": 8.0}
    assert resolver.radial_sub_axes_r["R1_WALL"] == pytest.approx(4.075)
    assert resolver.radial_sub_axes_r["R1_CHAIN"] == pytest.approx(4.100)
    assert resolver.radial_sub_axes_r["R1_NESTED"] == pytest.approx(4.50)
    assert resolver.radial_sub_axes_r["R_CONST"] == pytest.approx(2.5)
    assert resolver.radial_sub_axes_theta["G04_OFF"] == pytest.approx(92.5)
    assert resolver.radial_sub_axes_theta["G04_NESTED"] == pytest.approx(75.0)
    assert resolver.radial_sub_axes_theta["T_CONST"] == pytest.approx(45.0)

    c_sub = next(c for c in resolved.columns if c.tag == "C-RAD-SUB")
    ang_92_5 = math.radians(92.5)
    assert c_sub.start_point[0] == pytest.approx(2.0 + 4.075 * math.cos(ang_92_5))
    assert c_sub.start_point[1] == pytest.approx(3.0 + 4.075 * math.sin(ang_92_5))

    c_expr = next(c for c in resolved.columns if c.tag == "C-RAD-EXPR")
    assert c_expr.start_point == pytest.approx(c_sub.start_point)

    c_chain = next(c for c in resolved.columns if c.tag == "C-RAD-CHAIN")
    ang_45 = math.radians(45.0)
    assert c_chain.start_point[0] == pytest.approx(2.0 + 4.1 * math.cos(ang_45))
    assert c_chain.start_point[1] == pytest.approx(3.0 + 4.1 * math.sin(ang_45))

    c_nest = next(c for c in resolved.columns if c.tag == "C-RAD-NESTED")
    ang_75 = math.radians(75.0)
    assert c_nest.start_point[0] == pytest.approx(2.0 + 4.5 * math.cos(ang_75))
    assert c_nest.start_point[1] == pytest.approx(3.0 + 4.5 * math.sin(ang_75))

    # Unknown radial axis should raise ValidationError
    bad_data = {
        **data,
        "elements": [
            {
                "class": "IfcColumn",
                "tag": "C-BAD-RAD",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
                "placement": {"grid": ["R_MISSING", "G04_OFF"], "base_storey": "L1", "height": 3.5},
            }
        ],
    }
    with pytest.raises(ValidationError, match="unknown R grid 'R_MISSING'"):
        ProjectManifest.model_validate(bad_data)
