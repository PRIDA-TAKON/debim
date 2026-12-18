"""Tests for LOST_IN_IMPORT improvements across importer.py and mesh_parity.py."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ifcopenshell = pytest.importorskip("ifcopenshell")

from debim.importer import import_ifc_to_manifest
from debim.mesh_parity import compare_3way_ifc_html


def _write_minimal_ifc4_with_boxes(path: Path, body_fn) -> None:
    """Create a minimal valid IFC4 file with a project, site, building, storey, and custom body."""
    ifc = ifcopenshell.file(schema="IFC4")
    project = ifc.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), Name="TestProject")
    length_unit = ifc.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    unit_assignment = ifc.create_entity("IfcUnitAssignment", Units=[length_unit])
    project.UnitsInContext = unit_assignment

    origin = ifc.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0))
    dir_z = ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0))
    dir_x = ifc.create_entity("IfcDirection", DirectionRatios=(1.0, 0.0, 0.0))
    world_axis = ifc.create_entity("IfcAxis2Placement3D", Location=origin, Axis=dir_z, RefDirection=dir_x)
    context = ifc.create_entity(
        "IfcGeometricRepresentationContext",
        ContextIdentifier="Model",
        ContextType="Model",
        CoordinateSpaceDimension=3,
        Precision=1e-5,
        WorldCoordinateSystem=world_axis,
    )
    project.RepresentationContexts = [context]

    site_place = ifc.create_entity("IfcLocalPlacement", RelativePlacement=world_axis)
    site = ifc.create_entity("IfcSite", GlobalId=ifcopenshell.guid.new(), Name="Site", ObjectPlacement=site_place)
    bldg_place = ifc.create_entity("IfcLocalPlacement", PlacementRelTo=site_place, RelativePlacement=world_axis)
    bldg = ifc.create_entity("IfcBuilding", GlobalId=ifcopenshell.guid.new(), Name="Building", ObjectPlacement=bldg_place)
    storey_place = ifc.create_entity("IfcLocalPlacement", PlacementRelTo=bldg_place, RelativePlacement=world_axis)
    storey = ifc.create_entity(
        "IfcBuildingStorey",
        GlobalId=ifcopenshell.guid.new(),
        Name="Level 1",
        Elevation=0.0,
        ObjectPlacement=storey_place,
    )

    ifc.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=project, RelatedObjects=[site])
    ifc.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=site, RelatedObjects=[bldg])
    ifc.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=bldg, RelatedObjects=[storey])

    def make_box_rep(w: float = 0.5, d: float = 0.5, h: float = 2.0):
        pt2d = ifc.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0))
        axis2d = ifc.create_entity("IfcAxis2Placement2D", Location=pt2d)
        profile = ifc.create_entity("IfcRectangleProfileDef", ProfileType="AREA", Position=axis2d, XDim=w, YDim=d)
        solid_pos = ifc.create_entity("IfcAxis2Placement3D", Location=origin, Axis=dir_z, RefDirection=dir_x)
        solid = ifc.create_entity(
            "IfcExtrudedAreaSolid",
            SweptArea=profile,
            Position=solid_pos,
            ExtrudedDirection=dir_z,
            Depth=h,
        )
        shape_rep = ifc.create_entity(
            "IfcShapeRepresentation",
            ContextOfItems=context,
            RepresentationIdentifier="Body",
            RepresentationType="SweptSolid",
            Items=[solid],
        )
        return ifc.create_entity("IfcProductDefinitionShape", Representations=[shape_rep])

    def make_placement(x: float, y: float, z: float = 0.0):
        pt = ifc.create_entity("IfcCartesianPoint", Coordinates=(x, y, z))
        ax = ifc.create_entity("IfcAxis2Placement3D", Location=pt, Axis=dir_z, RefDirection=dir_x)
        return ifc.create_entity("IfcLocalPlacement", PlacementRelTo=storey_place, RelativePlacement=ax)

    body_fn(ifc, storey, make_box_rep, make_placement)
    ifc.write(str(path))


def _save_manifest(manifest, path: Path) -> None:
    data = manifest.model_dump(by_alias=True, exclude_none=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


@pytest.mark.parametrize("engine", ["python", "rust"])
def test_duplicate_name_elements_matched_without_false_lost_in_import(tmp_path: Path, engine: str):
    orig_ifc = tmp_path / "dup_names.ifc"
    gid1 = ifcopenshell.guid.new()
    gid2 = ifcopenshell.guid.new()

    def build(ifc, storey, make_box_rep, make_placement):
        c1 = ifc.create_entity(
            "IfcColumn",
            GlobalId=gid1,
            Name="Standard Column",
            ObjectPlacement=make_placement(0.0, 0.0),
            Representation=make_box_rep(0.4, 0.4, 3.0),
        )
        c2 = ifc.create_entity(
            "IfcColumn",
            GlobalId=gid2,
            Name="Standard Column",
            ObjectPlacement=make_placement(4.0, 0.0),
            Representation=make_box_rep(0.4, 0.4, 3.0),
        )
        ifc.create_entity(
            "IfcRelContainedInSpatialStructure",
            GlobalId=ifcopenshell.guid.new(),
            RelatingStructure=storey,
            RelatedElements=[c1, c2],
        )

    _write_minimal_ifc4_with_boxes(orig_ifc, build)

    manifest = import_ifc_to_manifest(orig_ifc, assets_dir=str(tmp_path / "assets"), engine=engine)
    col_tags = [e.tag for e in manifest.elements if e.class_ == "IfcColumn"]
    assert len(col_tags) == 2
    assert len(set(col_tags)) == 2  # Deduplicated

    manifest_path = tmp_path / "dup_names.debim"
    _save_manifest(manifest, manifest_path)

    rep3 = compare_3way_ifc_html(orig_ifc, manifest_path)
    assert rep3.counts_by_status["LOST_IN_IMPORT"] == 0
    assert rep3.counts_by_status["EXTRA_IN_DERIVED"] == 0
    assert rep3.counts_by_status["MATCH_3WAY"] == 2


@pytest.mark.parametrize("engine", ["python", "rust"])
def test_curtain_wall_assembly_preserves_member_and_plate_geometry(tmp_path: Path, engine: str):
    orig_ifc = tmp_path / "curtain_wall.ifc"

    def build(ifc, storey, make_box_rep, make_placement):
        cw = ifc.create_entity(
            "IfcCurtainWall",
            GlobalId=ifcopenshell.guid.new(),
            Name="CW-Facade",
            ObjectPlacement=make_placement(0.0, 0.0),
            Representation=None,
        )
        m1 = ifc.create_entity(
            "IfcMember",
            GlobalId=ifcopenshell.guid.new(),
            Name="Mullion-1",
            ObjectPlacement=make_placement(1.0, 0.0),
            Representation=make_box_rep(0.1, 0.1, 3.0),
        )
        p1 = ifc.create_entity(
            "IfcPlate",
            GlobalId=ifcopenshell.guid.new(),
            Name="Glass-1",
            ObjectPlacement=make_placement(1.5, 0.0),
            Representation=make_box_rep(1.0, 0.05, 3.0),
        )
        ifc.create_entity(
            "IfcRelAggregates",
            GlobalId=ifcopenshell.guid.new(),
            RelatingObject=cw,
            RelatedObjects=[m1, p1],
        )
        ifc.create_entity(
            "IfcRelContainedInSpatialStructure",
            GlobalId=ifcopenshell.guid.new(),
            RelatingStructure=storey,
            RelatedElements=[cw],
        )

    _write_minimal_ifc4_with_boxes(orig_ifc, build)

    manifest = import_ifc_to_manifest(orig_ifc, assets_dir=str(tmp_path / "assets"), engine=engine)
    tags = {e.tag for e in manifest.elements}
    assert "Mullion-1" in tags
    assert "Glass-1" in tags
    assert "CW-Facade" not in tags  # Empty assembly container not turned into phantom box

    manifest_path = tmp_path / "curtain_wall.debim"
    _save_manifest(manifest, manifest_path)

    rep3 = compare_3way_ifc_html(orig_ifc, manifest_path)
    assert rep3.counts_by_status["LOST_IN_IMPORT"] == 0
    assert rep3.counts_by_status["EXTRA_IN_DERIVED"] == 0
    assert rep3.counts_by_status["MATCH_3WAY"] == 2


@pytest.mark.parametrize("engine", ["python", "rust"])
def test_non_element_ifc_product_with_representation_imported(tmp_path: Path, engine: str):
    """IFC4.3 IfcFacilityPart (non-IfcElement IfcProduct) with Representation is imported instead of dropped."""
    orig_ifc = tmp_path / "civil_ifc43.ifc"
    ifc = ifcopenshell.file(schema="IFC4X3")
    project = ifc.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), Name="CivilProj")
    length_unit = ifc.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
    project.UnitsInContext = ifc.create_entity("IfcUnitAssignment", Units=[length_unit])

    origin = ifc.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0))
    dir_z = ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0))
    dir_x = ifc.create_entity("IfcDirection", DirectionRatios=(1.0, 0.0, 0.0))
    world_axis = ifc.create_entity("IfcAxis2Placement3D", Location=origin, Axis=dir_z, RefDirection=dir_x)
    context = ifc.create_entity(
        "IfcGeometricRepresentationContext",
        ContextIdentifier="Model",
        ContextType="Model",
        CoordinateSpaceDimension=3,
        Precision=1e-5,
        WorldCoordinateSystem=world_axis,
    )
    project.RepresentationContexts = [context]

    site_place = ifc.create_entity("IfcLocalPlacement", RelativePlacement=world_axis)
    site = ifc.create_entity("IfcSite", GlobalId=ifcopenshell.guid.new(), Name="Site", ObjectPlacement=site_place)
    storey_place = ifc.create_entity("IfcLocalPlacement", PlacementRelTo=site_place, RelativePlacement=world_axis)
    storey = ifc.create_entity(
        "IfcBuildingStorey",
        GlobalId=ifcopenshell.guid.new(),
        Name="Ground",
        Elevation=0.0,
        ObjectPlacement=storey_place,
    )
    ifc.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=project, RelatedObjects=[site])
    ifc.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=site, RelatedObjects=[storey])

    pt2d = ifc.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0))
    axis2d = ifc.create_entity("IfcAxis2Placement2D", Location=pt2d)
    profile = ifc.create_entity("IfcRectangleProfileDef", ProfileType="AREA", Position=axis2d, XDim=2.0, YDim=5.0)
    solid_pos = ifc.create_entity("IfcAxis2Placement3D", Location=origin, Axis=dir_z, RefDirection=dir_x)
    solid = ifc.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=solid_pos,
        ExtrudedDirection=dir_z,
        Depth=0.5,
    )
    shape_rep = ifc.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=context,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    rep = ifc.create_entity("IfcProductDefinitionShape", Representations=[shape_rep])

    fp_gid = ifcopenshell.guid.new()
    fp = ifc.create_entity(
        "IfcFacilityPart",
        GlobalId=fp_gid,
        Name="RoadDeck-1",
        ObjectPlacement=storey_place,
        Representation=rep,
        UsageType="LONGITUDINAL",
    )
    ifc.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=storey, RelatedObjects=[fp])
    ifc.write(str(orig_ifc))

    manifest = import_ifc_to_manifest(orig_ifc, assets_dir=str(tmp_path / "assets"), engine=engine)
    fp_elems = [e for e in manifest.elements if e.tag == "RoadDeck-1"]
    assert len(fp_elems) == 1
    assert fp_elems[0].source == f"ifc/IfcFacilityPart/RoadDeck-1#{fp_gid}"
    assert fp_elems[0].layer == "elements/IfcFacilityPart"

    manifest_path = tmp_path / "civil_ifc43.debim"
    _save_manifest(manifest, manifest_path)

    rep3 = compare_3way_ifc_html(orig_ifc, manifest_path)
    assert rep3.counts_by_status["LOST_IN_IMPORT"] == 0
    assert rep3.counts_by_status["MATCH_3WAY"] == 1
