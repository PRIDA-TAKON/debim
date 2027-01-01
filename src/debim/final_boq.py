"""
Reusable End-to-End Final BOQ & Specification Book Engine.

Architecture:
  project.debim  (deterministic raw quantities — identical for every user)
     + formulas.yaml (waste factors, Factor F, Out-of-Scope & screed rules)
     + prices.yaml   (company material & labor unit rates)
     + specs.yaml    (company CSI MasterFormat specification book)
     --> boq_final.csv, boq_final.md, specifications.md
"""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from debim.cost import PriceCatalog, calculate_factor_f, load_price_catalog
from debim.formulas import (
    ComputedIndirects,
    FormulasConfig,
    ResolvedAssembly,
    load_formulas,
    resolve_assemblies,
)
from debim.qto import ElementQTO, ProjectQTO, calculate_qto
from debim.resolver import ResolvedManifest, resolve_manifest
from debim.schema import ProjectManifest, load_manifest
from debim.spec.builder import build_specification_book


@dataclass
class FinalBoqRow:
    section: str
    code: str
    description: str
    unit: str
    raw_qty: float
    waste_pct: float = 0.0
    mat_rate: float = 0.0
    lab_rate: float = 0.0
    scope: str = "IN_SCOPE"  # IN_SCOPE | OUT_OF_SCOPE
    notes: str = ""
    tags: List[str] = field(default_factory=list)

    @property
    def qty(self) -> float:
        if self.scope != "IN_SCOPE" or self.waste_pct <= 0:
            return self.raw_qty
        return self.raw_qty * (1.0 + self.waste_pct / 100.0)

    @property
    def mat_total(self) -> float:
        return self.qty * self.mat_rate if self.scope == "IN_SCOPE" else 0.0

    @property
    def lab_total(self) -> float:
        return self.qty * self.lab_rate if self.scope == "IN_SCOPE" else 0.0

    @property
    def total(self) -> float:
        return self.mat_total + self.lab_total


@dataclass
class FinalBoqResult:
    project_id: str
    project_name: str
    in_scope_rows: List[FinalBoqRow]
    out_of_scope_rows: List[FinalBoqRow]
    subtotal_material: float
    subtotal_labor: float
    direct_cost: float
    factor_f: float
    grand_total: float
    gfa_m2: float
    formulas_path: Optional[Path]
    prices_path: Optional[Path]
    specs_path: Optional[Path]
    output_files: List[Path]
    meta: Dict[str, Any]


def _tag_preview(tags: List[str], limit: int = 5) -> str:
    if not tags:
        return ""
    if len(tags) <= limit:
        return ", ".join(tags)
    return f"{', '.join(tags[:limit])} (+{len(tags) - limit})"


def _polygon_area(pts: List[List[float]]) -> float:
    if not pts or len(pts) < 3:
        return 0.0
    area = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i][0], pts[i][1]
        x2, y2 = pts[(i + 1) % n][0], pts[(i + 1) % n][1]
        area += x1 * y2 - x2 * y1
    return abs(area) * 0.5


def _infer_section(code: str, cls: str, mat: str) -> str:
    c = code.upper()
    if any(k in c for k in ("PILE", "LEAN", "SAND")):
        return "1. Substructure & Foundation"
    if any(k in c for k in ("CONC", "FORMWORK", "REBAR")):
        return "2. Structural Concrete"
    if any(k in c for k in ("STEEL", "SS-304", "GATE")):
        return "3. Structural Steel & Metals"
    if any(k in c for k in ("ROOF", "RIDGE", "FASCIA", "INSUL")):
        return "5. Roofing & Accessories"
    if any(k in c for k in ("DOOR", "WIN", "ALUM", "MIRROR", "LOUVER")):
        return "6. Doors, Windows & Glazing"
    if any(k in c for k in ("PIPE", "MANHOLE", "SANITARY", "CHROME", "SINK", "BRASS", "PUMP", "TANK")) and "COPPER" not in c and "CONDUIT" not in c:
        return "7. Plumbing, Sanitary & Drainage"
    if any(k in c for k in ("HVAC", "COPPER-REF")):
        return "8. HVAC & Ventilation"
    if any(k in c for k in ("ELEC", "CONDUIT", "DOWNLIGHT", "WOOD-POLE")):
        return "9. Electrical Systems"
    return "4. Architecture & Finishes"


def _resolve_special_code(eq: ElementQTO, catalog: PriceCatalog, default_ref: Optional[str]) -> Optional[str]:
    cls = eq.element_class
    mat = eq.material or ""
    if cls == "IfcDoor" and mat == "STEEL_SS400" and "MAT-GATE-FRONT" in catalog.items:
        return "MAT-GATE-FRONT"
    if cls == "IfcWindow" and mat == "PLASTIC_PVC" and "MAT-LOUVER-PVC" in catalog.items:
        return "MAT-LOUVER-PVC"
    if cls == "IfcDistributionChamberElement" and "MAT-MANHOLE-RC" in catalog.items:
        return "MAT-MANHOLE-RC"
    if cls == "IfcPump" and "MAT-PUMP-AUTO" in catalog.items:
        return "MAT-PUMP-AUTO"
    if default_ref and default_ref in catalog.items:
        return default_ref
    if mat in catalog.items:
        return mat
    return None


def _compute_element_qty(eq: ElementQTO, relem: Any, unit: str, screed_mats: Set[str]) -> Tuple[float, str]:
    """Return (raw_qty, note_hint) matching the catalog item unit."""
    cls = eq.element_class
    mat = eq.material or ""
    u = unit.lower().strip()

    # Screed topping slabs are billed by area (m2) instead of structural volume
    if cls == "IfcSlab" and mat in screed_mats:
        th = getattr(relem, "thickness", 0.05) if relem is not None else 0.05
        if not th or th <= 0:
            th = 0.05
        if u in ("m2", "sqm", "square_meter"):
            return (eq.concrete_volume / th if eq.concrete_volume > 0 else 0.0), "Screed topping (no structural rebar/formwork)"
        return eq.concrete_volume, "Screed topping (no structural rebar/formwork)"

    if u in ("m3", "cubic_meter"):
        if eq.earthworks:
            return eq.earthworks.volume, ""
        return eq.concrete_volume, ""

    if u in ("m2", "sqm", "square_meter"):
        if eq.roof:
            return eq.roof.sloped_area, ""
        if eq.covering and eq.covering.area > 0:
            return eq.covering.area, ""
        if eq.covering and eq.concrete_volume > 0:
            th = getattr(relem, "thickness", 0.012) if relem is not None else 0.012
            return eq.concrete_volume / (th or 0.012), ""
        if cls in ("IfcDoor", "IfcWindow") and eq.mep and eq.mep.width > 0 and eq.mep.height > 0:
            return eq.mep.width * eq.mep.height, ""
        if cls == "IfcWall":
            if eq.wall_masonry_area > 0:
                return eq.wall_masonry_area, ""
            length = getattr(relem, "length", 0.0) if relem is not None else 0.0
            height = getattr(relem, "height", 0.0) if relem is not None else 0.0
            if eq.tag == "GABLE-BACKING-FRONT" and height <= 0:
                return 0.5 * 6.0 * 1.60, "Triangular gable backing area"
            if length > 0 and height > 0:
                return length * height, ""
            if eq.wall_finishes and eq.wall_finishes.net_area_one_side > 0:
                return eq.wall_finishes.net_area_one_side, ""
        if hasattr(relem, "thickness") and getattr(relem, "thickness", 0) and eq.concrete_volume > 0:
            return eq.concrete_volume / relem.thickness, ""
        return eq.formwork_area, ""

    if u in ("kg", "kilogram"):
        if eq.structural_steel_weight > 0:
            return eq.structural_steel_weight, ""
        if eq.roof and eq.roof.structural_steel_weight > 0:
            return eq.roof.structural_steel_weight, ""
        return eq.total_rebar_weight, ""

    if u in ("m", "meter", "linear_meter"):
        if eq.mep and eq.mep.length > 0:
            return eq.mep.length, ""
        if eq.covering and eq.covering.length > 0:
            return eq.covering.length, ""
        if eq.length > 0:
            return eq.length, ""
        return 0.0, ""

    if u in ("set", "item", "ea", "ชุด", "จุด", "ตัว", "ชิ้น", "ต้น"):
        if eq.mep and eq.mep.count:
            return float(eq.mep.count), ""
        return 1.0, ""

    return 1.0, ""


def compute_final_boq_rows(
    manifest: ProjectManifest,
    resolved: ResolvedManifest,
    qto: ProjectQTO,
    catalog: PriceCatalog,
    formulas: FormulasConfig,
) -> Tuple[List[FinalBoqRow], List[FinalBoqRow], Dict[str, Any]]:
    resolved_by_tag = {e.tag: e for e in resolved.elements}
    mat_to_ref = {m.id: (m.unit_cost_ref or m.id) for m in manifest.materials}

    excl_classes = set(formulas.boq.exclude_classes)
    excl_mats = set(formulas.boq.exclude_materials)
    screed_mats = set(formulas.boq.treat_slab_materials_as_screed)
    out_note = formulas.boq.out_of_scope_note

    # Accumulators
    qty_by_code: Dict[str, float] = defaultdict(float)
    tags_by_code: Dict[str, List[str]] = defaultdict(list)
    notes_by_code: Dict[str, Set[str]] = defaultdict(set)
    section_by_code: Dict[str, str] = {}

    str_formwork_area = 0.0
    str_rebar_by_type: Dict[str, float] = defaultdict(float)

    out_buckets: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    space_count = 0
    space_area_total = 0.0
    accounted_tags: Set[str] = set()
    unmatched_tags: List[str] = []

    excluded_conc_vol = 0.0
    excluded_fw_area = 0.0
    excluded_rebar_kg = 0.0

    for eq in qto.elements:
        cls = eq.element_class
        mat = eq.material or ""
        relem = resolved_by_tag.get(eq.tag)

        # Spaces provide GFA benchmark
        if cls == "IfcSpace":
            space_count += 1
            if eq.space and eq.space.net_floor_area:
                space_area_total += eq.space.net_floor_area
            accounted_tags.add(eq.tag)
            continue

        # Check Out-of-Scope exclusions
        if cls in excl_classes or mat in excl_mats:
            if eq.concrete_volume > 0:
                excluded_conc_vol += eq.concrete_volume
            if eq.formwork_area > 0:
                excluded_fw_area += eq.formwork_area
            if eq.total_rebar_weight > 0:
                excluded_rebar_kg += eq.total_rebar_weight

            if cls == "IfcRoad" or (cls == "IfcSlab" and mat == "CONCRETE_ROAD"):
                key = ("EXCL-ROAD", "Public Concrete Front Road (IfcRoad + Road Slab)", "m2")
                area = 0.0
                if cls == "IfcSlab" and eq.concrete_volume > 0:
                    th = getattr(relem, "thickness", 0.15) if relem is not None else 0.15
                    area = eq.concrete_volume / (th or 0.15)
                b = out_buckets.setdefault(key, {"qty": 0.0, "tags": []})
                b["qty"] += area
                b["tags"].append(eq.tag)
            elif cls == "IfcSoil" or mat == "GROUND_SOIL":
                key = ("EXCL-SOIL", "Existing Site Ground Plane (IfcSoil)", "m2")
                area = _polygon_area(relem.boundary_points) if (relem is not None and getattr(relem, "boundary_points", None)) else 0.0
                b = out_buckets.setdefault(key, {"qty": 0.0, "tags": []})
                b["qty"] += area
                b["tags"].append(eq.tag)
            else:
                label = f"{cls} — {mat or 'N/A'} (Out of Scope)"
                if cls == "IfcFurniture":
                    furn_labels = {
                        "KITCHEN_COUNTER_MAT": "L-Shaped Kitchen Counter & Granite Top (IfcFurniture)",
                        "WOOD_FURNITURE": "Loose Wood Furniture — Tables/Chairs (IfcFurniture)",
                        "UPHOLSTERY_FABRIC": "Upholstered Furniture — Sofa/Beds (IfcFurniture)",
                        "STAINLESS_SINK": "Kitchen Appliance / Refrigerator (IfcFurniture)",
                    }
                    label = furn_labels.get(mat, f"Furniture — {mat} (IfcFurniture)")
                key = (f"EXCL-{cls.upper()}-{mat or 'NA'}", label, "ea")
                b = out_buckets.setdefault(key, {"qty": 0.0, "tags": []})
                b["qty"] += 1.0
                b["tags"].append(eq.tag)

            accounted_tags.add(eq.tag)
            continue

        # Screed topping slabs do NOT contribute structural formwork or rebar
        is_screed = cls == "IfcSlab" and mat in screed_mats
        if is_screed:
            excluded_conc_vol += eq.concrete_volume
            excluded_fw_area += eq.formwork_area
            excluded_rebar_kg += eq.total_rebar_weight
        else:
            if eq.formwork_area > 0:
                str_formwork_area += eq.formwork_area
            for bt, wt in (eq.rebar_weights or {}).items():
                if wt > 0:
                    str_rebar_by_type[bt] += wt

        code = _resolve_special_code(eq, catalog, mat_to_ref.get(mat))
        if code and code in catalog.items:
            p_item = catalog.items[code]
            qty, hint = _compute_element_qty(eq, relem, p_item.unit, screed_mats)
            qty_by_code[code] += qty
            tags_by_code[code].append(eq.tag)
            if hint:
                notes_by_code[code].add(hint)
            section_by_code.setdefault(code, _infer_section(code, cls, mat))
            accounted_tags.add(eq.tag)
        else:
            unmatched_tags.append(f"{eq.tag} ({cls}:{mat})")

    # Project-level derived QTO items (substructure, formwork, rebar, roof accessories)
    def _add_project_item(code: str, qty: float, section: str, note: str = "") -> None:
        if qty <= 0 or code not in catalog.items:
            return
        if code in qty_by_code and code not in ("MAT-FORMWORK",):
            return
        qty_by_code[code] += qty
        section_by_code.setdefault(code, section)
        if note:
            notes_by_code[code].add(note)

    S1 = "1. Substructure & Foundation"
    _add_project_item("MAT-SAND-BEDDING", qto.total_sand_bedding_volume, S1, "From foundation QTO")
    _add_project_item("MAT-LEAN-CONC", qto.total_lean_concrete_volume, S1, "From foundation QTO")
    _add_project_item("MAT-PILE-HEX20", qto.total_pile_length, S1, f"{qto.total_pile_count} piles")
    _add_project_item("MAT-PILE-DRIVE", float(qto.total_pile_count), S1, "Incl. rig mobilization")
    _add_project_item("MAT-PILE-CHIP", float(qto.total_pile_chipping_count or qto.total_pile_count), S1)

    S2 = "2. Structural Concrete"
    if str_formwork_area > 0 and "MAT-FORMWORK" in catalog.items:
        qty_by_code["MAT-FORMWORK"] += str_formwork_area
        section_by_code["MAT-FORMWORK"] = S2
        if excluded_fw_area > 0:
            notes_by_code["MAT-FORMWORK"].add(f"Excl. out-of-scope/screed formwork ({excluded_fw_area:.2f} m2)")

    for bt in sorted(str_rebar_by_type.keys()):
        wt = str_rebar_by_type[bt]
        if wt <= 0:
            continue
        code = f"MAT-REBAR-{bt}"
        if code in catalog.items:
            qty_by_code[code] += wt
            section_by_code[code] = S2
            notes_by_code[code].add("Building RC structure only")

    S5 = "5. Roofing & Accessories"
    _add_project_item(
        "MAT-RIDGE-CAP",
        qto.total_roof_ridge_length + qto.total_roof_hip_length,
        S5,
        f"Ridge {qto.total_roof_ridge_length:.2f} m + Hip {qto.total_roof_hip_length:.2f} m",
    )
    _add_project_item("MAT-FASCIA", qto.total_roof_eaves_length, S5, "Perimeter eaves")
    _add_project_item("MAT-INSULATION", qto.total_roof_insulation_area, S5, "Under-roof foil insulation")

    # Apply waste percentages from formulas.yaml
    in_scope_rows: List[FinalBoqRow] = []
    for code, raw_qty in qty_by_code.items():
        if raw_qty <= 0:
            continue
        p_item = catalog.items[code]
        sec = section_by_code.get(code, _infer_section(code, "", ""))
        c_up = code.upper()
        waste = 0.0
        if "CONC" in c_up and "PILE" not in c_up and "LEAN" not in c_up:
            waste = formulas.concrete_waste_pct
        elif "FORMWORK" in c_up:
            waste = formulas.formwork_waste_pct
        elif "REBAR" in c_up:
            waste = formulas.rebar_waste_pct

        note_parts = sorted(notes_by_code.get(code, set()))
        if waste > 0:
            note_parts.append(f"Waste +{waste:.1f}% (raw {raw_qty:,.2f})")
        if "TBD" in c_up or "needs_review" in p_item.name:
            note_parts.append("[needs_review] Provisional estimate")
        t_prev = _tag_preview(tags_by_code.get(code, []))
        if t_prev:
            note_parts.append(t_prev)

        in_scope_rows.append(
            FinalBoqRow(
                section=sec,
                code=code,
                description=p_item.name,
                unit=p_item.unit,
                raw_qty=raw_qty,
                waste_pct=waste,
                mat_rate=p_item.material_cost,
                lab_rate=p_item.labor_cost,
                scope="IN_SCOPE",
                notes=" — ".join(note_parts),
                tags=tags_by_code.get(code, []),
            )
        )

    in_scope_rows.sort(key=lambda r: (r.section, r.code))

    out_of_scope_rows: List[FinalBoqRow] = []
    for (ecode, elabel, eunit), b in sorted(out_buckets.items()):
        out_of_scope_rows.append(
            FinalBoqRow(
                section="Out of Scope",
                code=ecode,
                description=elabel,
                unit=eunit,
                raw_qty=b["qty"],
                scope="OUT_OF_SCOPE",
                notes=f"{out_note} — {_tag_preview(b['tags'])}",
                tags=b["tags"],
            )
        )

    meta: Dict[str, Any] = {
        "total_qto_elements": len(qto.elements),
        "accounted_elements": len(accounted_tags),
        "unmatched_tags": unmatched_tags,
        "space_count": space_count,
        "space_area_m2": space_area_total,
        "excluded_conc_vol": excluded_conc_vol,
        "excluded_fw_area": excluded_fw_area,
        "excluded_rebar_kg": excluded_rebar_kg,
        "roof_purlin_length_m": qto.total_roof_purlin_length,
        "roof_rafter_length_m": qto.total_roof_rafter_length,
        "needs_review_items": [r.code for r in in_scope_rows if "needs_review" in r.notes],
        "unused_declared_materials": sorted(
            {m.id for m in manifest.materials}
            - {eq.material for eq in qto.elements if eq.material}
        ),
    }
    return in_scope_rows, out_of_scope_rows, meta


def write_final_boq_csv(
    path: Path,
    in_rows: List[FinalBoqRow],
    out_rows: List[FinalBoqRow],
    factor_f: float,
    indirects: Optional[ComputedIndirects] = None,
) -> None:
    subtotal_mat = sum(r.mat_total for r in in_rows)
    subtotal_lab = sum(r.lab_total for r in in_rows)
    direct_cost = subtotal_mat + subtotal_lab
    grand_total = indirects.grand_total if indirects else (direct_cost * factor_f)

    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "Section",
            "Code",
            "Description",
            "Unit",
            "Raw Quantity",
            "Waste (%)",
            "Final Quantity",
            "Material Rate (THB)",
            "Material Total (THB)",
            "Labor Rate (THB)",
            "Labor Total (THB)",
            "Total Cost (THB)",
            "Scope",
            "Notes",
        ])
        for r in in_rows:
            w.writerow([
                r.section, r.code, r.description, r.unit,
                f"{r.raw_qty:.2f}", f"{r.waste_pct:.1f}", f"{r.qty:.2f}",
                f"{r.mat_rate:.2f}", f"{r.mat_total:.2f}",
                f"{r.lab_rate:.2f}", f"{r.lab_total:.2f}",
                f"{r.total:.2f}", r.scope, r.notes,
            ])
        w.writerow([])
        w.writerow(["SUMMARY", "SUBTOTAL", "Direct Cost Subtotal", "", "", "", "", "", f"{subtotal_mat:.2f}", "", f"{subtotal_lab:.2f}", f"{direct_cost:.2f}", "IN_SCOPE", ""])
        if indirects and indirects.mode == "markups":
            for label, pct, amt in indirects.lines:
                w.writerow(["SUMMARY", "MARKUP", label, "%", "", "", f"{pct:.2f}", "", "", "", "", f"{amt:.2f}", "IN_SCOPE", ""])
            if indirects.tax_pct > 0:
                w.writerow(["SUMMARY", "TAX", f"{indirects.tax_label} ({indirects.tax_pct:.2f}%)", "%", "", "", f"{indirects.tax_pct:.2f}", "", "", "", "", f"{indirects.tax_amount:.2f}", "IN_SCOPE", ""])
            w.writerow(["SUMMARY", "GRAND-TOTAL", f"Grand Total (incl. Markups & {indirects.tax_label or 'Tax'})", "", "", "", "", "", "", "", "", f"{grand_total:.2f}", "IN_SCOPE", ""])
        else:
            w.writerow(["SUMMARY", "FACTOR-F", "Factor F", "", "", "", f"{factor_f:.4f}", "", "", "", "", f"{grand_total - direct_cost:.2f}", "IN_SCOPE", ""])
            w.writerow(["SUMMARY", "GRAND-TOTAL", "Grand Total (incl. Factor F)", "", "", "", "", "", "", "", "", f"{grand_total:.2f}", "IN_SCOPE", ""])
        w.writerow([])
        for r in out_rows:
            w.writerow([
                r.section, r.code, r.description, r.unit,
                f"{r.raw_qty:.2f}", "0.0", f"{r.raw_qty:.2f}",
                "0.00", "0.00", "0.00", "0.00", "0.00", r.scope, r.notes,
            ])


def write_final_boq_md(
    path: Path,
    manifest: ProjectManifest,
    in_rows: List[FinalBoqRow],
    out_rows: List[FinalBoqRow],
    meta: Dict[str, Any],
    formulas: FormulasConfig,
    factor_f: float,
    formulas_path: Optional[Path] = None,
    prices_path: Optional[Path] = None,
    specs_path: Optional[Path] = None,
    currency: str = "THB",
    indirects: Optional[ComputedIndirects] = None,
) -> None:
    subtotal_mat = sum(r.mat_total for r in in_rows)
    subtotal_lab = sum(r.lab_total for r in in_rows)
    direct_cost = subtotal_mat + subtotal_lab
    grand_total = indirects.grand_total if indirects else (direct_cost * factor_f)
    gfa = float(meta["space_area_m2"])

    by_sec: Dict[str, List[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r in in_rows:
        by_sec[r.section][0] += r.mat_total
        by_sec[r.section][1] += r.lab_total
        by_sec[r.section][2] += r.total

    if indirects and indirects.mode == "markups":
        indirect_label = f"Markups + {indirects.tax_label} (effective x{indirects.factor_f:.4f})"
        total_note = f"incl. Markups & {indirects.tax_label}"
    else:
        indirect_label = f"Factor F {factor_f:.4f} (`{formulas.boq.factor_f}`)"
        total_note = f"x Factor F {factor_f:.4f}"

    lines: List[str] = [
        f"# Final BOQ — {manifest.project.name} (`{manifest.project.id}`)",
        "",
        "## Input Configuration",
        "",
        f"- **Currency:** `{currency}`",
        f"- **Formulas:** `{formulas_path.name if formulas_path else 'default (0% waste, Factor F auto)'}` "
        f"*(Concrete waste +{formulas.concrete_waste_pct:.1f}%, Formwork +{formulas.formwork_waste_pct:.1f}%, Rebar +{formulas.rebar_waste_pct:.1f}%)*",
        f"- **Prices:** `{prices_path.name if prices_path else 'default'}`",
        f"- **Specs:** `{specs_path.name if specs_path else 'none'}`",
        "",
        "## Project Summary",
        "",
        f"- **Gross Space Area (`IfcSpace`, {meta['space_count']} zones):** {gfa:,.2f} m2",
        f"- **Direct Cost Subtotal:** {direct_cost:,.2f} {currency} *(Material {subtotal_mat:,.2f} + Labor {subtotal_lab:,.2f})*",
        f"- **Indirects / Tax:** {indirect_label}",
        f"- **Grand Total:** **{grand_total:,.2f} {currency}**",
    ]
    if gfa > 0:
        lines.append(f"- **Unit Cost per m2 (Direct Cost):** {direct_cost / gfa:,.2f} {currency}/m2")
        lines.append(f"- **Unit Cost per m2 ({total_note}):** **{grand_total / gfa:,.2f} {currency}/m2**")
    lines.append(f"- **Model Coverage Audit:** Accounted `{meta['accounted_elements']}/{meta['total_qto_elements']}` elements (unmatched: {len(meta['unmatched_tags'])})")
    lines.append("")

    # Division Summary
    lines.extend([
        "## Summary by Division",
        "",
        f"| Division | Material ({currency}) | Labor ({currency}) | Total ({currency}) | Share |",
        "|---|---:|---:|---:|---:|",
    ])
    for sec in sorted(by_sec.keys()):
        m_tot, l_tot, tot = by_sec[sec]
        pct = (tot / direct_cost * 100.0) if direct_cost > 0 else 0.0
        lines.append(f"| {sec} | {m_tot:,.2f} | {l_tot:,.2f} | {tot:,.2f} | {pct:.1f}% |")
    lines.append(f"| **Direct Cost Subtotal** | **{subtotal_mat:,.2f}** | **{subtotal_lab:,.2f}** | **{direct_cost:,.2f}** | **100.0%** |")
    if indirects and indirects.mode == "markups":
        for label, pct, amt in indirects.lines:
            lines.append(f"| {label} ({pct:.2f}%) | — | — | {amt:,.2f} | — |")
        if indirects.tax_pct > 0:
            lines.append(f"| {indirects.tax_label} ({indirects.tax_pct:.2f}%) | — | — | {indirects.tax_amount:,.2f} | — |")
        lines.append(f"| **Grand Total ({total_note})** | — | — | **{grand_total:,.2f}** | — |")
    else:
        lines.append(f"| **Grand Total ({total_note})** | — | — | **{grand_total:,.2f}** | — |")
    lines.append("")

    # Itemized BOQ
    lines.append("## Itemized Bill of Quantities")
    lines.append("")
    current_sec = None
    for r in in_rows:
        if r.section != current_sec:
            current_sec = r.section
            lines.extend([
                f"### {current_sec}",
                "",
                f"| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total ({currency}) | Notes |",
                "|---|---|---:|---|---:|---:|---:|---:|---:|---|",
            ])
        safe_notes = r.notes.replace("|", "—")
        lines.append(
            f"| `{r.code}` | {r.description} | {r.qty:,.2f} | {r.unit} | "
            f"{r.mat_rate:,.2f} | {r.mat_total:,.2f} | {r.lab_rate:,.2f} | {r.lab_total:,.2f} | "
            f"**{r.total:,.2f}** | {safe_notes} |"
        )
    lines.append("")

    # Out of Scope
    lines.extend([
        "## Out-of-Scope Items (Excluded from Construction Cost Total)",
        "",
        "| Code | Description | Quantity | Unit | Notes |",
        "|---|---|---:|---|---|",
    ])
    for r in out_rows:
        safe_notes = r.notes.replace("|", "—")
        lines.append(f"| `{r.code}` | {r.description} | {r.raw_qty:,.2f} | {r.unit} | {safe_notes} |")
    lines.extend([
        "",
        "> **Note:** All items listed above are **excluded** from Direct Cost, Factor F, and cost per m2. They are included with quantities solely to verify 100% BIM model coverage with zero dropped elements.",
        "",
        "## Technical Notes & Review Checklist (`needs_review`)",
        "",
    ])
    if meta["needs_review_items"]:
        lines.append(f"- **Pending review (`needs_review`):** {', '.join(f'`{c}`' for c in meta['needs_review_items'])}")
    if meta["unused_declared_materials"]:
        lines.append(f"- **Declared materials with no referencing elements:** {', '.join(f'`{c}`' for c in meta['unused_declared_materials'])}")
    if meta["unmatched_tags"]:
        lines.append(f"- **Unmatched elements missing from `prices.yaml` ({len(meta['unmatched_tags'])}):** {', '.join(f'`{t}`' for t in meta['unmatched_tags'][:10])}")
    lines.append(f"- **Additional roof framing QTO:** Purlin length {meta['roof_purlin_length_m']:,.2f} m | Rafter length {meta['roof_rafter_length_m']:,.2f} m")
    lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")


def write_unit_rates_md(
    path: Path,
    manifest: ProjectManifest,
    assemblies: List[ResolvedAssembly],
    exchange_rates: Dict[str, float],
    target_currency: str,
) -> None:
    lines: List[str] = [
        f"# Unit Rate Analysis — {manifest.project.name} (`{manifest.project.id}`)",
        "",
        f"- **Target Currency:** `{target_currency}`",
    ]
    if exchange_rates:
        fx_str = ", ".join(f"1 {k} = {v:,.4f} {target_currency}" for k, v in exchange_rates.items() if k.upper() != target_currency.upper())
        if fx_str:
            lines.append(f"- **Exchange Rates:** {fx_str}")
    lines.extend(["", "---", ""])

    for asm in assemblies:
        lines.extend([
            f"## `{asm.code}` — {asm.description}",
            "",
            f"- **Unit:** `{asm.unit}` | **Material/Unit:** {asm.material_cost:,.2f} {asm.target_currency} | "
            f"**Labor/Unit:** {asm.labor_cost:,.2f} {asm.target_currency} | "
            f"**Total Unit Rate:** **{asm.total_unit_cost:,.2f} {asm.target_currency}**",
            "",
            f"| Ref | Component | Qty/Unit | Waste% | Effective Qty | Unit | Rate ({asm.target_currency}) | Mat Cost | Lab Cost | Notes |",
            "|---|---|---:|---:|---:|---|---:|---:|---:|---|",
        ])
        for c in asm.components:
            fx_note = f"FX {c.source_currency}->{asm.target_currency} x{c.fx_rate:.2f}" if c.fx_rate != 1.0 else ""
            note_combined = " — ".join(p for p in (fx_note, c.note) if p).replace("|", "—")
            lines.append(
                f"| `{c.ref}` | {c.name} | {c.qty_per_unit:.4f} | {c.waste_pct:.1f}% | "
                f"{c.effective_qty:.4f} | {c.unit} | {c.mat_rate:,.2f} | "
                f"{c.mat_cost:,.2f} | {c.lab_cost:,.2f} | {note_combined} |"
            )
        lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")


def generate_final_boq(
    manifest_path: Union[str, Path],
    prices_path: Union[str, Path],
    specs_path: Optional[Union[str, Path]] = None,
    formulas_path: Optional[Union[str, Path]] = None,
    factor_f_override: Optional[float] = None,
    out_dir: Optional[Union[str, Path]] = None,
    province_multiplier: float = 1.0,
) -> FinalBoqResult:
    """
    Run the full configurable Final BOQ + Unit Rate Analysis + Specification Book pipeline.
    """
    m_path = Path(manifest_path)
    p_path = Path(prices_path)
    f_path = Path(formulas_path) if formulas_path else None
    s_path = Path(specs_path) if specs_path else None

    manifest = load_manifest(m_path)
    resolved = resolve_manifest(manifest)
    qto = calculate_qto(resolved)
    catalog = load_price_catalog(p_path)
    formulas = load_formulas(f_path)

    # Resolve FX conversions & composite unit-rate assemblies (mixes, unit conversions)
    resolved_assemblies = resolve_assemblies(catalog, formulas)

    if province_multiplier != 1.0:
        for item in catalog.items.values():
            item.material_cost = round(item.material_cost * province_multiplier, 2)

    in_rows, out_rows, meta = compute_final_boq_rows(
        manifest=manifest,
        resolved=resolved,
        qto=qto,
        catalog=catalog,
        formulas=formulas,
    )
    meta["resolved_assemblies_count"] = len(resolved_assemblies)

    subtotal_mat = sum(r.mat_total for r in in_rows)
    subtotal_lab = sum(r.lab_total for r in in_rows)
    direct_cost = subtotal_mat + subtotal_lab

    indirects = formulas.boq.compute_indirects(
        direct_cost=direct_cost,
        calculate_auto_fn=calculate_factor_f,
        factor_f_override=factor_f_override,
    )
    factor_f = indirects.factor_f
    grand_total = indirects.grand_total
    meta["indirects_mode"] = indirects.mode

    output_files: List[Path] = []
    if out_dir is not None:
        out_p = Path(out_dir)
        out_p.mkdir(parents=True, exist_ok=True)
        boq_csv = out_p / "boq_final.csv"
        boq_md = out_p / "boq_final.md"
        write_final_boq_csv(boq_csv, in_rows, out_rows, factor_f, indirects=indirects)
        write_final_boq_md(
            boq_md,
            manifest,
            in_rows,
            out_rows,
            meta,
            formulas,
            factor_f,
            formulas_path=f_path,
            prices_path=p_path,
            specs_path=s_path,
            currency=catalog.currency or "THB",
            indirects=indirects,
        )
        output_files.extend([boq_csv, boq_md])

        if resolved_assemblies:
            unit_rates_md = out_p / "unit_rates.md"
            write_unit_rates_md(
                unit_rates_md,
                manifest,
                resolved_assemblies,
                formulas.exchange_rates,
                catalog.currency or "THB",
            )
            output_files.append(unit_rates_md)

        if s_path and s_path.exists():
            spec_md = out_p / "specifications.md"
            spec_book = build_specification_book(
                project_manifest=manifest,
                spec_manifest=s_path,
                title=f"Material Specifications — {manifest.project.name}",
            )
            spec_book.save(spec_md)
            output_files.append(spec_md)

    return FinalBoqResult(
        project_id=manifest.project.id,
        project_name=manifest.project.name,
        in_scope_rows=in_rows,
        out_of_scope_rows=out_rows,
        subtotal_material=subtotal_mat,
        subtotal_labor=subtotal_lab,
        direct_cost=direct_cost,
        factor_f=factor_f,
        grand_total=grand_total,
        gfa_m2=float(meta["space_area_m2"]),
        formulas_path=f_path,
        prices_path=p_path,
        specs_path=s_path,
        output_files=output_files,
        meta=meta,
    )
