"""
Regression tests for GitHub Issue #598:
- Schema mismatch (Rust .debim vs Pydantic ProjectManifest)
- debim draw subparser flag overwrites (-m / -o before subcommand)
- CLI flag parity (validate/audit/compile/view)
- QTO & BOQ alignment (masonry wall formwork=0, concrete=0, priced in m2)
- debim audit Layer 2 (balcony ventilation) & Layer 3 (collinear beams, raised plinth)
"""

import pytest

from debim.audit import AuditMatrixEvaluator
from debim.cli import build_parser
from debim.cost import estimate_cost, generate_cost_template, load_price_catalog
from debim.qto import calculate_qto
from debim.resolver import resolve_manifest
from debim.schema import ProjectManifest


def _base_manifest_dict():
    return {
        "schema": "IFC4-Minimal",
        "project": {"id": "P598", "name": "Issue 598 Test House"},
        "spatial_structure": {
            "site": "Site",
            "building": "House",
            "storeys": [
                {"id": "L1", "name": "Ground Floor", "elevation": 0.50, "height": 3.00},
                {"id": "L2", "name": "Second Floor", "elevation": 3.50, "height": 3.00},
            ],
        },
        "grids": {
            "axes_x": {"A": 0.0, "B": 3.0, "C": 6.0, "D": 9.0, "E": 12.0},
            "axes_y": {"1": 0.0, "2": 4.0},
        },
        "materials": [
            {"id": "CONC_C25", "name": "Concrete C25", "category": "concrete"},
            {"id": "BRICK_HALF", "name": "Half-Brick Masonry", "category": "masonry"},
        ],
        "elements": [],
    }


def test_schema_rust_parity_wall_height_and_openings():
    data = _base_manifest_dict()
    data["elements"] = [
        {
            "class": "IfcWall",
            "tag": "W1",
            "material": "BRICK_HALF",
            "thickness": 0.10,
            # height omitted -> should inherit L1 storey.height (3.00)
            "placement": {"from_grid": ["A", "1"], "to_grid": ["C", "1"], "storey": "L1"},
            "children": [
                {
                    "class": "IfcDoor",
                    "tag": "D1",
                    "overall_width": 0.90,
                    "overall_height": 2.10,
                    "placement": {"storey": "L1", "offset_x": 1.50},
                },
                {
                    "class": "IfcWindow",
                    "tag": "WIN1",
                    "overall_width": 1.20,
                    "overall_height": 1.10,
                    "sill_height": 0.90,
                    "placement": {"storey": "L1", "offset_x": 3.50},
                },
            ],
        }
    ]

    manifest = ProjectManifest.model_validate(data)
    wall = manifest.elements[0]
    assert wall.height == pytest.approx(3.00)
    assert wall.children[0].dimensions.width == pytest.approx(0.90)
    assert wall.children[0].dimensions.height == pytest.approx(2.10)
    assert wall.children[0].offset_distance == pytest.approx(1.50)
    assert wall.children[1].dimensions.width == pytest.approx(1.20)
    assert wall.children[1].offset_distance == pytest.approx(3.50)

    resolved = resolve_manifest(manifest)
    assert len(resolved.walls) == 1
    assert len(resolved.doors) == 1
    assert len(resolved.windows) == 1


def test_cli_draw_subparser_preserves_parent_flags_and_cli_flag_parity():
    parser = build_parser()

    args_dxf = parser.parse_args(["draw", "-m", "custom/project.debim", "-o", "custom/out.dxf", "dxf"])
    assert args_dxf.manifest == "custom/project.debim"
    assert args_dxf.output == "custom/out.dxf"

    args_view = parser.parse_args(["draw", "-m", "custom/project.debim", "-o", "custom/view.html", "view"])
    assert args_view.manifest == "custom/project.debim"
    assert args_view.output == "custom/view.html"

    # Flag parity for validate, audit, compile, view
    args_val = parser.parse_args(["validate", "-m", "p.debim", "--format", "json", "--strict"])
    assert args_val.format == "json"
    assert args_val.strict is True

    args_aud = parser.parse_args(["audit", "-m", "p.debim", "--rules", "rules.yaml"])
    assert args_aud.rules == "rules.yaml"

    args_cmp = parser.parse_args(["compile", "-m", "p.debim", "--strict"])
    assert args_cmp.strict is True

    args_vw = parser.parse_args(["view", "-m", "p.debim", "-o", "viewer.html"])
    assert args_vw.export == "viewer.html"


def test_qto_and_boq_brick_half_masonry_area_no_formwork(tmp_path):
    data = _base_manifest_dict()
    data["elements"] = [
        {
            "class": "IfcWall",
            "tag": "W_BRICK",
            "material": "BRICK_HALF",
            "thickness": 0.10,
            "height": 3.00,
            "placement": {"from_grid": ["A", "1"], "to_grid": ["B", "1"], "storey": "L1"},
        }
    ]
    manifest = ProjectManifest.model_validate(data)
    qto = calculate_qto(manifest)

    # 3.0m x 3.0m = 9.0 m2 masonry wall, 0 concrete, 0 formwork
    assert qto.total_concrete_volume == pytest.approx(0.0)
    assert qto.total_formwork_area == pytest.approx(0.0)
    assert qto.total_wall_masonry_area == pytest.approx(9.0)

    tmpl_path = generate_cost_template(manifest, output_path=tmp_path / "prices.yaml")
    catalog = load_price_catalog(tmpl_path)
    assert catalog.items["BRICK_HALF"].unit == "m2"

    catalog.items["BRICK_HALF"].material_cost = 250.0
    catalog.items["BRICK_HALF"].labor_cost = 100.0
    est = estimate_cost(qto, catalog, manifest)
    brick_line = next(item for item in est.line_items if item.code == "BRICK_HALF")
    assert brick_line.unit == "m2"
    assert brick_line.quantity == pytest.approx(9.0)


def test_audit_layer2_balcony_and_layer3_plinth_and_collinear_beams():
    data = _base_manifest_dict()
    data["elements"] = [
        # Ground floor wall on raised plinth (0.50m) -> should NOT trigger upper storey beam error
        {
            "class": "IfcWall",
            "tag": "W_GROUND_PLINTH",
            "material": "BRICK_HALF",
            "thickness": 0.10,
            "placement": {"from_grid": ["A", "1"], "to_grid": ["B", "1"], "storey": "L1"},
        },
        # Upper floor (L2, z=3.50m) multi-bay wall B->E supported by 3 collinear beams B->C, C->D, D->E
        {
            "class": "IfcBeam",
            "tag": "B_BC",
            "material": "CONC_C25",
            "profile": {"shape": "BOX", "width": 0.20, "depth": 0.40},
            "placement": {"from_grid": ["B", "1"], "to_grid": ["C", "1"], "storey": "L2"},
        },
        {
            "class": "IfcBeam",
            "tag": "B_CD",
            "material": "CONC_C25",
            "profile": {"shape": "BOX", "width": 0.20, "depth": 0.40},
            "placement": {"from_grid": ["C", "1"], "to_grid": ["D", "1"], "storey": "L2"},
        },
        {
            "class": "IfcBeam",
            "tag": "B_DE",
            "material": "CONC_C25",
            "profile": {"shape": "BOX", "width": 0.20, "depth": 0.40},
            "placement": {"from_grid": ["D", "1"], "to_grid": ["E", "1"], "storey": "L2"},
        },
        {
            "class": "IfcWall",
            "tag": "W_UPPER_MULTIBAY",
            "material": "BRICK_HALF",
            "thickness": 0.10,
            "placement": {"from_grid": ["B", "1"], "to_grid": ["E", "1"], "storey": "L2"},
        },
        # Open exterior balcony -> should NOT trigger natural ventilation window error
        {
            "class": "IfcSpace",
            "tag": "SP_BALCONY",
            "name": "ระเบียง 1",
            "placement": {
                "boundary": [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]],
                "storey": "L2",
            },
        },
    ]

    manifest = ProjectManifest.model_validate(data)
    evaluator = AuditMatrixEvaluator(manifest)

    res2 = evaluator.evaluate_layer_2()
    vent_errors = [v for v in res2.items if v.rule_code == "LAYER2_NATURAL_VENTILATION" and v.element_tag == "SP_BALCONY"]
    assert vent_errors == []

    res3 = evaluator.evaluate_layer_3()
    wall_support_errors = [v for v in res3.items if v.rule_code == "LAYER3_BEAM_SUPPORT_WALL"]
    assert wall_support_errors == []
