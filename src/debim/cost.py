"""
Cost Estimation Engine for debim.
Maps Quantitative Take-Off (QTO) results against price catalogs (prices.json)
to calculate material & labor costs and export BOQ breakdown to CSV.
"""

import csv
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union
from pydantic import BaseModel, Field

from debim.qto import ProjectQTO, calculate_qto
from debim.resolver import ResolvedDoor, ResolvedWindow, ResolvedMember, ResolvedWall, resolve_manifest
from debim.schema import ProjectManifest, load_manifest
from debim.standards_client import get_material_price, get_unit_cost


class PriceItemStandards(BaseModel):
    masterformat: Optional[str] = None  # e.g. "03 31 00"
    uniformat: Optional[str] = None     # e.g. "B1010"
    unspsc: Optional[str] = None


class PriceItem(BaseModel):
    name: str
    unit: str
    material_cost: float = 0.0
    labor_cost: float = 0.0
    currency: Optional[str] = None  # Defaults to PriceCatalog.currency (e.g. "THB", "USD")
    standards: Optional[PriceItemStandards] = None


class PriceCatalog(BaseModel):
    currency: str = "THB"
    includes: List[str] = Field(default_factory=list)
    items: Dict[str, PriceItem] = Field(default_factory=dict)


def _process_price_includes(
    includes: List[str], base_dir: Path, visited: set, merged_items: Dict[str, dict]
) -> None:
    import yaml

    for pattern in includes:
        is_glob = any(char in pattern for char in ["*", "?", "["])
        if is_glob:
            matching_paths = sorted(base_dir.glob(pattern))
            if not matching_paths:
                raise FileNotFoundError(f"No files matched price include pattern: {pattern}")
        else:
            inc_path = base_dir / pattern
            if not inc_path.exists():
                raise FileNotFoundError(f"Included price file not found: {pattern}")
            matching_paths = [inc_path]

        for inc_path in matching_paths:
            inc_canonical = inc_path.resolve()
            if inc_canonical in visited:
                raise ValueError(f"Circular price include detected: {pattern}")

            sub_visited = set(visited)
            sub_visited.add(inc_canonical)

            with open(inc_canonical, "r", encoding="utf-8") as f:
                content = yaml.safe_load(f) or {}

            if not isinstance(content, dict):
                raise ValueError(
                    f"Invalid content in included price file {inc_path}: expected dictionary"
                )

            sub_items = content.get("items", {}) or {}
            for code, item_data in sub_items.items():
                if code in merged_items:
                    raise ValueError(
                        f"Duplicate item code '{code}' found in price catalog include {inc_path}"
                    )
                merged_items[code] = item_data

            sub_includes = content.get("includes", []) or []
            if sub_includes:
                _process_price_includes(
                    sub_includes, inc_canonical.parent, sub_visited, merged_items
                )


def load_price_catalog(path: Union[str, Path]) -> PriceCatalog:
    """Load price catalog JSON or YAML file, with support for modular includes:."""
    import sys
    import yaml

    if str(path) == "-" or (isinstance(path, Path) and str(path) == "-"):
        content = sys.stdin.read()
        data = yaml.safe_load(content) or {}
        base_dir = Path.cwd()
        visited = set()
    else:
        catalog_path = Path(path)
        if not catalog_path.exists():
            raise FileNotFoundError(f"Price catalog not found: {catalog_path}")

        canonical_path = catalog_path.resolve()
        base_dir = canonical_path.parent
        visited = {canonical_path}

        with open(canonical_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

    if not isinstance(data, dict):
        raise ValueError(f"Price catalog must be a dictionary, got {type(data)}")

    includes = data.get("includes", []) or []
    merged_items = dict(data.get("items", {}) or {})

    if includes:
        _process_price_includes(includes, base_dir, visited, merged_items)

    data["items"] = merged_items
    return PriceCatalog.model_validate(data)


def generate_cost_template(
    manifest: Union[ProjectManifest, Path, str],
    output_path: Optional[Union[Path, str]] = None,
    format: str = "yaml",
    modular: bool = False,
) -> Path:
    """
    Generate a minimal, project-scoped price catalog template by scanning a project manifest
    and QTO requirements.
    """
    import yaml

    if isinstance(manifest, (str, Path)):
        manifest_obj = load_manifest(manifest)
    else:
        manifest_obj = manifest

    qto = calculate_qto(manifest_obj)

    if output_path is None:
        ext = "json" if format.lower() == "json" else "yaml"
        output_path = Path(f"prices.template.{ext}")
    else:
        output_path = Path(output_path)

    required_items: Dict[str, PriceItem] = {}
    item_disciplines: Dict[str, str] = {}

    # 1. Manifest materials
    for m in manifest_obj.materials:
        cost_ref = m.unit_cost_ref or m.id
        if cost_ref not in required_items:
            cat = (m.category or "structure").lower()
            mat_name_lower = (m.name or "").lower()
            if "conc" in cat or "conc" in m.id.lower() or "conc" in mat_name_lower:
                unit = "m3"
                mf, uf = "03 30 00", "B1010"
                disc = "structure"
            elif any(
                k in cat or k in m.id.lower() or k in mat_name_lower
                for k in ("block", "brick", "masonry", "aac", "qcon", "superblock", "cmu")
            ):
                unit = "m2"
                mf, uf = "04 20 00", "C1010"
                disc = "architecture"
            elif "steel" in cat or "metal" in cat:
                unit = "kg"
                mf, uf = "05 12 00", "B10"
                disc = "structure"
            else:
                unit = "m3"
                mf, uf = "03 00 00", "B10"
                disc = cat if cat in ("structure", "architecture", "mep", "finishes", "substructure", "roof") else "structure"

            required_items[cost_ref] = PriceItem(
                name=m.name or m.id,
                unit=unit,
                material_cost=0.0,
                labor_cost=0.0,
                standards=PriceItemStandards(masterformat=mf, uniformat=uf),
            )
            item_disciplines[cost_ref] = disc

    # 2. Formwork
    if qto.total_formwork_area > 0 and "MAT-FORMWORK" not in required_items:
        required_items["MAT-FORMWORK"] = PriceItem(
            name="Timber Formwork",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="03 11 00", uniformat="B1010"),
        )
        item_disciplines["MAT-FORMWORK"] = "structure"

    # 3. Rebars
    for bar_type, wt in qto.total_rebar_by_type.items():
        if wt > 0:
            code = f"MAT-REBAR-{bar_type}"
            if code not in required_items:
                required_items[code] = PriceItem(
                    name=f"Steel Reinforcement Bar {bar_type}",
                    unit="kg",
                    material_cost=0.0,
                    labor_cost=0.0,
                    standards=PriceItemStandards(masterformat="03 21 00", uniformat="B1010"),
                )
                item_disciplines[code] = "structure"

    # 4. Substructure
    if qto.total_excavation_volume > 0 and "EARTH-EXCAVATION" not in required_items:
        required_items["EARTH-EXCAVATION"] = PriceItem(
            name="Earth Excavation for Substructure",
            unit="m3",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="31 23 16", uniformat="A1010"),
        )
        item_disciplines["EARTH-EXCAVATION"] = "substructure"

    if qto.total_cut_volume > 0 and "EARTH-CUT-EXCAVATION" not in required_items:
        required_items["EARTH-CUT-EXCAVATION"] = PriceItem(
            name="Earthworks Cut Excavation",
            unit="m3",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="31 23 16", uniformat="A1010"),
        )
        item_disciplines["EARTH-CUT-EXCAVATION"] = "civil"

    if (qto.total_fill_volume > 0 or qto.total_compacted_fill_volume > 0) and "EARTH-FILL-COMPACTED" not in required_items:
        required_items["EARTH-FILL-COMPACTED"] = PriceItem(
            name="Compacted Earth / Soil Embankment Fill",
            unit="m3",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="31 23 23", uniformat="A1010"),
        )
        item_disciplines["EARTH-FILL-COMPACTED"] = "civil"

    if qto.total_gabion_stone_fill_volume > 0 and "EARTH-GABION-STONE" not in required_items:
        required_items["EARTH-GABION-STONE"] = PriceItem(
            name="Gabion Stone / Rock Fill",
            unit="m3",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="31 37 00", uniformat="C1010"),
        )
        item_disciplines["EARTH-GABION-STONE"] = "civil"

    if qto.total_wire_mesh_cage_area > 0 and "EARTH-WIRE-MESH-CAGE" not in required_items:
        required_items["EARTH-WIRE-MESH-CAGE"] = PriceItem(
            name="Gabion Galvanized Wire Mesh Cage",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="31 37 00", uniformat="C1010"),
        )
        item_disciplines["EARTH-WIRE-MESH-CAGE"] = "civil"

    if qto.total_geotextile_area > 0 and "EARTH-GEOTEXTILE-FABRIC" not in required_items:
        required_items["EARTH-GEOTEXTILE-FABRIC"] = PriceItem(
            name="Geotextile Filter Fabric Layer",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="31 32 19", uniformat="C1010"),
        )
        item_disciplines["EARTH-GEOTEXTILE-FABRIC"] = "civil"

    if qto.total_retaining_wall_concrete_volume > 0 and "RC-RETAINING-WALL" not in required_items:
        required_items["RC-RETAINING-WALL"] = PriceItem(
            name="Reinforced Concrete Retaining Wall",
            unit="m3",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="32 32 00", uniformat="C1010"),
        )
        item_disciplines["RC-RETAINING-WALL"] = "civil"

    if qto.total_road_surface_area > 0 and "ROAD-ASPHALT-PAVEMENT" not in required_items:
        required_items["ROAD-ASPHALT-PAVEMENT"] = PriceItem(
            name="Asphalt Concrete Pavement Surface",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="32 12 16", uniformat="G2020"),
        )
        item_disciplines["ROAD-ASPHALT-PAVEMENT"] = "civil"

    if (qto.total_road_base_volume > 0 or qto.total_road_subbase_volume > 0) and "ROAD-BASE-CRUSHED-ROCK" not in required_items:
        required_items["ROAD-BASE-CRUSHED-ROCK"] = PriceItem(
            name="Crushed Rock Aggregate Base & Subbase",
            unit="m3",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="32 11 23", uniformat="G2020"),
        )
        item_disciplines["ROAD-BASE-CRUSHED-ROCK"] = "civil"

    if qto.total_bridge_concrete_volume > 0 and "BRIDGE-RC-DECK" not in required_items:
        required_items["BRIDGE-RC-DECK"] = PriceItem(
            name="Reinforced Concrete Bridge Structure",
            unit="m3",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="34 70 00", uniformat="G2030"),
        )
        item_disciplines["BRIDGE-RC-DECK"] = "civil"

    if (qto.total_railway_rail_length > 0 or qto.total_railway_rail_weight_kg > 0) and "RAIL-STEEL-TRACK" not in required_items:
        required_items["RAIL-STEEL-TRACK"] = PriceItem(
            name="Steel Railway Rail Track (UIC60/BS110)",
            unit="m",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="34 11 00", uniformat="G2040"),
        )
        item_disciplines["RAIL-STEEL-TRACK"] = "civil"

    if qto.total_railway_sleepers_count > 0 and "RAIL-CONCRETE-SLEEPER" not in required_items:
        required_items["RAIL-CONCRETE-SLEEPER"] = PriceItem(
            name="Prestressed Concrete Railway Sleeper / Tie",
            unit="set",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="34 11 00", uniformat="G2040"),
        )
        item_disciplines["RAIL-CONCRETE-SLEEPER"] = "civil"

    if qto.total_railway_turnouts_count > 0 and "RAIL-TURNOUT-SWITCH" not in required_items:
        required_items["RAIL-TURNOUT-SWITCH"] = PriceItem(
            name="Railway Turnout / Switch Assembly",
            unit="set",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="34 11 00", uniformat="G2040"),
        )
        item_disciplines["RAIL-TURNOUT-SWITCH"] = "civil"

    if qto.total_railway_ballast_volume > 0 and "RAIL-BALLAST-SUBGRADE" not in required_items:
        required_items["RAIL-BALLAST-SUBGRADE"] = PriceItem(
            name="Railway Granite Rock Ballast Prism & Subgrade",
            unit="m3",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="34 11 00", uniformat="G2040"),
        )
        item_disciplines["RAIL-BALLAST-SUBGRADE"] = "civil"

    if qto.total_lean_concrete_volume > 0 and "MAT-LEAN-CONC" not in required_items:
        required_items["MAT-LEAN-CONC"] = PriceItem(
            name="Lean Concrete Bedding (1:3:6)",
            unit="m3",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="03 30 00", uniformat="A1010"),
        )
        item_disciplines["MAT-LEAN-CONC"] = "substructure"

    if qto.total_sand_bedding_volume > 0 and "MAT-SAND-BEDDING" not in required_items:
        required_items["MAT-SAND-BEDDING"] = PriceItem(
            name="Compacted Sand Bedding",
            unit="m3",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="31 23 23", uniformat="A1010"),
        )
        item_disciplines["MAT-SAND-BEDDING"] = "substructure"

    if qto.total_pile_length > 0 and "MAT-PILE-PC" not in required_items:
        required_items["MAT-PILE-PC"] = PriceItem(
            name="Precast Concrete Pile",
            unit="m",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="31 62 00", uniformat="A1020"),
        )
        item_disciplines["MAT-PILE-PC"] = "substructure"

    chip_cnt = qto.total_pile_chipping_count or qto.total_pile_count
    if qto.total_pile_count > 0 or chip_cnt > 0:
        if "MAT-PILE-DRIVE" not in required_items and qto.total_pile_count > 0:
            required_items["MAT-PILE-DRIVE"] = PriceItem(
                name="Pile Driving Service",
                unit="set",
                material_cost=0.0,
                labor_cost=0.0,
                standards=PriceItemStandards(masterformat="31 62 00", uniformat="A1020"),
            )
            item_disciplines["MAT-PILE-DRIVE"] = "substructure"
        if "MAT-PILE-CHIP" not in required_items and "MAT-PILE-CUT" not in required_items and chip_cnt > 0:
            required_items["MAT-PILE-CHIP"] = PriceItem(
                name="Pile Head Chipping / Trimming",
                unit="set",
                material_cost=0.0,
                labor_cost=0.0,
                standards=PriceItemStandards(masterformat="31 62 00", uniformat="A1020"),
            )
            item_disciplines["MAT-PILE-CHIP"] = "substructure"

    # 5. Finishes
    if qto.total_wall_plaster_area > 0 and "FIN-WALL-PLASTER" not in required_items:
        required_items["FIN-WALL-PLASTER"] = PriceItem(
            name="Cement Mortar Wall Plastering",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="09 24 00", uniformat="C2010"),
        )
        item_disciplines["FIN-WALL-PLASTER"] = "finishes"

    if qto.total_wall_paint_interior_area > 0 and "FIN-WALL-PAINT-INT" not in required_items:
        required_items["FIN-WALL-PAINT-INT"] = PriceItem(
            name="Interior Acrylic Wall Paint",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="09 91 23", uniformat="C2010"),
        )
        item_disciplines["FIN-WALL-PAINT-INT"] = "finishes"

    if qto.total_wall_paint_exterior_area > 0 and "FIN-WALL-PAINT-EXT" not in required_items:
        required_items["FIN-WALL-PAINT-EXT"] = PriceItem(
            name="Exterior Weatherproof Wall Paint",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="09 91 13", uniformat="C2010"),
        )
        item_disciplines["FIN-WALL-PAINT-EXT"] = "finishes"

    if qto.total_wall_tile_area > 0 and "FIN-WALL-TILE" not in required_items:
        required_items["FIN-WALL-TILE"] = PriceItem(
            name="Ceramic Wall Tiles",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="09 30 00", uniformat="C2010"),
        )
        item_disciplines["FIN-WALL-TILE"] = "finishes"

    if qto.total_ceiling_gypsum_area > 0 and "FIN-CEIL-GYPSUM" not in required_items:
        required_items["FIN-CEIL-GYPSUM"] = PriceItem(
            name="Gypsum Board Ceiling",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="09 29 00", uniformat="C3010"),
        )
        item_disciplines["FIN-CEIL-GYPSUM"] = "finishes"

    if qto.total_ceiling_tbar_area > 0 and "FIN-CEIL-TBAR" not in required_items:
        required_items["FIN-CEIL-TBAR"] = PriceItem(
            name="Moisture-Resistant T-Bar Ceiling",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="09 51 00", uniformat="C3010"),
        )
        item_disciplines["FIN-CEIL-TBAR"] = "finishes"

    if qto.total_ceiling_eaves_area > 0 and "FIN-CEIL-EAVES" not in required_items:
        required_items["FIN-CEIL-EAVES"] = PriceItem(
            name="Ventilated Eaves Ceiling Panel",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="09 54 00", uniformat="C3010"),
        )
        item_disciplines["FIN-CEIL-EAVES"] = "finishes"

    if qto.total_floor_tile_area > 0 and "FIN-FLOOR-TILE" not in required_items:
        required_items["FIN-FLOOR-TILE"] = PriceItem(
            name="Floor Ceramic / Granito Tiles",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="09 30 00", uniformat="C1010"),
        )
        item_disciplines["FIN-FLOOR-TILE"] = "finishes"

    if qto.total_floor_polish_area > 0 and "FIN-FLOOR-POLISH" not in required_items:
        required_items["FIN-FLOOR-POLISH"] = PriceItem(
            name="Polished Concrete Floor Finish",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="03 35 00", uniformat="C1010"),
        )
        item_disciplines["FIN-FLOOR-POLISH"] = "finishes"

    if qto.total_skirting_length > 0 and "FIN-SKIRTING" not in required_items:
        required_items["FIN-SKIRTING"] = PriceItem(
            name="Wall Skirting Board",
            unit="m",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="09 65 00", uniformat="C1010"),
        )
        item_disciplines["FIN-SKIRTING"] = "finishes"

    # 6. Roof
    if qto.total_roof_steel_weight > 0 and "ROOF-STEEL-TRUSS" not in required_items:
        required_items["ROOF-STEEL-TRUSS"] = PriceItem(
            name="Roof Structural Steel Truss",
            unit="kg",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="05 12 00", uniformat="B1020"),
        )
        item_disciplines["ROOF-STEEL-TRUSS"] = "roof"

    if qto.total_roof_purlin_length > 0 and "MAT-STEEL-ROOF-PURLIN" not in required_items:
        required_items["MAT-STEEL-ROOF-PURLIN"] = PriceItem(
            name="Roof Steel Purlin / Batten",
            unit="m",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="05 40 00", uniformat="B1020"),
        )
        item_disciplines["MAT-STEEL-ROOF-PURLIN"] = "roof"

    if qto.total_roof_rafter_length > 0 and "MAT-STEEL-ROOF-RAFTER" not in required_items:
        required_items["MAT-STEEL-ROOF-RAFTER"] = PriceItem(
            name="Roof Steel Rafter / Truss Member",
            unit="m",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="05 12 00", uniformat="B1020"),
        )
        item_disciplines["MAT-STEEL-ROOF-RAFTER"] = "roof"

    if qto.total_roof_covering_area > 0 and "ROOF-TILE-CONC" not in required_items:
        required_items["ROOF-TILE-CONC"] = PriceItem(
            name="Roof Tile Covering",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="07 31 00", uniformat="B1020"),
        )
        item_disciplines["ROOF-TILE-CONC"] = "roof"

    if (qto.total_roof_ridge_length + qto.total_roof_hip_length) > 0 and "ROOF-RIDGE-CAP" not in required_items:
        required_items["ROOF-RIDGE-CAP"] = PriceItem(
            name="Roof Ridge / Hip Cap Tiles",
            unit="m",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="07 31 00", uniformat="B1020"),
        )
        item_disciplines["ROOF-RIDGE-CAP"] = "roof"

    if qto.total_roof_eaves_length > 0 and "ROOF-FASCIA" not in required_items:
        required_items["ROOF-FASCIA"] = PriceItem(
            name="Fascia Board",
            unit="m",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="06 20 00", uniformat="B1020"),
        )
        item_disciplines["ROOF-FASCIA"] = "roof"

    if qto.total_roof_insulation_area > 0 and "ROOF-INSULATION" not in required_items:
        required_items["ROOF-INSULATION"] = PriceItem(
            name="Roof Thermal Foil Insulation",
            unit="m2",
            material_cost=0.0,
            labor_cost=0.0,
            standards=PriceItemStandards(masterformat="07 21 00", uniformat="B1020"),
        )
        item_disciplines["ROOF-INSULATION"] = "roof"

    # 7. MEP Pipe Lengths by Material & Diameter
    for mat_dia_key, pipe_len in qto.pipe_lengths_by_material_diameter.items():
        if pipe_len > 0:
            parts = mat_dia_key.split(":")
            mat_str = parts[0]
            dia_str = parts[1] if len(parts) > 1 else "0.05"
            try:
                dia_mm = int(round(float(dia_str) * 1000))
            except ValueError:
                dia_mm = 50
            code = f"MEP-PIPE-{mat_str.upper()}-{dia_mm}"
            if code not in required_items:
                required_items[code] = PriceItem(
                    name=f"{mat_str} Pipe Ø {dia_mm}mm",
                    unit="m",
                    material_cost=0.0,
                    labor_cost=0.0,
                    standards=PriceItemStandards(masterformat="22 11 16", uniformat="D20"),
                )
                item_disciplines[code] = "mep"

    # 8. MEP Auto-Generated Fittings
    fitting_specs = [
        (qto.total_elbows_count, "MEP-FITTING-ELBOW", "Pipe Fitting Elbow 90°/45°", "set", "22 11 00", "D20"),
        (qto.total_tees_count, "MEP-FITTING-TEE", "Pipe Fitting Tee", "set", "22 11 00", "D20"),
        (qto.total_reducers_count, "MEP-FITTING-REDUCER", "Pipe Fitting Concentric Reducer", "set", "22 11 00", "D20"),
        (qto.total_wyes_count, "MEP-FITTING-WYE", "Sanitary Pipe Wye 45°", "set", "22 13 00", "D20"),
        (qto.total_junction_boxes_count, "MEP-JUNCTION-BOX", "Electrical Conduit Junction Box", "set", "26 05 33", "D50"),
        (qto.total_cold_water_pipe_length, "MEP-PIPE-COLD", "Cold Water Pipe", "m", "22 11 16", "D20"),
        (qto.total_soil_pipe_length, "MEP-PIPE-SOIL", "Soil Drainage Pipe", "m", "22 13 16", "D20"),
        (qto.total_waste_pipe_length, "MEP-PIPE-WASTE", "Waste Water Pipe", "m", "22 13 16", "D20"),
        (qto.total_vent_pipe_length, "MEP-PIPE-VENT", "Vent Pipe", "m", "22 13 16", "D20"),
        (qto.total_drainage_pipe_length, "MEP-PIPE-DRAIN", "Site Drainage Pipe", "m", "22 13 16", "D20"),
        (qto.total_refrigerant_pipe_length, "MEP-PIPE-REF", "AC Refrigerant Piping", "m", "23 23 00", "D30"),
        (qto.total_condensate_pipe_length, "MEP-PIPE-COND", "AC Condensate Pipe", "m", "23 23 00", "D30"),
        (float(qto.total_pipe_fittings_count), "MEP-PIPE-FITTING", "Pipe Fittings & Valves", "set", "22 11 00", "D20"),
        (qto.total_conduit_length, "MEP-CONDUIT", "Electrical Conduit", "m", "26 05 33", "D50"),
        (float(qto.total_conduit_fittings_count), "MEP-CONDUIT-FITTING", "Conduit Junction Boxes & Fittings", "set", "26 05 33", "D50"),
        (qto.total_duct_length, "MEP-DUCT", "HVAC Air Ductwork", "m", "23 31 00", "D30"),
        (float(qto.total_duct_fittings_count), "MEP-DUCT-FITTING", "Duct Fittings & Dampers", "set", "23 31 00", "D30"),
        (float(qto.total_distribution_boards_count), "MEP-DIST-BOARD", "Electrical Distribution Board", "set", "26 24 16", "D50"),
        (float(qto.total_lighting_fixtures_count), "MEP-LIGHT-FIXTURE", "Lighting Fixture", "set", "26 51 00", "D50"),
        (float(qto.total_switches_count), "MEP-SWITCH", "Wall Switch", "set", "26 27 26", "D50"),
        (float(qto.total_outlets_count), "MEP-OUTLET", "Power Wall Outlet", "set", "26 27 26", "D50"),
        (float(qto.total_sanitary_terminals_count), "SAN-TOILET", "Sanitary Plumbing Fixture", "set", "22 40 00", "D20"),
        (float(qto.total_waste_terminals_count), "PLUMB-FLOORDRAIN", "Drainage Waste Terminal", "set", "22 40 00", "D20"),
        (float(qto.total_air_terminals_count), "MEP-AIR-TERMINAL", "Ventilation Fan / Diffuser", "set", "23 37 13", "D30"),
        (float(qto.total_dampers_count), "MEP-DAMPER", "HVAC Duct Damper", "set", "23 33 00", "D30"),
        (float(qto.total_flow_controllers_count), "MEP-FLOW-CONTROLLER", "VAV / Air Flow Regulation Unit", "set", "23 36 00", "D30"),
        (float(qto.total_unitary_equipment_count), "MEP-HVAC-UNITARY", "Air Conditioner Unit", "set", "23 81 00", "D30"),
        (float(qto.total_penetration_sleeves_count), "MEP-SLEEVE", "MEP Penetration Sleeve & Opening", "set", "22 05 00", "D20"),
    ]
    for amt, code, name, unit, mf, uf in fitting_specs:
        if amt > 0 and code not in required_items:
            required_items[code] = PriceItem(
                name=name,
                unit=unit,
                material_cost=0.0,
                labor_cost=0.0,
                standards=PriceItemStandards(masterformat=mf, uniformat=uf),
            )
            item_disciplines[code] = "mep"

    # Save logic
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if modular:
        modules_dir = output_path.parent / "modules"
        modules_dir.mkdir(parents=True, exist_ok=True)

        disc_groups: Dict[str, Dict[str, dict]] = {}
        for code, item in required_items.items():
            disc = item_disciplines.get(code, "general")
            if disc not in disc_groups:
                disc_groups[disc] = {}
            disc_groups[disc][code] = item.model_dump(exclude_none=True)

        for disc, items_dict in disc_groups.items():
            mod_path = modules_dir / f"{disc}.yaml"
            with open(mod_path, "w", encoding="utf-8") as f:
                yaml.safe_dump({"items": items_dict}, f, allow_unicode=True, sort_keys=False)

        catalog_data = {
            "currency": "THB",
            "includes": ["modules/*.yaml"],
            "items": {},
        }
        with open(output_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(catalog_data, f, allow_unicode=True, sort_keys=False)
    else:
        catalog_dict = {
            "currency": "THB",
            "items": {
                code: item.model_dump(exclude_none=True) for code, item in required_items.items()
            },
        }

        if format.lower() == "json":
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(catalog_dict, f, indent=2, ensure_ascii=False)
        else:
            with open(output_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(catalog_dict, f, allow_unicode=True, sort_keys=False)

    return output_path


# Thai Comptroller General's Department (กรมบัญชีกลาง ว480) Official Building Construction Factor F Table
# Direct Cost (THB) -> Factor F (Interest 6.0%, Advance 0%, Retention 0%, VAT 7%)
FACTOR_F_BUILDING_TABLE: List[Tuple[float, float]] = [
    (500000.0, 1.3073),
    (1000000.0, 1.3045),
    (2000000.0, 1.2982),
    (5000000.0, 1.2858),
    (10000000.0, 1.2726),
    (15000000.0, 1.2584),
    (20000000.0, 1.2483),
    (25000000.0, 1.2389),
    (30000000.0, 1.2298),
    (40000000.0, 1.2185),
    (50000000.0, 1.2087),
    (60000000.0, 1.1996),
    (70000000.0, 1.1908),
    (80000000.0, 1.1824),
    (90000000.0, 1.1743),
    (100000000.0, 1.1666),
    (150000000.0, 1.1542),
    (200000000.0, 1.1432),
    (300000000.0, 1.1325),
    (400000000.0, 1.1221),
    (500000000.0, 1.1120),
]


def calculate_factor_f(direct_cost: float) -> float:
    """
    Calculate official CGD ว480 Factor F for building construction using linear interpolation.
    """
    if direct_cost <= FACTOR_F_BUILDING_TABLE[0][0]:
        return FACTOR_F_BUILDING_TABLE[0][1]
    if direct_cost >= FACTOR_F_BUILDING_TABLE[-1][0]:
        return FACTOR_F_BUILDING_TABLE[-1][1]

    for i in range(len(FACTOR_F_BUILDING_TABLE) - 1):
        c1, f1 = FACTOR_F_BUILDING_TABLE[i]
        c2, f2 = FACTOR_F_BUILDING_TABLE[i + 1]
        if c1 <= direct_cost <= c2:
            t = (direct_cost - c1) / (c2 - c1)
            return round(f1 + t * (f2 - f1), 4)

    return 1.2726


class PR4Item(BaseModel):
    item_no: int
    code: str
    description: str
    unit: str
    quantity: float
    material_unit_cost: float
    material_total_cost: float
    labor_unit_cost: float
    labor_total_cost: float
    total_amount: float
    group_name: str = "กลุ่มงานโครงสร้างอาคาร"


class PR4Sheet(BaseModel):
    title: str = "แบบ ปร.4 - รายการปริมาณงานและราคา"
    project_name: Optional[str] = "โครงการก่อสร้าง"
    items: List[PR4Item] = Field(default_factory=list)
    total_material_cost: float = 0.0
    total_labor_cost: float = 0.0
    total_direct_cost: float = 0.0


class PR4PItem(BaseModel):
    item_no: int
    category: str  # e.g., "เหล็กเส้นเสริมคอนกรีต", "ไม้แบบ"
    bar_type_or_type: str  # e.g., "RB6", "RB9", "DB12", "DB16", "ไม้แบบทั่วไป"
    unit: str
    quantity: float
    unit_material_cost: float
    unit_labor_cost: float
    total_material_cost: float
    total_labor_cost: float
    total_amount: float


class PR4PSheet(BaseModel):
    title: str = "แบบ ปร.4(พ) - แบบสรุปพิกัดตารางเหล็กเสริมและไม้แบบ"
    project_name: Optional[str] = "โครงการก่อสร้าง"
    items: List[PR4PItem] = Field(default_factory=list)
    total_rebar_weight_kg: float = 0.0
    total_formwork_area_m2: float = 0.0
    total_amount: float = 0.0


class PR5GroupSummary(BaseModel):
    group_no: int
    group_name: str
    direct_cost: float
    factor_f: float
    total_construction_cost: float


class PR5Sheet(BaseModel):
    title: str = "แบบ ปร.5 - แบบสรุปค่าก่อสร้าง"
    project_name: Optional[str] = "โครงการก่อสร้าง"
    direct_cost: float = 0.0
    factor_f: float = 1.2726
    total_construction_cost: float = 0.0
    vat_percentage: float = 7.0
    groups: List[PR5GroupSummary] = Field(default_factory=list)


class CostLineItem(BaseModel):
    code: str
    name: str
    unit: str
    quantity: float
    unit_material_cost: float
    unit_labor_cost: float
    total_material_cost: float
    total_labor_cost: float
    total_amount: float
    embodied_carbon_unit: float = 0.0  # kgCO2e per unit
    total_embodied_carbon: float = 0.0 # kgCO2e total


class CostEstimate(BaseModel):
    currency: str = "THB"
    line_items: List[CostLineItem] = Field(default_factory=list)
    total_material_cost: float = 0.0
    total_labor_cost: float = 0.0
    grand_total: float = 0.0
    total_embodied_carbon: float = 0.0

    def generate_pr4(self, project_name: str = "โครงการก่อสร้าง") -> PR4Sheet:
        """Generate Thai standard BOQ Sheet ปร.4 (รายการปริมาณงานและราคา)."""
        pr4_items = []
        for idx, item in enumerate(self.line_items, 1):
            pr4_items.append(
                PR4Item(
                    item_no=idx,
                    code=item.code,
                    description=item.name,
                    unit=item.unit,
                    quantity=item.quantity,
                    material_unit_cost=item.unit_material_cost,
                    material_total_cost=item.total_material_cost,
                    labor_unit_cost=item.unit_labor_cost,
                    labor_total_cost=item.total_labor_cost,
                    total_amount=item.total_amount,
                )
            )

        return PR4Sheet(
            project_name=project_name,
            items=pr4_items,
            total_material_cost=self.total_material_cost,
            total_labor_cost=self.total_labor_cost,
            total_direct_cost=self.grand_total,
        )

    def generate_pr4_p(self, qto: ProjectQTO, catalog: PriceCatalog, project_name: str = "โครงการก่อสร้าง") -> PR4PSheet:
        """Generate Thai standard BOQ Sheet ปร.4(พ) (ตารางเหล็กเสริมและไม้แบบ)."""
        items: List[PR4PItem] = []
        item_no = 1
        tot_amount = 0.0

        # 1. Rebar items
        for bar_type, wt in qto.total_rebar_by_type.items():
            if wt <= 0:
                continue
            code = f"MAT-REBAR-{bar_type}"
            price_item = catalog.items.get(code) or catalog.items.get("MAT-REBAR")
            mat_cost = price_item.material_cost if price_item else 0.0
            lab_cost = price_item.labor_cost if price_item else 0.0

            tot_mat = wt * mat_cost
            tot_lab = wt * lab_cost
            tot_item = tot_mat + tot_lab
            tot_amount += tot_item

            items.append(
                PR4PItem(
                    item_no=item_no,
                    category="เหล็กเส้นเสริมคอนกรีต",
                    bar_type_or_type=bar_type,
                    unit="kg",
                    quantity=wt,
                    unit_material_cost=mat_cost,
                    unit_labor_cost=lab_cost,
                    total_material_cost=tot_mat,
                    total_labor_cost=tot_lab,
                    total_amount=tot_item,
                )
            )
            item_no += 1

        # 2. Formwork item
        if qto.total_formwork_area > 0:
            code = "MAT-FORMWORK"
            price_item = catalog.items.get(code)
            mat_cost = price_item.material_cost if price_item else 0.0
            lab_cost = price_item.labor_cost if price_item else 0.0

            tot_mat = qto.total_formwork_area * mat_cost
            tot_lab = qto.total_formwork_area * lab_cost
            tot_item = tot_mat + tot_lab
            tot_amount += tot_item

            items.append(
                PR4PItem(
                    item_no=item_no,
                    category="ไม้แบบและไม้ค้ำยัน",
                    bar_type_or_type="ไม้แบบหล่อคอนกรีต",
                    unit="m2",
                    quantity=qto.total_formwork_area,
                    unit_material_cost=mat_cost,
                    unit_labor_cost=lab_cost,
                    total_material_cost=tot_mat,
                    total_labor_cost=tot_lab,
                    total_amount=tot_item,
                )
            )

        return PR4PSheet(
            project_name=project_name,
            items=items,
            total_rebar_weight_kg=qto.total_rebar_weight,
            total_formwork_area_m2=qto.total_formwork_area,
            total_amount=tot_amount,
        )

    def generate_pr5(self, project_name: str = "โครงการก่อสร้าง") -> PR5Sheet:
        """Generate Thai standard BOQ Sheet ปร.5 (แบบสรุปค่าก่อสร้าง + Factor F)."""
        factor_f = calculate_factor_f(self.grand_total)
        total_construction = self.grand_total * factor_f

        group_summary = PR5GroupSummary(
            group_no=1,
            group_name="กลุ่มงานอาคาร (Building Works)",
            direct_cost=self.grand_total,
            factor_f=factor_f,
            total_construction_cost=total_construction,
        )

        return PR5Sheet(
            project_name=project_name,
            direct_cost=self.grand_total,
            factor_f=factor_f,
            total_construction_cost=total_construction,
            groups=[group_summary],
        )

    def export_csv(self, filepath: Union[str, Path]) -> Path:
        """Export cost estimate breakdown to CSV file."""
        csv_path = Path(filepath)
        csv_path.parent.mkdir(parents=True, exist_ok=True)

        fieldnames = [
            "Item Code",
            "Description",
            "Unit",
            "Quantity",
            "Unit Material Cost",
            "Unit Labor Cost",
            "Total Material Cost",
            "Total Labor Cost",
            "Total Amount",
        ]

        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(fieldnames)

            for item in self.line_items:
                writer.writerow(
                    [
                        item.code,
                        item.name,
                        item.unit,
                        f"{item.quantity:.3f}",
                        f"{item.unit_material_cost:.2f}",
                        f"{item.unit_labor_cost:.2f}",
                        f"{item.total_material_cost:.2f}",
                        f"{item.total_labor_cost:.2f}",
                        f"{item.total_amount:.2f}",
                    ]
                )

            # Summary / Total row
            writer.writerow(
                [
                    "TOTAL",
                    "Project Grand Total",
                    "",
                    "",
                    "",
                    "",
                    f"{self.total_material_cost:.2f}",
                    f"{self.total_labor_cost:.2f}",
                    f"{self.grand_total:.2f}",
                ]
            )

        return csv_path


def estimate_cost(
    qto: ProjectQTO,
    catalog: PriceCatalog,
    manifest: Optional[ProjectManifest] = None,
    use_standards: bool = False,
    jurisdiction: str = "th",
) -> CostEstimate:
    """
    Calculate cost estimate by matching QTO quantities with price catalog.
    When use_standards=True, populates unit prices and calculates embodied carbon metrics from debim-standards catalog.
    """
    quantities_by_code: Dict[str, float] = {}

    # 1. Map element materials
    if manifest:
        resolved = resolve_manifest(manifest)
        material_ref_map = {m.id: (m.unit_cost_ref or m.id) for m in manifest.materials}

        for resolved_elem in resolved.elements:
            eqto = qto.get_element(resolved_elem.tag)
            if not eqto:
                continue

            if eqto.wall_layers:
                for w_layer in eqto.wall_layers:
                    cost_ref = (
                        w_layer.unit_cost_ref
                        or material_ref_map.get(w_layer.material)
                        or w_layer.material
                    )
                    if cost_ref and cost_ref in catalog.items:
                        p_item = catalog.items[cost_ref]
                        u = p_item.unit.lower()
                        if u in ("m3", "cubic_meter"):
                            l_qty = w_layer.volume
                        elif u in ("m2", "square_meter"):
                            l_qty = w_layer.area
                        else:
                            l_qty = 1.0
                        quantities_by_code[cost_ref] = quantities_by_code.get(cost_ref, 0.0) + l_qty
                continue

            if not eqto.material:
                continue

            cost_ref = material_ref_map.get(eqto.material)
            if not cost_ref or cost_ref not in catalog.items:
                continue

            price_item = catalog.items[cost_ref]
            unit = price_item.unit.lower()

            if unit in ("m3", "cubic_meter"):
                if eqto.earthworks:
                    qty = eqto.earthworks.volume
                else:
                    qty = eqto.concrete_volume
            elif unit in ("m2", "square_meter"):
                if eqto.roof:
                    qty = eqto.roof.sloped_area
                elif eqto.covering:
                    qty = eqto.covering.area
                elif isinstance(resolved_elem, (ResolvedDoor, ResolvedWindow)):
                    qty = resolved_elem.width * resolved_elem.height
                elif eqto.mep and eqto.mep.width > 0 and eqto.mep.height > 0 and eqto.mep.system_type in ("DOOR", "WINDOW"):
                    qty = eqto.mep.width * eqto.mep.height
                # For wall, net surface area = wall_masonry_area or volume / thickness
                elif isinstance(resolved_elem, ResolvedWall):
                    if eqto.wall_masonry_area > 0:
                        qty = eqto.wall_masonry_area
                    elif eqto.wall_finishes and eqto.wall_finishes.net_area_one_side > 0:
                        qty = eqto.wall_finishes.net_area_one_side
                    elif resolved_elem.thickness > 0 and eqto.concrete_volume > 0:
                        qty = eqto.concrete_volume / resolved_elem.thickness
                    else:
                        opening_area = sum(c.width * c.height for c in resolved_elem.children)
                        qty = max(0.0, (resolved_elem.height * resolved_elem.length) - opening_area)
                elif hasattr(resolved_elem, "thickness") and resolved_elem.thickness > 0:
                    qty = eqto.concrete_volume / resolved_elem.thickness
                else:
                    qty = eqto.formwork_area
            elif unit in ("kg", "kilogram"):
                if eqto.roof:
                    qty = eqto.roof.structural_steel_weight
                else:
                    qty = eqto.total_rebar_weight
            elif unit in ("m", "meter", "linear_meter"):
                if eqto.mep:
                    qty = eqto.mep.length
                elif eqto.covering:
                    qty = eqto.covering.length
                else:
                    qty = 1.0
            elif unit in ("set", "item", "ea", "ชุด", "จุด", "ตัว"):
                if eqto.mep:
                    qty = float(eqto.mep.count)
                else:
                    qty = 1.0
            else:
                qty = 1.0

            quantities_by_code[cost_ref] = (
                quantities_by_code.get(cost_ref, 0.0) + qty
            )

    # 2. Map formwork
    formwork_code: Optional[str] = None
    if "MAT-FORMWORK" in catalog.items:
        formwork_code = "MAT-FORMWORK"
    else:
        for code, item in catalog.items.items():
            if "formwork" in item.name.lower() or "formwork" in code.lower():
                formwork_code = code
                break

    if formwork_code and qto.total_formwork_area > 0:
        quantities_by_code[formwork_code] = (
            quantities_by_code.get(formwork_code, 0.0) + qto.total_formwork_area
        )

    # 3. Map rebar
    for bar_type, wt in qto.total_rebar_by_type.items():
        if wt <= 0:
            continue
        exact_code = f"MAT-REBAR-{bar_type}"
        if exact_code in catalog.items:
            rebar_code = exact_code
        else:
            # Fall back to any rebar item code
            rebar_code = None
            for code, item in catalog.items.items():
                if "rebar" in code.lower() or "rebar" in item.name.lower() or item.unit.lower() == "kg":
                    rebar_code = code
                    break
        if rebar_code:
            quantities_by_code[rebar_code] = (
                quantities_by_code.get(rebar_code, 0.0) + wt
            )

    # 4. Map substructure items (Lean concrete, Sand, Piles)
    if qto.total_lean_concrete_volume > 0:
        for code, item in catalog.items.items():
            if "lean" in code.lower() or "lean" in item.name.lower():
                quantities_by_code[code] = (
                    quantities_by_code.get(code, 0.0) + qto.total_lean_concrete_volume
                )
                break

    if qto.total_sand_bedding_volume > 0:
        for code, item in catalog.items.items():
            if "sand" in code.lower() or "sand" in item.name.lower():
                quantities_by_code[code] = (
                    quantities_by_code.get(code, 0.0) + qto.total_sand_bedding_volume
                )
                break

    if qto.total_pile_length > 0:
        has_mapped_pile = any(
            "pile" in c.lower()
            and "drive" not in c.lower()
            and "cut" not in c.lower()
            and "chip" not in c.lower()
            for c in quantities_by_code.keys()
        )
        if not has_mapped_pile:
            for code, item in catalog.items.items():
                if "pile" in code.lower() or "เข็ม" in item.name or "pile" in item.name.lower():
                    if "drive" not in code.lower() and "cut" not in code.lower() and "chip" not in code.lower() and "ตอก" not in item.name and "ตัด" not in item.name:
                        quantities_by_code[code] = (
                            quantities_by_code.get(code, 0.0) + qto.total_pile_length
                        )
                        break

    if qto.total_pile_count > 0:
        for code, item in catalog.items.items():
            if "drive" in code.lower() or "ตอก" in item.name or "กด" in item.name:
                quantities_by_code[code] = (
                    quantities_by_code.get(code, 0.0) + qto.total_pile_count
                )
                break

    chip_count = qto.total_pile_chipping_count or qto.total_pile_count
    if chip_count > 0:
        for code, item in catalog.items.items():
            if "chip" in code.lower() or "cut" in code.lower() or "ตัด" in item.name or "สกัด" in item.name:
                quantities_by_code[code] = (
                    quantities_by_code.get(code, 0.0) + chip_count
                )
                break

    # 5. Map wall finishes (Plaster, Interior Paint, Exterior Paint, Wall Tiles)
    if qto.total_wall_plaster_area > 0:
        for code, item in catalog.items.items():
            if "plaster" in code.lower() or "ฉาบ" in item.name or "plaster" in item.name.lower():
                quantities_by_code[code] = (
                    quantities_by_code.get(code, 0.0) + qto.total_wall_plaster_area
                )
                break

    if qto.total_wall_paint_interior_area > 0:
        for code, item in catalog.items.items():
            if "paint-int" in code.lower() or "ทาสีภายใน" in item.name or ("paint" in code.lower() and "int" in code.lower()):
                quantities_by_code[code] = (
                    quantities_by_code.get(code, 0.0) + qto.total_wall_paint_interior_area
                )
                break

    if qto.total_wall_paint_exterior_area > 0:
        for code, item in catalog.items.items():
            if "paint-ext" in code.lower() or "ทาสีภายนอก" in item.name or ("paint" in code.lower() and "ext" in code.lower()):
                quantities_by_code[code] = (
                    quantities_by_code.get(code, 0.0) + qto.total_wall_paint_exterior_area
                )
                break

    # If general paint is present in catalog without int/ext distinction:
    total_paint = qto.total_wall_paint_interior_area + qto.total_wall_paint_exterior_area
    if total_paint > 0:
        has_matched_paint = any("paint" in c.lower() for c in quantities_by_code.keys())
        if not has_matched_paint:
            for code, item in catalog.items.items():
                if "paint" in code.lower() or "ทาสี" in item.name:
                    quantities_by_code[code] = (
                        quantities_by_code.get(code, 0.0) + total_paint
                    )
                    break

    if qto.total_wall_tile_area > 0:
        has_mapped_wall_tile = any(
            "wall-tile" in c.lower() or ("tile" in c.lower() and "30x60" in c.lower())
            for c in quantities_by_code.keys()
        )
        if not has_mapped_wall_tile:
            # Prefer explicit wall tile items before generic tile items (never dump onto roof/floor tile)
            wall_tile_code = None
            for code, item in catalog.items.items():
                c_low = code.lower()
                if "roof" in c_low or "floor" in c_low or "60x60" in c_low:
                    continue
                if "wall-tile" in c_low or "กระเบื้องผนัง" in item.name or "กระเบื้องบุผนัง" in item.name:
                    wall_tile_code = code
                    break
            if not wall_tile_code:
                for code, item in catalog.items.items():
                    c_low = code.lower()
                    if "roof" in c_low or "floor" in c_low or "60x60" in c_low:
                        continue
                    if "tile" in c_low or "กระเบื้อง" in item.name:
                        wall_tile_code = code
                        break
            if wall_tile_code and wall_tile_code not in quantities_by_code:
                quantities_by_code[wall_tile_code] = (
                    quantities_by_code.get(wall_tile_code, 0.0) + qto.total_wall_tile_area
                )

    # 6. Map roof items (Structural steel truss, Roof tiles, Ridge/Hip caps, Fascia, Insulation, Purlins, Rafters)
    if qto.total_roof_purlin_length > 0:
        for code, item in catalog.items.items():
            is_purlin = (
                "purlin" in code.lower()
                or "batten" in code.lower()
                or ("แป" in item.name and "แปรรูป" not in item.name and "แปลน" not in item.name)
            )
            if is_purlin:
                qty = qto.total_roof_purlin_length if item.unit.lower() in ("m", "meter", "linear_meter") else sum(eq.roof.purlin_weight for eq in qto.elements if eq.roof)
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qty
                break

    if qto.total_roof_rafter_length > 0:
        for code, item in catalog.items.items():
            if "rafter" in code.lower() or "จันทัน" in item.name:
                qty = qto.total_roof_rafter_length if item.unit.lower() in ("m", "meter", "linear_meter") else sum(eq.roof.rafter_weight for eq in qto.elements if eq.roof)
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qty
                break

    if qto.total_roof_steel_weight > 0:
        has_steel = any("steel" in c.lower() or "truss" in c.lower() or "purlin" in c.lower() or "rafter" in c.lower() for c in quantities_by_code.keys())
        if not has_steel:
            for code, item in catalog.items.items():
                if "steel" in code.lower() or "โครงเหล็ก" in item.name or "truss" in code.lower():
                    quantities_by_code[code] = (
                        quantities_by_code.get(code, 0.0) + qto.total_roof_steel_weight
                    )
                    break

    if qto.total_roof_covering_area > 0:
        has_roof_tile = any("roof-tile" in c.lower() for c in quantities_by_code.keys())
        if not has_roof_tile:
            for code, item in catalog.items.items():
                if "roof-tile" in code.lower() or "กระเบื้องหลังคา" in item.name or "กระเบื้องมุงหลังคา" in item.name or ("roof" in code.lower() and "tile" in code.lower()):
                    quantities_by_code[code] = (
                        quantities_by_code.get(code, 0.0) + qto.total_roof_covering_area
                    )
                    break

    total_ridge_hip = qto.total_roof_ridge_length + qto.total_roof_hip_length
    if total_ridge_hip > 0:
        for code, item in catalog.items.items():
            if "ridge" in code.lower() or "ครอบสันหลังคา" in item.name or "ครอบตะเข้" in item.name:
                quantities_by_code[code] = (
                    quantities_by_code.get(code, 0.0) + total_ridge_hip
                )
                break

    if qto.total_roof_eaves_length > 0:
        for code, item in catalog.items.items():
            if "fascia" in code.lower() or "เชิงชาย" in item.name:
                quantities_by_code[code] = (
                    quantities_by_code.get(code, 0.0) + qto.total_roof_eaves_length
                )
                break

    if qto.total_roof_insulation_area > 0:
        for code, item in catalog.items.items():
            if "insul" in code.lower() or "สะท้อนความร้อน" in item.name or "ฉนวน" in item.name:
                quantities_by_code[code] = (
                    quantities_by_code.get(code, 0.0) + qto.total_roof_insulation_area
                )
                break

    # 7. Map MEP Pipe Lengths & Auto-Generated Fittings
    # 7.1 Categorized pipe lengths by material & nominal diameter
    for mat_dia_key, pipe_len in qto.pipe_lengths_by_material_diameter.items():
        if pipe_len <= 0:
            continue
        parts = mat_dia_key.split(":")
        mat_str = parts[0].upper()
        dia_str = parts[1] if len(parts) > 1 else "0.05"
        try:
            dia_mm = int(round(float(dia_str) * 1000))
        except ValueError:
            dia_mm = 50

        cand_codes = [
            f"MEP-PIPE-{mat_str}-{dia_mm}",
            f"MEP-PIPE-{mat_str}-{dia_str}",
            f"MEP-PIPE-{mat_str}",
        ]
        matched_code = None
        for cand in cand_codes:
            if cand in catalog.items:
                matched_code = cand
                break
        if not matched_code:
            for c_code, c_item in catalog.items.items():
                if mat_str.lower() in c_code.lower() or mat_str.lower() in c_item.name.lower():
                    if str(dia_mm) in c_code or str(dia_mm) in c_item.name or dia_str in c_code or dia_str in c_item.name:
                        matched_code = c_code
                        break

        if matched_code:
            quantities_by_code[matched_code] = quantities_by_code.get(matched_code, 0.0) + pipe_len

    # 7.2 Specific fitting counts (Elbows, Tees, Reducers, Wyes, Junction Boxes)
    fitting_mapping = [
        (qto.total_elbows_count, ["mep-fitting-elbow", "elbow", "ข้องอ"]),
        (qto.total_tees_count, ["mep-fitting-tee", "tee", "สามทาง"]),
        (qto.total_reducers_count, ["mep-fitting-reducer", "reducer", "ข้อลด"]),
        (qto.total_wyes_count, ["mep-fitting-wye", "wye", "วาย"]),
        (qto.total_junction_boxes_count, ["mep-junction-box", "junction-box", "junction_box", "กล่องพักสาย"]),
    ]
    for fit_count, keywords in fitting_mapping:
        if fit_count <= 0:
            continue
        matched_code = None
        for kw in keywords:
            if kw.upper() in catalog.items:
                matched_code = kw.upper()
                break
        if not matched_code:
            for c_code, c_item in catalog.items.items():
                if any(kw in c_code.lower() or kw in c_item.name.lower() for kw in keywords):
                    matched_code = c_code
                    break
        if matched_code:
            quantities_by_code[matched_code] = quantities_by_code.get(matched_code, 0.0) + float(fit_count)

    # 7.3 General MEP system totals fallback
    mep_maps = [
        (qto.total_cold_water_pipe_length, ["pipe-cold", "pipe-water", "ppr", "ท่อน้ำดี"]),
        (qto.total_soil_pipe_length, ["pipe-soil", "ท่อโสโครก", "pvc-soil"]),
        (qto.total_waste_pipe_length, ["pipe-waste", "ท่อน้ำทิ้ง", "pvc-waste"]),
        (qto.total_vent_pipe_length, ["pipe-vent", "ท่อระบายอากาศ", "pvc-vent"]),
        (qto.total_drainage_pipe_length, ["pipe-drain", "ท่อระบายน้ำ"]),
        (qto.total_refrigerant_pipe_length, ["refrigerant", "pipe-ref", "ท่อน้ำยาแอร์", "ท่อน้ำยา"]),
        (qto.total_condensate_pipe_length, ["condensate", "pipe-drain-ac", "ท่อน้ำทิ้งแอร์"]),
        (float(qto.total_pipe_fittings_count), ["pipe-fitting", "ข้อต่อท่อ"]),
        (qto.total_conduit_length, ["conduit", "ท่อร้อยสายไฟ"]),
        (float(qto.total_conduit_fittings_count), ["conduit-fitting", "กล่องพักสาย", "อุปกรณ์ร้อยสาย"]),
        (qto.total_duct_length, ["duct", "ท่อลม", "ท่อระบาย"]),
        (float(qto.total_duct_fittings_count), ["duct-fitting", "ข้อต่อท่อลม"]),
        (float(qto.total_penetration_sleeves_count), ["sleeve", "penetration", "ปลอกท่อ", "ช่องเจาะ"]),
    ]
    for amount, keywords in mep_maps:
        if amount > 0:
            for code, item in catalog.items.items():
                if any(kw in code.lower() or kw in item.name.lower() for kw in keywords):
                    if code not in quantities_by_code:
                        quantities_by_code[code] = (
                            quantities_by_code.get(code, 0.0) + amount
                        )
                        break

    # Itemized mapping for individual terminal/HVAC elements against catalog items
    for eqto in qto.elements:
        if not eqto.mep or eqto.mep.count <= 0:
            continue
        code_candidates = []
        if eqto.element_class == "IfcAirTerminal":
            tt = eqto.mep.fixture_type.upper() if eqto.mep.fixture_type else ""
            code_candidates = ["HVAC-DIFFUSER-600X600", "MEP-AIR-TERMINAL", "HVAC-DIFFUSER", "HVAC-GRILLE"]
        elif eqto.element_class == "IfcDamper":
            tt = eqto.mep.fixture_type.upper() if eqto.mep.fixture_type else ""
            if "FIRE" in tt:
                code_candidates = ["HVAC-FIRE-DAMPER", "MEP-DAMPER", "HVAC-DAMPER"]
            else:
                code_candidates = ["HVAC-VOLUME-DAMPER", "MEP-DAMPER", "HVAC-DAMPER"]
        elif eqto.element_class == "IfcFlowController":
            code_candidates = ["HVAC-VAV-UNIT", "MEP-FLOW-CONTROLLER", "HVAC-VAV"]
        elif eqto.element_class == "IfcSanitaryTerminal":
            tt = eqto.mep.fixture_type.upper() if eqto.mep.fixture_type else ""
            if "CLOSET" in tt or "TOILET" in tt:
                code_candidates = ["SAN-TOILET", "SAN-WC", "MEP-SANITARY-FIXTURE"]
            elif "BASIN" in tt or "LAVATORY" in tt:
                code_candidates = ["SAN-BASIN", "SAN-LAVATORY", "MEP-SANITARY-FIXTURE"]
            elif "URINAL" in tt:
                code_candidates = ["SAN-URINAL", "MEP-SANITARY-FIXTURE"]
            elif "SHOWER" in tt:
                code_candidates = ["SAN-SHOWER", "MEP-SANITARY-FIXTURE"]
            elif "BATH" in tt:
                code_candidates = ["SAN-BATH", "MEP-SANITARY-FIXTURE"]
            elif "SINK" in tt:
                code_candidates = ["SAN-SINK", "MEP-SANITARY-FIXTURE"]
            else:
                code_candidates = ["MEP-SANITARY-FIXTURE"]
        elif eqto.element_class == "IfcWasteTerminal":
            tt = eqto.mep.fixture_type.upper() if eqto.mep.fixture_type else ""
            if "GREASE" in tt or "INTERCEPTOR" in tt:
                code_candidates = ["PLUMB-GREASETRAP", "PLUMB-FLOORDRAIN"]
            elif "DRAIN" in tt or "TRAP" in tt or "GULLY" in tt or "SUMP" in tt:
                code_candidates = ["PLUMB-FLOORDRAIN", "PLUMB-DRAIN"]
            else:
                code_candidates = ["PLUMB-FLOORDRAIN"]

        matched_code = None
        for cand in code_candidates:
            if cand in catalog.items:
                matched_code = cand
                break
        if not matched_code and code_candidates:
            # Fallback search by keyword in item codes
            for code in catalog.items:
                if any(cand.lower() in code.lower() for cand in code_candidates):
                    matched_code = code
                    break

        if matched_code:
            quantities_by_code[matched_code] = quantities_by_code.get(matched_code, 0.0) + float(eqto.mep.count)
        # Check direct match for element_class or tag in catalog.items
        if eqto.element_class in catalog.items:
            quantities_by_code[eqto.element_class] = quantities_by_code.get(eqto.element_class, 0.0) + (float(eqto.mep.count) if eqto.mep else 1.0)
        elif eqto.tag in catalog.items:
            quantities_by_code[eqto.tag] = quantities_by_code.get(eqto.tag, 0.0) + (float(eqto.mep.count) if eqto.mep else 1.0)

    # 8. Map Earth excavation & Earthworks cut/fill
    if qto.total_excavation_volume > 0:
        has_excav = any("excav" in c.lower() or "ขุด" in c.lower() for c in quantities_by_code.keys())
        if not has_excav:
            for code, item in catalog.items.items():
                if "excav" in code.lower() or "ขุด" in item.name:
                    quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_excavation_volume
                    break

    if qto.total_cut_volume > 0:
        for code, item in catalog.items.items():
            if "cut" in code.lower() or "earth-cut" in code.lower() or "ขุดดิน" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_cut_volume
                break

    fill_qty = qto.total_compacted_fill_volume or qto.total_fill_volume
    if fill_qty > 0:
        for code, item in catalog.items.items():
            if "fill" in code.lower() or "earth-fill" in code.lower() or "ถมดิน" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + fill_qty
                break

    if qto.total_gabion_stone_fill_volume > 0:
        for code, item in catalog.items.items():
            if "gabion-stone" in code.lower() or "earth-gabion-stone" in code.lower() or "หินกล่อง" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_gabion_stone_fill_volume
                break

    if qto.total_wire_mesh_cage_area > 0:
        for code, item in catalog.items.items():
            if "wire-mesh-cage" in code.lower() or "earth-wire-mesh-cage" in code.lower() or "ตาข่ายกล่อง" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_wire_mesh_cage_area
                break

    if qto.total_geotextile_area > 0:
        for code, item in catalog.items.items():
            if "geotextile" in code.lower() or "earth-geotextile" in code.lower() or "แผ่นใยสังเคราะห์" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_geotextile_area
                break

    if qto.total_retaining_wall_concrete_volume > 0:
        for code, item in catalog.items.items():
            if "retaining" in code.lower() or "retaining-wall" in code.lower() or "กำแพงกันดิน" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_retaining_wall_concrete_volume
                break

    if qto.total_road_surface_area > 0:
        for code, item in catalog.items.items():
            if "road-asphalt" in code.lower() or "asphalt" in code.lower() or "ลาดยาง" in item.name or "แอสฟัลต์" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_road_surface_area
                break

    road_base_qty = qto.total_road_base_volume + qto.total_road_subbase_volume
    if road_base_qty > 0:
        for code, item in catalog.items.items():
            if "road-base" in code.lower() or "crushed-rock" in code.lower() or "หินคลุก" in item.name or "ลูกรัง" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + road_base_qty
                break

    if qto.total_bridge_concrete_volume > 0:
        for code, item in catalog.items.items():
            if "bridge" in code.lower() or "bridge-rc" in code.lower() or "สะพาน" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_bridge_concrete_volume
                break

    if qto.total_railway_rail_length > 0 or qto.total_railway_rail_weight_kg > 0:
        for code, item in catalog.items.items():
            if "rail-steel" in code.lower() or "rail-track" in code.lower() or "รางรถไฟ" in item.name:
                qty = qto.total_railway_rail_weight_kg if item.unit.lower() in ("kg", "kilogram") else qto.total_railway_rail_length
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qty
                break

    if qto.total_railway_sleepers_count > 0:
        for code, item in catalog.items.items():
            if "sleeper" in code.lower() or "หมอนรถไฟ" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_railway_sleepers_count
                break

    if qto.total_railway_turnouts_count > 0:
        for code, item in catalog.items.items():
            if "turnout" in code.lower() or "ประแจสับ" in item.name or "switch" in code.lower():
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_railway_turnouts_count
                break

    if qto.total_railway_ballast_volume > 0:
        for code, item in catalog.items.items():
            if "ballast" in code.lower() or "หินโรยทาง" in item.name:
                quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_railway_ballast_volume
                break

    # 9. Map Ceilings (Gypsum, T-Bar, Eaves) if not already mapped via material ref
    if qto.total_ceiling_gypsum_area > 0:
        has_gyp = any("ceil-gypsum" in c.lower() or "gypsum" in c.lower() for c in quantities_by_code.keys())
        if not has_gyp:
            for code, item in catalog.items.items():
                if "ceil-gypsum" in code.lower() or "ยิปซั่ม" in item.name:
                    quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_ceiling_gypsum_area
                    break

    if qto.total_ceiling_tbar_area > 0:
        has_tbar = any("ceil-tbar" in c.lower() or "tbar" in c.lower() for c in quantities_by_code.keys())
        if not has_tbar:
            for code, item in catalog.items.items():
                if "ceil-tbar" in code.lower() or "tbar" in code.lower() or "ทีบาร์" in item.name:
                    quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_ceiling_tbar_area
                    break

    if qto.total_ceiling_eaves_area > 0:
        has_eaves = any("ceil-eaves" in c.lower() or "eaves" in c.lower() for c in quantities_by_code.keys())
        if not has_eaves:
            for code, item in catalog.items.items():
                if "ceil-eaves" in code.lower() or "ชายคาระบาย" in item.name or ("ระบาย" in item.name and "ฝ้า" in item.name):
                    quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_ceiling_eaves_area
                    break

    # 10. Map Floor finishes (Tile, Polished concrete, Skirting)
    if qto.total_floor_tile_area > 0:
        has_floor_tile = any("tile-floor" in c.lower() for c in quantities_by_code.keys())
        if not has_floor_tile:
            for code, item in catalog.items.items():
                if "tile-floor" in code.lower() or "กระเบื้องพื้น" in item.name or ("tile" in code.lower() and "floor" in item.name.lower()):
                    quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_floor_tile_area
                    break

    if qto.total_floor_polish_area > 0:
        has_polish = any("conc-polish" in c.lower() or "polish" in c.lower() for c in quantities_by_code.keys())
        if not has_polish:
            for code, item in catalog.items.items():
                if "conc-polish" in code.lower() or "polish" in code.lower() or "ขัดเรียบ" in item.name or "ขัดมัน" in item.name:
                    quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_floor_polish_area
                    break

    if qto.total_skirting_length > 0:
        has_skirt = any("skirting" in c.lower() for c in quantities_by_code.keys())
        if not has_skirt:
            for code, item in catalog.items.items():
                if "skirting" in code.lower() or "บัวเชิง" in item.name:
                    quantities_by_code[code] = quantities_by_code.get(code, 0.0) + qto.total_skirting_length
                    break

    # Build line items
    line_items: List[CostLineItem] = []
    tot_mat_cost = 0.0
    tot_lab_cost = 0.0
    tot_carbon = 0.0

    for code, item in catalog.items.items():
        qty = quantities_by_code.get(code, 0.0)
        if qty <= 0:
            continue

        std_cost = get_unit_cost(code, jurisdiction=jurisdiction)
        std = get_material_price(code)
        if use_standards and std_cost:
            mat_unit_cost = std_cost.get("material_cost", 0.0) if std_cost.get("material_cost", 0.0) > 0 else item.material_cost
            lab_unit_cost = std_cost.get("labor_cost", 0.0) if std_cost.get("labor_cost", 0.0) > 0 else item.labor_cost
            carbon_unit = std_cost.get("embodied_carbon", 0.0)
        elif use_standards and std:
            s_mat = std.get("material_cost", 0.0) if isinstance(std, dict) else getattr(std, "material_cost", 0.0)
            s_lab = std.get("labor_cost", 0.0) if isinstance(std, dict) else getattr(std, "labor_cost", 0.0)
            s_carb = std.get("embodied_carbon", 0.0) if isinstance(std, dict) else getattr(std, "embodied_carbon", 0.0)
            mat_unit_cost = s_mat if s_mat > 0 else item.material_cost
            lab_unit_cost = s_lab if s_lab > 0 else item.labor_cost
            carbon_unit = s_carb
        else:
            mat_unit_cost = item.material_cost
            lab_unit_cost = item.labor_cost
            if std_cost:
                carbon_unit = std_cost.get("embodied_carbon", 0.0)
            elif std:
                carbon_unit = std.get("embodied_carbon", 0.0) if isinstance(std, dict) else getattr(std, "embodied_carbon", 0.0)
            else:
                carbon_unit = 0.0

        mat_cost = qty * mat_unit_cost
        lab_cost = qty * lab_unit_cost
        tot_amount = mat_cost + lab_cost
        item_carbon = qty * carbon_unit

        tot_mat_cost += mat_cost
        tot_lab_cost += lab_cost
        tot_carbon += item_carbon

        line_items.append(
            CostLineItem(
                code=code,
                name=item.name,
                unit=item.unit,
                quantity=qty,
                unit_material_cost=mat_unit_cost,
                unit_labor_cost=lab_unit_cost,
                total_material_cost=mat_cost,
                total_labor_cost=lab_cost,
                total_amount=tot_amount,
                embodied_carbon_unit=carbon_unit,
                total_embodied_carbon=item_carbon,
            )
        )

    grand_total = tot_mat_cost + tot_lab_cost

    return CostEstimate(
        currency=catalog.currency,
        line_items=line_items,
        total_material_cost=tot_mat_cost,
        total_labor_cost=tot_lab_cost,
        grand_total=grand_total,
        total_embodied_carbon=tot_carbon,
    )
