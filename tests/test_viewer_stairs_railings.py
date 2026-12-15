"""Tests for monolithic concrete stair rendering, 3D railings, and custom GLB post assets in viewer.py."""

import json
import re
from typing import Any, Dict

from debim.resolver import resolve_manifest
from debim.schema import (
    Grids,
    IfcRailing,
    IfcStair,
    Material,
    ProjectInfo,
    ProjectManifest,
    RailingPlacement,
    SpatialStructure,
    StairPlacement,
    StairRailingConfig,
    Storey,
)
from debim.viewer import generate_viewer_html


def _extract_scene_data(html: str) -> Dict[str, Any]:
    m = re.search(r"const sceneData = (\{.*?\});\s*\n", html, re.DOTALL)
    assert m is not None, "Could not locate embedded sceneData JSON"
    return json.loads(m.group(1))


def _base_manifest(elements: list) -> ProjectManifest:
    return ProjectManifest(
        project=ProjectInfo(id="TEST-STAIR-3D", name="Stair & Railing 3D Test"),
        spatial_structure=SpatialStructure(
            storeys=[
                Storey(id="FL1", name="Floor 1", elevation=0.0, height=3.0),
                Storey(id="FL2", name="Floor 2", elevation=3.0, height=3.0),
            ]
        ),
        grids=Grids(axes_x={"1": 0.0, "2": 6.0}, axes_y={"A": 0.0, "B": 6.0}),
        materials=[
            Material(id="MAT_CONC", name="Concrete C28", category="Concrete"),
            Material(id="STEEL_SS400", name="Steel SS400", category="Steel"),
            Material(id="WOOD_TEAK", name="Teak Wood", category="Wood"),
        ],
        elements=elements,
    )


def test_concrete_stair_renders_monolithic_mesh_and_3d_railing():
    stair = IfcStair(
        tag="ST-CONC-1",
        material="MAT_CONC",
        stair_type="DOG_LEG",
        width=1.20,
        waist_thickness=0.15,
        placement=StairPlacement(
            from_storey="FL1",
            to_storey="FL2",
            grid=("1", "A"),
            orientation="+X",
        ),
        railing=StairRailingConfig(
            height=0.95,
            type="STEEL_HANDRAIL",
            side="INNER",
            layout="DOUBLE",
        ),
    )
    resolved = resolve_manifest(_base_manifest([stair]))
    html = generate_viewer_html(resolved)
    scene = _extract_scene_data(html)
    elems = scene["elements"]

    # Monolithic concrete flights (F1 & F2) as triangulated_mesh, no floating IfcStairStep boxes
    flights = [e for e in elems if e.get("class") == "IfcStairFlight"]
    assert len(flights) == 2
    for fl in flights:
        assert fl["geometry_type"] == "triangulated_mesh"
        assert len(fl["vertices"]) > 0
        assert len(fl["faces"]) > 0
        max_idx = max(idx for face in fl["faces"] for idx in face)
        assert max_idx == len(fl["vertices"])
        min_idx = min(idx for face in fl["faces"] for idx in face)
        assert min_idx == 1

    assert not any(e.get("class") == "IfcStairStep" for e in elems)
    assert not any(e.get("class") == "IfcStairStringer" for e in elems)

    # Stair railing renders as 3D cylinder segments & spheres, not raw lines
    railing_elems = [e for e in elems if e.get("class") == "IfcRailing"]
    assert len(railing_elems) > 0
    assert not any(e.get("geometry_type") == "line" for e in railing_elems)
    assert any(e.get("geometry_type") == "cylinder_segment" for e in railing_elems)
    assert any(e.get("geometry_type") == "sphere" for e in railing_elems)
    assert any("ChildRail" in e["tag"] for e in railing_elems)


def test_steel_stair_keeps_separate_steps_and_3d_stringers():
    stair = IfcStair(
        tag="ST-STEEL-1",
        material="STEEL_SS400",
        stair_type="STRAIGHT",
        width=1.00,
        waist_thickness=0.12,
        placement=StairPlacement(
            from_storey="FL1",
            to_storey="FL2",
            grid=("1", "A"),
            orientation="+Y",
        ),
    )
    resolved = resolve_manifest(_base_manifest([stair]))
    html = generate_viewer_html(resolved)
    scene = _extract_scene_data(html)
    elems = scene["elements"]

    steps = [e for e in elems if e.get("class") == "IfcStairStep"]
    assert len(steps) > 0
    assert not any(e.get("class") == "IfcStairFlight" for e in elems)

    stringers = [e for e in elems if e.get("class") == "IfcStairStringer"]
    assert any(s.get("geometry_type") == "triangulated_mesh" for s in stringers)


def test_guardrail_balustrade_and_custom_post_glb_asset():
    guardrail = IfcRailing(
        tag="GR-BALCONY-1",
        material="STEEL_SS400",
        predefined_type="GUARDRAIL",
        height=1.10,
        post_spacing=1.50,
        post_asset="assets/custom_post.glb",
        post_scale=(1.0, 1.0, 1.1),
        placement=RailingPlacement(
            storey="FL2",
            from_grid=("1", "A"),
            to_grid=("2", "A"),
        ),
    )
    glass_rail = IfcRailing(
        tag="GR-GLASS-1",
        material="STEEL_SS400",
        predefined_type="BALUSTRADE",
        height=1.05,
        post_spacing=1.50,
        placement=RailingPlacement(
            storey="FL2",
            from_grid=("1", "B"),
            to_grid=("2", "B"),
        ),
    )
    resolved = resolve_manifest(_base_manifest([guardrail, glass_rail]))
    html = generate_viewer_html(resolved)
    scene = _extract_scene_data(html)
    elems = scene["elements"]

    gr_elems = [e for e in elems if e["tag"].startswith("GR-BALCONY-1")]
    custom_posts = [e for e in gr_elems if e.get("source") == "assets/custom_post.glb"]
    assert len(custom_posts) >= 2
    assert custom_posts[0]["scale"] == [1.0, 1.0, 1.1]
    assert any("Baluster" in e["tag"] for e in gr_elems)
    assert not any(e.get("geometry_type") == "line" for e in gr_elems)

    glass_elems = [e for e in elems if e["tag"].startswith("GR-GLASS-1")]
    glass_panels = [e for e in glass_elems if e.get("material") == "GLASS_TEMPERED"]
    assert len(glass_panels) >= 1
    assert glass_panels[0]["geometry_type"] == "polygon"
