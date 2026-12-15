"""Regression tests for GitHub issues #599, #600, #601, and #602."""

import json

from debim.qto import calculate_qto
from debim.resolver import SpatialResolver
from debim.schema import ProjectManifest


def test_issue_599_rust_validator_accepts_mep_classes():
    """Issue #599: debim._core.validate_yaml accepts IFC4 MEP classes without E113."""
    import debim._core as core

    yaml_str = """
project:
  name: MEP Validation Parity
grids:
  axes_x: { "1": 0.0, "2": 4.0 }
  axes_y: { "A": 0.0, "B": 4.0 }
storeys:
  - { id: L1, name: Level 1, elevation: 0.0, height: 3.0 }
elements:
  - { class: IfcSanitaryTerminal, tag: WC-L1, placement: { storey: L1, pos: [1.0, 1.0, 0.0] } }
  - { class: IfcPipeSegment, tag: P-01, placement: { storey: L1, start: [0.0, 0.0, 0.5], end: [1.0, 0.0, 0.5] } }
  - { class: IfcElectricDistributionBoard, tag: DB-MAIN, placement: { storey: L1, pos: [0.5, 0.5, 1.5] } }
  - { class: IfcLightFixture, tag: LF-01, placement: { storey: L1, pos: [2.0, 2.0, 2.8] } }
  - { class: IfcOutlet, tag: OUT-01, placement: { storey: L1, pos: [0.2, 0.0, 0.3] } }
  - { class: IfcSwitchingDevice, tag: SW-01, placement: { storey: L1, pos: [0.2, 0.5, 1.2] } }
  - { class: IfcUnitaryEquipment, tag: AC-01, placement: { storey: L1, pos: [2.5, 2.5, 2.4] } }
  - { class: IfcFlowMovingDevice, tag: PUMP-01, placement: { storey: L1, pos: [3.0, 0.0, 0.0] } }
  - { class: IfcDistributionChamberElement, tag: MH-01, placement: { storey: L1, pos: [4.0, 0.0, -0.5] } }
"""
    raw = core.validate_yaml(yaml_str, False)
    report = json.loads(raw) if isinstance(raw, str) else raw
    e113 = [d for d in report.get("diagnostics", []) if d.get("code") == "E113_UNKNOWN_ELEMENT_CLASS"]
    assert e113 == []


def test_issue_600_and_601_grid_placed_flow_moving_device_and_qto():
    """Issues #600 & #601: SpatialResolver.get_grid_x/get_grid_y and QTO for IfcFlowMovingDevice."""
    manifest = ProjectManifest.model_validate({
        "project": {"id": "MEP-TEST", "name": "MEP Pump Test"},
        "grids": {"axes_x": {"1": 0.0, "2": 4.0}, "axes_y": {"A": 0.0, "C": 6.0}},
        "spatial_structure": {
            "site": {"name": "Site"},
            "building": {"name": "Building"},
            "storeys": [{"id": "L1", "name": "Level 1", "elevation": 0.0, "height": 3.0}],
        },
        "materials": [{"id": "STEEL", "name": "Steel", "category": "STEEL"}],
        "elements": [
            {
                "class": "IfcFlowMovingDevice",
                "tag": "PUMP-WATER-01",
                "predefined_type": "CIRCULATOR",
                "placement": {"grid": ["1", "C"], "storey": "L1", "offset_x": 2.0, "offset_y": 1.2},
            },
            {
                "class": "IfcEnergyConversionDevice",
                "tag": "ECD-01",
                "placement": {"grid": ["2 - 0.5", "A + 1.0"], "storey": "L1"},
            },
            {
                "class": "IfcChimney",
                "tag": "CHM-01",
                "placement": {"grid": ["1", "A"], "storey": "L1", "offset_x": 0.5},
            },
        ],
    })
    resolver = SpatialResolver(manifest)
    assert resolver.get_grid_x("1") == 0.0
    assert resolver.get_grid_x("2 - 0.5") == 3.5
    assert resolver.get_grid_y("C") == 6.0
    assert resolver.get_grid_y("A + 1.0") == 1.0

    resolved = resolver.resolve()
    pump = next(e for e in resolved.elements if e.tag == "PUMP-WATER-01")
    assert pump.position == (2.0, 7.2, 0.0)

    qto = calculate_qto(resolved)
    pump_qto = next(e for e in qto.elements if e.tag == "PUMP-WATER-01")
    assert pump_qto.element_class == "IfcFlowMovingDevice"
    assert pump_qto.mep is not None
    assert pump_qto.mep.count == 1
    assert pump_qto.mep.system_type == "PLUMBING"

    ecd_qto = next(e for e in qto.elements if e.tag == "ECD-01")
    assert ecd_qto.element_class == "IfcEnergyConversionDevice"
    assert ecd_qto.mep is not None
    assert ecd_qto.mep.count == 1


def test_issue_602_resolve_column_same_base_and_top_storey():
    """Issue #602: resolve_column uses base_s.height when base_storey == top_storey."""
    manifest = ProjectManifest.model_validate({
        "project": {"id": "COL-TEST", "name": "Column Storey Parity"},
        "grids": {"axes_x": {"1": 0.0}, "axes_y": {"A": 0.0}},
        "spatial_structure": {
            "site": {"name": "Site"},
            "building": {"name": "Building"},
            "storeys": [
                {"id": "FL1", "name": "Floor 1", "elevation": 0.0, "height": 3.5},
                {"id": "FL2", "name": "Floor 2", "elevation": 3.5, "height": 3.2},
            ],
        },
        "materials": [{"id": "CONC", "name": "Concrete", "category": "CONCRETE"}],
        "elements": [
            {
                "class": "IfcColumn",
                "tag": "COL-SAME",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
                "placement": {"grid": ["1", "A"], "base_storey": "FL1", "top_storey": "FL1"},
            },
            {
                "class": "IfcColumn",
                "tag": "COL-SPAN",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
                "placement": {"grid": ["1", "A"], "base_storey": "FL1", "top_storey": "FL2"},
            },
        ],
    })
    resolved = SpatialResolver(manifest).resolve()
    col_same = next(e for e in resolved.elements if e.tag == "COL-SAME")
    col_span = next(e for e in resolved.elements if e.tag == "COL-SPAN")
    assert col_same.height == 3.5
    assert col_same.end_point[2] == 3.5
    assert col_span.height == 3.5
    assert col_span.end_point[2] == 3.5
