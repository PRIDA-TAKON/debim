"""
ezdxf-style Python Library SDK for deBIM v2.0.0.

Provides an ergonomic, parametric Document builder backed in-memory by the
native Rust PyO3 extension (`debim._core`), with automatic CLI fallback if
the compiled extension is unavailable.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

import yaml

try:
    from debim import _core as _rust_core  # type: ignore
except ImportError:
    _rust_core = None

from debim.rust_bridge import find_rust_binary

GridPoint = Union[Sequence[Union[str, float, int]], Dict[str, Any]]
PathLike = Union[str, Path]


def _normalize_point(pt: GridPoint) -> Any:
    if isinstance(pt, dict):
        return dict(pt)
    return list(pt)


def _load_optional_yaml_text(source: Optional[Union[str, Path, Dict[str, Any]]]) -> Optional[str]:
    if source is None:
        return None
    if isinstance(source, dict):
        return yaml.safe_dump(source, sort_keys=False, allow_unicode=True)
    if isinstance(source, Path):
        return source.read_text(encoding="utf-8")
    p = Path(source)
    if "\n" not in source and p.is_file():
        return p.read_text(encoding="utf-8")
    return source


class Document:
    """Parametric BIM Document builder (ezdxf-style API)."""

    def __init__(self, data: Optional[Dict[str, Any]] = None, name: str = "Untitled Project", project_id: str = "P-001"):
        if data is not None:
            self._data: Dict[str, Any] = dict(data)
            self._data.setdefault("project", {"id": project_id, "name": name})
            self._data.setdefault("spatial_structure", {"storeys": []})
            self._data["spatial_structure"].setdefault("storeys", [])
            self._data.setdefault("grids", {})
            self._data.setdefault("materials", [])
            self._data.setdefault("elements", [])
        else:
            self._data = {
                "project": {"id": project_id, "name": name},
                "spatial_structure": {"storeys": []},
                "grids": {},
                "materials": [],
                "elements": [],
            }

    @property
    def name(self) -> str:
        return str(self._data.get("project", {}).get("name", ""))

    @property
    def elements(self) -> List[Dict[str, Any]]:
        return self._data["elements"]

    @property
    def storeys(self) -> List[Dict[str, Any]]:
        return self._data["spatial_structure"]["storeys"]

    # --- Spatial & Grid Builders ---

    def add_storey(
        self,
        storey_id: str,
        elevation: float = 0.0,
        height: float = 3.5,
        name: Optional[str] = None,
    ) -> "Document":
        self.storeys.append(
            {
                "id": storey_id,
                "name": name or storey_id,
                "elevation": float(elevation),
                "height": float(height),
            }
        )
        return self

    def set_grids(
        self,
        axes_x: Optional[Dict[str, float]] = None,
        axes_y: Optional[Dict[str, float]] = None,
    ) -> "Document":
        if axes_x is not None:
            self._data["grids"]["axes_x"] = {str(k): float(v) for k, v in axes_x.items()}
        if axes_y is not None:
            self._data["grids"]["axes_y"] = {str(k): float(v) for k, v in axes_y.items()}
        return self

    def set_radial_grid(
        self,
        origin: Tuple[float, float] = (0.0, 0.0),
        r: Optional[Dict[str, float]] = None,
        theta: Optional[Dict[str, float]] = None,
        name: Optional[str] = None,
    ) -> "Document":
        radial_obj = {
            "origin": [float(origin[0]), float(origin[1])],
            "axes_r": {str(k): float(v) for k, v in (r or {}).items()},
            "axes_theta": {str(k): float(v) for k, v in (theta or {}).items()},
        }
        if name:
            self._data["grids"].setdefault("radial_grids", {})[name] = radial_obj
        else:
            self._data["grids"]["radial"] = radial_obj
        return self

    def add_material(
        self,
        material_id: str,
        name: str,
        category: Optional[str] = None,
        unit_cost: Optional[float] = None,
    ) -> "Document":
        entry: Dict[str, Any] = {"id": material_id, "name": name}
        if category is not None:
            entry["category"] = category
        if unit_cost is not None:
            entry["unit_cost"] = float(unit_cost)
        self._data["materials"].append(entry)
        return self

    # --- Element Builders ---

    def add_column(
        self,
        tag: str,
        grid: GridPoint,
        storey: str = "L1",
        profile: Tuple[float, float] = (0.3, 0.3),
        material: Optional[str] = None,
        height: Optional[float] = None,
        offset_x: float = 0.0,
        offset_y: float = 0.0,
        offset_z: float = 0.0,
        rotation_deg: float = 0.0,
    ) -> "Document":
        placement: Dict[str, Any] = {"grid": _normalize_point(grid), "storey": storey}
        if offset_x:
            placement["offset_x"] = float(offset_x)
        if offset_y:
            placement["offset_y"] = float(offset_y)
        if offset_z:
            placement["offset_z"] = float(offset_z)
        if rotation_deg:
            placement["rotation_deg"] = float(rotation_deg)

        elem: Dict[str, Any] = {
            "class": "IfcColumn",
            "tag": tag,
            "profile": {"width": float(profile[0]), "depth": float(profile[1])},
            "placement": placement,
        }
        if material is not None:
            elem["material"] = material
        if height is not None:
            elem["height"] = float(height)
        self.elements.append(elem)
        return self

    def add_beam(
        self,
        tag: str,
        from_grid: GridPoint,
        to_grid: GridPoint,
        storey: str = "L1",
        profile: Tuple[float, float] = (0.2, 0.4),
        material: Optional[str] = None,
    ) -> "Document":
        elem: Dict[str, Any] = {
            "class": "IfcBeam",
            "tag": tag,
            "profile": {"width": float(profile[0]), "depth": float(profile[1])},
            "placement": {
                "from_grid": _normalize_point(from_grid),
                "to_grid": _normalize_point(to_grid),
                "storey": storey,
            },
        }
        if material is not None:
            elem["material"] = material
        self.elements.append(elem)
        return self

    def add_wall(
        self,
        tag: str,
        from_grid: GridPoint,
        to_grid: GridPoint,
        storey: str = "L1",
        thickness: float = 0.15,
        height: Optional[float] = None,
        material: Optional[str] = None,
    ) -> "Document":
        elem: Dict[str, Any] = {
            "class": "IfcWall",
            "tag": tag,
            "thickness": float(thickness),
            "placement": {
                "from_grid": _normalize_point(from_grid),
                "to_grid": _normalize_point(to_grid),
                "storey": storey,
            },
        }
        if height is not None:
            elem["height"] = float(height)
        if material is not None:
            elem["material"] = material
        self.elements.append(elem)
        return self

    def add_slab(
        self,
        tag: str,
        boundary: Iterable[GridPoint],
        storey: str = "L1",
        thickness: float = 0.15,
        material: Optional[str] = None,
        offset_z: float = 0.0,
    ) -> "Document":
        placement: Dict[str, Any] = {
            "storey": storey,
            "boundary": [_normalize_point(p) for p in boundary],
        }
        if offset_z:
            placement["offset_z"] = float(offset_z)
        elem: Dict[str, Any] = {
            "class": "IfcSlab",
            "tag": tag,
            "thickness": float(thickness),
            "placement": placement,
        }
        if material is not None:
            elem["material"] = material
        self.elements.append(elem)
        return self

    def add_space(
        self,
        tag: str,
        name: str,
        boundary: Iterable[GridPoint],
        storey: str = "L1",
        height: float = 2.8,
    ) -> "Document":
        self.elements.append(
            {
                "class": "IfcSpace",
                "tag": tag,
                "name": name,
                "height": float(height),
                "placement": {
                    "storey": storey,
                    "boundary": [_normalize_point(p) for p in boundary],
                },
            }
        )
        return self

    def add_roof(
        self,
        tag: str,
        boundary: Iterable[GridPoint],
        storey: str = "L1",
        roof_type: str = "GABLE",
        pitch_deg: float = 25.0,
        material: Optional[str] = None,
    ) -> "Document":
        elem: Dict[str, Any] = {
            "class": "IfcRoof",
            "tag": tag,
            "roof_type": roof_type,
            "pitch_deg": float(pitch_deg),
            "placement": {
                "storey": storey,
                "boundary": [_normalize_point(p) for p in boundary],
            },
        }
        if material is not None:
            elem["material"] = material
        self.elements.append(elem)
        return self

    def add_door(
        self,
        tag: str,
        host_wall: str,
        storey: str = "L1",
        width: float = 0.9,
        height: float = 2.1,
    ) -> "Document":
        self.elements.append(
            {
                "class": "IfcDoor",
                "tag": tag,
                "host_wall": host_wall,
                "overall_width": float(width),
                "overall_height": float(height),
                "placement": {"storey": storey},
            }
        )
        return self

    def add_window(
        self,
        tag: str,
        host_wall: str,
        storey: str = "L1",
        width: float = 1.2,
        height: float = 1.2,
        sill_height: float = 0.9,
    ) -> "Document":
        self.elements.append(
            {
                "class": "IfcWindow",
                "tag": tag,
                "host_wall": host_wall,
                "overall_width": float(width),
                "overall_height": float(height),
                "sill_height": float(sill_height),
                "placement": {"storey": storey},
            }
        )
        return self

    def add_component(
        self,
        name: str,
        elements: List[Dict[str, Any]],
        description: Optional[str] = None,
    ) -> "Document":
        comp: Dict[str, Any] = {"elements": elements}
        if description:
            comp["description"] = description
        self._data.setdefault("components", {})[name] = comp
        return self

    def add_component_instance(
        self,
        tag: str,
        component: str,
        grid: GridPoint,
        storey: str = "L1",
        rotation_deg: float = 0.0,
    ) -> "Document":
        self.elements.append(
            {
                "class": "ComponentInstance",
                "tag": tag,
                "component": component,
                "placement": {
                    "grid": _normalize_point(grid),
                    "storey": storey,
                    "rotation_deg": float(rotation_deg),
                },
            }
        )
        return self

    def repeat_storey(
        self,
        template_storey: str,
        targets: Optional[List[str]] = None,
        prefix: Optional[str] = None,
        from_floor: Optional[int] = None,
        to_floor: Optional[int] = None,
        height: Optional[float] = None,
    ) -> "Document":
        rule: Dict[str, Any] = {"template_storey": template_storey}
        if targets:
            rule["targets"] = list(targets)
        if prefix is not None:
            rule["prefix"] = prefix
        if from_floor is not None:
            rule["from"] = int(from_floor)
        if to_floor is not None:
            rule["to"] = int(to_floor)
        if height is not None:
            rule["height"] = float(height)
        self._data.setdefault("repeat_storeys", []).append(rule)
        return self

    # --- Serialization ---

    def to_dict(self) -> Dict[str, Any]:
        return self._data

    def to_yaml(self) -> str:
        return yaml.safe_dump(self._data, sort_keys=False, allow_unicode=True)

    def saveas(self, path: PathLike) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.to_yaml(), encoding="utf-8")
        return p

    # --- Rust Micro-Core Operations (In-Memory PyO3 with CLI Fallback) ---

    def validate(self, strict: bool = False) -> Dict[str, Any]:
        yaml_str = self.to_yaml()
        if _rust_core is not None:
            return json.loads(_rust_core.validate_yaml(yaml_str, strict))
        args = ["validate", "--format", "json"] + (["--strict"] if strict else [])
        return self._run_cli_json(args, yaml_str)

    def qto(self, formulas: Optional[Union[str, Path, Dict[str, Any]]] = None) -> Dict[str, Any]:
        yaml_str = self.to_yaml()
        formulas_str = _load_optional_yaml_text(formulas)
        if _rust_core is not None:
            return json.loads(_rust_core.qto_yaml(yaml_str, formulas_str))
        return self._run_cli_json(["qto", "--format", "json"], yaml_str, extra_file=("--formulas", formulas_str))

    def qto_csv(self, formulas: Optional[Union[str, Path, Dict[str, Any]]] = None) -> str:
        yaml_str = self.to_yaml()
        formulas_str = _load_optional_yaml_text(formulas)
        if _rust_core is not None:
            return _rust_core.qto_csv_yaml(yaml_str, formulas_str)
        return self._run_cli_text(["qto", "--format", "csv"], yaml_str, extra_file=("--formulas", formulas_str))

    def boq(
        self,
        prices: Optional[Union[str, Path, Dict[str, Any]]] = None,
        factor_f: Optional[float] = None,
    ) -> Dict[str, Any]:
        yaml_str = self.to_yaml()
        prices_str = _load_optional_yaml_text(prices)
        if _rust_core is not None:
            return json.loads(_rust_core.boq_yaml(yaml_str, prices_str, factor_f))
        raise RuntimeError("debim._core PyO3 module is required for in-memory boq().")

    def audit(self, rules: Optional[Union[str, Path, Dict[str, Any]]] = None) -> Dict[str, Any]:
        yaml_str = self.to_yaml()
        rules_str = _load_optional_yaml_text(rules)
        if _rust_core is not None:
            return json.loads(_rust_core.audit_yaml(yaml_str, rules_str))
        raise RuntimeError("debim._core PyO3 module is required for in-memory audit().")

    def ir(self) -> Dict[str, Any]:
        yaml_str = self.to_yaml()
        if _rust_core is not None:
            return json.loads(_rust_core.ir_yaml(yaml_str, False))
        return self._run_cli_json(["ir"], yaml_str)

    def diff(
        self,
        other: "Document",
        prices: Optional[Union[str, Path, Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        prices_str = _load_optional_yaml_text(prices)
        if _rust_core is not None:
            return json.loads(_rust_core.diff_yaml(self.to_yaml(), other.to_yaml(), prices_str))
        raise RuntimeError("debim._core PyO3 module is required for in-memory diff().")

    def calc(self, config: Union[str, Path, Dict[str, Any]]) -> Dict[str, Any]:
        cfg_str = _load_optional_yaml_text(config)
        if cfg_str is None:
            raise ValueError("calc() requires a calc_structural.yaml or calc_electrical.yaml config.")
        if _rust_core is not None:
            return json.loads(_rust_core.calc_yaml(self.to_yaml(), cfg_str))
        raise RuntimeError("debim._core PyO3 module is required for in-memory calc().")

    def compile_spec(
        self,
        spec_map: Union[str, Path, Dict[str, Any]],
        output_path: Optional[PathLike] = None,
    ) -> str:
        map_str = _load_optional_yaml_text(spec_map)
        if map_str is None:
            raise ValueError("compile_spec() requires a spec_map.yaml config.")
        if _rust_core is not None:
            md = _rust_core.spec_compile_yaml(self.to_yaml(), map_str)
        else:
            raise RuntimeError("debim._core PyO3 module is required for in-memory compile_spec().")
        if output_path is not None:
            p = Path(output_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(md, encoding="utf-8")
        return md

    def export_dxf(
        self,
        output_path: PathLike,
        style: Optional[Union[str, Path, Dict[str, Any]]] = None,
        storey: Optional[str] = None,
        sheet: Optional[str] = None,
        sheet_matrix: Optional[Union[str, Path, Dict[str, Any]]] = None,
        script: Optional[PathLike] = None,
    ) -> Path:
        """Export resolved 2D floor plan directly to styled DXF using dxf_style.yaml."""
        from debim.draw.styled_dxf import export_ir_to_styled_dxf

        return export_ir_to_styled_dxf(
            self.ir(),
            output_path,
            style=style,
            storey=storey,
            sheet=sheet,
            sheet_matrix=sheet_matrix,
            script=script,
        )

    def export_html_3d(self, output_path: PathLike) -> Path:
        """Export lightweight standalone IR-based HTML/Three.js 3D viewer."""
        from debim.ir_viewer import export_ir_to_html

        return export_ir_to_html(self.ir(), output_path)

    def compile_ifc_string(self, strict: bool = False) -> str:
        yaml_str = self.to_yaml()
        if _rust_core is not None:
            return _rust_core.compile_ifc4_yaml(yaml_str, strict)
        rust_bin = find_rust_binary()
        if rust_bin is None:
            raise RuntimeError("Neither debim._core nor debim Rust CLI binary is available.")
        with tempfile.TemporaryDirectory() as tmp:
            m_path = Path(tmp) / "model.debim"
            o_path = Path(tmp) / "model.ifc"
            m_path.write_text(yaml_str, encoding="utf-8")
            cmd = [str(rust_bin), "compile", "-m", str(m_path), "-o", str(o_path)]
            if strict:
                cmd.append("--strict")
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                raise ValueError(proc.stderr or proc.stdout)
            return o_path.read_text(encoding="utf-8")

    def compile_ifc(self, output_path: PathLike, strict: bool = False) -> Path:
        step_content = self.compile_ifc_string(strict=strict)
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(step_content, encoding="utf-8")
        return p

    # --- Internal CLI fallback ---

    def _run_cli_text(
        self,
        args: List[str],
        yaml_str: str,
        extra_file: Optional[Tuple[str, Optional[str]]] = None,
    ) -> str:
        rust_bin = find_rust_binary()
        if rust_bin is None:
            raise RuntimeError("Neither debim._core nor debim Rust CLI binary is available.")
        with tempfile.TemporaryDirectory() as tmp:
            m_path = Path(tmp) / "model.debim"
            m_path.write_text(yaml_str, encoding="utf-8")
            cmd = [str(rust_bin), args[0], "-m", str(m_path), *args[1:]]
            if extra_file and extra_file[1] is not None:
                e_path = Path(tmp) / "extra.yaml"
                e_path.write_text(extra_file[1], encoding="utf-8")
                cmd.extend([extra_file[0], str(e_path)])
            proc = subprocess.run(cmd, capture_output=True, text=True)
            return proc.stdout

    def _run_cli_json(
        self,
        args: List[str],
        yaml_str: str,
        extra_file: Optional[Tuple[str, Optional[str]]] = None,
    ) -> Dict[str, Any]:
        out = self._run_cli_text(args, yaml_str, extra_file=extra_file)
        return json.loads(out)


def new(name: str = "Untitled Project", project_id: str = "P-001") -> Document:
    """Create a new empty deBIM Document (ezdxf-style entrypoint)."""
    return Document(name=name, project_id=project_id)


def readfile(path: PathLike) -> Document:
    """Load an existing .debim / .yaml / .json manifest into a Document."""
    p = Path(path)
    content = p.read_text(encoding="utf-8")
    data = json.loads(content) if p.suffix.lower() == ".json" else yaml.safe_load(content)
    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping in manifest '{p}', got {type(data).__name__}")
    return Document(data=data)


def import_ifc(ifc_path: PathLike, output_path: Optional[PathLike] = None) -> Document:
    """
    Import an incoming IFC4/IFC2X3 file into a v2.0 Document ready for
    QTO, audit, calc, spec compile, styled DXF, and 3D HTML viewer.
    """
    from debim.importer import import_ifc_to_manifest

    manifest = import_ifc_to_manifest(ifc_path)
    raw = manifest.model_dump(mode="json", by_alias=True, exclude_none=True)
    doc = Document(data=raw)
    if output_path is not None:
        doc.saveas(output_path)
    return doc
