"""Tests for Issue #572: optional materials[].unit_cost_ref for non-BOQ modeling."""

from pathlib import Path

from debim.cost import PriceCatalog, PriceItem, estimate_cost, generate_cost_template
from debim.qto import calculate_qto
from debim.schema import Material, ProjectManifest


def _minimal_manifest_dict(include_unit_cost_ref: bool = False) -> dict:
    mat = {"id": "CONC_ANDO", "name": "Exposed_Concrete_Ando", "category": "concrete"}
    if include_unit_cost_ref:
        mat["unit_cost_ref"] = "CONC-01"
    return {
        "project": {"id": "P-572", "name": "Minimal Non-BOQ Model"},
        "spatial_structure": {
            "storeys": [{"id": "L1", "name": "Ground", "elevation": 0.0, "height": 3.0}]
        },
        "grids": {"axes_x": {"A": 0.0, "B": 4.0}, "axes_y": {"1": 0.0, "2": 4.0}},
        "materials": [mat],
        "elements": [
            {
                "class": "IfcColumn",
                "tag": "C1",
                "material": "CONC_ANDO",
                "profile": {"shape": "BOX", "width": 0.4, "depth": 0.4},
                "placement": {"grid": ["A", "1"], "base_storey": "L1", "height": 3.0},
            }
        ],
    }


def test_material_without_unit_cost_ref_validates():
    mat = Material(id="CONC_ANDO", name="Exposed Concrete", category="concrete")
    assert mat.unit_cost_ref is None

    manifest = ProjectManifest.model_validate(_minimal_manifest_dict(include_unit_cost_ref=False))
    assert manifest.materials[0].unit_cost_ref is None


def test_material_with_unit_cost_ref_still_works():
    manifest = ProjectManifest.model_validate(_minimal_manifest_dict(include_unit_cost_ref=True))
    assert manifest.materials[0].unit_cost_ref == "CONC-01"


def test_cost_and_template_fallback_to_material_id(tmp_path: Path):
    manifest = ProjectManifest.model_validate(_minimal_manifest_dict(include_unit_cost_ref=False))
    qto = calculate_qto(manifest)

    # Price template uses material id as fallback key when unit_cost_ref is omitted
    tpl_path = tmp_path / "prices.template.yaml"
    generate_cost_template(manifest, output_path=tpl_path, format="yaml")
    tpl_text = tpl_path.read_text(encoding="utf-8")
    assert "CONC_ANDO" in tpl_text

    # Cost calculation matches catalog key by material id fallback
    catalog = PriceCatalog(
        items={
            "CONC_ANDO": PriceItem(name="Exposed Concrete", unit="m3", material_rate=2500.0, labor_rate=500.0)
        }
    )
    estimate = estimate_cost(qto, catalog, manifest=manifest)
    assert any(item.code == "CONC_ANDO" for item in estimate.line_items)
