"""
Golden regression tests for configurable Final BOQ, formulas.yaml,
composite unit-rate assemblies, unit/FX conversion, flexible markups/tax,
and EN/TH company profile swapping on examples/custom_house_10x20.

These tests lock down Python behavior ahead of porting QTO/BOQ/Spec to Rust.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from debim.cost import PriceCatalog, PriceItem, calculate_factor_f
from debim.final_boq import generate_final_boq
from debim.formulas import (
    AssemblyComponent,
    AssemblyRecipe,
    BoqRules,
    FormulasConfig,
    MarkupItem,
    resolve_assemblies,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
HOUSE_DIR = REPO_ROOT / "examples" / "custom_house_10x20"
MANIFEST = HOUSE_DIR / "project.debim"


def test_boq_rules_factor_f_auto_and_fixed():
    rules_auto = BoqRules(factor_f="auto")
    ind_auto = rules_auto.compute_indirects(2_000_000.0, calculate_factor_f)
    assert ind_auto.mode == "factor_f"
    assert ind_auto.factor_f == pytest.approx(calculate_factor_f(2_000_000.0))
    assert ind_auto.grand_total == pytest.approx(2_000_000.0 * ind_auto.factor_f)

    rules_fixed = BoqRules(factor_f=1.25)
    ind_fixed = rules_fixed.compute_indirects(2_000_000.0, calculate_factor_f)
    assert ind_fixed.mode == "factor_f"
    assert ind_fixed.factor_f == pytest.approx(1.25)
    assert ind_fixed.grand_total == pytest.approx(2_500_000.0)


def test_boq_rules_markups_additive_and_compound_with_tax():
    # Additive: Overhead 10% + Profit 8% on Direct Cost (1,000,000) -> 1,180,000; + 7% VAT -> 1,262,600
    rules_add = BoqRules(
        markups=[
            MarkupItem(name="Overhead", pct=10.0),
            MarkupItem(name="Profit", pct=8.0),
        ],
        tax_pct=7.0,
        tax_label="VAT",
        compound_markups=False,
    )
    ind_add = rules_add.compute_indirects(1_000_000.0, calculate_factor_f)
    assert ind_add.mode == "markups"
    assert ind_add.total_indirects == pytest.approx(180_000.0)
    assert ind_add.tax_amount == pytest.approx(1_180_000.0 * 0.07)
    assert ind_add.grand_total == pytest.approx(1_262_600.0)

    # Compound: 1,000,000 * 1.10 * 1.08 = 1,188,000; + 9% GST -> 1,294,920
    rules_comp = BoqRules(
        markups=[
            MarkupItem(name="Overhead", pct=10.0),
            MarkupItem(name="Profit", pct=8.0),
        ],
        tax_pct=9.0,
        tax_label="GST",
        compound_markups=True,
    )
    ind_comp = rules_comp.compute_indirects(1_000_000.0, calculate_factor_f)
    assert ind_comp.total_indirects == pytest.approx(188_000.0)
    assert ind_comp.tax_label == "GST"
    assert ind_comp.tax_amount == pytest.approx(1_188_000.0 * 0.09)
    assert ind_comp.grand_total == pytest.approx(1_294_920.0)


def test_boq_rules_fixed_lump_sum_markup():
    rules = BoqRules(
        markups=[
            MarkupItem(name="Preliminaries", amount=50_000.0),
            MarkupItem(name="Profit", pct=5.0),
        ],
        tax_pct=0.0,
    )
    ind = rules.compute_indirects(1_000_000.0, calculate_factor_f)
    assert ind.total_indirects == pytest.approx(100_000.0)
    assert ind.grand_total == pytest.approx(1_100_000.0)


def test_resolve_assemblies_mix_unit_conversion_and_fx_no_double_convert():
    catalog = PriceCatalog(
        currency="THB",
        items={
            "RAW-CEMENT": PriceItem(name="Cement", unit="bag", material_cost=145.0),
            "RAW-SAND": PriceItem(name="Sand", unit="m3", material_cost=520.0),
            "RAW-BAR": PriceItem(name="DB12 10m bar", unit="bar", material_cost=253.0),
            "RAW-AC-USD": PriceItem(name="AC Unit", unit="set", currency="USD", material_cost=335.0),
            "MAT-DIRECT": PriceItem(name="Direct item", unit="m2", material_cost=420.0, labor_cost=220.0),
        },
    )
    formulas = FormulasConfig(
        exchange_rates={"THB": 1.0, "USD": 34.50},
        assemblies={
            "MAT-MIX": AssemblyRecipe(
                unit="m2",
                labor_cost=95.0,
                components=[
                    AssemblyComponent(ref="RAW-CEMENT", qty_per_unit=0.48, waste_pct=5.0),
                    AssemblyComponent(ref="RAW-SAND", qty_per_unit=0.06, waste_pct=10.0),
                ],
            ),
            "MAT-DB12": AssemblyRecipe(
                unit="kg",
                labor_cost=4.5,
                components=[AssemblyComponent(ref="RAW-BAR", qty_per_unit=1.0 / 8.88)],
            ),
            "MAT-AC": AssemblyRecipe(
                unit="set",
                labor_cost=2200.0,
                components=[AssemblyComponent(ref="RAW-AC-USD", qty_per_unit=1.0, currency="USD")],
            ),
        },
    )
    resolved = resolve_assemblies(catalog, formulas)
    assert len(resolved) == 3
    # Mix check: 0.48*1.05*145 + 0.06*1.10*520 = 73.08 + 34.32 = 107.40
    assert catalog.items["MAT-MIX"].material_cost == pytest.approx(107.40, abs=0.01)
    assert catalog.items["MAT-MIX"].labor_cost == pytest.approx(95.0)
    # Unit conversion: 253 / 8.88 = 28.4909...
    assert catalog.items["MAT-DB12"].material_cost == pytest.approx(253.0 / 8.88, abs=0.01)
    # FX conversion applied ONCE (not 335 * 34.5 * 34.5)
    assert catalog.items["MAT-AC"].material_cost == pytest.approx(335.0 * 34.50, abs=0.01)
    # Direct item untouched
    assert catalog.items["MAT-DIRECT"].material_cost == pytest.approx(420.0)


def test_resolve_assemblies_detects_cycle():
    catalog = PriceCatalog(currency="THB", items={})
    formulas = FormulasConfig(
        assemblies={
            "A": AssemblyRecipe(unit="m2", components=[AssemblyComponent(ref="B", qty_per_unit=1.0)]),
            "B": AssemblyRecipe(unit="m2", components=[AssemblyComponent(ref="A", qty_per_unit=1.0)]),
        }
    )
    with pytest.raises(ValueError, match="Circular assembly dependency"):
        resolve_assemblies(catalog, formulas)


def test_direct_mode_skips_unused_foreign_currency_raw_items():
    catalog = PriceCatalog(
        currency="THB",
        items={
            "RAW-AC-USD": PriceItem(name="Unused USD AC", unit="set", currency="USD", material_cost=335.0),
            "MAT-DIRECT": PriceItem(name="Direct item", unit="m2", material_cost=300.0),
        },
    )
    # No exchange_rates and no assemblies -> must NOT crash
    resolved = resolve_assemblies(catalog, FormulasConfig())
    assert resolved == []
    assert catalog.items["MAT-DIRECT"].material_cost == pytest.approx(300.0)


def test_custom_house_10x20_en_and_th_profile_swap(tmp_path: Path):
    en_out = tmp_path / "en"
    th_out = tmp_path / "th"

    en = generate_final_boq(
        manifest_path=MANIFEST,
        formulas_path=HOUSE_DIR / "profiles" / "en" / "formulas.yaml",
        prices_path=HOUSE_DIR / "profiles" / "en" / "prices.yaml",
        specs_path=HOUSE_DIR / "profiles" / "en" / "specs.yaml",
        out_dir=en_out,
    )
    th = generate_final_boq(
        manifest_path=MANIFEST,
        formulas_path=HOUSE_DIR / "profiles" / "th" / "formulas.yaml",
        prices_path=HOUSE_DIR / "profiles" / "th" / "prices.yaml",
        specs_path=HOUSE_DIR / "profiles" / "th" / "specs.yaml",
        out_dir=th_out,
    )

    # 100% element accounting in both profiles
    assert en.meta["accounted_elements"] == en.meta["total_qto_elements"] == 679
    assert th.meta["accounted_elements"] == th.meta["total_qto_elements"] == 679
    assert en.meta["unmatched_tags"] == []
    assert th.meta["unmatched_tags"] == []

    # Out-of-scope items present & excluded from total
    en_out_codes = {r.code for r in en.out_of_scope_rows}
    assert "EXCL-ROAD" in en_out_codes
    assert "EXCL-SOIL" in en_out_codes
    assert any(c.startswith("EXCL-IFCFURNITURE-") for c in en_out_codes)

    # Profiles produce distinct totals on identical .debim
    assert en.direct_cost != th.direct_cost
    assert en.factor_f != th.factor_f
    assert th.factor_f == pytest.approx(1.25)

    # All 4 output files written
    for d in (en_out, th_out):
        for name in ("boq_final.csv", "boq_final.md", "unit_rates.md", "specifications.md"):
            assert (d / name).exists()

    # CSV parses cleanly
    with open(en_out / "boq_final.csv", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    assert len(rows) > 40


def test_custom_house_10x20_private_markups_and_vat(tmp_path: Path):
    f_yaml = tmp_path / "formulas_private.yaml"
    f_yaml.write_text(
        """
concrete_waste_pct: 5.0
formwork_waste_pct: 5.0
rebar_waste_pct: 10.0
boq:
  markups:
    - { name: "Overhead", pct: 10.0 }
    - { name: "Profit", pct: 8.0 }
  tax_pct: 7.0
  tax_label: "VAT"
  exclude_classes: [IfcFurniture, IfcRoad, IfcSoil]
  exclude_materials: [CONCRETE_ROAD, GROUND_SOIL]
  treat_slab_materials_as_screed: [FLOOR_FINISH]
""",
        encoding="utf-8",
    )
    out = tmp_path / "private_out"
    res = generate_final_boq(
        manifest_path=MANIFEST,
        formulas_path=f_yaml,
        prices_path=HOUSE_DIR / "profiles" / "en" / "prices.yaml",
        out_dir=out,
    )
    expected = res.direct_cost * 1.18 * 1.07
    assert res.grand_total == pytest.approx(expected, rel=1e-6)
    md = (out / "boq_final.md").read_text(encoding="utf-8")
    assert "Overhead (10.00%)" in md
    assert "Profit (8.00%)" in md
    assert "VAT (7.00%)" in md
