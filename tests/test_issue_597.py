"""Tests for Issue #597: AI cheat sheet updates, validate exit codes & cantilever,
consistent CLI manifest arguments, and --format json across main commands.
"""

import json
from pathlib import Path

import pytest

from cli_runner import CliRunner
from debim.cli import app, build_parser
from debim.compliance import check_topological_continuity
from debim.docs.ai_cheatsheet import render_ai_cheatsheet
from debim.schema import ProjectManifest


def _write_sample_manifest(tmp_path: Path, name: str = "sample.debim", include_dangling: bool = False) -> Path:
    extra = ""
    if include_dangling:
        extra = """
  - class: IfcBeam
    tag: B-DANGLE
    material: CONC
    profile: { shape: BOX, width: 0.2, depth: 0.4 }
    placement: { from_grid: ["2", "A"], to_grid: ["3", "A"], storey: L1 }
"""
    content = f"""project:
  id: P-597
  name: Issue 597 Test Project
grids:
  axes_x:
    "1": 0.0
    "2": 4.0
    "3": 8.0
  axes_y:
    A: 0.0
    B: 4.0
spatial_structure:
  storeys:
    - id: L0
      name: Ground
      elevation: 0.0
      height: 3.5
    - id: L1
      name: Roof
      elevation: 3.5
      height: 3.0
materials:
  - id: CONC
    name: Concrete 240ksc
    category: concrete
    unit_cost_ref: MAT-CONC
elements:
  - class: IfcFooting
    tag: F1
    material: CONC
    profile: {{ shape: BOX, width: 1.2, depth: 1.2, thickness: 0.4 }}
    placement: {{ grid: ["1", "A"], storey: L0 }}
  - class: IfcFooting
    tag: F2
    material: CONC
    profile: {{ shape: BOX, width: 1.2, depth: 1.2, thickness: 0.4 }}
    placement: {{ grid: ["2", "A"], storey: L0 }}
  - class: IfcColumn
    tag: C1
    material: CONC
    profile: {{ shape: BOX, width: 0.3, depth: 0.3 }}
    placement: {{ grid: ["1", "A"], base_storey: L0, top_storey: L1 }}
  - class: IfcColumn
    tag: C2
    material: CONC
    profile: {{ shape: BOX, width: 0.3, depth: 0.3 }}
    placement: {{ grid: ["2", "A"], base_storey: L0, top_storey: L1 }}
  - class: IfcBeam
    tag: B1
    material: CONC
    profile: {{ shape: BOX, width: 0.2, depth: 0.4 }}
    placement: {{ from_grid: ["1", "A"], to_grid: ["2", "A"], storey: L1 }}
{extra}"""
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 1. debim schema --compact & debim docs --ai
# ---------------------------------------------------------------------------

def test_cheatsheet_exact_profile_shapes_and_new_features():
    md = render_ai_cheatsheet()
    for shape in ("BOX", "CIRCULAR", "ELLIPSE", "ISHAPE", "LSHAPE", "USHAPE", "TSHAPE", "RHS", "CHS", "ARBITRARY"):
        assert shape in md, f"Missing profile.shape '{shape}'"

    for legacy in ("I_SHAPE", "C_SHAPE", "L_SHAPE", "T_SHAPE", "RECTANGULAR_HOLLOW", "CIRCULAR_HOLLOW", "CIRCUALAR_HOLLOW", "STEEL_SECTION"):
        # Note: L_SHAPE is valid for IfcStair.stair_type, so only check the non-stair legacy profile names
        if legacy != "L_SHAPE":
            assert legacy not in md, f"Legacy profile.shape '{legacy}' should be removed"

    for token in (
        "A + 1.00",
        "sub_grids",
        "R1 + 1.0",
        "radial_grids",
        "variables",
        "includes",
        "modules",
        "instances",
        "macro_elements",
        "proxies",
        "systems",
        "mep_systems",
        "connections",
        "compliances",
        "site",
        "crs",
        "inner_radius",
        "total_angle",
        "central_column",
        "central_column_radius",
        "IfcBuildingElementProxy",
        "IfcMember",
        "IfcSpace",
        "IfcRailing",
        "IfcRamp",
        "debim docs exemplar -c",
    ):
        assert token in md, f"Missing expected token '{token}'"


@pytest.mark.parametrize("domain,expected,not_expected", [
    ("arch", "tag: CW1", "tag: RW1"),
    ("struct", "tag: C1", "tag: D-SUP-1"),
    ("mep", "tag: P1", "tag: CW1"),
    ("infra", "tag: RW1", "tag: CW1"),
])
def test_schema_compact_domain_filter_cli(capsys, domain, expected, not_expected):
    parser = build_parser()
    args = parser.parse_args(["schema", "--compact", "--domain", domain])
    args.func(args)
    out = capsys.readouterr().out
    assert expected in out
    assert not_expected not in out

    args_docs = parser.parse_args(["docs", "--ai", "--domain", domain])
    args_docs.func(args_docs)
    out_docs = capsys.readouterr().out
    assert expected in out_docs


# ---------------------------------------------------------------------------
# 2. debim validate exit codes & DANGLING_CANTILEVER
# ---------------------------------------------------------------------------

def test_validate_warning_exit_code_and_strict(tmp_path: Path):
    dangling_manifest = _write_sample_manifest(tmp_path, "dangling.debim", include_dangling=True)
    runner = CliRunner()

    # Default: warnings return exit code 0
    res = runner.invoke(app, ["validate", str(dangling_manifest)])
    assert res.exit_code == 0, res.output
    assert "DANGLING_CANTILEVER" in res.output

    # --strict: warnings return exit code 1
    res_strict = runner.invoke(app, ["validate", str(dangling_manifest), "--strict"])
    assert res_strict.exit_code == 1, res_strict.output

    # Error (missing file): returns exit code 1
    res_err = runner.invoke(app, ["validate", str(tmp_path / "missing.debim")])
    assert res_err.exit_code == 1


def test_beam_and_member_cantilever_and_structural_flags():
    base = {
        "schema": "IFC4-Minimal",
        "project": {"id": "P-CANT", "name": "Cantilever Props"},
        "spatial_structure": {
            "storeys": [
                {"id": "L0", "name": "Ground", "elevation": 0.0, "height": 3.5},
                {"id": "L1", "name": "Roof", "elevation": 3.5, "height": 3.0},
            ]
        },
        "grids": {"axes_x": {"1": 0.0, "2": 4.0, "3": 6.0}, "axes_y": {"A": 0.0, "B": 4.0}},
        "materials": [{"id": "CONC", "name": "Concrete", "category": "concrete"}],
        "elements": [
            {
                "class": "IfcColumn",
                "tag": "C1",
                "material": "CONC",
                "profile": {"shape": "BOX", "width": 0.3, "depth": 0.3},
                "placement": {"grid": ["2", "A"], "base_storey": "L0", "top_storey": "L1"},
            },
            {
                "class": "IfcBeam",
                "tag": "B-CANT",
                "material": "CONC",
                "cantilever": True,
                "profile": {"shape": "BOX", "width": 0.2, "depth": 0.4},
                "placement": {"from_grid": ["2", "A"], "to_grid": ["3", "A"], "storey": "L1"},
            },
            {
                "class": "IfcBeam",
                "tag": "B-NONSTRUCT",
                "material": "CONC",
                "structural": False,
                "profile": {"shape": "BOX", "width": 0.15, "depth": 0.25},
                "placement": {"from_grid": ["2", "B"], "to_grid": ["3", "B"], "storey": "L1"},
            },
            {
                "class": "IfcMember",
                "tag": "M-NONSTRUCT",
                "material": "CONC",
                "cantilever": True,
                "structural": False,
                "profile": {"shape": "RHS", "width": 0.1, "depth": 0.15, "wall_thickness": 0.005},
                "placement": {"from_grid": ["2", "A"], "to_grid": ["3", "B"], "storey": "L1"},
            },
        ],
    }
    manifest = ProjectManifest.model_validate(base)
    warnings = check_topological_continuity(manifest)
    dangling = [w for w in warnings if w["type"] == "DANGLING_CANTILEVER"]
    assert len(dangling) == 0


# ---------------------------------------------------------------------------
# 3. Consistent positional & -m/--manifest CLI arguments
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("subcmd", ["validate", "compile", "summary", "qto", "boq", "audit", "export", "split", "bundle", "view"])
def test_subcommands_accept_both_positional_and_flag_manifest(subcmd):
    parser = build_parser()
    ns_pos = parser.parse_args([subcmd, "my_model.debim"])
    ns_flag = parser.parse_args([subcmd, "-m", "my_model.debim"])
    assert ns_pos.positional_manifest == "my_model.debim"
    assert ns_flag.manifest == "my_model.debim"

    help_text = parser.format_help()
    assert subcmd in help_text


# ---------------------------------------------------------------------------
# 4. --format json on compile, summary, qto, boq, validate
# ---------------------------------------------------------------------------

def test_format_json_across_main_commands(tmp_path: Path):
    manifest = _write_sample_manifest(tmp_path, "model.debim", include_dangling=False)
    ifc_out = tmp_path / "out.ifc"
    runner = CliRunner()

    # validate --format json
    res_val = runner.invoke(app, ["validate", str(manifest), "--format", "json"])
    assert res_val.exit_code == 0, res_val.output
    data_val = json.loads(res_val.output)
    assert data_val["status"] == "ok"
    assert data_val["error_count"] == 0
    assert "counts" in data_val

    # summary --format json
    res_sum = runner.invoke(app, ["summary", str(manifest), "--format", "json"])
    assert res_sum.exit_code == 0, res_sum.output
    data_sum = json.loads(res_sum.output)
    assert data_sum["status"] == "ok"
    assert data_sum["counts"]["IfcColumn"] == 2
    assert "quantities" in data_sum

    # qto --format json
    res_qto = runner.invoke(app, ["qto", str(manifest), "--format", "json"])
    assert res_qto.exit_code == 0, res_qto.output
    data_qto = json.loads(res_qto.output)
    assert data_qto["status"] == "ok"
    assert data_qto["quantities"]["concrete_volume_m3"] > 0
    assert data_qto["counts"]["elements"] > 0

    # boq --format json
    res_boq = runner.invoke(app, ["boq", str(manifest), "--format", "json"])
    assert res_boq.exit_code == 0, res_boq.output
    data_boq = json.loads(res_boq.output)
    assert data_boq["status"] == "ok"
    assert data_boq["summary"]["total_construction_cost"] > 0
    assert data_boq["counts"]["pr4_items"] > 0

    # compile --format json
    res_cmp = runner.invoke(app, ["compile", str(manifest), "-o", str(ifc_out), "--format", "json"])
    assert res_cmp.exit_code == 0, res_cmp.output
    data_cmp = json.loads(res_cmp.output)
    assert data_cmp["status"] == "ok"
    assert Path(data_cmp["output_path"]).exists()
    assert data_cmp["counts"]["elements"] == 5
