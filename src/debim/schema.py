"""
Pydantic v2 data models for project.yaml schema and manifest validation logic.
"""

import json
import math
from pathlib import Path
import re
from typing import Annotated, Any, ClassVar, Dict, List, Literal, Optional, Tuple, Union
import yaml
from debim.compat import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    PrivateAttr,
    RootModel,
    Tag,
    field_validator,
    model_validator,
)
from debim.loader import expand_module_instances, load_debim_file, load_manifest, resolve_default_manifest_path


class Units(BaseModel):
    length: str = "METER"
    area: str = "SQUARE_METER"
    volume: str = "CUBIC_METER"


class RevisionEntry(BaseModel):
    no: str
    date: str
    description: str
    by: Optional[str] = None


class CRSConfig(BaseModel):
    model_config = ConfigDict(extra="allow")
    epsg: int = 32647
    name: Optional[str] = "WGS 84 / UTM zone 47N"
    geodetic_datum: Optional[str] = "WGS 84"
    easting: float = 0.0
    northing: float = 0.0
    elevation: float = 0.0
    rotation: float = 0.0  # degrees clockwise from Grid North
    scale: float = 1.0


class ProjectInfo(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    name: str
    building_name: Optional[str] = None
    description: Optional[str] = None
    site_location: Optional[str] = None
    organization: Optional[str] = None
    author: Optional[str] = None
    approved_by: Optional[str] = None
    architect_name: Optional[str] = None
    architect_license: Optional[str] = None
    engineer_name: Optional[str] = None
    engineer_license: Optional[str] = None
    engineer_role: Optional[str] = None
    revisions: List[RevisionEntry] = Field(default_factory=list)
    units: Units = Field(default_factory=Units)
    crs: Optional[CRSConfig] = None


class Storey(BaseModel):
    id: str
    name: str
    elevation: float
    height: float


MarineFacilityType = Literal["PORT", "WATERWAY", "CANAL", "USERDEFINED"]


class MarineFacilityPlacement(BaseModel):
    storey: Optional[str] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    elevation: Optional[float] = None
    boundary: Optional[List[Tuple[float, float]]] = None


class IfcMarineFacility(BaseModel):
    class_: Literal["IfcMarineFacility"] = Field(alias="class", default="IfcMarineFacility")
    tag: str
    name: Optional[str] = None
    predefined_type: MarineFacilityType = "PORT"
    elevation: Optional[float] = 0.0
    boundary: Optional[List[Tuple[float, float]]] = None
    placement: Optional[MarineFacilityPlacement] = None
    layer: Optional[str] = None


class SpatialStructure(BaseModel):
    storeys: List[Storey] = Field(default_factory=list)
    marine_facilities: Optional[List[IfcMarineFacility]] = None


class SubGrids(BaseModel):
    axes_x: Dict[str, Union[float, str]] = Field(default_factory=dict)
    axes_y: Dict[str, Union[float, str]] = Field(default_factory=dict)

    @field_validator("axes_x", "axes_y", mode="before")
    @classmethod
    def convert_keys_to_string(cls, v):
        if isinstance(v, dict):
            return {str(k): val for k, val in v.items()}
        return v


class RadialGrid(BaseModel):
    origin: Tuple[float, float] = (0.0, 0.0)
    axes_r: Dict[str, float] = Field(default_factory=dict)
    axes_theta: Dict[str, float] = Field(default_factory=dict)

    @field_validator("axes_r", "axes_theta", mode="before")
    @classmethod
    def convert_keys_to_string(cls, v):
        if isinstance(v, dict):
            return {str(k): float(val) for k, val in v.items()}
        return v


class Grids(BaseModel):
    axes_x: Dict[str, float] = Field(default_factory=dict)
    axes_y: Dict[str, float] = Field(default_factory=dict)
    sub_grids: Optional[SubGrids] = None
    radial: Optional[RadialGrid] = None
    radial_grids: Dict[str, RadialGrid] = Field(default_factory=dict)

    @field_validator("axes_x", "axes_y", mode="before")
    @classmethod
    def convert_keys_to_string(cls, v):
        if isinstance(v, dict):
            return {str(k): float(val) for k, val in v.items()}
        return v


class BoxProfile(BaseModel):
    shape: Literal["BOX"] = "BOX"
    width: float
    depth: float


class CircularProfile(BaseModel):
    shape: Literal["CIRCULAR"] = "CIRCULAR"
    radius: Optional[float] = None
    diameter: Optional[float] = None

    @model_validator(mode="after")
    def compute_radius_diameter(self) -> "CircularProfile":
        if self.diameter is None and self.radius is None:
            raise ValueError("Either 'diameter' or 'radius' must be provided for CircularProfile.")
        if self.diameter is not None and self.radius is None:
            self.radius = self.diameter / 2.0
        elif self.radius is not None and self.diameter is None:
            self.diameter = self.radius * 2.0
        return self

    @property
    def width(self) -> float:
        return self.diameter or (self.radius * 2.0 if self.radius else 0.0)

    @property
    def depth(self) -> float:
        return self.diameter or (self.radius * 2.0 if self.radius else 0.0)


class EllipseProfile(BaseModel):
    shape: Literal["ELLIPSE"] = "ELLIPSE"
    semi_major_axis: Optional[float] = None
    semi_minor_axis: Optional[float] = None
    major_diameter: Optional[float] = None
    minor_diameter: Optional[float] = None

    @model_validator(mode="after")
    def compute_semi_axes(self) -> "EllipseProfile":
        if self.semi_major_axis is None and self.major_diameter is None:
            raise ValueError("Either 'semi_major_axis' or 'major_diameter' must be provided for EllipseProfile.")
        if self.semi_minor_axis is None and self.minor_diameter is None:
            raise ValueError("Either 'semi_minor_axis' or 'minor_diameter' must be provided for EllipseProfile.")

        if self.semi_major_axis is None and self.major_diameter is not None:
            self.semi_major_axis = self.major_diameter / 2.0
        elif self.major_diameter is None and self.semi_major_axis is not None:
            self.major_diameter = self.semi_major_axis * 2.0

        if self.semi_minor_axis is None and self.minor_diameter is not None:
            self.semi_minor_axis = self.minor_diameter / 2.0
        elif self.minor_diameter is None and self.semi_minor_axis is not None:
            self.minor_diameter = self.semi_minor_axis * 2.0

        return self

    @property
    def width(self) -> float:
        return self.major_diameter or (self.semi_major_axis * 2.0 if self.semi_major_axis else 0.0)

    @property
    def depth(self) -> float:
        return self.minor_diameter or (self.semi_minor_axis * 2.0 if self.semi_minor_axis else 0.0)


def parse_steel_section_spec(section: str) -> dict:
    """Parse standard steel section text into geometric dimensions in meters."""
    s = section.strip().upper().replace(" ", "").replace("-", "")
    # H or I: e.g. H200X200X8X12, I300X150X6.5X9, W310X60 (if 4 params)
    m = re.match(r"^[HIW]([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)$", s)
    if m:
        h, b, tw, tf = map(float, m.groups())
        return {
            "overall_depth": h / 1000.0,
            "overall_width": b / 1000.0,
            "web_thickness": tw / 1000.0,
            "flange_thickness": tf / 1000.0,
        }

    # C or Channel: e.g. C150X75X6.5X10 or C150X75X9X12.5 or C75X40X5X7
    m = re.match(r"^[CU]([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)$", s)
    if m:
        d, bf, tw, tf = map(float, m.groups())
        return {
            "depth": d / 1000.0,
            "flange_width": bf / 1000.0,
            "web_thickness": tw / 1000.0,
            "flange_thickness": tf / 1000.0,
        }

    # L or Angle: e.g. L50X50X5 or L100X75X8
    m = re.match(r"^L([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)$", s)
    if m:
        d, w, t = map(float, m.groups())
        return {
            "depth": d / 1000.0,
            "width": w / 1000.0,
            "thickness": t / 1000.0,
        }

    # T: e.g. T150X150X6X9
    m = re.match(r"^T([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)$", s)
    if m:
        d, bf, tw, tf = map(float, m.groups())
        return {
            "depth": d / 1000.0,
            "flange_width": bf / 1000.0,
            "web_thickness": tw / 1000.0,
            "flange_thickness": tf / 1000.0,
        }

    # RHS / SHS / Box: e.g. RHS100X50X3.2 or SHS100X100X4.5 or BOX150X150X6
    m = re.match(r"^(?:RHS|SHS|BOX)?([0-9.]+)[X*]([0-9.]+)[X*]([0-9.]+)$", s)
    if m:
        d, w, t = map(float, m.groups())
        return {
            "depth": d / 1000.0,
            "width": w / 1000.0,
            "wall_thickness": t / 1000.0,
        }

    # CHS / Pipe / Circular Hollow: e.g. CHS114.3X4.5, PIPE100X4, CIRCULAR_HOLLOW_D600, D600
    s_clean = s.replace("_", "")
    m = re.match(r"^(?:CHS|PIPE|CIRCULARHOLLOWD|CIRCULARHOLLOW|D)?([0-9.]+)(?:[X*]([0-9.]+))?$", s_clean)
    if m:
        dia = float(m.group(1))
        t = float(m.group(2)) if m.group(2) else 20.0
        return {
            "diameter": dia / 1000.0,
            "radius": dia / 2000.0,
            "wall_thickness": t / 1000.0,
        }

    return {}


class IShapeProfile(BaseModel):
    shape: Literal["ISHAPE", "I", "H"] = "ISHAPE"
    overall_depth: Optional[float] = None
    overall_width: Optional[float] = None
    web_thickness: Optional[float] = None
    flange_thickness: Optional[float] = None
    fillet_radius: Optional[float] = None
    section: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_ishape_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "width" in data and "overall_width" not in data:
                data["overall_width"] = data["width"]
            if "depth" in data and "overall_depth" not in data:
                data["overall_depth"] = data["depth"]
            sec = data.get("section")
            if sec:
                parsed = parse_steel_section_spec(sec)
                for k, v in parsed.items():
                    if k not in data or data[k] is None:
                        data[k] = v
        return data

    @model_validator(mode="after")
    def validate_ishape(self) -> "IShapeProfile":
        if (
            self.overall_depth is None
            or self.overall_width is None
            or self.web_thickness is None
            or self.flange_thickness is None
        ):
            raise ValueError(
                "IShapeProfile requires 'overall_depth', 'overall_width', 'web_thickness', and 'flange_thickness' (or a valid 'section' spec e.g. H200X200X8X12)."
            )
        return self

    @property
    def width(self) -> float:
        return self.overall_width or 0.0

    @property
    def depth(self) -> float:
        return self.overall_depth or 0.0


class LShapeProfile(BaseModel):
    shape: Literal["LSHAPE", "L"] = "LSHAPE"
    depth: Optional[float] = None
    width: Optional[float] = None
    thickness: Optional[float] = None
    fillet_radius: Optional[float] = None
    edge_radius: Optional[float] = None
    section: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_lshape_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            sec = data.get("section")
            if sec:
                parsed = parse_steel_section_spec(sec)
                for k, v in parsed.items():
                    if k not in data or data[k] is None:
                        data[k] = v
            if "depth" in data and ("width" not in data or data["width"] is None):
                data["width"] = data["depth"]
        return data

    @model_validator(mode="after")
    def validate_lshape(self) -> "LShapeProfile":
        if self.depth is None or self.width is None or self.thickness is None:
            raise ValueError(
                "LShapeProfile requires 'depth', 'width', and 'thickness' (or a valid 'section' spec e.g. L50X50X5)."
            )
        return self


class UShapeProfile(BaseModel):
    shape: Literal["USHAPE", "U", "CSHAPE", "C"] = "USHAPE"
    depth: Optional[float] = None
    flange_width: Optional[float] = None
    web_thickness: Optional[float] = None
    flange_thickness: Optional[float] = None
    fillet_radius: Optional[float] = None
    edge_radius: Optional[float] = None
    section: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_ushape_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "width" in data and "flange_width" not in data:
                data["flange_width"] = data["width"]
            sec = data.get("section")
            if sec:
                parsed = parse_steel_section_spec(sec)
                for k, v in parsed.items():
                    if k not in data or data[k] is None:
                        data[k] = v
        return data

    @model_validator(mode="after")
    def validate_ushape(self) -> "UShapeProfile":
        if (
            self.depth is None
            or self.flange_width is None
            or self.web_thickness is None
            or self.flange_thickness is None
        ):
            raise ValueError(
                "UShapeProfile requires 'depth', 'flange_width', 'web_thickness', and 'flange_thickness' (or a valid 'section' spec e.g. C150X75X6.5X10)."
            )
        return self

    @property
    def width(self) -> float:
        return self.flange_width or 0.0


class TShapeProfile(BaseModel):
    shape: Literal["TSHAPE", "T"] = "TSHAPE"
    depth: Optional[float] = None
    flange_width: Optional[float] = None
    web_thickness: Optional[float] = None
    flange_thickness: Optional[float] = None
    fillet_radius: Optional[float] = None
    section: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_tshape_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "width" in data and "flange_width" not in data:
                data["flange_width"] = data["width"]
            sec = data.get("section")
            if sec:
                parsed = parse_steel_section_spec(sec)
                for k, v in parsed.items():
                    if k not in data or data[k] is None:
                        data[k] = v
        return data

    @model_validator(mode="after")
    def validate_tshape(self) -> "TShapeProfile":
        if (
            self.depth is None
            or self.flange_width is None
            or self.web_thickness is None
            or self.flange_thickness is None
        ):
            raise ValueError(
                "TShapeProfile requires 'depth', 'flange_width', 'web_thickness', and 'flange_thickness' (or a valid 'section' spec e.g. T150X150X6X9)."
            )
        return self

    @property
    def width(self) -> float:
        return self.flange_width or 0.0


class RectangleHollowProfile(BaseModel):
    shape: Literal["RHS", "RECTANGLE_HOLLOW", "BOX_HOLLOW"] = "RHS"
    width: Optional[float] = None
    depth: Optional[float] = None
    wall_thickness: Optional[float] = None
    inner_fillet_radius: Optional[float] = None
    outer_fillet_radius: Optional[float] = None
    section: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_rhs_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            sec = data.get("section")
            if sec:
                parsed = parse_steel_section_spec(sec)
                for k, v in parsed.items():
                    if k not in data or data[k] is None:
                        data[k] = v
        return data

    @model_validator(mode="after")
    def validate_rhs(self) -> "RectangleHollowProfile":
        if self.width is None or self.depth is None or self.wall_thickness is None:
            raise ValueError(
                "RectangleHollowProfile requires 'width', 'depth', and 'wall_thickness' (or a valid 'section' spec e.g. RHS100X50X3.2)."
            )
        return self


class CircleHollowProfile(BaseModel):
    shape: Literal["CHS", "CIRCLE_HOLLOW", "PIPE_HOLLOW"] = "CHS"
    radius: Optional[float] = None
    diameter: Optional[float] = None
    wall_thickness: Optional[float] = None
    section: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_chs_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            sec = data.get("section")
            if sec:
                parsed = parse_steel_section_spec(sec)
                for k, v in parsed.items():
                    if k not in data or data[k] is None:
                        data[k] = v
        return data

    @model_validator(mode="after")
    def compute_chs_dimensions(self) -> "CircleHollowProfile":
        if self.diameter is None and self.radius is None:
            raise ValueError(
                "Either 'diameter' or 'radius' must be provided for CircleHollowProfile (or a valid 'section' spec e.g. CHS114.3X4.5)."
            )
        if self.wall_thickness is None:
            raise ValueError("CircleHollowProfile requires 'wall_thickness'.")
        if self.diameter is not None and self.radius is None:
            self.radius = self.diameter / 2.0
        elif self.radius is not None and self.diameter is None:
            self.diameter = self.radius * 2.0
        return self

    @property
    def width(self) -> float:
        return self.diameter or (self.radius * 2.0 if self.radius else 0.0)

    @property
    def depth(self) -> float:
        return self.diameter or (self.radius * 2.0 if self.radius else 0.0)


class ArbitraryProfile(BaseModel):
    shape: Literal[
        "ARBITRARY",
        "ARBITRARY_CLOSED",
        "POLYGON",
        "ARBITRARY_WITH_VOIDS",
    ] = "ARBITRARY"
    points: Optional[List[List[float]]] = None
    outer_curve: Optional[List[List[float]]] = None
    voids: Optional[List[List[List[float]]]] = None
    inner_curves: Optional[List[List[List[float]]]] = None
    linear_mass: Optional[float] = None
    section: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_arbitrary_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            pts = data.get("points") or data.get("outer_curve")
            if pts:
                normalized_pts = []
                for pt in pts:
                    if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                        normalized_pts.append([float(pt[0]), float(pt[1])])
                data["points"] = normalized_pts
                data["outer_curve"] = normalized_pts

            vds = data.get("voids") or data.get("inner_curves")
            if vds:
                normalized_vds = []
                for loop in vds:
                    if isinstance(loop, (list, tuple)):
                        normalized_loop = []
                        for pt in loop:
                            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                                normalized_loop.append([float(pt[0]), float(pt[1])])
                        normalized_vds.append(normalized_loop)
                data["voids"] = normalized_vds
                data["inner_curves"] = normalized_vds
        return data

    @model_validator(mode="after")
    def validate_arbitrary(self) -> "ArbitraryProfile":
        pts = self.points or self.outer_curve
        if not pts or len(pts) < 3:
            raise ValueError(
                "ArbitraryProfile requires 'points' or 'outer_curve' with at least 3 2D points."
            )
        vds = self.voids or self.inner_curves
        if vds:
            for i, v in enumerate(vds):
                if len(v) < 3:
                    raise ValueError(
                        f"ArbitraryProfile void loop at index {i} must have at least 3 2D points."
                    )
        return self

    @property
    def width(self) -> float:
        pts = self.points or self.outer_curve
        if not pts:
            return 0.0
        xs = [p[0] for p in pts]
        return max(xs) - min(xs)

    @property
    def depth(self) -> float:
        pts = self.points or self.outer_curve
        if not pts:
            return 0.0
        ys = [p[1] for p in pts]
        return max(ys) - min(ys)


Profile = Annotated[
    Union[
        BoxProfile,
        CircularProfile,
        EllipseProfile,
        IShapeProfile,
        LShapeProfile,
        UShapeProfile,
        TShapeProfile,
        RectangleHollowProfile,
        CircleHollowProfile,
        ArbitraryProfile,
    ],
    Field(discriminator="shape"),
]


class SweptDiskSolid(BaseModel):
    type: Literal["SWEPT_DISK"] = "SWEPT_DISK"
    directrix: List[List[float]]
    radius: float
    inner_radius: Optional[float] = None

    @field_validator("directrix", mode="before")
    @classmethod
    def convert_directrix_points(cls, v):
        if isinstance(v, (list, tuple)):
            res = []
            for pt in v:
                if isinstance(pt, (list, tuple)):
                    res.append([float(x) for x in pt])
                else:
                    res.append(pt)
            return res
        return v

    @model_validator(mode="after")
    def validate_swept_disk(self) -> "SweptDiskSolid":
        if self.radius <= 0:
            raise ValueError("Radius must be positive for SweptDiskSolid.")
        if self.inner_radius is not None:
            if self.inner_radius < 0:
                raise ValueError("Inner radius cannot be negative.")
            if self.inner_radius >= self.radius:
                raise ValueError("Inner radius must be strictly less than outer radius.")
        if not self.directrix or len(self.directrix) < 2:
            raise ValueError("Directrix must contain at least 2 3D points.")
        for pt in self.directrix:
            if len(pt) < 3:
                raise ValueError("Directrix points must be 3D coordinates [x, y, z].")
        return self


class RevolvedAreaSolid(BaseModel):
    type: Literal["REVOLVED_AREA"] = "REVOLVED_AREA"
    profile: Profile
    axis_point: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    axis_direction: Tuple[float, float, float] = (0.0, 0.0, 1.0)
    revolution_angle: float = 360.0

    @field_validator("axis_point", "axis_direction", mode="before")
    @classmethod
    def convert_tuple_3d(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v

    @model_validator(mode="after")
    def validate_revolved_area(self) -> "RevolvedAreaSolid":
        if self.revolution_angle <= 0 or self.revolution_angle > 360.0:
            raise ValueError("Revolution angle must be between 0 and 360 degrees.")
        dir_len = math.sqrt(sum(x * x for x in self.axis_direction))
        if dir_len < 1e-9:
            raise ValueError("Axis direction vector cannot be zero.")
        return self


Solid = Annotated[
    Union[
        SweptDiskSolid,
        RevolvedAreaSolid,
    ],
    Field(discriminator="type"),
]



def _coerce_position_3d(v: Any) -> Any:
    """Normalize [x, y] or [x, y, z] position vectors into a 3-float tuple."""
    if isinstance(v, (list, tuple)):
        if len(v) == 2:
            return (float(v[0]), float(v[1]), 0.0)
        if len(v) == 3:
            return (float(v[0]), float(v[1]), float(v[2]))
    return v


# Column placement & element
class ColumnPlacement(BaseModel):
    grid: Optional[Tuple[str, str]] = None
    position: Optional[Tuple[float, float, float]] = None
    storey: Optional[str] = None
    base_storey: Optional[str] = None
    top_storey: Optional[str] = None
    base_elevation: Optional[float] = None
    top_elevation: Optional[float] = None
    height: Optional[float] = None
    top_grid: Optional[Tuple[str, str]] = None
    offset_base: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    offset_top: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    offset_x: Optional[float] = 0.0
    offset_y: Optional[float] = 0.0
    inclination_angle: Optional[float] = None
    rotation_deg: Optional[float] = None

    @field_validator("grid", "top_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", mode="before")
    @classmethod
    def convert_position_3d(cls, v):
        return _coerce_position_3d(v)

    @field_validator("offset_base", "offset_top", mode="before")
    @classmethod
    def convert_offset_tuple(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v

    @model_validator(mode="after")
    def validate_grid_or_position(self) -> "ColumnPlacement":
        if self.grid is None and self.position is None:
            raise ValueError("ColumnPlacement requires either 'grid' or 'position'.")
        if self.base_storey is None and self.storey is not None:
            self.base_storey = self.storey
        return self


class ColumnReinforcement(BaseModel):
    main: Optional[str] = None
    stirrups: Optional[str] = None


class IfcColumn(BaseModel):
    """
    Deterministic Column Element.

    Anchor Point: BOTTOM-CENTER ([width, depth])
    Dimension Keys: width, depth
    """
    ANCHOR_POINT: ClassVar[str] = "BOTTOM-CENTER"
    DIMENSION_KEYS: ClassVar[List[str]] = ["width", "depth"]

    class_: Literal["IfcColumn"] = Field(alias="class", default="IfcColumn")
    tag: str
    material: str
    profile: Profile
    placement: ColumnPlacement
    reinforcement: Optional[ColumnReinforcement] = None
    layer: Optional[str] = None


class FootingProfile(BaseModel):
    shape: Literal["BOX"] = "BOX"
    width: float
    depth: float
    thickness: float


class FootingPlacement(BaseModel):
    grid: Optional[Tuple[str, str]] = None
    position: Optional[Tuple[float, float, float]] = None
    storey: str
    offset_x: Optional[float] = 0.0
    offset_y: Optional[float] = 0.0
    offset_z: float = 0.00

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", mode="before")
    @classmethod
    def convert_position_3d(cls, v):
        return _coerce_position_3d(v)

    @model_validator(mode="after")
    def validate_grid_or_position(self) -> "FootingPlacement":
        if self.grid is None and self.position is None:
            raise ValueError("FootingPlacement requires either 'grid' or 'position'.")
        return self


class FootingReinforcement(BaseModel):
    mesh_x: Optional[str] = None
    mesh_y: Optional[str] = None


class PileProfile(BaseModel):
    shape: Literal["HEXAGONAL", "I_SHAPE", "CIRCULAR", "SQUARE", "BOX", "ELLIPSE"] = "HEXAGONAL"
    dimension: Optional[float] = None  # Diameter, width, or depth (m)
    width: Optional[float] = None
    depth: Optional[float] = None
    radius: Optional[float] = None
    diameter: Optional[float] = None
    semi_major_axis: Optional[float] = None
    semi_minor_axis: Optional[float] = None


class FootingPiles(BaseModel):
    count: int
    profile: Optional[Union[PileProfile, BoxProfile, CircularProfile, EllipseProfile]] = None
    length: float  # Length per pile (m)
    material: Optional[str] = None
    spacing: Optional[float] = None  # Spacing between piles if applicable (m)


class FootingSubstructureConfig(BaseModel):
    lean_concrete: bool = True
    lean_thickness: float = 0.05
    sand_bedding: bool = True
    sand_thickness: float = 0.10
    excavation: bool = True
    excavation_depth: Optional[float] = None
    excavation_working_space: float = 0.14


class IfcFooting(BaseModel):
    class_: Literal["IfcFooting"] = Field(alias="class", default="IfcFooting")
    tag: str
    material: str
    profile: FootingProfile
    placement: FootingPlacement
    reinforcement: Optional[FootingReinforcement] = None
    piles: Optional[FootingPiles] = None
    substructure: Optional[FootingSubstructureConfig] = Field(default_factory=FootingSubstructureConfig)
    layer: Optional[str] = None


class BeamWaypoint(BaseModel):
    grid: Optional[Tuple[str, str]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    x: Optional[float] = None
    y: Optional[float] = None
    z: Optional[float] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


# Beam placement & element
class BeamPlacement(BaseModel):
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    from_pos: Optional[Tuple[float, float, float]] = None
    to_pos: Optional[Tuple[float, float, float]] = None
    storey: str
    offset_z: float = 0.00
    to_storey: Optional[str] = None
    to_offset_z: Optional[float] = None
    waypoints: Optional[List[BeamWaypoint]] = None
    curve: Optional[Dict[str, Any]] = None
    support_type: Optional[Literal["PINNED", "FIXED", "SOIL_BEARING", "CANTILEVER"]] = None
    allow_cantilever: Optional[bool] = False
    cantilever: Optional[bool] = None
    cantilever_end: Optional[Literal["START", "END", "BOTH"]] = None

    @field_validator("from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("from_pos", "to_pos", mode="before")
    @classmethod
    def convert_pos_3d(cls, v):
        return _coerce_position_3d(v)

    @field_validator("support_type", "cantilever_end", mode="before")
    @classmethod
    def upper_support_string(cls, v):
        if isinstance(v, str):
            return v.upper()
        return v

    @model_validator(mode="after")
    def validate_endpoints(self) -> "BeamPlacement":
        if self.from_grid is None and self.from_pos is None:
            raise ValueError("BeamPlacement requires either 'from_grid' or 'from_pos'.")
        if self.to_grid is None and self.to_pos is None:
            raise ValueError("BeamPlacement requires either 'to_grid' or 'to_pos'.")
        return self


class BeamReinforcement(BaseModel):
    main_top: Optional[str] = None
    main_bottom: Optional[str] = None
    stirrups: Optional[str] = None


class IfcBeam(BaseModel):
    """
    Deterministic Beam Element.

    Anchor Point: TOP-CENTERLINE ([width, depth])
    Dimension Keys: width, depth
    """
    ANCHOR_POINT: ClassVar[str] = "TOP-CENTERLINE"
    DIMENSION_KEYS: ClassVar[List[str]] = ["width", "depth"]

    class_: Literal["IfcBeam"] = Field(alias="class", default="IfcBeam")
    tag: str
    material: str
    profile: Profile
    placement: BeamPlacement
    reinforcement: Optional[BeamReinforcement] = None
    pitch_deg: Optional[float] = None
    cantilever: Optional[bool] = None
    structural: Optional[bool] = None
    layer: Optional[str] = None


class IfcMember(BaseModel):
    """
    Deterministic Member Element (Structural Bracing, Truss Member, Rafter, Purlin).

    Anchor Point: CENTERLINE
    Dimension Keys: width, depth
    """
    ANCHOR_POINT: ClassVar[str] = "CENTERLINE"
    DIMENSION_KEYS: ClassVar[List[str]] = ["width", "depth"]

    class_: Literal["IfcMember"] = Field(alias="class", default="IfcMember")
    tag: str
    material: str
    profile: Profile
    placement: BeamPlacement
    pitch_deg: Optional[float] = None
    cantilever: Optional[bool] = None
    structural: Optional[bool] = None
    layer: Optional[str] = None


# Wall children (Doors / Windows)
class Dimensions(BaseModel):
    width: float
    depth: Optional[float] = None
    height: float


class ClearanceEnvelope(BaseModel):
    front: Optional[float] = 0.0
    back: Optional[float] = 0.0
    left: Optional[float] = 0.0
    right: Optional[float] = 0.0


class FurnitureVariable(BaseModel):
    class_: Literal["IfcTypeProduct", "IfcFurnitureType", "Variable"] = Field(alias="class", default="Variable")
    tag: Optional[str] = None
    name: Optional[str] = None
    dimensions: Dimensions
    clearance: Optional[ClearanceEnvelope] = None
    category: Optional[str] = None

    @property
    def total_width(self) -> float:
        left = self.clearance.left if self.clearance and self.clearance.left is not None else 0.0
        right = self.clearance.right if self.clearance and self.clearance.right is not None else 0.0
        return self.dimensions.width + left + right

    @property
    def total_depth(self) -> float:
        d = self.dimensions.depth if self.dimensions.depth is not None else self.dimensions.width
        front = self.clearance.front if self.clearance and self.clearance.front is not None else 0.0
        back = self.clearance.back if self.clearance and self.clearance.back is not None else 0.0
        return d + front + back

    @property
    def total_height(self) -> float:
        return self.dimensions.height

    def get_physical_area(self) -> float:
        d = self.dimensions.depth if self.dimensions.depth is not None else self.dimensions.width
        return self.dimensions.width * d

    def get_total_area(self) -> float:
        return self.total_width * self.total_depth

    def get_envelope_footprint(self) -> Dict[str, float]:
        d = self.dimensions.depth if self.dimensions.depth is not None else self.dimensions.width
        return {
            "physical_width": self.dimensions.width,
            "physical_depth": d,
            "physical_height": self.dimensions.height,
            "total_width": self.total_width,
            "total_depth": self.total_depth,
            "total_height": self.total_height,
            "physical_area": self.get_physical_area(),
            "total_area": self.get_total_area(),
        }


VariableDefinition = FurnitureVariable


STANDARD_FURNITURE_VARIABLES: Dict[str, FurnitureVariable] = {
    "BED_KING_6FT": FurnitureVariable(
        name="King Bed 6ft",
        dimensions=Dimensions(width=1.83, depth=1.98, height=0.90),
        clearance=ClearanceEnvelope(front=0.60, left=0.60, right=0.60, back=0.00),
        category="bedroom",
    ),
    "BED_QUEEN_5FT": FurnitureVariable(
        name="Queen Bed 5ft",
        dimensions=Dimensions(width=1.52, depth=1.98, height=0.90),
        clearance=ClearanceEnvelope(front=0.60, left=0.60, right=0.60, back=0.00),
        category="bedroom",
    ),
    "WARDROBE_2M": FurnitureVariable(
        name="Wardrobe 2m",
        dimensions=Dimensions(width=2.00, depth=0.60, height=2.20),
        clearance=ClearanceEnvelope(front=0.80, left=0.00, right=0.00, back=0.00),
        category="bedroom",
    ),
    "WORKING_DESK": FurnitureVariable(
        name="Working Desk",
        dimensions=Dimensions(width=1.20, depth=0.60, height=0.75),
        clearance=ClearanceEnvelope(front=0.80, left=0.00, right=0.00, back=0.00),
        category="office",
    ),
    "TOILET_STANDARD": FurnitureVariable(
        name="Standard Toilet",
        dimensions=Dimensions(width=0.45, depth=0.70, height=0.75),
        clearance=ClearanceEnvelope(front=0.60, left=0.20, right=0.20, back=0.00),
        category="bathroom",
    ),
    "SHOWER_ENCLOSURE": FurnitureVariable(
        name="Shower Enclosure",
        dimensions=Dimensions(width=0.90, depth=0.90, height=2.00),
        clearance=ClearanceEnvelope(front=0.60, left=0.00, right=0.00, back=0.00),
        category="bathroom",
    ),
    "DINING_TABLE_6SEAT": FurnitureVariable(
        name="Dining Table 6-Seat",
        dimensions=Dimensions(width=1.60, depth=0.90, height=0.75),
        clearance=ClearanceEnvelope(front=0.90, back=0.90, left=0.80, right=0.80),
        category="kitchen",
    ),
    "CAR_SEDAN": FurnitureVariable(
        name="Sedan Car",
        dimensions=Dimensions(width=1.80, depth=4.80, height=1.50),
        clearance=ClearanceEnvelope(front=0.50, back=0.50, left=0.60, right=0.60),
        category="parking",
    ),
}


def _normalize_opening_data(data: Any) -> Any:
    """Normalize Rust .debim opening fields (overall_width/overall_height/placement.offset_x) to Pydantic format."""
    if not isinstance(data, dict):
        return data
    data = dict(data)
    if "dimensions" not in data or data["dimensions"] is None:
        w = data.get("overall_width") if data.get("overall_width") is not None else data.get("width")
        h = data.get("overall_height") if data.get("overall_height") is not None else data.get("height")
        if w is not None and h is not None:
            dims: Dict[str, Any] = {"width": w, "height": h}
            if data.get("depth") is not None:
                dims["depth"] = data["depth"]
            data["dimensions"] = dims
    placement = data.get("placement")
    if isinstance(placement, dict):
        if data.get("offset_distance") is None:
            if placement.get("offset_x") is not None:
                data["offset_distance"] = placement["offset_x"]
            elif placement.get("offset_distance") is not None:
                data["offset_distance"] = placement["offset_distance"]
        if data.get("at_grid") is None and placement.get("grid") is not None:
            data["at_grid"] = placement["grid"]
        if data.get("host_wall") is None and placement.get("host_wall") is not None:
            data["host_wall"] = placement["host_wall"]
        if data.get("offset_distance") is None and data.get("at_grid") is None:
            data["offset_distance"] = 0.0
    return data


class IfcDoor(BaseModel):
    class_: Literal["IfcDoor"] = Field(alias="class", default="IfcDoor")
    tag: str
    material: Optional[str] = None
    dimensions: Dimensions
    overall_width: Optional[float] = None
    overall_height: Optional[float] = None
    offset_distance: Optional[float] = None
    at_grid: Optional[Union[str, Tuple[str, str], List[str]]] = None
    placement: Optional[Dict[str, Any]] = None
    sill_height: float = 0.00
    frame_thickness: Optional[float] = None
    operation_type: Optional[str] = None
    flipped: bool = False
    host_wall: Optional[str] = None
    span_storeys: Optional[List[str]] = None
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def normalize_rust_fields(cls, data: Any) -> Any:
        return _normalize_opening_data(data)

    @model_validator(mode="after")
    def validate_positioning(self) -> "IfcDoor":
        if self.offset_distance is None and self.at_grid is None:
            raise ValueError(f"Door '{self.tag}' must specify either 'offset_distance' or 'at_grid'")
        return self


class IfcWindow(BaseModel):
    class_: Literal["IfcWindow"] = Field(alias="class", default="IfcWindow")
    tag: str
    material: Optional[str] = None
    dimensions: Dimensions
    overall_width: Optional[float] = None
    overall_height: Optional[float] = None
    offset_distance: Optional[float] = None
    at_grid: Optional[Union[str, Tuple[str, str], List[str]]] = None
    placement: Optional[Dict[str, Any]] = None
    sill_height: float = 0.00
    frame_thickness: Optional[float] = None
    operation_type: Optional[str] = None
    flipped: bool = False
    host_wall: Optional[str] = None
    span_storeys: Optional[List[str]] = None
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def normalize_rust_fields(cls, data: Any) -> Any:
        return _normalize_opening_data(data)

    @model_validator(mode="after")
    def validate_positioning(self) -> "IfcWindow":
        if self.offset_distance is None and self.at_grid is None:
            raise ValueError(f"Window '{self.tag}' must specify either 'offset_distance' or 'at_grid'")
        return self


WallChild = Annotated[Union[IfcDoor, IfcWindow], Field(discriminator="class_")]


# Wall placement & element
class WallPlacement(BaseModel):
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    from_pos: Optional[Tuple[float, float, float]] = None
    to_pos: Optional[Tuple[float, float, float]] = None
    storey: str
    offset_x: Optional[float] = 0.0
    offset_y: Optional[float] = 0.0
    # Optional curved-wall (circular arc) parameters
    radius: Optional[float] = Field(default=None, gt=0, description="Arc radius in meters for a curved wall")
    arc_direction: Optional[Literal["ccw", "cw"]] = Field(default="ccw", description="Arc sweep direction: 'ccw' or 'cw'")
    large_arc: bool = Field(default=False, description="If true, select the major arc (> 180 deg) when radius is specified")
    bulge: Optional[float] = Field(default=None, description="DXF-style bulge = tan(sweep_angle / 4); positive=CCW, negative=CW")
    mid_grid: Optional[Tuple[str, str]] = Field(default=None, description="Optional midpoint grid for 3-point curved wall")
    mid_pos: Optional[Tuple[float, float, float]] = Field(default=None, description="Optional midpoint [x, y, z] for 3-point curved wall")
    arc_segments: int = Field(default=24, ge=3, le=256, description="Tessellation segment count for curved wall geometry")

    @field_validator("from_grid", "to_grid", "mid_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("from_pos", "to_pos", "mid_pos", mode="before")
    @classmethod
    def convert_pos_3d(cls, v):
        return _coerce_position_3d(v)

    @model_validator(mode="after")
    def validate_endpoints(self) -> "WallPlacement":
        if self.from_grid is None and self.from_pos is None:
            raise ValueError("WallPlacement requires either 'from_grid' or 'from_pos'.")
        if self.to_grid is None and self.to_pos is None:
            raise ValueError("WallPlacement requires either 'to_grid' or 'to_pos'.")
        if self.radius is not None and self.from_pos is not None and self.to_pos is not None:
            chord = math.hypot(self.to_pos[0] - self.from_pos[0], self.to_pos[1] - self.from_pos[1])
            if chord > 1e-9 and self.radius < 0.5 * chord - 1e-6:
                raise ValueError(
                    f"WallPlacement arc radius ({self.radius}m) cannot be smaller than half the chord length ({0.5 * chord:.4f}m)."
                )
        return self


PlasterType = Literal["BOTH", "INTERIOR", "EXTERIOR", "NONE"]
WallFinishType = Literal["PAINT", "TILES", "NONE"]


class WallFinishesConfig(BaseModel):
    plaster: PlasterType = "BOTH"
    interior_finish: WallFinishType = "PAINT"
    exterior_finish: WallFinishType = "PAINT"
    tile_height: Optional[float] = None


class WallLayer(BaseModel):
    name: Optional[str] = None
    material: str
    thickness: float = Field(..., gt=0, description="Layer thickness in meters (e.g. 0.075)")
    function: Optional[Literal["structure", "insulation", "finish", "substrate", "membrane"]] = "structure"
    unit_cost_ref: Optional[str] = None


class IfcWall(BaseModel):
    """
    Deterministic Wall Element.

    Anchor Point: BOTTOM-START-CENTERLINE ([thickness, height])
    Dimension Keys: thickness, height
    """
    ANCHOR_POINT: ClassVar[str] = "BOTTOM-START-CENTERLINE"
    DIMENSION_KEYS: ClassVar[List[str]] = ["thickness", "height"]

    class_: Literal["IfcWall"] = Field(alias="class", default="IfcWall")
    tag: str
    material: Optional[str] = None
    thickness: Optional[float] = Field(default=None, description="Wall thickness in meters. Anchor: BOTTOM-START-CENTERLINE")
    height: Optional[float] = Field(default=None, description="Wall height in meters. Anchor: BOTTOM-START-CENTERLINE (inherits storey height if omitted)")
    height_start: Optional[float] = Field(default=None, description="Optional wall height at start_point (s=0) for sloped walls.")
    height_end: Optional[float] = Field(default=None, description="Optional wall height at end_point (s=length) for sloped walls.")
    top_profile: Optional[List[Tuple[float, float]]] = Field(
        default=None,
        description="Optional piecewise-linear wall top profile [(s, height), ...] along wall length (0..length).",
    )
    clip_to_roof: Optional[str] = Field(
        default=None,
        description="Optional IfcRoof tag to automatically trim the wall top profile against roof planes.",
    )
    placement: WallPlacement
    children: List[WallChild] = Field(default_factory=list)
    finishes: Optional[WallFinishesConfig] = None
    surface_detail: Optional[Dict[str, Any]] = None
    layer: Optional[str] = None
    layers: Optional[List[WallLayer]] = None

    @model_validator(mode="after")
    def validate_wall_specs(self) -> "IfcWall":
        if self.layers:
            computed_thk = sum(l.thickness for l in self.layers)
            if self.thickness is None:
                self.thickness = round(computed_thk, 5)
            if self.material is None:
                self.material = self.layers[0].material
        else:
            if self.thickness is None:
                raise ValueError(f"Wall '{self.tag}' must specify either 'thickness' or 'layers'")
            if self.material is None:
                raise ValueError(f"Wall '{self.tag}' must specify 'material' when 'layers' is not used")
        return self


class SlabOpening(BaseModel):
    tag: Optional[str] = None
    purpose: Optional[str] = "VOID"  # e.g. "MEP_SHAFT", "STAIR", "ELEVATOR", "LIGHTWELL"
    grid: Optional[Tuple[str, str]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    width: Optional[float] = None
    length: Optional[float] = None
    boundary: Optional[List[Tuple[str, str]]] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid(cls, v):
        if isinstance(v, (list, tuple)) and len(v) == 2:
            return (str(v[0]), str(v[1]))
        return v

    @field_validator("boundary", mode="before")
    @classmethod
    def convert_boundary(cls, v):
        if isinstance(v, list):
            return [tuple(str(x) for x in pt) if isinstance(pt, (list, tuple)) else pt for pt in v]
        return v


# Slab placement & element
class SlabPlacement(BaseModel):
    boundary: List[Tuple[Union[str, float], Union[str, float]]]  # List of grid intersections or [x, y] coordinates forming polygon
    storey: str
    offset_z: float = 0.00
    elevation_offset: Optional[float] = 0.0
    voids: Optional[List[List[Tuple[str, str]]]] = None
    openings: Optional[List[SlabOpening]] = None
    boundary_offset: Optional[Union[float, Dict[str, Any]]] = None

    @field_validator("boundary", mode="before")
    @classmethod
    def convert_boundary_to_str(cls, v):
        if isinstance(v, list):
            return [
                tuple(
                    x if (isinstance(x, (int, float)) and not isinstance(x, bool)) else str(x)
                    for x in pt
                )
                if isinstance(pt, (list, tuple))
                else pt
                for pt in v
            ]
        return v

    @field_validator("voids", mode="before")
    @classmethod
    def convert_voids_to_str(cls, v):
        if isinstance(v, list):
            res = []
            for loop in v:
                if isinstance(loop, list):
                    res.append([tuple(str(x) for x in pt) if isinstance(pt, (list, tuple)) else pt for pt in loop])
                else:
                    res.append(loop)
            return res
        return v


class SlabReinforcement(BaseModel):
    mesh: Optional[str] = None  # e.g., "Wire Mesh Ø 4mm @ 0.20m" or "RB9 @ 0.20m"
    main_bottom: Optional[str] = None
    main_top: Optional[str] = None


class SlabFinishesConfig(BaseModel):
    floor_finish: Optional[Literal["TILES", "POLISHED_CONCRETE", "BARE", "WOOD_PARQUET"]] = None
    tile_spec: Optional[str] = None
    skirting: bool = False
    skirting_height: float = 0.10
    sand_bedding: bool = False
    sand_thickness: float = 0.10


class IfcSlab(BaseModel):
    """
    Deterministic Slab Element.

    Anchor Point: TOP-FINISH ([thickness])
    Dimension Keys: thickness
    """
    model_config = ConfigDict(populate_by_name=True)

    ANCHOR_POINT: ClassVar[str] = "TOP-FINISH"
    DIMENSION_KEYS: ClassVar[List[str]] = ["thickness"]

    class_: Literal["IfcSlab"] = Field(alias="class", default="IfcSlab")
    tag: str
    material: str
    thickness: float = Field(..., description="Slab thickness in meters. Anchor: TOP-FINISH")
    slab_type: Literal["SOLID", "PRECAST_PLANK", "TOPPING", "GROUND_SLAB"] = "SOLID"
    elevation_offset: Optional[float] = 0.0
    placement: SlabPlacement
    reinforcement: Optional[SlabReinforcement] = None
    finishes: Optional[SlabFinishesConfig] = None
    layer: Optional[str] = None


class VariableReference(BaseModel):
    ref: str
    count: int = 1

    @model_validator(mode="before")
    @classmethod
    def parse_variable_reference(cls, data: Any) -> Any:
        if isinstance(data, str):
            return {"ref": data, "count": 1}
        elif isinstance(data, dict):
            if "ref" in data:
                return data
            if len(data) == 1:
                k, v = next(iter(data.items()))
                if isinstance(v, int):
                    return {"ref": k, "count": v}
        return data


class SpaceAdjacencySpec(BaseModel):
    must_connect: Optional[List[str]] = Field(default_factory=list)
    forbidden_adjacent: Optional[List[str]] = Field(default_factory=list)


class SpaceDesignSpec(BaseModel):
    min_area: Optional[float] = None
    clear_height: Optional[float] = None
    natural_ventilation_ratio: Optional[float] = None
    adjacencies: Optional[SpaceAdjacencySpec] = None


class SpaceTouchingSpec(BaseModel):
    target: str
    side: Literal["NORTH", "SOUTH", "EAST", "WEST"]
    align: Optional[Literal["LEFT", "RIGHT", "CENTER", "TOP", "BOTTOM"]] = "LEFT"

    @field_validator("side", "align", mode="before")
    @classmethod
    def upper_string(cls, v):
        if isinstance(v, str):
            return v.upper()
        return v


class SpacePlacement(BaseModel):
    storey: Optional[str] = "STOREY-1"
    boundary: Optional[List[Tuple[str, str]]] = None  # Grid intersection or grid-offset expression
    boundary_points: Optional[List[Tuple[float, float]]] = None  # Local or global 2D points (x, y)
    inset: Optional[float] = None  # Inset distance in meters (e.g. 0.10)
    boundary_offset: Optional[float] = None  # Boundary offset in meters
    offset_z: float = 0.00
    touching: Optional[SpaceTouchingSpec] = None
    dimensions: Optional[Tuple[float, float]] = None
    origin: Optional[Tuple[float, float]] = None

    @field_validator("boundary", mode="before")
    @classmethod
    def convert_space_boundary(cls, v):
        if isinstance(v, list):
            return [tuple(str(x) for x in pt) if isinstance(pt, (list, tuple)) else pt for pt in v]
        return v

    @field_validator("boundary_points", mode="before")
    @classmethod
    def convert_space_points(cls, v):
        if isinstance(v, list):
            return [tuple(float(x) for x in pt) if isinstance(pt, (list, tuple)) else pt for pt in v]
        return v

    @field_validator("dimensions", "origin", mode="before")
    @classmethod
    def convert_tuple_2d_float(cls, v):
        if isinstance(v, (list, tuple)) and len(v) >= 2:
            return (float(v[0]), float(v[1]))
        return v


class IfcSpace(BaseModel):
    """
    Deterministic Space Element.

    Anchor Point: BOTTOM-PERIMETER ([height])
    Dimension Keys: height
    """
    ANCHOR_POINT: ClassVar[str] = "BOTTOM-PERIMETER"
    DIMENSION_KEYS: ClassVar[List[str]] = ["height"]

    class_: Literal["IfcSpace"] = Field(alias="class", default="IfcSpace")
    tag: str
    name: Optional[str] = None
    long_name: Optional[str] = None
    room_number: Optional[str] = None
    space_type: Optional[str] = None
    height: float = Field(default=2.80, description="Clear room height in meters. Anchor: BOTTOM-PERIMETER")
    floor_material: Optional[str] = Field(default=None, description="Architectural floor finish material")
    floor_thickness: float = Field(default=0.00, description="Architectural floor finish thickness in meters")
    drop_elevation: float = Field(default=0.00, description="Slab drop/depression offset relative to storey finish in meters (e.g. -0.10 for sunken bathroom)")
    placement: Optional[SpacePlacement] = None
    touching: Optional[SpaceTouchingSpec] = None
    dimensions: Optional[Tuple[float, float]] = None
    origin: Optional[Tuple[float, float]] = None
    must_connect: Optional[List[str]] = Field(default_factory=list)
    contains: Optional[List[VariableReference]] = None
    design_spec: Optional[SpaceDesignSpec] = None
    properties: Dict[str, Any] = Field(default_factory=dict)
    layer: Optional[str] = "architecture/spaces"

    @field_validator("dimensions", "origin", mode="before")
    @classmethod
    def convert_tuple_2d_float(cls, v):
        if isinstance(v, (list, tuple)) and len(v) >= 2:
            return (float(v[0]), float(v[1]))
        return v

    @model_validator(mode="after")
    def sync_space_relative_fields(self) -> "IfcSpace":
        if self.touching and self.placement and not self.placement.touching:
            self.placement.touching = self.touching
        elif self.placement and self.placement.touching and not self.touching:
            self.touching = self.placement.touching

        if self.dimensions and self.placement and not self.placement.dimensions:
            self.placement.dimensions = self.dimensions
        elif self.placement and self.placement.dimensions and not self.dimensions:
            self.dimensions = self.placement.dimensions

        if self.origin and self.placement and not self.placement.origin:
            self.placement.origin = self.origin
        elif self.placement and self.placement.origin and not self.origin:
            self.origin = self.placement.origin

        if self.must_connect:
            if not self.design_spec:
                self.design_spec = SpaceDesignSpec()
            if not self.design_spec.adjacencies:
                self.design_spec.adjacencies = SpaceAdjacencySpec()
            for mc in self.must_connect:
                if mc not in self.design_spec.adjacencies.must_connect:
                    self.design_spec.adjacencies.must_connect.append(mc)

        return self


StairType = Literal["DOG_LEG", "STRAIGHT", "L_SHAPE", "SPIRAL", "LADDER"]


# Stair placement & element
class StairPlacement(BaseModel):
    grid_anchor: Optional[Tuple[str, str]] = None  # Starting grid intersection, e.g. ["2", "B"]
    grid: Optional[Tuple[str, str]] = None  # Unified alias for grid_anchor
    position: Optional[Tuple[float, float, float]] = None
    from_storey: str
    to_storey: str
    offset_x: float = 0.00
    offset_y: float = 0.00
    offset_z: float = 0.00
    orientation: Literal["+X", "-X", "+Y", "-Y"] = "+Y"

    @field_validator("grid_anchor", "grid", mode="before")
    @classmethod
    def convert_grid_anchor_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", mode="before")
    @classmethod
    def convert_position_3d(cls, v):
        return _coerce_position_3d(v)

    @model_validator(mode="after")
    def validate_anchor_or_position(self) -> "StairPlacement":
        if self.grid_anchor is None and self.grid is not None:
            self.grid_anchor = self.grid
        if self.grid_anchor is None and self.position is None:
            raise ValueError("StairPlacement requires 'grid_anchor', 'grid', or 'position'.")
        return self


class LandingEdgeBeamConfig(BaseModel):
    width: float = 0.20   # ความกว้างคานขอบชานพัก (m)
    depth: float = 0.35   # ความลึกคานขอบชานพักรวมความหนาชานพัก (m)
    material: Optional[str] = None
    edges: Literal["ALL", "FRONT_REAR", "SIDES"] = "ALL"  # แนวขอบที่เทคาน


class StairLanding(BaseModel):
    elevation: Optional[float] = None  # Absolute height above from_storey elevation (m)
    depth: float = 1.00  # Landing depth (m)
    thickness: float = 0.12  # Landing slab thickness (m)
    material: Optional[str] = None
    edge_beam: Optional[LandingEdgeBeamConfig] = None



class StairStepConfig(BaseModel):
    tread: float = 0.25  # ลูกนอน (m)
    riser: float = 0.1875  # ลูกตั้ง (m)
    n_risers: Optional[int] = None  # Auto-calculated from floor-to-floor height if omitted
    plate_thickness: Optional[float] = None  # ความหนาแผ่นเหล็กลูกนอน (m) เช่น 0.0032 (Checkered Plate 3.2mm)


class StairStringerConfig(BaseModel):
    material: Optional[str] = None
    width: float = 0.20
    depth: float = 0.30
    stringer_type: Literal["WAIST_SLAB", "SIDE_BEAMS", "CENTRAL_BEAM", "DOUBLE_CURVED"] = "WAIST_SLAB"
    thickness: Optional[float] = None  # ความหนาแผ่นเหล็กแม่บันได (m) เช่น 0.016 (16 mm)
    base_plate_thickness: Optional[float] = None  # ความหนาแผ่นเหล็กฐาน (m) เช่น 0.020 (20 mm)
    base_plate_width: Optional[float] = None  # ความกว้างแผ่นฐาน (m)
    base_plate_length: Optional[float] = None  # ความยาวแผ่นฐาน (m)
    base_plate_count: Optional[int] = None  # จำนวนแผ่นฐาน (ชิ้น)


class StairFinishesConfig(BaseModel):
    tread_finish: Optional[str] = None  # e.g. "WOOD_PLANK", "GRANITO", "CONCRETE_POLISHED"
    riser_finish: Optional[str] = None
    nosing: bool = False  # จมูกบันไดกันลื่น (คิดความยาวตามจำนวนขั้น x ความกว้าง)
    nosing_type: Optional[str] = "ALUMINUM_STRIP"


class StairRailingConfig(BaseModel):
    height: float = 0.90  # ราวกันตกสูง (m)
    type: str = "STEEL_HANDRAIL"  # ประเภทราวบันได
    side: Literal["INNER", "OUTER", "BOTH"] = "INNER"
    layout: Literal["SINGLE", "DOUBLE"] = "SINGLE"  # ราวเดี่ยว (SINGLE) หรือราวคู่ (DOUBLE)
    post_asset: Optional[str] = None  # Path/URL to custom 3D post model (.glb/.gltf)
    post_scale: Optional[Tuple[float, float, float]] = None  # Optional [sx, sy, sz] scale for custom post
    infill_type: Optional[Literal["MID_RAIL", "BALUSTER", "GLASS", "CABLE", "NONE"]] = None



class StairReinforcement(BaseModel):
    # --- ท้องบันได (Waist Slab Rebars - ชุดล่าง) ---
    bottom_main: Optional[str] = None         # e.g. "DB12 @ 0.15m" (เหล็กยืนรับแรงดัดท้องบันได)
    bottom_transverse: Optional[str] = None   # e.g. "RB9 @ 0.20m" (เหล็กกระจายแนวขวางท้องบันได)

    # --- ลูกบันได (Step Rebars - ชุดบน) ---
    step_bent_bars: Optional[str] = None      # e.g. "RB9 @ 0.20m" (เหล็กชุดบนวิ่งเส้นเดียวยาวหักมุมฉากตามลูกตั้งลูกนอน)
    step_transverse_bars: Optional[str] = None # e.g. "RB9" (เหล็กขวางตรงมุมฉากบันไดและจมูกบันได)
    step_nose_bars: Optional[str] = None      # Alias สำหรับเหล็กจมูกบันได
    step_toe_bars: Optional[str] = None       # Alias สำหรับเหล็กตีนบันได

    # Backward-compatible fields
    main: Optional[str] = None  # e.g. "DB12 @ 0.15m"
    temperature: Optional[str] = None  # e.g. "RB9 @ 0.20m"

    @model_validator(mode="before")
    @classmethod
    def sync_stair_rebar_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "bottom_main" in data and "main" not in data:
                data["main"] = data["bottom_main"]
            elif "main" in data and "bottom_main" not in data:
                data["bottom_main"] = data["main"]

            if "bottom_transverse" in data and "temperature" not in data:
                data["temperature"] = data["bottom_transverse"]
            elif "temperature" in data and "bottom_transverse" not in data:
                data["bottom_transverse"] = data["temperature"]

            if "step_nose_bars" in data and "step_transverse_bars" not in data:
                data["step_transverse_bars"] = data["step_nose_bars"]
            elif "step_transverse_bars" in data and "step_nose_bars" not in data:
                data["step_nose_bars"] = data["step_transverse_bars"]
        return data


class IfcStair(BaseModel):
    class_: Literal["IfcStair"] = Field(alias="class", default="IfcStair")
    tag: str
    material: str
    stair_type: StairType = "DOG_LEG"
    width: float = 1.00  # Clear flight width (m)
    waist_thickness: float = 0.12  # Structural waist slab thickness (m)
    landing_depth: float = 1.00  # Landing depth (m)
    landing_elevation: Optional[float] = None  # Absolute or relative height of mid-landing above from_storey (m)
    flight_steps: Optional[List[int]] = None  # Explicit step counts for multi-flight stair (e.g. [11, 6])
    riser_height: Optional[float] = 0.1875  # Target riser height (m)
    tread_depth: float = 0.25  # Tread depth (m)
    placement: StairPlacement
    landing: Optional[StairLanding] = None
    steps: Optional[StairStepConfig] = None
    stringer: Optional[StairStringerConfig] = None
    finishes: Optional[StairFinishesConfig] = None
    railing: Optional[StairRailingConfig] = None
    reinforcement: Optional[StairReinforcement] = None
    inner_radius: Optional[float] = None  # รัศมีวงในบันไดเวียน (m)
    total_angle: Optional[float] = None  # องศาการเวียนรวม (degrees)
    direction: Optional[Literal["CW", "CCW"]] = "CCW"  # ทิศทางการเวียน (CW = ตามเข็ม, CCW = ทวนเข็ม)
    central_column: Optional[bool] = False  # มีเสากลางหรือไม่
    central_column_radius: Optional[float] = None  # รัศมีเสากลาง (m)
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def sync_stair_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "landing_depth" in data or "waist_thickness" in data or "landing_elevation" in data:
                if "landing" not in data or data["landing"] is None:
                    data["landing"] = {}
            if "landing" in data and isinstance(data["landing"], dict):
                if "depth" in data["landing"] and "landing_depth" not in data:
                    data["landing_depth"] = data["landing"]["depth"]
                elif "landing_depth" in data and "depth" not in data["landing"]:
                    data["landing"]["depth"] = data["landing_depth"]
                if "waist_thickness" in data and "thickness" not in data["landing"]:
                    data["landing"]["thickness"] = data["waist_thickness"]

                if "elevation" in data["landing"] and "landing_elevation" not in data:
                    data["landing_elevation"] = data["landing"]["elevation"]
                elif "landing_elevation" in data and "elevation" not in data["landing"]:
                    data["landing"]["elevation"] = data["landing_elevation"]

            if "riser_height" in data or "tread_depth" in data:
                if "steps" not in data or data["steps"] is None:
                    data["steps"] = {}
            if "steps" in data and isinstance(data["steps"], dict):
                if "riser" in data["steps"] and "riser_height" not in data:
                    data["riser_height"] = data["steps"]["riser"]
                elif "riser_height" in data and "riser" not in data["steps"]:
                    data["steps"]["riser"] = data["riser_height"]
                if "tread" in data["steps"] and "tread_depth" not in data:
                    data["tread_depth"] = data["steps"]["tread"]
                elif "tread_depth" in data and "tread" not in data["steps"]:
                    data["steps"]["tread"] = data["tread_depth"]
        return data


class IfcStairFlight(BaseModel):
    class_: Literal["IfcStairFlight"] = Field(alias="class", default="IfcStairFlight")
    tag: str
    material: str
    flight_width: float = 1.00  # Clear width (m)
    waist_thickness: float = 0.12  # Structural waist slab thickness (m)
    number_of_risers: Optional[int] = None
    number_of_treads: Optional[int] = None
    riser_height: float = 0.1875  # Riser height (m)
    tread_length: float = 0.25   # Tread length / depth (m)
    walking_line_offset: Optional[float] = None  # Offset distance for walking line (m)
    placement: StairPlacement
    finishes: Optional[StairFinishesConfig] = None
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_flight_width(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "width" in data and "flight_width" not in data:
                data["flight_width"] = data["width"]
            if "riser" in data and "riser_height" not in data:
                data["riser_height"] = data["riser"]
            if "tread" in data and "tread_length" not in data:
                data["tread_length"] = data["tread"]
        return data

    @property
    def width(self) -> float:
        return self.flight_width


class RampPlacement(BaseModel):
    from_grid: Tuple[str, str]
    to_grid: Tuple[str, str]
    storey: str
    offset_z: float = 0.00
    to_storey: Optional[str] = None
    to_offset_z: Optional[float] = None
    waypoints: Optional[List[BeamWaypoint]] = None

    @field_validator("from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class IfcRamp(BaseModel):
    class_: Literal["IfcRamp"] = Field(alias="class", default="IfcRamp")
    tag: str
    material: str
    ramp_width: float = 1.20      # Clear width (m)
    ramp_length: Optional[float] = None  # Clear length (m)
    slope_percentage: float = 8.33  # Slope in % (e.g. 8.33% = 1:12)
    slab_thickness: float = 0.15   # Ramp slab thickness (m)
    landing_length: Optional[float] = None  # Landing length at top/bottom (m)
    placement: RampPlacement
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_ramp_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "width" in data and "ramp_width" not in data:
                data["ramp_width"] = data["width"]
            if "length" in data and "ramp_length" not in data:
                data["ramp_length"] = data["length"]
            if "thickness" in data and "slab_thickness" not in data:
                data["slab_thickness"] = data["thickness"]
        return data

    @property
    def width(self) -> float:
        return self.ramp_width

    @property
    def length(self) -> Optional[float]:
        return self.ramp_length


RailingType = Literal["HANDRAIL", "GUARDRAIL", "BALUSTRADE", "USERDEFINED"]


class RailingPoint(BaseModel):
    grid: Optional[Tuple[str, str]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    x: Optional[float] = None
    y: Optional[float] = None
    z: Optional[float] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class RailingPlacement(BaseModel):
    storey: str
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    from_offset: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    to_offset: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    path: Optional[List[RailingPoint]] = None

    @field_validator("from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("from_offset", "to_offset", mode="before")
    @classmethod
    def convert_offset_tuple(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v


class IfcRailing(BaseModel):
    class_: Literal["IfcRailing"] = Field(alias="class", default="IfcRailing")
    tag: str
    material: Optional[str] = None
    predefined_type: RailingType = "HANDRAIL"
    height: float = 1.00           # Railing height (m), e.g. 0.90m - 1.10m
    post_spacing: float = 1.50     # Spacing between posts (m)
    handrail_profile: Optional[Union[CircularProfile, BoxProfile, CircleHollowProfile, RectangleHollowProfile, Profile]] = None
    post_asset: Optional[str] = None  # Path/URL to custom 3D post model (.glb/.gltf)
    post_scale: Optional[Tuple[float, float, float]] = None  # Optional [sx, sy, sz] scale for custom post
    infill_type: Optional[Literal["MID_RAIL", "BALUSTER", "GLASS", "CABLE", "NONE"]] = None
    placement: RailingPlacement
    layer: Optional[str] = None



# Curtain Wall placement & element
CurtainWallType = Literal["POST_AND_BEAM", "UNITIZED", "USERDEFINED", "NOTDEFINED"]


class CurtainWallPlacement(BaseModel):
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    from_pos: Optional[Tuple[float, float, float]] = None
    to_pos: Optional[Tuple[float, float, float]] = None
    storey: str
    offset_z: float = 0.00

    @field_validator("from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("from_pos", "to_pos", mode="before")
    @classmethod
    def convert_pos_3d(cls, v):
        return _coerce_position_3d(v)

    @model_validator(mode="after")
    def validate_endpoints(self) -> "CurtainWallPlacement":
        if self.from_grid is None and self.from_pos is None:
            raise ValueError("CurtainWallPlacement requires either 'from_grid' or 'from_pos'.")
        if self.to_grid is None and self.to_pos is None:
            raise ValueError("CurtainWallPlacement requires either 'to_grid' or 'to_pos'.")
        return self


class IfcCurtainWall(BaseModel):
    class_: Literal["IfcCurtainWall"] = Field(alias="class", default="IfcCurtainWall")
    tag: str
    material: str  # Glass material or primary facade material
    predefined_type: CurtainWallType = "POST_AND_BEAM"
    height: float = 3.00
    mullion_spacing_h: float = 1.20  # Horizontal spacing between vertical mullions (m)
    mullion_spacing_v: float = 1.50  # Vertical spacing between horizontal transoms (m)
    mullion_width: float = 0.05      # Mullion frame width (m)
    mullion_depth: float = 0.15      # Mullion frame depth (m)
    glass_thickness: float = 0.008   # Glass panel thickness (m)
    frame_material: Optional[str] = None  # Frame / mullion material reference
    placement: CurtainWallPlacement
    layer: Optional[str] = None


# Plate placement & element
PlateType = Literal["CURTAIN_PANEL", "SHEET", "FLANGE_PLATE", "BASE_PLATE", "USERDEFINED", "NOTDEFINED"]


class PlatePlacement(BaseModel):
    storey: str
    grid: Optional[Tuple[str, str]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    boundary: Optional[List[Tuple[str, str]]] = None  # Grid intersection polygon
    boundary_points: Optional[List[Tuple[float, float]]] = None  # Local 2D points (x, y)
    rotation: Optional[Tuple[float, float, float]] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("boundary", mode="before")
    @classmethod
    def convert_boundary_to_str(cls, v):
        if isinstance(v, list):
            return [tuple(str(x) for x in pt) if isinstance(pt, (list, tuple)) else pt for pt in v]
        return v

    @field_validator("rotation", mode="before")
    @classmethod
    def convert_rotation_tuple(cls, v):
        if isinstance(v, (int, float)):
            return (0.0, 0.0, float(v))
        if isinstance(v, (list, tuple)):
            if len(v) == 1:
                return (0.0, 0.0, float(v[0]))
            return tuple(float(x) for x in v)
        return v


class IfcPlate(BaseModel):
    class_: Literal["IfcPlate"] = Field(alias="class", default="IfcPlate")
    tag: str
    material: str
    predefined_type: PlateType = "SHEET"
    thickness: float = 0.010  # Plate thickness in meters
    width: Optional[float] = None
    depth: Optional[float] = None
    density_kg_m3: Optional[float] = None  # Material density (kg/m3)
    placement: PlatePlacement
    layer: Optional[str] = None

    @model_validator(mode="after")
    def validate_plate_dimensions(self) -> "IfcPlate":
        if self.width is None and self.depth is None and not self.placement.boundary and not self.placement.boundary_points:
            self.width = 1.00
            self.depth = 1.00
        return self


# Custom element placement & element
FlowDirection = Literal["SOURCE", "SINK", "SOURCEANDSINK"]


class IfcDistributionPort(BaseModel):
    port_id: str
    flow_direction: Literal["SOURCE", "SINK", "SOURCEANDSINK"] = "SOURCEANDSINK"
    connection_type: Optional[str] = None
    nominal_diameter: Optional[float] = None
    offset: Tuple[float, float, float] = (0.0, 0.0, 0.0)

    @field_validator("offset", mode="before")
    @classmethod
    def convert_offset_tuple(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v


class FurniturePlacement(BaseModel):
    position: Optional[Tuple[float, float, float]] = Field(
        default=None, description="Position vector [x, y] or [x, y, z] in meters"
    )
    grid: Optional[Tuple[str, str]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    storey: str
    rotation: Optional[Union[float, Tuple[float, float, float]]] = Field(
        default=None,
        description="Euler rotation angles in radians [rx, ry, rz] or single yaw float in radians."
    )

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", mode="before")
    @classmethod
    def convert_position_3d(cls, v):
        return _coerce_position_3d(v)

    @field_validator("rotation", mode="before")
    @classmethod
    def convert_rotation_tuple(cls, v):
        if isinstance(v, (int, float)):
            return (0.0, 0.0, float(v))
        if isinstance(v, (list, tuple)):
            if len(v) == 1:
                return (0.0, 0.0, float(v[0]))
            return tuple(float(x) for x in v)
        return v

    @model_validator(mode="after")
    def validate_position_or_grid(self) -> "FurniturePlacement":
        if self.position is None and self.grid is None:
            raise ValueError("FurniturePlacement requires either 'position' or 'grid'.")
        return self


class IfcFurniture(BaseModel):
    """
    Deterministic Furniture Element.

    Anchor Point: BOTTOM-CENTER ([width, depth, height])
    Dimension Keys: width, depth, height
    """
    ANCHOR_POINT: ClassVar[str] = "BOTTOM-CENTER"
    DIMENSION_KEYS: ClassVar[List[str]] = ["width", "depth", "height"]

    class_: Literal["IfcFurniture"] = Field(alias="class", default="IfcFurniture")
    tag: str
    name: Optional[str] = None
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    dimensions: Optional[Dimensions] = None
    placement: FurniturePlacement
    properties: Dict[str, Any] = Field(default_factory=dict)
    layer: Optional[str] = None


class IfcFurnishingElement(IfcFurniture):
    class_: Literal["IfcFurnishingElement"] = Field(alias="class", default="IfcFurnishingElement")


class CustomElementPlacement(BaseModel):
    position: Tuple[float, float, float] = Field(..., description="Position vector [x, y, z] in meters")
    storey: str
    rotation: Optional[Union[float, Tuple[float, float, float]]] = Field(
        default=None,
        description="Euler rotation angles in radians [rx, ry, rz] or single yaw float in radians."
    )

    @field_validator("rotation", mode="before")
    @classmethod
    def convert_rotation_tuple(cls, v):
        if isinstance(v, (int, float)):
            return (0.0, 0.0, float(v))
        if isinstance(v, (list, tuple)):
            if len(v) == 1:
                return (0.0, 0.0, float(v[0]))
            return tuple(float(x) for x in v)
        return v


class IfcCustomElement(BaseModel):
    class_: Literal["IfcCustomElement"] = Field(alias="class", default="IfcCustomElement")
    tag: str
    name: str
    source: str = "procedural"
    placement: CustomElementPlacement
    dimensions: Optional[Dimensions] = None
    solid: Optional[Union[SweptDiskSolid, RevolvedAreaSolid]] = None
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None


class AssetReference(BaseModel):
    file: str  # Path to external .gltf, .glb, or .obj file
    scale: Tuple[float, float, float] = (1.0, 1.0, 1.0)
    rotation_offset: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    material_override: Optional[str] = None

    @field_validator("scale", "rotation_offset", mode="before")
    @classmethod
    def convert_float_tuple_3d(cls, v):
        if isinstance(v, (int, float)):
            return (float(v), float(v), float(v))
        if isinstance(v, (list, tuple)):
            if len(v) == 1:
                return (float(v[0]), float(v[0]), float(v[0]))
            elif len(v) >= 3:
                return (float(v[0]), float(v[1]), float(v[2]))
        return v


# Universal Proxy Geometry & Placement
class ProxyGeometry(BaseModel):
    box: Optional[Union[List[float], Tuple[float, float, float], Dict[str, float]]] = None
    cylinder: Optional[Union[List[float], Tuple[float, float], Dict[str, float]]] = None
    dimensions: Optional[Dimensions] = None
    profile: Optional[Profile] = None
    extrusion: Optional[float] = None
    solid: Optional[Union[SweptDiskSolid, RevolvedAreaSolid]] = None
    asset: Optional[AssetReference] = None

    @model_validator(mode="before")
    @classmethod
    def normalize_proxy_geometry(cls, data: Any) -> Any:
        if isinstance(data, (list, tuple)):
            if len(data) == 3:
                return {"box": [float(x) for x in data]}
            elif len(data) == 2:
                return {"cylinder": [float(x) for x in data]}
        return data

    def to_dimensions(self) -> Dimensions:
        """Resolve geometry to 3D Dimensions (width, depth, height)."""
        if self.dimensions:
            d = self.dimensions.depth if self.dimensions.depth is not None else self.dimensions.width
            return Dimensions(width=self.dimensions.width, depth=d, height=self.dimensions.height)

        if self.asset and self.asset.file:
            try:
                from debim.assets import get_mesh_dimensions
                asset_dims = get_mesh_dimensions(
                    self.asset.file,
                    scale=self.asset.scale,
                    rotation_offset=self.asset.rotation_offset,
                )
                if asset_dims:
                    return asset_dims
            except Exception:
                pass

        if self.box:
            if isinstance(self.box, (list, tuple)) and len(self.box) >= 3:
                return Dimensions(width=float(self.box[0]), depth=float(self.box[1]), height=float(self.box[2]))
            elif isinstance(self.box, dict):
                w = float(self.box.get("width", 1.0))
                d = float(self.box.get("depth", self.box.get("length", w)))
                h = float(self.box.get("height", 1.0))
                return Dimensions(width=w, depth=d, height=h)

        if self.cylinder:
            if isinstance(self.cylinder, (list, tuple)) and len(self.cylinder) >= 2:
                r_or_d = float(self.cylinder[0])
                h = float(self.cylinder[1])
                return Dimensions(width=2.0 * r_or_d, depth=2.0 * r_or_d, height=h)
            elif isinstance(self.cylinder, dict):
                r = float(self.cylinder.get("radius", self.cylinder.get("r", 0.5)))
                h = float(self.cylinder.get("height", self.cylinder.get("h", 1.0)))
                return Dimensions(width=2.0 * r, depth=2.0 * r, height=h)

        if self.profile:
            ext = float(self.extrusion or 1.0)
            return Dimensions(width=self.profile.width, depth=self.profile.depth, height=ext)

        return Dimensions(width=1.0, depth=1.0, height=1.0)


class ProxyPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    position: Optional[Tuple[float, float, float]] = None
    offset: Optional[Tuple[float, float, float]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    rotation: Optional[Union[float, Tuple[float, float, float]]] = None
    wall: Optional[str] = None
    distance: float = 0.0
    side: Literal["INTERIOR", "EXTERIOR", "CENTER"] = "INTERIOR"
    standoff: float = 0.0

    @field_validator("grid", mode="before")
    @classmethod
    def convert_proxy_grid(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("offset", "position", mode="before")
    @classmethod
    def convert_proxy_tuple(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v

    @field_validator("rotation", mode="before")
    @classmethod
    def convert_proxy_rotation(cls, v):
        if isinstance(v, (int, float)):
            return (0.0, 0.0, float(v))
        if isinstance(v, (list, tuple)):
            if len(v) == 1:
                return (0.0, 0.0, float(v[0]))
            return tuple(float(x) for x in v)
        return v


class IfcBuildingElementProxy(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    class_: str = Field(alias="class", default="IfcBuildingElementProxy")
    ifc_class: Optional[str] = None
    tag: str
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    geometry: Optional[Union[ProxyGeometry, Dict[str, Any], List[float]]] = None
    dimensions: Optional[Dimensions] = None
    placement: ProxyPlacement
    properties: Dict[str, Any] = Field(default_factory=dict)
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_proxy_input(cls, data: Any) -> Any:
        if isinstance(data, dict):
            cls_val = data.get("class") or data.get("class_")
            ifc_cls = data.get("ifc_class")
            if not ifc_cls and cls_val:
                data["ifc_class"] = str(cls_val)
            if not cls_val:
                data["class"] = "IfcBuildingElementProxy"
        return data

    @model_validator(mode="after")
    def validate_proxy_fields(self) -> "IfcBuildingElementProxy":
        if not self.ifc_class:
            self.ifc_class = self.class_ or "IfcBuildingElementProxy"
        return self

    def get_resolved_dimensions(self) -> Dimensions:
        if self.dimensions:
            d = self.dimensions.depth if self.dimensions.depth is not None else self.dimensions.width
            return Dimensions(width=self.dimensions.width, depth=d, height=self.dimensions.height)
        if self.geometry:
            if isinstance(self.geometry, ProxyGeometry):
                return self.geometry.to_dimensions()
            elif isinstance(self.geometry, dict):
                pg = ProxyGeometry.model_validate(self.geometry)
                return pg.to_dimensions()
            elif isinstance(self.geometry, (list, tuple)):
                pg = ProxyGeometry.model_validate(self.geometry)
                return pg.to_dimensions()
        return Dimensions(width=1.0, depth=1.0, height=1.0)


class ChimneyPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    position: Optional[Tuple[float, float, float]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    rotation: Optional[Union[float, Tuple[float, float, float]]] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_chimney_grid(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", mode="before")
    @classmethod
    def convert_chimney_pos(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v

    @field_validator("rotation", mode="before")
    @classmethod
    def convert_chimney_rotation(cls, v):
        if isinstance(v, (int, float)):
            return (0.0, 0.0, float(v))
        if isinstance(v, (list, tuple)):
            if len(v) == 1:
                return (0.0, 0.0, float(v[0]))
            return tuple(float(x) for x in v)
        return v


class IfcChimney(BaseModel):
    class_: Literal["IfcChimney"] = Field(alias="class", default="IfcChimney")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: Optional[str] = None
    dimensions: Optional[Dimensions] = None
    placement: ChimneyPlacement = Field(default_factory=ChimneyPlacement)
    properties: Dict[str, Any] = Field(default_factory=dict)
    layer: Optional[str] = "architecture/chimneys"


# Roof element definitions
RoofType = Literal["GABLE", "HIP", "GABLE_HIP", "SHED", "FLAT", "MANSARD", "L_SHAPE", "L_SHAPE_HIP", "T_SHAPE", "T_SHAPE_HIP"]
RidgeOrientation = Literal["X", "Y", "ALONG_LENGTH", "ALONG_WIDTH"]


class RoofOverhang(BaseModel):
    """Per-edge eave overhang distances in meters.

    Edge mapping in world XY coordinates:
    - ``front`` / ``south`` / ``min_y``: ``-Y`` edge
    - ``rear`` / ``back`` / ``north`` / ``max_y``: ``+Y`` edge
    - ``left`` / ``west`` / ``min_x``: ``-X`` edge
    - ``right`` / ``east`` / ``max_x``: ``+X`` edge
    """

    model_config = ConfigDict(extra="forbid")

    front: Optional[float] = None
    rear: Optional[float] = None
    left: Optional[float] = None
    right: Optional[float] = None
    default: float = 0.0

    @model_validator(mode="before")
    @classmethod
    def normalize_edge_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        alias_map = {
            "front": "front",
            "south": "front",
            "min_y": "front",
            "rear": "rear",
            "back": "rear",
            "north": "rear",
            "max_y": "rear",
            "left": "left",
            "west": "left",
            "min_x": "left",
            "right": "right",
            "east": "right",
            "max_x": "right",
            "default": "default",
        }
        out: Dict[str, Any] = {}
        for raw_k, val in data.items():
            k_norm = str(raw_k).strip().lower()
            canonical = alias_map.get(k_norm)
            if canonical is None:
                out[str(raw_k)] = val
                continue
            if canonical in out and out[canonical] != val:
                raise ValueError(
                    f"Conflicting overhang values for '{canonical}' edge via '{raw_k}'."
                )
            out[canonical] = val
        return out

    @model_validator(mode="after")
    def fill_defaults(self) -> "RoofOverhang":
        fallback = float(self.default)
        if self.front is None:
            self.front = fallback
        if self.rear is None:
            self.rear = fallback
        if self.left is None:
            self.left = fallback
        if self.right is None:
            self.right = fallback
        return self

    def as_edges(self) -> Tuple[float, float, float, float]:
        """Return (left/-X, right/+X, front/-Y, rear/+Y) overhangs in meters."""
        fallback = float(self.default)
        return (
            float(fallback if self.left is None else self.left),
            float(fallback if self.right is None else self.right),
            float(fallback if self.front is None else self.front),
            float(fallback if self.rear is None else self.rear),
        )


def resolve_roof_overhang(
    overhang: Union[float, int, RoofOverhang, Dict[str, Any]]
) -> Tuple[float, float, float, float]:
    """Resolve scalar or per-edge roof overhang into (left/-X, right/+X, front/-Y, rear/+Y)."""
    if isinstance(overhang, RoofOverhang):
        return overhang.as_edges()
    if isinstance(overhang, dict):
        return RoofOverhang.model_validate(overhang).as_edges()
    val = float(overhang)
    return (val, val, val, val)


class RoofPlacement(BaseModel):
    boundary: List[Tuple[str, str]]  # List of grid intersections bounding the roof e.g. [["1", "B"], ["4", "B"], ["4", "E"], ["1", "E"]]
    storey: str
    offset_z: float = 0.00
    overhang: Union[float, RoofOverhang] = 1.00  # Eave overhang in meters (uniform or per-edge)
    ridge_orientation: RidgeOrientation = "X"
    eaves_levels: Optional[Dict[str, float]] = None
    porch_eaves_level: Optional[float] = None
    main_ridge_height: Optional[float] = None
    porch_ridge_height: Optional[float] = None

    @field_validator("boundary", mode="before")
    @classmethod
    def convert_boundary_to_str(cls, v):
        if isinstance(v, list):
            return [tuple(str(x) for x in pt) if isinstance(pt, (list, tuple)) else pt for pt in v]
        return v


class RoofCoveringConfig(BaseModel):
    tile_type: str = "CONCRETE_TILE"  # e.g. "CONCRETE_TILE", "CERAMIC_TILE", "CORRUGATED_FIBER", "METAL_SHEET"
    material: Optional[str] = None
    pitch: float = 30.0  # Slope pitch angle in degrees (ความลาดชันหลังคา องศา)
    insulation: bool = True  # Foil insulation under tiles (แผ่นสะท้อนความร้อน)
    fascia_board: bool = True  # Fascia board (ไม้เชิงชาย)
    ridge_cap: bool = True  # Ridge / Hip caps (ครอบสันหลังคา/ตะเข้สัน)


class RoofFramingConfig(BaseModel):
    truss_type: Literal["STEEL_TRUSS", "TIMBER_TRUSS", "STEEL_RAFTER"] = "STEEL_TRUSS"
    material: Optional[str] = None  # Reference to material id, e.g. "STEEL_SS400"
    spacing: float = 1.00  # Truss / rafter spacing (m)
    rafter_spacing: Optional[float] = None
    purlin_spacing: float = 0.32  # Purlin spacing (m) (ระยะแป e.g. 0.32m for concrete tile)
    steel_weight_per_sqm: float = 18.0  # kg/m2 of projected roof area for structural steel framing
    profiles: Optional[Dict[str, Any]] = None

    @model_validator(mode="after")
    def resolve_rafter_spacing(self) -> "RoofFramingConfig":
        if self.rafter_spacing is not None:
            self.spacing = self.rafter_spacing
        elif self.spacing is not None and self.rafter_spacing is None:
            self.rafter_spacing = self.spacing
        return self


class IfcRoof(BaseModel):
    class_: Literal["IfcRoof"] = Field(alias="class", default="IfcRoof")
    tag: str
    material: str
    roof_type: RoofType = "HIP"
    pitch_deg: Optional[float] = None
    placement: RoofPlacement
    covering: Optional[RoofCoveringConfig] = Field(default_factory=RoofCoveringConfig)
    framing: Optional[RoofFramingConfig] = Field(default_factory=RoofFramingConfig)
    children: List[WallChild] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="after")
    def sync_pitch(self) -> "IfcRoof":
        if self.pitch_deg is not None:
            if self.covering is None:
                self.covering = RoofCoveringConfig()
            self.covering.pitch = self.pitch_deg
        elif self.covering is not None and self.covering.pitch is not None:
            self.pitch_deg = self.covering.pitch
        return self



# MEP (Mechanical, Electrical & Plumbing) Elements


PipeSystemType = Literal[
    "COLD_WATER", "HOT_WATER", "CHILLED_WATER", "HEATING", "SOIL", "WASTE", "VENT", "DRAINAGE", "REFRIGERANT", "CONDENSATE", "GAS", "FIRE_PROTECTION"
]
ElectricalSystemType = Literal["POWER", "LIGHTING", "MAIN_FEEDER", "COMMUNICATION", "SOLAR"]
DuctSystemType = Literal["SUPPLY_AIR", "RETURN_AIR", "EXHAUST_AIR", "FRESH_AIR"]
AirTerminalType = Literal[
    "DIFFUSER", "GRILLE", "REGISTER", "LOUVRE",
    "EXHAUST_FAN_CEILING", "EXHAUST_FAN_WALL", "KITCHEN_HOOD", "SUPPLY_DIFFUSER", "RETURN_GRILLE",
    "USERDEFINED", "NOTDEFINED"
]
DamperType = Literal[
    "FIRE_DAMPER", "SMOKE_DAMPER", "FIRESMOKE_DAMPER", "VOLUME_CONTROL_DAMPER", "GRAVITY_DAMPER",
    "FIREDAMPER", "SMOKEDAMPER", "FIRESMOKEDAMPER", "CONTROLDAMPER", "BALANCINGDAMPER", "BACKDRAFTDAMPER",
    "USERDEFINED", "NOTDEFINED"
]
FlowControllerType = Literal[
    "AIR_CONTROLLER", "PRESSURE_CONTROLLER", "USERDEFINED", "NOTDEFINED"
]
DamperActuatorType = Literal[
    "MANUAL", "MOTORIZED", "FUSIBLE_LINK", "PNEUMATIC", "USERDEFINED", "NOTDEFINED"
]
HvacEquipmentType = Literal[
    "AC_INDOOR_WALL", "AC_INDOOR_CASSETTE", "AC_INDOOR_CONCEALED", "AC_OUTDOOR_CONDENSER"
]
SanitaryTerminalType = Literal[
    "WATERCLOSET", "WASHHANDBASIN", "URINAL", "SHOWER", "BATH", "BIDET", "SINK",
    "WATER_CLOSET", "WASH_HAND_BASIN", "LAVATORY", "KITCHEN_SINK",
    "FLOOR_DRAIN", "GREASE_TRAP", "SEPTIC_TANK", "WATER_TANK", "WATER_PUMP",
    "USERDEFINED", "NOTDEFINED"
]

WasteTerminalType = Literal[
    "FLOORDRAIN", "FLOORTRAP", "GULLYSUMP", "GREASEINTERCEPTOR", "ROOFDRAIN",
    "FLOOR_DRAIN", "GREASE_TRAP",
    "USERDEFINED", "NOTDEFINED"
]
BoardType = Literal[
    "CONSUMER_UNIT", "MDB", "PANELBOARD",
    "CONSUMERUNIT", "DISTRIBUTIONBOARD", "MOTORCONTROLCENTER", "SWITCHBOARD", "USERDEFINED", "NOTDEFINED"
]
LightFixtureType = Literal[
    "DOWNLIGHT", "LED_TUBE", "PENDANT", "WALL_LAMP", "FLOODLIGHT",
    "POINTSOURCE", "DIRECTIONSOURCE", "SECURITYLIGHTING", "USERDEFINED", "NOTDEFINED"
]
SwitchType = Literal["ONE_WAY", "TWO_WAY", "DIMMER"]
OutletType = Literal[
    "DUPLEX_GROUNDED", "WATERPROOF", "HIGH_POWER",
    "POWEROUTLET", "DATAOUTLET", "TELEPHONEOUTLET", "USERDEFINED", "NOTDEFINED"
]


RoutingStrategy = Literal["DIRECT", "ORTHOGONAL", "X_THEN_Y", "Y_THEN_X"]


class PipePoint(BaseModel):
    grid: Optional[Tuple[str, str]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    x: Optional[float] = None
    y: Optional[float] = None
    z: Optional[float] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class PipeConnectSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")
    from_tag: str = Field(alias="from")
    to_tag: str = Field(alias="to")
    wall_hugging: bool = True
    slope: Optional[float] = None


class PipePlacement(BaseModel):
    storey: Optional[str] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    from_offset: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    to_offset: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    path: Optional[List[PipePoint]] = None
    routing: RoutingStrategy = "DIRECT"
    slope: float = 0.0  # Slope ratio, e.g. 0.01 (1:100) or 0.02 (1:50)
    connect: Optional[Union[PipeConnectSpec, Dict[str, Any]]] = None

    @field_validator("from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("from_offset", "to_offset", mode="before")
    @classmethod
    def convert_offset_tuple(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v


PipeSegmentType = Literal[
    "CULVERT", "GUTTER", "RIGIDSEGMENT", "FLEXIBLESEGMENT", "USERDEFINED", "NOTDEFINED"
]


class IfcPipeSegment(BaseModel):
    class_: Literal["IfcPipeSegment"] = Field(alias="class", default="IfcPipeSegment")
    tag: str
    system_type: PipeSystemType = "COLD_WATER"
    predefined_type: Optional[PipeSegmentType] = None
    material: Optional[str] = None
    nominal_diameter: float = 0.020  # Nominal diameter in meters (e.g. 0.020 for 3/4", 0.100 for 4")
    placement: PipePlacement
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None


class IfcCableCarrierSegment(BaseModel):
    class_: Literal["IfcCableCarrierSegment"] = Field(alias="class", default="IfcCableCarrierSegment")
    tag: str
    system_type: ElectricalSystemType = "LIGHTING"
    material: Optional[str] = None
    nominal_diameter: float = 0.020  # Conduit diameter in meters
    placement: PipePlacement
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None


class TerminalDimensions(BaseModel):
    width: float = 0.50
    depth: float = 0.50
    height: float = 0.50


# MEP Terminal placement & elements
class TerminalPlacement(BaseModel):
    # Existing grid-based fields (Optional when wall or position is specified)
    grid: Optional[Tuple[str, str]] = None
    position: Optional[List[float]] = None
    storey: Optional[str] = None  # Optional if wall is provided (inherits from wall's storey)
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0  # Mounting elevation above storey level
    rotation: Optional[float] = None  # Auto-calculated if None and wall-hosted

    # NEW: Wall-hosted placement fields
    wall: Optional[str] = None  # Tag of the hosting IfcWall, e.g. "WALL-L1-3_D-E"
    distance: float = 0.0  # Distance along wall baseline from start_point in meters
    side: Literal["INTERIOR", "EXTERIOR", "CENTER"] = "INTERIOR"
    standoff: float = 0.0  # Gap between back of fixture and wall surface (0.0 = flush)

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @model_validator(mode="before")
    @classmethod
    def handle_offset_list(cls, data: Any) -> Any:
        if isinstance(data, dict):
            off = data.get("offset")
            if off and isinstance(off, (list, tuple)) and len(off) >= 3:
                if "offset_x" not in data:
                    data["offset_x"] = float(off[0])
                if "offset_y" not in data:
                    data["offset_y"] = float(off[1])
                if "offset_z" not in data:
                    data["offset_z"] = float(off[2])
        return data

    @model_validator(mode="after")
    def check_grid_or_wall(self) -> "TerminalPlacement":
        if not self.grid and not self.wall and not self.position:
            raise ValueError("Either grid, wall, or position must be provided for TerminalPlacement.")
        return self


class IfcSanitaryTerminal(BaseModel):
    class_: Literal["IfcSanitaryTerminal"] = Field(alias="class", default="IfcSanitaryTerminal")
    tag: str
    terminal_type: SanitaryTerminalType = "WATER_CLOSET"
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    width: float = 0.0
    depth: float = 0.0
    height: float = 0.0
    placement: TerminalPlacement
    dimensions: Optional[TerminalDimensions] = None
    cold_water_inlet_diameter: Optional[float] = None
    hot_water_inlet_diameter: Optional[float] = None
    waste_outlet_diameter: Optional[float] = None
    catalog_reference: Optional[str] = None
    catalog_code: Optional[str] = None
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="after")
    def resolve_predefined_type(self) -> "IfcSanitaryTerminal":
        if not self.predefined_type:
            tt = self.terminal_type.upper()
            mapping = {
                "WATER_CLOSET": "WATERCLOSET",
                "WATERCLOSET": "WATERCLOSET",
                "LAVATORY": "WASHHANDBASIN",
                "WASHHANDBASIN": "WASHHANDBASIN",
                "WASH_HAND_BASIN": "WASHHANDBASIN",
                "URINAL": "URINAL",
                "SHOWER": "SHOWER",
                "BATH": "BATH",
                "BIDET": "BIDET",
                "KITCHEN_SINK": "SINK",
                "SINK": "SINK",
            }
            self.predefined_type = mapping.get(tt, "USERDEFINED")
        return self


class IfcWasteTerminal(BaseModel):
    class_: Literal["IfcWasteTerminal"] = Field(alias="class", default="IfcWasteTerminal")
    tag: str
    terminal_type: WasteTerminalType = "FLOORDRAIN"
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    width: float = 0.0
    depth: float = 0.0
    height: float = 0.0
    placement: TerminalPlacement
    dimensions: Optional[TerminalDimensions] = None
    waste_outlet_diameter: Optional[float] = None
    catalog_reference: Optional[str] = None
    catalog_code: Optional[str] = None
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="after")
    def resolve_predefined_type(self) -> "IfcWasteTerminal":
        if not self.predefined_type:
            tt = self.terminal_type.upper()
            mapping = {
                "FLOOR_DRAIN": "FLOORDRAIN",
                "FLOORDRAIN": "FLOORDRAIN",
                "FLOORTRAP": "FLOORTRAP",
                "GULLYSUMP": "GULLYSUMP",
                "GREASE_TRAP": "GREASEINTERCEPTOR",
                "GREASEINTERCEPTOR": "GREASEINTERCEPTOR",
                "ROOFDRAIN": "ROOFDRAIN",
            }
            self.predefined_type = mapping.get(tt, "USERDEFINED")
        return self


class IfcDistributionBoard(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    class_: Literal["IfcDistributionBoard"] = Field(
        alias="class", default="IfcDistributionBoard"
    )
    tag: str
    board_type: BoardType = "CONSUMER_UNIT"
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    width: float = 0.0
    depth: float = 0.0
    height: float = 0.0
    placement: TerminalPlacement
    dimensions: Optional[TerminalDimensions] = None
    voltage: Optional[float] = None
    phases: Optional[Union[int, str]] = None
    main_breaker_rating_amperes: Optional[float] = Field(default=None, alias="main_breaker_rating")
    poles_count: Optional[int] = None
    circuits_count: int = 12
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="after")
    def resolve_board_fields(self) -> "IfcDistributionBoard":
        if self.poles_count is not None and self.circuits_count == 12:
            self.circuits_count = self.poles_count
        elif self.poles_count is None and self.circuits_count != 12:
            self.poles_count = self.circuits_count

        if not self.predefined_type:
            bt = str(self.board_type).upper()
            if bt in ("CONSUMER_UNIT", "CONSUMERUNIT"):
                self.predefined_type = "CONSUMERUNIT"
            elif bt in ("MDB", "PANELBOARD", "DISTRIBUTIONBOARD"):
                self.predefined_type = "DISTRIBUTIONBOARD"
            elif bt in ("MOTORCONTROLCENTER", "SWITCHBOARD", "USERDEFINED", "NOTDEFINED"):
                self.predefined_type = bt
            else:
                self.predefined_type = "DISTRIBUTIONBOARD"
        return self


class IfcElectricDistributionBoard(IfcDistributionBoard):
    class_: Literal["IfcElectricDistributionBoard"] = Field(
        alias="class", default="IfcElectricDistributionBoard"
    )


class IfcLightFixture(BaseModel):
    class_: Literal["IfcLightFixture"] = Field(alias="class", default="IfcLightFixture")
    tag: str
    fixture_type: LightFixtureType = "DOWNLIGHT"
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    width: float = 0.0
    depth: float = 0.0
    height: float = 0.0
    placement: TerminalPlacement
    dimensions: Optional[TerminalDimensions] = None
    power_watts: Optional[float] = None
    wattage: Optional[float] = 12.0
    luminous_flux_lumens: Optional[float] = None
    color_temperature_kelvin: Optional[float] = None
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="after")
    def resolve_light_fields(self) -> "IfcLightFixture":
        if self.power_watts is not None and self.wattage in (12.0, None):
            self.wattage = self.power_watts
        elif self.wattage is not None and self.power_watts is None:
            self.power_watts = self.wattage

        if not self.predefined_type:
            ft = str(self.fixture_type).upper()
            if ft in ("DOWNLIGHT", "BULB", "POINTSOURCE"):
                self.predefined_type = "POINTSOURCE"
            elif ft in ("SPOTLIGHT", "FLOODLIGHT", "DIRECTIONSOURCE"):
                self.predefined_type = "DIRECTIONSOURCE"
            elif ft in ("EMERGENCY", "SECURITYLIGHTING"):
                self.predefined_type = "SECURITYLIGHTING"
            elif ft in ("LED_TUBE", "PENDANT", "WALL_LAMP", "USERDEFINED", "NOTDEFINED"):
                self.predefined_type = ft
            else:
                self.predefined_type = "POINTSOURCE"
        return self


class IfcSwitchingDevice(BaseModel):
    class_: Literal["IfcSwitchingDevice"] = Field(alias="class", default="IfcSwitchingDevice")
    tag: str
    switch_type: SwitchType = "ONE_WAY"
    material: Optional[str] = None
    width: float = 0.0
    depth: float = 0.0
    height: float = 0.0
    placement: TerminalPlacement
    dimensions: Optional[TerminalDimensions] = None
    gangs: int = 1
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="after")
    def resolve_switch_gangs(self) -> "IfcSwitchingDevice":
        self.gangs = max(1, min(4, int(self.gangs or 1)))
        return self


class IfcOutlet(BaseModel):
    class_: Literal["IfcOutlet"] = Field(alias="class", default="IfcOutlet")
    tag: str
    outlet_type: OutletType = "DUPLEX_GROUNDED"
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    width: float = 0.0
    depth: float = 0.0
    height: float = 0.0
    placement: TerminalPlacement
    dimensions: Optional[TerminalDimensions] = None
    gangs: int = 1
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="after")
    def resolve_outlet_fields(self) -> "IfcOutlet":
        self.gangs = max(1, min(4, int(self.gangs or 1)))
        if not self.predefined_type:
            ot = str(self.outlet_type).upper()
            if ot in ("DUPLEX_GROUNDED", "WATERPROOF", "HIGH_POWER", "POWEROUTLET"):
                self.predefined_type = "POWEROUTLET"
            elif ot in ("DATAOUTLET", "TELEPHONEOUTLET", "USERDEFINED", "NOTDEFINED"):
                self.predefined_type = ot
            else:
                self.predefined_type = "POWEROUTLET"
        return self


class IfcDuctSegment(BaseModel):
    class_: Literal["IfcDuctSegment"] = Field(alias="class", default="IfcDuctSegment")
    tag: str
    system_type: DuctSystemType = "EXHAUST_AIR"
    material: Optional[str] = None
    width: float = 0.25   # Duct width in meters (or diameter if circular)
    height: float = 0.20  # Duct height in meters
    placement: PipePlacement
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None


class IfcAirTerminal(BaseModel):
    class_: Literal["IfcAirTerminal"] = Field(alias="class", default="IfcAirTerminal")
    tag: str
    terminal_type: AirTerminalType = "DIFFUSER"
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    width: float = 0.0
    depth: float = 0.0
    height: float = 0.0
    placement: TerminalPlacement
    dimensions: Optional[TerminalDimensions] = None
    flow_rate_cfm: Optional[float] = None
    air_flow_rate_m3h: Optional[float] = None
    face_area_m2: Optional[float] = None
    neck_width: Optional[float] = None
    neck_depth: Optional[float] = None
    neck_diameter: Optional[float] = None
    neck_size: Optional[Union[float, Tuple[float, float], List[float]]] = None
    throw_distance_m: Optional[float] = None
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="after")
    def resolve_air_terminal_fields(self) -> "IfcAirTerminal":
        if self.air_flow_rate_m3h is not None and self.flow_rate_cfm is None:
            self.flow_rate_cfm = self.air_flow_rate_m3h / 1.69901
        elif self.flow_rate_cfm is not None and self.air_flow_rate_m3h is None:
            self.air_flow_rate_m3h = self.flow_rate_cfm * 1.69901

        if self.neck_size is not None:
            if isinstance(self.neck_size, (int, float)):
                if self.neck_diameter is None:
                    self.neck_diameter = float(self.neck_size)
            elif isinstance(self.neck_size, (tuple, list)) and len(self.neck_size) >= 2:
                if self.neck_width is None:
                    self.neck_width = float(self.neck_size[0])
                if self.neck_depth is None:
                    self.neck_depth = float(self.neck_size[1])

        if not self.predefined_type:
            tt = str(self.terminal_type).upper()
            mapping = {
                "DIFFUSER": "DIFFUSER",
                "SUPPLY_DIFFUSER": "DIFFUSER",
                "EXHAUST_FAN_CEILING": "DIFFUSER",
                "GRILLE": "GRILLE",
                "RETURN_GRILLE": "GRILLE",
                "EXHAUST_FAN_WALL": "GRILLE",
                "KITCHEN_HOOD": "GRILLE",
                "REGISTER": "REGISTER",
                "LOUVRE": "LOUVRE",
            }
            self.predefined_type = mapping.get(tt, "USERDEFINED")
        return self


class IfcDamper(BaseModel):
    class_: Literal["IfcDamper"] = Field(alias="class", default="IfcDamper")
    tag: str
    damper_type: DamperType = "VOLUME_CONTROL_DAMPER"
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    width: float = 0.0
    depth: float = 0.0
    height: float = 0.0
    placement: TerminalPlacement
    dimensions: Optional[TerminalDimensions] = None
    duct_width: Optional[float] = None
    duct_depth: Optional[float] = None
    duct_diameter: Optional[float] = None
    actuator_type: DamperActuatorType = "MANUAL"
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="after")
    def resolve_damper_fields(self) -> "IfcDamper":
        if not self.predefined_type:
            dt = str(self.damper_type).upper()
            mapping = {
                "FIRE_DAMPER": "FIREDAMPER",
                "FIREDAMPER": "FIREDAMPER",
                "SMOKE_DAMPER": "SMOKEDAMPER",
                "SMOKEDAMPER": "SMOKEDAMPER",
                "FIRESMOKE_DAMPER": "FIRESMOKEDAMPER",
                "FIRESMOKEDAMPER": "FIRESMOKEDAMPER",
                "VOLUME_CONTROL_DAMPER": "CONTROLDAMPER",
                "CONTROLDAMPER": "CONTROLDAMPER",
                "BALANCINGDAMPER": "BALANCINGDAMPER",
                "GRAVITY_DAMPER": "GRAVITYDAMPER",
                "GRAVITYDAMPER": "GRAVITYDAMPER",
                "GRAVITYRELIEFDAMPER": "GRAVITYRELIEFDAMPER",
                "BACKDRAFTDAMPER": "BACKDRAFTDAMPER",
            }
            self.predefined_type = mapping.get(dt, "USERDEFINED")
        return self


class IfcFlowController(BaseModel):
    class_: Literal["IfcFlowController"] = Field(alias="class", default="IfcFlowController")
    tag: str
    controller_type: FlowControllerType = "AIR_CONTROLLER"
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    width: float = 0.0
    depth: float = 0.0
    height: float = 0.0
    placement: TerminalPlacement
    dimensions: Optional[TerminalDimensions] = None
    air_flow_rate_m3h: Optional[float] = None
    duct_width: Optional[float] = None
    duct_depth: Optional[float] = None
    duct_diameter: Optional[float] = None
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None

    @model_validator(mode="after")
    def resolve_flow_controller_fields(self) -> "IfcFlowController":
        if not self.predefined_type:
            ct = str(self.controller_type).upper()
            if ct in ("AIR_CONTROLLER", "PRESSURE_CONTROLLER", "USERDEFINED", "NOTDEFINED"):
                self.predefined_type = ct
            else:
                self.predefined_type = "AIR_CONTROLLER"
        return self


class IfcUnitaryEquipment(BaseModel):
    class_: Literal["IfcUnitaryEquipment"] = Field(alias="class", default="IfcUnitaryEquipment")
    tag: str
    equipment_type: HvacEquipmentType = "AC_INDOOR_WALL"
    material: Optional[str] = None
    width: float = 0.0
    depth: float = 0.0
    height: float = 0.0
    placement: TerminalPlacement
    dimensions: Optional[TerminalDimensions] = None
    cooling_capacity_btu: Optional[float] = 12000.0
    ports: Optional[List[IfcDistributionPort]] = Field(default_factory=list)
    layer: Optional[str] = None


class EnergyConversionPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    position: Optional[Tuple[float, float, float]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    rotation: Optional[Union[float, Tuple[float, float, float]]] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_ecd_grid(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", mode="before")
    @classmethod
    def convert_ecd_pos(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v

    @field_validator("rotation", mode="before")
    @classmethod
    def convert_ecd_rotation(cls, v):
        if isinstance(v, (int, float)):
            return (0.0, 0.0, float(v))
        if isinstance(v, (list, tuple)):
            if len(v) == 1:
                return (0.0, 0.0, float(v[0]))
            return tuple(float(x) for x in v)
        return v


class IfcEnergyConversionDevice(BaseModel):
    class_: Literal["IfcEnergyConversionDevice"] = Field(alias="class", default="IfcEnergyConversionDevice")
    tag: str
    name: Optional[str] = None
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    dimensions: Optional[Dimensions] = None
    placement: EnergyConversionPlacement = Field(default_factory=EnergyConversionPlacement)
    properties: Dict[str, Any] = Field(default_factory=dict)
    layer: Optional[str] = "mep/energy_conversion"


class FlowMovingPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    position: Optional[Tuple[float, float, float]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    rotation: Optional[Union[float, Tuple[float, float, float]]] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_fmd_grid(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", mode="before")
    @classmethod
    def convert_fmd_pos(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v

    @field_validator("rotation", mode="before")
    @classmethod
    def convert_fmd_rotation(cls, v):
        if isinstance(v, (int, float)):
            return (0.0, 0.0, float(v))
        if isinstance(v, (list, tuple)):
            if len(v) == 1:
                return (0.0, 0.0, float(v[0]))
            return tuple(float(x) for x in v)
        return v


class IfcFlowMovingDevice(BaseModel):
    class_: Literal["IfcFlowMovingDevice"] = Field(alias="class", default="IfcFlowMovingDevice")
    tag: str
    name: Optional[str] = None
    predefined_type: Optional[str] = None
    material: Optional[str] = None
    dimensions: Optional[Dimensions] = None
    placement: FlowMovingPlacement = Field(default_factory=FlowMovingPlacement)
    properties: Dict[str, Any] = Field(default_factory=dict)
    layer: Optional[str] = "mep/flow_moving"


CoveringType = Literal["CEILING", "FLOORING", "SKIRTING", "CLADDING", "ROOFING", "INSULATION", "MEMBRANE"]


class CoveringPlacement(BaseModel):
    boundary: Optional[List[Tuple[str, str]]] = None  # Grid intersection polygon
    boundary_points: Optional[List[Tuple[float, float]]] = None  # Explicit (X, Y) polygon coordinates in meters
    storey: str
    offset_z: float = 0.0  # Mounting elevation above storey level
    area: Optional[float] = None  # Explicit area in m² if boundary not given
    length: Optional[float] = None  # Explicit length in meters (useful for SKIRTING)
    boundary_offset: Optional[float] = None  # Inner/outer polygon offset in meters (e.g. -0.1)
    clip_to_slab: Optional[bool] = False  # Automatically clip covering boundary to slab boundary

    @field_validator("boundary", mode="before")
    @classmethod
    def convert_boundary_to_str(cls, v):
        if isinstance(v, list):
            return [tuple(str(x) for x in pt) if isinstance(pt, (list, tuple)) else pt for pt in v]
        return v


class IfcCovering(BaseModel):
    class_: Literal["IfcCovering"] = Field(alias="class", default="IfcCovering")
    tag: str
    covering_type: CoveringType = "CEILING"
    material: str
    thickness: float = 0.009  # Thickness in meters
    placement: CoveringPlacement
    layer: Optional[str] = None


RoadType = Literal["HIGHWAY", "CARRIAGEWAY", "ROUNDABOUT", "SERVICE_ROAD", "USERDEFINED"]
BridgeType = Literal["GIRDER", "SLAB", "ARCH", "CABLE_STAYED", "USERDEFINED"]
BridgePartType = Literal["SUBSTRUCTURE", "SUPERSTRUCTURE", "DECK", "PIER", "ABUTMENT", "FOUNDATION", "USERDEFINED", "NOTDEFINED"]
MarinePartType = Literal["BERTH", "JETTY", "QUAY", "PIER", "BREAKWATER", "REVETMENT", "SEAWALL", "GROYNE", "LOCK", "CANAL", "DRYDOCK", "SLIPWAY", "USERDEFINED"]
MooringDeviceType = Literal["BOLLARD", "CLEAT", "FENDER", "MOORING_RING", "MOORING_HOOK", "CATWAY", "USERDEFINED", "NOTDEFINED"]
FenderType = Literal["ARCH", "CONE", "CYLINDRICAL", "CELL"]
BollardType = Literal["TEE", "PILLAR", "STAGHORN", "KIDNEY", "DOUBLE_BITT", "CLEAT", "USERDEFINED"]
NavigationElementType = Literal["BUOY", "BEACON", "LIGHT", "MARKER", "USERDEFINED", "NOTDEFINED"]
LightColorType = Literal["RED", "GREEN", "WHITE", "YELLOW"]
BearingType = Literal["BRIDGEBEARING", "ELASTOMERIC", "POT", "SPHERICAL", "DISK", "ROLLER", "ROCKER", "USERDEFINED", "NOTDEFINED"]
DiscreteAccessoryType = Literal[
    "ANCHORBOLT",
    "BRACKET",
    "CORBEL",
    "EXPANSION_JOINT_DEVICE",
    "INSULATOR",
    "LOCK",
    "PANEL_FASTENER",
    "RAILBRACE",
    "RAILPAD",
    "SHOE",
    "SLIDINGCHAIR",
    "SOUNDABSORPTION",
    "TENSIONINGEQUIPMENT",
    "USERDEFINED",
    "NOTDEFINED",
]
RailwayType = Literal["PASSENGER", "FREIGHT", "MIXED", "HIGH_SPEED", "LIGHT_RAIL", "METRO", "USERDEFINED"]
RailwayPartType = Literal["TRACK", "SUBGRADE", "LINESIDE", "USERDEFINED"]
TrackElementType = Literal["RAIL", "SLEEPER", "TURNOUT", "SWITCH", "DERAILER", "FASTENING", "BLOCK", "USERDEFINED"]
TrackGauge = Literal["STANDARD", "BROAD", "METER", "NARROW", "USERDEFINED"]


class AlignmentPoint(BaseModel):
    x: float
    y: float
    z: float = 0.0
    station: Optional[float] = None
    segment_type: Literal["LINE", "ARC", "CLOTHOID", "PARABOLA"] = "LINE"

    @model_validator(mode="before")
    @classmethod
    def convert_point_list(cls, data: Any) -> Any:
        if isinstance(data, (list, tuple)):
            if len(data) == 2:
                return {"x": float(data[0]), "y": float(data[1]), "z": 0.0}
            elif len(data) >= 3:
                return {"x": float(data[0]), "y": float(data[1]), "z": float(data[2])}
        return data


class AlignmentPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    points: List[AlignmentPoint] = Field(default_factory=list)

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class AlignmentHorizontalSegment(BaseModel):
    segment_type: Literal["LINE", "CIRCULARARC", "CLOTHOID"] = "LINE"
    start_point: Tuple[float, float] = (0.0, 0.0)
    start_direction: float = 0.0  # Heading angle in radians or degrees
    start_radius_of_curvature: float = 0.0  # 0.0 represents infinite/straight
    end_radius_of_curvature: float = 0.0
    segment_length: float = 0.0
    clothoid_constant: Optional[float] = None

    @field_validator("start_point", mode="before")
    @classmethod
    def convert_tuple_2d(cls, v):
        if isinstance(v, (list, tuple)):
            return (float(v[0]), float(v[1]))
        return v


class AlignmentVerticalSegment(BaseModel):
    segment_type: Literal["LINE", "PARABOLA", "CIRCULARARC"] = "LINE"
    start_dist_along: float = 0.0
    horizontal_length: float = 0.0
    start_height: float = 0.0
    start_gradient: float = 0.0  # dz/ds slope
    end_gradient: Optional[float] = None
    radius_of_curvature: Optional[float] = None


class AlignmentCantSegment(BaseModel):
    segment_type: Literal["CONSTANTCANT", "LINEARTRANSITION"] = "CONSTANTCANT"
    start_dist_along: float = 0.0
    horizontal_length: float = 0.0
    start_cant: float = 0.0  # Cant offset in meters or angle
    end_cant: Optional[float] = None


class IfcAlignmentHorizontal(BaseModel):
    class_: Literal["IfcAlignmentHorizontal"] = Field(alias="class", default="IfcAlignmentHorizontal")
    tag: Optional[str] = None
    segments: List[AlignmentHorizontalSegment] = Field(default_factory=list)


class IfcAlignmentVertical(BaseModel):
    class_: Literal["IfcAlignmentVertical"] = Field(alias="class", default="IfcAlignmentVertical")
    tag: Optional[str] = None
    segments: List[AlignmentVerticalSegment] = Field(default_factory=list)


class IfcAlignmentCant(BaseModel):
    class_: Literal["IfcAlignmentCant"] = Field(alias="class", default="IfcAlignmentCant")
    tag: Optional[str] = None
    segments: List[AlignmentCantSegment] = Field(default_factory=list)


class CorridorCrossSection(BaseModel):
    name: str = "carriageway"
    points: List[Tuple[float, float]] = Field(default_factory=list)  # (u, v) local 2D offsets
    material: Optional[str] = None

    @field_validator("points", mode="before")
    @classmethod
    def convert_points_list(cls, v):
        if isinstance(v, list):
            res = []
            for pt in v:
                if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                    res.append((float(pt[0]), float(pt[1])))
                else:
                    res.append(pt)
            return res
        return v


class IfcAlignment(BaseModel):
    class_: Literal["IfcAlignment"] = Field(alias="class", default="IfcAlignment")
    tag: str
    name: Optional[str] = None
    predefined_type: Literal["USERDEFINED", "NOTDEFINED"] = "USERDEFINED"
    start_chainage: float = 0.0
    end_chainage: Optional[float] = None
    design_speed_kmh: Optional[float] = None
    placement: AlignmentPlacement
    horizontal: Optional[IfcAlignmentHorizontal] = None
    vertical: Optional[IfcAlignmentVertical] = None
    cant: Optional[IfcAlignmentCant] = None
    cross_sections: Optional[List[CorridorCrossSection]] = None
    layer: Optional[str] = None


class RoadPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    alignment: Optional[str] = None  # Reference to IfcAlignment tag
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    drape_to: Optional[Union[str, bool]] = None
    camber_slope: float = 0.02
    points: Optional[List[AlignmentPoint]] = None

    @field_validator("grid", "from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class IfcRoad(BaseModel):
    class_: Literal["IfcRoad"] = Field(alias="class", default="IfcRoad")
    tag: str
    material: Optional[str] = None
    predefined_type: RoadType = "CARRIAGEWAY"
    road_width: float = 7.00             # Total roadway / carriageway width (m)
    corridor_length: Optional[float] = None # Road corridor length (m)
    lanes_count: int = 2
    pavement_surface_thickness: float = 0.05  # Asphalt wearing course thickness (m)
    pavement_base_thickness: float = 0.15     # Aggregate base course thickness (m)
    pavement_subbase_thickness: float = 0.20  # Compacted subbase thickness (m)
    placement: RoadPlacement
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_road_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "width" in data and "road_width" not in data:
                data["road_width"] = data["width"]
            if "length" in data and "corridor_length" not in data:
                data["corridor_length"] = data["length"]
        return data

    @property
    def width(self) -> float:
        return self.road_width


class BridgePlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    alignment: Optional[str] = None  # Reference to IfcAlignment tag
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0

    @field_validator("grid", "from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class IfcBridge(BaseModel):
    class_: Literal["IfcBridge"] = Field(alias="class", default="IfcBridge")
    tag: str
    material: Optional[str] = None
    predefined_type: BridgeType = "GIRDER"
    span_length: float = 20.0        # Total bridge span length (m)
    deck_width: float = 10.0         # Bridge deck slab width (m)
    deck_thickness: float = 0.30     # Bridge deck slab thickness (m)
    pier_height: float = 6.0         # Pier height (m)
    pier_count: int = 2              # Number of support piers
    pier_shape: Literal["CYLINDRICAL", "RECTANGULAR"] = "CYLINDRICAL"
    pier_diameter: float = 1.0       # Pier diameter or width (m)
    pier_width: Optional[float] = None
    pier_depth: Optional[float] = None
    placement: BridgePlacement
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_bridge_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "length" in data and "span_length" not in data:
                data["span_length"] = data["length"]
            if "width" in data and "deck_width" not in data:
                data["deck_width"] = data["width"]
        return data


class BridgePartPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    alignment: Optional[str] = None  # Reference to IfcAlignment tag
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    position: Optional[Tuple[float, float, float]] = None

    @field_validator("grid", "from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class RailwayPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    alignment: Optional[str] = None  # Reference to IfcAlignment tag
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    points: Optional[List[AlignmentPoint]] = None

    @field_validator("grid", "from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class IfcRailway(BaseModel):
    class_: Literal["IfcRailway"] = Field(alias="class", default="IfcRailway")
    tag: str
    name: Optional[str] = None
    predefined_type: Literal["RAILWAY", "USERDEFINED", "NOTDEFINED"] = "RAILWAY"
    track_gauge: float = 1.435
    placement: RailwayPlacement
    layer: Optional[str] = None


class IfcRailwayPart(BaseModel):
    class_: Literal["IfcRailwayPart"] = Field(alias="class", default="IfcRailwayPart")
    tag: str
    name: Optional[str] = None
    predefined_type: RailwayPartType = "TRACK"
    placement: RailwayPlacement
    layer: Optional[str] = None


class IfcTrackElement(BaseModel):
    class_: Literal["IfcTrackElement"] = Field(alias="class", default="IfcTrackElement")
    tag: str
    name: Optional[str] = None
    predefined_type: TrackElementType = "RAIL"
    material: Optional[str] = None
    rail_profile: Optional[str] = "UIC60"
    rail_weight_kg_m: float = 60.0
    gauge: float = 1.435
    sleeper_spacing: float = 0.60
    sleeper_length: float = 2.40
    sleeper_width: float = 0.28
    sleeper_height: float = 0.22
    turnout_angle: Optional[float] = None
    placement: RailwayPlacement
    layer: Optional[str] = None


class IfcBuiltSystem(BaseModel):
    class_: Literal["IfcBuiltSystem"] = Field(alias="class", default="IfcBuiltSystem")
    tag: Optional[str] = None
    name: str
    system_type: Optional[str] = "TRACKSYSTEM"
    predefined_type: Optional[str] = "TRACKSYSTEM"
    description: Optional[str] = None
    elements: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def resolve_built_system_type(self) -> "IfcBuiltSystem":
        if not self.predefined_type and self.system_type:
            self.predefined_type = self.system_type.upper()
        elif not self.system_type and self.predefined_type:
            self.system_type = self.predefined_type.upper()
        return self


class IfcBridgePart(BaseModel):
    class_: Literal["IfcBridgePart"] = Field(alias="class", default="IfcBridgePart")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: BridgePartType = "SUPERSTRUCTURE"
    bridge: Optional[str] = None  # Tag of parent IfcBridge
    span_length: Optional[float] = 20.0
    part_width: Optional[float] = 10.0
    part_thickness: Optional[float] = 0.30
    part_height: Optional[float] = 2.0
    placement: BridgePartPlacement = Field(default_factory=BridgePartPlacement)
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_bridge_part_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "length" in data and "span_length" not in data:
                data["span_length"] = data["length"]
            if "width" in data and "part_width" not in data:
                data["part_width"] = data["width"]
            if "thickness" in data and "part_thickness" not in data:
                data["part_thickness"] = data["thickness"]
            if "height" in data and "part_height" not in data:
                data["part_height"] = data["height"]
        return data

    @property
    def width(self) -> Optional[float]:
        return self.part_width

    @property
    def height(self) -> Optional[float]:
        return self.part_height


FacilityPartType = Literal[
    "ROADWAY", "SIDEWALK", "INTERSECTION", "JUNCTION", "PARKING",
    "PAVEMENT", "SHOULDER", "MEDIAN", "ISLAND", "SUPERSTRUCTURE",
    "SUBSTRUCTURE", "TRACK", "USERDEFINED", "NOTDEFINED"
]


class FacilityPartPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    alignment: Optional[str] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    elevation: Optional[float] = None
    boundary: Optional[List[Tuple[float, float]]] = None
    points: Optional[List[Tuple[float, float, float]]] = None

    @field_validator("grid", "from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class IfcFacilityPart(BaseModel):
    class_: Literal["IfcFacilityPart"] = Field(alias="class", default="IfcFacilityPart")
    tag: str
    name: Optional[str] = None
    facility: Optional[str] = None
    predefined_type: FacilityPartType = "ROADWAY"
    description: Optional[str] = None
    placement: Optional[FacilityPartPlacement] = None
    layer: Optional[str] = None


class IfcRoadPart(BaseModel):
    class_: Literal["IfcRoadPart"] = Field(alias="class", default="IfcRoadPart")
    tag: str
    name: Optional[str] = None
    facility: Optional[str] = None
    predefined_type: FacilityPartType = "ROADWAY"
    description: Optional[str] = None
    placement: Optional[FacilityPartPlacement] = None
    layer: Optional[str] = None


class DiscreteAccessoryPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    position: Optional[Tuple[float, float, float]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    rotation: Optional[Union[float, Tuple[float, float, float]]] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_da_grid(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", "rotation", mode="before")
    @classmethod
    def convert_da_pos_rot(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v


class IfcDiscreteAccessory(BaseModel):
    class_: Literal["IfcDiscreteAccessory"] = Field(alias="class", default="IfcDiscreteAccessory")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: DiscreteAccessoryType = "ANCHORBOLT"
    width: float = 0.20
    depth: float = 0.20
    height: float = 0.30
    placement: DiscreteAccessoryPlacement = Field(default_factory=DiscreteAccessoryPlacement)
    layer: Optional[str] = "structure/accessories"


class BearingPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    position: Optional[Tuple[float, float, float]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    rotation: Optional[Union[float, Tuple[float, float, float]]] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_bearing_grid(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", mode="before")
    @classmethod
    def convert_bearing_position(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v


class IfcBearing(BaseModel):
    class_: Literal["IfcBearing"] = Field(alias="class", default="IfcBearing")
    tag: str
    material: Optional[str] = None
    predefined_type: BearingType = "BRIDGEBEARING"
    bridge_part: Optional[str] = None  # Tag of parent IfcBridgePart
    width: float = 0.50
    depth: float = 0.50
    height: float = 0.20
    placement: BearingPlacement = Field(default_factory=BearingPlacement)
    layer: Optional[str] = None


class MarinePartPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    alignment: Optional[str] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    position: Optional[Tuple[float, float, float]] = None
    rotation: Optional[Union[float, Tuple[float, float, float]]] = None

    @field_validator("grid", "from_grid", "to_grid", mode="before")
    @classmethod
    def convert_marine_grid(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", "rotation", mode="before")
    @classmethod
    def convert_marine_pos_rot(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v


class IfcMarinePart(BaseModel):
    class_: Literal["IfcMarinePart"] = Field(alias="class", default="IfcMarinePart")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: MarinePartType = "BERTH"
    length: float = 30.0
    width: float = 12.0
    deck_thickness: float = 0.50
    deck_elevation: float = 0.0
    depth: float = 10.0
    wall_height: Optional[float] = None
    crest_width: Optional[float] = None
    crest_elevation: Optional[float] = None
    base_width: Optional[float] = None
    parapet_height: Optional[float] = None
    slope_ratio: Optional[float] = None
    armor_weight_tons: Optional[float] = None
    chamber_length: float = 100.0
    chamber_width: float = 16.0
    wall_thickness: float = 2.5
    invert_thickness: float = 2.0
    dock_length: Optional[float] = None
    dock_width: Optional[float] = None
    dock_depth: Optional[float] = None
    floor_slope: Optional[float] = None
    sill_elevation: Optional[float] = None
    piles: Optional[FootingPiles] = None
    placement: MarinePartPlacement = Field(default_factory=MarinePartPlacement)
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_marine_part_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            ptype = str(data.get("predefined_type", "")).upper()
            if ptype in ("LOCK", "CANAL"):
                if "length" in data and "chamber_length" not in data:
                    data["chamber_length"] = float(data["length"])
                elif "chamber_length" in data and ("length" not in data or data.get("length") == 30.0):
                    data["length"] = float(data["chamber_length"])
                if "width" in data and "chamber_width" not in data:
                    data["chamber_width"] = float(data["width"])
            if "thickness" in data and "deck_thickness" not in data:
                data["deck_thickness"] = data["thickness"]
            if "elevation" in data and "deck_elevation" not in data:
                data["deck_elevation"] = data["elevation"]
            if ptype in ("SEAWALL", "GROYNE"):
                if "height" in data and "wall_height" not in data:
                    data["wall_height"] = data["height"]
                if "base_width" not in data and "width" in data:
                    data["base_width"] = data["width"]
            elif ptype in ("DRYDOCK", "SLIPWAY"):
                if "dock_length" in data and "length" not in data:
                    data["length"] = data["dock_length"]
                elif "length" in data and "dock_length" not in data:
                    data["dock_length"] = data["length"]
                if "dock_width" in data and "width" not in data:
                    data["width"] = data["dock_width"]
                elif "width" in data and "dock_width" not in data:
                    data["dock_width"] = data["width"]
                if "dock_depth" in data and "depth" not in data:
                    data["depth"] = data["dock_depth"]
                elif "depth" in data and "dock_depth" not in data:
                    data["dock_depth"] = data["depth"]
            else:
                if "crest_width" in data and "width" not in data:
                    data["width"] = data["crest_width"]
                if "crest_elevation" in data and "deck_elevation" not in data:
                    data["deck_elevation"] = data["crest_elevation"]
            if "pile_count" in data and "piles" not in data:
                data["piles"] = {
                    "count": data["pile_count"],
                    "length": data.get("pile_length", 15.0),
                    "spacing": data.get("pile_spacing"),
                }
        return data

    @model_validator(mode="after")
    def validate_marine_part_params(self) -> "IfcMarinePart":
        if self.predefined_type in ("SEAWALL", "GROYNE"):
            if self.wall_height is None or self.crest_width is None or self.base_width is None:
                raise ValueError(
                    f"Marine part '{self.tag}' of type '{self.predefined_type}' requires 'wall_height', 'crest_width', and 'base_width'."
                )
        if self.dock_length is None:
            self.dock_length = self.length
        elif self.length == 30.0 and self.dock_length != 30.0:
            self.length = self.dock_length

        if self.dock_width is None:
            self.dock_width = self.width
        elif self.width == 12.0 and self.dock_width != 12.0:
            self.width = self.dock_width

        if self.dock_depth is None:
            self.dock_depth = self.depth
        elif self.depth == 10.0 and self.dock_depth != 10.0:
            self.depth = self.dock_depth

        return self


class MooringDevicePlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    quay_wall: Optional[str] = None
    marine_part: Optional[str] = None
    face: Literal["FRONT", "BACK", "LEFT", "RIGHT", "NORTH", "SOUTH", "EAST", "WEST", "AUTO"] = "FRONT"
    position: Optional[Tuple[float, float, float]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    rotation: Optional[Union[float, Tuple[float, float, float]]] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_mooring_grid(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("position", "rotation", mode="before")
    @classmethod
    def convert_mooring_pos_rot(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v


class IfcMooringDevice(BaseModel):
    class_: Literal["IfcMooringDevice"] = Field(alias="class", default="IfcMooringDevice")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: MooringDeviceType = "FENDER"
    fender_type: FenderType = "ARCH"
    bollard_type: Optional[BollardType] = None
    capacity_tons: Optional[float] = None
    base_plate_width: Optional[float] = None
    base_plate_length: Optional[float] = None
    anchor_bolts_count: Optional[int] = None
    height_mm: float = 800.0
    length_mm: float = 1500.0
    frontal_panel: bool = True
    quay_wall: Optional[str] = None
    marine_part: Optional[str] = None
    placement: MooringDevicePlacement = Field(default_factory=MooringDevicePlacement)
    layer: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def resolve_mooring_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            quay = data.get("quay_wall") or data.get("marine_part")
            if quay:
                if "quay_wall" not in data:
                    data["quay_wall"] = quay
                if "placement" not in data:
                    data["placement"] = {"quay_wall": quay}
                elif isinstance(data.get("placement"), dict) and "quay_wall" not in data["placement"]:
                    data["placement"]["quay_wall"] = quay

            ptype = str(data.get("predefined_type", "")).upper()
            if ptype == "BOLLARD":
                if "capacity_tons" not in data or data["capacity_tons"] is None:
                    data["capacity_tons"] = 50.0
                if "base_plate_width" not in data or data["base_plate_width"] is None:
                    data["base_plate_width"] = 0.60
                if "base_plate_length" not in data or data["base_plate_length"] is None:
                    data["base_plate_length"] = 0.60
                if "anchor_bolts_count" not in data or data["anchor_bolts_count"] is None:
                    data["anchor_bolts_count"] = 4
                if "bollard_type" not in data or data["bollard_type"] is None:
                    data["bollard_type"] = "TEE"
            elif ptype == "CLEAT":
                if "capacity_tons" not in data or data["capacity_tons"] is None:
                    data["capacity_tons"] = 10.0
                if "base_plate_width" not in data or data["base_plate_width"] is None:
                    data["base_plate_width"] = 0.30
                if "base_plate_length" not in data or data["base_plate_length"] is None:
                    data["base_plate_length"] = 0.50
                if "anchor_bolts_count" not in data or data["anchor_bolts_count"] is None:
                    data["anchor_bolts_count"] = 2
                if "bollard_type" not in data or data["bollard_type"] is None:
                    data["bollard_type"] = "CLEAT"
        return data


class IfcNavigationElement(BaseModel):
    class_: Literal["IfcNavigationElement"] = Field(alias="class", default="IfcNavigationElement")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: NavigationElementType = "BUOY"
    focal_height: float = 5.0
    light_color: LightColorType = "GREEN"
    nominal_range_nm: float = 6.0
    anchor_chain_length: Optional[float] = 20.0
    placement: MarinePartPlacement = Field(default_factory=MarinePartPlacement)
    layer: Optional[str] = None


PavementType = Literal["FLEXIBLE", "RIGID", "USERDEFINED", "NOTDEFINED"]
KerbType = Literal["KERB", "BORDER", "FLUSH", "RAISED", "USERDEFINED", "NOTDEFINED"]
ImpactProtectionType = Literal["CRASHCUSHION", "FENDER", "BUMPER", "USERDEFINED", "NOTDEFINED"]
DistributionChamberElementType = Literal["MANHOLE", "INSPECTIONCHAMBER", "INSPECTIONPIT", "SUMP", "TRENCH", "USERDEFINED", "NOTDEFINED"]


class PavementPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    alignment: Optional[str] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    boundary: Optional[List[Tuple[float, float]]] = None
    boundary_grid: Optional[List[Tuple[str, str]]] = None

    @field_validator("grid", "from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("boundary_grid", mode="before")
    @classmethod
    def convert_boundary_grid_to_str(cls, v):
        if isinstance(v, list):
            return [tuple(str(x) for x in pt) if isinstance(pt, (list, tuple)) else pt for pt in v]
        return v


class IfcPavement(BaseModel):
    class_: Literal["IfcPavement"] = Field(alias="class", default="IfcPavement")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: PavementType = "FLEXIBLE"
    thickness: float = 0.10             # Total pavement layer thickness (m)
    width: Optional[float] = None       # Pavement width (m)
    length: Optional[float] = None      # Pavement length (m)
    area: Optional[float] = None        # Pavement surface area (m2)
    volume: Optional[float] = None      # Pavement total volume (m3)
    placement: PavementPlacement = Field(default_factory=PavementPlacement)
    layer: Optional[str] = None


class KerbPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    alignment: Optional[str] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    points: Optional[List[Tuple[float, float, float]]] = None

    @field_validator("grid", "from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class IfcKerb(BaseModel):
    class_: Literal["IfcKerb"] = Field(alias="class", default="IfcKerb")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: KerbType = "KERB"
    width: float = 0.15                 # Kerb cross-section width (m)
    height: float = 0.30                # Kerb cross-section height (m)
    length: Optional[float] = None      # Kerb length along road edge (m)
    placement: KerbPlacement = Field(default_factory=KerbPlacement)
    layer: Optional[str] = None


class ImpactProtectionPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    alignment: Optional[str] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    points: Optional[List[Tuple[float, float, float]]] = None

    @field_validator("grid", "from_grid", "to_grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class IfcImpactProtectionDevice(BaseModel):
    class_: Literal["IfcImpactProtectionDevice"] = Field(alias="class", default="IfcImpactProtectionDevice")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: ImpactProtectionType = "CRASHCUSHION"
    width: float = 0.20                 # Barrier width (m)
    height: float = 0.80                # Barrier height (m)
    length: Optional[float] = None      # Barrier length (m)
    placement: ImpactProtectionPlacement = Field(default_factory=ImpactProtectionPlacement)
    layer: Optional[str] = None


class DistributionChamberPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    position: Optional[Tuple[float, float, float]] = None

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class IfcDistributionChamberElement(BaseModel):
    class_: Literal["IfcDistributionChamberElement", "IfcDistributionChamber"] = Field(alias="class", default="IfcDistributionChamberElement")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: DistributionChamberElementType = "MANHOLE"
    width: float = 1.20                 # Outer width / diameter (m)
    length: float = 1.20                # Outer length (m)
    height: float = 1.50                # Chamber depth / height (m)
    wall_thickness: float = 0.15        # Precast wall thickness (m)
    invert_elevation: Optional[float] = None
    placement: DistributionChamberPlacement = Field(default_factory=DistributionChamberPlacement)
    layer: Optional[str] = None


IfcDistributionChamber = IfcDistributionChamberElement


DistributionFlowElementType = Literal[
    "CULVERT", "DRAINAGE_CHANNEL", "GULLY", "INLET", "OUTLET", "MANHOLE", "USERDEFINED", "NOTDEFINED"
]


class CulvertPlacement(BaseModel):
    storey: Optional[str] = None
    grid: Optional[Tuple[str, str]] = None
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    grid_start: Optional[Tuple[str, str]] = None
    grid_end: Optional[Tuple[str, str]] = None
    start_point: Optional[Tuple[float, float, float]] = None
    end_point: Optional[Tuple[float, float, float]] = None
    inlet_elevation: Optional[float] = None
    outlet_elevation: Optional[float] = None
    position: Optional[Tuple[float, float, float]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    rotation: Optional[Union[float, Tuple[float, float, float]]] = None

    @model_validator(mode="before")
    @classmethod
    def sync_grid_aliases(cls, data):
        if isinstance(data, dict):
            if "grid_start" in data and "from_grid" not in data:
                data["from_grid"] = data["grid_start"]
            elif "from_grid" in data and "grid_start" not in data:
                data["grid_start"] = data["from_grid"]
            if "grid_end" in data and "to_grid" not in data:
                data["to_grid"] = data["grid_end"]
            elif "to_grid" in data and "grid_end" not in data:
                data["grid_end"] = data["to_grid"]
        return data

    @field_validator("grid", "from_grid", "to_grid", "grid_start", "grid_end", mode="before")
    @classmethod
    def convert_culvert_grid(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("start_point", "end_point", "position", "rotation", mode="before")
    @classmethod
    def convert_culvert_pos(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(float(x) for x in v)
        return v


class IfcDistributionFlowElement(BaseModel):
    class_: Literal["IfcDistributionFlowElement"] = Field(alias="class", default="IfcDistributionFlowElement")
    tag: str
    name: Optional[str] = None
    material: Optional[str] = None
    predefined_type: DistributionFlowElementType = "CULVERT"
    internal_span: float = 2.0
    internal_rise: float = 2.0
    wall_thickness: float = 0.25
    slab_thickness: float = 0.25
    length: Optional[float] = None
    slope_pct: float = 0.5
    cell_count: int = 1
    placement: CulvertPlacement = Field(default_factory=CulvertPlacement)
    layer: Optional[str] = None


# Civil Earthworks & Retaining Structures

EarthworksElementType = Literal[
    "RETAINING_STRUCTURE", "PAVEMENT", "GABION", "CRIB_WALL", "REINFORCED_SOIL",
    "BERM", "TERRACE", "DRAINAGE", "SOIL_NAILING", "ROCK_BOLT", "USERDEFINED", "NOTDEFINED"
]
EarthworksCutType = Literal[
    "EXCAVATION", "CUT", "CUTTING", "TRENCH", "BASEMENT_EXCAVATION", "BASE_EXCAVATION",
    "DREDGING", "OVEREXCAVATION", "PAVEMENTMILLING", "STEPEXCAVATION", "TOPSOILREMOVAL",
    "USERDEFINED", "NOTDEFINED"
]
EarthworksFillType = Literal[
    "EMBANKMENT", "BACKFILL", "BERM", "SLOPE_FILL", "SLOPEFILL", "SUBGRADE", "SUBGRADEBED",
    "COUNTERWEIGHT", "TRANSITIONSECTION", "USERDEFINED", "NOTDEFINED"
]
GeotechnicalStratumType = Literal["SOLID", "VOID", "WATER", "SOIL", "ROCK", "CLAY", "SAND", "GRAVEL", "SILT", "USERDEFINED", "NOTDEFINED"]
RetainingWallType = Literal["CANTILEVER_WALL", "GRAVITY_WALL", "SHEET_PILE_WALL", "DIAPHRAGM_WALL", "USERDEFINED"]


class EarthworksPlacement(BaseModel):
    storey: str
    grid: Optional[Tuple[str, str]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0
    boundary: Optional[List[Tuple[str, str]]] = None  # Grid intersection polygon
    boundary_points: Optional[List[Tuple[float, float]]] = None  # Local 2D points (x, y)

    @field_validator("grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v

    @field_validator("boundary", mode="before")
    @classmethod
    def convert_boundary_to_str(cls, v):
        if isinstance(v, list):
            return [tuple(str(x) for x in pt) if isinstance(pt, (list, tuple)) else pt for pt in v]
        return v


class SlopeStabilizationConfig(BaseModel):
    nail_length: float = 6.0
    spacing_x: float = 1.5
    spacing_y: float = 1.5
    inclination_deg: float = 15.0
    shotcrete_thickness: float = 0.10
    hole_diameter: float = 0.10


class IfcEarthworksElement(BaseModel):
    class_: Literal["IfcEarthworksElement"] = Field(alias="class", default="IfcEarthworksElement")
    tag: str
    predefined_type: EarthworksElementType = "RETAINING_STRUCTURE"
    material: Optional[str] = None
    width: Optional[float] = None
    depth: Optional[float] = None  # Height/depth (m)
    length: Optional[float] = None
    height: Optional[float] = None  # Height of element (m)
    base_thickness: Optional[float] = None  # Base thickness / width at bottom (m)
    step_batter: float = 0.0  # Horizontal step back per tier (m), e.g. 0.10m
    tier_height: Optional[float] = None  # Height of individual tiers (m), default e.g. 1.0m
    mesh_wire_dia_mm: Optional[float] = None  # Wire mesh diameter for gabion cages (mm)
    volume: Optional[float] = None
    surface_area: Optional[float] = None
    slope_stabilization: Optional[SlopeStabilizationConfig] = None
    placement: EarthworksPlacement
    layer: Optional[str] = None

    @model_validator(mode="after")
    def resolve_slope_stabilization(self) -> "IfcEarthworksElement":
        if self.slope_stabilization is None and str(self.predefined_type).upper() in ("SOIL_NAILING", "ROCK_BOLT"):
            self.slope_stabilization = SlopeStabilizationConfig()
        return self


class IfcEarthworksCut(BaseModel):
    class_: Literal["IfcEarthworksCut"] = Field(alias="class", default="IfcEarthworksCut")
    tag: str
    predefined_type: EarthworksCutType = "CUT"
    material: Optional[str] = None
    width: Optional[float] = None
    depth: Optional[float] = None  # Average depth (m)
    length: Optional[float] = None
    cut_volume: Optional[float] = None  # Explicit volume (m3)
    footprint_area: Optional[float] = None  # Explicit bottom footprint area (m2)
    placement: EarthworksPlacement
    layer: Optional[str] = None


class IfcEarthworksFill(BaseModel):
    class_: Literal["IfcEarthworksFill"] = Field(alias="class", default="IfcEarthworksFill")
    tag: str
    predefined_type: EarthworksFillType = "EMBANKMENT"
    material: Optional[str] = None
    material_type: Optional[str] = "soil"  # soil, gravel, sand, lean_concrete
    compaction_ratio: float = 0.95  # e.g. 0.95 (95% compaction ratio)
    width: Optional[float] = None
    depth: Optional[float] = None  # Height/depth of fill layer (m)
    length: Optional[float] = None
    fill_volume: Optional[float] = None  # Loose or baseline volume (m3)
    compacted_volume: Optional[float] = None  # Compacted volume (m3)
    surface_area: Optional[float] = None  # Surface area (m2)
    placement: EarthworksPlacement
    layer: Optional[str] = None


class IfcGeotechnicalStratum(BaseModel):
    class_: Literal["IfcGeotechnicalStratum"] = Field(alias="class", default="IfcGeotechnicalStratum")
    tag: str
    predefined_type: GeotechnicalStratumType = "SOLID"
    material: Optional[str] = None
    soil_type: Optional[str] = "clay"  # clay, sand, silt, gravel, rock
    top_elevation: Optional[float] = None
    bottom_elevation: Optional[float] = None
    thickness: Optional[float] = None  # Stratum thickness (m)
    width: Optional[float] = None
    length: Optional[float] = None
    volume: Optional[float] = None
    area: Optional[float] = None
    placement: EarthworksPlacement
    layer: Optional[str] = None


class IfcSoil(BaseModel):
    class_: Literal["IfcSoil"] = Field(alias="class", default="IfcSoil")
    tag: str
    material: Optional[str] = None
    soil_type: Optional[str] = "topsoil"  # topsoil, clay, sand, gravel
    density_kg_m3: float = 1800.0  # Soil density kg/m3
    bearing_capacity_kpa: Optional[float] = None  # Allowable bearing capacity in kPa
    moisture_content_percent: Optional[float] = None
    thickness: Optional[float] = None  # Stratum thickness (m)
    depth: Optional[float] = None
    width: Optional[float] = None
    length: Optional[float] = None
    volume: Optional[float] = None
    area: Optional[float] = None
    placement: EarthworksPlacement
    layer: Optional[str] = None


class RetainingWallPlacement(BaseModel):
    storey: str
    from_grid: Optional[Tuple[str, str]] = None
    to_grid: Optional[Tuple[str, str]] = None
    grid: Optional[Tuple[str, str]] = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    offset_z: float = 0.0

    @field_validator("from_grid", "to_grid", "grid", mode="before")
    @classmethod
    def convert_grid_items_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return tuple(str(x) for x in v)
        return v


class RetainingWallReinforcement(BaseModel):
    stem_main: Optional[str] = None  # e.g. "DB16 @ 0.15m"
    stem_distribution: Optional[str] = None  # e.g. "DB12 @ 0.20m"
    footing_mesh: Optional[str] = None  # e.g. "DB16 @ 0.15m"


class IfcRetainingWall(BaseModel):
    class_: Literal["IfcRetainingWall"] = Field(alias="class", default="IfcRetainingWall")
    tag: str
    material: str
    predefined_type: RetainingWallType = "CANTILEVER_WALL"
    length: float = 10.0  # Wall length along alignment (m)
    stem_height: float = 3.0  # Height of vertical stem (m)
    stem_thickness: float = 0.30  # Thickness of vertical stem (m)
    footing_base_width: float = 2.0  # Total base width of footing slab (m)
    toe_length: float = 0.60  # Length of front toe projection (m)
    heel_length: float = 1.10  # Length of rear heel projection (m)
    footing_thickness: float = 0.40  # Thickness of base footing slab (m)
    placement: RetainingWallPlacement
    reinforcement: Optional[RetainingWallReinforcement] = None
    layer: Optional[str] = None


IFC4_DISTRIBUTION_9_ATTR_CLASSES = {
    "IFCACTUATOR", "IFCAIRTERMINAL", "IFCAIRTERMINALBOX", "IFCAIRTOAIRHEATRECOVERY", "IFCALARM",
    "IFCAUDIOVISUALAPPLIANCE", "IFCBOILER", "IFCBURNER", "IFCCABLECARRIERFITTING", "IFCCABLECARRIERSEGMENT",
    "IFCCABLEFITTING", "IFCCABLESEGMENT", "IFCCHILLER", "IFCCOIL", "IFCCOMMUNICATIONSAPPLIANCE",
    "IFCCOMPRESSOR", "IFCCONDENSER", "IFCCONTROLLER", "IFCCOOLEDBEAM", "IFCCOOLINGTOWER", "IFCDAMPER",
    "IFCDISTRIBUTIONCHAMBERELEMENT", "IFCDUCTFITTING", "IFCDUCTSEGMENT", "IFCDUCTSILENCER",
    "IFCELECTRICAPPLIANCE", "IFCELECTRICDISTRIBUTIONBOARD", "IFCELECTRICFLOWSTORAGEDEVICE",
    "IFCELECTRICGENERATOR", "IFCELECTRICMOTOR", "IFCELECTRICTIMECONTROL", "IFCENGINE",
    "IFCEVAPORATIVECOOLER", "IFCEVAPORATOR", "IFCFAN", "IFCFILTER", "IFCFIRESUPPRESSIONTERMINAL",
    "IFCFLOWINSTRUMENT", "IFCFLOWMETER", "IFCHEATEXCHANGER", "IFCHUMIDIFIER", "IFCINTERCEPTOR",
    "IFCJUNCTIONBOX", "IFCLAMP", "IFCLIGHTFIXTURE", "IFCMEDICALDEVICE", "IFCMOTORCONNECTION", "IFCOUTLET",
    "IFCPIPEFITTING", "IFCPIPESEGMENT", "IFCPROTECTIVEDEVICE", "IFCPROTECTIVEDEVICETRIPPINGUNIT",
    "IFCPUMP", "IFCSANITARYTERMINAL", "IFCSENSOR", "IFCSOLARDEVICE", "IFCSPACEHEATER",
    "IFCSTACKTERMINAL", "IFCSWITCHINGDEVICE", "IFCTANK", "IFCTRANSFORMER", "IFCTUBEBUNDLE",
    "IFCUNITARYCONTROLELEMENT", "IFCUNITARYEQUIPMENT", "IFCVALVE", "IFCWASTETERMINAL"
}

IFC4_DISTRIBUTION_8_ATTR_CLASSES = {
    "IFCDISTRIBUTIONCONTROLELEMENT", "IFCDISTRIBUTIONELEMENT", "IFCDISTRIBUTIONFLOWELEMENT",
    "IFCENERGYCONVERSIONDEVICE", "IFCFLOWCONTROLLER", "IFCFLOWFITTING", "IFCFLOWMOVINGDEVICE",
    "IFCFLOWSEGMENT", "IFCFLOWSTORAGEDEVICE", "IFCFLOWTERMINAL", "IFCFLOWTREATMENTDEVICE"
}

IFC4_DISTRIBUTION_CLASSES = {
    "IfcActuator", "IfcAirTerminal", "IfcAirTerminalBox", "IfcAirToAirHeatRecovery", "IfcAlarm",
    "IfcAudioVisualAppliance", "IfcBoiler", "IfcBurner", "IfcCableCarrierFitting", "IfcCableCarrierSegment",
    "IfcCableFitting", "IfcCableSegment", "IfcChiller", "IfcCoil", "IfcCommunicationsAppliance",
    "IfcCompressor", "IfcCondenser", "IfcController", "IfcCooledBeam", "IfcCoolingTower", "IfcDamper",
    "IfcDistributionChamberElement", "IfcDuctFitting", "IfcDuctSegment", "IfcDuctSilencer",
    "IfcElectricAppliance", "IfcElectricDistributionBoard", "IfcElectricFlowStorageDevice",
    "IfcElectricGenerator", "IfcElectricMotor", "IfcElectricTimeControl", "IfcEngine",
    "IfcEvaporativeCooler", "IfcEvaporator", "IfcFan", "IfcFilter", "IfcFireSuppressionTerminal",
    "IfcFlowInstrument", "IfcFlowMeter", "IfcHeatExchanger", "IfcHumidifier", "IfcInterceptor",
    "IfcJunctionBox", "IfcLamp", "IfcLightFixture", "IfcMedicalDevice", "IfcMotorConnection", "IfcOutlet",
    "IfcPipeFitting", "IfcPipeSegment", "IfcProtectiveDevice", "IfcProtectiveDeviceTrippingUnit",
    "IfcPump", "IfcSanitaryTerminal", "IfcSensor", "IfcSolarDevice", "IfcSpaceHeater",
    "IfcStackTerminal", "IfcSwitchingDevice", "IfcTank", "IfcTransformer", "IfcTubeBundle",
    "IfcUnitaryControlElement", "IfcUnitaryEquipment", "IfcValve", "IfcWasteTerminal",
    "IfcDistributionControlElement", "IfcDistributionElement", "IfcDistributionFlowElement",
    "IfcEnergyConversionDevice", "IfcFlowController", "IfcFlowFitting", "IfcFlowMovingDevice",
    "IfcFlowSegment", "IfcFlowStorageDevice", "IfcFlowTerminal", "IfcFlowTreatmentDevice"
}

KNOWN_ELEMENT_CLASSES = {
    "IfcColumn",
    "IfcBeam",
    "IfcMember",
    "IfcWall",
    "IfcDoor",
    "IfcWindow",
    "IfcFooting",
    "IfcSlab",
    "IfcCovering",
    "IfcStair",
    "IfcStairFlight",
    "IfcRamp",
    "IfcRailing",
    "IfcRoof",
    "IfcCurtainWall",
    "IfcPlate",
    "IfcPipeSegment",
    "IfcCableCarrierSegment",
    "IfcDuctSegment",
    "IfcSanitaryTerminal",
    "IfcWasteTerminal",
    "IfcDistributionBoard",
    "IfcElectricDistributionBoard",
    "IfcLightFixture",
    "IfcSwitchingDevice",
    "IfcOutlet",
    "IfcAirTerminal",
    "IfcDamper",
    "IfcFlowController",
    "IfcUnitaryEquipment",
    "IfcEarthworksElement",
    "IfcEarthworksCut",
    "IfcEarthworksFill",
    "IfcGeotechnicalStratum",
    "IfcSoil",
    "IfcRetainingWall",
    "IfcAlignment",
    "IfcRoad",
    "IfcPavement",
    "IfcKerb",
    "IfcImpactProtectionDevice",
    "IfcBridge",
    "IfcRailway",
    "IfcRailwayPart",
    "IfcTrackElement",
    "IfcBridgePart",
    "IfcBearing",
    "IfcMarineFacility",
    "IfcMarinePart",
    "IfcMooringDevice",
    "IfcNavigationElement",
    "IfcDistributionChamberElement",
    "IfcFurniture",
    "IfcFurnishingElement",
    "IfcCustomElement",
} | IFC4_DISTRIBUTION_CLASSES


class MainPipeDefinition(BaseModel):
    tag: Optional[str] = None
    from_: Optional[Union[Dict[str, Any], PipePoint, str]] = Field(default=None, alias="from")
    to: Optional[Union[Dict[str, Any], PipePoint, str]] = Field(default=None, alias="to")
    diameter: Optional[float] = None
    nominal_diameter: Optional[float] = None

    @model_validator(mode="after")
    def sync_diameter(self) -> "MainPipeDefinition":
        if self.diameter is None and self.nominal_diameter is not None:
            self.diameter = self.nominal_diameter
        elif self.nominal_diameter is None and self.diameter is not None:
            self.nominal_diameter = self.diameter
        return self


class PipeBranchDefinition(BaseModel):
    tag: Optional[str] = None
    branch_from: Optional[str] = None
    target_fixture: Optional[str] = None
    fixture: Optional[str] = None
    target_port: Optional[str] = None
    diameter: Optional[float] = None
    branch_diameter: Optional[float] = None
    auto_reducer: bool = False
    fitting_type: Optional[str] = None
    slope: Optional[float] = None

    @model_validator(mode="after")
    def sync_branch_fields(self) -> "PipeBranchDefinition":
        if self.target_fixture is None and self.fixture is not None:
            self.target_fixture = self.fixture
        elif self.fixture is None and self.target_fixture is not None:
            self.fixture = self.target_fixture

        if self.diameter is None and self.branch_diameter is not None:
            self.diameter = self.branch_diameter
        elif self.branch_diameter is None and self.diameter is not None:
            self.branch_diameter = self.diameter
        return self


class CollectorPipeDefinition(BaseModel):
    tag: Optional[str] = None
    discharge_to: Optional[str] = None
    slope: Optional[float] = 0.01
    diameter: Optional[float] = None
    nominal_diameter: Optional[float] = None
    from_: Optional[Union[Dict[str, Any], PipePoint, str]] = Field(default=None, alias="from")
    to: Optional[Union[Dict[str, Any], PipePoint, str]] = Field(default=None, alias="to")

    @model_validator(mode="after")
    def sync_diameter(self) -> "CollectorPipeDefinition":
        if self.diameter is None and self.nominal_diameter is not None:
            self.diameter = self.nominal_diameter
        elif self.nominal_diameter is None and self.diameter is not None:
            self.nominal_diameter = self.diameter
        return self


class GatherFixtureDefinition(BaseModel):
    fixture: Optional[str] = None
    target_fixture: Optional[str] = None
    branch_diameter: Optional[float] = None
    diameter: Optional[float] = None
    fitting_type: Optional[str] = None
    slope: Optional[float] = None
    target_port: Optional[str] = None
    tag: Optional[str] = None

    @model_validator(mode="after")
    def sync_gather_fields(self) -> "GatherFixtureDefinition":
        if self.fixture is None and self.target_fixture is not None:
            self.fixture = self.target_fixture
        elif self.target_fixture is None and self.fixture is not None:
            self.target_fixture = self.fixture

        if self.branch_diameter is None and self.diameter is not None:
            self.branch_diameter = self.diameter
        elif self.diameter is None and self.branch_diameter is not None:
            self.diameter = self.branch_diameter
        return self


class HomeRunDefinition(BaseModel):
    from_panel: Optional[str] = None
    to_junction_box: Optional[str] = None
    diameter: Optional[float] = None
    tag: Optional[str] = None


class ConduitDropDefinition(BaseModel):
    to_element: Optional[str] = None
    target_fixture: Optional[str] = None
    diameter: Optional[float] = None
    tag: Optional[str] = None

    @model_validator(mode="after")
    def sync_drop_fields(self) -> "ConduitDropDefinition":
        if self.to_element is None and self.target_fixture is not None:
            self.to_element = self.target_fixture
        elif self.target_fixture is None and self.to_element is not None:
            self.target_fixture = self.to_element
        return self


class DistributionDefinition(BaseModel):
    junction_box: Optional[str] = None
    drops: List[ConduitDropDefinition] = Field(default_factory=list)


class MepNetworkSystem(BaseModel):
    id: str
    system_type: Optional[str] = "DOMESTIC_COLD_WATER"
    material: Optional[str] = None
    main_pipe: Optional[MainPipeDefinition] = None
    branches: List[PipeBranchDefinition] = Field(default_factory=list)
    collector_pipe: Optional[CollectorPipeDefinition] = None
    gather_fixtures: List[GatherFixtureDefinition] = Field(default_factory=list)
    home_run: Optional[HomeRunDefinition] = None
    distribution: Optional[DistributionDefinition] = None
    layer: Optional[str] = None


class IfcDistributionSystem(BaseModel):
    class_: Literal["IfcDistributionSystem"] = Field(alias="class", default="IfcDistributionSystem")
    tag: Optional[str] = None
    name: str
    system_type: Optional[str] = None
    predefined_type: Optional[str] = None
    description: Optional[str] = None
    elements: List[str] = Field(default_factory=list)


EXPLICIT_TYPED_ELEMENT_CLASSES = {
    "IfcColumn", "IfcBeam", "IfcMember", "IfcWall", "IfcDoor", "IfcWindow", "IfcFooting", "IfcSlab", "IfcSpace",
    "IfcCovering", "IfcStair", "IfcStairFlight", "IfcRamp", "IfcRailing", "IfcRoof",
    "IfcCurtainWall", "IfcPlate", "IfcPipeSegment", "IfcCableCarrierSegment", "IfcDuctSegment",
    "IfcSanitaryTerminal", "IfcWasteTerminal", "IfcDistributionBoard", "IfcElectricDistributionBoard",
    "IfcLightFixture", "IfcSwitchingDevice", "IfcOutlet", "IfcAirTerminal", "IfcDamper",
    "IfcFlowController", "IfcUnitaryEquipment", "IfcEarthworksElement", "IfcEarthworksCut",
    "IfcEarthworksFill", "IfcGeotechnicalStratum", "IfcSoil", "IfcRetainingWall",
    "IfcAlignment", "IfcRoad", "IfcPavement", "IfcKerb", "IfcImpactProtectionDevice", "IfcBridge", "IfcRailway", "IfcRailwayPart",
    "IfcTrackElement", "IfcBridgePart", "IfcBearing", "IfcDiscreteAccessory", "IfcMarineFacility",
    "IfcMarinePart", "IfcMooringDevice", "IfcNavigationElement", "IfcDistributionFlowElement",
    "IfcDistributionChamberElement", "IfcDistributionChamber",
    "IfcFurniture", "IfcFurnishingElement", "IfcChimney", "IfcEnergyConversionDevice",
    "IfcFlowMovingDevice", "IfcCustomElement", "IfcBuildingElementProxy",
    "IfcFacilityPart", "IfcRoadPart"
}


def element_discriminator(v: Any) -> str:
    """Dynamically route custom/proxy class names to IfcBuildingElementProxy."""
    if isinstance(v, dict):
        cls_val = v.get("class") or v.get("class_")
        if cls_val in EXPLICIT_TYPED_ELEMENT_CLASSES:
            return str(cls_val)
        return "IfcBuildingElementProxy"
    elif isinstance(v, BaseModel):
        cls_val = getattr(v, "class_", None)
        if cls_val in EXPLICIT_TYPED_ELEMENT_CLASSES:
            return str(cls_val)
        return "IfcBuildingElementProxy"
    return "IfcBuildingElementProxy"


Element = Annotated[
    Union[
        Annotated[IfcColumn, Tag("IfcColumn")],
        Annotated[IfcBeam, Tag("IfcBeam")],
        Annotated[IfcMember, Tag("IfcMember")],
        Annotated[IfcWall, Tag("IfcWall")],
        Annotated[IfcDoor, Tag("IfcDoor")],
        Annotated[IfcWindow, Tag("IfcWindow")],
        Annotated[IfcFooting, Tag("IfcFooting")],
        Annotated[IfcSlab, Tag("IfcSlab")],
        Annotated[IfcSpace, Tag("IfcSpace")],
        Annotated[IfcCovering, Tag("IfcCovering")],
        Annotated[IfcStair, Tag("IfcStair")],
        Annotated[IfcStairFlight, Tag("IfcStairFlight")],
        Annotated[IfcRamp, Tag("IfcRamp")],
        Annotated[IfcRailing, Tag("IfcRailing")],
        Annotated[IfcRoof, Tag("IfcRoof")],
        Annotated[IfcCurtainWall, Tag("IfcCurtainWall")],
        Annotated[IfcPlate, Tag("IfcPlate")],
        Annotated[IfcPipeSegment, Tag("IfcPipeSegment")],
        Annotated[IfcCableCarrierSegment, Tag("IfcCableCarrierSegment")],
        Annotated[IfcDuctSegment, Tag("IfcDuctSegment")],
        Annotated[IfcSanitaryTerminal, Tag("IfcSanitaryTerminal")],
        Annotated[IfcWasteTerminal, Tag("IfcWasteTerminal")],
        Annotated[IfcDistributionBoard, Tag("IfcDistributionBoard")],
        Annotated[IfcElectricDistributionBoard, Tag("IfcElectricDistributionBoard")],
        Annotated[IfcLightFixture, Tag("IfcLightFixture")],
        Annotated[IfcSwitchingDevice, Tag("IfcSwitchingDevice")],
        Annotated[IfcOutlet, Tag("IfcOutlet")],
        Annotated[IfcAirTerminal, Tag("IfcAirTerminal")],
        Annotated[IfcDamper, Tag("IfcDamper")],
        Annotated[IfcFlowController, Tag("IfcFlowController")],
        Annotated[IfcUnitaryEquipment, Tag("IfcUnitaryEquipment")],
        Annotated[IfcEarthworksElement, Tag("IfcEarthworksElement")],
        Annotated[IfcEarthworksCut, Tag("IfcEarthworksCut")],
        Annotated[IfcEarthworksFill, Tag("IfcEarthworksFill")],
        Annotated[IfcGeotechnicalStratum, Tag("IfcGeotechnicalStratum")],
        Annotated[IfcSoil, Tag("IfcSoil")],
        Annotated[IfcRetainingWall, Tag("IfcRetainingWall")],
        Annotated[IfcAlignment, Tag("IfcAlignment")],
        Annotated[IfcRoad, Tag("IfcRoad")],
        Annotated[IfcPavement, Tag("IfcPavement")],
        Annotated[IfcKerb, Tag("IfcKerb")],
        Annotated[IfcImpactProtectionDevice, Tag("IfcImpactProtectionDevice")],
        Annotated[IfcBridge, Tag("IfcBridge")],
        Annotated[IfcRailway, Tag("IfcRailway")],
        Annotated[IfcRailwayPart, Tag("IfcRailwayPart")],
        Annotated[IfcTrackElement, Tag("IfcTrackElement")],
        Annotated[IfcBridgePart, Tag("IfcBridgePart")],
        Annotated[IfcBearing, Tag("IfcBearing")],
        Annotated[IfcDiscreteAccessory, Tag("IfcDiscreteAccessory")],
        Annotated[IfcMarineFacility, Tag("IfcMarineFacility")],
        Annotated[IfcMarinePart, Tag("IfcMarinePart")],
        Annotated[IfcMooringDevice, Tag("IfcMooringDevice")],
        Annotated[IfcNavigationElement, Tag("IfcNavigationElement")],
        Annotated[IfcDistributionFlowElement, Tag("IfcDistributionFlowElement")],
        Annotated[IfcDistributionChamberElement, Tag("IfcDistributionChamberElement")],
        Annotated[IfcFurniture, Tag("IfcFurniture")],
        Annotated[IfcFurnishingElement, Tag("IfcFurnishingElement")],
        Annotated[IfcChimney, Tag("IfcChimney")],
        Annotated[IfcEnergyConversionDevice, Tag("IfcEnergyConversionDevice")],
        Annotated[IfcFlowMovingDevice, Tag("IfcFlowMovingDevice")],
        Annotated[IfcCustomElement, Tag("IfcCustomElement")],
        Annotated[IfcFacilityPart, Tag("IfcFacilityPart")],
        Annotated[IfcRoadPart, Tag("IfcRoadPart")],
        Annotated[IfcBuildingElementProxy, Tag("IfcBuildingElementProxy")],
    ],
    Discriminator(element_discriminator),
]


class Material(BaseModel):
    id: str
    name: str
    category: str
    unit_cost_ref: Optional[str] = None
    spec: Optional[str] = None


class SiteTerrain(BaseModel):
    source: str
    format: Optional[str] = "json"
    contour_interval: float = 0.50
    clip_to_boundary: bool = True


class BuildingPadGrading(BaseModel):
    elevation: float = 0.0
    batter_slope: float = 1.5
    polygon: Optional[List[Tuple[float, float]]] = None


class SiteGrading(BaseModel):
    building_pad: Optional[BuildingPadGrading] = None


class SiteBoundary(BaseModel):
    boundary: Optional[List[Tuple[float, float]]] = None
    bounding_box: Optional[Tuple[float, float, float, float]] = None  # (min_x, min_y, max_x, max_y)
    front_road_width: Optional[float] = None  # Road width in meters
    front_axis: Optional[str] = None  # Front boundary grid axis name (e.g. "1")
    terrain: Optional[SiteTerrain] = None
    grading: Optional[SiteGrading] = None


class ComplianceRule(BaseModel):
    rule: str  # e.g., "TH_MIN_CEILING_HEIGHT_240", "TH_SETBACK_OPENING_2M", "TH_SETBACK_BLIND_050", "FAR_LIMIT"
    name: Optional[str] = None
    standard: Optional[str] = "TH-MINISTERIAL-REG-55"
    threshold: Optional[float] = None
    enabled: bool = True
    notes: Optional[str] = None


Elements = List[Element]


class ModuleDefinition(BaseModel):
    id: str
    name: Optional[str] = None
    local_grids: Optional[Grids] = None
    elements: Optional[Elements] = None


class ReplicationConfig(BaseModel):
    module: str
    count: int
    along: Optional[Literal["grid_x", "grid_y", "vector"]] = "grid_x"
    grid_x_mapping: Optional[List[Dict[str, str]]] = None
    grid_y_mapping: Optional[List[Dict[str, str]]] = None
    prefix_pattern: str = "U{index}_"
    party_wall_deduplication: bool = True


def _is_valid_grid_ref(val_str: str, grid_ids: set) -> bool:
    s = str(val_str).strip()
    if s in grid_ids:
        return True
    base_name = re.split(r"[\+\-\*\/]", s.lstrip("+-"))[0].strip()
    if base_name in grid_ids:
        return True
    if "." in base_name:
        try:
            float(base_name)
            return True
        except ValueError:
            pass
    return False


class InstanceConfig(BaseModel):
    module: Optional[str] = None
    replicate: Optional[ReplicationConfig] = None
    origin: Optional[Dict[str, str]] = None
    id_prefix: Optional[str] = None


class ColumnGrid(BaseModel):
    """
    Macro specification for 2D/3D column array generation across grid intersections.
    """
    type: Literal["ColumnGrid", "column_grid"] = Field(alias="type", default="ColumnGrid")
    grids_x: List[str]
    grids_y: List[str]
    material: str = "CONCRETE"
    profile: Optional[Profile] = None
    profiles: Optional[Union[Profile, Dict[str, Profile]]] = None
    storey: Optional[str] = None
    storeys: Optional[List[Union[str, Tuple[str, str]]]] = None
    base_storey: Optional[str] = None
    top_storey: Optional[str] = None
    except_points: Optional[List[Tuple[str, str]]] = None
    tag_prefix: Optional[str] = "C_"
    reinforcement: Optional[ColumnReinforcement] = None
    layer: Optional[str] = None

    @field_validator("grids_x", "grids_y", mode="before")
    @classmethod
    def convert_grids_list(cls, v):
        if isinstance(v, list):
            return [str(x) for x in v]
        return v

    @field_validator("except_points", mode="before")
    @classmethod
    def convert_except_points(cls, v):
        if isinstance(v, list):
            res = []
            for item in v:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    res.append((str(item[0]), str(item[1])))
                else:
                    res.append(item)
            return res
        return v


class BeamBay(BaseModel):
    """
    Macro specification for structural beam array generation along grid lines between bays.
    """
    type: Literal["BeamBay", "beam_bay"] = Field(alias="type", default="BeamBay")
    grids_x: List[str]
    grids_y: List[str]
    material: str = "CONCRETE"
    profile: Optional[Profile] = None
    profiles: Optional[Union[Profile, Dict[str, Profile]]] = None
    storey: Optional[str] = None
    storeys: Optional[List[str]] = None
    direction: Optional[Literal["X", "Y", "BOTH", "both"]] = "BOTH"
    except_points: Optional[List[Tuple[str, str]]] = None
    except_beams: Optional[List[Tuple[Tuple[str, str], Tuple[str, str]]]] = None
    tag_prefix: Optional[str] = "B_"
    reinforcement: Optional[BeamReinforcement] = None
    layer: Optional[str] = None

    @field_validator("grids_x", "grids_y", mode="before")
    @classmethod
    def convert_grids_list(cls, v):
        if isinstance(v, list):
            return [str(x) for x in v]
        return v

    @field_validator("except_points", mode="before")
    @classmethod
    def convert_except_points(cls, v):
        if isinstance(v, list):
            res = []
            for item in v:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    res.append((str(item[0]), str(item[1])))
                else:
                    res.append(item)
            return res
        return v


class GeometryRules(BaseModel):
    type: Literal["HYPERBOLIC_LOFT", "CYLINDRICAL_LOFT", "CONICAL_LOFT", "POLYGONAL_LOFT"]
    base_radii: Optional[Tuple[float, float]] = None
    waist_radii: Optional[Tuple[float, float]] = None
    roof_radii: Optional[Tuple[float, float]] = None
    cantilever_offset: Optional[Tuple[float, float]] = None
    storey_profiles: Optional[Dict[str, List[Tuple[float, float]]]] = None
    base_polygon: Optional[List[Tuple[float, float]]] = None
    waist_polygon: Optional[List[Tuple[float, float]]] = None
    roof_polygon: Optional[List[Tuple[float, float]]] = None


class ColumnGenerator(BaseModel):
    count: int = 28
    distribution: Literal["RADIAL_ELLIPTIC", "UNIFORM_PERIMETER"] = "RADIAL_ELLIPTIC"
    profile: Union[str, Profile, Dict[str, Any]] = "CIRCULAR_HOLLOW_D600"
    trajectory: Literal["LOFT_SURFACE_ISOPARAMETRIC", "DIRECTRIX_SPLINE"] = "LOFT_SURFACE_ISOPARAMETRIC"
    material: Optional[str] = None
    layer: Optional[str] = "S-COLS"


class FacadeEnvelopeSkin(BaseModel):
    target: str
    pattern: Literal["HEXAGONAL_CONFORMAL", "VORONOI_CENTROIDAL"] = "HEXAGONAL_CONFORMAL"
    target_panel_size: float = 0.55
    joint_gap: float = 0.02
    material: str = "ALUMINUM_ANODIZED_SILVER"
    ifc_representation: Literal["IfcTriangulatedFaceSet", "IfcMappedItem"] = "IfcTriangulatedFaceSet"


class FacadeConfig(BaseModel):
    envelope_skin: Optional[FacadeEnvelopeSkin] = None


class StructuresConfig(BaseModel):
    column_generator: Optional[ColumnGenerator] = None


class ProjectManifest(BaseModel):
    schema_version: str = Field(alias="schema", default="IFC4-Minimal")
    project: ProjectInfo
    spatial_structure: SpatialStructure
    grids: Grids
    materials: List[Material]
    elements: List[Element] = Field(default_factory=list)
    geometry_rules: Optional[GeometryRules] = None
    structures: Optional[StructuresConfig] = None
    facade: Optional[FacadeConfig] = None
    crs: Optional[CRSConfig] = None
    facility_parts: List[Union[IfcFacilityPart, IfcRoadPart]] = Field(default_factory=list)
    modules: Optional[List[ModuleDefinition]] = None
    instances: Optional[List[InstanceConfig]] = None
    macro_elements: Optional[List[Union[ColumnGrid, BeamBay, Dict[str, Any]]]] = None
    _macro_elements_expanded: bool = PrivateAttr(default=False)
    railways: List[Union[IfcRailway, IfcRailwayPart, IfcTrackElement]] = Field(default_factory=list)
    marine_facilities: Optional[List[IfcMarineFacility]] = None
    proxies: List[IfcBuildingElementProxy] = Field(default_factory=list)
    systems: List[Union[IfcDistributionSystem, IfcBuiltSystem]] = Field(default_factory=list)
    mep_systems: List[MepNetworkSystem] = Field(default_factory=list)
    mep_network_systems: Optional[List[MepNetworkSystem]] = None
    connections: List[Tuple[str, str]] = Field(default_factory=list)
    includes: List[str] = Field(default_factory=list)
    site: Optional[SiteBoundary] = None
    compliances: List[ComplianceRule] = Field(default_factory=list)
    variables: Optional[Dict[str, FurnitureVariable]] = None

    _modules_expanded: bool = PrivateAttr(default=False)

    def get_variable(self, name_or_tag: str) -> Optional[FurnitureVariable]:
        if self.variables and name_or_tag in self.variables:
            return self.variables[name_or_tag]
        if name_or_tag in STANDARD_FURNITURE_VARIABLES:
            return STANDARD_FURNITURE_VARIABLES[name_or_tag]
        return None

    @model_validator(mode="before")
    @classmethod
    def pre_expand_modules(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if data.get("mep_network_systems") and not data.get("mep_systems"):
                data["mep_systems"] = data["mep_network_systems"]
            if data.get("macro_elements") and not data.get("_macro_elements_expanded"):
                from debim.modular import expand_macro_elements
                data = expand_macro_elements(data)
            if data.get("modules") and data.get("instances") and not data.get("_modules_expanded"):
                data = expand_module_instances(data)
        return data

    @model_validator(mode="after")
    def validate_references(self) -> "ProjectManifest":
        if self.modules and self.instances:
            self._modules_expanded = True
        storey_map = {s.id: s for s in self.spatial_structure.storeys}
        storey_ids = set(storey_map.keys())
        grid_x_ids = set(self.grids.axes_x.keys())
        grid_y_ids = set(self.grids.axes_y.keys())
        if self.grids.sub_grids:
            grid_x_ids.update(self.grids.sub_grids.axes_x.keys())
            grid_y_ids.update(self.grids.sub_grids.axes_y.keys())
        material_ids = {m.id for m in self.materials}

        all_manifest_elements = list(self.elements) + list(self.proxies)
        wall_tags = {e.tag for e in all_manifest_elements if isinstance(e, IfcWall)}

        for elem in all_manifest_elements:
            # Verify material ID reference if applicable
            if hasattr(elem, "material") and elem.material:
                if elem.material not in material_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown material '{elem.material}'"
                    )

            # Verify host_wall and span_storeys if specified
            if hasattr(elem, "host_wall") and elem.host_wall:
                if elem.host_wall not in wall_tags:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown host_wall '{elem.host_wall}'"
                    )
            if hasattr(elem, "span_storeys") and elem.span_storeys:
                for s_id in elem.span_storeys:
                    if s_id not in storey_ids:
                        raise ValueError(
                            f"Element '{elem.tag}' span_storeys references unknown storey '{s_id}'"
                        )

            # Verify storey and grid references per element type
            if isinstance(elem, IfcColumn):
                if elem.placement.base_storey and elem.placement.base_storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown base_storey '{elem.placement.base_storey}'"
                    )
                if elem.placement.top_storey and elem.placement.top_storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown top_storey '{elem.placement.top_storey}'"
                    )
                if elem.placement.grid:
                    gx, gy = elem.placement.grid
                    if not _is_valid_grid_ref(gx, grid_x_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' references unknown X grid '{gx}'"
                        )
                    if not _is_valid_grid_ref(gy, grid_y_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' references unknown Y grid '{gy}'"
                        )
                if elem.placement.top_grid:
                    tgx, tgy = elem.placement.top_grid
                    if not _is_valid_grid_ref(tgx, grid_x_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' top_grid references unknown X grid '{tgx}'"
                        )
                    if not _is_valid_grid_ref(tgy, grid_y_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' top_grid references unknown Y grid '{tgy}'"
                        )

            elif isinstance(elem, IfcBeam):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.to_storey and elem.placement.to_storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown to_storey '{elem.placement.to_storey}'"
                    )
                if elem.placement.from_grid:
                    fgx, fgy = elem.placement.from_grid
                    if not _is_valid_grid_ref(fgx, grid_x_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' from_grid references unknown X grid '{fgx}'"
                        )
                    if not _is_valid_grid_ref(fgy, grid_y_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' from_grid references unknown Y grid '{fgy}'"
                        )
                if elem.placement.to_grid:
                    tgx, tgy = elem.placement.to_grid
                    if not _is_valid_grid_ref(tgx, grid_x_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' to_grid references unknown X grid '{tgx}'"
                        )
                    if not _is_valid_grid_ref(tgy, grid_y_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' to_grid references unknown Y grid '{tgy}'"
                        )

            elif isinstance(elem, IfcWall):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.height is None:
                    elem.height = storey_map[elem.placement.storey].height
                if elem.placement.from_grid:
                    fgx, fgy = elem.placement.from_grid
                    if not _is_valid_grid_ref(fgx, grid_x_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' from_grid references unknown X grid '{fgx}'"
                        )
                    if not _is_valid_grid_ref(fgy, grid_y_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' from_grid references unknown Y grid '{fgy}'"
                        )
                if elem.placement.to_grid:
                    tgx, tgy = elem.placement.to_grid
                    if not _is_valid_grid_ref(tgx, grid_x_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' to_grid references unknown X grid '{tgx}'"
                        )
                    if not _is_valid_grid_ref(tgy, grid_y_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' to_grid references unknown Y grid '{tgy}'"
                        )

            elif isinstance(elem, IfcFooting):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.grid:
                    gx, gy = elem.placement.grid
                    if not _is_valid_grid_ref(gx, grid_x_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' references unknown X grid '{gx}'"
                        )
                    if not _is_valid_grid_ref(gy, grid_y_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' references unknown Y grid '{gy}'"
                        )
                if elem.piles and elem.piles.material and elem.piles.material not in material_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' piles references unknown material '{elem.piles.material}'"
                    )

            elif isinstance(elem, IfcSlab):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                for pt in elem.placement.boundary:
                    gx, gy = pt
                    if not _is_valid_grid_ref(gx, grid_x_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' boundary references unknown X grid '{gx}'"
                        )
                    if not _is_valid_grid_ref(gy, grid_y_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' boundary references unknown Y grid '{gy}'"
                        )

            elif isinstance(elem, IfcCovering):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.boundary:
                    for pt in elem.placement.boundary:
                        gx, gy = pt
                        if not _is_valid_grid_ref(gx, grid_x_ids):
                            raise ValueError(
                                f"Element '{elem.tag}' boundary references unknown X grid '{gx}'"
                            )
                        if not _is_valid_grid_ref(gy, grid_y_ids):
                            raise ValueError(
                                f"Element '{elem.tag}' boundary references unknown Y grid '{gy}'"
                            )

            elif isinstance(elem, (IfcStair, IfcStairFlight)):
                if elem.placement.from_storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown from_storey '{elem.placement.from_storey}'"
                    )
                if elem.placement.to_storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown to_storey '{elem.placement.to_storey}'"
                    )
                if elem.placement.grid_anchor:
                    gx, gy = elem.placement.grid_anchor
                    if gx not in grid_x_ids:
                        raise ValueError(
                            f"Element '{elem.tag}' grid_anchor references unknown X grid '{gx}'"
                        )
                    if gy not in grid_y_ids:
                        raise ValueError(
                            f"Element '{elem.tag}' grid_anchor references unknown Y grid '{gy}'"
                        )

            elif isinstance(elem, IfcRamp):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.to_storey and elem.placement.to_storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown to_storey '{elem.placement.to_storey}'"
                    )
                fgx, fgy = elem.placement.from_grid
                tgx, tgy = elem.placement.to_grid
                if fgx not in grid_x_ids:
                    raise ValueError(f"Element '{elem.tag}' from_grid references unknown X grid '{fgx}'")
                if fgy not in grid_y_ids:
                    raise ValueError(f"Element '{elem.tag}' from_grid references unknown Y grid '{fgy}'")
                if tgx not in grid_x_ids:
                    raise ValueError(f"Element '{elem.tag}' to_grid references unknown X grid '{tgx}'")
                if tgy not in grid_y_ids:
                    raise ValueError(f"Element '{elem.tag}' to_grid references unknown Y grid '{tgy}'")

            elif isinstance(elem, IfcRailing):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.from_grid:
                    gx, gy = elem.placement.from_grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown Y grid '{gy}'")

            elif isinstance(elem, (IfcAlignment, IfcRoad, IfcPavement, IfcKerb, IfcImpactProtectionDevice, IfcDistributionChamberElement, IfcBridge, IfcBridgePart, IfcBearing, IfcDiscreteAccessory, IfcMarinePart, IfcMooringDevice, IfcNavigationElement, IfcDistributionFlowElement, IfcRailway, IfcRailwayPart, IfcTrackElement)):
                if getattr(elem.placement, "storey", None) and elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if getattr(elem.placement, "from_grid", None):
                    gx, gy = elem.placement.from_grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' from_grid references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' from_grid references unknown Y grid '{gy}'")
                if getattr(elem.placement, "to_grid", None):
                    gx, gy = elem.placement.to_grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' to_grid references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' to_grid references unknown Y grid '{gy}'")
                if getattr(elem.placement, "grid", None):
                    gx, gy = elem.placement.grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown Y grid '{gy}'")

            elif isinstance(elem, IfcRoof):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                for pt in elem.placement.boundary:
                    gx, gy = pt
                    if not _is_valid_grid_ref(gx, grid_x_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' boundary references unknown X grid '{gx}'"
                        )
                    if not _is_valid_grid_ref(gy, grid_y_ids):
                        raise ValueError(
                            f"Element '{elem.tag}' boundary references unknown Y grid '{gy}'"
                        )
            elif isinstance(elem, IfcSpace):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.boundary:
                    for pt in elem.placement.boundary:
                        gx_str, gy_str = pt
                        if not _is_valid_grid_ref(gx_str, grid_x_ids):
                            raise ValueError(
                                f"Element '{elem.tag}' boundary references unknown X grid '{gx_str}'"
                            )
                        if not _is_valid_grid_ref(gy_str, grid_y_ids):
                            raise ValueError(
                                f"Element '{elem.tag}' boundary references unknown Y grid '{gy_str}'"
                            )
                if elem.contains:
                    for vref in elem.contains:
                        if not self.get_variable(vref.ref):
                            raise ValueError(
                                f"Space '{elem.tag}' references unknown variable '{vref.ref}'"
                            )

            elif isinstance(elem, IfcCurtainWall):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.from_grid:
                    fgx, fgy = elem.placement.from_grid
                    if fgx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' from_grid references unknown X grid '{fgx}'")
                    if fgy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' from_grid references unknown Y grid '{fgy}'")
                if elem.placement.to_grid:
                    tgx, tgy = elem.placement.to_grid
                    if tgx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' to_grid references unknown X grid '{tgx}'")
                    if tgy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' to_grid references unknown Y grid '{tgy}'")
                if elem.frame_material and elem.frame_material not in material_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' frame_material references unknown material '{elem.frame_material}'"
                    )

            elif isinstance(elem, IfcPlate):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.grid:
                    gx, gy = elem.placement.grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown Y grid '{gy}'")
                if elem.placement.boundary:
                    for pt in elem.placement.boundary:
                        gx, gy = pt
                        if not _is_valid_grid_ref(gx, grid_x_ids):
                            raise ValueError(f"Element '{elem.tag}' boundary references unknown X grid '{gx}'")
                        if not _is_valid_grid_ref(gy, grid_y_ids):
                            raise ValueError(f"Element '{elem.tag}' boundary references unknown Y grid '{gy}'")

            elif isinstance(elem, (IfcPipeSegment, IfcCableCarrierSegment, IfcDuctSegment)):
                if elem.placement.storey and elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.from_grid:
                    gx, gy = elem.placement.from_grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown Y grid '{gy}'")
                if elem.placement.to_grid:
                    gx, gy = elem.placement.to_grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown Y grid '{gy}'")
                if elem.placement.path:
                    for pt in elem.placement.path:
                        if pt.grid:
                            gx, gy = pt.grid
                            if gx not in grid_x_ids:
                                raise ValueError(f"Element '{elem.tag}' path references unknown X grid '{gx}'")
                            if gy not in grid_y_ids:
                                raise ValueError(f"Element '{elem.tag}' path references unknown Y grid '{gy}'")

            elif isinstance(elem, (IfcSanitaryTerminal, IfcWasteTerminal, IfcDistributionBoard, IfcElectricDistributionBoard, IfcLightFixture, IfcSwitchingDevice, IfcOutlet, IfcAirTerminal, IfcDamper, IfcFlowController, IfcUnitaryEquipment)):
                if elem.placement.storey and elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.grid:
                    gx, gy = elem.placement.grid
                    if gx not in grid_x_ids:
                        raise ValueError(
                            f"Element '{elem.tag}' references unknown X grid '{gx}'"
                        )
                    if gy not in grid_y_ids:
                        raise ValueError(
                            f"Element '{elem.tag}' references unknown Y grid '{gy}'"
                        )

            elif isinstance(elem, (IfcEarthworksElement, IfcEarthworksCut, IfcEarthworksFill, IfcGeotechnicalStratum, IfcSoil)):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.grid:
                    gx, gy = elem.placement.grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown Y grid '{gy}'")
                if elem.placement.boundary:
                    for pt in elem.placement.boundary:
                        gx, gy = pt
                        if not _is_valid_grid_ref(gx, grid_x_ids):
                            raise ValueError(f"Element '{elem.tag}' boundary references unknown X grid '{gx}'")
                        if not _is_valid_grid_ref(gy, grid_y_ids):
                            raise ValueError(f"Element '{elem.tag}' boundary references unknown Y grid '{gy}'")

            elif isinstance(elem, IfcRetainingWall):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.from_grid:
                    gx, gy = elem.placement.from_grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' from_grid references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' from_grid references unknown Y grid '{gy}'")
                if elem.placement.to_grid:
                    gx, gy = elem.placement.to_grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' to_grid references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' to_grid references unknown Y grid '{gy}'")
                if elem.placement.grid:
                    gx, gy = elem.placement.grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown Y grid '{gy}'")

            elif isinstance(elem, IfcCustomElement):
                if elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )

            elif isinstance(elem, IfcBuildingElementProxy):
                if elem.placement.storey and elem.placement.storey not in storey_ids:
                    raise ValueError(
                        f"Element '{elem.tag}' references unknown storey '{elem.placement.storey}'"
                    )
                if elem.placement.grid:
                    gx, gy = elem.placement.grid
                    if gx not in grid_x_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown X grid '{gx}'")
                    if gy not in grid_y_ids:
                        raise ValueError(f"Element '{elem.tag}' references unknown Y grid '{gy}'")

        return self


def _process_includes(
    includes: List[str],
    base_dir: Path,
    visited: set,
    mat_ids: set,
    storey_ids: set,
    merged_axes_x: Dict[str, float],
    merged_axes_y: Dict[str, float],
) -> Tuple[List[dict], List[dict], List[dict], List[dict]]:
    included_materials = []
    included_elements = []
    included_storeys = []
    included_proxies = []

    for pattern in includes:
        if not pattern or not pattern.strip():
            continue
        is_glob = any(char in pattern for char in ["*", "?", "["])
        if is_glob:
            matching_paths = sorted(base_dir.glob(pattern))
            if not matching_paths:
                raise FileNotFoundError(f"No files matched include pattern: {pattern}")
        else:
            inc_path = base_dir / pattern
            if not inc_path.exists():
                raise FileNotFoundError(f"Included file not found: {pattern}")
            matching_paths = [inc_path]

        for inc_path in matching_paths:
            inc_canonical = inc_path.resolve()
            if inc_canonical in visited:
                raise ValueError(f"Circular include detected: {pattern}")

            sub_visited = set(visited)
            sub_visited.add(inc_canonical)

            with open(inc_canonical, "r", encoding="utf-8") as f:
                content = yaml.safe_load(f)

            if content is None:
                content = []

            if isinstance(content, list):
                included_elements.extend(content)
            elif isinstance(content, dict):
                sub_mats = list(content.get("materials", []) or [])
                sub_elems = list(content.get("elements", []) or [])
                sub_proxies = list(content.get("proxies", []) or [])

                sub_storeys = []
                if "spatial_structure" in content and isinstance(content["spatial_structure"], dict):
                    sub_storeys.extend(content["spatial_structure"].get("storeys", []) or [])
                if "storeys" in content and isinstance(content["storeys"], list):
                    sub_storeys.extend(content["storeys"] or [])

                if "grids" in content and isinstance(content["grids"], dict):
                    sub_grids = content["grids"]
                    sub_x = sub_grids.get("axes_x", {}) or {}
                    sub_y = sub_grids.get("axes_y", {}) or {}
                    if isinstance(sub_x, dict):
                        for k, v in sub_x.items():
                            merged_axes_x[str(k)] = float(v)
                    if isinstance(sub_y, dict):
                        for k, v in sub_y.items():
                            merged_axes_y[str(k)] = float(v)

                for m in sub_mats:
                    if isinstance(m, dict) and "id" in m:
                        if m["id"] not in mat_ids:
                            mat_ids.add(m["id"])
                            included_materials.append(m)
                    else:
                        included_materials.append(m)

                included_elements.extend(sub_elems)
                included_proxies.extend(sub_proxies)

                for s in sub_storeys:
                    if isinstance(s, dict) and "id" in s:
                        if s["id"] not in storey_ids:
                            storey_ids.add(s["id"])
                            included_storeys.append(s)
                    else:
                        included_storeys.append(s)

                sub_includes = content.get("includes", []) or []
                if sub_includes:
                    nested_mats, nested_elems, nested_storeys, nested_proxies = _process_includes(
                        sub_includes,
                        inc_canonical.parent,
                        sub_visited,
                        mat_ids,
                        storey_ids,
                        merged_axes_x,
                        merged_axes_y,
                    )
                    included_materials.extend(nested_mats)
                    included_elements.extend(nested_elems)
                    included_storeys.extend(nested_storeys)
                    included_proxies.extend(nested_proxies)
            else:
                raise ValueError(
                    f"Invalid YAML content in {inc_path}: expected list or dictionary"
                )

    return included_materials, included_elements, included_storeys, included_proxies


def derive_default_layer(elem) -> str:
    """Derive hierarchical layer path for an element if not explicitly specified."""
    if hasattr(elem, "layer") and elem.layer:
        return elem.layer
    cls = getattr(elem, "class_", "")
    if cls == "IfcColumn":
        return "structure/framing/columns"
    elif cls == "IfcFooting":
        return "structure/substructure/footings"
    elif cls == "IfcBeam":
        return "structure/framing/beams"
    elif cls == "IfcMember":
        return "structure/framing/members"
    elif cls == "IfcWall":
        return "architecture/walls"
    elif cls == "IfcDoor":
        return "architecture/openings/doors"
    elif cls == "IfcWindow":
        return "architecture/openings/windows"
    elif cls == "IfcSlab":
        return "structure/slabs"
    elif cls == "IfcStair":
        return "architecture/stairs"
    elif cls == "IfcStairFlight":
        return "architecture/stairs/flights"
    elif cls == "IfcRamp":
        return "architecture/ramps"
    elif cls == "IfcRailing":
        return "architecture/railings"
    elif cls == "IfcRoof":
        return "architecture/roofs"
    elif cls == "IfcCurtainWall":
        return "architecture/facades/curtain_walls"
    elif cls == "IfcPlate":
        p_type = getattr(elem, "predefined_type", "SHEET")
        if p_type in ("FLANGE_PLATE", "BASE_PLATE"):
            return "structure/plates"
        return "architecture/cladding"
    elif cls == "IfcCovering":
        cov_type = getattr(elem, "covering_type", "general").lower()
        if cov_type in ("skirting", "cladding", "ceiling", "flooring", "roofing", "insulation", "membrane"):
            return f"architecture/finishes/{cov_type}"
        return f"architecture/finishes/{cov_type}"
    elif cls == "IfcPipeSegment":
        sys_type = getattr(elem, "system_type", "general").lower()
        return f"mep/plumbing/{sys_type}"
    elif cls == "IfcCableCarrierSegment":
        sys_type = getattr(elem, "system_type", "general").lower()
        return f"mep/electrical/{sys_type}"
    elif cls == "IfcDuctSegment":
        sys_type = getattr(elem, "system_type", "general").lower()
        return f"mep/hvac/{sys_type}"
    elif cls == "IfcSanitaryTerminal":
        return "mep/plumbing/fixtures"
    elif cls == "IfcWasteTerminal":
        return "mep/plumbing/drainage"
    elif cls in ("IfcDistributionBoard", "IfcElectricDistributionBoard"):
        return "mep/electrical/panels"
    elif cls == "IfcLightFixture":
        return "mep/electrical/lighting"
    elif cls == "IfcSwitchingDevice":
        return "mep/electrical/power"
    elif cls == "IfcOutlet":
        return "mep/electrical/power"
    elif cls == "IfcAirTerminal":
        return "mep/hvac/terminals"
    elif cls == "IfcDamper":
        return "mep/hvac/dampers"
    elif cls == "IfcFlowController":
        return "mep/hvac/equipment"
    elif cls == "IfcUnitaryEquipment":
        return "mep/hvac/equipment"
    elif cls == "IfcEarthworksElement":
        return "civil/earthworks/elements"
    elif cls == "IfcEarthworksCut":
        return "civil/earthworks/cut"
    elif cls == "IfcEarthworksFill":
        return "civil/earthworks/fill"
    elif cls == "IfcGeotechnicalStratum":
        return "civil/geotechnical/strata"
    elif cls == "IfcSoil":
        return "civil/geotechnical/soil"
    elif cls == "IfcRetainingWall":
        return "civil/structures/retaining_walls"
    elif cls == "IfcAlignment":
        return "civil/infrastructure/alignment"
    elif cls == "IfcRoad":
        return "civil/infrastructure/roads"
    elif cls == "IfcPavement":
        return "civil/infrastructure/pavement"
    elif cls == "IfcKerb":
        return "civil/infrastructure/kerbs"
    elif cls == "IfcImpactProtectionDevice":
        return "civil/infrastructure/safety"
    elif cls in ("IfcDistributionChamberElement", "IfcDistributionChamber"):
        return "civil/infrastructure/drainage"
    elif cls == "IfcBridge":
        return "civil/infrastructure/bridges"
    elif cls == "IfcRailway":
        return "civil/railways/facility"
    elif cls == "IfcRailwayPart":
        ptype = getattr(elem, "predefined_type", "TRACK").lower()
        return f"civil/railways/{ptype}"
    elif cls == "IfcTrackElement":
        ttype = getattr(elem, "predefined_type", "RAIL").lower()
        return f"civil/railways/track/{ttype}"
    elif cls == "IfcBridgePart":
        return "civil/infrastructure/bridges/parts"
    elif cls == "IfcMarinePart":
        return "civil/infrastructure/marine"
    elif cls == "IfcMooringDevice":
        ptype = str(getattr(elem, "predefined_type", "")).upper()
        if ptype in ("BOLLARD", "CLEAT"):
            return "civil/infrastructure/marine/bollards"
        return "civil/infrastructure/marine/fenders"
    elif cls == "IfcNavigationElement":
        return "civil/infrastructure/marine/navigation"
    elif cls == "IfcDistributionFlowElement":
        ptype = str(getattr(elem, "predefined_type", "")).upper()
        if ptype in ("CULVERT", "DRAINAGE_CHANNEL"):
            return "civil/infrastructure/drainage"
        return "civil/infrastructure/mep/flow"
    elif cls == "IfcBearing":
        return "civil/infrastructure/bridges/bearings"
    elif cls == "IfcDiscreteAccessory":
        return "structure/accessories"
    elif cls == "IfcMarineFacility":
        return "civil/marine/facility"
    elif cls in ("IfcFurniture", "IfcFurnishingElement"):
        return "interior/furniture"
    elif cls == "IfcChimney":
        return "architecture/chimneys"
    elif cls == "IfcEnergyConversionDevice":
        return "mep/energy_conversion"
    elif cls == "IfcFlowMovingDevice":
        return "mep/flow_moving"
    elif cls == "IfcCustomElement":
        return "general/custom"
    elif cls == "IfcBuildingElementProxy" or isinstance(elem, IfcBuildingElementProxy):
        ifc_cls = getattr(elem, "ifc_class", None) or "IfcBuildingElementProxy"
        if ifc_cls and ifc_cls != "IfcBuildingElementProxy":
            return f"equipment/{ifc_cls.lower()}"
        return f"proxies/{getattr(elem, 'tag', 'element').lower()}"
    return "general/other"




def export_json_schema(output_path: Optional[Path | str] = None, indent: int = 2) -> dict:
    """Generate and export the standalone JSON Schema for debim ProjectManifest.

    Enriches the Pydantic v2 JSON Schema with $schema, $id, and metadata so it
    can be used directly by IDEs (e.g. VS Code YAML extension) and external tooling.
    """
    schema = ProjectManifest.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://debim.org/schema/v1/debim.schema.json"
    schema["title"] = "debim Language Specification Schema"
    schema["description"] = (
        "Official JSON Schema for debim (Declarative BIM / Building-as-Code) manifests. "
        "Enables IntelliSense autocompletion, hover documentation, and deterministic static validation."
    )

    anchor_map = {
        "IfcWall": {
            "anchor_point": "BOTTOM-START-CENTERLINE",
            "dimension_keys": ["thickness", "height"],
            "bounding_rules": "Extruded along wall baseline from start_point to end_point with thickness and height.",
        },
        "IfcColumn": {
            "anchor_point": "BOTTOM-CENTER",
            "dimension_keys": ["width", "depth"],
            "bounding_rules": "Base centroid flush at base_storey elevation with cross-section profile dimensions.",
        },
        "IfcBeam": {
            "anchor_point": "TOP-CENTERLINE",
            "dimension_keys": ["width", "depth"],
            "bounding_rules": "Top surface flush at storey reference elevation along span centerline.",
        },
        "IfcSlab": {
            "anchor_point": "TOP-FINISH",
            "dimension_keys": ["thickness"],
            "bounding_rules": "Top finish surface flush at storey reference elevation with downward thickness extrusion.",
        },
        "IfcSpace": {
            "anchor_point": "BOTTOM-PERIMETER",
            "dimension_keys": ["height"],
            "bounding_rules": "Base polygon perimeter aligned with storey floor with clear vertical room height.",
        },
        "IfcFurniture": {
            "anchor_point": "BOTTOM-CENTER",
            "dimension_keys": ["width", "depth", "height"],
            "bounding_rules": "Base center rested flush at storey elevation with width, depth, height bounding box.",
        },
        "IfcFurnishingElement": {
            "anchor_point": "BOTTOM-CENTER",
            "dimension_keys": ["width", "depth", "height"],
            "bounding_rules": "Base center rested flush at storey elevation with width, depth, height bounding box.",
        },
    }

    defs = schema.get("$defs", {})
    for cls_name, info in anchor_map.items():
        if cls_name in defs:
            defs[cls_name]["x-debim-anchor-point"] = info["anchor_point"]
            defs[cls_name]["x-debim-dimension-keys"] = info["dimension_keys"]
            defs[cls_name]["x-debim-bounding-rules"] = info["bounding_rules"]
            defs[cls_name]["x-debim-coordinate-system"] = "Z-up Cartesian, Euler rotation [rx, ry, rz] in radians or yaw float"

            existing_desc = defs[cls_name].get("description", "")
            extra_doc = f"\n\n[debim Schema Rule] Anchor Point: {info['anchor_point']} | Dimension Keys: {', '.join(info['dimension_keys'])}"
            if info["anchor_point"] not in existing_desc:
                defs[cls_name]["description"] = (existing_desc + extra_doc).strip()

    # Annotate rotation properties in placement defs
    for def_key, def_val in defs.items():
        if "Placement" in def_key and isinstance(def_val, dict) and "properties" in def_val:
            props = def_val["properties"]
            if "rotation" in props:
                props["rotation"]["x-debim-rotation-units"] = "radians (Z-up Euler angles [rx, ry, rz] or single yaw float)"

    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(schema, f, indent=indent, ensure_ascii=False)
            f.write("\n")

    return schema

