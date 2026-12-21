#!/usr/bin/env python3
"""
Generate a DXF Class Gallery `.debim` manifest covering all 8 Rendering Archetypes:
  1. Linear / Extruded      (IfcWall, IfcBeam, IfcMember, IfcRailing)
  2. Polygon / Slab         (IfcSlab, IfcRoof, IfcSpace, IfcCovering)
  3. Vertical / Column      (IfcColumn, IfcFooting, IfcPile)
  4. Curved / Arc           (Curved IfcWall arc, Spiral IfcStair)
  5. Hosted Opening         (IfcDoor single/double/sliding, IfcWindow)
  6. Block / Symbol         (IfcSanitaryTerminal, IfcFurniture, IfcLightFixture, IfcOutlet)
  7. Pipe / Duct / Routing  (IfcPipeSegment, IfcDuctSegment, IfcCableCarrierSegment)
  8. Mesh / Proxy Fallback  (IfcBuildingElementProxy, IfcRamp, IfcCurtainWall)

Usage:
    python scripts/generate_dxf_class_gallery.py
    python scripts/generate_dxf_class_gallery.py -o examples/dxf_class_gallery/project.debim
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Dict, List

import yaml

CELL_W = 6.0
CELL_H = 6.0
COLS = 4
ROWS = 8


def build_gallery_manifest() -> Dict[str, Any]:
    """Build a deterministic Class Gallery manifest arranged on a labeled 4x8 grid."""
    axes_x: Dict[str, float] = {f"X{i}": round(i * CELL_W, 2) for i in range(COLS + 1)}
    axes_y: Dict[str, float] = {f"Y{j}": round(j * CELL_H, 2) for j in range(ROWS + 1)}

    materials: List[Dict[str, Any]] = [
        {"id": "CONCRETE_C30", "name": "Concrete C30/35", "category": "concrete", "unit_cost_ref": "MAT-CONC-C30"},
        {"id": "BRICK_MASONRY", "name": "Clay Brick Masonry", "category": "masonry", "unit_cost_ref": "MAT-BRICK"},
        {"id": "STEEL_SS400", "name": "Structural Steel SS400", "category": "steel", "unit_cost_ref": "MAT-STEEL-SS400"},
        {"id": "GLASS_CLEAR", "name": "Clear Float Glass", "category": "glass", "unit_cost_ref": "MAT-GLASS-CLEAR"},
        {"id": "WOOD_TIMBER", "name": "Natural Wood Timber", "category": "wood", "unit_cost_ref": "MAT-TIMBER"},
        {"id": "GYPSUM_BOARD", "name": "Gypsum Board 9mm", "category": "finish", "unit_cost_ref": "MAT-GYPSUM-9MM"},
        {"id": "CERAMIC_TILE", "name": "Ceramic Tile", "category": "finish", "unit_cost_ref": "MAT-CERAMIC-TILE"},
        {"id": "PVC_PIPE", "name": "PVC Pipe Class 8.5", "category": "plumbing", "unit_cost_ref": "MAT-PVC-PIPE"},
        {"id": "GI_SHEET", "name": "Galvanized Steel Sheet", "category": "hvac", "unit_cost_ref": "MAT-GI-SHEET"},
        {"id": "ALUMINUM", "name": "Extruded Aluminum Frame", "category": "metal", "unit_cost_ref": "MAT-ALUM-FRAME"},
        {"id": "ELEC_PVC", "name": "Electrical Grade PVC", "category": "electrical", "unit_cost_ref": "MAT-ELEC-PVC"},
    ]

    elements: List[Dict[str, Any]] = []

    def cell_bounds(col: int, row: int) -> List[List[str]]:
        return [
            [f"X{col}", f"Y{row}"],
            [f"X{col + 1}", f"Y{row}"],
            [f"X{col + 1}", f"Y{row + 1}"],
            [f"X{col}", f"Y{row + 1}"],
        ]

    def add_cell_label(col: int, row: int, tag: str, label: str) -> None:
        elements.append(
            {
                "class": "IfcSpace",
                "tag": tag,
                "name": label,
                "placement": {
                    "storey": "L1",
                    "boundary": cell_bounds(col, row),
                },
            }
        )

    # Row 0: Archetype 1 — Linear / Extruded
    r = 0
    add_cell_label(0, r, "CELL_A1_WALL", "A1: IfcWall")
    elements.append(
        {
            "class": "IfcWall",
            "tag": "GAL-WALL-01",
            "material": "BRICK_MASONRY",
            "thickness": 0.15,
            "height": 3.0,
            "placement": {
                "from_grid": ["X0 + 1.0", f"Y{r} + 3.0"],
                "to_grid": ["X1 - 1.0", f"Y{r} + 3.0"],
                "storey": "L1",
            },
        }
    )

    add_cell_label(1, r, "CELL_A1_BEAM", "A1: IfcBeam")
    elements.append(
        {
            "class": "IfcBeam",
            "tag": "GAL-BEAM-01",
            "material": "CONCRETE_C30",
            "profile": {"shape": "BOX", "width": 0.25, "depth": 0.45},
            "placement": {
                "from_grid": ["X1 + 1.0", f"Y{r} + 3.0"],
                "to_grid": ["X2 - 1.0", f"Y{r} + 3.0"],
                "storey": "L1",
                "offset_z": 2.5,
            },
        }
    )

    add_cell_label(2, r, "CELL_A1_MEMBER", "A1: IfcMember")
    elements.append(
        {
            "class": "IfcMember",
            "tag": "GAL-MEMB-01",
            "material": "STEEL_SS400",
            "structural": False,
            "profile": {"shape": "RHS", "width": 0.12, "depth": 0.20, "wall_thickness": 0.006},
            "placement": {
                "from_grid": ["X2 + 1.0", f"Y{r} + 2.0"],
                "to_grid": ["X3 - 1.0", f"Y{r} + 4.0"],
                "storey": "L1",
                "offset_z": 2.0,
            },
        }
    )

    add_cell_label(3, r, "CELL_A1_RAILING", "A1: IfcRailing")
    elements.append(
        {
            "class": "IfcRailing",
            "tag": "GAL-RAIL-01",
            "material": "WOOD_TIMBER",
            "height": 1.05,
            "placement": {
                "from_grid": ["X3 + 1.0", f"Y{r} + 3.0"],
                "to_grid": ["X4 - 1.0", f"Y{r} + 3.0"],
                "storey": "L1",
            },
        }
    )

    # Row 1: Archetype 2 — Polygon / Slab
    r = 1
    add_cell_label(0, r, "CELL_A2_SLAB", "A2: IfcSlab")
    elements.append(
        {
            "class": "IfcSlab",
            "tag": "GAL-SLAB-01",
            "material": "CONCRETE_C30",
            "thickness": 0.15,
            "placement": {
                "storey": "L1",
                "boundary": [
                    ["X0 + 1.0", f"Y{r} + 1.5"],
                    ["X1 - 1.0", f"Y{r} + 1.5"],
                    ["X1 - 1.0", f"Y{r} + 4.5"],
                    ["X0 + 1.0", f"Y{r} + 4.5"],
                ],
            },
        }
    )

    add_cell_label(1, r, "CELL_A2_ROOF", "A2: IfcRoof")
    elements.append(
        {
            "class": "IfcRoof",
            "tag": "GAL-ROOF-01",
            "material": "CONCRETE_C30",
            "roof_type": "GABLE",
            "pitch_deg": 20.0,
            "thickness": 0.15,
            "placement": {
                "storey": "L2",
                "boundary": [
                    ["X1 + 1.0", f"Y{r} + 1.5"],
                    ["X2 - 1.0", f"Y{r} + 1.5"],
                    ["X2 - 1.0", f"Y{r} + 4.5"],
                    ["X1 + 1.0", f"Y{r} + 4.5"],
                ],
            },
        }
    )

    add_cell_label(2, r, "CELL_A2_SPACE", "A2: IfcSpace (Zone)")

    add_cell_label(3, r, "CELL_A2_COVERING", "A2: IfcCovering")
    elements.append(
        {
            "class": "IfcCovering",
            "tag": "GAL-COV-01",
            "covering_type": "CEILING",
            "material": "GYPSUM_BOARD",
            "thickness": 0.009,
            "placement": {
                "storey": "L1",
                "offset_z": 2.8,
                "boundary": [
                    ["X3 + 1.0", f"Y{r} + 1.5"],
                    ["X4 - 1.0", f"Y{r} + 1.5"],
                    ["X4 - 1.0", f"Y{r} + 4.5"],
                    ["X3 + 1.0", f"Y{r} + 4.5"],
                ],
            },
        }
    )

    # Row 2: Archetype 3 — Vertical / Column
    r = 2
    add_cell_label(0, r, "CELL_A3_COL_BOX", "A3: IfcColumn (BOX)")
    elements.append(
        {
            "class": "IfcColumn",
            "tag": "GAL-COL-BOX",
            "material": "CONCRETE_C30",
            "profile": {"shape": "BOX", "width": 0.40, "depth": 0.40},
            "placement": {
                "grid": ["X0 + 3.0", f"Y{r} + 3.0"],
                "base_storey": "L1",
                "height": 3.5,
            },
        }
    )

    add_cell_label(1, r, "CELL_A3_COL_CIRC", "A3: IfcColumn (CIRC)")
    elements.append(
        {
            "class": "IfcColumn",
            "tag": "GAL-COL-CIRC",
            "material": "CONCRETE_C30",
            "profile": {"shape": "CIRCULAR", "radius": 0.25},
            "placement": {
                "grid": ["X1 + 3.0", f"Y{r} + 3.0"],
                "base_storey": "L1",
                "height": 3.5,
            },
        }
    )

    add_cell_label(2, r, "CELL_A3_FOOTING", "A3: IfcFooting")
    elements.append(
        {
            "class": "IfcFooting",
            "tag": "GAL-FOOT-01",
            "material": "CONCRETE_C30",
            "profile": {"shape": "BOX", "width": 1.60, "depth": 1.60, "thickness": 0.45},
            "placement": {
                "grid": ["X2 + 3.0", f"Y{r} + 3.0"],
                "storey": "L1",
            },
        }
    )

    add_cell_label(3, r, "CELL_A3_PILE", "A3: IfcPile (Proxy)")
    elements.append(
        {
            "class": "IfcBuildingElementProxy",
            "ifc_class": "IfcPile",
            "tag": "GAL-PILE-01",
            "material": "CONCRETE_C30",
            "dimensions": {"width": 0.35, "depth": 0.35, "height": 1.20},
            "placement": {
                "grid": ["X3 + 3.0", f"Y{r} + 3.0"],
                "storey": "L1",
                "offset_z": 0.0,
            },
        }
    )

    # Row 3: Archetype 4 — Curved / Arc
    r = 3
    add_cell_label(0, r, "CELL_A4_WALL_ARC", "A4: Curved IfcWall")
    elements.append(
        {
            "class": "IfcWall",
            "tag": "GAL-WARC-01",
            "material": "BRICK_MASONRY",
            "thickness": 0.15,
            "height": 3.0,
            "placement": {
                "from_grid": ["X0 + 1.0", f"Y{r} + 2.5"],
                "to_grid": ["X1 - 1.0", f"Y{r} + 2.5"],
                "storey": "L1",
                "radius": 2.5,
                "arc_direction": "ccw",
                "arc_segments": 24,
            },
        }
    )

    add_cell_label(1, r, "CELL_A4_WALL_BULGE", "A4: IfcWall (Bulge)")
    elements.append(
        {
            "class": "IfcWall",
            "tag": "GAL-WARC-02",
            "material": "CONCRETE_C30",
            "thickness": 0.20,
            "height": 3.0,
            "placement": {
                "from_grid": ["X1 + 1.0", f"Y{r} + 3.0"],
                "to_grid": ["X2 - 1.0", f"Y{r} + 3.0"],
                "storey": "L1",
                "bulge": 0.45,
                "arc_segments": 24,
            },
        }
    )

    add_cell_label(2, r, "CELL_A4_STAIR_SPIRAL", "A4: Spiral IfcStair")
    elements.append(
        {
            "class": "IfcStair",
            "tag": "GAL-STAIR-SPIRAL",
            "material": "STEEL_SS400",
            "stair_type": "SPIRAL",
            "width": 1.00,
            "inner_radius": 0.40,
            "total_angle": 270.0,
            "direction": "CCW",
            "central_column": True,
            "central_column_radius": 0.12,
            "placement": {
                "grid_anchor": ["X2 + 3.0", f"Y{r} + 3.0"],
                "from_storey": "L1",
                "to_storey": "L2",
                "orientation": "+X",
            },
        }
    )

    add_cell_label(3, r, "CELL_A4_STAIR_STR", "A4: Straight IfcStair")
    elements.append(
        {
            "class": "IfcStair",
            "tag": "GAL-STAIR-STR",
            "material": "CONCRETE_C30",
            "stair_type": "STRAIGHT",
            "width": 1.20,
            "placement": {
                "grid_anchor": ["X3 + 1.2", f"Y{r} + 3.0"],
                "from_storey": "L1",
                "to_storey": "L2",
                "orientation": "+X",
            },
        }
    )

    # Row 4: Archetype 5 — Hosted Opening
    r = 4
    add_cell_label(0, r, "CELL_A5_DOOR_D1", "A5: IfcDoor (Single)")
    elements.append(
        {
            "class": "IfcWall",
            "tag": "GAL-WDOOR-01",
            "material": "BRICK_MASONRY",
            "thickness": 0.15,
            "height": 3.0,
            "placement": {
                "from_grid": ["X0 + 0.8", f"Y{r} + 3.0"],
                "to_grid": ["X1 - 0.8", f"Y{r} + 3.0"],
                "storey": "L1",
            },
            "children": [
                {
                    "class": "IfcDoor",
                    "tag": "GAL-D1",
                    "dimensions": {"width": 0.90, "height": 2.10},
                    "offset_distance": 1.75,
                }
            ],
        }
    )

    add_cell_label(1, r, "CELL_A5_DOOR_D2", "A5: IfcDoor (Double)")
    elements.append(
        {
            "class": "IfcWall",
            "tag": "GAL-WDOOR-02",
            "material": "BRICK_MASONRY",
            "thickness": 0.15,
            "height": 3.0,
            "placement": {
                "from_grid": ["X1 + 0.8", f"Y{r} + 3.0"],
                "to_grid": ["X2 - 0.8", f"Y{r} + 3.0"],
                "storey": "L1",
            },
            "children": [
                {
                    "class": "IfcDoor",
                    "tag": "GAL-D2",
                    "dimensions": {"width": 1.80, "height": 2.10},
                    "offset_distance": 1.30,
                }
            ],
        }
    )

    add_cell_label(2, r, "CELL_A5_WIN_W1", "A5: IfcWindow (Single)")
    elements.append(
        {
            "class": "IfcWall",
            "tag": "GAL-WWIN-01",
            "material": "BRICK_MASONRY",
            "thickness": 0.15,
            "height": 3.0,
            "placement": {
                "from_grid": ["X2 + 0.8", f"Y{r} + 3.0"],
                "to_grid": ["X3 - 0.8", f"Y{r} + 3.0"],
                "storey": "L1",
            },
            "children": [
                {
                    "class": "IfcWindow",
                    "tag": "GAL-W1",
                    "dimensions": {"width": 1.00, "height": 1.20},
                    "sill_height": 0.90,
                    "offset_distance": 1.70,
                }
            ],
        }
    )

    add_cell_label(3, r, "CELL_A5_WIN_W2", "A5: IfcWindow (Double)")
    elements.append(
        {
            "class": "IfcWall",
            "tag": "GAL-WWIN-02",
            "material": "BRICK_MASONRY",
            "thickness": 0.15,
            "height": 3.0,
            "placement": {
                "from_grid": ["X3 + 0.8", f"Y{r} + 3.0"],
                "to_grid": ["X4 - 0.8", f"Y{r} + 3.0"],
                "storey": "L1",
            },
            "children": [
                {
                    "class": "IfcWindow",
                    "tag": "GAL-W2",
                    "dimensions": {"width": 2.00, "height": 1.20},
                    "sill_height": 0.90,
                    "offset_distance": 1.20,
                }
            ],
        }
    )

    # Row 5: Archetype 6 — Block / Symbol
    r = 5
    add_cell_label(0, r, "CELL_A6_SANR", "A6: IfcSanitaryTerminal")
    elements.append(
        {
            "class": "IfcSanitaryTerminal",
            "tag": "GAL-SANR-WC",
            "sanitary_type": "WC",
            "material": "CERAMIC_TILE",
            "dimensions": {"width": 0.45, "depth": 0.70, "height": 0.75},
            "placement": {"grid": ["X0 + 2.0", f"Y{r} + 3.0"], "storey": "L1"},
        }
    )
    elements.append(
        {
            "class": "IfcSanitaryTerminal",
            "tag": "GAL-SANR-BASIN",
            "sanitary_type": "WASHBASIN",
            "material": "CERAMIC_TILE",
            "dimensions": {"width": 0.60, "depth": 0.48, "height": 0.85},
            "placement": {"grid": ["X0 + 4.0", f"Y{r} + 3.0"], "storey": "L1"},
        }
    )

    add_cell_label(1, r, "CELL_A6_FURN", "A6: IfcFurniture")
    elements.append(
        {
            "class": "IfcFurniture",
            "tag": "GAL-FURN-SOFA",
            "material": "WOOD_TIMBER",
            "dimensions": {"width": 2.00, "depth": 0.90, "height": 0.85},
            "placement": {"position": [1 * CELL_W + 3.0, r * CELL_H + 3.0, 0.0], "storey": "L1"},
        }
    )

    add_cell_label(2, r, "CELL_A6_LIGHT", "A6: IfcLightFixture")
    elements.append(
        {
            "class": "IfcLightFixture",
            "tag": "GAL-LGT-01",
            "fixture_type": "DOWNLIGHT",
            "material": "ALUMINUM",
            "dimensions": {"width": 0.20, "depth": 0.20, "height": 0.10},
            "placement": {"grid": ["X2 + 3.0", f"Y{r} + 3.0"], "storey": "L1", "offset_z": 2.8},
        }
    )

    add_cell_label(3, r, "CELL_A6_OUTLET", "A6: IfcOutlet")
    elements.append(
        {
            "class": "IfcOutlet",
            "tag": "GAL-OUT-01",
            "material": "ELEC_PVC",
            "dimensions": {"width": 0.12, "depth": 0.08, "height": 0.12},
            "placement": {"grid": ["X3 + 3.0", f"Y{r} + 3.0"], "storey": "L1", "offset_z": 0.30},
        }
    )

    # Row 6: Archetype 7 — Pipe / Duct / Routing
    r = 6
    add_cell_label(0, r, "CELL_A7_PIPE", "A7: IfcPipeSegment")
    elements.append(
        {
            "class": "IfcPipeSegment",
            "tag": "GAL-PIPE-01",
            "system_type": "COLD_WATER",
            "material": "PVC_PIPE",
            "nominal_diameter": 0.10,
            "placement": {
                "storey": "L1",
                "from_grid": ["X0 + 0.8", f"Y{r} + 3.0"],
                "to_grid": ["X1 - 0.8", f"Y{r} + 3.0"],
            },
        }
    )

    add_cell_label(1, r, "CELL_A7_DUCT", "A7: IfcDuctSegment")
    elements.append(
        {
            "class": "IfcDuctSegment",
            "tag": "GAL-DUCT-01",
            "system_type": "EXHAUST_AIR",
            "material": "GI_SHEET",
            "width": 0.40,
            "height": 0.25,
            "placement": {
                "storey": "L1",
                "from_grid": ["X1 + 0.8", f"Y{r} + 3.0"],
                "to_grid": ["X2 - 0.8", f"Y{r} + 3.0"],
            },
        }
    )

    add_cell_label(2, r, "CELL_A7_CABLE", "A7: IfcCableCarrier")
    elements.append(
        {
            "class": "IfcCableCarrierSegment",
            "tag": "GAL-TRAY-01",
            "material": "ALUMINUM",
            "width": 0.30,
            "height": 0.10,
            "placement": {
                "storey": "L1",
                "from_grid": ["X2 + 0.8", f"Y{r} + 3.0"],
                "to_grid": ["X3 - 0.8", f"Y{r} + 3.0"],
            },
        }
    )

    add_cell_label(3, r, "CELL_A7_VALVE", "A7: IfcValve")
    elements.append(
        {
            "class": "IfcValve",
            "tag": "GAL-VLV-01",
            "material": "ALUMINUM",
            "dimensions": {"width": 0.25, "depth": 0.25, "height": 0.25},
            "placement": {"grid": ["X3 + 3.0", f"Y{r} + 3.0"], "storey": "L1"},
        }
    )

    # Row 7: Archetype 8 — Mesh / Proxy Fallback
    r = 7
    add_cell_label(0, r, "CELL_A8_PROXY", "A8: IfcBuildingElementProxy")
    elements.append(
        {
            "class": "IfcBuildingElementProxy",
            "tag": "GAL-PROXY-01",
            "material": "STEEL_SS400",
            "dimensions": {"width": 1.60, "depth": 1.20, "height": 1.40},
            "placement": {
                "grid": ["X0 + 3.0", f"Y{r} + 3.0"],
                "storey": "L1",
            },
        }
    )

    add_cell_label(1, r, "CELL_A8_RAMP", "A8: IfcRamp")
    elements.append(
        {
            "class": "IfcRamp",
            "tag": "GAL-RAMP-01",
            "material": "CONCRETE_C30",
            "width": 1.40,
            "thickness": 0.15,
            "placement": {
                "from_grid": ["X1 + 0.8", f"Y{r} + 3.0"],
                "to_grid": ["X2 - 0.8", f"Y{r} + 3.0"],
                "storey": "L1",
                "rise": 0.35,
            },
        }
    )

    add_cell_label(2, r, "CELL_A8_CURTAIN", "A8: IfcCurtainWall")
    elements.append(
        {
            "class": "IfcCurtainWall",
            "tag": "GAL-CW-01",
            "material": "GLASS_CLEAR",
            "predefined_type": "POST_AND_BEAM",
            "height": 3.0,
            "placement": {
                "from_grid": ["X2 + 0.8", f"Y{r} + 3.0"],
                "to_grid": ["X3 - 0.8", f"Y{r} + 3.0"],
                "storey": "L1",
            },
        }
    )

    add_cell_label(3, r, "CELL_A8_NOTE", "A8: Gallery Complete")

    return {
        "schema": "IFC4-Minimal",
        "project": {
            "id": "PRJ-DXF-CLASS-GALLERY",
            "name": "DXF Class Gallery (8 Rendering Archetypes)",
            "description": "Visual & automated DXF verification gallery covering all 8 rendering archetypes.",
            "units": {
                "length": "METER",
                "area": "SQUARE_METER",
                "volume": "CUBIC_METER",
            },
        },
        "spatial_structure": {
            "storeys": [
                {"id": "L1", "name": "Gallery Floor (+0.00)", "elevation": 0.00, "height": 3.50},
                {"id": "L2", "name": "Upper Reference (+3.50)", "elevation": 3.50, "height": 3.00},
            ]
        },
        "grids": {
            "axes_x": axes_x,
            "axes_y": axes_y,
        },
        "materials": materials,
        "elements": elements,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate DXF Class Gallery .debim manifest")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("examples/dxf_class_gallery/project.debim"),
        help="Output path for generated .debim manifest (default: examples/dxf_class_gallery/project.debim)",
    )
    args = parser.parse_args()

    manifest = build_gallery_manifest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    print(f"Wrote Class Gallery manifest to {args.output.resolve()} ({len(manifest['elements'])} elements)")


if __name__ == "__main__":
    main()
