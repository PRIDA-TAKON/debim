"""Tests for Issue #575: PEP 561 py.typed marker, _core.pyi stubs, and SDK typing."""

import ast
from pathlib import Path

import debim

PKG_DIR = Path(debim.__file__).resolve().parent


def test_py_typed_marker_exists():
    assert (PKG_DIR / "py.typed").is_file()


def test_core_pyi_stubs_cover_all_pyo3_functions():
    stub_path = PKG_DIR / "_core.pyi"
    assert stub_path.is_file()
    tree = ast.parse(stub_path.read_text(encoding="utf-8"))
    defined = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    expected = {
        "core_version",
        "validate_yaml",
        "qto_yaml",
        "qto_csv_yaml",
        "boq_yaml",
        "audit_yaml",
        "ir_yaml",
        "compile_ifc4_yaml",
        "diff_yaml",
        "diff_markdown_yaml",
        "calc_yaml",
        "spec_compile_yaml",
        "import_ifc_fast",
    }
    missing = expected - defined
    assert not missing, f"Missing stubs in _core.pyi: {missing}"


def test_sdk_example_type_safety():
    doc = debim.new("Typed Project")
    doc.add_storey("L1", elevation=0.0, height=3.5)
    doc.set_grids(axes_x={"A": 0.0, "B": 4.0}, axes_y={"1": 0.0, "2": 4.0})
    doc.add_column("C1", grid=("A", "1"), storey="L1", profile=(0.3, 0.3))
    assert doc.name == "Typed Project"
    assert len(doc.elements) == 1
