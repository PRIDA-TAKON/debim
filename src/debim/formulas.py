"""
Customizable BOQ & QTO Formulas Loader (formulas.yaml / formulas.json).

Allows different companies/users to keep the exact same .debim manifest
(deterministic raw quantities) while swapping:
  - formulas.yaml  (waste factors, exchange rates, composite unit-rate assemblies,
                    unit conversions, Factor F, Out-of-Scope rules)
  - prices.yaml    (raw or composite material & labor unit rates, multi-currency)
  - specs.yaml     (CSI MasterFormat specification book)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Union

import yaml
from pydantic import BaseModel, ConfigDict, Field


class WallMasonryRules(BaseModel):
    model_config = ConfigDict(extra="allow")

    bricks_per_sqm: float = 140.0
    mortar_m3_per_sqm: float = 0.025
    plaster_sides: int = 2
    paint_coats: int = 2
    paint_m2_per_liter: float = 10.0


class AssemblyComponent(BaseModel):
    """Single ingredient / conversion entry inside a composite unit-rate recipe."""

    model_config = ConfigDict(extra="allow")

    ref: str                       # Item code in prices.yaml OR another assembly code
    qty_per_unit: float = 1.0      # Supports unit conversion (e.g. 1/8.88 = 0.112613 bars per kg)
    waste_pct: float = 0.0         # Per-ingredient waste %
    currency: Optional[str] = None # Optional override; defaults to referenced item or catalog currency
    note: str = ""


class AssemblyRecipe(BaseModel):
    """
    Composite unit-rate analysis recipe (ใบวิเคราะห์ราคาต่อหน่วย).
    Examples:
      - Plaster / masonry / screed cost per m2 from bagged cement + sand + water
      - Rebar price per kg converted from price per 10m bar
      - Imported equipment price converted from USD -> THB
    """

    model_config = ConfigDict(extra="allow")

    unit: str
    description: Optional[str] = None
    material_cost: Optional[float] = None  # Explicit base override if set (otherwise sum of components)
    labor_cost: Optional[float] = None     # Explicit override if set (otherwise sum of component labor)
    components: List[AssemblyComponent] = Field(default_factory=list)


class MarkupItem(BaseModel):
    """Flexible indirect cost line (e.g. Overhead, Profit, Contingency, Preliminaries)."""

    model_config = ConfigDict(extra="allow")

    name: str
    pct: float = 0.0
    amount: Optional[float] = None  # Optional fixed lump-sum instead of percentage


@dataclass
class ComputedIndirects:
    mode: str                       # "factor_f" | "markups"
    factor_f: float
    lines: List[Tuple[str, float, float]]  # (label, pct_or_factor, amount)
    total_indirects: float
    tax_label: str
    tax_pct: float
    tax_amount: float
    grand_total: float


class BoqRules(BaseModel):
    """Company-specific Final BOQ rules applied on top of deterministic QTO."""

    model_config = ConfigDict(extra="allow")

    # Mode A (Thai Public Works): "auto" uses CGD v480 Factor F table, or explicit float e.g. 1.25.
    # Mode B (Private / International): define `markups:` and/or `tax_pct:`; Factor F is skipped
    # unless explicitly set to a number.
    factor_f: Union[str, float] = "auto"
    markups: List[MarkupItem] = Field(default_factory=list)
    tax_pct: Optional[float] = None
    tax_label: str = "VAT"
    compound_markups: bool = False  # False = all % apply to Direct Cost; True = compound sequentially
    exclude_classes: List[str] = Field(
        default_factory=lambda: ["IfcFurniture", "IfcRoad", "IfcSoil"]
    )
    exclude_materials: List[str] = Field(
        default_factory=lambda: ["CONCRETE_ROAD", "GROUND_SOIL"]
    )
    treat_slab_materials_as_screed: List[str] = Field(
        default_factory=lambda: ["FLOOR_FINISH"]
    )
    # Optional custom note appended beneath Out-of-Scope table
    out_of_scope_note: str = (
        "Excluded from construction cost total (listed to confirm 100% BIM element coverage with no dropped items)"
    )

    def resolve_factor_f(self, direct_cost: float, calculate_auto_fn) -> float:
        if isinstance(self.factor_f, (int, float)):
            return float(self.factor_f)
        val = str(self.factor_f).strip().lower()
        if val in ("", "auto", "v480", "cg-v480"):
            return float(calculate_auto_fn(direct_cost))
        return float(val)

    def compute_indirects(
        self,
        direct_cost: float,
        calculate_auto_fn,
        factor_f_override: Optional[float] = None,
    ) -> ComputedIndirects:
        """Compute either Thai Factor F or flexible Overhead/Profit/Contingency + Tax."""
        use_markups = factor_f_override is None and (
            bool(self.markups) or self.tax_pct is not None
        )
        if use_markups:
            running = direct_cost
            lines: List[Tuple[str, float, float]] = []
            markup_total = 0.0
            for m in self.markups:
                if m.amount is not None:
                    amt = float(m.amount)
                    pct_disp = (amt / direct_cost * 100.0) if direct_cost > 0 else 0.0
                else:
                    base = running if self.compound_markups else direct_cost
                    amt = base * (m.pct / 100.0)
                    pct_disp = float(m.pct)
                markup_total += amt
                running += amt
                lines.append((m.name, pct_disp, amt))
            subtotal_before_tax = direct_cost + markup_total
            tax_pct = float(self.tax_pct) if self.tax_pct is not None else 0.0
            tax_amt = subtotal_before_tax * (tax_pct / 100.0) if tax_pct > 0 else 0.0
            grand_total = subtotal_before_tax + tax_amt
            eff_factor = (grand_total / direct_cost) if direct_cost > 0 else 1.0
            return ComputedIndirects(
                mode="markups",
                factor_f=eff_factor,
                lines=lines,
                total_indirects=markup_total,
                tax_label=self.tax_label,
                tax_pct=tax_pct,
                tax_amount=tax_amt,
                grand_total=grand_total,
            )

        ff = (
            float(factor_f_override)
            if factor_f_override is not None
            else self.resolve_factor_f(direct_cost, calculate_auto_fn)
        )
        grand_total = direct_cost * ff
        return ComputedIndirects(
            mode="factor_f",
            factor_f=ff,
            lines=[("Factor F", ff, grand_total - direct_cost)],
            total_indirects=grand_total - direct_cost,
            tax_label="",
            tax_pct=0.0,
            tax_amount=0.0,
            grand_total=grand_total,
        )


class FormulasConfig(BaseModel):
    """Unified schema compatible with both Rust debim-core QtoFormulas and Python Final BOQ."""

    model_config = ConfigDict(extra="allow")

    concrete_waste_pct: float = 0.0
    formwork_waste_pct: float = 0.0
    rebar_waste_pct: float = 0.0
    rebar_ratio_kg_per_m3: Dict[str, float] = Field(default_factory=dict)
    roof_steel_kg_per_m2: float = 18.0
    stair_formwork_m2_per_m3: float = 8.5
    wall_masonry: WallMasonryRules = Field(default_factory=WallMasonryRules)
    # Exchange rates relative to target catalog currency (e.g. THB: 1.0, USD: 34.50)
    exchange_rates: Dict[str, float] = Field(default_factory=dict)
    # Composite unit-rate recipes (material mixing, unit conversion, currency conversion)
    assemblies: Dict[str, AssemblyRecipe] = Field(default_factory=dict)
    boq: BoqRules = Field(default_factory=BoqRules)

    @property
    def concrete_multiplier(self) -> float:
        return 1.0 + max(0.0, self.concrete_waste_pct) / 100.0

    @property
    def formwork_multiplier(self) -> float:
        return 1.0 + max(0.0, self.formwork_waste_pct) / 100.0

    @property
    def rebar_multiplier(self) -> float:
        return 1.0 + max(0.0, self.rebar_waste_pct) / 100.0


@dataclass
class ResolvedComponentLine:
    ref: str
    name: str
    unit: str
    qty_per_unit: float
    waste_pct: float
    effective_qty: float
    source_currency: str
    fx_rate: float
    mat_rate: float
    mat_cost: float
    lab_rate: float
    lab_cost: float
    note: str = ""


@dataclass
class ResolvedAssembly:
    code: str
    description: str
    unit: str
    target_currency: str
    material_cost: float
    labor_cost: float
    total_unit_cost: float
    components: List[ResolvedComponentLine] = field(default_factory=list)


def get_fx_rate(
    source_currency: str,
    target_currency: str,
    exchange_rates: Dict[str, float],
) -> float:
    """
    Compute multiplier to convert 1 unit of source_currency into target_currency.
    `exchange_rates` maps currency code -> value in base currency (e.g. THB: 1.0, USD: 34.50).
    """
    src = (source_currency or target_currency).upper().strip()
    tgt = (target_currency or "THB").upper().strip()
    if src == tgt:
        return 1.0
    norm = {k.upper().strip(): float(v) for k, v in exchange_rates.items()}
    if src not in norm:
        raise ValueError(
            f"Missing exchange_rates entry for currency '{src}' (needed to convert {src} -> {tgt})."
        )
    src_val = norm[src]
    tgt_val = norm.get(tgt, 1.0)
    if tgt_val <= 0:
        raise ValueError(f"Invalid exchange rate for target currency '{tgt}': {tgt_val}")
    return src_val / tgt_val


def resolve_assemblies(
    catalog,
    formulas: FormulasConfig,
) -> List[ResolvedAssembly]:
    """
    Convert any foreign-currency PriceItems into `catalog.currency`, then recursively
    resolve all `formulas.assemblies` into `catalog.items` (with cycle detection).

    Returns a list of `ResolvedAssembly` breakdown records for Unit Rate reporting.
    """
    from debim.cost import PriceItem

    target_cur = (catalog.currency or "THB").upper().strip()
    fx_map = formulas.exchange_rates or {}

    # 1. Convert raw PriceItems priced in foreign currency into target_cur
    #    Only fail on a missing FX rate if the item is actually referenced by an assembly;
    #    unused foreign-currency raw items (e.g. when running direct-price mode without
    #    formulas.yaml) are safely skipped.
    referenced_refs: Set[str] = {
        comp.ref for recipe in formulas.assemblies.values() for comp in recipe.components
    }
    fx_norm = {k.upper().strip() for k in fx_map.keys()}
    for code, item in catalog.items.items():
        if item.currency and item.currency.upper().strip() != target_cur:
            src_cur = item.currency.upper().strip()
            if src_cur in fx_norm or code in referenced_refs:
                rate = get_fx_rate(src_cur, target_cur, fx_map)
                item.material_cost *= rate
                item.labor_cost *= rate
                item.currency = target_cur

    if not formulas.assemblies:
        return []

    resolved_map: Dict[str, ResolvedAssembly] = {}
    visiting: Set[str] = set()

    def _resolve_one(code: str) -> ResolvedAssembly:
        if code in resolved_map:
            return resolved_map[code]
        if code in visiting:
            raise ValueError(f"Circular assembly dependency detected involving '{code}'.")
        recipe = formulas.assemblies[code]
        visiting.add(code)

        comp_lines: List[ResolvedComponentLine] = []
        mat_sum = 0.0
        lab_sum = 0.0

        for comp in recipe.components:
            if comp.ref in formulas.assemblies:
                sub = _resolve_one(comp.ref)
                ref_name = sub.description
                ref_unit = sub.unit
                ref_mat = sub.material_cost
                ref_lab = sub.labor_cost
                src_cur = sub.target_currency
            elif comp.ref in catalog.items:
                it = catalog.items[comp.ref]
                ref_name = it.name
                ref_unit = it.unit
                ref_mat = it.material_cost
                ref_lab = it.labor_cost
                src_cur = (it.currency or target_cur).upper().strip()
            else:
                raise KeyError(
                    f"Assembly '{code}' references unknown price/assembly item '{comp.ref}'."
                )

            fx = get_fx_rate(src_cur, target_cur, fx_map) if src_cur != target_cur else 1.0
            eff_qty = comp.qty_per_unit * (1.0 + max(0.0, comp.waste_pct) / 100.0)
            c_mat_rate = ref_mat * fx
            c_lab_rate = ref_lab * fx
            c_mat_cost = eff_qty * c_mat_rate
            c_lab_cost = eff_qty * c_lab_rate
            mat_sum += c_mat_cost
            lab_sum += c_lab_cost

            comp_lines.append(
                ResolvedComponentLine(
                    ref=comp.ref,
                    name=ref_name,
                    unit=ref_unit,
                    qty_per_unit=comp.qty_per_unit,
                    waste_pct=comp.waste_pct,
                    effective_qty=eff_qty,
                    source_currency=src_cur,
                    fx_rate=fx,
                    mat_rate=c_mat_rate,
                    mat_cost=c_mat_cost,
                    lab_rate=c_lab_rate,
                    lab_cost=c_lab_cost,
                    note=comp.note,
                )
            )

        final_mat = recipe.material_cost if recipe.material_cost is not None else mat_sum
        final_lab = recipe.labor_cost if recipe.labor_cost is not None else lab_sum

        existing = catalog.items.get(code)
        desc = recipe.description or (existing.name if existing else code)
        standards = existing.standards if existing else None

        catalog.items[code] = PriceItem(
            name=desc,
            unit=recipe.unit,
            material_cost=final_mat,
            labor_cost=final_lab,
            currency=target_cur,
            standards=standards,
        )

        rec = ResolvedAssembly(
            code=code,
            description=desc,
            unit=recipe.unit,
            target_currency=target_cur,
            material_cost=final_mat,
            labor_cost=final_lab,
            total_unit_cost=final_mat + final_lab,
            components=comp_lines,
        )
        visiting.remove(code)
        resolved_map[code] = rec
        return rec

    ordered: List[ResolvedAssembly] = []
    for code in formulas.assemblies.keys():
        ordered.append(_resolve_one(code))
    return ordered


def load_formulas(path: Optional[Union[str, Path]]) -> FormulasConfig:
    """Load FormulasConfig from YAML/JSON, or return zero-waste defaults when path is None."""
    if path is None:
        return FormulasConfig()
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Formulas file not found: {p}")
    raw = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        data = json.loads(raw) or {}
    else:
        data = yaml.safe_load(raw) or {}
    return FormulasConfig.model_validate(data)
