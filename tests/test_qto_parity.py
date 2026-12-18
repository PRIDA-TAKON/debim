"""Tests for src/debim/qto_parity.py."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest
import yaml

ifcopenshell = pytest.importorskip("ifcopenshell")
ifcopenshell_api = pytest.importorskip("ifcopenshell.api")


def _create_box_extrusion(
    f: Any,
    context: Any,
    width: float,
    depth: float,
    height: float,
) -> Any:
    """Create a centered rectangular IfcExtrudedAreaSolid in meters."""
    pt = f.createIfcCartesianPoint((0.0, 0.0))
    axis2d = f.createIfcAxis2Placement2D(pt, None)
    profile = f.createIfcRectangleProfileDef("AREA", None, axis2d, float(width), float(depth))
    origin = f.createIfcCartesianPoint((0.0, 0.0, 0.0))
    z_dir = f.createIfcDirection((0.0, 0.0, 1.0))
    x_dir = f.createIfcDirection((1.0, 0.0, 0.0))
    pos = f.createIfcAxis2Placement3D(origin, z_dir, x_dir)
    extrude_dir = f.createIfcDirection((0.0, 0.0, 1.0))
    solid = f.createIfcExtrudedAreaSolid(profile, pos, extrude_dir, float(height))
    shape_rep = f.createIfcShapeRepresentation(context, "Body", "SweptSolid", [solid])
    return f.createIfcProductDefinitionShape(None, None, [shape_rep])


def _place_at(f: Any, rel_to: Any, x: float, y: float, z: float) -> Any:
    origin = f.createIfcCartesianPoint((float(x), float(y), float(z)))
    axis = f.createIfcAxis2Placement3D(origin, None, None)
    return f.createIfcLocalPlacement(rel_to, axis)


def _attach_qto(
    f: Any,
    owner_history: Any,
    elem: Any,
    qto_set_name: str,
    *,
    volumes: Optional[Dict[str, float]] = None,
    areas: Optional[Dict[str, float]] = None,
    lengths: Optional[Dict[str, float]] = None,
) -> None:
    quantities: List[Any] = []
    for k, v in (volumes or {}).items():
        quantities.append(f.createIfcQuantityVolume(k, None, None, float(v)))
    for k, v in (areas or {}).items():
        quantities.append(f.createIfcQuantityArea(k, None, None, float(v)))
    for k, v in (lengths or {}).items():
        quantities.append(f.createIfcQuantityLength(k, None, None, float(v)))

    qto_set = f.createIfcElementQuantity(
        ifcopenshell.guid.new(),
        owner_history,
        qto_set_name,
        None,
        None,
        quantities,
    )
    f.createIfcRelDefinesByProperties(
        ifcopenshell.guid.new(),
        owner_history,
        None,
        None,
        [elem],
        qto_set,
    )


def _build_synthetic_ifc_with_qto(
    ifc_path: Path,
    *,
    include_qto: bool = True,
    wall_net_vol_override: Optional[float] = None,
) -> Dict[str, str]:
    """
    Build a minimal IFC4 model containing a Wall, Column, and Slab with
    embedded IfcElementQuantity sets. Returns {tag: GlobalId}.
    """
    f = ifcopenshell.file(schema="IFC4")
    proj = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcProject", name="QTO Parity Test")
    ifcopenshell_api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "METRE"})
    ctx = ifcopenshell_api.run("context.add_context", f, context_type="Model")
    body_ctx = ifcopenshell_api.run(
        "context.add_context",
        f,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=ctx,
    )

    owner_history = f.createIfcOwnerHistory(
        f.createIfcPersonAndOrganization(f.createIfcPerson(), f.createIfcOrganization()),
        f.createIfcApplication(f.createIfcOrganization(), "1.0", "debim-test", "debim-test"),
        None,
        "ADDED",
        None,
        None,
        None,
        0,
    )

    site = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    bldg = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcBuilding", name="Bldg")
    storey = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="L1")
    storey.Elevation = 0.0
    storey2 = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="L2")
    storey2.Elevation = 3.0

    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=proj, products=[site])
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=site, products=[bldg])
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=bldg, products=[storey, storey2])

    storey_pl = _place_at(f, None, 0.0, 0.0, 0.0)
    storey.ObjectPlacement = storey_pl

    # 1. Wall: 4.0m (X) x 0.2m (Y) x 3.0m (Z) -> Vol = 2.4 m3, SideArea = 12.0 m2, Length = 4.0m
    wall_gid = ifcopenshell.guid.new()
    wall = f.createIfcWall(
        wall_gid,
        owner_history,
        "W-101",
        None,
        None,
        _place_at(f, storey_pl, 2.0, 0.0, 0.0),
        _create_box_extrusion(f, body_ctx, 4.0, 0.2, 3.0),
        "W-101",
    )

    # 2. Column: 0.4m x 0.4m x 3.0m -> Vol = 0.48 m3, CrossSectionArea = 0.16 m2, Length = 3.0m
    col_gid = ifcopenshell.guid.new()
    col = f.createIfcColumn(
        col_gid,
        owner_history,
        "C-101",
        None,
        None,
        _place_at(f, storey_pl, 0.0, 0.0, 0.0),
        _create_box_extrusion(f, body_ctx, 0.4, 0.4, 3.0),
        "C-101",
    )

    # 3. Slab: 4.0m x 3.0m x 0.2m -> Vol = 2.4 m3, NetArea = 12.0 m2
    slab_gid = ifcopenshell.guid.new()
    slab = f.createIfcSlab(
        slab_gid,
        owner_history,
        "S-101",
        None,
        None,
        _place_at(f, storey_pl, 2.0, 1.5, 0.0),
        _create_box_extrusion(f, body_ctx, 4.0, 3.0, 0.2),
        "S-101",
        "FLOOR",
    )

    ifcopenshell_api.run(
        "spatial.assign_container",
        f,
        relating_structure=storey,
        products=[wall, col, slab],
    )

    conc_mat = ifcopenshell_api.run("material.add_material", f, name="Concrete")
    for elem in (wall, col, slab):
        ifcopenshell_api.run("material.assign_material", f, products=[elem], material=conc_mat)

    if include_qto:
        _attach_qto(
            f,
            owner_history,
            wall,
            "Qto_WallBaseQuantities",
            volumes={"NetVolume": wall_net_vol_override if wall_net_vol_override is not None else 2.4},
            areas={"NetSideArea": 12.0},
            lengths={"Length": 4.0},
        )
        _attach_qto(
            f,
            owner_history,
            col,
            "Qto_ColumnBaseQuantities",
            volumes={"NetVolume": 0.48},
            areas={"CrossSectionArea": 0.16},
            lengths={"Length": 3.0},
        )
        _attach_qto(
            f,
            owner_history,
            slab,
            "Qto_SlabBaseQuantities",
            volumes={"NetVolume": 2.4},
            areas={"NetArea": 12.0},
        )

    f.write(str(ifc_path))
    return {"W-101": wall_gid, "C-101": col_gid, "S-101": slab_gid}


def _import_to_debim(ifc_path: Path, manifest_path: Path) -> None:
    from debim.importer import import_ifc_to_manifest

    manifest = import_ifc_to_manifest(ifc_path, engine="auto")
    data = manifest.model_dump(by_alias=True, exclude_none=True, mode="json")
    manifest_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def test_count_and_extract_ifc_embedded_qto(tmp_path: Path) -> None:
    from debim.qto_parity import count_ifc_qto_elements, extract_ifc_embedded_qto

    ifc_path = tmp_path / "model.ifc"
    gids = _build_synthetic_ifc_with_qto(ifc_path, include_qto=True)

    counts = count_ifc_qto_elements(ifc_path)
    assert counts["has_qto"] is True
    assert counts["qto_set_count"] == 3
    assert counts["element_count"] == 3
    assert counts["elements_with_volume"] == 3
    assert counts["elements_with_area"] == 3
    assert counts["elements_with_length"] == 2
    assert set(counts["qto_sets"].keys()) == {
        "Qto_WallBaseQuantities",
        "Qto_ColumnBaseQuantities",
        "Qto_SlabBaseQuantities",
    }

    extracted = extract_ifc_embedded_qto(ifc_path)
    assert set(extracted.keys()) == set(gids.values())

    wall_qto = extracted[gids["W-101"]]
    assert wall_qto.tag == "W-101"
    assert wall_qto.ifc_class == "IfcWall"
    assert wall_qto.qto_set_name == "Qto_WallBaseQuantities"
    assert wall_qto.volume_m3 == pytest.approx(2.4)
    assert wall_qto.area_m2 == pytest.approx(12.0)
    assert wall_qto.length_m == pytest.approx(4.0)

    col_qto = extracted[gids["C-101"]]
    assert col_qto.volume_m3 == pytest.approx(0.48)
    assert col_qto.area_m2 == pytest.approx(0.16)
    assert col_qto.length_m == pytest.approx(3.0)

    slab_qto = extracted[gids["S-101"]]
    assert slab_qto.volume_m3 == pytest.approx(2.4)
    assert slab_qto.area_m2 == pytest.approx(12.0)


def test_compare_qto_parity_end_to_end_match(tmp_path: Path) -> None:
    from debim.qto_parity import compare_qto_parity, extract_debim_qto_by_tag

    ifc_path = tmp_path / "model.ifc"
    manifest_path = tmp_path / "project.debim"
    _build_synthetic_ifc_with_qto(ifc_path, include_qto=True)
    _import_to_debim(ifc_path, manifest_path)

    debim_qto = extract_debim_qto_by_tag(manifest_path)
    assert len(debim_qto) == 3

    # Also verify Python fallback path works cleanly
    debim_qto_py = extract_debim_qto_by_tag(manifest_path, rust_bin=tmp_path / "nonexistent_debim")
    assert set(debim_qto_py.keys()) == set(debim_qto.keys())

    report = compare_qto_parity(ifc_path, manifest_path, rel_tol=0.10)
    assert report.counts_by_status["MATCH"] == 3
    assert report.counts_by_status["QTO_DIFF"] == 0
    assert report.counts_by_status["LOST_IN_QTO"] == 0
    assert report.total_ifc_volume_m3 == pytest.approx(2.4 + 0.48 + 2.4, rel=1e-3)
    assert report.total_debim_volume_m3 == pytest.approx(2.4 + 0.48 + 2.4, rel=1e-3)

    d = report.to_dict()
    assert d["summary"]["status_counts"]["MATCH"] == 3


def test_compare_qto_parity_diff_and_lost_in_qto(tmp_path: Path) -> None:
    from debim.qto_parity import compare_qto_parity

    ifc_path = tmp_path / "model_diff.ifc"
    manifest_path = tmp_path / "project.debim"
    gids = _build_synthetic_ifc_with_qto(ifc_path, include_qto=True, wall_net_vol_override=9.6)
    _import_to_debim(ifc_path, manifest_path)

    # Remove S-101 from manifest to exercise LOST_IN_QTO
    manifest_data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest_data["elements"] = [
        el for el in manifest_data["elements"] if el.get("tag") != "S-101"
    ]
    manifest_path.write_text(yaml.safe_dump(manifest_data, sort_keys=False), encoding="utf-8")

    report = compare_qto_parity(ifc_path, manifest_path, rel_tol=0.10)
    by_gid = {e.global_id: e for e in report.entries}

    assert by_gid[gids["W-101"]].status == "QTO_DIFF"
    assert by_gid[gids["C-101"]].status == "MATCH"
    assert by_gid[gids["S-101"]].status == "LOST_IN_QTO"


def test_compare_qto_parity_no_qto_and_mesh_gt(tmp_path: Path) -> None:
    from debim.qto_parity import compare_qto_parity, count_ifc_qto_elements

    ifc_path = tmp_path / "model_no_qto.ifc"
    manifest_path = tmp_path / "project.debim"
    _build_synthetic_ifc_with_qto(ifc_path, include_qto=False)
    _import_to_debim(ifc_path, manifest_path)

    counts = count_ifc_qto_elements(ifc_path)
    assert counts["has_qto"] is False
    assert counts["element_count"] == 0

    report_no_gt = compare_qto_parity(ifc_path, manifest_path, compute_mesh_gt=False)
    assert report_no_gt.counts_by_status["NO_QTO_IN_IFC"] == 3

    report_mesh_gt = compare_qto_parity(ifc_path, manifest_path, compute_mesh_gt=True, rel_tol=0.10)
    assert report_mesh_gt.counts_by_status["MATCH"] == 3
    assert all(e.volume_source == "mesh" for e in report_mesh_gt.entries)
    assert report_mesh_gt.total_ifc_volume_m3 == pytest.approx(2.4 + 0.48 + 2.4, rel=1e-3)


def test_qto_json_base_quantities_for_non_concrete_and_additional_classes(tmp_path: Path) -> None:
    import json
    import subprocess
    from debim.qto_parity import _default_rust_bin, extract_debim_qto_by_tag

    rust_bin = _default_rust_bin()
    if not rust_bin.exists():
        pytest.skip("debim Rust binary not present")

    manifest_path = tmp_path / "base_qto.debim"
    manifest_path.write_text(
        """
project:
  name: "Base Quantities Parity"
spatial_structure:
  storeys:
    - { id: L1, name: Ground, elevation: 0.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 5.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
materials:
  - { id: BRICK, name: "Clay Brick", category: masonry }
  - { id: STEEL, name: "Structural Steel", category: steel }
elements:
  - class: IfcColumn
    tag: COL_STEEL
    material: STEEL
    profile: { width: 0.30, depth: 0.30 }
    placement: { grid: ["1", "A"], storey: L1 }
  - class: IfcWall
    tag: WALL_BRICK
    material: BRICK
    thickness: 0.20
    height: 3.0
    placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: L1 }
  - class: IfcDoor
    tag: D1
    host_wall: WALL_BRICK
    width: 1.0
    height: 2.0
    placement: { offset_distance: 1.0, storey: L1 }
  - class: IfcWindow
    tag: WIN1
    host_wall: WALL_BRICK
    width: 1.5
    height: 1.0
    sill_height: 1.0
    placement: { offset_distance: 3.0, storey: L1 }
  - class: IfcSpace
    tag: SP1
    name: "Living Room"
    height: 3.0
    placement:
      boundary_points: [[0.0, 0.0], [5.0, 0.0], [5.0, 4.0], [0.0, 4.0]]
      storey: L1
  - class: IfcCustomElement
    tag: CUST1
    dimensions: { width: 2.0, depth: 1.5, height: 0.5 }
    placement: { position: [2.5, 2.0], storey: L1 }
""".strip(),
        encoding="utf-8",
    )

    proc = subprocess.run(
        [str(rust_bin), "qto", "-m", str(manifest_path), "--format", "json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    payload = json.loads(proc.stdout)
    items = {it["tag"]: it for it in payload["items"]}

    # Brick wall & Steel column: net_volume_m3 > 0, net_area_m2 > 0, length_m > 0 while concrete_m3 == 0
    assert items["COL_STEEL"]["concrete_m3"] == 0.0
    assert items["COL_STEEL"]["net_volume_m3"] == pytest.approx(0.27)
    assert items["COL_STEEL"]["net_area_m2"] == pytest.approx(0.09)
    assert items["COL_STEEL"]["length_m"] == pytest.approx(3.0)

    assert items["WALL_BRICK"]["concrete_m3"] == 0.0
    assert items["WALL_BRICK"]["net_area_m2"] == pytest.approx(11.5)
    assert items["WALL_BRICK"]["net_volume_m3"] == pytest.approx(2.3)
    assert items["WALL_BRICK"]["length_m"] == pytest.approx(5.0)

    # IfcSpace, IfcDoor, IfcWindow, IfcCustomElement
    assert items["SP1"]["net_area_m2"] == pytest.approx(20.0)
    assert items["SP1"]["net_volume_m3"] == pytest.approx(60.0)
    assert items["SP1"]["length_m"] == 0.0

    assert items["D1"]["net_area_m2"] == pytest.approx(2.0)
    assert items["D1"]["length_m"] == pytest.approx(1.0)
    assert items["D1"]["net_volume_m3"] > 0.0

    assert items["WIN1"]["net_area_m2"] == pytest.approx(1.5)
    assert items["WIN1"]["length_m"] == pytest.approx(1.5)
    assert items["WIN1"]["net_volume_m3"] > 0.0

    assert items["CUST1"]["net_area_m2"] == pytest.approx(3.0)
    assert items["CUST1"]["net_volume_m3"] == pytest.approx(1.5)
    assert items["CUST1"]["length_m"] == pytest.approx(2.0)

    # Verify extract_debim_qto_by_tag prefers net_volume_m3 / net_area_m2 / length_m
    by_tag = extract_debim_qto_by_tag(manifest_path, rust_bin=rust_bin)
    assert by_tag["WALL_BRICK"].volume_m3 == pytest.approx(2.3)
    assert by_tag["WALL_BRICK"].area_m2 == pytest.approx(11.5)
    assert by_tag["SP1"].volume_m3 == pytest.approx(60.0)
    assert by_tag["CUST1"].volume_m3 == pytest.approx(1.5)
    assert by_tag["CUST1"].length_m == pytest.approx(2.0)


def test_compare_qto_parity_duplicate_beam_tags_match_by_global_id(tmp_path: Path) -> None:
    """Duplicate element tags (e.g. 3 IfcBeams all named 'girder') match 1-to-1 by GlobalId."""
    from debim.qto_parity import compare_qto_parity

    f = ifcopenshell.file(schema="IFC4")
    proj = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcProject", name="DupBeam")
    ifcopenshell_api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "METRE"})
    ctx = ifcopenshell_api.run("context.add_context", f, context_type="Model")
    body_ctx = ifcopenshell_api.run(
        "context.add_context", f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx
    )
    owner_history = f.createIfcOwnerHistory(
        f.createIfcPersonAndOrganization(f.createIfcPerson(), f.createIfcOrganization()),
        f.createIfcApplication(f.createIfcOrganization(), "1.0", "debim-test", "debim-test"),
        None, "ADDED", None, None, None, 0,
    )
    site = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    bldg = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcBuilding", name="Bldg")
    storey = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="L1")
    storey.Elevation = 0.0
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=proj, products=[site])
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=site, products=[bldg])
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=bldg, products=[storey])
    storey_pl = _place_at(f, None, 0.0, 0.0, 0.0)
    storey.ObjectPlacement = storey_pl

    lengths = [2.0, 4.0, 6.0]
    gids = [ifcopenshell.guid.new() for _ in lengths]
    beams = []
    for idx, (gid, ln) in enumerate(zip(gids, lengths)):
        beam = f.createIfcBeam(
            gid, owner_history, "girder", None, None,
            _place_at(f, storey_pl, 0.0, float(idx * 2), 3.0),
            _create_box_extrusion(f, body_ctx, ln, 0.2, 0.4),
            "girder",
        )
        _attach_qto(
            f, owner_history, beam, "Qto_BeamBaseQuantities",
            volumes={"NetVolume": 0.2 * 0.4 * ln},
            lengths={"Length": ln},
        )
        beams.append(beam)
    ifcopenshell_api.run("spatial.assign_container", f, relating_structure=storey, products=beams)

    ifc_path = tmp_path / "dup_beams.ifc"
    f.write(str(ifc_path))

    manifest = {
        "schema_version": "2.0.0",
        "project": {"id": "DUP", "name": "DupBeam"},
        "spatial_structure": {"storeys": [{"id": "L1", "name": "L1", "elevation": 0.0, "height": 3.0}]},
        "materials": [{"id": "CONC", "name": "Concrete", "category": "concrete", "grade": "C28/35"}],
        "grids": {
            "axes_x": {"X0": 0.0, "X1": 2.0, "X2": 4.0, "X3": 6.0},
            "axes_y": {"Y0": 0.0, "Y1": 2.0, "Y2": 4.0},
        },
        "elements": [
            {
                "class": "IfcBeam",
                "tag": "girder",
                "global_id": gids[idx],
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.2, "depth": 0.4},
                "placement": {
                    "from_pos": [0.0, float(idx * 2), 3.0],
                    "to_pos": [ln, float(idx * 2), 3.0],
                    "storey": "L1",
                },
            }
            for idx, ln in enumerate(lengths)
        ],
    }
    manifest_path = tmp_path / "dup_beams.debim"
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")

    report = compare_qto_parity(ifc_path, manifest_path, rel_tol=0.05)
    assert report.counts_by_status == {"MATCH": 3, "QTO_DIFF": 0, "NO_QTO_IN_IFC": 0, "LOST_IN_QTO": 0}
    assert sorted(e.global_id for e in report.entries) == sorted(gids)


def test_polygon_space_and_slab_qto_parity_via_rust_importer(tmp_path: Path) -> None:
    """L-shaped IfcArbitraryClosedProfileDef IfcSpace and IfcSlab preserve polygon area in debim import."""
    import subprocess
    from debim.qto_parity import _default_rust_bin, compare_qto_parity

    rust_bin = _default_rust_bin()
    if not rust_bin.exists():
        pytest.skip("debim Rust CLI binary not built")

    f = ifcopenshell.file(schema="IFC4")
    proj = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcProject", name="PolyParity")
    ifcopenshell_api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "METRE"})
    ctx = ifcopenshell_api.run("context.add_context", f, context_type="Model")
    body_ctx = ifcopenshell_api.run(
        "context.add_context", f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx
    )
    owner_history = f.createIfcOwnerHistory(
        f.createIfcPersonAndOrganization(f.createIfcPerson(), f.createIfcOrganization()),
        f.createIfcApplication(f.createIfcOrganization(), "1.0", "debim-test", "debim-test"),
        None, "ADDED", None, None, None, 0,
    )
    site = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    bldg = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcBuilding", name="Bldg")
    storey = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="L1")
    storey.Elevation = 0.0
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=proj, products=[site])
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=site, products=[bldg])
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=bldg, products=[storey])
    storey_pl = _place_at(f, None, 0.0, 0.0, 0.0)
    storey.ObjectPlacement = storey_pl

    # L-shape: 6x5 bbox (30 m2) minus 3x2 cutout (6 m2) = 24.0 m2
    l_pts = [(0.0, 0.0), (6.0, 0.0), (6.0, 3.0), (3.0, 3.0), (3.0, 5.0), (0.0, 5.0), (0.0, 0.0)]

    def _l_extrusion(height: float) -> Any:
        cpts = [f.createIfcCartesianPoint(p) for p in l_pts]
        poly = f.createIfcPolyline(cpts)
        prof = f.createIfcArbitraryClosedProfileDef("AREA", None, poly)
        pos = f.createIfcAxis2Placement3D(
            f.createIfcCartesianPoint((0.0, 0.0, 0.0)),
            f.createIfcDirection((0.0, 0.0, 1.0)),
            f.createIfcDirection((1.0, 0.0, 0.0)),
        )
        solid = f.createIfcExtrudedAreaSolid(prof, pos, f.createIfcDirection((0.0, 0.0, 1.0)), float(height))
        rep = f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
        return f.createIfcProductDefinitionShape(None, None, [rep])

    slab = f.createIfcSlab(
        ifcopenshell.guid.new(), owner_history, "L-SLAB", None, None,
        _place_at(f, storey_pl, 0.0, 0.0, -0.2), _l_extrusion(0.2), "L-SLAB", "FLOOR",
    )
    _attach_qto(
        f, owner_history, slab, "Qto_SlabBaseQuantities",
        volumes={"NetVolume": 24.0 * 0.2}, areas={"NetArea": 24.0},
    )
    space = f.createIfcSpace(
        ifcopenshell.guid.new(), owner_history, "L-SPACE", None, None,
        _place_at(f, storey_pl, 0.0, 0.0, 0.0), _l_extrusion(3.0), "L-SPACE",
    )
    _attach_qto(f, owner_history, space, "Qto_SpaceBaseQuantities", areas={"NetFloorArea": 24.0})
    ifcopenshell_api.run("spatial.assign_container", f, relating_structure=storey, products=[slab])
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=storey, products=[space])

    ifc_path = tmp_path / "l_poly.ifc"
    manifest_path = tmp_path / "l_poly.debim"
    f.write(str(ifc_path))

    subprocess.run([str(rust_bin), "import", "-i", str(ifc_path), "-o", str(manifest_path)], check=True)
    report = compare_qto_parity(ifc_path, manifest_path, rel_tol=0.02, rust_bin=rust_bin)
    assert report.counts_by_status["MATCH"] == 2
    assert report.counts_by_status["QTO_DIFF"] == 0


def test_global_id_preserved_in_project_manifest() -> None:
    """ProjectManifest.model_validate/model_dump preserves global_id on all typed elements."""
    from debim.schema import ProjectManifest

    data = {
        "schema": "2.0.0",
        "project": {"id": "GID", "name": "GlobalId Preservation"},
        "spatial_structure": {"storeys": [{"id": "L1", "name": "L1", "elevation": 0.0, "height": 3.0}]},
        "grids": {"axes_x": {"1": 0.0, "2": 5.0}, "axes_y": {"A": 0.0, "B": 4.0}},
        "materials": [{"id": "CONC", "name": "Concrete", "category": "concrete"}],
        "elements": [
            {
                "class": "IfcColumn",
                "tag": "C1",
                "global_id": "0000000000000000000001",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
                "placement": {"grid": ["1", "A"], "storey": "L1"},
            },
            {
                "class": "IfcWall",
                "tag": "W1",
                "global_id": "0000000000000000000002",
                "material": "CONC",
                "thickness": 0.2,
                "height": 3.0,
                "placement": {"from_grid": ["1", "A"], "to_grid": ["2", "A"], "storey": "L1"},
            },
            {
                "class": "IfcRailing",
                "tag": "RL1",
                "global_id": "0000000000000000000003",
                "height": 1.0,
                "placement": {"from_grid": ["1", "A"], "to_grid": ["2", "A"], "storey": "L1"},
            },
            {
                "class": "IfcSpace",
                "tag": "SP1",
                "global_id": "0000000000000000000004",
                "name": "Room",
                "height": 3.0,
                "placement": {"boundary_points": [[0.0, 0.0], [5.0, 0.0], [5.0, 4.0], [0.0, 4.0]], "storey": "L1"},
            },
            {
                "class": "IfcRoof",
                "tag": "RF1",
                "global_id": "0000000000000000000005",
                "material": "CONC",
                "pitch_deg": 0.0,
                "placement": {"boundary": [["1", "A"], ["2", "A"], ["2", "B"], ["1", "B"]], "storey": "L1"},
            },
        ],
    }
    manifest = ProjectManifest.model_validate(data)
    dumped = manifest.model_dump(exclude_none=True, by_alias=True)
    gids = {el["tag"]: el.get("global_id") for el in dumped["elements"]}
    assert gids == {
        "C1": "0000000000000000000001",
        "W1": "0000000000000000000002",
        "RL1": "0000000000000000000003",
        "SP1": "0000000000000000000004",
        "RF1": "0000000000000000000005",
    }


def test_skipped_non_element_qto_for_openings_and_storey(tmp_path: Path) -> None:
    """IfcOpeningElement and IfcBuildingStorey QTOs are excluded from LOST_IN_QTO and tracked in skipped_non_element_qto."""
    from debim.qto_parity import compare_qto_parity, count_ifc_qto_elements, extract_ifc_embedded_qto

    f = ifcopenshell.file(schema="IFC4")
    proj = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcProject", name="SkipNonElem")
    ifcopenshell_api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "METRE"})
    ctx = ifcopenshell_api.run("context.add_context", f, context_type="Model")
    body_ctx = ifcopenshell_api.run(
        "context.add_context", f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx
    )
    owner_history = f.createIfcOwnerHistory(
        f.createIfcPersonAndOrganization(f.createIfcPerson(), f.createIfcOrganization()),
        f.createIfcApplication(f.createIfcOrganization(), "1.0", "debim-test", "debim-test"),
        None, "ADDED", None, None, None, 0,
    )
    site = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    bldg = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcBuilding", name="Bldg")
    storey = ifcopenshell_api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="L1")
    storey.Elevation = 0.0
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=proj, products=[site])
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=site, products=[bldg])
    ifcopenshell_api.run("aggregate.assign_object", f, relating_object=bldg, products=[storey])
    storey_pl = _place_at(f, None, 0.0, 0.0, 0.0)
    storey.ObjectPlacement = storey_pl

    wall_gid = ifcopenshell.guid.new()
    wall = f.createIfcWall(
        wall_gid, owner_history, "W1", None, None,
        _place_at(f, storey_pl, 0.0, 0.0, 0.0),
        _create_box_extrusion(f, body_ctx, 5.0, 0.2, 3.0),
        "W1",
    )
    _attach_qto(
        f, owner_history, wall, "Qto_WallBaseQuantities",
        volumes={"NetVolume": 5.0 * 0.2 * 3.0}, areas={"NetSideArea": 5.0 * 3.0}, lengths={"Length": 5.0},
    )
    ifcopenshell_api.run("spatial.assign_container", f, relating_structure=storey, products=[wall])

    # Attach non-element QTOs to IfcOpeningElement and IfcBuildingStorey
    opening = f.createIfcOpeningElement(
        ifcopenshell.guid.new(), owner_history, "OP1", None, None,
        _place_at(f, storey_pl, 1.0, 0.0, 0.0),
        _create_box_extrusion(f, body_ctx, 1.0, 0.2, 2.0),
        "OP1", "OPENING",
    )
    f.createIfcRelVoidsElement(ifcopenshell.guid.new(), owner_history, None, None, wall, opening)
    _attach_qto(f, owner_history, opening, "Qto_OpeningElementBaseQuantities", areas={"Area": 2.0})
    _attach_qto(f, owner_history, storey, "Qto_BuildingStoreyBaseQuantities", areas={"NetFloorArea": 20.0})

    ifc_path = tmp_path / "skip_non_elem.ifc"
    f.write(str(ifc_path))

    # Default exclude_non_element_qto=True excludes opening and storey
    counts = count_ifc_qto_elements(ifc_path)
    assert counts["element_count"] == 1
    assert len(extract_ifc_embedded_qto(ifc_path)) == 1
    assert len(extract_ifc_embedded_qto(ifc_path, exclude_non_element_qto=False)) == 3

    manifest = {
        "schema_version": "2.0.0",
        "project": {"id": "SKIP", "name": "SkipNonElem"},
        "spatial_structure": {"storeys": [{"id": "L1", "name": "L1", "elevation": 0.0, "height": 3.0}]},
        "materials": [{"id": "CONC", "name": "Concrete", "category": "concrete"}],
        "grids": {"axes_x": {"1": 0.0, "2": 5.0}, "axes_y": {"A": 0.0, "B": 4.0}},
        "elements": [
            {
                "class": "IfcWall",
                "tag": "W1",
                "global_id": wall_gid,
                "material": "CONC",
                "thickness": 0.2,
                "height": 3.0,
                "placement": {"from_grid": ["1", "A"], "to_grid": ["2", "A"], "storey": "L1"},
            }
        ],
    }
    manifest_path = tmp_path / "skip_non_elem.debim"
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")

    report = compare_qto_parity(ifc_path, manifest_path, rel_tol=0.05)
    assert report.counts_by_status == {"MATCH": 1, "QTO_DIFF": 0, "NO_QTO_IN_IFC": 0, "LOST_IN_QTO": 0}
    assert report.skipped_non_element_qto == {"IfcOpeningElement": 1, "IfcBuildingStorey": 1}
    assert report.to_dict()["summary"]["skipped_non_element_qto"] == {
        "IfcOpeningElement": 1,
        "IfcBuildingStorey": 1,
    }


def test_railing_and_roof_skylight_qto_cli(tmp_path: Path) -> None:
    """IfcRailing and IfcRoof.children skylights appear in debim qto output."""
    import json
    import subprocess
    from debim.qto_parity import _default_rust_bin

    rust_bin = _default_rust_bin()
    if not rust_bin.exists():
        pytest.skip("debim Rust CLI binary not built")

    manifest_path = tmp_path / "railing_skylight.debim"
    manifest_path.write_text(
        """
schema: "2.0.0"
project: { id: "RS", name: "Railing & Skylight" }
spatial_structure:
  storeys:
    - { id: "L1", name: "Ground", elevation: 0.0, height: 3.0 }
grids:
  axes_x: { "1": 0.0, "2": 5.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
materials:
  - { id: "STEEL", name: "Steel", category: steel }
elements:
  - class: IfcRailing
    tag: RL_1
    material: STEEL
    height: 1.0
    placement: { from_grid: ["1", "A"], to_grid: ["2", "A"], storey: L1 }
  - class: IfcRoof
    tag: ROOF_1
    material: STEEL
    pitch_deg: 0.0
    placement:
      boundary: [["1", "A"], ["2", "A"], ["2", "B"], ["1", "B"]]
      storey: L1
    children:
      - class: IfcWindow
        tag: SKYLIGHT_1
        width: 1.2
        height: 1.0
""".strip(),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [str(rust_bin), "qto", "-m", str(manifest_path), "--format", "json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    items = {it["tag"]: it for it in json.loads(proc.stdout)["items"]}
    assert items["RL_1"]["class"] == "IfcRailing"
    assert items["RL_1"]["length_m"] == pytest.approx(5.0)
    assert items["RL_1"]["net_area_m2"] == pytest.approx(5.0)
    assert items["SKYLIGHT_1"]["class"] == "IfcWindow"
    assert items["SKYLIGHT_1"]["net_area_m2"] == pytest.approx(1.2)


def test_qto_parity_strict_area_vol_gating_and_netside_and_curtainwall_skip(tmp_path: Path) -> None:
    """Verify NetSideAreaLeft/Right synthesis, Door Width preference, decomposed CurtainWall skip, and strict _AREA_CLASSES/_VOLUMETRIC_CLASSES gating."""
    import ifcopenshell
    from debim.qto_parity import compare_qto_parity, extract_ifc_embedded_qto

    ifc_path = tmp_path / "parity_gating.ifc"
    f = ifcopenshell.file(schema="IFC4")
    proj = f.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), Name="Gating")
    unit = f.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    aunit = f.create_entity("IfcSIUnit", UnitType="AREAUNIT", Name="SQUARE_METRE")
    vunit = f.create_entity("IfcSIUnit", UnitType="VOLUMEUNIT", Name="CUBIC_METRE")
    f.create_entity("IfcUnitAssignment", Units=[unit, aunit, vunit])
    storey = f.create_entity("IfcBuildingStorey", GlobalId=ifcopenshell.guid.new(), Name="L1")
    f.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=proj, RelatedObjects=[storey])

    wall_gid = ifcopenshell.guid.new()
    beam_gid = ifcopenshell.guid.new()
    door_gid = ifcopenshell.guid.new()
    cw_gid = ifcopenshell.guid.new()
    mem_gid = ifcopenshell.guid.new()

    wall = f.create_entity("IfcWall", GlobalId=wall_gid, Name="W1")
    beam = f.create_entity("IfcBeam", GlobalId=beam_gid, Name="B1")
    door = f.create_entity("IfcDoor", GlobalId=door_gid, Name="D1")
    cw = f.create_entity("IfcCurtainWall", GlobalId=cw_gid, Name="CW1")
    mem = f.create_entity("IfcMember", GlobalId=mem_gid, Name="M1")
    f.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=cw, RelatedObjects=[mem])
    f.create_entity(
        "IfcRelContainedInSpatialStructure",
        GlobalId=ifcopenshell.guid.new(),
        RelatingStructure=storey,
        RelatedElements=[wall, beam, door, cw],
    )

    def add_qto(elem, name, quants):
        qset = f.create_entity("IfcElementQuantity", GlobalId=ifcopenshell.guid.new(), Name=name, Quantities=quants)
        f.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatingPropertyDefinition=qset, RelatedObjects=[elem])

    add_qto(wall, "Qto_WallBaseQuantities", [
        f.create_entity("IfcQuantityVolume", Name="NetVolume", VolumeValue=2.022),
        f.create_entity("IfcQuantityArea", Name="NetSideAreaLeft", AreaValue=9.5),
        f.create_entity("IfcQuantityArea", Name="NetSideAreaRight", AreaValue=10.11),
        f.create_entity("IfcQuantityLength", Name="Length", LengthValue=4.0),
    ])
    add_qto(beam, "Qto_BeamBaseQuantities", [
        f.create_entity("IfcQuantityVolume", Name="NetVolume", VolumeValue=0.4),
        f.create_entity("IfcQuantityArea", Name="CrossSectionArea", AreaValue=99.0),
        f.create_entity("IfcQuantityLength", Name="Length", LengthValue=5.0),
    ])
    add_qto(door, "Qto_DoorBaseQuantities", [
        f.create_entity("IfcQuantityVolume", Name="NetVolume", VolumeValue=99.0),
        f.create_entity("IfcQuantityArea", Name="Area", AreaValue=1.89),
        f.create_entity("IfcQuantityLength", Name="Height", LengthValue=2.1),
        f.create_entity("IfcQuantityLength", Name="Width", LengthValue=0.9),
    ])
    add_qto(cw, "Qto_CurtainWallBaseQuantities", [
        f.create_entity("IfcQuantityArea", Name="GrossSideArea", AreaValue=25.0),
    ])
    add_qto(mem, "Qto_MemberBaseQuantities", [
        f.create_entity("IfcQuantityVolume", Name="NetVolume", VolumeValue=0.05),
        f.create_entity("IfcQuantityLength", Name="Length", LengthValue=3.5),
    ])
    f.write(str(ifc_path))

    extracted = extract_ifc_embedded_qto(ifc_path)
    assert cw_gid not in extracted
    assert extracted[wall_gid].area_m2 == pytest.approx(10.11)
    assert extracted[door_gid].length_m == pytest.approx(0.9)

    manifest_path = tmp_path / "gating.debim"
    manifest = {
        "schema": "2.0.0",
        "project": {"id": "GT", "name": "Gating"},
        "spatial_structure": {"storeys": [{"id": "L1", "name": "L1", "elevation": 0.0, "height": 3.0}]},
        "grids": {"axes_x": {"1": 0.0, "2": 5.0}, "axes_y": {"A": 0.0, "B": 4.0}},
        "materials": [{"id": "CONC", "name": "Concrete", "category": "concrete"}],
        "elements": [
            {"class": "IfcWall", "tag": "W1", "global_id": wall_gid, "material": "CONC", "thickness": 0.2, "height": 3.0, "placement": {"from_grid": ["1", "A"], "to_grid": ["1", "B"], "storey": "L1"}},
            {"class": "IfcBeam", "tag": "B1", "global_id": beam_gid, "material": "CONC", "width": 0.2, "depth": 0.4, "placement": {"from_grid": ["1", "A"], "to_grid": ["2", "A"], "storey": "L1"}},
            {"class": "IfcDoor", "tag": "D1", "global_id": door_gid, "host_wall": "W1", "width": 0.9, "height": 2.1, "placement": {"offset_distance": 1.0}},
            {"class": "IfcCustomElement", "tag": "M1", "global_id": mem_gid, "source": "IfcMember", "dimensions": {"width": 0.1, "depth": 0.143, "height": 3.5}, "placement": {"position": [0.0, 0.0, 0.0], "storey": "L1"}},
        ],
    }
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")

    report = compare_qto_parity(ifc_path, manifest_path, rel_tol=0.05)
    assert report.skipped_non_element_qto == {"IfcCurtainWall": 1}
    by_gid = {e.global_id: e for e in report.entries}
    assert by_gid[wall_gid].status == "MATCH"
    assert by_gid[beam_gid].status == "MATCH"
    assert by_gid[beam_gid].area_rel_diff is None
    assert by_gid[door_gid].status == "MATCH"
    assert by_gid[door_gid].volume_rel_diff is None
    assert by_gid[mem_gid].status == "MATCH"
