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
