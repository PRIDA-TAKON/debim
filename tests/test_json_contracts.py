"""Contract regression tests for Issue #578: Versioned JSON Output Contract & Stable IR Schema."""

import json
import subprocess
from pathlib import Path

import jsonschema
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_JSON_DIR = REPO_ROOT / "spec" / "json"
RUST_CLI_BIN = REPO_ROOT / "debim-rs" / "target" / "debug" / "debim.exe"


def _load_schema(name: str) -> dict:
    return json.loads((SPEC_JSON_DIR / name).read_text(encoding="utf-8"))


def _sample_manifest(tmp_path: Path, name: str = "model.debim", col_w: float = 0.4) -> Path:
    p = tmp_path / name
    p.write_text(
        f"""
project:
  id: P-578
  name: Contract Test Model
spatial_structure:
  storeys:
    - id: L1
      name: Ground
      elevation: 0.0
      height: 3.5
grids:
  axes_x: {{ A: 0.0, B: 6.0 }}
  axes_y: {{ "1": 0.0, "2": 4.0 }}
materials:
  - id: CONC
    name: Concrete
    category: concrete
elements:
  - class: IfcColumn
    tag: C1
    material: CONC
    profile: {{ shape: BOX, width: {col_w}, depth: {col_w} }}
    placement: {{ grid: ["A", "1"], base_storey: L1, height: 3.5 }}
  - class: IfcWall
    tag: W1
    material: CONC
    thickness: 0.2
    height: 3.5
    placement: {{ from_grid: ["A", "1"], to_grid: ["B", "1"], storey: L1 }}
""",
        encoding="utf-8",
    )
    return p


def _run_rust_cli(*args: str) -> dict:
    if not RUST_CLI_BIN.exists():
        pytest.skip(f"Rust CLI binary not built at {RUST_CLI_BIN}")
    proc = subprocess.run(
        [str(RUST_CLI_BIN), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"CLI failed ({proc.returncode}): {proc.stderr}\n{proc.stdout}"
    return json.loads(proc.stdout)


def test_all_published_json_schemas_are_valid_draft_2020_12():
    expected = [
        "diagnostics.schema.json",
        "qto.schema.json",
        "boq.schema.json",
        "audit.schema.json",
        "diff.schema.json",
        "calc.schema.json",
        "ir.schema.json",
        "import_result.schema.json",
    ]
    for fname in expected:
        schema = _load_schema(fname)
        jsonschema.Draft202012Validator.check_schema(schema)
        assert schema["properties"]["schema_version"]["const"] == "2.1"


def test_cli_json_outputs_conform_to_published_schemas(tmp_path: Path):
    m1 = _sample_manifest(tmp_path, "base.debim", col_w=0.4)
    m2 = _sample_manifest(tmp_path, "target.debim", col_w=0.5)

    # validate
    val_out = _run_rust_cli("validate", "-m", str(m1), "--format", "json")
    jsonschema.validate(val_out, _load_schema("diagnostics.schema.json"))

    # qto
    qto_out = _run_rust_cli("qto", "-m", str(m1), "--format", "json")
    jsonschema.validate(qto_out, _load_schema("qto.schema.json"))

    # boq
    boq_out = _run_rust_cli("boq", "-m", str(m1), "--format", "json")
    jsonschema.validate(boq_out, _load_schema("boq.schema.json"))

    # audit
    audit_out = _run_rust_cli("audit", "-m", str(m1), "--format", "json")
    jsonschema.validate(audit_out, _load_schema("audit.schema.json"))

    # diff
    diff_out = _run_rust_cli("diff", str(m1), str(m2), "--format", "json")
    jsonschema.validate(diff_out, _load_schema("diff.schema.json"))

    # ir
    ir_out = _run_rust_cli("ir", "-m", str(m1))
    jsonschema.validate(ir_out, _load_schema("ir.schema.json"))
