"""
Schema <-> Validator <-> Rust IFC4 Compiler parity tests.

Verifies that every IFC element class advertised in ``ProjectManifest``'s
JSON Schema is accepted by ``DebimDocument.validate()`` and emitted as a real
IFC4 entity by ``DebimDocument.compile_ifc_string()``.

Known unimplemented classes are tracked with ``pytest.mark.xfail(strict=True)``
so newly implemented classes immediately surface as XPASS, and newly added
schema classes without validator/compiler support fail CI immediately.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

import pytest

from debim.document import Document
from debim.schema import ProjectManifest

# Classes present in JSON Schema but currently rejected by validator (E113).
KNOWN_VALIDATOR_UNSUPPORTED: set[str] = set()

# Classes accepted by validator but not yet emitted into IFC4 by the Rust compiler.
KNOWN_COMPILER_OMITTED: set[str] = set()

_SCHEMA = ProjectManifest.model_json_schema()
_DEFS: Dict[str, Any] = _SCHEMA["$defs"]
ALL_ELEMENT_CLASSES: List[str] = [
    ref["$ref"].split("/")[-1]
    for ref in _SCHEMA["properties"]["elements"]["items"]["oneOf"]
]

_BASE_MANIFEST: Dict[str, Any] = {
    "project": {"id": "PARITY-001", "name": "Schema Parity Test"},
    "spatial_structure": {
        "storeys": [
            {"id": "L0", "name": "Ground", "elevation": 0.0, "height": 3.5},
            {"id": "L1", "name": "Roof", "elevation": 3.5, "height": 3.0},
        ]
    },
    "grids": {
        "axes_x": {"A": 0.0, "B": 6.0},
        "axes_y": {"1": 0.0, "2": 4.0},
    },
    "materials": [
        {"id": "CONC", "name": "Concrete", "category": "concrete"},
        {"id": "GLASS", "name": "Glass", "category": "glass"},
        {"id": "WOOD", "name": "Wood", "category": "wood"},
    ],
}


def _build_minimal_elements(cls_name: str) -> List[Dict[str, Any]]:
    """Build minimal valid element list for *cls_name* from its JSON Schema."""
    tag = f"TAG_{cls_name.upper()}"

    # Openings must be hosted inside an IfcWall's children.
    if cls_name in ("IfcDoor", "IfcWindow"):
        child: Dict[str, Any] = {
            "class": cls_name,
            "tag": tag,
            "dimensions": {"width": 1.0, "height": 1.2 if cls_name == "IfcWindow" else 2.1},
            "offset_distance": 1.5,
        }
        if cls_name == "IfcWindow":
            child["sill_height"] = 0.9
        return [
            {
                "class": "IfcWall",
                "tag": "HOST_WALL",
                "material": "CONC",
                "thickness": 0.15,
                "height": 3.5,
                "placement": {"from_grid": ["A", "1"], "to_grid": ["B", "1"], "storey": "L0"},
                "children": [child],
            }
        ]

    d = _DEFS.get(cls_name, {})
    props = d.get("properties", {})
    req = set(d.get("required", []))
    el: Dict[str, Any] = {"class": cls_name, "tag": tag}

    if "material" in props:
        el["material"] = "CONC"
    if "name" in props and ("name" in req or cls_name in ("IfcFurniture", "IfcCustomElement", "IfcSpace")):
        el["name"] = cls_name

    if "profile" in props:
        el["profile"] = {"shape": "BOX", "width": 0.30, "depth": 0.30}
        if cls_name == "IfcFooting":
            el["profile"]["thickness"] = 0.40

    if "thickness" in props:
        el["thickness"] = 0.15
    if "height" in props:
        el["height"] = 3.5
    if "width" in props:
        el["width"] = 1.2
    if "depth" in props:
        el["depth"] = 0.5
    if "dimensions" in props and (
        "dimensions" in req or cls_name in ("IfcFurniture", "IfcBuildingElementProxy")
    ):
        el["dimensions"] = {"width": 1.0, "depth": 0.5, "height": 1.0}

    if cls_name == "IfcRoof":
        el["roof_type"] = "FLAT"
    elif cls_name == "IfcStair":
        el["stair_type"] = "STRAIGHT"
    elif cls_name == "IfcCurtainWall":
        el["predefined_type"] = "POST_AND_BEAM"
    elif cls_name == "IfcBuildingElementProxy":
        el["ifc_class"] = "IfcBuildingElementProxy"

    pl_prop = props.get("placement", {})
    pl_ref = pl_prop.get("$ref", "").split("/")[-1]
    if not pl_ref and "anyOf" in pl_prop:
        for opt in pl_prop["anyOf"]:
            if "$ref" in opt:
                pl_ref = opt["$ref"].split("/")[-1]
                break
    pl_props = _DEFS.get(pl_ref, {}).get("properties", {}) if pl_ref else {}

    if cls_name == "IfcStair":
        el["placement"] = {
            "grid_anchor": ["A", "1"],
            "from_storey": "L0",
            "to_storey": "L1",
            "orientation": "+X",
        }
    elif "boundary" in pl_props:
        el["placement"] = {
            "storey": "L0",
            "boundary": [["A", "1"], ["B", "1"], ["B", "2"], ["A", "2"]],
        }
    elif "from_grid" in pl_props and "to_grid" in pl_props:
        el["placement"] = {"from_grid": ["A", "1"], "to_grid": ["B", "1"], "storey": "L0"}
    elif "grid" in pl_props and "base_storey" in pl_props:
        el["placement"] = {"grid": ["A", "1"], "base_storey": "L0", "height": 3.5}
    elif "grid" in pl_props and "storey" in pl_props:
        el["placement"] = {"grid": ["A", "1"], "storey": "L0"}
    elif "position" in pl_props and "storey" in pl_props:
        el["placement"] = {"position": [1.0, 1.0, 0.0], "storey": "L0"}
    elif "storey" in pl_props:
        el["placement"] = {"storey": "L0"}
    elif "placement" in props:
        el["placement"] = {"position": [1.0, 1.0, 0.0], "storey": "L0"}

    return [el]


def _make_params():
    params = []
    for cls_name in ALL_ELEMENT_CLASSES:
        marks = []
        if cls_name in KNOWN_VALIDATOR_UNSUPPORTED:
            marks.append(
                pytest.mark.xfail(
                    reason=f"{cls_name} is in JSON Schema but rejected by validator (E113)",
                    strict=True,
                )
            )
        elif cls_name in KNOWN_COMPILER_OMITTED:
            marks.append(
                pytest.mark.xfail(
                    reason=f"{cls_name} passes validation but is omitted by Rust IFC4 compiler",
                    strict=True,
                )
            )
        params.append(pytest.param(cls_name, marks=marks, id=cls_name))
    return params


@pytest.mark.parametrize("cls_name", _make_params())
def test_schema_validator_compiler_parity(cls_name: str):
    """Every schema class should validate and compile to a matching IFC4 entity."""
    manifest = dict(_BASE_MANIFEST)
    manifest["elements"] = _build_minimal_elements(cls_name)
    doc = Document(manifest)
    val_result = doc.validate()
    assert val_result.get("valid") is True, (
        f"{cls_name} failed validation: {val_result.get('diagnostics')}"
    )

    ifc_text = doc.compile_ifc_string()
    assert "ISO-10303-21;" in ifc_text
    assert "IFCLOCALPLACEMENT(" in ifc_text

    tag = f"TAG_{cls_name.upper()}"
    # Verify a real IFC entity record was emitted for this element.
    entity_pattern = re.compile(
        rf"#\d+\s*=\s*IFC[A-Z0-9_]+\([^;]*'{re.escape(tag)}'[^;]*\);",
        re.IGNORECASE,
    )
    assert entity_pattern.search(ifc_text), (
        f"{cls_name} (tag={tag}) was validated but no IFC4 entity was emitted."
    )
