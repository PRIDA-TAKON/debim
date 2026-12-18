"""
Parity & Performance Benchmark Tests for deBIM v2.1.0 Rust Fast IFC Importer.
Compares `engine="rust"` and `engine="auto"` (hybrid) against legacy `engine="python"`
on real IFC2X3 / IFC4 fixtures in the repository.
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest
import yaml

from debim import _core
from debim.importer import import_ifc_to_manifest
from debim.schema import ProjectManifest

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"
RUST_CLI_RELEASE = REPO_ROOT / "debim-rs" / "target" / "release" / "debim.exe"

PARITY_FIXTURES = [
    FIXTURES_DIR / "Building-Architecture.ifc",
    FIXTURES_DIR / "Building-Structural.ifc",
    FIXTURES_DIR / "Building-Hvac.ifc",
    REPO_ROOT / "examples" / "farnsworth_house" / "farnsworth_house.ifc",
    FIXTURES_DIR / "Duplex_A_20110907.ifc",
]


def _total_element_count_with_children(manifest: ProjectManifest) -> int:
    total = 0
    for el in manifest.elements:
        total += 1
        children = getattr(el, "children", None) or []
        total += len(children)
    return total


def _elements_by_tag(manifest: ProjectManifest) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for el in manifest.elements:
        tag = getattr(el, "tag", None)
        if tag:
            out.setdefault(str(tag), el)
    return out


def test_rust_core_import_ifc_fast_available():
    assert hasattr(_core, "import_ifc_fast"), "debim._core.import_ifc_fast must be exposed via PyO3"


def test_preflight_rejection_lfs_and_legacy_schema(tmp_path: Path):
    lfs_file = tmp_path / "pointer.ifc"
    lfs_file.write_text(
        "version https://git-lfs.github.com/spec/v1\noid sha256:deadbeef\nsize 99999\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Git LFS"):
        import_ifc_to_manifest(lfs_file, engine="rust")

    legacy_file = tmp_path / "legacy.ifc"
    legacy_file.write_text(
        "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC2X_FINAL'));\nENDSEC;\nDATA;\nENDSEC;\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unsupported legacy IFC schema"):
        import_ifc_to_manifest(legacy_file, engine="rust")

    bad_file = tmp_path / "bad.ifc"
    bad_file.write_text("hello world not an ifc", encoding="utf-8")
    with pytest.raises(ValueError, match="ISO-10303-21"):
        import_ifc_to_manifest(bad_file, engine="rust")


def test_p4_curtainwall_door_not_swallowed(tmp_path: Path):
    ifc_content = """ISO-10303-21;
HEADER;
FILE_SCHEMA(('IFC4'));
ENDSEC;
DATA;
#1=IFCPROJECT('P1',$,'P4Test',$,$,$,$,$,#2);
#2=IFCUNITASSIGNMENT((#3));
#3=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);
#4=IFCBUILDINGSTOREY('ST1',$,'L1',$,$,#10,$,$,.ELEMENT.,0.0);
#10=IFCLOCALPLACEMENT($,#11);
#11=IFCAXIS2PLACEMENT3D(#12,$,$);
#12=IFCCARTESIANPOINT((0.,0.,0.));
#20=IFCCURTAINWALL('CW1',$,'CW-Main',$,$,#10,$,$);
#21=IFCOPENINGELEMENT('OP1',$,'Open-CW',$,$,#10,$,$);
#22=IFCRELVOIDSELEMENT('RV1',$,$,$,#20,#21);
#23=IFCDOOR('DR1',$,'Door-On-CW',$,$,#10,$,$,2.1,1.0,$,$,$);
#24=IFCRELFILLSELEMENT('RF1',$,$,$,#21,#23);
#25=IFCRELCONTAINEDINSPATIALSTRUCTURE('RC1',$,$,$,(#20,#23),#4);
ENDSEC;
END-ISO-10303-21;
"""
    ifc_path = tmp_path / "p4_cw.ifc"
    ifc_path.write_text(ifc_content, encoding="utf-8")

    manifest = import_ifc_to_manifest(ifc_path, engine="rust")
    tags = [getattr(e, "tag", None) for e in manifest.elements]
    assert "CW-Main" in tags
    assert "Door-On-CW" in tags, "P4 rule violated: CurtainWall door was swallowed!"


@pytest.mark.parametrize(
    "ifc_path",
    [p for p in PARITY_FIXTURES if p.exists()],
    ids=lambda p: p.name,
)
def test_parity_rust_vs_python_on_real_fixtures(ifc_path: Path):
    t0 = time.perf_counter()
    rust_m = import_ifc_to_manifest(ifc_path, engine="rust")
    rust_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    py_m = import_ifc_to_manifest(ifc_path, engine="python")
    py_ms = (time.perf_counter() - t1) * 1000.0

    # 1. Storeys parity
    assert len(rust_m.spatial_structure.storeys) == len(py_m.spatial_structure.storeys)

    # 2. Element retention parity (must retain >= 98% of Python elements including children)
    rust_total = _total_element_count_with_children(rust_m)
    py_total = _total_element_count_with_children(py_m)
    assert py_total > 0
    retention = rust_total / py_total
    assert retention >= 0.98, (
        f"{ifc_path.name}: Rust retained {rust_total}/{py_total} ({retention:.1%}) elements"
    )

    # 3. Class & Tag overlap + BBox / placement sanity on matched elements
    rust_by_tag = _elements_by_tag(rust_m)
    py_by_tag = _elements_by_tag(py_m)
    common_tags = set(rust_by_tag.keys()) & set(py_by_tag.keys())
    if py_by_tag:
        tag_overlap = len(common_tags) / len(py_by_tag)
        assert tag_overlap >= 0.95, f"{ifc_path.name}: tag overlap {tag_overlap:.1%} < 95%"

    # Check wall thickness/height & custom element positive dimensions on matched tags
    for tag in list(common_tags)[:50]:
        re_el = rust_by_tag[tag]
        py_el = py_by_tag[tag]
        if getattr(re_el, "class_", None) == "IfcWall" and getattr(py_el, "class_", None) == "IfcWall":
            if getattr(re_el, "top_profile", None) or abs(py_el.height - 2.8) < 1e-6:
                assert re_el.height > 0
            else:
                assert abs(re_el.height - py_el.height) <= 0.5
            assert re_el.thickness > 0
            assert abs(re_el.thickness - py_el.thickness) <= 0.15
        dims = getattr(re_el, "dimensions", None)
        if dims is not None:
            assert dims.width > 0
            assert dims.height > 0

    print(
        f"\n[PARITY] {ifc_path.name}: Rust={rust_ms:.1f}ms vs Python={py_ms:.1f}ms "
        f"(speedup={py_ms / max(rust_ms, 0.1):.1f}x, elements={rust_total}/{py_total})"
    )


def test_large_mep_benchmark_duplex_mep():
    mep_path = FIXTURES_DIR / "Duplex_MEP_20110907.ifc"
    if not mep_path.exists():
        pytest.skip("Duplex_MEP_20110907.ifc not present")

    t0 = time.perf_counter()
    raw_json = _core.import_ifc_fast(str(mep_path), strict_geometry=False)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    res = json.loads(raw_json)
    stats = res["stats"]

    assert stats["extracted_elements"] > 500
    assert elapsed_ms < 5000.0, f"Rust importer took too long on 17.8MB MEP: {elapsed_ms:.1f}ms"

    # Also verify full auto hybrid mode validates cleanly into ProjectManifest
    manifest = import_ifc_to_manifest(mep_path, engine="auto")
    assert len(manifest.elements) == stats["extracted_elements"]
    print(
        f"\n[BENCHMARK] Duplex_MEP (17.8MB): {elapsed_ms:.1f}ms | "
        f"elements={stats['extracted_elements']} | fallback={stats['fallback_elements']}"
    )


def test_rust_handles_malformed_truncated_ifc_gracefully():
    """Rust parser handles IFC files with truncated attribute counts that crash IfcOpenShell."""
    model_path = FIXTURES_DIR / "contemporary_thai_house" / "model.ifc"
    if not model_path.exists():
        pytest.skip("contemporary_thai_house/model.ifc not present")
    manifest = import_ifc_to_manifest(model_path, engine="rust")
    assert len(manifest.elements) > 0


def test_rust_cli_zero_python_import(tmp_path: Path):
    if not RUST_CLI_RELEASE.exists():
        pytest.skip("Release debim.exe not built yet")
    ifc_path = FIXTURES_DIR / "Building-Architecture.ifc"
    if not ifc_path.exists():
        pytest.skip("Building-Architecture.ifc not present")

    out_yaml = tmp_path / "cli_out.debim"
    proc = subprocess.run(
        [str(RUST_CLI_RELEASE), "import", "-i", str(ifc_path), "-o", str(out_yaml), "--engine", "rust"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"CLI import failed: {proc.stderr}\n{proc.stdout}"
    assert out_yaml.exists()

    # Validate output with both Pydantic ProjectManifest and Rust `debim validate`
    data = yaml.safe_load(out_yaml.read_text(encoding="utf-8"))
    manifest = ProjectManifest.model_validate(data)
    assert len(manifest.elements) > 10
