"""
3D Spatial Coordinate Resolver for debim.
Converts relative grid and storey references into absolute 3D world coordinates
and geometric dimensions.
"""

import re
import math
from typing import Any, Dict, List, Literal, Optional, Tuple, Union
from pydantic import BaseModel, ConfigDict, Field

from debim.geometry.arc import (
    arc_point_and_tangent_at_distance,
    compute_arc_geometry,
)
from debim.geometry2d import (
    point_in_polygon,
    polygon_inset,
    polygon_perimeter,
    shoelace_area,
    signed_shoelace_area,
)
from debim.schema import (
    Dimensions,
    IfcAirTerminal,
    IfcAlignment,
    IfcBeam,
    IfcMember,
    IfcBearing,
    IfcDiscreteAccessory,
    IfcBridge,
    IfcBridgePart,
    IfcBuildingElementProxy,
    IfcMarinePart,
    IfcMooringDevice,
    IfcNavigationElement,
    IfcBuiltSystem,
    IfcCableCarrierSegment,
    IfcChimney,
    IfcColumn,
    IfcCovering,
    IfcCurtainWall,
    IfcCustomElement,
    IfcDamper,
    IfcDistributionBoard,
    IfcDistributionChamberElement,
    IfcDistributionFlowElement,
    IfcDistributionPort,
    IfcDoor,
    IfcDuctSegment,
    IfcEarthworksElement,
    IfcEarthworksCut,
    IfcEarthworksFill,
    IfcElectricDistributionBoard,
    IfcEnergyConversionDevice,
    IfcFlowMovingDevice,
    IfcFurnishingElement,
    IfcFurniture,
    IfcGeotechnicalStratum,
    IfcSoil,
    IfcFlowController,
    IfcFooting,
    IfcImpactProtectionDevice,
    IfcKerb,
    IfcLightFixture,
    IfcMarineFacility,
    IfcOutlet,
    IfcPavement,
    IfcPipeSegment,
    IfcPlate,
    IfcRailing,
    IfcRailway,
    IfcRailwayPart,
    IfcRamp,
    IfcRetainingWall,
    IfcRoad,
    IfcFacilityPart,
    IfcRoadPart,
    IfcRoof,
    IfcSanitaryTerminal,
    IfcSlab,
    IfcSpace,
    IfcStair,
    IfcStairFlight,
    IfcSwitchingDevice,
    IfcTrackElement,
    IfcUnitaryEquipment,
    IfcWall,
    IfcWasteTerminal,
    IfcWindow,
    MepNetworkSystem,
    Profile,
    ProjectManifest,
    RevolvedAreaSolid,
    Storey,
    SweptDiskSolid,
    derive_default_layer,
    resolve_roof_overhang,
)

TerminalElement = Union[
    IfcSanitaryTerminal,
    IfcWasteTerminal,
    IfcDistributionBoard,
    IfcElectricDistributionBoard,
    IfcLightFixture,
    IfcSwitchingDevice,
    IfcOutlet,
    IfcUnitaryEquipment,
    IfcAirTerminal,
    IfcDamper,
    IfcFlowController,
]


def _calc_polygon_3d(pts: List[Tuple[float, float, float]]) -> Tuple[float, Tuple[float, float, float]]:
    """Calculates 3D surface area and normal vector for a planar polygon in 3D."""
    n = len(pts)
    if n < 3:
        return 0.0, (0.0, 0.0, 1.0)
    nx = 0.0
    ny = 0.0
    nz = 0.0
    for i in range(n):
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        nx += (p1[1] * p2[2] - p1[2] * p2[1])
        ny += (p1[2] * p2[0] - p1[0] * p2[2])
        nz += (p1[0] * p2[1] - p1[1] * p2[0])
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    area = 0.5 * length
    if length > 1e-9:
        normal = (nx / length, ny / length, nz / length)
    else:
        normal = (0.0, 0.0, 1.0)
    return area, normal


def _generate_orthogonal_waypoints(
    p1: Tuple[float, float, float],
    p2: Tuple[float, float, float],
    strategy: str = "ORTHOGONAL",
) -> List[Tuple[float, float, float]]:
    """
    Generates orthogonal (Manhattan / Right-angle) 3D waypoints between p1 and p2.
    Prevents diagonal cuts across rooms and calculates realistic pipe/conduit lengths.
    """
    x1, y1, z1 = p1
    x2, y2, z2 = p2

    dx = abs(x2 - x1)
    dy = abs(y2 - y1)
    dz = abs(z2 - z1)

    # If already aligned along axes or virtually identical
    if (dx < 1e-4 and dy < 1e-4) or (dx < 1e-4 and dz < 1e-4) or (dy < 1e-4 and dz < 1e-4):
        return [p1, p2]

    waypoints: List[Tuple[float, float, float]] = [p1]

    if strategy in ("ORTHOGONAL", "X_THEN_Y"):
        # Route along X first, then Y, then vertical Z
        if dx > 1e-4:
            waypoints.append((x2, y1, z1))
        if dy > 1e-4:
            waypoints.append((x2, y2, z1))
        if dz > 1e-4:
            waypoints.append((x2, y2, z2))
    elif strategy == "Y_THEN_X":
        # Route along Y first, then X, then vertical Z
        if dy > 1e-4:
            waypoints.append((x1, y2, z1))
        if dx > 1e-4:
            waypoints.append((x2, y2, z1))
        if dz > 1e-4:
            waypoints.append((x2, y2, z2))
    else:
        return [p1, p2]

    # Deduplicate consecutive identical waypoints
    cleaned: List[Tuple[float, float, float]] = [waypoints[0]]
    for pt in waypoints[1:]:
        if math.dist(cleaned[-1], pt) > 1e-4:
            cleaned.append(pt)
    return cleaned


def _project_point_onto_line_segment(
    p: Tuple[float, float, float],
    a: Tuple[float, float, float],
    b: Tuple[float, float, float],
) -> Tuple[float, float, float]:
    """
    Computes perpendicular projection point of p onto 3D line segment ab.
    Clamps parameter t to [0, 1] to guarantee the junction point remains on segment ab.
    """
    px, py, pz = p
    ax, ay, az = a
    bx, by, bz = b

    vx, vy, vz = bx - ax, by - ay, bz - az
    len_sq = vx * vx + vy * vy + vz * vz

    if len_sq < 1e-12:
        return (round(ax, 6), round(ay, 6), round(az, 6))

    t = ((px - ax) * vx + (py - ay) * vy + (pz - az) * vz) / len_sq
    t_clamped = max(0.0, min(1.0, t))

    jx = ax + t_clamped * vx
    jy = ay + t_clamped * vy
    jz = az + t_clamped * vz

    return (round(jx, 6), round(jy, 6), round(jz, 6))


def _find_manifest_element(resolver: Optional["SpatialResolver"], tag: str) -> Any:
    if not resolver or not tag:
        return None
    for elem in getattr(resolver.manifest, "elements", []) or []:
        if getattr(elem, "tag", None) == tag:
            return elem
    for proxy in getattr(resolver.manifest, "proxies", []) or []:
        if getattr(proxy, "tag", None) == tag:
            return proxy
    return None


def _resolve_mep_point(
    pt_spec: Any,
    resolver: Optional["SpatialResolver"] = None,
) -> Tuple[float, float, float]:
    """
    Converts a point specifier (tuple, list, PipePoint, dict, or string tag) into 3D world coordinates.
    """
    if pt_spec is None:
        return (0.0, 0.0, 0.0)

    if isinstance(pt_spec, (tuple, list)) and len(pt_spec) >= 3:
        try:
            return (float(pt_spec[0]), float(pt_spec[1]), float(pt_spec[2]))
        except (ValueError, TypeError):
            pass

    if isinstance(pt_spec, str):
        if resolver:
            elem = _find_manifest_element(resolver, pt_spec)
            if elem:
                pl = getattr(elem, "placement", None)
                if pl:
                    if hasattr(resolver, "resolve_terminal") and (hasattr(pl, "offset_z") or hasattr(pl, "distance")):
                        try:
                            r_t = resolver.resolve_terminal(elem)
                            return r_t.position
                        except Exception:
                            pass
                    if hasattr(resolver, "resolve_proxy") and isinstance(elem, IfcBuildingElementProxy):
                        try:
                            r_p = resolver.resolve_proxy(elem)
                            return r_p.position
                        except Exception:
                            pass
                    if getattr(pl, "grid", None):
                        gx, gy = resolver.get_grid_xy(pl.grid)
                        off_x = getattr(pl, "offset_x", 0.0) or 0.0
                        off_y = getattr(pl, "offset_y", 0.0) or 0.0
                        off_z = getattr(pl, "offset_z", 0.0) or 0.0
                        st = getattr(pl, "storey", None)
                        st_elev = resolver.get_storey(st).elevation if (st and st in resolver.storeys) else 0.0
                        return (gx + off_x, gy + off_y, st_elev + off_z)
                    elif getattr(pl, "position", None):
                        px, py, pz = pl.position
                        st = getattr(pl, "storey", None)
                        st_elev = resolver.get_storey(st).elevation if (st and st in resolver.storeys) else 0.0
                        return (px, py, st_elev + pz)
            try:
                gx = resolver.parse_coordinate_expression(pt_spec, is_x=True)
                return (gx, 0.0, 0.0)
            except Exception:
                pass
        return (0.0, 0.0, 0.0)

    grid = None
    offset_x = 0.0
    offset_y = 0.0
    offset_z = 0.0
    x_val = None
    y_val = None
    z_val = None
    st_id = None

    if isinstance(pt_spec, dict):
        grid = pt_spec.get("grid")
        offset = pt_spec.get("offset")
        if offset and isinstance(offset, (list, tuple)) and len(offset) >= 3:
            offset_x, offset_y, offset_z = float(offset[0]), float(offset[1]), float(offset[2])
        else:
            offset_x = float(pt_spec.get("offset_x", 0.0) or 0.0)
            offset_y = float(pt_spec.get("offset_y", 0.0) or 0.0)
            offset_z = float(pt_spec.get("offset_z", 0.0) or 0.0)
        x_val = pt_spec.get("x")
        y_val = pt_spec.get("y")
        z_val = pt_spec.get("z")
        st_id = pt_spec.get("storey")
    elif hasattr(pt_spec, "grid"):
        grid = getattr(pt_spec, "grid", None)
        offset_x = float(getattr(pt_spec, "offset_x", 0.0) or 0.0)
        offset_y = float(getattr(pt_spec, "offset_y", 0.0) or 0.0)
        offset_z = float(getattr(pt_spec, "offset_z", 0.0) or 0.0)
        x_val = getattr(pt_spec, "x", None)
        y_val = getattr(pt_spec, "y", None)
        z_val = getattr(pt_spec, "z", None)
        st_id = getattr(pt_spec, "storey", None)

    if grid and len(grid) >= 2:
        if resolver:
            gx, gy = resolver.get_grid_xy((str(grid[0]), str(grid[1])))
        else:
            try:
                gx, gy = float(grid[0]), float(grid[1])
            except (ValueError, TypeError):
                gx, gy = 0.0, 0.0
        st_elev = resolver.get_storey(st_id).elevation if (resolver and st_id and st_id in resolver.storeys) else 0.0
        return (round(gx + offset_x, 6), round(gy + offset_y, 6), round(st_elev + offset_z, 6))

    if x_val is not None and y_val is not None:
        st_elev = resolver.get_storey(st_id).elevation if (resolver and st_id and st_id in resolver.storeys) else 0.0
        zv = float(z_val) if z_val is not None else offset_z
        return (round(float(x_val), 6), round(float(y_val), 6), round(st_elev + zv, 6))

    return (0.0, 0.0, 0.0)


def _resolve_fixture_port(
    fixture_tag: Optional[str],
    target_port: Optional[str] = None,
    resolver: Optional["SpatialResolver"] = None,
) -> Tuple[float, float, float]:
    """
    Finds 3D world position of a target fixture (and specific port if provided).
    """
    if not fixture_tag:
        return (0.0, 0.0, 0.0)

    if resolver:
        if target_port:
            for p in getattr(resolver, "resolved_ports", []) or []:
                if p.host_tag == fixture_tag and (p.port_id == target_port or p.global_port_id == f"{fixture_tag}:{target_port}"):
                    return p.world_position

        elem = _find_manifest_element(resolver, fixture_tag)
        if elem:
            if target_port and hasattr(elem, "ports") and elem.ports:
                pl = getattr(elem, "placement", None)
                host_pos = _resolve_mep_point(elem.tag, resolver)
                rot_deg = 0.0
                if pl and getattr(pl, "rotation", None) is not None:
                    rot = pl.rotation
                    rot_deg = float(rot) if isinstance(rot, (int, float)) else float(rot[2]) if len(rot) >= 3 else 0.0
                ports = resolver._resolve_element_ports(elem, host_pos, rot_deg)
                for port in ports:
                    if port.port_id == target_port or port.global_port_id == f"{fixture_tag}:{target_port}":
                        return port.world_position

            return _resolve_mep_point(elem.tag, resolver)

    return (0.0, 0.0, 0.0)




class ResolvedPort(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    port_id: str
    global_port_id: str  # host_tag:port_id
    host_tag: str
    element: IfcDistributionPort
    world_position: Tuple[float, float, float]
    flow_direction: Literal["SOURCE", "SINK", "SOURCEANDSINK"] = "SOURCEANDSINK"
    connection_type: Optional[str] = None
    nominal_diameter: Optional[float] = None


class ResolvedTopologyGraph(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    ports: Dict[str, ResolvedPort] = Field(default_factory=dict)
    adjacency: Dict[str, List[str]] = Field(default_factory=dict)
    connected_edges: List[Tuple[str, str]] = Field(default_factory=list)
    dead_ends: List[str] = Field(default_factory=list)
    is_valid_continuity: bool = True
    validation_warnings: List[str] = Field(default_factory=list)


class ResolvedColumn(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcColumn
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    height: float  # True 3D Euclidean spatial length L = sqrt(dx^2 + dy^2 + dz^2)
    direction_vector_3d: Tuple[float, float, float] = (0.0, 0.0, 1.0)
    pitch_angle: float = 0.0
    yaw_angle: float = 0.0
    layer: str = "structure/framing/columns"


class ResolvedBeam(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcBeam
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    span_length: float  # True 3D Euclidean spatial length L
    direction_vector: Tuple[float, float] = (1.0, 0.0)
    direction_vector_3d: Tuple[float, float, float] = (1.0, 0.0, 0.0)
    rotation_angle: float = 0.0
    pitch_angle: float = 0.0
    yaw_angle: float = 0.0
    waypoints: List[Tuple[float, float, float]] = []
    layer: str = "structure/framing/beams"

    @property
    def width(self) -> float:
        prof = self.element.profile
        w = getattr(prof, "width", getattr(prof, "overall_width", getattr(prof, "flange_width", None)))
        if w is None:
            w = getattr(prof, "diameter", getattr(prof, "radius", 0.2))
        return float(w)

    @property
    def depth(self) -> float:
        prof = self.element.profile
        d = getattr(prof, "depth", getattr(prof, "overall_depth", None))
        if d is None:
            d = getattr(prof, "diameter", getattr(prof, "radius", 0.4))
        return float(d)


class ResolvedMember(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcMember
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    span_length: float  # True 3D Euclidean spatial length L
    direction_vector: Tuple[float, float] = (1.0, 0.0)
    direction_vector_3d: Tuple[float, float, float] = (1.0, 0.0, 0.0)
    rotation_angle: float = 0.0
    pitch_angle: float = 0.0
    yaw_angle: float = 0.0
    waypoints: List[Tuple[float, float, float]] = []
    layer: str = "structure/framing/members"

    @property
    def width(self) -> float:
        prof = self.element.profile
        w = getattr(prof, "width", getattr(prof, "overall_width", getattr(prof, "flange_width", None)))
        if w is None:
            w = getattr(prof, "diameter", getattr(prof, "radius", 0.2))
        return float(w)

    @property
    def depth(self) -> float:
        prof = self.element.profile
        d = getattr(prof, "depth", getattr(prof, "overall_depth", None))
        if d is None:
            d = getattr(prof, "diameter", getattr(prof, "radius", 0.4))
        return float(d)


class ResolvedDoor(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcDoor
    position: Tuple[float, float, float]
    width: float
    height: float
    offset_distance: float
    sill_height: float
    frame_thickness: float = 0.15
    frame_width: float = 0.05
    casing_width: float = 0.076
    casing_thickness: float = 0.025
    panel_recess: float = 0.015
    panel_thickness: float = 0.035
    operation_type: Optional[str] = None
    flipped: bool = False
    layer: str = "architecture/openings/doors"

    @property
    def frame_box(self) -> Dict[str, float]:
        return {
            "width": self.width,
            "depth": self.frame_thickness,
            "height": self.height,
        }

    @property
    def panel_box(self) -> Dict[str, float]:
        return {
            "width": max(0.01, self.width - 2 * self.frame_width),
            "depth": self.panel_thickness,
            "height": max(0.01, self.height - self.frame_width),
            "offset_y": self.panel_recess,
        }

    @property
    def casing_box(self) -> Dict[str, float]:
        return {
            "width": self.width + 2 * self.casing_width,
            "depth": self.frame_thickness + 2 * self.casing_thickness,
            "height": self.height + self.casing_width,
            "casing_width": self.casing_width,
            "casing_thickness": self.casing_thickness,
        }

    @property
    def sub_meshes(self) -> Dict[str, Dict[str, float]]:
        return {
            "frame": self.frame_box,
            "panel": self.panel_box,
            "casing": self.casing_box,
        }


class ResolvedWindow(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcWindow
    position: Tuple[float, float, float]
    width: float
    height: float
    offset_distance: float
    sill_height: float
    frame_thickness: float = 0.05
    frame_width: float = 0.05
    panel_recess: float = 0.015
    panel_thickness: float = 0.015
    operation_type: Optional[str] = None
    flipped: bool = False
    layer: str = "architecture/openings/windows"

    @property
    def frame_box(self) -> Dict[str, float]:
        return {
            "width": self.width,
            "depth": self.frame_thickness,
            "height": self.height,
        }

    @property
    def panel_box(self) -> Dict[str, float]:
        return {
            "width": max(0.01, self.width - 2 * self.frame_width),
            "depth": self.panel_thickness,
            "height": max(0.01, self.height - 2 * self.frame_width),
            "offset_y": self.panel_recess,
        }

    @property
    def sub_meshes(self) -> Dict[str, Dict[str, float]]:
        return {
            "frame": self.frame_box,
            "panel": self.panel_box,
        }


ResolvedWallChild = Union[ResolvedDoor, ResolvedWindow]


class ResolvedWall(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcWall
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    length: float
    thickness: float
    height: float
    children: List[ResolvedWallChild] = []
    layer: str = "architecture/walls"
    # Optional curved wall arc geometry
    is_curved: bool = False
    arc_center: Optional[Tuple[float, float]] = None
    arc_radius: Optional[float] = None
    arc_start_angle: Optional[float] = None
    arc_sweep_rad: Optional[float] = None
    arc_segments: int = 24
    # Optional sloped/gable wall top profile [(s, height), ...] along [0..length]
    top_profile: Optional[List[Tuple[float, float]]] = None


class ResolvedSweptDisk(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    directrix: List[Tuple[float, float, float]]
    radius: float
    inner_radius: Optional[float] = None
    length: float
    centroid: Tuple[float, float, float]
    bounding_box: Dict[str, float]


class ResolvedRevolvedArea(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    profile: Profile
    axis_point: Tuple[float, float, float]
    axis_direction: Tuple[float, float, float]
    revolution_angle: float
    centroid: Tuple[float, float, float]
    bounding_box: Dict[str, float]
    distance_to_axis: float
    profile_area: float
    profile_perimeter: float


class ResolvedFurniture(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: Union[IfcFurniture, IfcFurnishingElement]
    ifc_class: str = "IfcFurniture"
    predefined_type: Optional[str] = None
    position: Tuple[float, float, float]
    rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    dimensions: Tuple[float, float, float]
    bounding_box: Dict[str, float]
    layer: str = "interior/furniture"


class ResolvedChimney(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcChimney
    ifc_class: str = "IfcChimney"
    position: Tuple[float, float, float]
    rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    dimensions: Tuple[float, float, float]
    bounding_box: Dict[str, float]
    layer: str = "architecture/chimneys"


class ResolvedEnergyConversionDevice(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcEnergyConversionDevice
    ifc_class: str = "IfcEnergyConversionDevice"
    position: Tuple[float, float, float]
    rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    dimensions: Tuple[float, float, float]
    bounding_box: Dict[str, float]
    layer: str = "mep/energy_conversion"


class ResolvedFlowMovingDevice(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcFlowMovingDevice
    ifc_class: str = "IfcFlowMovingDevice"
    position: Tuple[float, float, float]
    rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    dimensions: Tuple[float, float, float]
    bounding_box: Dict[str, float]
    layer: str = "mep/flow_moving"


class ResolvedCustomElement(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcCustomElement
    position: Tuple[float, float, float]
    rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    dimensions: Optional[Dimensions] = None
    resolved_solid: Optional[Union[ResolvedSweptDisk, ResolvedRevolvedArea]] = None
    layer: str = "general/custom"


class ResolvedTerminal(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: TerminalElement
    position: Tuple[float, float, float]
    rotation_angle: float
    hosting_wall: Optional[ResolvedWall] = None
    layer: str = "mep/terminals"


class ResolvedPile(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    position: Tuple[float, float, float]  # Top of pile (under footing cap)
    length: float
    dimension: float
    shape: str = "HEXAGONAL"
    material: Optional[str] = None
    layer: str = "structure/substructure/piles"


class ResolvedFooting(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcFooting
    position: Tuple[float, float, float]
    width: float
    depth: float
    thickness: float
    piles: List[ResolvedPile] = []
    layer: str = "structure/substructure/footings"


class ResolvedSlab(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcSlab
    polygon: List[Tuple[float, float, float]]  # Vertices in 3D (x, y, z)
    thickness: float
    area: float  # Top surface area (m2)
    center: Tuple[float, float, float]  # Centroid (cx, cy, cz)
    layer: str = "structure/slabs"
    voids: List[List[Tuple[float, float, float]]] = Field(default_factory=list)


class ResolvedSpace(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: Any  # IfcSpace
    name: Optional[str] = None
    long_name: Optional[str] = None
    room_number: Optional[str] = None
    polygon: List[Tuple[float, float, float]]  # Vertices in 3D (x, y, z) at floor elevation
    height: float  # Clear height (m)
    net_floor_area: float  # Usable area (m2)
    perimeter: float  # Perimeter length (m)
    air_volume: float  # HVAC air volume (m3)
    floor_material: Optional[str] = None
    floor_thickness: float = 0.0
    drop_elevation: float = 0.0
    floor_finish_area: float = 0.0
    floor_finish_volume: float = 0.0
    contains: List[Any] = Field(default_factory=list)
    contained_items: List[Dict[str, Any]] = Field(default_factory=list)
    contained_items_footprint: float = 0.0
    required_net_area: float = 0.0
    design_spec: Optional[Any] = None
    center: Tuple[float, float, float]  # Centroid in 3D (cx, cy, cz)
    layer: str = "architecture/spaces"


class ResolvedCovering(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcCovering
    covering_type: str
    polygon: List[Tuple[float, float, float]]  # Vertices in 3D (x, y, z)
    thickness: float
    area: float  # Surface area (m2)
    perimeter: float = 0.0  # Perimeter length (m)
    center: Tuple[float, float, float]  # Centroid (cx, cy, cz)
    layer: str = "architecture/finishes"


class ResolvedStairStep(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    step_index: int
    flight_tag: str
    position: Tuple[float, float, float]  # Center of step box (cx, cy, cz)
    width: float   # Width across flight
    tread: float   # Length along run (ลูกนอน)
    riser: float   # Height (ลูกตั้ง)
    rotation: float = 0.0  # Rotation around Z (radians)
    polygon: Optional[List[Tuple[float, float, float]]] = None


class ResolvedStairStringer(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    start_point: Tuple[float, float, float]  # Center of start cross-section
    end_point: Tuple[float, float, float]    # Center of end cross-section
    width: float
    depth: float
    length: float
    material: Optional[str] = None
    start_profile_corners: List[Tuple[float, float, float]] = []  # 4 vertices of rectangular cross-section at start
    end_profile_corners: List[Tuple[float, float, float]] = []    # 4 vertices of rectangular cross-section at end
    curve_points: List[Tuple[float, float, float]] = []           # Discretized 3D points along helical curve


class ResolvedStairRailing(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    posts: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []  # List of vertical posts (base, top)
    rails: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []  # List of sloping/horizontal rails (start, end)
    segments: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
    total_length: float = 0.0
    height: float = 0.90
    railing_type: str = "STEEL_HANDRAIL"
    layout: str = "SINGLE"
    post_asset: Optional[str] = None
    post_scale: Optional[Tuple[float, float, float]] = None
    infill_type: Optional[str] = None



class ResolvedStairFlight(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    start_point: Tuple[float, float, float]  # (x, y, z) at bottom of flight
    end_point: Tuple[float, float, float]    # (x, y, z) at top of flight
    width: float
    waist_thickness: float
    run_length: float      # Horizontal run (m)
    rise_height: float     # Vertical rise (m)
    slope_length: float    # True sloped length (m)
    n_risers: int
    tread: float
    riser: float
    steps: List[ResolvedStairStep] = []
    element: Optional[IfcStairFlight] = None
    layer: str = "architecture/stairs/flights"
    direction_vector_3d: Tuple[float, float, float] = (1.0, 0.0, 0.0)


class ResolvedRamp(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcRamp
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    width: float
    slab_thickness: float
    run_length: float       # Horizontal length (m)
    rise_height: float      # Vertical rise (m)
    slope_length: float     # True 3D sloped length (m)
    slope_percentage: float # Slope in % (e.g. 8.33)
    direction_vector_3d: Tuple[float, float, float] = (1.0, 0.0, 0.0)
    pitch_angle: float = 0.0
    yaw_angle: float = 0.0
    waypoints: List[Tuple[float, float, float]] = []
    landing_length: Optional[float] = None
    concrete_volume: float = 0.0
    formwork_area: float = 0.0
    layer: str = "architecture/ramps"


class ResolvedRailing(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcRailing
    predefined_type: str = "HANDRAIL"
    height: float = 1.00
    post_spacing: float = 1.50
    waypoints: List[Tuple[float, float, float]] = []
    posts: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
    rails: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
    total_length: float = 0.0
    post_count: int = 0
    post_asset: Optional[str] = None
    post_scale: Optional[Tuple[float, float, float]] = None
    infill_type: Optional[str] = None
    layer: str = "architecture/railings"


class ResolvedLandingEdgeBeam(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    width: float
    depth: float
    length: float
    concrete_volume: float
    formwork_area: float
    start_profile_corners: List[Tuple[float, float, float]] = []
    end_profile_corners: List[Tuple[float, float, float]] = []


class ResolvedStair(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcStair
    flights: List[ResolvedStairFlight] = []
    steps: List[ResolvedStairStep] = []
    stringers: List[ResolvedStairStringer] = []
    landing_polygon: Optional[List[Tuple[float, float, float]]] = None
    landing_thickness: float = 0.12
    landing_area: float = 0.0
    landing_edge_beams: List[ResolvedLandingEdgeBeam] = []
    railing: Optional[ResolvedStairRailing] = None
    nosing_length: float = 0.0
    total_tread_finish_area: float = 0.0
    total_riser_finish_area: float = 0.0
    total_concrete_volume: float = 0.0
    total_formwork_area: float = 0.0
    total_steel_weight: float = 0.0
    inner_helical_length: float = 0.0
    outer_helical_length: float = 0.0
    treads_steel_weight: float = 0.0
    stringers_steel_weight: float = 0.0
    base_plates_steel_weight: float = 0.0
    layer: str = "architecture/stairs"




class ResolvedRoofPlane(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    polygon: List[Tuple[float, float, float]]  # Vertices in 3D (x, y, z)
    area: float  # Sloped surface area (m2)
    slope_degrees: float
    normal: Tuple[float, float, float]


class ResolvedRoofRidge(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    length: float
    ridge_type: Literal["RIDGE", "HIP", "VALLEY", "EAVE", "VERGE"]


class ResolvedRoofFramingMember(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    member_type: Literal[
        "RIDGE_BEAM",
        "HIP_RAFTER",
        "VALLEY_RAFTER",
        "COMMON_RAFTER",
        "JACK_RAFTER",
        "PURLIN",
        "KING_POST",
        "WALL_PLATE",
        "TIE_BEAM",
    ]
    name_th: str
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    length: float
    color: str
    material: Optional[str] = None
    profile: Optional[str] = None
    up_vector: Optional[Tuple[float, float, float]] = None


class ResolvedRoof(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcRoof
    roof_type: str
    pitch: float
    eaves_elevation: float
    ridge_elevation: float
    footprint_polygon: List[Tuple[float, float, float]]  # Eaves boundary at eaves elevation
    planes: List[ResolvedRoofPlane] = []
    ridges: List[ResolvedRoofRidge] = []
    framing_members: List[ResolvedRoofFramingMember] = []
    children: List[ResolvedWallChild] = []

    total_footprint_area: float  # Projected horizontal area including overhang (m2)
    total_sloped_area: float     # Actual sloped roof covering area (m2)
    total_ridge_length: float    # Main ridge cap length (m)
    total_hip_length: float      # Hip ridge cap length (m)
    total_valley_length: float = 0.0  # Valley gutter cap length (m)
    total_eaves_length: float    # Fascia / gutter perimeter length (m)
    total_steel_weight: float    # Structural steel framing weight (kg)
    layer: str = "architecture/roofs"


class ResolvedCurtainWall(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcCurtainWall
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    length: float
    height: float
    gross_facade_area: float  # m2
    net_glass_area: float     # m2
    mullion_length: float     # linear meters of mullions / transoms
    glass_panels_count: int
    mullion_grid_lines: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = Field(default_factory=list)
    layer: str = "architecture/facades/curtain_walls"


class ResolvedPlate(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcPlate
    position: Tuple[float, float, float]
    width: float
    depth: float
    thickness: float
    area: float      # m2
    volume: float    # m3
    weight: float    # kg
    polygon: List[Tuple[float, float, float]] = Field(default_factory=list)
    rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    layer: str = "architecture/cladding"


# MEP Colors & Defaults
MEP_PIPE_COLORS: Dict[str, str] = {
    "COLD_WATER": "#0284C7",  # Sky Blue (น้ำดี ท่อ PVC ฟ้า / PPR)
    "HOT_WATER": "#EA580C",   # Orange-Red (น้ำร้อน)
    "SOIL": "#78350F",        # Amber Brown (ส้วม/โสโครก ท่อ PVC 4")
    "WASTE": "#475569",       # Slate Grey (น้ำทิ้ง ท่อ PVC 2")
    "VENT": "#65A30D",        # Lime Green (ท่อระบายอากาศ)
    "DRAINAGE": "#7C3AED",    # Purple (ท่อระบายน้ำรอบอาคาร)
    "REFRIGERANT": "#06B6D4", # Cyan / Deep Turquoise (ท่อน้ำยาแอร์)
    "CONDENSATE": "#38BDF8",  # Light Sky Blue (ท่อน้ำทิ้งแอร์)
}

MEP_CONDUIT_COLORS: Dict[str, str] = {
    "POWER": "#F97316",         # Orange (ท่อร้อยสายไฟกำลัง/เต้ารับ)
    "LIGHTING": "#EAB308",      # Amber/Yellow (ระบบแสงสว่าง)
    "MAIN_FEEDER": "#DC2626",   # Red (สายเมนเข้าตู้ MDB)
    "COMMUNICATION": "#06B6D4", # Cyan (LAN / โทรศัพท์)
    "SOLAR": "#84CC16",         # Lime (โซล่าร์เซลล์)
}

MEP_DUCT_COLORS: Dict[str, str] = {
    "SUPPLY_AIR": "#0284C7",    # Blue (ท่อลมจ่าย)
    "RETURN_AIR": "#F59E0B",    # Amber (ท่อลมกลับ)
    "EXHAUST_AIR": "#64748B",   # Slate Grey (ท่อระบายอากาศ/ดูดควัน)
    "FRESH_AIR": "#10B981",     # Emerald Green (ท่อเติมอากาศบริสุทธิ์)
}

DEFAULT_TERMINAL_DIMENSIONS: Dict[str, Tuple[float, float, float]] = {
    "WATER_CLOSET": (0.40, 0.70, 0.75),
    "WATERCLOSET": (0.40, 0.70, 0.75),
    "LAVATORY": (0.50, 0.45, 0.80),
    "WASHHANDBASIN": (0.50, 0.45, 0.80),
    "URINAL": (0.35, 0.35, 0.75),
    "SHOWER": (0.20, 0.20, 0.90),
    "BATH": (0.75, 1.70, 0.55),
    "BIDET": (0.40, 0.60, 0.40),
    "KITCHEN_SINK": (0.60, 1.00, 0.85),
    "SINK": (0.60, 1.00, 0.85),
    "FLOOR_DRAIN": (0.15, 0.15, 0.05),
    "FLOORDRAIN": (0.15, 0.15, 0.05),
    "FLOORTRAP": (0.20, 0.20, 0.15),
    "GULLYSUMP": (0.30, 0.30, 0.30),
    "GREASE_TRAP": (0.40, 0.50, 0.40),
    "GREASEINTERCEPTOR": (0.40, 0.50, 0.40),
    "ROOFDRAIN": (0.20, 0.20, 0.10),
    "SEPTIC_TANK": (1.20, 1.20, 1.50),
    "WATER_TANK": (1.00, 1.00, 1.60),
    "WATER_PUMP": (0.35, 0.35, 0.35),
    "CONSUMER_UNIT": (0.35, 0.12, 0.45),
    "MDB": (0.60, 0.25, 0.80),
    "PANELBOARD": (0.45, 0.15, 0.60),
    "DOWNLIGHT": (0.15, 0.15, 0.05),
    "LED_TUBE": (0.10, 1.20, 0.08),
    "PENDANT": (0.30, 0.30, 0.40),
    "WALL_LAMP": (0.15, 0.15, 0.20),
    "FLOODLIGHT": (0.25, 0.20, 0.25),
    "ONE_WAY": (0.07, 0.04, 0.12),
    "TWO_WAY": (0.07, 0.04, 0.12),
    "DIMMER": (0.07, 0.04, 0.12),
    "DUPLEX_GROUNDED": (0.07, 0.04, 0.12),
    "WATERPROOF": (0.08, 0.06, 0.13),
    "HIGH_POWER": (0.10, 0.06, 0.12),
    # HVAC Terminals & Equipment
    "EXHAUST_FAN_CEILING": (0.30, 0.30, 0.20),
    "EXHAUST_FAN_WALL": (0.30, 0.20, 0.30),
    "KITCHEN_HOOD": (0.90, 0.55, 0.50),
    "DIFFUSER": (0.60, 0.60, 0.10),
    "GRILLE": (0.60, 0.60, 0.05),
    "REGISTER": (0.40, 0.20, 0.05),
    "LOUVRE": (0.80, 0.60, 0.10),
    "SUPPLY_DIFFUSER": (0.60, 0.60, 0.10),
    "RETURN_GRILLE": (0.60, 0.60, 0.05),
    "AC_INDOOR_WALL": (0.85, 0.22, 0.30),
    "AC_INDOOR_CASSETTE": (0.84, 0.84, 0.28),
    "AC_INDOOR_CONCEALED": (0.90, 0.60, 0.30),
    "AC_OUTDOOR_CONDENSER": (0.85, 0.35, 0.65),
    # Dampers & Flow Controllers
    "FIRE_DAMPER": (0.40, 0.40, 0.30),
    "FIREDAMPER": (0.40, 0.40, 0.30),
    "SMOKE_DAMPER": (0.40, 0.40, 0.35),
    "SMOKEDAMPER": (0.40, 0.40, 0.35),
    "VOLUME_CONTROL_DAMPER": (0.30, 0.30, 0.25),
    "CONTROLDAMPER": (0.30, 0.30, 0.25),
    "GRAVITY_DAMPER": (0.30, 0.30, 0.20),
    "AIR_CONTROLLER": (0.80, 0.50, 0.40),
    "PRESSURE_CONTROLLER": (0.60, 0.40, 0.35),
}

DEFAULT_TERMINAL_COLORS: Dict[str, str] = {
    "WATER_CLOSET": "#F8FAFC",
    "WATERCLOSET": "#F8FAFC",
    "LAVATORY": "#F1F5F9",
    "WASHHANDBASIN": "#F1F5F9",
    "URINAL": "#F8FAFC",
    "SHOWER": "#CBD5E1",
    "BATH": "#FFFFFF",
    "BIDET": "#F8FAFC",
    "KITCHEN_SINK": "#94A3B8",
    "SINK": "#94A3B8",
    "FLOOR_DRAIN": "#64748B",
    "FLOORDRAIN": "#64748B",
    "FLOORTRAP": "#475569",
    "GULLYSUMP": "#334155",
    "GREASE_TRAP": "#0D9488",  # Teal
    "GREASEINTERCEPTOR": "#0D9488",
    "ROOFDRAIN": "#64748B",
    "SEPTIC_TANK": "#1E293B",  # Dark Slate
    "WATER_TANK": "#0284C7",   # Blue
    "WATER_PUMP": "#2563EB",   # Royal Blue
    "CONSUMER_UNIT": "#334155",
    "MDB": "#1E293B",
    "PANELBOARD": "#334155",
    "DOWNLIGHT": "#FEF08A",
    "LED_TUBE": "#FEF9C3",
    "PENDANT": "#FDE047",
    "WALL_LAMP": "#FEF08A",
    "FLOODLIGHT": "#FACC15",
    "ONE_WAY": "#E2E8F0",
    "TWO_WAY": "#E2E8F0",
    "DIMMER": "#E2E8F0",
    "DUPLEX_GROUNDED": "#E2E8F0",
    "WATERPROOF": "#CBD5E1",
    "HIGH_POWER": "#94A3B8",
    # HVAC Terminals & Equipment
    "EXHAUST_FAN_CEILING": "#D946EF",
    "EXHAUST_FAN_WALL": "#E11D48",
    "KITCHEN_HOOD": "#94A3B8",
    "DIFFUSER": "#0284C7",
    "GRILLE": "#E11D48",
    "REGISTER": "#38BDF8",
    "LOUVRE": "#64748B",
    "SUPPLY_DIFFUSER": "#0284C7",
    "RETURN_GRILLE": "#E11D48",
    "AC_INDOOR_WALL": "#FFFFFF",
    "AC_INDOOR_CASSETTE": "#F8FAFC",
    "AC_INDOOR_CONCEALED": "#64748B",
    "AC_OUTDOOR_CONDENSER": "#CBD5E1",
    # Dampers & Flow Controllers
    "FIRE_DAMPER": "#EF4444",
    "FIREDAMPER": "#EF4444",
    "SMOKE_DAMPER": "#F97316",
    "SMOKEDAMPER": "#F97316",
    "VOLUME_CONTROL_DAMPER": "#64748B",
    "CONTROLDAMPER": "#64748B",
    "GRAVITY_DAMPER": "#94A3B8",
    "AIR_CONTROLLER": "#475569",
    "PRESSURE_CONTROLLER": "#334155",
}


class ResolvedPipeSegment(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcPipeSegment
    system_type: str
    nominal_diameter: float
    length: float
    slope: float
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    waypoints: List[Tuple[float, float, float]]
    color: str
    fittings_count: int = 0
    layer: str = "mep/plumbing/pipes"


class ResolvedCableCarrierSegment(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcCableCarrierSegment
    system_type: str
    nominal_diameter: float
    length: float
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    waypoints: List[Tuple[float, float, float]]
    color: str
    fittings_count: int = 0
    layer: str = "mep/electrical/conduits"


MEP_PIPE_SYSTEM_MAPPING: Dict[str, str] = {
    "DOMESTIC_COLD_WATER": "COLD_WATER",
    "DOMESTIC_HOT_WATER": "HOT_WATER",
    "COLD_WATER": "COLD_WATER",
    "HOT_WATER": "HOT_WATER",
    "SANITARY_DRAINAGE": "DRAINAGE",
    "SOIL": "SOIL",
    "WASTE": "WASTE",
    "VENT": "VENT",
    "DRAINAGE": "DRAINAGE",
    "REFRIGERANT": "REFRIGERANT",
    "CONDENSATE": "CONDENSATE",
    "GAS": "GAS",
    "FIRE_PROTECTION": "FIRE_PROTECTION",
}

MEP_CONDUIT_SYSTEM_MAPPING: Dict[str, str] = {
    "ELECTRICAL_CONDUIT": "POWER",
    "POWER": "POWER",
    "LIGHTING": "LIGHTING",
    "MAIN_FEEDER": "MAIN_FEEDER",
    "COMMUNICATION": "COMMUNICATION",
    "SOLAR": "SOLAR",
}


def resolve_mep_network(
    system: MepNetworkSystem,
    resolver: Optional["SpatialResolver"] = None,
) -> List[Union[ResolvedPipeSegment, ResolvedCableCarrierSegment]]:
    """
    Resolves topological MEP network graph (tree/DAG) into discrete pipe and conduit segments.
    For supply branching and drainage converging, projects target fixtures perpendicularly onto
    the main/collector pipe segment and generates connected orthogonal waypoints with 100%
    exact coordinate snapping.
    """
    resolved_segments: List[Union[ResolvedPipeSegment, ResolvedCableCarrierSegment]] = []
    raw_sys_type = system.system_type or "DOMESTIC_COLD_WATER"
    pipe_sys_type = MEP_PIPE_SYSTEM_MAPPING.get(raw_sys_type, "COLD_WATER")
    conduit_sys_type = MEP_CONDUIT_SYSTEM_MAPPING.get(raw_sys_type, "POWER")

    # 1. Supply Branching (1-to-N) & General Main Pipe Systems
    if system.main_pipe:
        main_def = system.main_pipe
        p_from = _resolve_mep_point(main_def.from_, resolver)
        p_to = _resolve_mep_point(main_def.to, resolver)
        m_tag = main_def.tag or f"{system.id}_MAIN"
        m_dia = main_def.diameter or 0.025
        color = MEP_PIPE_COLORS.get(pipe_sys_type, "#0284C7")

        dummy_main = IfcPipeSegment(
            tag=m_tag,
            system_type=pipe_sys_type,
            material=system.material or "PPR",
            nominal_diameter=m_dia,
            placement={"from_offset": p_from, "to_offset": p_to},
        )

        r_main = ResolvedPipeSegment(
            tag=m_tag,
            element=dummy_main,
            system_type=pipe_sys_type,
            nominal_diameter=m_dia,
            length=math.dist(p_from, p_to),
            slope=0.0,
            start_point=p_from,
            end_point=p_to,
            waypoints=[p_from, p_to],
            color=color,
            fittings_count=0,
            layer=system.layer or "mep/plumbing/pipes",
        )
        resolved_segments.append(r_main)

        for idx, branch in enumerate(system.branches):
            f_tag = branch.target_fixture or branch.fixture
            p_fixture = _resolve_fixture_port(f_tag, branch.target_port, resolver)
            p_junction = _project_point_onto_line_segment(p_fixture, p_from, p_to)

            b_wpts = _generate_orthogonal_waypoints(p_junction, p_fixture, strategy="ORTHOGONAL")
            b_tag = branch.tag or f"{m_tag}_BRANCH_{idx + 1}"
            b_dia = branch.diameter or branch.branch_diameter or m_dia or 0.015
            b_len = sum(math.dist(b_wpts[i], b_wpts[i + 1]) for i in range(len(b_wpts) - 1))

            dummy_branch = IfcPipeSegment(
                tag=b_tag,
                system_type=pipe_sys_type,
                material=system.material or "PPR",
                nominal_diameter=b_dia,
                placement={"path": [{"x": pt[0], "y": pt[1], "z": pt[2]} for pt in b_wpts]},
            )

            r_branch = ResolvedPipeSegment(
                tag=b_tag,
                element=dummy_branch,
                system_type=pipe_sys_type,
                nominal_diameter=b_dia,
                length=b_len,
                slope=branch.slope or 0.0,
                start_point=b_wpts[0],
                end_point=b_wpts[-1],
                waypoints=b_wpts,
                color=color,
                fittings_count=max(1, len(b_wpts) - 1),
                layer=system.layer or "mep/plumbing/pipes",
            )
            resolved_segments.append(r_branch)

    # 2. Drainage & Soil Converging Systems (N-to-1)
    if system.collector_pipe:
        c_def = system.collector_pipe
        p_from = _resolve_mep_point(c_def.from_, resolver)
        p_to = _resolve_mep_point(c_def.to, resolver)

        if p_from == (0.0, 0.0, 0.0) and p_to == (0.0, 0.0, 0.0) and system.gather_fixtures:
            gf_pts = [_resolve_fixture_port(gf.fixture or gf.target_fixture, gf.target_port, resolver) for gf in system.gather_fixtures]
            if gf_pts:
                p_from = gf_pts[0]
                p_to = (gf_pts[-1][0] + 2.0, gf_pts[-1][1], gf_pts[-1][2] - 0.02)

        c_tag = c_def.tag or f"{system.id}_COLLECTOR"
        c_dia = c_def.diameter or 0.100
        slope = c_def.slope or 0.01
        color = MEP_PIPE_COLORS.get("DRAINAGE", "#78350F")

        dummy_coll = IfcPipeSegment(
            tag=c_tag,
            system_type="DRAINAGE",
            material=system.material or "PVC_CLASS_8.5",
            nominal_diameter=c_dia,
            placement={"from_offset": p_from, "to_offset": p_to, "slope": slope},
        )

        r_coll = ResolvedPipeSegment(
            tag=c_tag,
            element=dummy_coll,
            system_type="DRAINAGE",
            nominal_diameter=c_dia,
            length=math.dist(p_from, p_to),
            slope=slope,
            start_point=p_from,
            end_point=p_to,
            waypoints=[p_from, p_to],
            color=color,
            fittings_count=0,
            layer=system.layer or "mep/plumbing/drainage",
        )
        resolved_segments.append(r_coll)

        for idx, gf in enumerate(system.gather_fixtures):
            f_tag = gf.fixture or gf.target_fixture
            p_fixture = _resolve_fixture_port(f_tag, gf.target_port, resolver)
            p_junction = _project_point_onto_line_segment(p_fixture, p_from, p_to)

            b_wpts = _generate_orthogonal_waypoints(p_junction, p_fixture, strategy="ORTHOGONAL")
            gf_tag = gf.tag or f"{c_tag}_BRANCH_{idx + 1}"
            gf_dia = gf.branch_diameter or gf.diameter or 0.050
            gf_slope = gf.slope or slope
            b_len = sum(math.dist(b_wpts[i], b_wpts[i + 1]) for i in range(len(b_wpts) - 1))

            dummy_gf = IfcPipeSegment(
                tag=gf_tag,
                system_type="DRAINAGE",
                material=system.material or "PVC_CLASS_8.5",
                nominal_diameter=gf_dia,
                placement={"path": [{"x": pt[0], "y": pt[1], "z": pt[2]} for pt in b_wpts]},
            )

            r_gf = ResolvedPipeSegment(
                tag=gf_tag,
                element=dummy_gf,
                system_type="DRAINAGE",
                nominal_diameter=gf_dia,
                length=b_len,
                slope=gf_slope,
                start_point=b_wpts[0],
                end_point=b_wpts[-1],
                waypoints=b_wpts,
                color=color,
                fittings_count=max(1, len(b_wpts) - 1),
                layer=system.layer or "mep/plumbing/drainage",
            )
            resolved_segments.append(r_gf)

    # 3. Electrical Conduit Distribution (Home Run & Distribution Drops)
    if system.home_run:
        hr = system.home_run
        p_panel = _resolve_mep_point(hr.from_panel, resolver)
        p_jb = _resolve_mep_point(hr.to_junction_box, resolver)
        wpts = _generate_orthogonal_waypoints(p_panel, p_jb, strategy="ORTHOGONAL")

        hr_tag = hr.tag or f"{system.id}_HOMERUN"
        hr_dia = hr.diameter or 0.020
        c_color = MEP_CONDUIT_COLORS.get(conduit_sys_type, "#F97316")

        dummy_hr = IfcCableCarrierSegment(
            tag=hr_tag,
            system_type=conduit_sys_type,
            nominal_diameter=hr_dia,
            placement={"path": [{"x": pt[0], "y": pt[1], "z": pt[2]} for pt in wpts]},
        )

        r_hr = ResolvedCableCarrierSegment(
            tag=hr_tag,
            element=dummy_hr,
            system_type=conduit_sys_type,
            nominal_diameter=hr_dia,
            length=sum(math.dist(wpts[i], wpts[i + 1]) for i in range(len(wpts) - 1)),
            start_point=wpts[0],
            end_point=wpts[-1],
            waypoints=wpts,
            color=c_color,
            fittings_count=max(1, len(wpts) - 1),
            layer=system.layer or "mep/electrical/conduits",
        )
        resolved_segments.append(r_hr)

    if system.distribution:
        dist = system.distribution
        p_jb = _resolve_mep_point(dist.junction_box, resolver)
        c_color = MEP_CONDUIT_COLORS.get(conduit_sys_type, "#F97316")

        for idx, drop in enumerate(dist.drops):
            target_elem = drop.to_element or drop.target_fixture
            p_target = _resolve_fixture_port(target_elem, None, resolver)
            wpts = _generate_orthogonal_waypoints(p_jb, p_target, strategy="ORTHOGONAL")

            d_tag = drop.tag or f"{system.id}_DROP_{idx + 1}"
            d_dia = drop.diameter or 0.020

            dummy_drop = IfcCableCarrierSegment(
                tag=d_tag,
                system_type=conduit_sys_type,
                nominal_diameter=d_dia,
                placement={"path": [{"x": pt[0], "y": pt[1], "z": pt[2]} for pt in wpts]},
            )

            r_drop = ResolvedCableCarrierSegment(
                tag=d_tag,
                element=dummy_drop,
                system_type=conduit_sys_type,
                nominal_diameter=d_dia,
                length=sum(math.dist(wpts[i], wpts[i + 1]) for i in range(len(wpts) - 1)),
                start_point=wpts[0],
                end_point=wpts[-1],
                waypoints=wpts,
                color=c_color,
                fittings_count=max(1, len(wpts) - 1),
                layer=system.layer or "mep/electrical/conduits",
            )
            resolved_segments.append(r_drop)

    return resolved_segments


class ResolvedSanitaryTerminal(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcSanitaryTerminal
    terminal_type: str
    predefined_type: str = "USERDEFINED"
    position: Tuple[float, float, float]
    rotation: float = 0.0
    rotation_angle: float = 0.0
    dimensions: Tuple[float, float, float]  # width, depth, height
    color: str
    layer: str = "mep/plumbing/fixtures"


class ResolvedWasteTerminal(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcWasteTerminal
    terminal_type: str
    predefined_type: str = "USERDEFINED"
    position: Tuple[float, float, float]
    rotation: float = 0.0
    rotation_angle: float = 0.0
    dimensions: Tuple[float, float, float]  # width, depth, height
    color: str
    layer: str = "mep/plumbing/drainage"


class ResolvedDistributionBoard(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: Union[IfcDistributionBoard, IfcElectricDistributionBoard]
    board_type: str
    position: Tuple[float, float, float]
    rotation: float = 0.0
    rotation_angle: float = 0.0
    dimensions: Tuple[float, float, float]
    color: str
    circuits_count: int
    voltage: Optional[float] = None
    phases: Optional[Union[int, str]] = None
    main_breaker_rating_amperes: Optional[float] = None
    poles_count: Optional[int] = None
    predefined_type: str = "CONSUMERUNIT"
    layer: str = "mep/electrical/panels"


class ResolvedLightFixture(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcLightFixture
    fixture_type: str
    position: Tuple[float, float, float]
    rotation: float = 0.0
    rotation_angle: float = 0.0
    dimensions: Tuple[float, float, float]
    color: str
    wattage: float
    power_watts: float = 12.0
    luminous_flux_lumens: Optional[float] = None
    color_temperature_kelvin: Optional[float] = None
    predefined_type: str = "POINTSOURCE"
    layer: str = "mep/electrical/lighting"


class ResolvedSwitchingDevice(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcSwitchingDevice
    switch_type: str
    position: Tuple[float, float, float]
    rotation: float = 0.0
    rotation_angle: float = 0.0
    dimensions: Tuple[float, float, float]
    color: str
    gangs: int
    layer: str = "mep/electrical/power"


class ResolvedOutlet(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcOutlet
    outlet_type: str
    position: Tuple[float, float, float]
    rotation: float = 0.0
    rotation_angle: float = 0.0
    dimensions: Tuple[float, float, float]
    color: str
    predefined_type: str = "POWEROUTLET"
    gangs: int = 1
    layer: str = "mep/electrical/power"


class ResolvedDuctSegment(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcDuctSegment
    system_type: str
    width: float
    height: float
    length: float
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    waypoints: List[Tuple[float, float, float]]
    color: str
    fittings_count: int = 0
    layer: str = "mep/hvac/ducts"


class ResolvedAirTerminal(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcAirTerminal
    terminal_type: str
    predefined_type: str = "DIFFUSER"
    position: Tuple[float, float, float]
    rotation: float = 0.0
    rotation_angle: float = 0.0
    dimensions: Tuple[float, float, float]
    color: str
    flow_rate_cfm: Optional[float] = None
    air_flow_rate_m3h: Optional[float] = None
    face_area_m2: Optional[float] = None
    neck_width: Optional[float] = None
    neck_depth: Optional[float] = None
    neck_diameter: Optional[float] = None
    throw_distance_m: Optional[float] = None
    layer: str = "mep/hvac/terminals"


class ResolvedDamper(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcDamper
    damper_type: str
    predefined_type: str = "FIREDAMPER"
    position: Tuple[float, float, float]
    rotation: float = 0.0
    rotation_angle: float = 0.0
    dimensions: Tuple[float, float, float]
    color: str
    duct_width: Optional[float] = None
    duct_depth: Optional[float] = None
    duct_diameter: Optional[float] = None
    actuator_type: str = "MANUAL"
    layer: str = "mep/hvac/dampers"


class ResolvedFlowController(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcFlowController
    controller_type: str
    predefined_type: str = "AIR_CONTROLLER"
    position: Tuple[float, float, float]
    rotation: float = 0.0
    rotation_angle: float = 0.0
    dimensions: Tuple[float, float, float]
    color: str
    air_flow_rate_m3h: Optional[float] = None
    duct_width: Optional[float] = None
    duct_depth: Optional[float] = None
    duct_diameter: Optional[float] = None
    bounding_box: Dict[str, float] = Field(default_factory=dict)
    local_offset: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    layer: str = "mep/hvac/equipment"


class ResolvedUnitaryEquipment(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcUnitaryEquipment
    equipment_type: str
    position: Tuple[float, float, float]
    rotation: float = 0.0
    rotation_angle: float = 0.0
    dimensions: Tuple[float, float, float]
    color: str
    cooling_capacity_btu: Optional[float] = None
    layer: str = "mep/hvac/equipment"


class ResolvedProxy(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcBuildingElementProxy
    ifc_class: str
    predefined_type: Optional[str] = None
    position: Tuple[float, float, float]
    rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    dimensions: Tuple[float, float, float]
    bounding_box: Dict[str, float]
    properties: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    color: str = "#8B5CF6"
    layer: str = "equipment/proxy"


class ResolvedEarthworksElement(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcEarthworksElement
    predefined_type: str = "RETAINING_STRUCTURE"
    position: Tuple[float, float, float]
    width: float
    length: float
    depth: float  # Height/depth (m)
    height: float = 0.0
    base_thickness: float = 0.0
    step_batter: float = 0.0
    mesh_wire_dia_mm: Optional[float] = None
    volume: float  # m3
    surface_area: float  # m2
    soil_nail_count: int = 0
    total_drilling_depth: float = 0.0  # m
    grout_volume: float = 0.0  # m3
    facing_shotcrete_area: float = 0.0  # m2
    soil_nails: List[Dict[str, Any]] = Field(default_factory=list)
    polygon: List[Tuple[float, float, float]] = Field(default_factory=list)
    tiers: List[Dict[str, Any]] = Field(default_factory=list)
    gabion_stone_fill_volume: float = 0.0  # m3
    wire_mesh_cage_area: float = 0.0       # m2
    geotextile_area: float = 0.0           # m2
    layer: str = "civil/earthworks/elements"


class ResolvedEarthworksCut(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcEarthworksCut
    predefined_type: str = "CUT"
    position: Tuple[float, float, float]
    width: float
    length: float
    depth: float  # Average depth (m)
    cut_volume: float  # m3
    footprint_area: float  # m2
    polygon: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/earthworks/cut"


class ResolvedEarthworksFill(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcEarthworksFill
    predefined_type: str = "EMBANKMENT"
    material_type: str = "soil"
    compaction_ratio: float = 0.95
    position: Tuple[float, float, float]
    width: float
    length: float
    depth: float  # Height/depth of fill layer (m)
    fill_volume: float  # Baseline fill volume (m3)
    compacted_volume: float  # Compacted volume (m3)
    surface_area: float  # Surface area (m2)
    polygon: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/earthworks/fill"


class ResolvedGeotechnicalStratum(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcGeotechnicalStratum
    predefined_type: str = "SOLID"
    soil_type: str = "clay"
    position: Tuple[float, float, float]
    width: float
    length: float
    thickness: float  # m
    volume: float  # m3
    area: float  # m2
    polygon: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/geotechnical/strata"


class ResolvedSoil(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcSoil
    soil_type: str = "topsoil"
    density_kg_m3: float = 1800.0
    bearing_capacity_kpa: Optional[float] = None
    moisture_content_percent: Optional[float] = None
    position: Tuple[float, float, float]
    width: float
    length: float
    thickness: float  # m
    volume: float  # m3
    area: float  # m2
    polygon: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/geotechnical/soil"


class ResolvedRetainingWall(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcRetainingWall
    predefined_type: str = "CANTILEVER_WALL"
    start_point: Tuple[float, float, float]
    end_point: Tuple[float, float, float]
    length: float
    stem_height: float
    stem_thickness: float
    footing_base_width: float
    toe_length: float
    heel_length: float
    footing_thickness: float
    concrete_volume: float  # m3
    formwork_area: float  # m2
    layer: str = "civil/structures/retaining_walls"


class ResolvedAlignment(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcAlignment
    predefined_type: str = "USERDEFINED"
    start_chainage: float = 0.0
    end_chainage: float = 0.0
    total_length: float = 0.0
    points_3d: List[Tuple[float, float, float]] = Field(default_factory=list)
    frames_3d: List[Dict[str, Any]] = Field(default_factory=list)
    swept_solids: List[Dict[str, Any]] = Field(default_factory=list)
    layer: str = "civil/infrastructure/alignment"
    sweeper: Optional[Any] = None


class ResolvedRoad(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcRoad
    predefined_type: str = "CARRIAGEWAY"
    road_width: float = 7.0
    corridor_length: float = 0.0
    lanes_count: int = 2
    surface_area: float = 0.0  # m2
    asphalt_volume: float = 0.0  # m3
    base_volume: float = 0.0  # m3
    subbase_volume: float = 0.0  # m3
    centerline_points: List[Tuple[float, float, float]] = Field(default_factory=list)
    frames_3d: List[Dict[str, Any]] = Field(default_factory=list)
    swept_mesh: Optional[Dict[str, Any]] = None
    layer: str = "civil/infrastructure/roads"


class ResolvedPavement(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcPavement
    predefined_type: str = "FLEXIBLE"
    thickness: float = 0.10
    width: float = 0.0
    length: float = 0.0
    surface_area: float = 0.0  # m2
    pavement_volume: float = 0.0  # m3
    polygon: List[Tuple[float, float]] = Field(default_factory=list)
    centerline_points: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/infrastructure/pavement"


class ResolvedKerb(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcKerb
    predefined_type: str = "KERB"
    width: float = 0.15
    height: float = 0.30
    length: float = 0.0
    concrete_volume: float = 0.0  # m3
    centerline_points: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/infrastructure/kerbs"


class ResolvedImpactProtectionDevice(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcImpactProtectionDevice
    predefined_type: str = "CRASHCUSHION"
    width: float = 0.20
    height: float = 0.80
    length: float = 0.0
    volume: float = 0.0  # m3
    centerline_points: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/infrastructure/safety"


class ResolvedDistributionChamberElement(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcDistributionChamberElement
    predefined_type: str = "MANHOLE"
    width: float = 1.20
    length: float = 1.20
    height: float = 1.50
    wall_thickness: float = 0.15
    concrete_volume: float = 0.0  # m3
    chamber_volume: float = 0.0  # m3 internal
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    layer: str = "civil/infrastructure/drainage"


class ResolvedBridge(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcBridge
    predefined_type: str = "GIRDER"
    span_length: float = 20.0
    deck_width: float = 10.0
    deck_thickness: float = 0.30
    pier_height: float = 6.0
    pier_count: int = 2
    deck_concrete_volume: float = 0.0  # m3
    piers_concrete_volume: float = 0.0  # m3
    total_concrete_volume: float = 0.0  # m3
    formwork_area: float = 0.0  # m2
    deck_position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    pier_positions: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/infrastructure/bridges"


class ResolvedRailway(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcRailway
    predefined_type: str = "RAILWAY"
    track_gauge: float = 1.435
    total_length: float = 0.0
    centerline_points: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/railways/facility"


class ResolvedRailwayPart(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcRailwayPart
    predefined_type: str = "TRACK"
    total_length: float = 0.0
    centerline_points: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/railways/track"


class ResolvedSleeper(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    position: Tuple[float, float, float]
    rotation_yaw: float = 0.0
    length: float = 2.40
    width: float = 0.28
    height: float = 0.22


class ResolvedTrackElement(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcTrackElement
    predefined_type: str = "RAIL"
    gauge: float = 1.435
    rail_profile: str = "UIC60"
    rail_weight_kg_m: float = 60.0
    track_length: float = 0.0
    total_rail_length: float = 0.0  # 2 x track_length for parallel rails
    total_rail_weight_kg: float = 0.0
    left_rail_points: List[Tuple[float, float, float]] = Field(default_factory=list)
    right_rail_points: List[Tuple[float, float, float]] = Field(default_factory=list)
    sleepers: List[ResolvedSleeper] = Field(default_factory=list)
    sleepers_count: int = 0
    ballast_volume: float = 0.0  # m3
    centerline_points: List[Tuple[float, float, float]] = Field(default_factory=list)
    layer: str = "civil/railways/track/rail"


class ResolvedBuiltSystem(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: Optional[str] = None
    element: IfcBuiltSystem
    name: str
    system_type: str = "TRACKSYSTEM"
    predefined_type: str = "TRACKSYSTEM"
    elements: List[str] = Field(default_factory=list)
class ResolvedBridgePart(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcBridgePart
    predefined_type: str = "SUPERSTRUCTURE"
    bridge_tag: Optional[str] = None
    span_length: float = 20.0
    width: float = 10.0
    thickness: float = 0.30
    height: float = 2.0
    concrete_volume: float = 0.0
    formwork_area: float = 0.0
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    layer: str = "civil/infrastructure/bridges/parts"


class ResolvedBearing(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcBearing
    predefined_type: str = "BRIDGEBEARING"
    bridge_part_tag: Optional[str] = None
    width: float = 0.50
    depth: float = 0.50
    height: float = 0.20
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    layer: str = "civil/infrastructure/bridges/bearings"


class ResolvedDiscreteAccessory(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcDiscreteAccessory
    predefined_type: str = "ANCHORBOLT"
    width: float = 0.20
    depth: float = 0.20
    height: float = 0.30
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    bounding_box: Dict[str, float] = Field(default_factory=dict)
    layer: str = "structure/accessories"


class ResolvedMarineFacility(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcMarineFacility
    name: Optional[str] = None
    predefined_type: str = "PORT"
    site_elevation: float = 0.0
    boundary_coordinates: List[Tuple[float, float]] = Field(default_factory=list)
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    layer: str = "civil/marine/facility"


class ResolvedMarinePart(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcMarinePart
    predefined_type: str = "BERTH"
    length: float = 30.0
    width: float = 12.0
    deck_thickness: float = 0.50
    deck_elevation: float = 0.0
    depth: float = 10.0
    wall_height: float = 0.0
    crest_width: float = 0.0
    crest_elevation: float = 0.0
    base_width: float = 0.0
    parapet_height: float = 0.0
    slope_ratio: float = 1.5
    armor_weight_tons: Optional[float] = None
    core_rock_volume: float = 0.0
    cross_section_area: float = 0.0
    chamber_length: float = 100.0
    chamber_width: float = 16.0
    wall_thickness: float = 2.5
    invert_thickness: float = 2.0
    chamber_water_volume: float = 0.0
    u_channel_profile_points: List[Tuple[float, float]] = Field(default_factory=list)
    dock_length: float = 0.0
    dock_width: float = 0.0
    dock_depth: float = 0.0
    floor_slope: float = 0.0
    sill_elevation: float = 0.0
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_angle: float = 0.0
    deck_boundary: List[Tuple[float, float, float]] = Field(default_factory=list)
    piles: List[ResolvedPile] = Field(default_factory=list)
    concrete_volume: float = 0.0
    dock_floor_concrete_volume: float = 0.0
    dock_wall_concrete_volume: float = 0.0
    basin_excavation_volume: float = 0.0
    formwork_area: float = 0.0
    foundation_key_trench_volume: float = 0.0
    wall_profile_points: List[Tuple[float, float]] = Field(default_factory=list)
    pile_count: int = 0
    pile_total_length: float = 0.0
    layer: str = "civil/infrastructure/marine"


class ResolvedMooringDevice(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcMooringDevice
    predefined_type: str = "FENDER"
    fender_type: str = "ARCH"
    bollard_type: Optional[str] = None
    capacity_tons: float = 0.0
    base_plate_width: float = 0.60
    base_plate_length: float = 0.60
    anchor_bolts_count: int = 4
    height_mm: float = 800.0
    length_mm: float = 1500.0
    height_m: float = 0.80
    length_m: float = 1.50
    projection_m: float = 0.64
    frontal_panel: bool = True
    frontal_panel_area: float = 1.20
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    normal_vector: Tuple[float, float, float] = (0.0, -1.0, 0.0)
    rotation: float = 0.0
    quay_wall_tag: Optional[str] = None
    layer: str = "civil/infrastructure/marine/fenders"


class ResolvedNavigationElement(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcNavigationElement
    predefined_type: str = "BUOY"
    focal_height: float = 5.0
    light_color: str = "GREEN"
    nominal_range_nm: float = 6.0
    anchor_chain_length: float = 20.0
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_angle: float = 0.0
    mast_height: float = 5.0
    buoy_diameter: float = 2.0
    layer: str = "civil/infrastructure/marine/navigation"


class ResolvedDistributionFlowElement(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: IfcDistributionFlowElement
    predefined_type: str = "CULVERT"
    internal_span: float = 2.0
    internal_rise: float = 2.0
    wall_thickness: float = 0.25
    slab_thickness: float = 0.25
    cell_count: int = 1
    outer_width: float = 2.50
    outer_height: float = 2.50
    length: float = 10.0
    slope_pct: float = 0.5
    concrete_volume: float = 0.0
    formwork_area: float = 0.0
    hydraulic_flow_area: float = 0.0
    start_point: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    end_point: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_angle: float = 0.0
    layer: str = "civil/infrastructure/drainage"

    @property
    def rotation(self) -> float:
        return self.rotation_angle

    @property
    def slope_percent(self) -> float:
        return self.slope_pct

    @property
    def direction_vector_3d(self) -> Tuple[float, float, float]:
        dx = self.end_point[0] - self.start_point[0]
        dy = self.end_point[1] - self.start_point[1]
        dz = self.end_point[2] - self.start_point[2]
        return (dx, dy, dz)


class ResolvedFacilityPart(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element: Any
    predefined_type: str = "ROADWAY"
    facility: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_angle: float = 0.0
    layer: str = "civil/facility_part"


ResolvedElement = Union[
    ResolvedColumn,
    ResolvedBeam,
    ResolvedMember,
    ResolvedWall,
    ResolvedFooting,
    ResolvedSlab,
    ResolvedCovering,
    ResolvedStair,
    ResolvedStairFlight,
    ResolvedRamp,
    ResolvedRailing,
    ResolvedRoof,
    ResolvedCurtainWall,
    ResolvedPlate,
    ResolvedPipeSegment,
    ResolvedCableCarrierSegment,
    ResolvedDuctSegment,
    ResolvedSanitaryTerminal,
    ResolvedWasteTerminal,
    ResolvedDistributionBoard,
    ResolvedLightFixture,
    ResolvedSwitchingDevice,
    ResolvedOutlet,
    ResolvedAirTerminal,
    ResolvedDamper,
    ResolvedFlowController,
    ResolvedUnitaryEquipment,
    ResolvedEarthworksElement,
    ResolvedEarthworksCut,
    ResolvedEarthworksFill,
    ResolvedGeotechnicalStratum,
    ResolvedSoil,
    ResolvedRetainingWall,
    ResolvedAlignment,
    ResolvedRoad,
    ResolvedBridge,
    ResolvedRailway,
    ResolvedRailwayPart,
    ResolvedTrackElement,
    ResolvedBridgePart,
    ResolvedBearing,
    ResolvedMarineFacility,
    ResolvedMarinePart,
    ResolvedMooringDevice,
    ResolvedNavigationElement,
    ResolvedDistributionFlowElement,
    ResolvedFurniture,
    ResolvedSpace,
    ResolvedChimney,
    ResolvedEnergyConversionDevice,
    ResolvedFlowMovingDevice,
    ResolvedCustomElement,
    ResolvedTerminal,
    ResolvedDoor,
    ResolvedWindow,
    ResolvedProxy,
]


class ResolvedManifest(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    manifest: ProjectManifest
    facade_tessellation: Optional[Any] = None
    terrain_mesh: Optional[Any] = None
    earthwork: Optional[Any] = None
    penetration_sleeves: List[Any] = []
    footings: List[ResolvedFooting] = []
    columns: List[ResolvedColumn] = []
    beams: List[ResolvedBeam] = []
    members: List[ResolvedMember] = []
    walls: List[ResolvedWall] = []
    slabs: List[ResolvedSlab] = []
    coverings: List[ResolvedCovering] = []
    stairs: List[ResolvedStair] = []
    stair_flights: List[ResolvedStairFlight] = []
    ramps: List[ResolvedRamp] = []
    railings: List[ResolvedRailing] = []
    roofs: List[ResolvedRoof] = []
    curtain_walls: List[ResolvedCurtainWall] = []
    plates: List[ResolvedPlate] = []
    doors: List[ResolvedDoor] = []
    windows: List[ResolvedWindow] = []
    pipes: List[ResolvedPipeSegment] = []
    conduits: List[ResolvedCableCarrierSegment] = []
    ducts: List[ResolvedDuctSegment] = []
    sanitary_terminals: List[ResolvedSanitaryTerminal] = []
    waste_terminals: List[ResolvedWasteTerminal] = []
    distribution_boards: List[ResolvedDistributionBoard] = []
    light_fixtures: List[ResolvedLightFixture] = []
    switches: List[ResolvedSwitchingDevice] = []
    outlets: List[ResolvedOutlet] = []
    air_terminals: List[ResolvedAirTerminal] = []
    dampers: List[ResolvedDamper] = []
    flow_controllers: List[ResolvedFlowController] = []
    unitary_equipments: List[ResolvedUnitaryEquipment] = []
    earthworks_elements: List[ResolvedEarthworksElement] = []
    earthworks_cuts: List[ResolvedEarthworksCut] = []
    earthworks_fills: List[ResolvedEarthworksFill] = []
    geotechnical_strata: List[ResolvedGeotechnicalStratum] = []
    soils: List[ResolvedSoil] = []
    retaining_walls: List[ResolvedRetainingWall] = []
    alignments: List[ResolvedAlignment] = []
    roads: List[ResolvedRoad] = []
    pavements: List[ResolvedPavement] = []
    kerbs: List[ResolvedKerb] = []
    impact_protection_devices: List[ResolvedImpactProtectionDevice] = []
    distribution_chamber_elements: List[ResolvedDistributionChamberElement] = []
    bridges: List[ResolvedBridge] = []
    facility_parts: List[ResolvedFacilityPart] = []
    railways: List[ResolvedRailway] = []
    railway_parts: List[ResolvedRailwayPart] = []
    track_elements: List[ResolvedTrackElement] = []
    built_systems: List[ResolvedBuiltSystem] = []
    bridge_parts: List[ResolvedBridgePart] = []
    bearings: List[ResolvedBearing] = []
    discrete_accessories: List[ResolvedDiscreteAccessory] = []
    marine_facilities: List[ResolvedMarineFacility] = []
    marine_parts: List[ResolvedMarinePart] = []
    mooring_devices: List[ResolvedMooringDevice] = []
    navigation_elements: List[ResolvedNavigationElement] = []
    distribution_flow_elements: List[ResolvedDistributionFlowElement] = []
    furniture: List[ResolvedFurniture] = []
    spaces: List[ResolvedSpace] = []
    chimneys: List[ResolvedChimney] = []
    energy_conversion_devices: List[ResolvedEnergyConversionDevice] = []
    flow_moving_devices: List[ResolvedFlowMovingDevice] = []
    custom_elements: List[ResolvedCustomElement] = []
    terminals: List[ResolvedTerminal] = []
    proxies: List[ResolvedProxy] = []
    resolved_ports: List[ResolvedPort] = []
    topology_graph: Optional[ResolvedTopologyGraph] = None
    resolved_radial: Optional[Dict[str, Any]] = None
    resolved_radial_grids: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    elements: List[ResolvedElement] = []

    def get_element_by_tag(self, tag: str) -> Union[ResolvedElement, None]:
        for elem in self.elements:
            if elem.tag == tag:
                return elem
        return None


class SpatialResolver:
    def __init__(self, manifest: ProjectManifest):
        self.manifest = manifest
        self.storeys: Dict[str, Storey] = {
            s.id: s for s in manifest.spatial_structure.storeys
        }
        self._resolved_marine_parts: Dict[str, ResolvedMarinePart] = {}
        self.axes_x: Dict[str, float] = dict(manifest.grids.axes_x)
        self.axes_y: Dict[str, float] = dict(manifest.grids.axes_y)
        sub_grids = getattr(manifest.grids, "sub_grids", None)
        if sub_grids:
            self.axes_x.update(
                self._resolve_axis_map(sub_grids.axes_x or {}, self.axes_x, "X")
            )
            self.axes_y.update(
                self._resolve_axis_map(sub_grids.axes_y or {}, self.axes_y, "Y")
            )

        raw_radial = getattr(manifest.grids, "radial", None)
        self.radial_data: Optional[Dict[str, Any]] = None
        if raw_radial is not None or (
            sub_grids and ((sub_grids.axes_r or {}) or (sub_grids.axes_theta or {}))
        ):
            self.radial_data = self._build_resolved_radial_data(raw_radial, extra_sub=sub_grids)

        if self.radial_data is not None:
            self.radial_origin: Tuple[float, float] = self.radial_data["origin"]
            self.radial_main_axes_r: Dict[str, float] = dict(self.radial_data["axes_r"])
            self.radial_main_axes_theta: Dict[str, float] = dict(self.radial_data["axes_theta"])
            self.radial_sub_axes_r: Dict[str, float] = dict(self.radial_data["sub_axes_r"])
            self.radial_sub_axes_theta: Dict[str, float] = dict(self.radial_data["sub_axes_theta"])
            self.axes_r: Dict[str, float] = {**self.radial_main_axes_r, **self.radial_sub_axes_r}
            self.axes_theta: Dict[str, float] = {**self.radial_main_axes_theta, **self.radial_sub_axes_theta}
        else:
            self.radial_origin = (0.0, 0.0)
            self.radial_main_axes_r = {}
            self.radial_main_axes_theta = {}
            self.radial_sub_axes_r = {}
            self.radial_sub_axes_theta = {}
            self.axes_r = {}
            self.axes_theta = {}

        self.radial_grids: Dict[str, Dict[str, Any]] = {}
        for r_name, rg in (getattr(manifest.grids, "radial_grids", None) or {}).items():
            self.radial_grids[str(r_name)] = self._build_resolved_radial_data(rg, extra_sub=None)

        self.walls_by_tag: Dict[str, ResolvedWall] = {}
        self.terrain_mesh: Optional[Any] = None

    def _build_resolved_radial_data(
        self,
        rg: Optional[Any],
        extra_sub: Optional[Any] = None,
    ) -> Dict[str, Any]:
        origin = (
            (float(rg.origin[0]), float(rg.origin[1]))
            if rg is not None and getattr(rg, "origin", None)
            else (0.0, 0.0)
        )
        raw_r = getattr(rg, "axes_r", None) or {} if rg is not None else {}
        raw_t = getattr(rg, "axes_theta", None) or {} if rg is not None else {}
        main_r = self._resolve_axis_map(raw_r, None, "R")
        main_t = self._resolve_axis_map(raw_t, None, "theta")

        combined_sub_r: Dict[str, Union[float, str]] = {}
        combined_sub_t: Dict[str, Union[float, str]] = {}
        if rg is not None and getattr(rg, "sub_grids", None) is not None:
            combined_sub_r.update(rg.sub_grids.axes_r or {})
            combined_sub_t.update(rg.sub_grids.axes_theta or {})
        if extra_sub is not None:
            combined_sub_r.update(getattr(extra_sub, "axes_r", None) or {})
            combined_sub_t.update(getattr(extra_sub, "axes_theta", None) or {})

        sub_r = self._resolve_axis_map(combined_sub_r, main_r, "R")
        sub_t = self._resolve_axis_map(combined_sub_t, main_t, "theta")
        all_r = {**main_r, **sub_r}
        all_t = {**main_t, **sub_t}
        return {
            "origin": origin,
            "axes_r": main_r,
            "axes_theta": main_t,
            "sub_axes_r": sub_r,
            "sub_axes_theta": sub_t,
            "all_axes_r": all_r,
            "all_axes_theta": all_t,
        }

    def _resolve_axis_map(
        self,
        raw_axes: Dict[str, Union[float, str]],
        base_axes: Optional[Dict[str, float]],
        axis_label: str,
    ) -> Dict[str, float]:
        resolved: Dict[str, float] = dict(base_axes or {})
        out: Dict[str, float] = {}
        pending = [(str(k), v) for k, v in (raw_axes or {}).items()]
        while pending:
            next_pending = []
            progressed = False
            last_err: Optional[Exception] = None
            for k, expr in pending:
                try:
                    val = self._eval_axis_expression(expr, resolved, axis_label)
                    resolved[k] = val
                    out[k] = val
                    progressed = True
                except ValueError as err:
                    last_err = err
                    next_pending.append((k, expr))
            if not progressed:
                if last_err is not None:
                    raise last_err
                break
            pending = next_pending
        return out

    @staticmethod
    def _is_numeric_literal(expr: Union[str, float, int]) -> bool:
        if isinstance(expr, bool):
            return False
        if isinstance(expr, (int, float)):
            return True
        try:
            float(str(expr).strip())
            return True
        except ValueError:
            return False

    @staticmethod
    def _references_axis(expr: Union[str, float, int], axes: Dict[str, float]) -> bool:
        if not axes:
            return False
        if isinstance(expr, bool):
            return False
        if isinstance(expr, float):
            return False
        if isinstance(expr, int):
            return str(expr) in axes
        s = str(expr).strip()
        if s in axes:
            return True
        tokens = re.findall(r"[^\s\+\-\*\/\(\)]+", s)
        return any(tok in axes for tok in tokens)

    def _eval_axis_expression(
        self,
        expr: Union[str, float, int],
        axes: Dict[str, float],
        axis_label: str,
    ) -> float:
        """Parses an axis coordinate string like 'R1', 'R1 + 0.075', 'G04 + 2.5', '1 - 0.60', or raw float."""
        if isinstance(expr, (int, float)) and not isinstance(expr, bool):
            if isinstance(expr, float) or str(expr) not in axes:
                return float(expr)

        s = str(expr).strip()

        # 1. Exact grid name match first (e.g. '1', 'A', 'GX_1', 'R1', 'G04')
        if s in axes:
            return float(axes[s])

        # 2. Direct float fallback (e.g. '2.50' or '-1.20')
        try:
            return float(s)
        except ValueError:
            pass

        # 3. Tokenize expression and replace grid tokens
        tokens = re.findall(r"[^\s\+\-\*\/\(\)]+|[\+\-\*\/\(\)]", s)
        if tokens:
            has_grid_match = False
            replaced_tokens = []
            for token in tokens:
                if token in axes:
                    has_grid_match = True
                    replaced_tokens.append(f"({float(axes[token])})")
                else:
                    replaced_tokens.append(token)

            if has_grid_match:
                math_str = " ".join(replaced_tokens)
                if re.match(r"^[0-9\.\+\-\*\/\(\)\s]+$", math_str):
                    try:
                        res = eval(math_str, {"__builtins__": None}, {})
                        return float(res)
                    except Exception as err:
                        raise ValueError(f"Failed to evaluate coordinate expression '{expr}': {err}")

        # 4. Legacy regex fallback for grid + offset
        match = re.match(r"^([^\s\+\-]+)(?:\s*([+-])\s*([0-9.]+))?$", s)
        if match:
            grid_name, sign, offset_str = match.groups()
            if grid_name in axes:
                offset = float(offset_str) if offset_str else 0.0
                if sign == "-":
                    offset = -offset
                return float(axes[grid_name]) + offset

        raise ValueError(f"Grid {axis_label} axis '{s}' not found in manifest grids.")

    def parse_coordinate_expression(self, expr: str, is_x: bool) -> float:
        """Parses a coordinate string like 'GX_1', '1', 'GX_1 + 0.10', 'GY_2 - 0.25', '1 - 0.60', 'B + 1.20', or raw float."""
        axes = self.axes_x if is_x else self.axes_y
        axis_label = "X" if is_x else "Y"
        return self._eval_axis_expression(str(expr), axes, axis_label)

    def _resolve_grid_coord(self, expr: Union[str, float], is_x: bool) -> float:
        axes = self.axes_x if is_x else self.axes_y
        if isinstance(expr, (int, float)) and not isinstance(expr, bool):
            if isinstance(expr, float) or str(expr) not in axes:
                return float(expr)
        return self.parse_coordinate_expression(str(expr), is_x=is_x)

    def get_grid_x(self, gx_expr: Union[str, float]) -> float:
        return self._resolve_grid_coord(gx_expr, is_x=True)

    def get_grid_y(self, gy_expr: Union[str, float]) -> float:
        return self._resolve_grid_coord(gy_expr, is_x=False)

    def resolve_radial_point(
        self,
        r_expr: Union[str, float],
        theta_expr: Union[str, float],
        radial_name: Optional[str] = None,
    ) -> Tuple[float, float, float]:
        """Resolve a polar (r, theta_deg) coordinate into Cartesian (x, y, theta_deg)."""
        if radial_name:
            if radial_name not in self.radial_grids:
                raise ValueError(f"Radial grid '{radial_name}' not found in manifest radial_grids.")
            rg = self.radial_grids[radial_name]
            ox, oy = rg["origin"]
            axes_r = rg["all_axes_r"]
            axes_t = rg["all_axes_theta"]
        else:
            ox, oy = self.radial_origin
            axes_r = self.axes_r
            axes_t = self.axes_theta

        r_val = self._eval_axis_expression(r_expr, axes_r, "R")
        theta_deg = self._eval_axis_expression(theta_expr, axes_t, "theta")
        theta_rad = math.radians(theta_deg)
        return (
            ox + r_val * math.cos(theta_rad),
            oy + r_val * math.sin(theta_rad),
            theta_deg,
        )

    def get_grid_xy(
        self,
        grid_ref: Union[Tuple[Union[str, float], Union[str, float]], Dict[str, Any]],
        radial_name: Optional[str] = None,
    ) -> Tuple[float, float]:
        if isinstance(grid_ref, dict):
            r_expr = grid_ref.get("r")
            t_expr = grid_ref.get("theta")
            if r_expr is None or t_expr is None:
                raise ValueError(f"Radial grid reference must specify 'r' and 'theta': {grid_ref}")
            target_radial = grid_ref.get("radial") or radial_name
            x, y, _ = self.resolve_radial_point(r_expr, t_expr, radial_name=target_radial)
            return (x, y)

        gx_expr, gy_expr = grid_ref
        if radial_name:
            x, y, _ = self.resolve_radial_point(gx_expr, gy_expr, radial_name=radial_name)
            return (x, y)

        has_radial = bool(self.axes_r or self.axes_theta)
        if (
            isinstance(gx_expr, (int, float))
            and not isinstance(gx_expr, bool)
            and isinstance(gy_expr, (int, float))
            and not isinstance(gy_expr, bool)
            and (
                isinstance(gx_expr, float)
                or isinstance(gy_expr, float)
                or (
                    str(gx_expr) not in self.axes_x
                    and str(gy_expr) not in self.axes_y
                    and str(gx_expr) not in self.axes_r
                    and str(gy_expr) not in self.axes_theta
                )
            )
        ):
            return (float(gx_expr), float(gy_expr))

        ref_cx = self._references_axis(gx_expr, self.axes_x)
        ref_cy = self._references_axis(gy_expr, self.axes_y)
        if ref_cx and ref_cy:
            return (self.get_grid_x(gx_expr), self.get_grid_y(gy_expr))

        if has_radial:
            ref_rr = self._references_axis(gx_expr, self.axes_r)
            ref_rt = self._references_axis(gy_expr, self.axes_theta)
            num_0 = self._is_numeric_literal(gx_expr)
            num_1 = self._is_numeric_literal(gy_expr)

            if ref_rr and ref_rt:
                x, y, _ = self.resolve_radial_point(gx_expr, gy_expr)
                return (x, y)
            if not (ref_cx or ref_cy) and ((ref_rr and num_1) or (num_0 and ref_rt)):
                x, y, _ = self.resolve_radial_point(gx_expr, gy_expr)
                return (x, y)
            if (ref_rr or ref_rt) and not (ref_cx or ref_cy):
                x, y, _ = self.resolve_radial_point(gx_expr, gy_expr)
                return (x, y)

        return (self.get_grid_x(gx_expr), self.get_grid_y(gy_expr))

    def get_storey(self, storey_id: str) -> Storey:
        if storey_id not in self.storeys:
            raise ValueError(f"Storey '{storey_id}' not found in spatial structure.")
        return self.storeys[storey_id]

    def _resolve_point_xy_z(
        self,
        grid: Optional[Tuple[str, str]] = None,
        position: Optional[Tuple[float, float, float]] = None,
    ) -> Tuple[float, float, float]:
        """Resolve unified point placement from either grid pair or [x, y(, z)] position."""
        if position is not None:
            px = float(position[0])
            py = float(position[1])
            pz = float(position[2]) if len(position) > 2 else 0.0
            return px, py, pz
        if grid is not None:
            gx, gy = self.get_grid_xy(grid)
            return gx, gy, 0.0
        raise ValueError("Placement requires either 'grid' or 'position'.")

    def resolve_column(self, col: IfcColumn) -> ResolvedColumn:
        gx1, gy1, pos_z = self._resolve_point_xy_z(col.placement.grid, col.placement.position)
        base_s = self.get_storey(col.placement.base_storey) if col.placement.base_storey else None
        top_s = self.get_storey(col.placement.top_storey) if col.placement.top_storey else None

        ob = col.placement.offset_base
        ot = col.placement.offset_top

        off_x = col.placement.offset_x or 0.0
        off_y = col.placement.offset_y or 0.0

        x1 = gx1 + ob[0] + off_x
        y1 = gy1 + ob[1] + off_y

        if col.placement.base_elevation is not None:
            z1 = col.placement.base_elevation + ob[2] + pos_z
        elif base_s:
            z1 = base_s.elevation + ob[2] + pos_z
        else:
            z1 = ob[2] + pos_z

        if col.placement.top_grid:
            gx2, gy2 = self.get_grid_xy(col.placement.top_grid)
            x2 = gx2 + ot[0] + off_x
            y2 = gy2 + ot[1] + off_y
        else:
            x2 = gx1 + ot[0] + off_x
            y2 = gy1 + ot[1] + off_y

        if col.placement.top_elevation is not None:
            z2 = col.placement.top_elevation + ot[2]
        elif col.placement.height is not None:
            z2 = z1 + col.placement.height + ot[2]
        elif top_s and (not base_s or col.placement.top_storey != col.placement.base_storey):
            z2 = top_s.elevation + ot[2]
        elif base_s:
            z2 = z1 + base_s.height + ot[2]
        else:
            z2 = z1 + 3.0 + ot[2]

        dx = x2 - x1
        dy = y2 - y1
        dz = z2 - z1

        euclidean_length = math.sqrt(dx * dx + dy * dy + dz * dz)

        if euclidean_length > 0:
            dir_3d = (dx / euclidean_length, dy / euclidean_length, dz / euclidean_length)
            pitch_angle = math.asin(dz / euclidean_length)
            yaw_angle = math.atan2(dy, dx)
        else:
            dir_3d = (0.0, 0.0, 1.0)
            pitch_angle = math.pi / 2.0
            yaw_angle = 0.0

        start_point = (x1, y1, z1)
        end_point = (x2, y2, z2)

        return ResolvedColumn(
            tag=col.tag,
            element=col,
            start_point=start_point,
            end_point=end_point,
            height=euclidean_length,
            direction_vector_3d=dir_3d,
            pitch_angle=pitch_angle,
            yaw_angle=yaw_angle,
            layer=derive_default_layer(col),
        )

    def resolve_beam(self, beam: IfcBeam) -> ResolvedBeam:
        x1, y1, z1_pos = self._resolve_point_xy_z(beam.placement.from_grid, beam.placement.from_pos)
        x2, y2, _z2_pos = self._resolve_point_xy_z(beam.placement.to_grid, beam.placement.to_pos)
        from_st = self.get_storey(beam.placement.storey)

        z1 = from_st.elevation + beam.placement.offset_z + z1_pos

        dx = x2 - x1
        dy = y2 - y1
        span_2d = math.hypot(dx, dy)

        if beam.pitch_deg is not None:
            z2 = z1 + span_2d * math.tan(math.radians(beam.pitch_deg))
        else:
            if beam.placement.to_storey:
                to_st = self.get_storey(beam.placement.to_storey)
            else:
                to_st = from_st

            to_off_z = (
                beam.placement.to_offset_z
                if beam.placement.to_offset_z is not None
                else beam.placement.offset_z
            )
            z2 = to_st.elevation + to_off_z

        start_point = (x1, y1, z1)
        end_point = (x2, y2, z2)

        waypoints_3d: List[Tuple[float, float, float]] = []

        if beam.placement.waypoints and len(beam.placement.waypoints) >= 2:
            for wpt in beam.placement.waypoints:
                if wpt.x is not None and wpt.y is not None:
                    wx = float(wpt.x)
                    wy = float(wpt.y)
                    wz = float(wpt.z) if wpt.z is not None else (from_st.elevation + wpt.offset_z)
                elif wpt.grid:
                    wgx, wgy = self.get_grid_xy(wpt.grid)
                    wx = wgx + wpt.offset_x
                    wy = wgy + wpt.offset_y
                    wz = from_st.elevation + wpt.offset_z
                else:
                    wx, wy, wz = (0.0, 0.0, from_st.elevation + wpt.offset_z)
                waypoints_3d.append((wx, wy, wz))
        elif beam.placement.curve:
            curve = beam.placement.curve
            c_height = float(curve.get("arch_height", curve.get("height", curve.get("apex_offset_z", 1.0))))
            n_segs = int(curve.get("segments", 16))

            waypoints_3d = []
            for i in range(n_segs + 1):
                t = i / float(n_segs)
                px = x1 + t * (x2 - x1)
                py = y1 + t * (y2 - y1)
                pz = z1 + t * (z2 - z1) + 4.0 * c_height * t * (1.0 - t)
                waypoints_3d.append((px, py, pz))
        else:
            waypoints_3d = [start_point, end_point]

        total_length = sum(
            math.dist(waypoints_3d[i], waypoints_3d[i + 1])
            for i in range(len(waypoints_3d) - 1)
        )

        dx = x2 - x1
        dy = y2 - y1
        dz = z2 - z1
        euclidean_dist = math.sqrt(dx * dx + dy * dy + dz * dz)

        if euclidean_dist > 0:
            dir_3d = (dx / euclidean_dist, dy / euclidean_dist, dz / euclidean_dist)
            pitch_angle = math.asin(dz / euclidean_dist)
            yaw_angle = math.atan2(dy, dx)
        else:
            dir_3d = (1.0, 0.0, 0.0)
            pitch_angle = 0.0
            yaw_angle = 0.0

        span_2d = math.hypot(dx, dy)
        if span_2d > 0:
            dir_2d = (dx / span_2d, dy / span_2d)
        else:
            dir_2d = (1.0, 0.0)

        rotation_angle = yaw_angle

        return ResolvedBeam(
            tag=beam.tag,
            element=beam,
            start_point=start_point,
            end_point=end_point,
            span_length=total_length,
            direction_vector=dir_2d,
            direction_vector_3d=dir_3d,
            rotation_angle=rotation_angle,
            pitch_angle=pitch_angle,
            yaw_angle=yaw_angle,
            waypoints=waypoints_3d,
            layer=derive_default_layer(beam),
        )

    def resolve_member(self, member: IfcMember) -> ResolvedMember:
        x1, y1 = self.get_grid_xy(member.placement.from_grid)
        x2, y2 = self.get_grid_xy(member.placement.to_grid)
        from_st = self.get_storey(member.placement.storey)

        z1 = from_st.elevation + member.placement.offset_z

        dx = x2 - x1
        dy = y2 - y1
        span_2d = math.hypot(dx, dy)

        if member.pitch_deg is not None:
            z2 = z1 + span_2d * math.tan(math.radians(member.pitch_deg))
        else:
            if member.placement.to_storey:
                to_st = self.get_storey(member.placement.to_storey)
            else:
                to_st = from_st

            to_off_z = (
                member.placement.to_offset_z
                if member.placement.to_offset_z is not None
                else member.placement.offset_z
            )
            z2 = to_st.elevation + to_off_z

        start_point = (x1, y1, z1)
        end_point = (x2, y2, z2)

        waypoints_3d: List[Tuple[float, float, float]] = []

        if member.placement.waypoints and len(member.placement.waypoints) >= 2:
            for wpt in member.placement.waypoints:
                if wpt.x is not None and wpt.y is not None:
                    wx = float(wpt.x)
                    wy = float(wpt.y)
                    wz = float(wpt.z) if wpt.z is not None else (from_st.elevation + wpt.offset_z)
                elif wpt.grid:
                    wgx, wgy = self.get_grid_xy(wpt.grid)
                    wx = wgx + wpt.offset_x
                    wy = wgy + wpt.offset_y
                    wz = from_st.elevation + wpt.offset_z
                else:
                    wx, wy, wz = (0.0, 0.0, from_st.elevation + wpt.offset_z)
                waypoints_3d.append((wx, wy, wz))
        else:
            waypoints_3d = [start_point, end_point]

        total_length = sum(
            math.dist(waypoints_3d[i], waypoints_3d[i + 1])
            for i in range(len(waypoints_3d) - 1)
        )

        dz = z2 - z1
        euclidean_dist = math.sqrt(dx * dx + dy * dy + dz * dz)

        if euclidean_dist > 0:
            dir_3d = (dx / euclidean_dist, dy / euclidean_dist, dz / euclidean_dist)
            pitch_angle = math.asin(dz / euclidean_dist)
            yaw_angle = math.atan2(dy, dx)
        else:
            dir_3d = (1.0, 0.0, 0.0)
            pitch_angle = 0.0
            yaw_angle = 0.0

        if span_2d > 0:
            dir_2d = (dx / span_2d, dy / span_2d)
        else:
            dir_2d = (1.0, 0.0)

        rotation_angle = yaw_angle

        return ResolvedMember(
            tag=member.tag,
            element=member,
            start_point=start_point,
            end_point=end_point,
            span_length=total_length,
            direction_vector=dir_2d,
            direction_vector_3d=dir_3d,
            rotation_angle=rotation_angle,
            pitch_angle=pitch_angle,
            yaw_angle=yaw_angle,
            waypoints=waypoints_3d,
            layer=derive_default_layer(member),
        )

    def resolve_opening_offset(
        self,
        at_grid: Union[str, Tuple[str, str], List[str]],
        x1: float,
        y1: float,
        ux: float,
        uy: float,
    ) -> float:
        """Calculates scalar offset distance along a wall baseline vector starting at (x1, y1) with unit vector (ux, uy) for a given at_grid expression."""
        if isinstance(at_grid, (tuple, list)) and len(at_grid) == 2:
            gx, gy = at_grid
            x_grid = self.parse_coordinate_expression(gx, is_x=True)
            y_grid = self.parse_coordinate_expression(gy, is_x=False)
            return (x_grid - x1) * ux + (y_grid - y1) * uy

        s = str(at_grid).strip()
        tokens = re.findall(r"[^\s\+\-\*\/\(\)]+|[\+\-\*\/\(\)]", s)

        has_x = any(t in self.axes_x for t in tokens)
        has_y = any(t in self.axes_y for t in tokens)

        if has_x and not has_y:
            x_grid = self.parse_coordinate_expression(s, is_x=True)
            if abs(ux) > 1e-6:
                return (x_grid - x1) / ux
            else:
                return 0.0
        elif has_y and not has_x:
            y_grid = self.parse_coordinate_expression(s, is_x=False)
            if abs(uy) > 1e-6:
                return (y_grid - y1) / uy
            else:
                return 0.0
        elif has_x and has_y:
            x_grid = self.parse_coordinate_expression(s, is_x=True)
            y_grid = self.parse_coordinate_expression(s, is_x=False)
            return (x_grid - x1) * ux + (y_grid - y1) * uy
        else:
            try:
                val = float(s)
                if abs(ux) >= abs(uy) and abs(ux) > 1e-6:
                    return (val - x1) / ux
                elif abs(uy) > 1e-6:
                    return (val - y1) / uy
                return val
            except ValueError:
                x_grid = self.parse_coordinate_expression(s, is_x=True)
                if abs(ux) > 1e-6:
                    return (x_grid - x1) / ux
                return 0.0

    def resolve_wall(
        self, wall: IfcWall
    ) -> Tuple[ResolvedWall, List[ResolvedDoor], List[ResolvedWindow]]:
        x1, y1, z1_pos = self._resolve_point_xy_z(wall.placement.from_grid, wall.placement.from_pos)
        x2, y2, _z2_pos = self._resolve_point_xy_z(wall.placement.to_grid, wall.placement.to_pos)
        off_x = wall.placement.offset_x or 0.0
        off_y = wall.placement.offset_y or 0.0
        x1 += off_x
        y1 += off_y
        x2 += off_x
        y2 += off_y
        storey = self.get_storey(wall.placement.storey)

        z = storey.elevation + z1_pos
        dx = x2 - x1
        dy = y2 - y1
        chord_length = math.hypot(dx, dy)

        mid_pt: Optional[Tuple[float, float]] = None
        if wall.placement.mid_grid is not None or wall.placement.mid_pos is not None:
            mx, my, _mz = self._resolve_point_xy_z(wall.placement.mid_grid, wall.placement.mid_pos)
            mid_pt = (mx + off_x, my + off_y)

        arc = compute_arc_geometry(
            (x1, y1),
            (x2, y2),
            radius=wall.placement.radius,
            arc_direction=wall.placement.arc_direction,
            large_arc=wall.placement.large_arc,
            bulge=wall.placement.bulge,
            mid_point=mid_pt,
            segments=wall.placement.arc_segments,
        )

        length = arc.arc_length if arc is not None else chord_length

        start_point = (x1, y1, z)
        end_point = (x2, y2, z)

        if chord_length > 0:
            ux = dx / chord_length
            uy = dy / chord_length
        else:
            ux = 0.0
            uy = 0.0

        resolved_children: List[ResolvedWallChild] = []
        resolved_doors: List[ResolvedDoor] = []
        resolved_windows: List[ResolvedWindow] = []

        for child in wall.children:
            if child.at_grid is not None:
                offset_dist = self.resolve_opening_offset(child.at_grid, x1, y1, ux, uy)
                if getattr(child, "offset_distance", None) is None:
                    try:
                        object.__setattr__(child, "offset_distance", offset_dist)
                    except Exception:
                        pass
            else:
                offset_dist = child.offset_distance if child.offset_distance is not None else 0.0

            if arc is not None:
                child_x, child_y, _tan_deg = arc_point_and_tangent_at_distance(arc, offset_dist)
            else:
                child_x = x1 + ux * offset_dist
                child_y = y1 + uy * offset_dist

            # If span_storeys is provided, base elevation comes from the first storey in span_storeys
            if child.span_storeys and len(child.span_storeys) > 0:
                base_s_id = child.span_storeys[0]
                base_st = self.get_storey(base_s_id)
                child_z = base_st.elevation + child.sill_height
            else:
                child_z = storey.elevation + child.sill_height

            child_pos = (child_x, child_y, child_z)

            if isinstance(child, IfcDoor):
                f_thick = child.frame_thickness if child.frame_thickness is not None else wall.thickness
                r_door = ResolvedDoor(
                    tag=child.tag,
                    element=child,
                    position=child_pos,
                    width=child.dimensions.width,
                    height=child.dimensions.height,
                    offset_distance=offset_dist,
                    sill_height=child.sill_height,
                    frame_thickness=f_thick,
                    frame_width=0.05,
                    casing_width=0.076,
                    casing_thickness=0.025,
                    panel_recess=0.015,
                    panel_thickness=0.035,
                    operation_type=child.operation_type,
                    flipped=child.flipped,
                    layer=derive_default_layer(child),
                )
                resolved_children.append(r_door)
                resolved_doors.append(r_door)
            elif isinstance(child, IfcWindow):
                f_thick = child.frame_thickness if child.frame_thickness is not None else 0.05
                r_win = ResolvedWindow(
                    tag=child.tag,
                    element=child,
                    position=child_pos,
                    width=child.dimensions.width,
                    height=child.dimensions.height,
                    offset_distance=offset_dist,
                    sill_height=child.sill_height,
                    frame_thickness=f_thick,
                    frame_width=0.05,
                    panel_recess=0.015,
                    panel_thickness=0.015,
                    operation_type=child.operation_type,
                    flipped=child.flipped,
                    layer=derive_default_layer(child),
                )
                resolved_children.append(r_win)
                resolved_windows.append(r_win)

        default_h = wall.height if wall.height is not None else storey.height
        top_profile: Optional[List[Tuple[float, float]]] = None
        if wall.top_profile and len(wall.top_profile) >= 2:
            pts_p = sorted(
                [(max(0.0, min(length, float(s))), max(0.0, float(h))) for s, h in wall.top_profile],
                key=lambda pt: pt[0],
            )
            if pts_p[0][0] > 1e-6:
                pts_p.insert(0, (0.0, pts_p[0][1]))
            if length - pts_p[-1][0] > 1e-6:
                pts_p.append((length, pts_p[-1][1]))
            top_profile = pts_p
            resolved_h = max(h for _, h in pts_p)
        elif wall.height_start is not None or wall.height_end is not None:
            hs = max(0.0, float(wall.height_start if wall.height_start is not None else default_h))
            he = max(0.0, float(wall.height_end if wall.height_end is not None else default_h))
            top_profile = [(0.0, hs), (length, he)]
            resolved_h = max(hs, he)
        else:
            resolved_h = default_h

        r_wall = ResolvedWall(
            tag=wall.tag,
            element=wall,
            start_point=start_point,
            end_point=end_point,
            length=length,
            thickness=wall.thickness,
            height=resolved_h,
            children=resolved_children,
            layer=derive_default_layer(wall),
            is_curved=arc is not None,
            arc_center=arc.center if arc is not None else None,
            arc_radius=arc.radius if arc is not None else None,
            arc_start_angle=arc.start_angle if arc is not None else None,
            arc_sweep_rad=arc.sweep_angle if arc is not None else None,
            arc_segments=arc.segments if arc is not None else 24,
            top_profile=top_profile,
        )

        return r_wall, resolved_doors, resolved_windows

    @staticmethod
    def _plane_z_at_xy(poly3d: List[Tuple[float, float, float]], x: float, y: float) -> Optional[float]:
        """Evaluate Z on the 3D plane of a roof polygon at (x, y)."""
        if len(poly3d) < 3:
            return None
        p0 = poly3d[0]
        p1 = poly3d[1]
        for k in range(2, len(poly3d)):
            p2 = poly3d[k]
            ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
            vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
            nx = uy * vz - uz * vy
            ny = uz * vx - ux * vz
            nz = ux * vy - uy * vx
            if abs(nz) > 1e-8:
                d = -(nx * p0[0] + ny * p0[1] + nz * p0[2])
                return -(nx * x + ny * y + d) / nz
        return None

    @staticmethod
    def _point_in_poly2d_tol(x: float, y: float, poly2d: List[Tuple[float, float]], tol: float = 1e-4) -> bool:
        """Return True if (x, y) is inside or within tol of the 2D polygon boundary."""
        n = len(poly2d)
        if n < 3:
            return False
        for i in range(n):
            ax, ay = poly2d[i]
            bx, by = poly2d[(i + 1) % n]
            abx, aby = bx - ax, by - ay
            ab2 = abx * abx + aby * aby
            if ab2 > 1e-12:
                t = max(0.0, min(1.0, ((x - ax) * abx + (y - ay) * aby) / ab2))
                cx, cy = ax + t * abx, ay + t * aby
                if math.hypot(x - cx, y - cy) <= tol:
                    return True
        inside = False
        j = n - 1
        for i in range(n):
            xi, yi = poly2d[i]
            xj, yj = poly2d[j]
            if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-15) + xi):
                inside = not inside
            j = i
        return inside

    def _apply_wall_roof_clipping(self, resolved_manifest: ResolvedManifest) -> None:
        """Trim walls with clip_to_roof against the target ResolvedRoof planes."""
        roofs_by_tag = {r.tag: r for r in resolved_manifest.roofs}
        for r_wall in resolved_manifest.walls:
            roof_tag = getattr(r_wall.element, "clip_to_roof", None)
            if not roof_tag or r_wall.is_curved or r_wall.length <= 1e-6:
                continue
            roof = roofs_by_tag.get(roof_tag)
            if roof is None:
                raise ValueError(f"Wall '{r_wall.tag}' references unknown clip_to_roof '{roof_tag}'.")

            x1, y1, z_base = r_wall.start_point
            x2, y2, _ = r_wall.end_point
            dx, dy = x2 - x1, y2 - y1

            # Collect critical parameters t in [0, 1] where wall crosses roof plane edges
            t_vals: List[float] = [0.0, 1.0]
            plane_polys2d: List[Tuple[List[Tuple[float, float, float]], List[Tuple[float, float]]]] = []
            for plane in getattr(roof, "planes", []) or []:
                poly3d = getattr(plane, "polygon", None) or []
                if len(poly3d) < 3:
                    continue
                poly2d = [(float(p[0]), float(p[1])) for p in poly3d]
                plane_polys2d.append((poly3d, poly2d))
                n = len(poly2d)
                for i in range(n):
                    ax, ay = poly2d[i]
                    bx, by = poly2d[(i + 1) % n]
                    ex, ey = bx - ax, by - ay
                    denom = dx * ey - dy * ex
                    if abs(denom) > 1e-10:
                        t = ((ax - x1) * ey - (ay - y1) * ex) / denom
                        u = ((ax - x1) * dy - (ay - y1) * dx) / denom
                        if -1e-5 <= t <= 1.0 + 1e-5 and -1e-5 <= u <= 1.0 + 1e-5:
                            t_vals.append(max(0.0, min(1.0, t)))

            if not plane_polys2d:
                continue

            t_vals.sort()
            dedup_t: List[float] = []
            for t in t_vals:
                if not dedup_t or abs(t - dedup_t[-1]) > 1e-5:
                    dedup_t.append(t)

            max_cap = r_wall.element.height
            profile_pts: List[Tuple[float, float]] = []
            for t in dedup_t:
                px = x1 + t * dx
                py = y1 + t * dy
                z_candidates: List[float] = []
                for poly3d, poly2d in plane_polys2d:
                    if self._point_in_poly2d_tol(px, py, poly2d, tol=1e-3):
                        pz = self._plane_z_at_xy(poly3d, px, py)
                        if pz is not None:
                            z_candidates.append(pz)
                if z_candidates:
                    z_roof = min(z_candidates)
                    h_val = max(0.0, z_roof - z_base)
                else:
                    h_val = r_wall.height
                profile_pts.append((round(t * r_wall.length, 6), round(h_val, 6)))

            if len(profile_pts) >= 2:
                r_wall.top_profile = profile_pts
                r_wall.height = max(h for _, h in profile_pts)

    @staticmethod
    def _deduplicate_stair_railing_posts(resolved_manifest: ResolvedManifest) -> None:
        """Remove stair railing posts that coincide with a separate IfcRailing post so they share one post."""
        railing_post_bases = [
            p_base
            for r in resolved_manifest.railings
            for p_base, _ in getattr(r, "posts", []) or []
        ]
        if not railing_post_bases:
            return
        for st in resolved_manifest.stairs:
            if not st.railing or not st.railing.posts:
                continue
            filtered = []
            for p_base, p_top in st.railing.posts:
                shared = any(
                    math.hypot(p_base[0] - rb[0], p_base[1] - rb[1]) <= 0.03
                    and abs(p_base[2] - rb[2]) <= 0.05
                    for rb in railing_post_bases
                )
                if not shared:
                    filtered.append((p_base, p_top))
            st.railing.posts = filtered

    def resolve_furniture(
        self, furn: Union[IfcFurniture, IfcFurnishingElement]
    ) -> ResolvedFurniture:
        storey = self.get_storey(furn.placement.storey)
        pos_x, pos_y, pos_z = self._resolve_point_xy_z(furn.placement.grid, furn.placement.position)
        pos_x += furn.placement.offset_x
        pos_y += furn.placement.offset_y
        pos_z += furn.placement.offset_z
        world_pos = (pos_x, pos_y, storey.elevation + pos_z)
        rot = furn.placement.rotation if furn.placement.rotation is not None else (0.0, 0.0, 0.0)

        w = furn.dimensions.width if furn.dimensions else 0.8
        d = furn.dimensions.depth if furn.dimensions and furn.dimensions.depth is not None else w
        h = furn.dimensions.height if furn.dimensions else 0.8
        vol = w * d * h

        bbox = {
            "min_x": world_pos[0] - w / 2.0, "max_x": world_pos[0] + w / 2.0,
            "min_y": world_pos[1] - d / 2.0, "max_y": world_pos[1] + d / 2.0,
            "min_z": world_pos[2], "max_z": world_pos[2] + h,
            "width": w, "depth": d, "height": h,
            "volume": vol,
        }

        ifc_cls = getattr(furn, "class_", "IfcFurniture")

        return ResolvedFurniture(
            tag=furn.tag,
            element=furn,
            ifc_class=ifc_cls,
            predefined_type=getattr(furn, "predefined_type", None),
            position=world_pos,
            rotation=rot,
            dimensions=(w, d, h),
            bounding_box=bbox,
            layer=derive_default_layer(furn),
        )

    def resolve_chimney(self, elem: IfcChimney) -> ResolvedChimney:
        st_id = elem.placement.storey if elem.placement and elem.placement.storey else (list(self.storeys.keys())[0] if self.storeys else "STOREY-1")
        storey = self.get_storey(st_id)
        st_elev = storey.elevation if storey else 0.0

        if elem.placement and elem.placement.position is not None:
            pos_x, pos_y, pos_z = elem.placement.position
        elif elem.placement and elem.placement.grid:
            gx_val, gy_val = self.get_grid_xy(elem.placement.grid)
            pos_x = gx_val + elem.placement.offset_x
            pos_y = gy_val + elem.placement.offset_y
            pos_z = elem.placement.offset_z
        else:
            pos_x, pos_y, pos_z = (0.0, 0.0, 0.0)

        world_pos = (pos_x, pos_y, st_elev + pos_z)
        rot = elem.placement.rotation if elem.placement and elem.placement.rotation is not None else (0.0, 0.0, 0.0)
        if isinstance(rot, (int, float)):
            rot = (0.0, 0.0, float(rot))
        elif len(rot) == 1:
            rot = (0.0, 0.0, float(rot[0]))

        w = elem.dimensions.width if elem.dimensions else 0.5
        d = elem.dimensions.depth if elem.dimensions and elem.dimensions.depth is not None else w
        h = elem.dimensions.height if elem.dimensions else 2.0
        vol = w * d * h

        bbox = {
            "min_x": world_pos[0] - w / 2.0, "max_x": world_pos[0] + w / 2.0,
            "min_y": world_pos[1] - d / 2.0, "max_y": world_pos[1] + d / 2.0,
            "min_z": world_pos[2], "max_z": world_pos[2] + h,
            "width": w, "depth": d, "height": h,
            "volume": vol,
        }

        return ResolvedChimney(
            tag=elem.tag,
            element=elem,
            ifc_class="IfcChimney",
            position=world_pos,
            rotation=rot,
            dimensions=(w, d, h),
            bounding_box=bbox,
            layer=elem.layer or "architecture/chimneys",
        )

    def resolve_energy_conversion_device(self, elem: IfcEnergyConversionDevice) -> ResolvedEnergyConversionDevice:
        st_id = elem.placement.storey if elem.placement and elem.placement.storey else (list(self.storeys.keys())[0] if self.storeys else "STOREY-1")
        storey = self.get_storey(st_id)
        st_elev = storey.elevation if storey else 0.0

        if elem.placement and elem.placement.position is not None:
            pos_x, pos_y, pos_z = elem.placement.position
        elif elem.placement and elem.placement.grid:
            gx_val, gy_val = self.get_grid_xy(elem.placement.grid)
            pos_x = gx_val + elem.placement.offset_x
            pos_y = gy_val + elem.placement.offset_y
            pos_z = elem.placement.offset_z
        else:
            pos_x, pos_y, pos_z = (0.0, 0.0, 0.0)

        world_pos = (pos_x, pos_y, st_elev + pos_z)
        rot = elem.placement.rotation if elem.placement and elem.placement.rotation is not None else (0.0, 0.0, 0.0)
        if isinstance(rot, (int, float)):
            rot = (0.0, 0.0, float(rot))
        elif len(rot) == 1:
            rot = (0.0, 0.0, float(rot[0]))

        w = elem.dimensions.width if elem.dimensions else 0.6
        d = elem.dimensions.depth if elem.dimensions and elem.dimensions.depth is not None else w
        h = elem.dimensions.height if elem.dimensions else 0.6
        vol = w * d * h

        bbox = {
            "min_x": world_pos[0] - w / 2.0, "max_x": world_pos[0] + w / 2.0,
            "min_y": world_pos[1] - d / 2.0, "max_y": world_pos[1] + d / 2.0,
            "min_z": world_pos[2], "max_z": world_pos[2] + h,
            "width": w, "depth": d, "height": h,
            "volume": vol,
        }

        return ResolvedEnergyConversionDevice(
            tag=elem.tag,
            element=elem,
            ifc_class="IfcEnergyConversionDevice",
            position=world_pos,
            rotation=rot,
            dimensions=(w, d, h),
            bounding_box=bbox,
            layer=elem.layer or "mep/energy_conversion",
        )

    def resolve_flow_moving_device(self, elem: IfcFlowMovingDevice) -> ResolvedFlowMovingDevice:
        st_id = elem.placement.storey if elem.placement and elem.placement.storey else (list(self.storeys.keys())[0] if self.storeys else "STOREY-1")
        storey = self.get_storey(st_id)
        st_elev = storey.elevation if storey else 0.0

        if elem.placement and elem.placement.position is not None:
            pos_x, pos_y, pos_z = elem.placement.position
        elif elem.placement and elem.placement.grid:
            gx_val, gy_val = self.get_grid_xy(elem.placement.grid)
            pos_x = gx_val + elem.placement.offset_x
            pos_y = gy_val + elem.placement.offset_y
            pos_z = elem.placement.offset_z
        else:
            pos_x, pos_y, pos_z = (0.0, 0.0, 0.0)

        world_pos = (pos_x, pos_y, st_elev + pos_z)
        rot = elem.placement.rotation if elem.placement and elem.placement.rotation is not None else (0.0, 0.0, 0.0)
        if isinstance(rot, (int, float)):
            rot = (0.0, 0.0, float(rot))
        elif len(rot) == 1:
            rot = (0.0, 0.0, float(rot[0]))

        w = elem.dimensions.width if elem.dimensions else 0.6
        d = elem.dimensions.depth if elem.dimensions and elem.dimensions.depth is not None else w
        h = elem.dimensions.height if elem.dimensions else 0.6
        vol = w * d * h

        bbox = {
            "min_x": world_pos[0] - w / 2.0, "max_x": world_pos[0] + w / 2.0,
            "min_y": world_pos[1] - d / 2.0, "max_y": world_pos[1] + d / 2.0,
            "min_z": world_pos[2], "max_z": world_pos[2] + h,
            "width": w, "depth": d, "height": h,
            "volume": vol,
        }

        return ResolvedFlowMovingDevice(
            tag=elem.tag,
            element=elem,
            ifc_class="IfcFlowMovingDevice",
            position=world_pos,
            rotation=rot,
            dimensions=(w, d, h),
            bounding_box=bbox,
            layer=elem.layer or "mep/flow_moving",
        )

    def resolve_custom_element(
        self, custom: IfcCustomElement
    ) -> ResolvedCustomElement:
        storey = self.get_storey(custom.placement.storey)
        pos_x, pos_y, pos_z = custom.placement.position
        world_pos = (pos_x, pos_y, storey.elevation + pos_z)
        rot = custom.placement.rotation if custom.placement.rotation is not None else (0.0, 0.0, 0.0)

        resolved_solid = None
        if custom.solid:
            if isinstance(custom.solid, SweptDiskSolid):
                world_pts: List[Tuple[float, float, float]] = []
                for pt in custom.solid.directrix:
                    world_pts.append((
                        world_pos[0] + pt[0],
                        world_pos[1] + pt[1],
                        world_pos[2] + pt[2],
                    ))
                tot_length = sum(
                    math.dist(world_pts[i], world_pts[i + 1])
                    for i in range(len(world_pts) - 1)
                )
                xs = [p[0] for p in world_pts]
                ys = [p[1] for p in world_pts]
                zs = [p[2] for p in world_pts]
                r = custom.solid.radius
                min_x, max_x = min(xs) - r, max(xs) + r
                min_y, max_y = min(ys) - r, max(ys) + r
                min_z, max_z = min(zs) - r, max(zs) + r

                c_x = sum(p[0] for p in world_pts) / len(world_pts)
                c_y = sum(p[1] for p in world_pts) / len(world_pts)
                c_z = sum(p[2] for p in world_pts) / len(world_pts)

                bbox = {
                    "min_x": min_x, "max_x": max_x,
                    "min_y": min_y, "max_y": max_y,
                    "min_z": min_z, "max_z": max_z,
                    "width": max_x - min_x,
                    "depth": max_y - min_y,
                    "height": max_z - min_z,
                }

                resolved_solid = ResolvedSweptDisk(
                    tag=custom.tag,
                    directrix=world_pts,
                    radius=custom.solid.radius,
                    inner_radius=custom.solid.inner_radius,
                    length=tot_length,
                    centroid=(c_x, c_y, c_z),
                    bounding_box=bbox,
                )

            elif isinstance(custom.solid, RevolvedAreaSolid):
                ax_pt = (
                    world_pos[0] + custom.solid.axis_point[0],
                    world_pos[1] + custom.solid.axis_point[1],
                    world_pos[2] + custom.solid.axis_point[2],
                )
                axis_dir = custom.solid.axis_direction
                dir_len = math.sqrt(sum(x * x for x in axis_dir))
                u_dir = (axis_dir[0] / dir_len, axis_dir[1] / dir_len, axis_dir[2] / dir_len)

                from debim.qto import compute_profile_geometry
                prof_area, prof_perim, p_width, p_depth = compute_profile_geometry(custom.solid.profile)

                v = (world_pos[0] - ax_pt[0], world_pos[1] - ax_pt[1], world_pos[2] - ax_pt[2])
                cross_x = v[1] * u_dir[2] - v[2] * u_dir[1]
                cross_y = v[2] * u_dir[0] - v[0] * u_dir[2]
                cross_z = v[0] * u_dir[1] - v[1] * u_dir[0]
                dist_to_axis = math.sqrt(cross_x**2 + cross_y**2 + cross_z**2)

                if dist_to_axis < 1e-9 and custom.solid.axis_point != (0.0, 0.0, 0.0):
                    v_ax = (-custom.solid.axis_point[0], -custom.solid.axis_point[1], -custom.solid.axis_point[2])
                    cx = v_ax[1] * u_dir[2] - v_ax[2] * u_dir[1]
                    cy = v_ax[2] * u_dir[0] - v_ax[0] * u_dir[2]
                    cz = v_ax[0] * u_dir[1] - v_ax[1] * u_dir[0]
                    dist_to_axis = math.sqrt(cx**2 + cy**2 + cz**2)

                sweep_r = dist_to_axis + max(p_width, p_depth) / 2.0
                bbox = {
                    "min_x": world_pos[0] - sweep_r,
                    "max_x": world_pos[0] + sweep_r,
                    "min_y": world_pos[1] - sweep_r,
                    "max_y": world_pos[1] + sweep_r,
                    "min_z": world_pos[2] - p_depth / 2.0,
                    "max_z": world_pos[2] + p_depth / 2.0,
                    "width": 2.0 * sweep_r,
                    "depth": 2.0 * sweep_r,
                    "height": max(p_width, p_depth),
                }

                resolved_solid = ResolvedRevolvedArea(
                    tag=custom.tag,
                    profile=custom.solid.profile,
                    axis_point=ax_pt,
                    axis_direction=u_dir,
                    revolution_angle=custom.solid.revolution_angle,
                    centroid=world_pos,
                    bounding_box=bbox,
                    distance_to_axis=dist_to_axis,
                    profile_area=prof_area,
                    profile_perimeter=prof_perim,
                )

        dims = custom.dimensions

        # Auto-synthesize ResolvedSweptDisk for MEP fittings if custom.solid is not explicitly provided
        tag_lower = (custom.tag or "").lower()
        layer_lower = (custom.layer or "").lower()
        is_fitting = (
            "fitting" in layer_lower
            or "fitting" in tag_lower
            or any(kw in tag_lower for kw in ["elbow", "tee", "transition", "bend", "reducer", "cross", "junction"])
        )

        if resolved_solid is None and is_fitting and dims is not None:
            w = float(dims.width)
            d = float(dims.depth if dims.depth is not None else w)
            h = float(dims.height)
            r = max(min(w, d, h) / 2.0, 0.005)

            bbox = {
                "min_x": world_pos[0] - w / 2.0,
                "max_x": world_pos[0] + w / 2.0,
                "min_y": world_pos[1] - d / 2.0,
                "max_y": world_pos[1] + d / 2.0,
                "min_z": world_pos[2] - h / 2.0,
                "max_z": world_pos[2] + h / 2.0,
                "width": w,
                "depth": d,
                "height": h,
            }

            p0 = (world_pos[0] - w / 2.0 + r, world_pos[1] - d / 2.0 + r, world_pos[2] - h / 2.0 + r)
            p1 = (world_pos[0], world_pos[1], world_pos[2])
            p2 = (world_pos[0] + w / 2.0 - r, world_pos[1] + d / 2.0 - r, world_pos[2] + h / 2.0 - r)
            world_pts = [p0, p1, p2]
            tot_len = math.dist(p0, p1) + math.dist(p1, p2)

            resolved_solid = ResolvedSweptDisk(
                tag=custom.tag,
                directrix=world_pts,
                radius=r,
                inner_radius=round(r * 0.8, 4),
                length=tot_len,
                centroid=world_pos,
                bounding_box=bbox,
            )

        if dims is None and resolved_solid is not None:
            dims = Dimensions(
                width=resolved_solid.bounding_box["width"],
                depth=resolved_solid.bounding_box["depth"],
                height=resolved_solid.bounding_box["height"],
            )

        return ResolvedCustomElement(
            tag=custom.tag,
            element=custom,
            position=world_pos,
            rotation=rot,
            dimensions=dims,
            resolved_solid=resolved_solid,
            layer=derive_default_layer(custom),
        )

    def resolve_footing(self, footing: IfcFooting) -> ResolvedFooting:
        gx, gy, pos_z = self._resolve_point_xy_z(footing.placement.grid, footing.placement.position)
        off_x = footing.placement.offset_x or 0.0
        off_y = footing.placement.offset_y or 0.0
        gx += off_x
        gy += off_y
        storey = self.get_storey(footing.placement.storey)
        z = storey.elevation + footing.placement.offset_z + pos_z

        resolved_piles: List[ResolvedPile] = []
        if footing.piles and footing.piles.count > 0:
            p_count = footing.piles.count
            p_len = footing.piles.length
            p_prof = footing.piles.profile
            p_dim = p_prof.dimension if p_prof else 0.15
            p_shape = p_prof.shape if p_prof else "HEXAGONAL"
            p_mat = footing.piles.material or footing.material

            # Determine pile positions relative to footing center
            # Spacing between piles (default: 3 * dimension or 0.6m if not specified)
            spacing = footing.piles.spacing if footing.piles.spacing else max(0.50, p_dim * 3.0)
            half_s = spacing / 2.0

            offsets: List[Tuple[float, float]] = []
            if p_count == 1:
                offsets = [(0.0, 0.0)]
            elif p_count == 2:
                offsets = [(0.0, -half_s), (0.0, half_s)]
            elif p_count == 3:
                # Triangular arrangement
                r = spacing / math.sqrt(3.0)
                offsets = [
                    (0.0, r),
                    (-spacing / 2.0, -r / 2.0),
                    (spacing / 2.0, -r / 2.0),
                ]
            elif p_count == 4:
                # 2x2 grid
                offsets = [
                    (-half_s, -half_s),
                    (half_s, -half_s),
                    (-half_s, half_s),
                    (half_s, half_s),
                ]
            elif p_count == 5:
                # 4 corners + 1 center
                offsets = [
                    (-half_s, -half_s),
                    (half_s, -half_s),
                    (-half_s, half_s),
                    (half_s, half_s),
                    (0.0, 0.0),
                ]
            elif p_count == 6:
                # 2 rows of 3
                offsets = [
                    (-half_s, -spacing),
                    (-half_s, 0.0),
                    (-half_s, spacing),
                    (half_s, -spacing),
                    (half_s, 0.0),
                    (half_s, spacing),
                ]
            else:
                # General circular / grid distribution fallback
                for i in range(p_count):
                    angle = 2.0 * math.pi * i / p_count
                    radius = spacing * 0.75
                    offsets.append((radius * math.cos(angle), radius * math.sin(angle)))

            # Piles start directly beneath the bottom face of the footing cap (z)
            for idx, (ox, oy) in enumerate(offsets):
                resolved_piles.append(
                    ResolvedPile(
                        tag=f"{footing.tag}-P{idx + 1}",
                        position=(gx + ox, gy + oy, z),
                        length=p_len,
                        dimension=p_dim,
                        shape=p_shape,
                        material=p_mat,
                    )
                )

        return ResolvedFooting(
            tag=footing.tag,
            element=footing,
            position=(gx, gy, z),
            width=footing.profile.width,
            depth=footing.profile.depth,
            thickness=footing.profile.thickness,
            piles=resolved_piles,
            layer=derive_default_layer(footing),
        )

    def resolve_slab(self, slab: IfcSlab) -> ResolvedSlab:
        storey = self.get_storey(slab.placement.storey)
        elev_off = (getattr(slab, "elevation_offset", 0.0) or 0.0) + (getattr(slab.placement, "elevation_offset", 0.0) or 0.0)
        z = storey.elevation + slab.placement.offset_z + elev_off

        # Resolve polygon vertices in 2D and 3D
        poly_3d: List[Tuple[float, float, float]] = []
        pts_2d: List[Tuple[float, float]] = []
        for grid_pt in slab.placement.boundary:
            x, y = self.get_grid_xy(grid_pt)
            pts_2d.append((x, y))

        offset_val = getattr(slab.placement, "boundary_offset", None)
        if offset_val is not None and len(pts_2d) >= 3:
            if isinstance(offset_val, (int, float)):
                pts_2d = polygon_inset(pts_2d, -float(offset_val))
            elif isinstance(offset_val, dict):
                dist = float(offset_val.get("offset", offset_val.get("distance", 0.0)))
                if abs(dist) > 1e-5:
                    pts_2d = polygon_inset(pts_2d, -dist)

        poly_3d = [(pt[0], pt[1], z) for pt in pts_2d]

        # Calculate polygon area using Shoelace formula
        n = len(pts_2d)
        area = 0.0
        if n >= 3:
            for i in range(n):
                j = (i + 1) % n
                area += pts_2d[i][0] * pts_2d[j][1]
                area -= pts_2d[j][0] * pts_2d[i][1]
            area = abs(area) / 2.0

        # Calculate centroid center
        if n > 0:
            cx = sum(p[0] for p in pts_2d) / n
            cy = sum(p[1] for p in pts_2d) / n
        else:
            cx, cy = 0.0, 0.0

        # Resolve voids and openings if present
        resolved_voids_3d: List[List[Tuple[float, float, float]]] = []
        voids_area_total = 0.0
        if getattr(slab.placement, "voids", None):
            for vloop in slab.placement.voids:
                vpts_2d: List[Tuple[float, float]] = []
                vpts_3d: List[Tuple[float, float, float]] = []
                for grid_pt in vloop:
                    vx, vy = self.get_grid_xy(grid_pt)
                    vpts_2d.append((vx, vy))
                    vpts_3d.append((vx, vy, z))
                nv = len(vpts_2d)
                if nv >= 3:
                    va = 0.0
                    for i in range(nv):
                        j = (i + 1) % nv
                        va += vpts_2d[i][0] * vpts_2d[j][1]
                        va -= vpts_2d[j][0] * vpts_2d[i][1]
                    voids_area_total += abs(va) / 2.0
                    resolved_voids_3d.append(vpts_3d)

        if getattr(slab.placement, "openings", None):
            for op in slab.placement.openings:
                if op.boundary:
                    vpts_2d = []
                    vpts_3d = []
                    for grid_pt in op.boundary:
                        vx, vy = self.get_grid_xy(grid_pt)
                        vpts_2d.append((vx, vy))
                        vpts_3d.append((vx, vy, z))
                    nv = len(vpts_2d)
                    if nv >= 3:
                        va = 0.0
                        for i in range(nv):
                            j = (i + 1) % nv
                            va += vpts_2d[i][0] * vpts_2d[j][1]
                            va -= vpts_2d[j][0] * vpts_2d[i][1]
                        voids_area_total += abs(va) / 2.0
                        resolved_voids_3d.append(vpts_3d)
                elif op.grid and op.width is not None and op.length is not None and op.width > 0 and op.length > 0:
                    gx, gy = self.get_grid_xy(op.grid)
                    ox = gx + op.offset_x
                    oy = gy + op.offset_y
                    w = op.width
                    l = op.length
                    rect_3d = [
                        (ox, oy, z),
                        (ox + w, oy, z),
                        (ox + w, oy + l, z),
                        (ox, oy + l, z),
                    ]
                    voids_area_total += w * l
                    resolved_voids_3d.append(rect_3d)

        net_area = max(0.0, area - voids_area_total)

        return ResolvedSlab(
            tag=slab.tag,
            element=slab,
            polygon=poly_3d,
            thickness=slab.thickness,
            area=net_area,
            center=(cx, cy, z),
            layer=derive_default_layer(slab),
            voids=resolved_voids_3d,
        )

    def resolve_space(self, space: Any) -> ResolvedSpace:
        storey = self.get_storey(space.placement.storey)
        z = storey.elevation + getattr(space.placement, "offset_z", 0.0)

        poly_3d: List[Tuple[float, float, float]] = []
        pts_2d: List[Tuple[float, float]] = []

        if getattr(space.placement, "boundary_points", None):
            for pt in space.placement.boundary_points:
                pts_2d.append((float(pt[0]), float(pt[1])))
                poly_3d.append((float(pt[0]), float(pt[1]), z))
        elif getattr(space.placement, "boundary", None):
            for grid_pt in space.placement.boundary:
                x, y = self.get_grid_xy(grid_pt)
                pts_2d.append((x, y))
                poly_3d.append((x, y, z))

        # Check for inset / boundary_offset
        inset_val = getattr(space.placement, "inset", None) or getattr(space.placement, "boundary_offset", None)
        if inset_val and len(pts_2d) >= 3:
            offset_dist = float(inset_val)
            pts_2d = polygon_inset(pts_2d, offset_dist)
            poly_3d = [(p[0], p[1], z) for p in pts_2d]

        # Calculate polygon area (Shoelace) and perimeter
        area = shoelace_area(pts_2d)
        perimeter = polygon_perimeter(pts_2d)

        if pts_2d:
            cx = sum(p[0] for p in pts_2d) / len(pts_2d)
            cy = sum(p[1] for p in pts_2d) / len(pts_2d)
        else:
            cx, cy = 0.0, 0.0

        height = float(space.height) if getattr(space, "height", None) else float(storey.height)
        air_volume = area * height

        fl_mat = getattr(space, "floor_material", None)
        fl_thick = float(getattr(space, "floor_thickness", 0.0) or 0.0)
        drop_elev = float(getattr(space, "drop_elevation", 0.0) or 0.0)
        fl_area = area
        fl_vol = fl_area * fl_thick

        raw_contains = getattr(space, "contains", None) or []
        contained_items_list: List[Dict[str, Any]] = []
        total_item_footprint = 0.0

        for vref in raw_contains:
            ref_id = vref.ref if hasattr(vref, "ref") else str(vref)
            cnt = getattr(vref, "count", 1)
            v_obj = self.manifest.get_variable(ref_id)
            if v_obj:
                fp = v_obj.get_envelope_footprint()
                item_tot_area = fp["total_area"] * cnt
                total_item_footprint += item_tot_area
                contained_items_list.append({
                    "ref": ref_id,
                    "count": cnt,
                    "variable": v_obj,
                    "footprint": fp,
                    "item_total_area": item_tot_area,
                })

        required_net_area = total_item_footprint * 1.30

        return ResolvedSpace(
            tag=space.tag,
            element=space,
            name=getattr(space, "name", None) or space.tag,
            long_name=getattr(space, "long_name", None),
            room_number=getattr(space, "room_number", None),
            polygon=poly_3d,
            height=height,
            net_floor_area=area,
            perimeter=perimeter,
            air_volume=air_volume,
            floor_material=fl_mat,
            floor_thickness=fl_thick,
            drop_elevation=drop_elev,
            floor_finish_area=fl_area,
            floor_finish_volume=fl_vol,
            contains=raw_contains,
            contained_items=contained_items_list,
            contained_items_footprint=total_item_footprint,
            required_net_area=required_net_area,
            design_spec=getattr(space, "design_spec", None),
            center=(cx, cy, z),
            layer=getattr(space, "layer", None) or "architecture/spaces",
        )

    def resolve_covering(self, covering: IfcCovering) -> ResolvedCovering:
        storey = self.get_storey(covering.placement.storey)
        z = storey.elevation + covering.placement.offset_z

        poly_3d: List[Tuple[float, float, float]] = []
        pts_2d: List[Tuple[float, float]] = []
        area = 0.0
        perimeter = 0.0

        if getattr(covering.placement, "boundary_points", None) or covering.placement.boundary:
            if getattr(covering.placement, "boundary_points", None):
                pts_2d = [(float(pt[0]), float(pt[1])) for pt in covering.placement.boundary_points]
            else:
                for grid_pt in covering.placement.boundary:
                    x, y = self.get_grid_xy(grid_pt)
                    pts_2d.append((x, y))

            # Perform polygon offset or slab clipping using geometry2d if requested or needed
            offset_dist = getattr(covering.placement, "boundary_offset", None)
            clip_to_slab = getattr(covering.placement, "clip_to_slab", False)

            if len(pts_2d) >= 3:
                # Apply clip to slab boundary on same storey if specified
                if clip_to_slab:
                    for elem in self.manifest.elements:
                        if isinstance(elem, IfcSlab) and elem.placement.storey == covering.placement.storey:
                            slab_pts = [self.get_grid_xy(pt) for pt in elem.placement.boundary]
                            if len(slab_pts) >= 3:
                                pts_2d = [pt for pt in pts_2d if point_in_polygon(pt, slab_pts)] or pts_2d
                                break

                # Apply boundary offset if specified (e.g. -0.05m clearance)
                if offset_dist is not None and abs(offset_dist) > 1e-5:
                    pts_2d = polygon_inset(pts_2d, -offset_dist)

            poly_3d = [(x, y, z) for x, y in pts_2d]

            calc_area = shoelace_area(pts_2d)
            calc_perimeter = polygon_perimeter(pts_2d)

            signed_a = signed_shoelace_area(pts_2d)
            if covering.covering_type == "CEILING" and signed_a > 0:
                pts_2d.reverse()
                poly_3d.reverse()
            
            area = covering.placement.area if covering.placement.area is not None else calc_area
            perimeter = covering.placement.length if covering.placement.length is not None else calc_perimeter
        elif covering.placement.area is not None:
            area = covering.placement.area
            perimeter = covering.placement.length or (4.0 * math.sqrt(area) if area > 0 else 0.0)

        if covering.placement.length is not None:
            perimeter = covering.placement.length

        if pts_2d:
            cx = sum(p[0] for p in pts_2d) / len(pts_2d)
            cy = sum(p[1] for p in pts_2d) / len(pts_2d)
        else:
            all_x = list(self.axes_x.values())
            all_y = list(self.axes_y.values())
            cx = (min(all_x) + max(all_x)) / 2.0 if all_x else 0.0
            cy = (min(all_y) + max(all_y)) / 2.0 if all_y else 0.0

        return ResolvedCovering(
            tag=covering.tag,
            element=covering,
            covering_type=covering.covering_type,
            polygon=poly_3d,
            thickness=covering.thickness,
            area=area,
            perimeter=perimeter,
            center=(cx, cy, z),
            layer=derive_default_layer(covering),
        )

    def resolve_stair_flight(self, flight: IfcStairFlight) -> ResolvedStairFlight:
        from_st = self.get_storey(flight.placement.from_storey)
        to_st = self.get_storey(flight.placement.to_storey)

        z_bottom = from_st.elevation + flight.placement.offset_z
        z_top = to_st.elevation
        rise_height = z_top - z_bottom

        gx, gy = self.get_grid_xy(flight.placement.grid_anchor)
        base_x = gx + flight.placement.offset_x
        base_y = gy + flight.placement.offset_y

        w = flight.flight_width
        waist_t = flight.waist_thickness

        riser = flight.riser_height
        tread = flight.tread_length

        n_risers = flight.number_of_risers or max(1, int(round(rise_height / riser)))
        run_length = (n_risers - 1) * tread if flight.number_of_treads is None else flight.number_of_treads * tread
        if run_length == 0:
            run_length = n_risers * tread

        actual_riser = rise_height / n_risers
        slope_length = math.hypot(run_length, rise_height)

        orient = flight.placement.orientation
        if orient == "+Y":
            p_start = (base_x, base_y, z_bottom)
            p_end = (base_x, base_y + run_length, z_top)
        elif orient == "-Y":
            p_start = (base_x, base_y, z_bottom)
            p_end = (base_x, base_y - run_length, z_top)
        elif orient == "-X":
            p_start = (base_x, base_y, z_bottom)
            p_end = (base_x - run_length, base_y, z_top)
        else:  # +X
            p_start = (base_x, base_y, z_bottom)
            p_end = (base_x + run_length, base_y, z_top)

        dx = p_end[0] - p_start[0]
        dy = p_end[1] - p_start[1]
        dz = p_end[2] - p_start[2]
        dir_3d = (dx / slope_length, dy / slope_length, dz / slope_length) if slope_length > 0 else (1.0, 0.0, 0.0)

        f_steps: List[ResolvedStairStep] = []
        for i in range(n_risers):
            if orient == "+Y":
                scx = base_x + w / 2.0
                scy = base_y + i * tread + tread / 2.0
            elif orient == "-Y":
                scx = base_x + w / 2.0
                scy = base_y - (i * tread + tread / 2.0)
            elif orient == "-X":
                scx = base_x - (i * tread + tread / 2.0)
                scy = base_y + w / 2.0
            else:  # +X
                scx = base_x + i * tread + tread / 2.0
                scy = base_y + w / 2.0
            scz = z_bottom + i * actual_riser + actual_riser / 2.0

            step = ResolvedStairStep(
                step_index=i + 1,
                flight_tag=flight.tag,
                position=(scx, scy, scz),
                width=w,
                tread=tread,
                riser=actual_riser,
            )
            f_steps.append(step)

        return ResolvedStairFlight(
            tag=flight.tag,
            start_point=p_start,
            end_point=p_end,
            width=w,
            waist_thickness=waist_t,
            run_length=run_length,
            rise_height=rise_height,
            slope_length=slope_length,
            n_risers=n_risers,
            tread=tread,
            riser=actual_riser,
            steps=f_steps,
            element=flight,
            layer=derive_default_layer(flight),
            direction_vector_3d=dir_3d,
        )

    def resolve_ramp(self, ramp: IfcRamp) -> ResolvedRamp:
        x1, y1 = self.get_grid_xy(ramp.placement.from_grid)
        x2, y2 = self.get_grid_xy(ramp.placement.to_grid)
        from_st = self.get_storey(ramp.placement.storey)
        to_st = self.get_storey(ramp.placement.to_storey) if ramp.placement.to_storey else from_st

        z1 = from_st.elevation + ramp.placement.offset_z
        to_off_z = ramp.placement.to_offset_z if ramp.placement.to_offset_z is not None else ramp.placement.offset_z
        z2 = to_st.elevation + to_off_z

        dx = x2 - x1
        dy = y2 - y1
        dz = z2 - z1
        run_length_calc = math.hypot(dx, dy)

        if abs(dz) < 1e-4 and ramp.slope_percentage > 0 and run_length_calc > 0:
            dz = run_length_calc * (ramp.slope_percentage / 100.0)
            z2 = z1 + dz

        start_point = (x1, y1, z1)
        end_point = (x2, y2, z2)

        rise_height = dz
        run_length = ramp.ramp_length if ramp.ramp_length is not None else run_length_calc
        slope_length = math.sqrt(run_length_calc * run_length_calc + rise_height * rise_height)
        slope_pct = (abs(rise_height) / run_length_calc * 100.0) if run_length_calc > 0 else ramp.slope_percentage

        if slope_length > 0:
            dir_3d = (dx / slope_length, dy / slope_length, dz / slope_length)
            pitch_angle = math.asin(dz / slope_length)
            yaw_angle = math.atan2(dy, dx)
        else:
            dir_3d = (1.0, 0.0, 0.0)
            pitch_angle = 0.0
            yaw_angle = 0.0

        w = ramp.ramp_width
        t = ramp.slab_thickness
        conc_vol = w * slope_length * t
        formwork = (w * slope_length) + (2.0 * slope_length * t)

        waypoints = [start_point, end_point]

        return ResolvedRamp(
            tag=ramp.tag,
            element=ramp,
            start_point=start_point,
            end_point=end_point,
            width=w,
            slab_thickness=t,
            run_length=run_length_calc,
            rise_height=rise_height,
            slope_length=slope_length,
            slope_percentage=slope_pct,
            direction_vector_3d=dir_3d,
            pitch_angle=pitch_angle,
            yaw_angle=yaw_angle,
            waypoints=waypoints,
            landing_length=ramp.landing_length,
            concrete_volume=conc_vol,
            formwork_area=formwork,
            layer=derive_default_layer(ramp),
        )

    def resolve_railing(self, railing: IfcRailing) -> ResolvedRailing:
        z_base = self.get_storey(railing.placement.storey).elevation

        waypoints: List[Tuple[float, float, float]] = []

        if railing.placement.path and len(railing.placement.path) >= 2:
            for pt in railing.placement.path:
                if pt.x is not None and pt.y is not None:
                    x = float(pt.x)
                    y = float(pt.y)
                    z = float(pt.z) if pt.z is not None else (z_base + pt.offset_z)
                elif pt.grid:
                    gx, gy = pt.grid
                    x = self._resolve_grid_coord(gx, is_x=True) + pt.offset_x
                    y = self._resolve_grid_coord(gy, is_x=False) + pt.offset_y
                    z = z_base + pt.offset_z
                else:
                    x, y, z = (0.0, 0.0, z_base + pt.offset_z)
                waypoints.append((x, y, z))
        else:
            gx1, gy1 = railing.placement.from_grid or ("1", "A")
            gx2, gy2 = railing.placement.to_grid or ("1", "A")
            fo = railing.placement.from_offset
            to = railing.placement.to_offset
            p1 = (
                self._resolve_grid_coord(gx1, is_x=True) + fo[0],
                self._resolve_grid_coord(gy1, is_x=False) + fo[1],
                z_base + fo[2],
            )
            p2 = (
                self._resolve_grid_coord(gx2, is_x=True) + to[0],
                self._resolve_grid_coord(gy2, is_x=False) + to[1],
                z_base + to[2],
            )
            waypoints = [p1, p2]

        rh = railing.height
        post_sp = railing.post_spacing if railing.post_spacing > 0 else 1.50

        posts: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
        rails: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []

        total_path_len = 0.0
        for i in range(len(waypoints) - 1):
            wp1 = waypoints[i]
            wp2 = waypoints[i + 1]
            seg_len = math.dist(wp1, wp2)
            total_path_len += seg_len

            r_start = (wp1[0], wp1[1], wp1[2] + rh)
            r_end = (wp2[0], wp2[1], wp2[2] + rh)
            rails.append((r_start, r_end))

            n_posts = max(1, int(round(seg_len / post_sp)))
            for k in range(n_posts if i < len(waypoints) - 2 else n_posts + 1):
                t_val = k / float(n_posts) if n_posts > 0 else 0.0
                px = wp1[0] + t_val * (wp2[0] - wp1[0])
                py = wp1[1] + t_val * (wp2[1] - wp1[1])
                pz = wp1[2] + t_val * (wp2[2] - wp1[2])
                p_base = (px, py, pz)
                p_top = (px, py, pz + rh)
                posts.append((p_base, p_top))

        return ResolvedRailing(
            tag=railing.tag,
            element=railing,
            predefined_type=railing.predefined_type,
            height=rh,
            post_spacing=post_sp,
            waypoints=waypoints,
            posts=posts,
            rails=rails,
            total_length=total_path_len,
            post_count=len(posts),
            post_asset=railing.post_asset,
            post_scale=railing.post_scale,
            infill_type=railing.infill_type,
            layer=derive_default_layer(railing),
        )

    def resolve_stair(self, stair: IfcStair) -> ResolvedStair:
        from_st = self.get_storey(stair.placement.from_storey)
        to_st = self.get_storey(stair.placement.to_storey)

        z_bottom = from_st.elevation + stair.placement.offset_z
        to_off_z = getattr(stair.placement, "to_offset_z", 0.0) or 0.0
        z_top = to_st.elevation + to_off_z
        total_height = z_top - z_bottom

        gx, gy, pos_z = self._resolve_point_xy_z(
            stair.placement.grid_anchor or stair.placement.grid,
            stair.placement.position,
        )
        z_bottom += pos_z
        total_height = z_top - z_bottom
        base_x = gx + stair.placement.offset_x
        base_y = gy + stair.placement.offset_y

        w = stair.width
        waist_t = stair.waist_thickness or 0.15

        # Steps config
        riser = stair.riser_height or (stair.steps.riser if stair.steps else 0.1875)
        tread = stair.tread_depth or (stair.steps.tread if stair.steps else 0.25)

        flights: List[ResolvedStairFlight] = []
        all_steps: List[ResolvedStairStep] = []
        stringers: List[ResolvedStairStringer] = []
        railing_segments: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []

        tot_conc_vol = 0.0
        tot_formwork = 0.0

        if stair.stair_type == "DOG_LEG":
            # Dog-leg U-shape stair with mid-landing
            eff_landing_elev = stair.landing_elevation if stair.landing_elevation is not None else (stair.landing.elevation if stair.landing else None)
            n_total_risers = max(2, int(round(total_height / riser)))

            if stair.flight_steps and len(stair.flight_steps) >= 2:
                n_risers_1 = max(1, int(stair.flight_steps[0]))
                n_risers_2 = max(1, int(stair.flight_steps[1]))
                if eff_landing_elev is not None:
                    landing_elev = eff_landing_elev
                    rise_1 = landing_elev
                    rise_2 = total_height - landing_elev
                else:
                    landing_elev = total_height * (n_risers_1 / (n_risers_1 + n_risers_2))
                    rise_1 = landing_elev
                    rise_2 = total_height - landing_elev
                actual_riser_1 = rise_1 / n_risers_1
                actual_riser_2 = rise_2 / n_risers_2
            elif eff_landing_elev is not None:
                landing_elev = eff_landing_elev
                rise_1 = landing_elev
                rise_2 = total_height - landing_elev
                n_risers_1 = max(1, int(round(rise_1 / riser)))
                n_risers_2 = max(1, int(round(rise_2 / riser)))
                actual_riser_1 = rise_1 / n_risers_1
                actual_riser_2 = rise_2 / n_risers_2
            else:
                n_risers_1 = math.ceil(n_total_risers / 2.0)
                n_risers_2 = n_total_risers - n_risers_1
                actual_riser = total_height / n_total_risers
                rise_1 = actual_riser * n_risers_1
                rise_2 = total_height - rise_1
                actual_riser_1 = actual_riser
                actual_riser_2 = actual_riser
                landing_elev = rise_1

            landing_depth = stair.landing_depth or (stair.landing.depth if stair.landing else 1.00)
            landing_t = stair.landing.thickness if (stair.landing and stair.landing.thickness) else waist_t

            z_mid = z_bottom + landing_elev

            run_1 = (n_risers_1 - 1) * tread if n_risers_1 > 1 else tread
            run_2 = (n_risers_2 - 1) * tread if n_risers_2 > 1 else tread

            slope_1 = math.hypot(run_1, rise_1)
            slope_2 = math.hypot(run_2, rise_2)

            orient = stair.placement.orientation
            # Flight 1: Bottom to Landing
            if orient == "+Y":
                p1_start = (base_x, base_y, z_bottom)
                p1_end = (base_x, base_y + run_1, z_mid)
                p2_start = (base_x + w, base_y + run_1, z_mid)
                p2_end = (base_x + w, base_y + run_1 - run_2, z_top)
                landing_poly = [
                    (base_x, base_y + run_1, z_mid),
                    (base_x + 2 * w, base_y + run_1, z_mid),
                    (base_x + 2 * w, base_y + run_1 + landing_depth, z_mid),
                    (base_x, base_y + run_1 + landing_depth, z_mid),
                ]

                # Step boxes generation for Flight 1 (+Y direction)
                f1_steps: List[ResolvedStairStep] = []
                for i in range(n_risers_1):
                    scx = base_x + w / 2.0
                    scy = base_y + i * tread + tread / 2.0
                    scz = z_bottom + i * actual_riser_1 + actual_riser_1 / 2.0
                    step = ResolvedStairStep(
                        step_index=i + 1,
                        flight_tag=f"{stair.tag}-F1",
                        position=(scx, scy, scz),
                        width=w,
                        tread=tread,
                        riser=actual_riser_1,
                    )
                    f1_steps.append(step)
                    all_steps.append(step)

                # Step boxes generation for Flight 2 (-Y direction)
                f2_steps: List[ResolvedStairStep] = []
                for j in range(n_risers_2):
                    scx = (base_x + w) + w / 2.0
                    scy = (base_y + run_1) - j * tread - tread / 2.0
                    scz = z_mid + j * actual_riser_2 + actual_riser_2 / 2.0
                    step = ResolvedStairStep(
                        step_index=n_risers_1 + j + 1,
                        flight_tag=f"{stair.tag}-F2",
                        position=(scx, scy, scz),
                        width=w,
                        tread=tread,
                        riser=actual_riser_2,
                    )
                    f2_steps.append(step)
                    all_steps.append(step)

                # Railing path
                rh = stair.railing.height if stair.railing else 0.90
                railing_segments.append((
                    (base_x + w, base_y, z_bottom + rh),
                    (base_x + w, base_y + run_1, z_mid + rh),
                ))
                railing_segments.append((
                    (base_x + w, base_y + run_1, z_mid + rh),
                    (base_x + w, base_y + run_1 - run_2, z_top + rh),
                ))

            elif orient == "-Y":
                p1_start = (base_x, base_y, z_bottom)
                p1_end = (base_x, base_y - run_1, z_mid)
                p2_start = (base_x + w, base_y - run_1, z_mid)
                p2_end = (base_x + w, base_y - run_1 + run_2, z_top)
                landing_poly = [
                    (base_x, base_y - run_1, z_mid),
                    (base_x + 2 * w, base_y - run_1, z_mid),
                    (base_x + 2 * w, base_y - run_1 - landing_depth, z_mid),
                    (base_x, base_y - run_1 - landing_depth, z_mid),
                ]

                f1_steps = []
                for i in range(n_risers_1):
                    scx = base_x + w / 2.0
                    scy = base_y - (i * tread + tread / 2.0)
                    scz = z_bottom + i * actual_riser_1 + actual_riser_1 / 2.0
                    step = ResolvedStairStep(
                        step_index=i + 1,
                        flight_tag=f"{stair.tag}-F1",
                        position=(scx, scy, scz),
                        width=w,
                        tread=tread,
                        riser=actual_riser_1,
                    )
                    f1_steps.append(step)
                    all_steps.append(step)

                f2_steps = []
                for j in range(n_risers_2):
                    scx = (base_x + w) + w / 2.0
                    scy = (base_y - run_1) + j * tread + tread / 2.0
                    scz = z_mid + j * actual_riser_2 + actual_riser_2 / 2.0
                    step = ResolvedStairStep(
                        step_index=n_risers_1 + j + 1,
                        flight_tag=f"{stair.tag}-F2",
                        position=(scx, scy, scz),
                        width=w,
                        tread=tread,
                        riser=actual_riser_2,
                    )
                    f2_steps.append(step)
                    all_steps.append(step)

                rh = stair.railing.height if stair.railing else 0.90
                railing_segments.append((
                    (base_x + w, base_y, z_bottom + rh),
                    (base_x + w, base_y - run_1, z_mid + rh),
                ))
                railing_segments.append((
                    (base_x + w, base_y - run_1, z_mid + rh),
                    (base_x + w, base_y - run_1 + run_2, z_top + rh),
                ))

            elif orient == "-X":
                p1_start = (base_x, base_y, z_bottom)
                p1_end = (base_x - run_1, base_y, z_mid)
                p2_start = (base_x - run_1, base_y + w, z_mid)
                p2_end = (base_x - run_1 + run_2, base_y + w, z_top)
                landing_poly = [
                    (base_x - run_1, base_y, z_mid),
                    (base_x - run_1 - landing_depth, base_y, z_mid),
                    (base_x - run_1 - landing_depth, base_y + 2 * w, z_mid),
                    (base_x - run_1, base_y + 2 * w, z_mid),
                ]

                f1_steps = []
                for i in range(n_risers_1):
                    scx = base_x - (i * tread + tread / 2.0)
                    scy = base_y + w / 2.0
                    scz = z_bottom + i * actual_riser_1 + actual_riser_1 / 2.0
                    step = ResolvedStairStep(
                        step_index=i + 1,
                        flight_tag=f"{stair.tag}-F1",
                        position=(scx, scy, scz),
                        width=w,
                        tread=tread,
                        riser=actual_riser_1,
                    )
                    f1_steps.append(step)
                    all_steps.append(step)

                f2_steps = []
                for j in range(n_risers_2):
                    scx = (base_x - run_1) + j * tread + tread / 2.0
                    scy = (base_y + w) + w / 2.0
                    scz = z_mid + j * actual_riser_2 + actual_riser_2 / 2.0
                    step = ResolvedStairStep(
                        step_index=n_risers_1 + j + 1,
                        flight_tag=f"{stair.tag}-F2",
                        position=(scx, scy, scz),
                        width=w,
                        tread=tread,
                        riser=actual_riser_2,
                    )
                    f2_steps.append(step)
                    all_steps.append(step)

                rh = stair.railing.height if stair.railing else 0.90
                railing_segments.append((
                    (base_x, base_y + w, z_bottom + rh),
                    (base_x - run_1, base_y + w, z_mid + rh),
                ))
                railing_segments.append((
                    (base_x - run_1, base_y + w, z_mid + rh),
                    (base_x - run_1 + run_2, base_y + w, z_top + rh),
                ))

            else:  # "+X" default
                p1_start = (base_x, base_y, z_bottom)
                p1_end = (base_x + run_1, base_y, z_mid)
                p2_start = (base_x + run_1, base_y + w, z_mid)
                p2_end = (base_x + run_1 - run_2, base_y + w, z_top)
                landing_poly = [
                    (base_x + run_1, base_y, z_mid),
                    (base_x + run_1 + landing_depth, base_y, z_mid),
                    (base_x + run_1 + landing_depth, base_y + 2 * w, z_mid),
                    (base_x + run_1, base_y + 2 * w, z_mid),
                ]

                f1_steps = []
                for i in range(n_risers_1):
                    scx = base_x + i * tread + tread / 2.0
                    scy = base_y + w / 2.0
                    scz = z_bottom + i * actual_riser_1 + actual_riser_1 / 2.0
                    step = ResolvedStairStep(
                        step_index=i + 1,
                        flight_tag=f"{stair.tag}-F1",
                        position=(scx, scy, scz),
                        width=w,
                        tread=tread,
                        riser=actual_riser_1,
                    )
                    f1_steps.append(step)
                    all_steps.append(step)

                f2_steps = []
                for j in range(n_risers_2):
                    scx = (base_x + run_1) - j * tread - tread / 2.0
                    scy = (base_y + w) + w / 2.0
                    scz = z_mid + j * actual_riser_2 + actual_riser_2 / 2.0
                    step = ResolvedStairStep(
                        step_index=n_risers_1 + j + 1,
                        flight_tag=f"{stair.tag}-F2",
                        position=(scx, scy, scz),
                        width=w,
                        tread=tread,
                        riser=actual_riser_2,
                    )
                    f2_steps.append(step)
                    all_steps.append(step)

                rh = stair.railing.height if stair.railing else 0.90
                railing_segments.append((
                    (base_x, base_y + w, z_bottom + rh),
                    (base_x + run_1, base_y + w, z_mid + rh),
                ))
                railing_segments.append((
                    (base_x + run_1, base_y + w, z_mid + rh),
                    (base_x + run_1 - run_2, base_y + w, z_top + rh),
                ))

            # Stringers (แม่บันได) - Centerline and end-profile corners
            st_mat = (stair.stringer.material if stair.stringer else None) or stair.material
            st_w = stair.stringer.width if stair.stringer else w
            st_d = stair.stringer.depth if stair.stringer else waist_t

            # F1 Stringer: under Flight 1
            if stair.placement.orientation == "+Y":
                s1_start = (base_x + w / 2.0, base_y, z_bottom - st_d / 2.0)
                s1_end = (base_x + w / 2.0, base_y + run_1, z_mid - st_d / 2.0)
                s1_start_corners = [
                    (base_x + (w - st_w) / 2.0, base_y, z_bottom - st_d),
                    (base_x + (w + st_w) / 2.0, base_y, z_bottom - st_d),
                    (base_x + (w + st_w) / 2.0, base_y, z_bottom),
                    (base_x + (w - st_w) / 2.0, base_y, z_bottom),
                ]
                s1_end_corners = [
                    (base_x + (w - st_w) / 2.0, base_y + run_1, z_mid - st_d),
                    (base_x + (w + st_w) / 2.0, base_y + run_1, z_mid - st_d),
                    (base_x + (w + st_w) / 2.0, base_y + run_1, z_mid),
                    (base_x + (w - st_w) / 2.0, base_y + run_1, z_mid),
                ]
                # F2 Stringer: under Flight 2
                s2_start = (base_x + w + w / 2.0, base_y + run_1, z_mid - st_d / 2.0)
                s2_end = (base_x + w + w / 2.0, base_y + run_1 - run_2, z_top - st_d / 2.0)
                s2_start_corners = [
                    (base_x + w + (w - st_w) / 2.0, base_y + run_1, z_mid - st_d),
                    (base_x + w + (w + st_w) / 2.0, base_y + run_1, z_mid - st_d),
                    (base_x + w + (w + st_w) / 2.0, base_y + run_1, z_mid),
                    (base_x + w + (w - st_w) / 2.0, base_y + run_1, z_mid),
                ]
                s2_end_corners = [
                    (base_x + w + (w - st_w) / 2.0, base_y + run_1 - run_2, z_top - st_d),
                    (base_x + w + (w + st_w) / 2.0, base_y + run_1 - run_2, z_top - st_d),
                    (base_x + w + (w + st_w) / 2.0, base_y + run_1 - run_2, z_top),
                    (base_x + w + (w - st_w) / 2.0, base_y + run_1 - run_2, z_top),
                ]
            else:
                s1_start = (base_x, base_y + w / 2.0, z_bottom - st_d / 2.0)
                s1_end = (base_x + run_1, base_y + w / 2.0, z_mid - st_d / 2.0)
                s1_start_corners = [
                    (base_x, base_y + (w - st_w) / 2.0, z_bottom - st_d),
                    (base_x, base_y + (w + st_w) / 2.0, z_bottom - st_d),
                    (base_x, base_y + (w + st_w) / 2.0, z_bottom),
                    (base_x, base_y + (w - st_w) / 2.0, z_bottom),
                ]
                s1_end_corners = [
                    (base_x + run_1, base_y + (w - st_w) / 2.0, z_mid - st_d),
                    (base_x + run_1, base_y + (w + st_w) / 2.0, z_mid - st_d),
                    (base_x + run_1, base_y + (w + st_w) / 2.0, z_mid),
                    (base_x + run_1, base_y + (w - st_w) / 2.0, z_mid),
                ]
                s2_start = (base_x + run_1, base_y + w + w / 2.0, z_mid - st_d / 2.0)
                s2_end = (base_x + run_1 - run_2, base_y + w + w / 2.0, z_top - st_d / 2.0)
                s2_start_corners = [
                    (base_x + run_1, base_y + w + (w - st_w) / 2.0, z_mid - st_d),
                    (base_x + run_1, base_y + w + (w + st_w) / 2.0, z_mid - st_d),
                    (base_x + run_1, base_y + w + (w + st_w) / 2.0, z_mid),
                    (base_x + run_1, base_y + w + (w - st_w) / 2.0, z_mid),
                ]
                s2_end_corners = [
                    (base_x + run_1 - run_2, base_y + w + (w - st_w) / 2.0, z_top - st_d),
                    (base_x + run_1 - run_2, base_y + w + (w + st_w) / 2.0, z_top - st_d),
                    (base_x + run_1 - run_2, base_y + w + (w + st_w) / 2.0, z_top),
                    (base_x + run_1 - run_2, base_y + w + (w - st_w) / 2.0, z_top),
                ]

            stringers.append(ResolvedStairStringer(
                tag=f"{stair.tag}-Stringer-F1",
                start_point=s1_start,
                end_point=s1_end,
                width=st_w,
                depth=st_d,
                length=slope_1,
                material=st_mat,
                start_profile_corners=s1_start_corners,
                end_profile_corners=s1_end_corners,
            ))
            stringers.append(ResolvedStairStringer(
                tag=f"{stair.tag}-Stringer-F2",
                start_point=s2_start,
                end_point=s2_end,
                width=st_w,
                depth=st_d,
                length=slope_2,
                material=st_mat,
                start_profile_corners=s2_start_corners,
                end_profile_corners=s2_end_corners,
            ))

            f1 = ResolvedStairFlight(
                tag=f"{stair.tag}-F1",
                start_point=p1_start,
                end_point=p1_end,
                width=w,
                waist_thickness=waist_t,
                run_length=run_1,
                rise_height=rise_1,
                slope_length=slope_1,
                n_risers=n_risers_1,
                tread=tread,
                riser=actual_riser_1,
                steps=f1_steps,
            )
            f2 = ResolvedStairFlight(
                tag=f"{stair.tag}-F2",
                start_point=p2_start,
                end_point=p2_end,
                width=w,
                waist_thickness=waist_t,
                run_length=run_2,
                rise_height=rise_2,
                slope_length=slope_2,
                n_risers=n_risers_2,
                tread=tread,
                riser=actual_riser_2,
                steps=f2_steps,
            )
            flights.extend([f1, f2])

            landing_area = (2.0 * w) * landing_depth
            landing_vol = landing_area * landing_t

            # Landing edge beams calculation (คานขอบชานพัก / เทหนาพิเศษ)
            landing_edge_beams: List[ResolvedLandingEdgeBeam] = []
            if stair.landing and stair.landing.edge_beam and landing_poly:
                eb_cfg = stair.landing.edge_beam
                eb_w = eb_cfg.width
                eb_d = eb_cfg.depth
                # Extra depth below landing slab
                drop_d = max(0.0, eb_d - landing_t)

                # Edges of the landing polygon (4 edges)
                poly_edges = [
                    ("Edge-1", landing_poly[0], landing_poly[1]),
                    ("Edge-2", landing_poly[1], landing_poly[2]),
                    ("Edge-3", landing_poly[2], landing_poly[3]),
                    ("Edge-4", landing_poly[3], landing_poly[0]),
                ]

                # Filter edges based on config: "ALL", "FRONT_REAR", "SIDES"
                active_edges = poly_edges
                if eb_cfg.edges == "FRONT_REAR":
                    active_edges = [poly_edges[0], poly_edges[2]]
                elif eb_cfg.edges == "SIDES":
                    active_edges = [poly_edges[1], poly_edges[3]]

                for e_tag, ep_start, ep_end in active_edges:
                    e_len = math.dist(ep_start, ep_end)
                    if e_len <= 0:
                        continue
                    # Extra concrete for this edge beam drop below landing slab
                    eb_conc_vol = e_len * eb_w * drop_d
                    # Formwork for soffit + 1 or 2 side faces
                    eb_formwork = (e_len * eb_w) + (e_len * drop_d * 2.0)

                    # Centerline of edge beam below landing
                    eb_start = (ep_start[0], ep_start[1], z_mid - landing_t - drop_d / 2.0)
                    eb_end = (ep_end[0], ep_end[1], z_mid - landing_t - drop_d / 2.0)

                    # Cross section rectangle at start and end
                    sdx = ep_end[0] - ep_start[0]
                    sdy = ep_end[1] - ep_start[1]
                    norm_len = math.hypot(sdx, sdy)
                    # Perpendicular unit vector (nx, ny)
                    nx = -sdy / norm_len if norm_len > 0 else 0
                    ny = sdx / norm_len if norm_len > 0 else 0

                    c_start = [
                        (ep_start[0] - nx * eb_w / 2.0, ep_start[1] - ny * eb_w / 2.0, z_mid - landing_t - drop_d),
                        (ep_start[0] + nx * eb_w / 2.0, ep_start[1] + ny * eb_w / 2.0, z_mid - landing_t - drop_d),
                        (ep_start[0] + nx * eb_w / 2.0, ep_start[1] + ny * eb_w / 2.0, z_mid - landing_t),
                        (ep_start[0] - nx * eb_w / 2.0, ep_start[1] - ny * eb_w / 2.0, z_mid - landing_t),
                    ]
                    c_end = [
                        (ep_end[0] - nx * eb_w / 2.0, ep_end[1] - ny * eb_w / 2.0, z_mid - landing_t - drop_d),
                        (ep_end[0] + nx * eb_w / 2.0, ep_end[1] + ny * eb_w / 2.0, z_mid - landing_t - drop_d),
                        (ep_end[0] + nx * eb_w / 2.0, ep_end[1] + ny * eb_w / 2.0, z_mid - landing_t),
                        (ep_end[0] - nx * eb_w / 2.0, ep_end[1] - ny * eb_w / 2.0, z_mid - landing_t),
                    ]

                    landing_edge_beams.append(ResolvedLandingEdgeBeam(
                        tag=f"{stair.tag}-LandingBeam-{e_tag}",
                        start_point=eb_start,
                        end_point=eb_end,
                        width=eb_w,
                        depth=eb_d,
                        length=e_len,
                        concrete_volume=eb_conc_vol,
                        formwork_area=eb_formwork,
                        start_profile_corners=c_start,
                        end_profile_corners=c_end,
                    ))

            # Concrete volume: waist + steps triangles + landing + landing edge beams
            vol_f1 = (slope_1 * w * waist_t) + (n_risers_1 * 0.5 * tread * actual_riser_1 * w)
            vol_f2 = (slope_2 * w * waist_t) + (n_risers_2 * 0.5 * tread * actual_riser_2 * w)
            eb_total_vol = sum(b.concrete_volume for b in landing_edge_beams)
            tot_conc_vol = vol_f1 + vol_f2 + landing_vol + eb_total_vol

            # Formwork: soffit + riser faces + side edge + landing edge beams
            form_f1 = (slope_1 * w) + (n_risers_1 * actual_riser_1 * w) + (slope_1 * waist_t * 2)
            form_f2 = (slope_2 * w) + (n_risers_2 * actual_riser_2 * w) + (slope_2 * waist_t * 2)
            eb_total_formwork = sum(b.formwork_area for b in landing_edge_beams)
            tot_formwork = form_f1 + form_f2 + landing_area + eb_total_formwork

        elif stair.stair_type == "SPIRAL":
            landing_edge_beams = []
            landing_poly = None
            landing_area = 0.0
            landing_t = 0.0

            r_in = stair.inner_radius if stair.inner_radius is not None else 0.50
            r_out = r_in + w
            r_mid = (r_in + r_out) / 2.0

            n_risers = (
                stair.steps.n_risers
                if (stair.steps and stair.steps.n_risers)
                else max(1, int(round(total_height / riser)))
            )
            actual_riser = total_height / n_risers

            # Calculate angular span
            if stair.total_angle is not None:
                tot_angle_deg = stair.total_angle
            else:
                # Based on standard tread at centerline
                tot_angle_deg = math.degrees((n_risers * tread) / r_mid)

            tot_angle_rad = math.radians(tot_angle_deg)
            d_theta = tot_angle_rad / n_risers
            is_ccw = (stair.direction != "CW")
            dir_sign = 1.0 if is_ccw else -1.0

            # Initial angle from orientation
            orientation_map = {
                "+X": 0.0,
                "+Y": math.pi / 2.0,
                "-X": math.pi,
                "-Y": 3.0 * math.pi / 2.0,
            }
            theta_0 = orientation_map.get(stair.placement.orientation, 0.0)

            f1_steps = []
            for i in range(n_risers):
                th_start = theta_0 + dir_sign * i * d_theta
                th_end = th_start + dir_sign * d_theta
                th_mid = (th_start + th_end) / 2.0
                step_z = z_bottom + i * actual_riser

                scx = base_x + r_mid * math.cos(th_mid)
                scy = base_y + r_mid * math.sin(th_mid)
                scz = step_z + actual_riser / 2.0

                # 4 boundary corners of wedge tread at upper surface
                p1 = (base_x + r_in * math.cos(th_start), base_y + r_in * math.sin(th_start), step_z + actual_riser)
                p2 = (base_x + r_out * math.cos(th_start), base_y + r_out * math.sin(th_start), step_z + actual_riser)
                p3 = (base_x + r_out * math.cos(th_end), base_y + r_out * math.sin(th_end), step_z + actual_riser)
                p4 = (base_x + r_in * math.cos(th_end), base_y + r_in * math.sin(th_end), step_z + actual_riser)

                # Tread at center line
                step_tread = r_mid * d_theta
                # Radial orientation pointing outward from spiral center
                step_rot = th_mid

                step = ResolvedStairStep(
                    step_index=i + 1,
                    flight_tag=f"{stair.tag}-F1",
                    position=(scx, scy, scz),
                    width=w,
                    tread=step_tread,
                    riser=actual_riser,
                    rotation=step_rot,
                    polygon=[p1, p2, p3, p4],
                )
                f1_steps.append(step)
                all_steps.append(step)

            # Helical stringers calculations
            arc_in_horiz = r_in * tot_angle_rad
            arc_out_horiz = r_out * tot_angle_rad
            len_in_true = math.hypot(arc_in_horiz, total_height)
            len_out_true = math.hypot(arc_out_horiz, total_height)

            p_start = (base_x + r_mid * math.cos(theta_0), base_y + r_mid * math.sin(theta_0), z_bottom)
            th_final = theta_0 + dir_sign * tot_angle_rad
            p_end = (base_x + r_mid * math.cos(th_final), base_y + r_mid * math.sin(th_final), z_top)

            f = ResolvedStairFlight(
                tag=f"{stair.tag}-F1",
                start_point=p_start,
                end_point=p_end,
                width=w,
                waist_thickness=waist_t,
                run_length=r_mid * tot_angle_rad,
                rise_height=total_height,
                slope_length=math.hypot(r_mid * tot_angle_rad, total_height),
                n_risers=n_risers,
                tread=r_mid * d_theta,
                riser=actual_riser,
                steps=f1_steps,
            )
            flights.append(f)

            # Stringers definition
            st_mat = (stair.stringer.material if stair.stringer else None) or stair.material
            st_w = stair.stringer.width if stair.stringer else 0.016
            st_d = stair.stringer.depth if stair.stringer else (waist_t if waist_t > 0.3 else 1.40)
            st_thick = stair.stringer.thickness if (stair.stringer and stair.stringer.thickness) else st_w

            # Sample 3D helical curve points for visualization & true path
            s_in_curve = []
            s_out_curve = []
            n_samples = max(20, n_risers * 2)
            for k in range(n_samples + 1):
                tk = k / float(n_samples)
                th_k = theta_0 + dir_sign * tk * tot_angle_rad
                zk = z_bottom + tk * total_height
                s_in_curve.append((base_x + r_in * math.cos(th_k), base_y + r_in * math.sin(th_k), zk))
                s_out_curve.append((base_x + r_out * math.cos(th_k), base_y + r_out * math.sin(th_k), zk))

            # Inner stringer
            s_in_start = s_in_curve[0]
            s_in_end = s_in_curve[-1]
            stringers.append(ResolvedStairStringer(
                tag=f"{stair.tag}-Stringer-Inner",
                start_point=s_in_start,
                end_point=s_in_end,
                width=st_thick,
                depth=st_d,
                length=len_in_true,
                material=st_mat,
                curve_points=s_in_curve,
            ))

            # Outer stringer
            s_out_start = s_out_curve[0]
            s_out_end = s_out_curve[-1]
            stringers.append(ResolvedStairStringer(
                tag=f"{stair.tag}-Stringer-Outer",
                start_point=s_out_start,
                end_point=s_out_end,
                width=st_thick,
                depth=st_d,
                length=len_out_true,
                material=st_mat,
                curve_points=s_out_curve,
            ))

            # Railing for spiral
            if stair.railing:
                rh = stair.railing.height
                r_rad = r_out - 0.05 if stair.railing.side in ("OUTER", "BOTH") else r_in + 0.05
                r_posts = []
                r_rails = []
                post_indices = [0] + list(range(3, n_risers - 1, 3)) + [n_risers - 1]
                prev_top = None
                for idx in post_indices:
                    th_p = theta_0 + dir_sign * (idx + 0.5) * d_theta
                    pz = z_bottom + idx * actual_riser + actual_riser
                    p_base = (base_x + r_rad * math.cos(th_p), base_y + r_rad * math.sin(th_p), pz)
                    p_top = (p_base[0], p_base[1], pz + rh)
                    r_posts.append((p_base, p_top))
                    if prev_top:
                        r_rails.append((prev_top, p_top))
                    prev_top = p_top
                r_segs = r_posts + r_rails
                r_len = sum(math.dist(s[0], s[1]) for s in r_segs)
                resolved_railing = ResolvedStairRailing(
                    tag=f"{stair.tag}-Railing",
                    posts=r_posts,
                    rails=r_rails,
                    segments=r_segs,
                    total_length=r_len,
                    height=rh,
                    railing_type=stair.railing.type,
                    layout=stair.railing.layout,
                    post_asset=stair.railing.post_asset,
                    post_scale=stair.railing.post_scale,
                    infill_type=stair.railing.infill_type,
                )

            # Material & QTO calculations
            is_steel = any(kw in (st_mat or "").upper() for kw in ["STEEL", "SS400", "SM400", "A36", "METAL"]) or any(kw in stair.material.upper() for kw in ["STEEL", "SS400", "SM400", "A36", "METAL"])

            total_tread_area_val = n_risers * 0.5 * d_theta * (r_out**2 - r_in**2)
            tot_stringer_wt = 0.0
            tot_treads_wt = 0.0
            tot_base_plates_wt = 0.0
            tot_steel_wt = 0.0

            if is_steel:
                # Stringer steel plates (Inner + Outer)
                vol_stringers = (len_in_true * st_d * st_thick) + (len_out_true * st_d * st_thick)
                tot_stringer_wt = vol_stringers * 7850.0

                # Treads steel (checkered plate)
                tread_plate_t = (
                    stair.steps.plate_thickness
                    if (stair.steps and stair.steps.plate_thickness)
                    else 0.0032
                )
                tot_treads_wt = total_tread_area_val * tread_plate_t * 7850.0

                # Base plates
                if stair.stringer and stair.stringer.base_plate_thickness:
                    bp_t = stair.stringer.base_plate_thickness
                    bp_w = stair.stringer.base_plate_width or 0.30
                    bp_l = stair.stringer.base_plate_length or 2.50
                    bp_cnt = stair.stringer.base_plate_count or 2
                    tot_base_plates_wt = bp_l * bp_w * bp_t * 7850.0 * bp_cnt

                tot_steel_wt = tot_stringer_wt + tot_treads_wt + tot_base_plates_wt
                tot_conc_vol = 0.0
                tot_formwork = 0.0
            else:
                # Reinforced concrete spiral stair
                vol_waist = total_tread_area_val * waist_t
                vol_steps = n_risers * 0.5 * (d_theta * r_mid * w) * actual_riser
                tot_conc_vol = vol_waist + vol_steps
                tot_formwork = total_tread_area_val + (n_risers * actual_riser * w) + (len_in_true + len_out_true) * waist_t

        else:
            landing_edge_beams = []

            # Straight flight
            n_risers = max(1, int(round(total_height / riser)))
            run = (n_risers - 1) * tread
            actual_riser = total_height / n_risers
            slope = math.hypot(run, total_height)
            p_start = (base_x, base_y, z_bottom)
            p_end = (base_x, base_y + run, z_top)

            f1_steps = []
            for i in range(n_risers):
                scx = base_x + w / 2.0
                scy = base_y + i * tread + tread / 2.0
                scz = z_bottom + i * actual_riser + actual_riser / 2.0
                step = ResolvedStairStep(
                    step_index=i + 1,
                    flight_tag=f"{stair.tag}-F1",
                    position=(scx, scy, scz),
                    width=w,
                    tread=tread,
                    riser=actual_riser,
                )
                f1_steps.append(step)
                all_steps.append(step)

            f = ResolvedStairFlight(
                tag=f"{stair.tag}-F1",
                start_point=p_start,
                end_point=p_end,
                width=w,
                waist_thickness=waist_t,
                run_length=run,
                rise_height=total_height,
                slope_length=slope,
                n_risers=n_risers,
                tread=tread,
                riser=actual_riser,
                steps=f1_steps,
            )
            flights.append(f)
            landing_poly = None
            landing_area = 0.0
            landing_t = 0.0

            st_mat = (stair.stringer.material if stair.stringer else None) or stair.material
            st_w = stair.stringer.width if stair.stringer else w
            st_d = stair.stringer.depth if stair.stringer else waist_t
            s_start = (base_x + w / 2.0, base_y, z_bottom - st_d / 2.0)
            s_end = (base_x + w / 2.0, base_y + run, z_top - st_d / 2.0)
            s_start_corners = [
                (base_x + (w - st_w) / 2.0, base_y, z_bottom - st_d),
                (base_x + (w + st_w) / 2.0, base_y, z_bottom - st_d),
                (base_x + (w + st_w) / 2.0, base_y, z_bottom),
                (base_x + (w - st_w) / 2.0, base_y, z_bottom),
            ]
            s_end_corners = [
                (base_x + (w - st_w) / 2.0, base_y + run, z_top - st_d),
                (base_x + (w + st_w) / 2.0, base_y + run, z_top - st_d),
                (base_x + (w + st_w) / 2.0, base_y + run, z_top),
                (base_x + (w - st_w) / 2.0, base_y + run, z_top),
            ]
            stringers.append(ResolvedStairStringer(
                tag=f"{stair.tag}-Stringer-F1",
                start_point=s_start,
                end_point=s_end,
                width=st_w,
                depth=st_d,
                length=slope,
                material=st_mat,
                start_profile_corners=s_start_corners,
                end_profile_corners=s_end_corners,
            ))

            rh = stair.railing.height if stair.railing else 0.90
            railing_segments.append((
                (base_x + w, base_y, z_bottom + rh),
                (base_x + w, base_y + run, z_top + rh),
            ))

            vol_f = (slope * w * waist_t) + (n_risers * 0.5 * tread * actual_riser * w)
            tot_conc_vol = vol_f
            tot_formwork = (slope * w) + (n_risers * actual_riser * w) + (slope * waist_t * 2)

        # Architectural Finishes & Railing calculations
        tot_tread_area = sum(step.width * step.tread for step in all_steps)
        tot_riser_area = sum(step.width * step.riser for step in all_steps)
        nosing_len = len(all_steps) * w if (stair.finishes and stair.finishes.nosing) else 0.0

        resolved_railing = None
        if stair.railing and stair.stair_type != "SPIRAL":
            rh = stair.railing.height
            rlayout = stair.railing.layout  # "SINGLE" or "DOUBLE"
            railing_posts: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
            railing_rails: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []

            flight_top_endpoints: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
            for f_idx, f in enumerate(flights):
                if not f.steps:
                    continue
                first_step = f.steps[0]
                last_step = f.steps[-1]

                # Determine post X offsets across width (flip side on return flight of DOG_LEG)
                is_return_flight = (stair.stair_type == "DOG_LEG" and f_idx == 1)
                x_offsets = []
                if rlayout == "DOUBLE":
                    x_offsets = [-first_step.width / 2.0 + 0.05, first_step.width / 2.0 - 0.05]
                elif stair.railing.side == "OUTER":
                    sign = 1.0 if is_return_flight else -1.0
                    x_offsets = [sign * (first_step.width / 2.0 - 0.05)]
                else:  # "INNER" default
                    sign = -1.0 if is_return_flight else 1.0
                    x_offsets = [sign * (first_step.width / 2.0 - 0.05)]

                for x_off in x_offsets:
                    n_s = len(f.steps)
                    post_indices = sorted(set([0] + list(range(3, n_s - 1, 3)) + [n_s - 1]))
                    for s_idx in post_indices:
                        st = f.steps[s_idx]
                        p_base = (st.position[0] + x_off, st.position[1], st.position[2] + st.riser / 2.0)
                        p_top = (p_base[0], p_base[1], p_base[2] + rh)
                        railing_posts.append((p_base, p_top))

                    # Sloping handrail between the first and last post
                    p1_top = (first_step.position[0] + x_off, first_step.position[1], first_step.position[2] + first_step.riser / 2.0 + rh)
                    p2_top = (last_step.position[0] + x_off, last_step.position[1], last_step.position[2] + last_step.riser / 2.0 + rh)
                    railing_rails.append((p1_top, p2_top))
                    if len(x_offsets) == 1:
                        flight_top_endpoints.append((p1_top, p2_top))

            # Connect Flight 1 top handrail to Flight 2 bottom handrail via a landing corner post
            if stair.stair_type == "DOG_LEG" and rlayout != "DOUBLE" and len(flight_top_endpoints) == 2:
                f1_end_top = flight_top_endpoints[0][1]
                f2_start_top = flight_top_endpoints[1][0]
                dir_y = 1.0 if stair.placement.orientation == "+Y" else (-1.0 if stair.placement.orientation == "-Y" else 0.0)
                dir_x = 1.0 if stair.placement.orientation == "+X" else (-1.0 if stair.placement.orientation == "-X" else 0.0)
                if dir_y != 0.0:
                    land_y = f1_end_top[1] + dir_y * tread
                    p_turn_1 = (f1_end_top[0], land_y, f1_end_top[2])
                    p_turn_2_top = (f2_start_top[0], land_y, f1_end_top[2])
                    p_turn_2_base = (f2_start_top[0], land_y, f1_end_top[2] - rh)
                else:
                    land_x = f1_end_top[0] + dir_x * tread
                    p_turn_1 = (land_x, f1_end_top[1], f1_end_top[2])
                    p_turn_2_top = (land_x, f2_start_top[1], f1_end_top[2])
                    p_turn_2_base = (land_x, f2_start_top[1], f1_end_top[2] - rh)
                railing_posts.append((p_turn_2_base, p_turn_2_top))
                railing_rails.append((f1_end_top, p_turn_1))
                railing_rails.append((p_turn_1, p_turn_2_top))
                railing_rails.append((p_turn_2_top, f2_start_top))

            # Railing segments include posts + rails for total length calculation
            all_r_segs = railing_posts + railing_rails
            r_tot_len = sum(math.dist(seg[0], seg[1]) for seg in all_r_segs)

            resolved_railing = ResolvedStairRailing(
                tag=f"{stair.tag}-Railing",
                posts=railing_posts,
                rails=railing_rails,
                segments=all_r_segs,
                total_length=r_tot_len,
                height=stair.railing.height,
                railing_type=stair.railing.type,
                layout=rlayout,
                post_asset=stair.railing.post_asset,
                post_scale=stair.railing.post_scale,
                infill_type=stair.railing.infill_type,
            )

        return ResolvedStair(
            tag=stair.tag,
            element=stair,
            flights=flights,
            steps=all_steps,
            stringers=stringers,
            landing_polygon=landing_poly,
            landing_thickness=landing_t,
            landing_area=landing_area,
            landing_edge_beams=landing_edge_beams,
            railing=resolved_railing,
            nosing_length=nosing_len,
            total_tread_finish_area=total_tread_area_val if stair.stair_type == "SPIRAL" else tot_tread_area,
            total_riser_finish_area=tot_riser_area,
            total_concrete_volume=tot_conc_vol,
            total_formwork_area=tot_formwork,
            total_steel_weight=tot_steel_wt if stair.stair_type == "SPIRAL" else 0.0,
            inner_helical_length=len_in_true if stair.stair_type == "SPIRAL" else 0.0,
            outer_helical_length=len_out_true if stair.stair_type == "SPIRAL" else 0.0,
            treads_steel_weight=tot_treads_wt if stair.stair_type == "SPIRAL" else 0.0,
            stringers_steel_weight=tot_stringer_wt if stair.stair_type == "SPIRAL" else 0.0,
            base_plates_steel_weight=tot_base_plates_wt if stair.stair_type == "SPIRAL" else 0.0,
            layer=derive_default_layer(stair),
        )

    def resolve_terminal(self, terminal: TerminalElement) -> ResolvedTerminal:
        placement = terminal.placement

        if placement.wall:
            if placement.wall not in self.walls_by_tag:
                raise ValueError(f"Hosting wall '{placement.wall}' not found.")

            r_wall = self.walls_by_tag[placement.wall]
            wall_elem = r_wall.element

            # Inherit storey from wall if omitted
            storey_id = placement.storey or wall_elem.placement.storey
            storey = self.get_storey(storey_id)

            x1, y1, _ = r_wall.start_point
            x2, y2, _ = r_wall.end_point
            wall_len = r_wall.length
            thickness = r_wall.thickness

            if wall_len > 0:
                ux = (x2 - x1) / wall_len
                uy = (y2 - y1) / wall_len
            else:
                ux, uy = 1.0, 0.0

            # Normal vector perpendicular to wall: n = (-uy, ux)
            nx, ny = -uy, ux

            # Base point along wall
            p_base_x = x1 + placement.distance * ux
            p_base_y = y1 + placement.distance * uy

            fixture_depth = getattr(terminal, "depth", 0.0) or 0.0
            if fixture_depth == 0.0 and getattr(terminal, "dimensions", None):
                fixture_depth = terminal.dimensions.depth
            standoff = placement.standoff

            # Offset distance from wall centerline
            if placement.side == "CENTER":
                offset_dist = 0.0
            elif placement.side == "EXTERIOR":
                offset_dist = -(thickness / 2.0 + standoff + fixture_depth / 2.0)
            else:  # INTERIOR
                offset_dist = +(thickness / 2.0 + standoff + fixture_depth / 2.0)

            px = p_base_x + offset_dist * nx
            py = p_base_y + offset_dist * ny
            pz = storey.elevation + placement.offset_z

            if placement.rotation is not None:
                rot_angle = placement.rotation
            else:
                # Auto-calculate rotation angle so the fixture faces away from wall into room
                # For INTERIOR, outward direction is n = (-uy, ux) -> angle = math.atan2(ny, nx)
                # For EXTERIOR, outward direction is -n = (uy, -ux) -> angle = math.atan2(-ny, -nx)
                if placement.side == "EXTERIOR":
                    rot_angle = math.degrees(math.atan2(-ny, -nx))
                else:  # INTERIOR or CENTER default
                    rot_angle = math.degrees(math.atan2(ny, nx))

            return ResolvedTerminal(
                tag=terminal.tag,
                element=terminal,
                position=(px, py, pz),
                rotation_angle=rot_angle,
                hosting_wall=r_wall,
                layer=derive_default_layer(terminal),
            )

        elif placement.grid:
            if not placement.storey:
                raise ValueError(f"Terminal '{terminal.tag}' with grid placement must specify a storey.")

            gx, gy = self.get_grid_xy(
                placement.grid,
                radial_name=getattr(placement, "radial", None),
            )
            storey = self.get_storey(placement.storey)

            px = gx + placement.offset_x
            py = gy + placement.offset_y
            pz = storey.elevation + placement.offset_z
            rot_angle = placement.rotation if placement.rotation is not None else 0.0

            return ResolvedTerminal(
                tag=terminal.tag,
                element=terminal,
                position=(px, py, pz),
                rotation_angle=rot_angle,
                hosting_wall=None,
                layer=derive_default_layer(terminal),
            )

        elif placement.position:
            if not placement.storey:
                raise ValueError(f"Terminal '{terminal.tag}' with position placement must specify a storey.")
            storey = self.get_storey(placement.storey)
            pos = placement.position
            px = float(pos[0]) + placement.offset_x
            py = (float(pos[1]) if len(pos) > 1 else 0.0) + placement.offset_y
            pz = storey.elevation + (float(pos[2]) if len(pos) > 2 else 0.0) + placement.offset_z
            rot_angle = placement.rotation if placement.rotation is not None else 0.0
            return ResolvedTerminal(
                tag=terminal.tag,
                element=terminal,
                position=(px, py, pz),
                rotation_angle=rot_angle,
                hosting_wall=None,
                layer=derive_default_layer(terminal),
            )

        else:
            raise ValueError(f"Terminal '{terminal.tag}' placement must specify either wall, grid, or position.")

    def resolve_roof(self, roof: IfcRoof) -> ResolvedRoof:
        st = self.storeys[roof.placement.storey]
        roof_type_upper = roof.roof_type.upper()

        if roof_type_upper in ("L_SHAPE", "L_SHAPE_HIP", "T_SHAPE", "T_SHAPE_HIP") or len(roof.placement.boundary) in (6, 8):
            from debim.roof import solve_composite_hip_roof
            l_res = solve_composite_hip_roof(
                roof=roof,
                axes_x=self.axes_x,
                axes_y=self.axes_y,
                storey_elevation=st.elevation,
                grid_xy_resolver=self.get_grid_xy,
            )
            return ResolvedRoof(
                tag=roof.tag,
                element=roof,
                roof_type=l_res["roof_type"],
                pitch=l_res["pitch"],
                eaves_elevation=l_res["eaves_elevation"],
                ridge_elevation=l_res["ridge_elevation"],
                footprint_polygon=l_res["footprint_polygon"],
                planes=l_res["planes"],
                ridges=l_res["ridges"],
                framing_members=l_res["framing_members"],
                children=[],
                total_footprint_area=l_res["total_footprint_area"],
                total_sloped_area=l_res["total_sloped_area"],
                total_ridge_length=l_res["total_ridge_length"],
                total_hip_length=l_res["total_hip_length"],
                total_valley_length=l_res["total_valley_length"],
                total_eaves_length=l_res["total_eaves_length"],
                total_steel_weight=l_res["total_steel_weight"],
                layer=roof.layer or "architecture/roofs",
            )

        xs = []
        ys = []
        for pt in roof.placement.boundary:
            x, y = self.get_grid_xy(pt)
            xs.append(x)
            ys.append(y)

        min_x = min(xs)
        max_x = max(xs)
        min_y = min(ys)
        max_y = max(ys)

        oh_left, oh_right, oh_front, oh_rear = resolve_roof_overhang(roof.placement.overhang)
        x0 = min_x - oh_left
        x1 = max_x + oh_right
        y0 = min_y - oh_front
        y1 = max_y + oh_rear

        width = x1 - x0
        length = y1 - y0
        half_span = min(width, length) / 2.0

        st = self.storeys[roof.placement.storey]
        z0 = st.elevation + roof.placement.offset_z
        pitch = roof.pitch_deg if roof.pitch_deg is not None else (roof.covering.pitch if roof.covering else 30.0)
        pitch_rad = math.radians(pitch)

        # 4 Eaves corners at base eaves elevation
        c1 = (x0, y0, z0)  # SW
        c2 = (x1, y0, z0)  # SE
        c3 = (x1, y1, z0)  # NE
        c4 = (x0, y1, z0)  # NW

        footprint_poly = [c1, c2, c3, c4]
        footprint_area = width * length
        eaves_perimeter = 2.0 * (width + length)

        planes: List[ResolvedRoofPlane] = []
        ridges: List[ResolvedRoofRidge] = []

        roof_type = roof.roof_type.upper()
        orientation = roof.placement.ridge_orientation

        if roof_type == "GABLE":
            # Gable roof (อกไก่แนวขวางหรือแนวยาว + 2 ด้านลาดเอียง)
            if orientation == "Y" or (orientation == "ALONG_LENGTH" and length >= width):
                span = width
                half_span = span / 2.0
                rise_h = half_span * math.tan(pitch_rad)
                zr = z0 + rise_h
                x_mid = (x0 + x1) / 2.0
                r1 = (x_mid, y0, zr)
                r2 = (x_mid, y1, zr)

                ridges.append(ResolvedRoofRidge(
                    tag=f"{roof.tag}-Ridge",
                    start_point=r1,
                    end_point=r2,
                    length=length,
                    ridge_type="RIDGE",
                ))

                p_west = [c1, r1, r2, c4]
                p_east = [c2, c3, r2, r1]

                for p_tag, poly in [("WestSlope", p_west), ("EastSlope", p_east)]:
                    area, normal = _calc_polygon_3d(poly)
                    planes.append(ResolvedRoofPlane(
                        tag=f"{roof.tag}-{p_tag}",
                        polygon=poly,
                        area=area,
                        slope_degrees=pitch,
                        normal=normal,
                    ))

                v_segs = [(c1, r1), (c2, r1), (c4, r2), (c3, r2)]
                for v_idx, (v_start, v_end) in enumerate(v_segs):
                    ridges.append(ResolvedRoofRidge(
                        tag=f"{roof.tag}-Verge-{v_idx+1}",
                        start_point=v_start,
                        end_point=v_end,
                        length=math.dist(v_start, v_end),
                        ridge_type="VERGE",
                    ))
            else:
                # Ridge runs along X (default)
                span = length
                half_span = span / 2.0
                rise_h = half_span * math.tan(pitch_rad)
                zr = z0 + rise_h
                y_mid = (y0 + y1) / 2.0
                r1 = (x0, y_mid, zr)
                r2 = (x1, y_mid, zr)

                ridges.append(ResolvedRoofRidge(
                    tag=f"{roof.tag}-Ridge",
                    start_point=r1,
                    end_point=r2,
                    length=width,
                    ridge_type="RIDGE",
                ))

                p_south = [c1, c2, r2, r1]
                p_north = [c4, r1, r2, c3]

                for p_tag, poly in [("SouthSlope", p_south), ("NorthSlope", p_north)]:
                    area, normal = _calc_polygon_3d(poly)
                    planes.append(ResolvedRoofPlane(
                        tag=f"{roof.tag}-{p_tag}",
                        polygon=poly,
                        area=area,
                        slope_degrees=pitch,
                        normal=normal,
                    ))

                v_segs = [(c1, r1), (c4, r1), (c2, r2), (c3, r2)]
                for v_idx, (v_start, v_end) in enumerate(v_segs):
                    ridges.append(ResolvedRoofRidge(
                        tag=f"{roof.tag}-Verge-{v_idx+1}",
                        start_point=v_start,
                        end_point=v_end,
                        length=math.dist(v_start, v_end),
                        ridge_type="VERGE",
                    ))

        elif roof_type == "GABLE_HIP":
            # Gable-Hip (Manila / Vernacular Thai-Isan roof)
            if orientation == "Y" or (orientation == "ALONG_LENGTH" and length > width):
                half_span = width / 2.0
                rise_h = half_span * math.tan(pitch_rad)
                zr = z0 + rise_h
                x_mid = (x0 + x1) / 2.0
                y_a = y0 + half_span
                y_b = y1 - half_span
                if y_b < y_a:
                    y_a = y_b = (y0 + y1) / 2.0

                r1 = (x_mid, y_a, zr)
                r2 = (x_mid, y_b, zr)
                ridge_len = y_b - y_a
                if ridge_len > 0.01:
                    ridges.append(ResolvedRoofRidge(
                        tag=f"{roof.tag}-Ridge",
                        start_point=r1,
                        end_point=r2,
                        length=ridge_len,
                        ridge_type="RIDGE",
                    ))

                d_g = half_span / 2.0
                z_g = z0 + d_g * math.tan(pitch_rad)

                gh1_s = (x0 + d_g, y0 + d_g, z_g)
                gh1_n = (x1 - d_g, y0 + d_g, z_g)
                gh2_s = (x0 + d_g, y1 - d_g, z_g)
                gh2_n = (x1 - d_g, y1 - d_g, z_g)

                hip_lines = [
                    ("Hip-SW", c1, gh1_s),
                    ("Hip-SE", c2, gh1_n),
                    ("Hip-NE", c3, gh2_n),
                    ("Hip-NW", c4, gh2_s),
                ]
                for h_tag, h_s, h_e in hip_lines:
                    ridges.append(ResolvedRoofRidge(
                        tag=f"{roof.tag}-{h_tag}",
                        start_point=h_s,
                        end_point=h_e,
                        length=math.dist(h_s, h_e),
                        ridge_type="HIP",
                    ))

                ridges.append(ResolvedRoofRidge(
                    tag=f"{roof.tag}-GableEave-South",
                    start_point=gh1_s,
                    end_point=gh1_n,
                    length=math.dist(gh1_s, gh1_n),
                    ridge_type="EAVE",
                ))
                ridges.append(ResolvedRoofRidge(
                    tag=f"{roof.tag}-GableEave-North",
                    start_point=gh2_s,
                    end_point=gh2_n,
                    length=math.dist(gh2_s, gh2_n),
                    ridge_type="EAVE",
                ))

                p_south_hip = [c1, c2, gh1_n, gh1_s]
                p_south_gable = [gh1_s, gh1_n, r1]
                p_north_hip = [c3, c4, gh2_s, gh2_n]
                p_north_gable = [gh2_n, gh2_s, r2]
                p_east = [c2, c3, r2, r1]
                p_west = [c4, c1, r1, r2]

                for p_tag, poly in [
                    ("SouthHip", p_south_hip),
                    ("SouthGable", p_south_gable),
                    ("NorthHip", p_north_hip),
                    ("NorthGable", p_north_gable),
                    ("EastSlope", p_east),
                    ("WestSlope", p_west),
                ]:
                    area, normal = _calc_polygon_3d(poly)
                    planes.append(ResolvedRoofPlane(
                        tag=f"{roof.tag}-{p_tag}",
                        polygon=poly,
                        area=area,
                        slope_degrees=pitch,
                        normal=normal,
                    ))

            else:
                # Ridge along X (default)
                half_span = length / 2.0
                rise_h = half_span * math.tan(pitch_rad)
                zr = z0 + rise_h
                y_mid = (y0 + y1) / 2.0
                x_a = x0 + half_span
                x_b = x1 - half_span
                if x_b < x_a:
                    x_a = x_b = (x0 + x1) / 2.0

                r1 = (x_a, y_mid, zr)
                r2 = (x_b, y_mid, zr)
                ridge_len = x_b - x_a
                if ridge_len > 0.01:
                    ridges.append(ResolvedRoofRidge(
                        tag=f"{roof.tag}-Ridge",
                        start_point=r1,
                        end_point=r2,
                        length=ridge_len,
                        ridge_type="RIDGE",
                    ))

                d_g = half_span / 2.0
                z_g = z0 + d_g * math.tan(pitch_rad)

                gh1_w = (x0 + d_g, y0 + d_g, z_g)
                gh1_e = (x0 + d_g, y1 - d_g, z_g)
                gh2_w = (x1 - d_g, y0 + d_g, z_g)
                gh2_e = (x1 - d_g, y1 - d_g, z_g)

                hip_lines = [
                    ("Hip-SW", c1, gh1_w),
                    ("Hip-NW", c4, gh1_e),
                    ("Hip-SE", c2, gh2_w),
                    ("Hip-NE", c3, gh2_e),
                ]
                for h_tag, h_s, h_e in hip_lines:
                    ridges.append(ResolvedRoofRidge(
                        tag=f"{roof.tag}-{h_tag}",
                        start_point=h_s,
                        end_point=h_e,
                        length=math.dist(h_s, h_e),
                        ridge_type="HIP",
                    ))

                ridges.append(ResolvedRoofRidge(
                    tag=f"{roof.tag}-GableEave-West",
                    start_point=gh1_w,
                    end_point=gh1_e,
                    length=math.dist(gh1_w, gh1_e),
                    ridge_type="EAVE",
                ))
                ridges.append(ResolvedRoofRidge(
                    tag=f"{roof.tag}-GableEave-East",
                    start_point=gh2_w,
                    end_point=gh2_e,
                    length=math.dist(gh2_w, gh2_e),
                    ridge_type="EAVE",
                ))

                p_west_hip = [c1, c4, gh1_e, gh1_w]
                p_west_gable = [gh1_w, gh1_e, r1]
                p_east_hip = [c2, gh2_w, gh2_e, c3]
                p_east_gable = [gh2_w, r2, gh2_e]
                p_south = [c1, c2, r2, r1]
                p_north = [c4, r1, r2, c3]

                for p_tag, poly in [
                    ("WestHip", p_west_hip),
                    ("WestGable", p_west_gable),
                    ("EastHip", p_east_hip),
                    ("EastGable", p_east_gable),
                    ("SouthSlope", p_south),
                    ("NorthSlope", p_north),
                ]:
                    area, normal = _calc_polygon_3d(poly)
                    planes.append(ResolvedRoofPlane(
                        tag=f"{roof.tag}-{p_tag}",
                        polygon=poly,
                        area=area,
                        slope_degrees=pitch,
                        normal=normal,
                    ))

        elif roof_type == "HIP":
            # Hip roof (หลังคาปั้นหยา 4 ด้าน)
            if orientation == "Y" or (orientation == "ALONG_LENGTH" and length > width):
                half_span = width / 2.0
                rise_h = half_span * math.tan(pitch_rad)
                zr = z0 + rise_h
                x_mid = (x0 + x1) / 2.0
                y_a = y0 + half_span
                y_b = y1 - half_span
                if y_b < y_a:
                    y_a = y_b = (y0 + y1) / 2.0

                r1 = (x_mid, y_a, zr)
                r2 = (x_mid, y_b, zr)
                ridge_len = y_b - y_a
                if ridge_len > 0.01:
                    ridges.append(ResolvedRoofRidge(
                        tag=f"{roof.tag}-Ridge",
                        start_point=r1,
                        end_point=r2,
                        length=ridge_len,
                        ridge_type="RIDGE",
                    ))

                hip_lines = [
                    ("Hip-SW", c1, r1),
                    ("Hip-SE", c2, r1),
                    ("Hip-NE", c3, r2),
                    ("Hip-NW", c4, r2),
                ]
                for h_tag, h_s, h_e in hip_lines:
                    ridges.append(ResolvedRoofRidge(
                        tag=f"{roof.tag}-{h_tag}",
                        start_point=h_s,
                        end_point=h_e,
                        length=math.dist(h_s, h_e),
                        ridge_type="HIP",
                    ))

                p_south = [c1, c2, r1]
                p_north = [c3, c4, r2]
                p_east = [c2, c3, r2, r1] if ridge_len > 0.01 else [c2, c3, r1]
                p_west = [c4, c1, r1, r2] if ridge_len > 0.01 else [c4, c1, r1]

                for p_tag, poly in [("SouthHip", p_south), ("NorthHip", p_north), ("EastSlope", p_east), ("WestSlope", p_west)]:
                    area, normal = _calc_polygon_3d(poly)
                    planes.append(ResolvedRoofPlane(
                        tag=f"{roof.tag}-{p_tag}",
                        polygon=poly,
                        area=area,
                        slope_degrees=pitch,
                        normal=normal,
                    ))

            else:
                # Ridge along X (default)
                half_span = length / 2.0
                rise_h = half_span * math.tan(pitch_rad)
                zr = z0 + rise_h
                y_mid = (y0 + y1) / 2.0
                x_a = x0 + half_span
                x_b = x1 - half_span
                if x_b < x_a:
                    x_a = x_b = (x0 + x1) / 2.0

                r1 = (x_a, y_mid, zr)
                r2 = (x_b, y_mid, zr)
                ridge_len = x_b - x_a
                if ridge_len > 0.01:
                    ridges.append(ResolvedRoofRidge(
                        tag=f"{roof.tag}-Ridge",
                        start_point=r1,
                        end_point=r2,
                        length=ridge_len,
                        ridge_type="RIDGE",
                    ))

                hip_lines = [
                    ("Hip-SW", c1, r1),
                    ("Hip-NW", c4, r1),
                    ("Hip-SE", c2, r2),
                    ("Hip-NE", c3, r2),
                ]
                for h_tag, h_s, h_e in hip_lines:
                    ridges.append(ResolvedRoofRidge(
                        tag=f"{roof.tag}-{h_tag}",
                        start_point=h_s,
                        end_point=h_e,
                        length=math.dist(h_s, h_e),
                        ridge_type="HIP",
                    ))

                p_west = [c1, r1, c4]
                p_east = [c2, c3, r2]
                p_south = [c1, c2, r2, r1] if ridge_len > 0.01 else [c1, c2, r1]
                p_north = [c4, r1, r2, c3] if ridge_len > 0.01 else [c4, r1, c3]

                for p_tag, poly in [("WestHip", p_west), ("EastHip", p_east), ("SouthSlope", p_south), ("NorthSlope", p_north)]:
                    area, normal = _calc_polygon_3d(poly)
                    planes.append(ResolvedRoofPlane(
                        tag=f"{roof.tag}-{p_tag}",
                        polygon=poly,
                        area=area,
                        slope_degrees=pitch,
                        normal=normal,
                    ))

        elif roof_type == "SHED":
            # Shed (เพิงหมาแหงน)
            span = length
            rise_h = span * math.tan(pitch_rad)
            zr = z0 + rise_h
            p1 = c1
            p2 = c2
            p3 = (x1, y1, zr)
            p4 = (x0, y1, zr)
            poly = [p1, p2, p3, p4]
            area, normal = _calc_polygon_3d(poly)
            planes.append(ResolvedRoofPlane(
                tag=f"{roof.tag}-ShedSlope",
                polygon=poly,
                area=area,
                slope_degrees=pitch,
                normal=normal,
            ))
            ridges.append(ResolvedRoofRidge(
                tag=f"{roof.tag}-TopEdge",
                start_point=p4,
                end_point=p3,
                length=width,
                ridge_type="RIDGE",
            ))

        else:  # FLAT or other
            zr = z0
            poly = [c1, c2, c3, c4]
            area, normal = _calc_polygon_3d(poly)
            planes.append(ResolvedRoofPlane(
                tag=f"{roof.tag}-FlatSurface",
                polygon=poly,
                area=area,
                slope_degrees=0.0,
                normal=(0.0, 0.0, 1.0),
            ))

        # Eaves perimeter segments
        eave_segs = [(c1, c2), (c2, c3), (c3, c4), (c4, c1)]
        for e_idx, (e_s, e_e) in enumerate(eave_segs):
            ridges.append(ResolvedRoofRidge(
                tag=f"{roof.tag}-Eave-{e_idx+1}",
                start_point=e_s,
                end_point=e_e,
                length=math.dist(e_s, e_e),
                ridge_type="EAVE",
            ))

        tot_sloped_area = sum(p.area for p in planes)
        tot_ridge_len = sum(r.length for r in ridges if r.ridge_type == "RIDGE")
        tot_hip_len = sum(r.length for r in ridges if r.ridge_type == "HIP")

        steel_rate = roof.framing.steel_weight_per_sqm if roof.framing else 18.0
        tot_steel = footprint_area * steel_rate

        # Roof Framing Members Synthesis (โครงสร้างหลังคาแยกชิ้นส่วน: อะเส, ขื่อ, อกไก่, ดั้ง, ตะเข้สัน, จันทัน, แป)
        framing_members: List[ResolvedRoofFramingMember] = []
        f_mat = roof.framing.material if roof.framing else "STEEL_SS400"
        profiles_dict = roof.framing.profiles if (roof.framing and roof.framing.profiles and isinstance(roof.framing.profiles, dict)) else {}
        raf_prof = profiles_dict.get("rafter", "C100x50x20x3.2")
        pur_prof = profiles_dict.get("purlin", "C75x45x15x2.3")
        ridge_prof = profiles_dict.get("ridge", "2C150x50x20x3.2")
        hip_prof = profiles_dict.get("hip", "2C150x50x20x3.2")
        wp_prof = profiles_dict.get("wall_plate", "C150x50x20x3.2")

        # 1. อะเส (Wall Plates) รอบแนวอาคาร/ชายคา
        wall_plate_corners = [
            ("WP-South", c1, c2),
            ("WP-East", c2, c3),
            ("WP-North", c3, c4),
            ("WP-West", c4, c1),
        ]
        for wp_tag, p_s, p_e in wall_plate_corners:
            framing_members.append(ResolvedRoofFramingMember(
                tag=f"{roof.tag}-{wp_tag}",
                member_type="WALL_PLATE",
                name_th="อะเส (Wall Plate)",
                start_point=p_s,
                end_point=p_e,
                length=math.dist(p_s, p_e),
                color="#3B82F6",  # Blue
                material=f_mat,
                profile=wp_prof,
            ))

        # 2. อกไก่ (Ridge Beam), ตะเข้สัน (Hip Rafters), เสาดั้ง (King Posts), ขื่อ (Tie Beams)
        for r in ridges:
            if r.ridge_type == "RIDGE":
                framing_members.append(ResolvedRoofFramingMember(
                    tag=f"{roof.tag}-RidgeBeam",
                    member_type="RIDGE_BEAM",
                    name_th="อกไก่ (Ridge Beam)",
                    start_point=r.start_point,
                    end_point=r.end_point,
                    length=r.length,
                    color="#EF4444",  # Red
                    material=f_mat,
                    profile=ridge_prof,
                ))
                # เสาดั้ง (King Posts) ที่ปลายอกไก่ลงมาที่ระดับอะเส
                framing_members.append(ResolvedRoofFramingMember(
                    tag=f"{roof.tag}-KingPost-1",
                    member_type="KING_POST",
                    name_th="เสาดั้ง (King Post)",
                    start_point=(r.start_point[0], r.start_point[1], z0),
                    end_point=r.start_point,
                    length=r.start_point[2] - z0,
                    color="#A855F7",  # Purple
                    material=f_mat,
                    profile="2C100x50x20x3.2",
                ))
                if r.length > 0.01:
                    framing_members.append(ResolvedRoofFramingMember(
                        tag=f"{roof.tag}-KingPost-2",
                        member_type="KING_POST",
                        name_th="เสาดั้ง (King Post)",
                        start_point=(r.end_point[0], r.end_point[1], z0),
                        end_point=r.end_point,
                        length=r.end_point[2] - z0,
                        color="#A855F7",  # Purple
                        material=f_mat,
                        profile="2C100x50x20x3.2",
                    ))
                    # ขื่อ (Tie Beam) เชื่อมใต้ดั้งทั้งสอง
                    framing_members.append(ResolvedRoofFramingMember(
                        tag=f"{roof.tag}-TieBeam",
                        member_type="TIE_BEAM",
                        name_th="ขื่อ (Tie Beam)",
                        start_point=(r.start_point[0], r.start_point[1], z0),
                        end_point=(r.end_point[0], r.end_point[1], z0),
                        length=r.length,
                        color="#6366F1",  # Indigo
                        material=f_mat,
                        profile="2C125x50x20x3.2",
                    ))
            elif r.ridge_type == "HIP":
                framing_members.append(ResolvedRoofFramingMember(
                    tag=r.tag.replace("Roof", "HipRafter"),
                    member_type="HIP_RAFTER",
                    name_th="ตะเข้สัน (Hip Rafter)",
                    start_point=r.start_point,
                    end_point=r.end_point,
                    length=r.length,
                    color="#F59E0B",  # Amber
                    material=f_mat,
                    profile=hip_prof,
                ))
            elif r.ridge_type == "VERGE":
                framing_members.append(ResolvedRoofFramingMember(
                    tag=r.tag.replace("Verge", "VergeRafter"),
                    member_type="COMMON_RAFTER",
                    name_th="จันทันขอบจั่ว (Verge Rafter)",
                    start_point=r.start_point,
                    end_point=r.end_point,
                    length=r.length,
                    color="#06B6D4",  # Cyan
                    material=f_mat,
                    profile=raf_prof,
                ))

        # 3. จันทัน (Rafters - Common & Jack Rafters) ตามระยะสแปน
        r_spacing = roof.framing.rafter_spacing if (roof.framing and roof.framing.rafter_spacing) else (roof.framing.spacing if roof.framing else 1.0)
        # กระจายจันทันบนแต่ละผืนหลังคา (Planes)
        rafter_idx = 1
        for plane in planes:
            poly = plane.polygon
            poly_xs = [p[0] for p in poly]
            poly_ys = [p[1] for p in poly]
            min_px, max_px = min(poly_xs), max(poly_xs)
            min_py, max_py = min(poly_ys), max(poly_ys)

            # ตรวจสอบว่าลาดเอียงไปทางแกนไหน
            # ถ้าความกว้างใน X กว้างกว่า Y หรือความลาดเอียงหลัก
            nx, ny, nz = plane.normal
            if abs(nx) > abs(ny):
                # ลาดเอียงทาง X -> จันทันวางขนานแนว X, เรียงไปตามแนว Y
                y_curr = min_py + r_spacing
                while y_curr < max_py - 0.2:
                    # หาจุดตัดกับขอบของ poly ที่ y = y_curr
                    x_pts = []
                    n_pts = len(poly)
                    for i in range(n_pts):
                        p_a = poly[i]
                        p_b = poly[(i + 1) % n_pts]
                        if (p_a[1] <= y_curr <= p_b[1]) or (p_b[1] <= y_curr <= p_a[1]):
                            if abs(p_b[1] - p_a[1]) > 1e-4:
                                t = (y_curr - p_a[1]) / (p_b[1] - p_a[1])
                                ix = p_a[0] + t * (p_b[0] - p_a[0])
                                iz = p_a[2] + t * (p_b[2] - p_a[2])
                                x_pts.append((ix, y_curr, iz))
                    if len(x_pts) >= 2:
                        x_pts.sort(key=lambda p: p[0])
                        p_start = x_pts[0]
                        p_end = x_pts[-1]
                        l_raf = math.dist(p_start, p_end)
                        if l_raf > 0.3:
                            framing_members.append(ResolvedRoofFramingMember(
                                tag=f"{roof.tag}-Rafter-{rafter_idx}",
                                member_type="COMMON_RAFTER" if abs(l_raf - half_span / math.cos(pitch_rad)) < 0.5 else "JACK_RAFTER",
                                name_th="จันทัน (Rafter)",
                                start_point=p_start,
                                end_point=p_end,
                                length=l_raf,
                                color="#06B6D4",  # Cyan
                                material=f_mat,
                                profile=raf_prof,
                            ))
                            rafter_idx += 1
                    y_curr += r_spacing
            else:
                # ลาดเอียงทาง Y -> จันทันวางขนานแนว Y, เรียงไปตามแนว X
                x_curr = min_px + r_spacing
                while x_curr < max_px - 0.2:
                    # หาจุดตัดกับขอบของ poly ที่ x = x_curr
                    y_pts = []
                    n_pts = len(poly)
                    for i in range(n_pts):
                        p_a = poly[i]
                        p_b = poly[(i + 1) % n_pts]
                        if (p_a[0] <= x_curr <= p_b[0]) or (p_b[0] <= x_curr <= p_a[0]):
                            if abs(p_b[0] - p_a[0]) > 1e-4:
                                t = (x_curr - p_a[0]) / (p_b[0] - p_a[0])
                                iy = p_a[1] + t * (p_b[1] - p_a[1])
                                iz = p_a[2] + t * (p_b[2] - p_a[2])
                                y_pts.append((x_curr, iy, iz))
                    if len(y_pts) >= 2:
                        y_pts.sort(key=lambda p: p[1])
                        p_start = y_pts[0]
                        p_end = y_pts[-1]
                        l_raf = math.dist(p_start, p_end)
                        if l_raf > 0.3:
                            framing_members.append(ResolvedRoofFramingMember(
                                tag=f"{roof.tag}-Rafter-{rafter_idx}",
                                member_type="COMMON_RAFTER" if abs(l_raf - half_span / math.cos(pitch_rad)) < 0.5 else "JACK_RAFTER",
                                name_th="จันทัน (Rafter)",
                                start_point=p_start,
                                end_point=p_end,
                                length=l_raf,
                                color="#06B6D4",  # Cyan
                                material=f_mat,
                                profile=raf_prof,
                            ))
                            rafter_idx += 1
                    x_curr += r_spacing

        # 4. แป (Purlins) กระจายตามแนวระดับความสูง (Purlin Rings / Lines)
        purlin_idx = 1
        p_spacing = roof.framing.purlin_spacing if roof.framing and roof.framing.purlin_spacing else 0.50
        # ระยะห่างในแนวลาดเอียงแปลงเป็นความสูงในแนวดิ่ง delta_z
        dz_purlin = p_spacing * math.sin(pitch_rad)
        if dz_purlin > 0.05:
            z_curr = z0 + dz_purlin
            while z_curr < zr - 0.05:
                # ในแต่ละความสูง z_curr หาเส้นตัดแนวนอนบนแต่ละ plane
                for plane in planes:
                    poly = plane.polygon
                    pts_at_z = []
                    n_pts = len(poly)
                    for i in range(n_pts):
                        p_a = poly[i]
                        p_b = poly[(i + 1) % n_pts]
                        if (p_a[2] <= z_curr <= p_b[2]) or (p_b[2] <= z_curr <= p_a[2]):
                            if abs(p_b[2] - p_a[2]) > 1e-4:
                                t = (z_curr - p_a[2]) / (p_b[2] - p_a[2])
                                ix = p_a[0] + t * (p_b[0] - p_a[0])
                                iy = p_a[1] + t * (p_b[1] - p_a[1])
                                pts_at_z.append((ix, iy, z_curr))
                    if len(pts_at_z) >= 2:
                        p_start = pts_at_z[0]
                        p_end = pts_at_z[-1]
                        l_pur = math.dist(p_start, p_end)
                        if l_pur > 0.2:
                            framing_members.append(ResolvedRoofFramingMember(
                                tag=f"{roof.tag}-Purlin-{purlin_idx}",
                                member_type="PURLIN",
                                name_th="แป (Purlin)",
                                start_point=p_start,
                                end_point=p_end,
                                length=l_pur,
                                color="#10B981",  # Emerald Green
                                material=f_mat,
                                profile=pur_prof,
                                up_vector=plane.normal,
                            ))
                            purlin_idx += 1
                z_curr += dz_purlin

        resolved_children: List[ResolvedWallChild] = []
        st = self.storeys[roof.placement.storey]
        for child in roof.children:
            pos = (0.0, 0.0, st.elevation + child.sill_height)
            off_dist = child.offset_distance if child.offset_distance is not None else 0.0
            if isinstance(child, IfcDoor):
                f_thick = child.frame_thickness if child.frame_thickness is not None else 0.05
                r_door = ResolvedDoor(
                    tag=child.tag,
                    element=child,
                    position=pos,
                    width=child.dimensions.width,
                    height=child.dimensions.height,
                    offset_distance=off_dist,
                    sill_height=child.sill_height,
                    frame_thickness=f_thick,
                    frame_width=0.05,
                    panel_recess=0.015,
                    panel_thickness=0.035,
                    layer=derive_default_layer(child),
                )
                resolved_children.append(r_door)
            elif isinstance(child, IfcWindow):
                f_thick = child.frame_thickness if child.frame_thickness is not None else 0.05
                r_win = ResolvedWindow(
                    tag=child.tag,
                    element=child,
                    position=pos,
                    width=child.dimensions.width,
                    height=child.dimensions.height,
                    offset_distance=off_dist,
                    sill_height=child.sill_height,
                    frame_thickness=f_thick,
                    frame_width=0.05,
                    panel_recess=0.015,
                    panel_thickness=0.015,
                    layer=derive_default_layer(child),
                )
                resolved_children.append(r_win)

        return ResolvedRoof(
            tag=roof.tag,
            element=roof,
            roof_type=roof_type,
            pitch=pitch,
            eaves_elevation=z0,
            ridge_elevation=zr,
            footprint_polygon=footprint_poly,
            planes=planes,
            ridges=ridges,
            framing_members=framing_members,
            children=resolved_children,
            total_footprint_area=footprint_area,
            total_sloped_area=tot_sloped_area,
            total_ridge_length=tot_ridge_len,
            total_hip_length=tot_hip_len,
            total_eaves_length=eaves_perimeter,
            total_steel_weight=tot_steel,
            layer=derive_default_layer(roof),
        )

    def resolve_curtain_wall(self, cw: IfcCurtainWall) -> ResolvedCurtainWall:
        x1, y1, z1_pos = self._resolve_point_xy_z(cw.placement.from_grid, cw.placement.from_pos)
        x2, y2, _z2_pos = self._resolve_point_xy_z(cw.placement.to_grid, cw.placement.to_pos)
        storey = self.get_storey(cw.placement.storey)

        z = storey.elevation + cw.placement.offset_z + z1_pos
        dx = x2 - x1
        dy = y2 - y1
        length = math.hypot(dx, dy)
        height = cw.height

        start_point = (x1, y1, z)
        end_point = (x2, y2, z)

        gross_area = length * height

        # Mullion grid resolution
        sp_h = cw.mullion_spacing_h if cw.mullion_spacing_h > 0 else 1.20
        sp_v = cw.mullion_spacing_v if cw.mullion_spacing_v > 0 else 1.50
        mw = cw.mullion_width

        n_bays_h = max(1, int(round(length / sp_h))) if length > 0 else 1
        n_bays_v = max(1, int(round(height / sp_v))) if height > 0 else 1

        ux = dx / length if length > 0 else 1.0
        uy = dy / length if length > 0 else 0.0

        grid_lines: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = []
        mullion_len = 0.0

        # Vertical mullions (along length)
        for i in range(n_bays_h + 1):
            dist = i * (length / n_bays_h) if n_bays_h > 0 else 0.0
            mx = x1 + ux * dist
            my = y1 + uy * dist
            p_bot = (mx, my, z)
            p_top = (mx, my, z + height)
            grid_lines.append((p_bot, p_top))
            mullion_len += height

        # Horizontal transoms
        for j in range(n_bays_v + 1):
            hz = z + j * (height / n_bays_v) if n_bays_v > 0 else z
            p_s = (x1, y1, hz)
            p_e = (x2, y2, hz)
            grid_lines.append((p_s, p_e))
            mullion_len += length

        panel_count = n_bays_h * n_bays_v
        # Net glass area deducting mullion widths
        effective_w = max(0.01, (length / n_bays_h) - mw)
        effective_h = max(0.01, (height / n_bays_v) - mw)
        net_glass = panel_count * (effective_w * effective_h)

        return ResolvedCurtainWall(
            tag=cw.tag,
            element=cw,
            start_point=start_point,
            end_point=end_point,
            length=length,
            height=height,
            gross_facade_area=gross_area,
            net_glass_area=net_glass,
            mullion_length=mullion_len,
            glass_panels_count=panel_count,
            mullion_grid_lines=grid_lines,
            layer=derive_default_layer(cw),
        )

    def resolve_plate(self, plate: IfcPlate) -> ResolvedPlate:
        storey = self.get_storey(plate.placement.storey)
        z_base = storey.elevation + plate.placement.offset_z

        poly_3d: List[Tuple[float, float, float]] = []
        area = 0.0
        width = plate.width or 1.0
        depth = plate.depth or 1.0
        thick = plate.thickness

        if plate.placement.boundary:
            pts_2d: List[Tuple[float, float]] = []
            for grid_pt in plate.placement.boundary:
                x, y = self.get_grid_xy(grid_pt)
                pts_2d.append((x, y))
                poly_3d.append((x, y, z_base))

            n = len(pts_2d)
            if n >= 3:
                for i in range(n):
                    j = (i + 1) % n
                    area += pts_2d[i][0] * pts_2d[j][1]
                    area -= pts_2d[j][0] * pts_2d[i][1]
                area = abs(area) / 2.0
                xs = [p[0] for p in pts_2d]
                ys = [p[1] for p in pts_2d]
                width = max(xs) - min(xs)
                depth = max(ys) - min(ys)
                cx = sum(xs) / n
                cy = sum(ys) / n
                cz = z_base
            else:
                cx, cy, cz = 0.0, 0.0, z_base
        elif plate.placement.boundary_points:
            bpts = plate.placement.boundary_points
            gx, gy = (0.0, 0.0)
            if plate.placement.grid:
                gx, gy = self.get_grid_xy(plate.placement.grid)
            gx += plate.placement.offset_x
            gy += plate.placement.offset_y

            for lx, ly in bpts:
                poly_3d.append((gx + lx, gy + ly, z_base))

            n = len(bpts)
            if n >= 3:
                for i in range(n):
                    j = (i + 1) % n
                    area += bpts[i][0] * bpts[j][1]
                    area -= bpts[j][0] * bpts[i][1]
                area = abs(area) / 2.0
                xs = [p[0] for p in bpts]
                ys = [p[1] for p in bpts]
                width = max(xs) - min(xs)
                depth = max(ys) - min(ys)
                cx = gx + sum(xs) / n
                cy = gy + sum(ys) / n
                cz = z_base
            else:
                cx, cy, cz = gx, gy, z_base
        else:
            gx, gy = (0.0, 0.0)
            if plate.placement.grid:
                gx, gy = self.get_grid_xy(plate.placement.grid)
            cx = gx + plate.placement.offset_x
            cy = gy + plate.placement.offset_y
            cz = z_base
            area = width * depth

        volume = area * thick
        density = plate.density_kg_m3
        if density is None:
            # Default material density if omitted
            mat_low = (plate.material or "").lower()
            if any(k in mat_low for k in ["steel", "ss400", "metal", "iron"]):
                density = 7850.0
            elif "aluminum" in mat_low or "aluminium" in mat_low:
                density = 2700.0
            elif "glass" in mat_low:
                density = 2500.0
            else:
                density = 7850.0 if plate.predefined_type in ("FLANGE_PLATE", "BASE_PLATE") else 2500.0

        weight = volume * density
        rot = plate.placement.rotation if plate.placement.rotation else (0.0, 0.0, 0.0)

        return ResolvedPlate(
            tag=plate.tag,
            element=plate,
            position=(cx, cy, cz),
            width=width,
            depth=depth,
            thickness=thick,
            area=area,
            volume=volume,
            weight=weight,
            polygon=poly_3d,
            rotation=rot,
            layer=derive_default_layer(plate),
        )

    def resolve_pipe(self, pipe: IfcPipeSegment) -> ResolvedPipeSegment:
        st_name = pipe.placement.storey
        z_base = self.storeys[st_name].elevation if st_name and st_name in self.storeys else 0.0
        waypoints: List[Tuple[float, float, float]] = []

        if getattr(pipe.placement, "connect", None):
            conn = pipe.placement.connect
            if isinstance(conn, dict):
                from_tag = conn.get("from") or conn.get("from_tag")
                to_tag = conn.get("to") or conn.get("to_tag")
                wall_hugging = conn.get("wall_hugging", True)
                slope = conn.get("slope", pipe.placement.slope)
            else:
                from_tag = getattr(conn, "from_tag", "")
                to_tag = getattr(conn, "to_tag", "")
                wall_hugging = getattr(conn, "wall_hugging", True)
                slope = getattr(conn, "slope", None) or pipe.placement.slope

            if from_tag and to_tag:
                from debim.mep.router import MEPRouter
                router = MEPRouter(self.manifest, self)
                waypoints = router.route(
                    from_tag=from_tag,
                    to_tag=to_tag,
                    system_type=pipe.system_type,
                    slope=slope or pipe.placement.slope,
                    wall_hugging=wall_hugging,
                    nominal_diameter=pipe.nominal_diameter,
                )

        if not waypoints:
            if pipe.placement.path and len(pipe.placement.path) >= 2:
                for pt in pipe.placement.path:
                    if pt.x is not None and pt.y is not None:
                        x = float(pt.x)
                        y = float(pt.y)
                        z = float(pt.z) if pt.z is not None else (z_base + pt.offset_z)
                    elif pt.grid:
                        gx, gy = self.get_grid_xy(pt.grid)
                        x = gx + pt.offset_x
                        y = gy + pt.offset_y
                        z = z_base + pt.offset_z
                    else:
                        x, y, z = (0.0, 0.0, z_base + pt.offset_z)
                    waypoints.append((x, y, z))
            else:
                gx1, gy1 = self.get_grid_xy(pipe.placement.from_grid or ("1", "A"))
                gx2, gy2 = self.get_grid_xy(pipe.placement.to_grid or ("1", "A"))
                fo = pipe.placement.from_offset
                to = pipe.placement.to_offset
                p1 = (gx1 + fo[0], gy1 + fo[1], z_base + fo[2])
                p2 = (gx2 + to[0], gy2 + to[1], z_base + to[2])
                if pipe.placement.slope != 0.0:
                    dist_xy = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                    p2 = (p2[0], p2[1], p2[2] - dist_xy * pipe.placement.slope)

                routing_strat = getattr(pipe.placement, "routing", "DIRECT")
                if routing_strat != "DIRECT":
                    waypoints = _generate_orthogonal_waypoints(p1, p2, routing_strat)
                else:
                    waypoints = [p1, p2]

        total_length = sum(
            math.dist(waypoints[i], waypoints[i + 1]) for i in range(len(waypoints) - 1)
        )
        fittings = max(1, len(waypoints) - 1)
        color = MEP_PIPE_COLORS.get(pipe.system_type, "#0284C7")

        return ResolvedPipeSegment(
            tag=pipe.tag,
            element=pipe,
            system_type=pipe.system_type,
            nominal_diameter=pipe.nominal_diameter,
            length=total_length,
            slope=pipe.placement.slope,
            start_point=waypoints[0],
            end_point=waypoints[-1],
            waypoints=waypoints,
            color=color,
            fittings_count=fittings,
            layer=derive_default_layer(pipe),
        )

    def resolve_conduit(self, conduit: IfcCableCarrierSegment) -> ResolvedCableCarrierSegment:
        z_base = self.storeys[conduit.placement.storey].elevation
        waypoints: List[Tuple[float, float, float]] = []

        if conduit.placement.path and len(conduit.placement.path) >= 2:
            for pt in conduit.placement.path:
                if pt.x is not None and pt.y is not None:
                    x = float(pt.x)
                    y = float(pt.y)
                    z = float(pt.z) if pt.z is not None else (z_base + pt.offset_z)
                elif pt.grid:
                    gx, gy = self.get_grid_xy(pt.grid)
                    x = gx + pt.offset_x
                    y = gy + pt.offset_y
                    z = z_base + pt.offset_z
                else:
                    x, y, z = (0.0, 0.0, z_base + pt.offset_z)
                waypoints.append((x, y, z))
        else:
            gx1, gy1 = self.get_grid_xy(conduit.placement.from_grid or ("1", "A"))
            gx2, gy2 = self.get_grid_xy(conduit.placement.to_grid or ("1", "A"))
            fo = conduit.placement.from_offset
            to = conduit.placement.to_offset
            p1 = (gx1 + fo[0], gy1 + fo[1], z_base + fo[2])
            p2 = (gx2 + to[0], gy2 + to[1], z_base + to[2])

            routing_strat = getattr(conduit.placement, "routing", "DIRECT")
            if routing_strat != "DIRECT":
                waypoints = _generate_orthogonal_waypoints(p1, p2, routing_strat)
            else:
                waypoints = [p1, p2]

        total_length = sum(
            math.dist(waypoints[i], waypoints[i + 1]) for i in range(len(waypoints) - 1)
        )
        fittings = max(1, len(waypoints) - 1)
        color = MEP_CONDUIT_COLORS.get(conduit.system_type, "#F97316")

        return ResolvedCableCarrierSegment(
            tag=conduit.tag,
            element=conduit,
            system_type=conduit.system_type,
            nominal_diameter=conduit.nominal_diameter,
            length=total_length,
            start_point=waypoints[0],
            end_point=waypoints[-1],
            waypoints=waypoints,
            color=color,
            fittings_count=fittings,
            layer=derive_default_layer(conduit),
        )

    def resolve_sanitary_terminal(self, term: IfcSanitaryTerminal) -> ResolvedSanitaryTerminal:
        r_term = self.resolve_terminal(term)
        dims = (
            (term.dimensions.width, term.dimensions.depth, term.dimensions.height)
            if term.dimensions
            else (term.width, term.depth, term.height)
            if (term.width or term.depth or term.height)
            else DEFAULT_TERMINAL_DIMENSIONS.get(term.terminal_type, (0.50, 0.50, 0.50))
        )
        color = DEFAULT_TERMINAL_COLORS.get(term.terminal_type, "#F8FAFC")
        return ResolvedSanitaryTerminal(
            tag=term.tag,
            element=term,
            terminal_type=term.terminal_type,
            predefined_type=term.predefined_type or "USERDEFINED",
            position=r_term.position,
            rotation=r_term.rotation_angle,
            rotation_angle=r_term.rotation_angle,
            dimensions=dims,
            color=color,
            layer=derive_default_layer(term),
        )

    def resolve_waste_terminal(self, term: IfcWasteTerminal) -> ResolvedWasteTerminal:
        r_term = self.resolve_terminal(term)
        dims = (
            (term.dimensions.width, term.dimensions.depth, term.dimensions.height)
            if term.dimensions
            else (term.width, term.depth, term.height)
            if (term.width or term.depth or term.height)
            else DEFAULT_TERMINAL_DIMENSIONS.get(term.terminal_type, (0.20, 0.20, 0.10))
        )
        color = DEFAULT_TERMINAL_COLORS.get(term.terminal_type, "#64748B")
        return ResolvedWasteTerminal(
            tag=term.tag,
            element=term,
            terminal_type=term.terminal_type,
            predefined_type=term.predefined_type or "USERDEFINED",
            position=r_term.position,
            rotation=r_term.rotation_angle,
            rotation_angle=r_term.rotation_angle,
            dimensions=dims,
            color=color,
            layer=derive_default_layer(term),
        )

    def resolve_distribution_board(
        self, board: Union[IfcDistributionBoard, IfcElectricDistributionBoard]
    ) -> ResolvedDistributionBoard:
        r_term = self.resolve_terminal(board)
        dims = (
            (board.dimensions.width, board.dimensions.depth, board.dimensions.height)
            if board.dimensions
            else (board.width, board.depth, board.height)
            if (board.width or board.depth or board.height)
            else DEFAULT_TERMINAL_DIMENSIONS.get(board.board_type, (0.35, 0.12, 0.45))
        )
        color = DEFAULT_TERMINAL_COLORS.get(board.board_type, "#334155")
        return ResolvedDistributionBoard(
            tag=board.tag,
            element=board,
            board_type=board.board_type,
            position=r_term.position,
            rotation=r_term.rotation_angle,
            rotation_angle=r_term.rotation_angle,
            dimensions=dims,
            color=color,
            circuits_count=board.circuits_count,
            voltage=board.voltage,
            phases=board.phases,
            main_breaker_rating_amperes=board.main_breaker_rating_amperes,
            poles_count=board.poles_count or board.circuits_count,
            predefined_type=board.predefined_type or "CONSUMERUNIT",
            layer=derive_default_layer(board),
        )

    def resolve_light_fixture(self, fixture: IfcLightFixture) -> ResolvedLightFixture:
        r_term = self.resolve_terminal(fixture)
        dims = (
            (fixture.dimensions.width, fixture.dimensions.depth, fixture.dimensions.height)
            if fixture.dimensions
            else (fixture.width, fixture.depth, fixture.height)
            if (fixture.width or fixture.depth or fixture.height)
            else DEFAULT_TERMINAL_DIMENSIONS.get(fixture.fixture_type, (0.15, 0.15, 0.05))
        )
        color = DEFAULT_TERMINAL_COLORS.get(fixture.fixture_type, "#FEF08A")
        watt_val = fixture.power_watts or fixture.wattage or 12.0
        return ResolvedLightFixture(
            tag=fixture.tag,
            element=fixture,
            fixture_type=fixture.fixture_type,
            position=r_term.position,
            rotation=r_term.rotation_angle,
            rotation_angle=r_term.rotation_angle,
            dimensions=dims,
            color=color,
            wattage=watt_val,
            power_watts=watt_val,
            luminous_flux_lumens=fixture.luminous_flux_lumens,
            color_temperature_kelvin=fixture.color_temperature_kelvin,
            predefined_type=fixture.predefined_type or "POINTSOURCE",
            layer=derive_default_layer(fixture),
        )

    def resolve_switch(self, sw: IfcSwitchingDevice) -> ResolvedSwitchingDevice:
        r_term = self.resolve_terminal(sw)
        dims = (
            (sw.dimensions.width, sw.dimensions.depth, sw.dimensions.height)
            if sw.dimensions
            else (sw.width, sw.depth, sw.height)
            if (sw.width or sw.depth or sw.height)
            else DEFAULT_TERMINAL_DIMENSIONS.get(sw.switch_type, (0.07, 0.04, 0.12))
        )
        color = DEFAULT_TERMINAL_COLORS.get(sw.switch_type, "#E2E8F0")
        return ResolvedSwitchingDevice(
            tag=sw.tag,
            element=sw,
            switch_type=sw.switch_type,
            position=r_term.position,
            rotation=r_term.rotation_angle,
            rotation_angle=r_term.rotation_angle,
            dimensions=dims,
            color=color,
            gangs=sw.gangs,
            layer=derive_default_layer(sw),
        )

    def resolve_outlet(self, out: IfcOutlet) -> ResolvedOutlet:
        r_term = self.resolve_terminal(out)
        dims = (
            (out.dimensions.width, out.dimensions.depth, out.dimensions.height)
            if out.dimensions
            else (out.width, out.depth, out.height)
            if (out.width or out.depth or out.height)
            else DEFAULT_TERMINAL_DIMENSIONS.get(out.outlet_type, (0.07, 0.04, 0.12))
        )
        color = DEFAULT_TERMINAL_COLORS.get(out.outlet_type, "#E2E8F0")
        return ResolvedOutlet(
            tag=out.tag,
            element=out,
            outlet_type=out.outlet_type,
            position=r_term.position,
            rotation=r_term.rotation_angle,
            rotation_angle=r_term.rotation_angle,
            dimensions=dims,
            color=color,
            predefined_type=out.predefined_type or "POWEROUTLET",
            gangs=getattr(out, "gangs", 1),
            layer=derive_default_layer(out),
        )

    def resolve_duct(self, duct: IfcDuctSegment) -> ResolvedDuctSegment:
        z_base = self.storeys[duct.placement.storey].elevation
        waypoints: List[Tuple[float, float, float]] = []

        if duct.placement.path and len(duct.placement.path) >= 2:
            for pt in duct.placement.path:
                if pt.x is not None and pt.y is not None:
                    x = float(pt.x)
                    y = float(pt.y)
                    z = float(pt.z) if pt.z is not None else (z_base + pt.offset_z)
                elif pt.grid:
                    gx, gy = self.get_grid_xy(pt.grid)
                    x = gx + pt.offset_x
                    y = gy + pt.offset_y
                    z = z_base + pt.offset_z
                else:
                    x, y, z = (0.0, 0.0, z_base + pt.offset_z)
                waypoints.append((x, y, z))
        else:
            gx1, gy1 = self.get_grid_xy(duct.placement.from_grid or ("1", "A"))
            gx2, gy2 = self.get_grid_xy(duct.placement.to_grid or ("1", "A"))
            fo = duct.placement.from_offset
            to = duct.placement.to_offset
            p1 = (gx1 + fo[0], gy1 + fo[1], z_base + fo[2])
            p2 = (gx2 + to[0], gy2 + to[1], z_base + to[2])

            routing_strat = getattr(duct.placement, "routing", "DIRECT")
            if routing_strat != "DIRECT":
                waypoints = _generate_orthogonal_waypoints(p1, p2, routing_strat)
            else:
                waypoints = [p1, p2]

        total_length = sum(
            math.dist(waypoints[i], waypoints[i + 1]) for i in range(len(waypoints) - 1)
        )
        fittings = max(1, len(waypoints) - 1)
        color = MEP_DUCT_COLORS.get(duct.system_type, "#64748B")

        return ResolvedDuctSegment(
            tag=duct.tag,
            element=duct,
            system_type=duct.system_type,
            width=duct.width,
            height=duct.height,
            length=total_length,
            start_point=waypoints[0],
            end_point=waypoints[-1],
            waypoints=waypoints,
            color=color,
            fittings_count=fittings,
            layer=derive_default_layer(duct),
        )

    def resolve_air_terminal(self, term: IfcAirTerminal) -> ResolvedAirTerminal:
        r_term = self.resolve_terminal(term)
        dims = (
            (term.dimensions.width, term.dimensions.depth, term.dimensions.height)
            if term.dimensions
            else (term.width, term.depth, term.height)
            if (term.width or term.depth or term.height)
            else DEFAULT_TERMINAL_DIMENSIONS.get(term.terminal_type, (0.60, 0.60, 0.10))
        )
        color = DEFAULT_TERMINAL_COLORS.get(term.terminal_type, "#0284C7")
        return ResolvedAirTerminal(
            tag=term.tag,
            element=term,
            terminal_type=term.terminal_type,
            predefined_type=term.predefined_type or "DIFFUSER",
            position=r_term.position,
            rotation=r_term.rotation_angle,
            rotation_angle=r_term.rotation_angle,
            dimensions=dims,
            color=color,
            flow_rate_cfm=term.flow_rate_cfm,
            air_flow_rate_m3h=term.air_flow_rate_m3h,
            face_area_m2=term.face_area_m2 or (dims[0] * dims[1]),
            neck_width=term.neck_width,
            neck_depth=term.neck_depth,
            neck_diameter=term.neck_diameter,
            throw_distance_m=term.throw_distance_m,
            layer=derive_default_layer(term),
        )

    def resolve_damper(self, damper: IfcDamper) -> ResolvedDamper:
        r_term = self.resolve_terminal(damper)
        dims = (
            (damper.dimensions.width, damper.dimensions.depth, damper.dimensions.height)
            if damper.dimensions
            else (damper.width, damper.depth, damper.height)
            if (damper.width or damper.depth or damper.height)
            else DEFAULT_TERMINAL_DIMENSIONS.get(damper.damper_type, (0.40, 0.40, 0.25))
        )
        color = DEFAULT_TERMINAL_COLORS.get(damper.damper_type, "#64748B")
        return ResolvedDamper(
            tag=damper.tag,
            element=damper,
            damper_type=damper.damper_type,
            predefined_type=damper.predefined_type or "FIREDAMPER",
            position=r_term.position,
            rotation=r_term.rotation_angle,
            rotation_angle=r_term.rotation_angle,
            dimensions=dims,
            color=color,
            duct_width=damper.duct_width or dims[0],
            duct_depth=damper.duct_depth or dims[1],
            duct_diameter=damper.duct_diameter,
            actuator_type=damper.actuator_type,
            layer=derive_default_layer(damper),
        )

    def resolve_flow_controller(self, controller: IfcFlowController) -> ResolvedFlowController:
        r_term = self.resolve_terminal(controller)
        w = controller.width
        d = controller.depth
        h = controller.height
        if controller.dimensions:
            w = controller.dimensions.width
            d = controller.dimensions.depth if controller.dimensions.depth is not None else w
            h = controller.dimensions.height

        if w <= 0 or d <= 0 or h <= 0:
            default_dims = DEFAULT_TERMINAL_DIMENSIONS.get(controller.controller_type, (0.80, 0.50, 0.40))
            w = w if w > 0 else default_dims[0]
            d = d if d > 0 else default_dims[1]
            h = h if h > 0 else default_dims[2]

        dims = (round(float(w), 4), round(float(d), 4), round(float(h), 4))
        color = DEFAULT_TERMINAL_COLORS.get(controller.controller_type, "#475569")

        px, py, pz = r_term.position
        bbox = {
            "min_x": round(float(px), 4),
            "max_x": round(float(px + w), 4),
            "min_y": round(float(py), 4),
            "max_y": round(float(py + d), 4),
            "min_z": round(float(pz), 4),
            "max_z": round(float(pz + h), 4),
            "width": round(float(w), 4),
            "depth": round(float(d), 4),
            "height": round(float(h), 4),
        }

        return ResolvedFlowController(
            tag=controller.tag,
            element=controller,
            controller_type=controller.controller_type,
            predefined_type=controller.predefined_type or "AIR_CONTROLLER",
            position=r_term.position,
            rotation=r_term.rotation_angle,
            rotation_angle=r_term.rotation_angle,
            dimensions=dims,
            color=color,
            air_flow_rate_m3h=controller.air_flow_rate_m3h,
            duct_width=controller.duct_width or dims[0],
            duct_depth=controller.duct_depth or dims[1],
            duct_diameter=controller.duct_diameter,
            bounding_box=bbox,
            local_offset=(0.0, 0.0, 0.0),
            layer=derive_default_layer(controller),
        )

    def resolve_unitary_equipment(self, equip: IfcUnitaryEquipment) -> ResolvedUnitaryEquipment:
        r_term = self.resolve_terminal(equip)
        dims = (
            (equip.dimensions.width, equip.dimensions.depth, equip.dimensions.height)
            if equip.dimensions
            else (equip.width, equip.depth, equip.height)
            if (equip.width or equip.depth or equip.height)
            else DEFAULT_TERMINAL_DIMENSIONS.get(equip.equipment_type, (0.85, 0.22, 0.30))
        )
        color = DEFAULT_TERMINAL_COLORS.get(equip.equipment_type, "#FFFFFF")
        return ResolvedUnitaryEquipment(
            tag=equip.tag,
            element=equip,
            equipment_type=equip.equipment_type,
            position=r_term.position,
            rotation=r_term.rotation_angle,
            rotation_angle=r_term.rotation_angle,
            dimensions=dims,
            color=color,
            cooling_capacity_btu=equip.cooling_capacity_btu,
            layer=derive_default_layer(equip),
        )

    def _calculate_earthworks_boundary_geometry(self, placement, default_width: float = 10.0, default_length: float = 10.0, z_base: float = 0.0):
        poly_3d: List[Tuple[float, float, float]] = []
        area = 0.0
        width = default_width
        length = default_length

        if placement.boundary:
            pts_2d: List[Tuple[float, float]] = []
            for grid_pt in placement.boundary:
                x, y = self.get_grid_xy(grid_pt)
                pts_2d.append((x, y))
                poly_3d.append((x, y, z_base))

            n = len(pts_2d)
            if n >= 3:
                for i in range(n):
                    j = (i + 1) % n
                    area += pts_2d[i][0] * pts_2d[j][1]
                    area -= pts_2d[j][0] * pts_2d[i][1]
                area = abs(area) / 2.0
                xs = [p[0] for p in pts_2d]
                ys = [p[1] for p in pts_2d]
                width = max(xs) - min(xs)
                length = max(ys) - min(ys)
                cx = sum(xs) / n
                cy = sum(ys) / n
                cz = z_base
            else:
                cx, cy, cz = 0.0, 0.0, z_base
        elif placement.boundary_points:
            bpts = placement.boundary_points
            gx, gy = (0.0, 0.0)
            if placement.grid:
                gx, gy = self.get_grid_xy(placement.grid)
            gx += placement.offset_x
            gy += placement.offset_y

            for lx, ly in bpts:
                poly_3d.append((gx + lx, gy + ly, z_base))

            n = len(bpts)
            if n >= 3:
                for i in range(n):
                    j = (i + 1) % n
                    area += bpts[i][0] * bpts[j][1]
                    area -= bpts[j][0] * bpts[i][1]
                area = abs(area) / 2.0
                xs = [p[0] for p in bpts]
                ys = [p[1] for p in bpts]
                width = max(xs) - min(xs)
                length = max(ys) - min(ys)
                cx = gx + sum(xs) / n
                cy = gy + sum(ys) / n
                cz = z_base
            else:
                cx, cy, cz = gx, gy, z_base
        else:
            gx, gy = (0.0, 0.0)
            if placement.grid:
                gx, gy = self.get_grid_xy(placement.grid)
            cx = gx + placement.offset_x
            cy = gy + placement.offset_y
            cz = z_base
            area = width * length

        return (cx, cy, cz), width, length, area, poly_3d

    def resolve_earthworks_element(self, elem: IfcEarthworksElement) -> ResolvedEarthworksElement:
        storey = self.get_storey(elem.placement.storey)
        z_base = storey.elevation + elem.placement.offset_z

        height_val = elem.height if elem.height is not None else (elem.depth if elem.depth is not None else 1.0)
        base_thk_val = elem.base_thickness if elem.base_thickness is not None else (elem.width if elem.width is not None else 10.0)
        length_val = elem.length or 10.0

        pos, w, l, calc_area, poly_3d = self._calculate_earthworks_boundary_geometry(
            elem.placement, base_thk_val, length_val, z_base
        )
        s_area = elem.surface_area if elem.surface_area is not None else calc_area

        is_gabion_or_crib = elem.predefined_type in ("GABION", "CRIB_WALL") or elem.step_batter > 0 or elem.mesh_wire_dia_mm is not None

        tiers_list: List[Dict[str, Any]] = []
        total_stone_vol = 0.0
        total_mesh_area = 0.0

        if is_gabion_or_crib:
            h_tier = elem.tier_height if (elem.tier_height and elem.tier_height > 0) else 1.0
            num_tiers = max(1, int(round(height_val / h_tier)))
            tier_h = height_val / num_tiers
            step = elem.step_batter

            for i in range(num_tiers):
                w_i = max(0.1, base_thk_val - i * step)
                tier_vol = l * w_i * tier_h
                tier_mesh = 2.0 * (l * w_i + l * tier_h + w_i * tier_h)

                tx = pos[0]
                ty = pos[1] + (i * step) / 2.0
                tz = z_base + i * tier_h + tier_h / 2.0

                tiers_list.append({
                    "index": i,
                    "position": (tx, ty, tz),
                    "dimensions": (l, w_i, tier_h),
                    "width": w_i,
                    "length": l,
                    "height": tier_h,
                    "volume": tier_vol,
                    "mesh_area": tier_mesh,
                })
                total_stone_vol += tier_vol
                total_mesh_area += tier_mesh

            stone_fill_vol = elem.volume if elem.volume is not None else total_stone_vol
            mesh_cage_area = total_mesh_area if (elem.predefined_type == "GABION" or elem.mesh_wire_dia_mm is not None) else 0.0
            geotextile_area = l * height_val + l * base_thk_val
            vol = stone_fill_vol
        else:
            vol = elem.volume if elem.volume is not None else (s_area * height_val)
            stone_fill_vol = vol if elem.predefined_type == "GABION" else 0.0
            mesh_cage_area = 2.0 * (l * w + l * height_val + w * height_val) if elem.predefined_type == "GABION" else 0.0
            geotextile_area = l * height_val + l * w if elem.predefined_type in ("GABION", "CRIB_WALL") else 0.0

        soil_nail_count = 0
        total_drilling_depth = 0.0
        grout_volume = 0.0
        facing_shotcrete_area = 0.0
        soil_nails = []

        ptype_upper = str(elem.predefined_type).upper()
        if ptype_upper in ("SOIL_NAILING", "ROCK_BOLT") or elem.slope_stabilization is not None:
            from debim.schema import SlopeStabilizationConfig
            cfg = elem.slope_stabilization or SlopeStabilizationConfig()

            facing_shotcrete_area = s_area

            # Grid of soil nails across slope face (width w, length/depth l)
            sp_x = max(0.1, cfg.spacing_x)
            sp_y = max(0.1, cfg.spacing_y)
            n_x = max(1, int(round(w / sp_x)))
            n_y = max(1, int(round(l / sp_y)))
            soil_nail_count = n_x * n_y

            total_drilling_depth = soil_nail_count * cfg.nail_length
            grout_volume = soil_nail_count * math.pi * ((cfg.hole_diameter / 2.0) ** 2) * cfg.nail_length

            # Generate 3D soil nail coordinates
            incl_rad = math.radians(cfg.inclination_deg)
            for iy in range(n_y):
                fy = pos[1] - l / 2.0 + (iy + 0.5) * (l / n_y)
                for ix in range(n_x):
                    fx = pos[0] - w / 2.0 + (ix + 0.5) * (w / n_x)
                    fz = pos[2]
                    start_pt = (round(fx, 4), round(fy, 4), round(fz, 4))
                    dx = 0.0
                    dy = math.cos(incl_rad) * cfg.nail_length
                    dz = -math.sin(incl_rad) * cfg.nail_length
                    end_pt = (round(fx + dx, 4), round(fy + dy, 4), round(fz + dz, 4))
                    soil_nails.append({
                        "tag": f"{elem.tag}-NAIL-{len(soil_nails) + 1}",
                        "start_point": start_pt,
                        "end_point": end_pt,
                        "length": cfg.nail_length,
                        "inclination_deg": cfg.inclination_deg,
                    })

        return ResolvedEarthworksElement(
            tag=elem.tag,
            element=elem,
            predefined_type=elem.predefined_type,
            position=pos,
            width=w,
            length=l,
            depth=height_val,
            height=height_val,
            base_thickness=base_thk_val,
            step_batter=elem.step_batter,
            mesh_wire_dia_mm=elem.mesh_wire_dia_mm,
            volume=vol,
            surface_area=s_area,
            soil_nail_count=soil_nail_count,
            total_drilling_depth=total_drilling_depth,
            grout_volume=grout_volume,
            facing_shotcrete_area=facing_shotcrete_area,
            soil_nails=soil_nails,
            polygon=poly_3d,
            tiers=tiers_list,
            gabion_stone_fill_volume=stone_fill_vol,
            wire_mesh_cage_area=mesh_cage_area,
            geotextile_area=geotextile_area,
            layer=derive_default_layer(elem),
        )

    def resolve_geotechnical_stratum(self, stratum: IfcGeotechnicalStratum) -> ResolvedGeotechnicalStratum:
        storey = self.get_storey(stratum.placement.storey)
        z_base = storey.elevation + stratum.placement.offset_z

        width = stratum.width or 10.0
        length = stratum.length or 10.0
        thickness = stratum.thickness or 2.0
        if stratum.top_elevation is not None and stratum.bottom_elevation is not None:
            thickness = abs(stratum.top_elevation - stratum.bottom_elevation)

        pos, w, l, calc_area, poly_3d = self._calculate_earthworks_boundary_geometry(stratum.placement, width, length, z_base)
        area = stratum.area if stratum.area is not None else calc_area
        vol = stratum.volume if stratum.volume is not None else (area * thickness)

        return ResolvedGeotechnicalStratum(
            tag=stratum.tag,
            element=stratum,
            predefined_type=stratum.predefined_type,
            soil_type=stratum.soil_type or "clay",
            position=pos,
            width=w,
            length=l,
            thickness=thickness,
            volume=vol,
            area=area,
            polygon=poly_3d,
            layer=derive_default_layer(stratum),
        )

    def resolve_soil(self, soil: IfcSoil) -> ResolvedSoil:
        storey = self.get_storey(soil.placement.storey)
        z_base = storey.elevation + soil.placement.offset_z

        width = soil.width or 10.0
        length = soil.length or 10.0
        thickness = soil.thickness or soil.depth or 1.0

        pos, w, l, calc_area, poly_3d = self._calculate_earthworks_boundary_geometry(soil.placement, width, length, z_base)
        area = soil.area if soil.area is not None else calc_area
        vol = soil.volume if soil.volume is not None else (area * thickness)

        return ResolvedSoil(
            tag=soil.tag,
            element=soil,
            soil_type=soil.soil_type or "topsoil",
            density_kg_m3=soil.density_kg_m3,
            bearing_capacity_kpa=soil.bearing_capacity_kpa,
            moisture_content_percent=soil.moisture_content_percent,
            position=pos,
            width=w,
            length=l,
            thickness=thickness,
            volume=vol,
            area=area,
            polygon=poly_3d,
            layer=derive_default_layer(soil),
        )

    def resolve_earthworks_cut(self, cut: IfcEarthworksCut) -> ResolvedEarthworksCut:
        storey = self.get_storey(cut.placement.storey)
        z_base = storey.elevation + cut.placement.offset_z

        poly_3d: List[Tuple[float, float, float]] = []
        area = 0.0
        width = cut.width or 10.0
        length = cut.length or 10.0
        depth = cut.depth or 2.0

        if cut.placement.boundary:
            pts_2d: List[Tuple[float, float]] = []
            for grid_pt in cut.placement.boundary:
                x, y = self.get_grid_xy(grid_pt)
                pts_2d.append((x, y))
                poly_3d.append((x, y, z_base))

            n = len(pts_2d)
            if n >= 3:
                for i in range(n):
                    j = (i + 1) % n
                    area += pts_2d[i][0] * pts_2d[j][1]
                    area -= pts_2d[j][0] * pts_2d[i][1]
                area = abs(area) / 2.0
                xs = [p[0] for p in pts_2d]
                ys = [p[1] for p in pts_2d]
                width = max(xs) - min(xs)
                length = max(ys) - min(ys)
                cx = sum(xs) / n
                cy = sum(ys) / n
                cz = z_base
            else:
                cx, cy, cz = 0.0, 0.0, z_base
        elif cut.placement.boundary_points:
            bpts = cut.placement.boundary_points
            gx, gy = (0.0, 0.0)
            if cut.placement.grid:
                gx, gy = self.get_grid_xy(cut.placement.grid)
            gx += cut.placement.offset_x
            gy += cut.placement.offset_y

            for lx, ly in bpts:
                poly_3d.append((gx + lx, gy + ly, z_base))

            n = len(bpts)
            if n >= 3:
                for i in range(n):
                    j = (i + 1) % n
                    area += bpts[i][0] * bpts[j][1]
                    area -= bpts[j][0] * bpts[i][1]
                area = abs(area) / 2.0
                xs = [p[0] for p in bpts]
                ys = [p[1] for p in bpts]
                width = max(xs) - min(xs)
                length = max(ys) - min(ys)
                cx = gx + sum(xs) / n
                cy = gy + sum(ys) / n
                cz = z_base
            else:
                cx, cy, cz = gx, gy, z_base
        else:
            gx, gy = (0.0, 0.0)
            if cut.placement.grid:
                gx, gy = self.get_grid_xy(cut.placement.grid)
            cx = gx + cut.placement.offset_x
            cy = gy + cut.placement.offset_y
            cz = z_base
            area = width * length

        footprint_area = cut.footprint_area if cut.footprint_area is not None else area
        cut_volume = cut.cut_volume if cut.cut_volume is not None else (footprint_area * depth)

        return ResolvedEarthworksCut(
            tag=cut.tag,
            element=cut,
            predefined_type=cut.predefined_type,
            position=(cx, cy, cz),
            width=width,
            length=length,
            depth=depth,
            cut_volume=cut_volume,
            footprint_area=footprint_area,
            polygon=poly_3d,
            layer=derive_default_layer(cut),
        )

    def resolve_earthworks_fill(self, fill: IfcEarthworksFill) -> ResolvedEarthworksFill:
        storey = self.get_storey(fill.placement.storey)
        z_base = storey.elevation + fill.placement.offset_z

        poly_3d: List[Tuple[float, float, float]] = []
        area = 0.0
        width = fill.width or 10.0
        length = fill.length or 10.0
        depth = fill.depth or 1.0

        if fill.placement.boundary:
            pts_2d: List[Tuple[float, float]] = []
            for grid_pt in fill.placement.boundary:
                x, y = self.get_grid_xy(grid_pt)
                pts_2d.append((x, y))
                poly_3d.append((x, y, z_base))

            n = len(pts_2d)
            if n >= 3:
                for i in range(n):
                    j = (i + 1) % n
                    area += pts_2d[i][0] * pts_2d[j][1]
                    area -= pts_2d[j][0] * pts_2d[i][1]
                area = abs(area) / 2.0
                xs = [p[0] for p in pts_2d]
                ys = [p[1] for p in pts_2d]
                width = max(xs) - min(xs)
                length = max(ys) - min(ys)
                cx = sum(xs) / n
                cy = sum(ys) / n
                cz = z_base
            else:
                cx, cy, cz = 0.0, 0.0, z_base
        elif fill.placement.boundary_points:
            bpts = fill.placement.boundary_points
            gx, gy = (0.0, 0.0)
            if fill.placement.grid:
                gx, gy = self.get_grid_xy(fill.placement.grid)
            gx += fill.placement.offset_x
            gy += fill.placement.offset_y

            for lx, ly in bpts:
                poly_3d.append((gx + lx, gy + ly, z_base))

            n = len(bpts)
            if n >= 3:
                for i in range(n):
                    j = (i + 1) % n
                    area += bpts[i][0] * bpts[j][1]
                    area -= bpts[j][0] * bpts[i][1]
                area = abs(area) / 2.0
                xs = [p[0] for p in bpts]
                ys = [p[1] for p in bpts]
                width = max(xs) - min(xs)
                length = max(ys) - min(ys)
                cx = gx + sum(xs) / n
                cy = gy + sum(ys) / n
                cz = z_base
            else:
                cx, cy, cz = gx, gy, z_base
        else:
            gx, gy = (0.0, 0.0)
            if fill.placement.grid:
                gx, gy = self.get_grid_xy(fill.placement.grid)
            cx = gx + fill.placement.offset_x
            cy = gy + fill.placement.offset_y
            cz = z_base
            area = width * length

        surf_area = fill.surface_area if fill.surface_area is not None else area
        baseline_vol = fill.fill_volume if fill.fill_volume is not None else (surf_area * depth)
        compacted_vol = fill.compacted_volume if fill.compacted_volume is not None else (baseline_vol * fill.compaction_ratio)

        return ResolvedEarthworksFill(
            tag=fill.tag,
            element=fill,
            predefined_type=fill.predefined_type,
            material_type=fill.material_type or "soil",
            compaction_ratio=fill.compaction_ratio,
            position=(cx, cy, cz),
            width=width,
            length=length,
            depth=depth,
            fill_volume=baseline_vol,
            compacted_volume=compacted_vol,
            surface_area=surf_area,
            polygon=poly_3d,
            layer=derive_default_layer(fill),
        )

    def resolve_retaining_wall(self, rw: IfcRetainingWall) -> ResolvedRetainingWall:
        storey = self.get_storey(rw.placement.storey)
        z = storey.elevation + rw.placement.offset_z

        if rw.placement.from_grid and rw.placement.to_grid:
            x1, y1 = self.get_grid_xy(rw.placement.from_grid)
            x2, y2 = self.get_grid_xy(rw.placement.to_grid)
            x1 += rw.placement.offset_x
            y1 += rw.placement.offset_y
            x2 += rw.placement.offset_x
            y2 += rw.placement.offset_y
            dx = x2 - x1
            dy = y2 - y1
            calc_len = math.hypot(dx, dy)
            wall_len = calc_len if calc_len > 0 else rw.length
        elif rw.placement.grid:
            x1, y1 = self.get_grid_xy(rw.placement.grid)
            x1 += rw.placement.offset_x
            y1 += rw.placement.offset_y
            wall_len = rw.length
            x2 = x1 + wall_len
            y2 = y1
        else:
            x1 = rw.placement.offset_x
            y1 = rw.placement.offset_y
            wall_len = rw.length
            x2 = x1 + wall_len
            y2 = y1

        start_point = (x1, y1, z)
        end_point = (x2, y2, z)

        # Geometry calculations
        # Stem volume: stem_thickness * stem_height * wall_len
        # Footing slab volume: footing_base_width * footing_thickness * wall_len
        stem_vol = rw.stem_thickness * rw.stem_height * wall_len
        footing_vol = rw.footing_base_width * rw.footing_thickness * wall_len
        total_conc_vol = stem_vol + footing_vol

        # Formwork area:
        # Stem formwork: 2 vertical sides (stem_height * wall_len * 2) + 2 end faces (stem_height * stem_thickness * 2)
        # Footing formwork: 2 side faces (footing_thickness * wall_len * 2) + 2 end faces (footing_thickness * footing_base_width * 2)
        stem_formwork = (2.0 * rw.stem_height * wall_len) + (2.0 * rw.stem_height * rw.stem_thickness)
        footing_formwork = (2.0 * rw.footing_thickness * wall_len) + (2.0 * rw.footing_thickness * rw.footing_base_width)
        total_formwork = stem_formwork + footing_formwork

        return ResolvedRetainingWall(
            tag=rw.tag,
            element=rw,
            predefined_type=rw.predefined_type,
            start_point=start_point,
            end_point=end_point,
            length=wall_len,
            stem_height=rw.stem_height,
            stem_thickness=rw.stem_thickness,
            footing_base_width=rw.footing_base_width,
            toe_length=rw.toe_length,
            heel_length=rw.heel_length,
            footing_thickness=rw.footing_thickness,
            concrete_volume=total_conc_vol,
            formwork_area=total_formwork,
            layer=derive_default_layer(rw),
        )

    def resolve_alignment(self, align: IfcAlignment) -> ResolvedAlignment:
        from debim.civil import AlignmentSweeper

        sweeper = AlignmentSweeper(align)
        frames = sweeper.discretize_frames(step_size=5.0)
        swept_solids = sweeper.sweep_corridor_solids(frames)

        world_pts = [f["position"] for f in frames]
        tot_length = sum(
            math.dist(world_pts[i], world_pts[i + 1])
            for i in range(len(world_pts) - 1)
        ) if len(world_pts) >= 2 else 0.0
        st_chain = align.start_chainage
        end_chain = align.end_chainage if align.end_chainage is not None else (st_chain + tot_length)

        return ResolvedAlignment(
            tag=align.tag,
            element=align,
            predefined_type=align.predefined_type,
            start_chainage=st_chain,
            end_chainage=end_chain,
            total_length=tot_length,
            points_3d=world_pts,
            frames_3d=frames,
            swept_solids=swept_solids,
            layer=derive_default_layer(align),
            sweeper=sweeper,
        )

    def resolve_road(self, road: IfcRoad) -> ResolvedRoad:
        z_base = self.get_storey(road.placement.storey).elevation if road.placement.storey else 0.0
        pts: List[Tuple[float, float, float]] = []

        if road.placement.points:
            for pt in road.placement.points:
                pts.append((pt.x + road.placement.offset_x, pt.y + road.placement.offset_y, z_base + pt.z + road.placement.offset_z))
        elif road.placement.from_grid and road.placement.to_grid:
            x1, y1 = self.get_grid_xy(road.placement.from_grid)
            x2, y2 = self.get_grid_xy(road.placement.to_grid)
            x1 += road.placement.offset_x
            y1 += road.placement.offset_y
            x2 += road.placement.offset_x
            y2 += road.placement.offset_y
            z = z_base + road.placement.offset_z
            pts = [(x1, y1, z), (x2, y2, z)]
        elif road.placement.grid:
            gx, gy = self.get_grid_xy(road.placement.grid)
            gx += road.placement.offset_x
            gy += road.placement.offset_y
            z = z_base + road.placement.offset_z
            len_val = road.corridor_length or 10.0
            pts = [(gx, gy, z), (gx + len_val, gy, z)]
        else:
            z = z_base + road.placement.offset_z
            len_val = road.corridor_length or 10.0
            pts = [(road.placement.offset_x, road.placement.offset_y, z), (road.placement.offset_x + len_val, road.placement.offset_y, z)]

        # Check for drape_to terrain
        if road.placement.drape_to and getattr(self, "terrain_mesh", None) is not None:
            from debim.geometry.drape import drape_points_to_terrain
            off_z = road.placement.offset_z if road.placement.offset_z != 0.0 else 0.05
            pts = drape_points_to_terrain(pts, self.terrain_mesh, offset_z=off_z)

        # Compute 3D RMF Frames and swept cross-section
        from debim.geometry.sweep3d import compute_rmf_frames, create_road_camber_profile, sweep_cross_section_rmf

        frames_3d = compute_rmf_frames(pts)
        pavement_thick = (
            road.pavement_surface_thickness
            + road.pavement_base_thickness
            + road.pavement_subbase_thickness
        )
        camber_slope = getattr(road.placement, "camber_slope", 0.02)
        camber_profile = create_road_camber_profile(
            width=road.road_width,
            thickness=pavement_thick,
            camber_slope=camber_slope,
        )
        swept_mesh = sweep_cross_section_rmf(camber_profile, frames_3d, one_based=True)

        corr_len = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        if road.corridor_length is not None and len(pts) <= 2 and corr_len < 1e-4:
            corr_len = road.corridor_length

        width = road.road_width
        surf_area = width * corr_len
        asphalt_vol = surf_area * road.pavement_surface_thickness
        base_vol = surf_area * road.pavement_base_thickness
        subbase_vol = surf_area * road.pavement_subbase_thickness

        return ResolvedRoad(
            tag=road.tag,
            element=road,
            predefined_type=road.predefined_type,
            road_width=width,
            corridor_length=corr_len,
            lanes_count=road.lanes_count,
            surface_area=surf_area,
            asphalt_volume=asphalt_vol,
            base_volume=base_vol,
            subbase_volume=subbase_vol,
            centerline_points=pts,
            frames_3d=frames_3d,
            swept_mesh=swept_mesh,
            layer=derive_default_layer(road),
        )

    def resolve_pavement(self, pavement: IfcPavement) -> ResolvedPavement:
        z_base = self.get_storey(pavement.placement.storey).elevation if pavement.placement.storey else 0.0
        pts: List[Tuple[float, float, float]] = []
        poly_2d: List[Tuple[float, float]] = []

        if pavement.placement.boundary_grid:
            poly_2d = [self.get_grid_xy(g) for g in pavement.placement.boundary_grid]
        elif pavement.placement.boundary:
            poly_2d = [(float(p[0]), float(p[1])) for p in pavement.placement.boundary]
        elif pavement.placement.from_grid and pavement.placement.to_grid:
            x1, y1 = self.get_grid_xy(pavement.placement.from_grid)
            x2, y2 = self.get_grid_xy(pavement.placement.to_grid)
            x1 += pavement.placement.offset_x
            y1 += pavement.placement.offset_y
            x2 += pavement.placement.offset_x
            y2 += pavement.placement.offset_y
            z = z_base + pavement.placement.offset_z
            pts = [(x1, y1, z), (x2, y2, z)]
        elif pavement.placement.grid:
            gx, gy = self.get_grid_xy(pavement.placement.grid)
            gx += pavement.placement.offset_x
            gy += pavement.placement.offset_y
            z = z_base + pavement.placement.offset_z
            l_val = pavement.length or 10.0
            pts = [(gx, gy, z), (gx + l_val, gy, z)]

        if poly_2d:
            area = shoelace_area(poly_2d)
            xs = [p[0] for p in poly_2d]
            ys = [p[1] for p in poly_2d]
            w_val = max(xs) - min(xs) if xs else 0.0
            l_val = max(ys) - min(ys) if ys else 0.0
        else:
            l_val = pavement.length or (sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)) if len(pts) >= 2 else 0.0)
            w_val = pavement.width or 7.0
            area = pavement.area if pavement.area is not None else (w_val * l_val)

        vol = pavement.volume if pavement.volume is not None else (area * pavement.thickness)

        return ResolvedPavement(
            tag=pavement.tag,
            element=pavement,
            predefined_type=pavement.predefined_type,
            thickness=pavement.thickness,
            width=w_val,
            length=l_val,
            surface_area=area,
            pavement_volume=vol,
            polygon=poly_2d,
            centerline_points=pts,
            layer=derive_default_layer(pavement),
        )

    def resolve_kerb(self, kerb: IfcKerb) -> ResolvedKerb:
        z_base = self.get_storey(kerb.placement.storey).elevation if kerb.placement.storey else 0.0
        pts: List[Tuple[float, float, float]] = []

        if kerb.placement.points:
            for pt in kerb.placement.points:
                pts.append((pt[0] + kerb.placement.offset_x, pt[1] + kerb.placement.offset_y, z_base + pt[2] + kerb.placement.offset_z))
        elif kerb.placement.from_grid and kerb.placement.to_grid:
            x1, y1 = self.get_grid_xy(kerb.placement.from_grid)
            x2, y2 = self.get_grid_xy(kerb.placement.to_grid)
            x1 += kerb.placement.offset_x
            y1 += kerb.placement.offset_y
            x2 += kerb.placement.offset_x
            y2 += kerb.placement.offset_y
            z = z_base + kerb.placement.offset_z
            pts = [(x1, y1, z), (x2, y2, z)]
        elif kerb.placement.grid:
            gx, gy = self.get_grid_xy(kerb.placement.grid)
            gx += kerb.placement.offset_x
            gy += kerb.placement.offset_y
            z = z_base + kerb.placement.offset_z
            l_val = kerb.length or 10.0
            pts = [(gx, gy, z), (gx + l_val, gy, z)]

        length = kerb.length if kerb.length is not None else (sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)) if len(pts) >= 2 else 0.0)
        vol = kerb.width * kerb.height * length

        return ResolvedKerb(
            tag=kerb.tag,
            element=kerb,
            predefined_type=kerb.predefined_type,
            width=kerb.width,
            height=kerb.height,
            length=length,
            concrete_volume=vol,
            centerline_points=pts,
            layer=derive_default_layer(kerb),
        )

    def resolve_impact_protection_device(self, barrier: IfcImpactProtectionDevice) -> ResolvedImpactProtectionDevice:
        z_base = self.get_storey(barrier.placement.storey).elevation if barrier.placement.storey else 0.0
        pts: List[Tuple[float, float, float]] = []

        if barrier.placement.points:
            for pt in barrier.placement.points:
                pts.append((pt[0] + barrier.placement.offset_x, pt[1] + barrier.placement.offset_y, z_base + pt[2] + barrier.placement.offset_z))
        elif barrier.placement.from_grid and barrier.placement.to_grid:
            x1, y1 = self.get_grid_xy(barrier.placement.from_grid)
            x2, y2 = self.get_grid_xy(barrier.placement.to_grid)
            x1 += barrier.placement.offset_x
            y1 += barrier.placement.offset_y
            x2 += barrier.placement.offset_x
            y2 += barrier.placement.offset_y
            z = z_base + barrier.placement.offset_z
            pts = [(x1, y1, z), (x2, y2, z)]
        elif barrier.placement.grid:
            gx, gy = self.get_grid_xy(barrier.placement.grid)
            gx += barrier.placement.offset_x
            gy += barrier.placement.offset_y
            z = z_base + barrier.placement.offset_z
            l_val = barrier.length or 5.0
            pts = [(gx, gy, z), (gx + l_val, gy, z)]

        length = barrier.length if barrier.length is not None else (sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)) if len(pts) >= 2 else 0.0)
        vol = barrier.width * barrier.height * length

        return ResolvedImpactProtectionDevice(
            tag=barrier.tag,
            element=barrier,
            predefined_type=barrier.predefined_type,
            width=barrier.width,
            height=barrier.height,
            length=length,
            volume=vol,
            centerline_points=pts,
            layer=derive_default_layer(barrier),
        )

    def resolve_distribution_chamber(self, chamber: IfcDistributionChamberElement) -> ResolvedDistributionChamberElement:
        z_base = self.get_storey(chamber.placement.storey).elevation if chamber.placement.storey else 0.0
        if chamber.placement.position:
            px, py, pz = chamber.placement.position
        elif chamber.placement.grid:
            gx, gy = self.get_grid_xy(chamber.placement.grid)
            px = gx + chamber.placement.offset_x
            py = gy + chamber.placement.offset_y
            pz = z_base + chamber.placement.offset_z
        else:
            px = chamber.placement.offset_x
            py = chamber.placement.offset_y
            pz = z_base + chamber.placement.offset_z

        w = chamber.width
        l = chamber.length
        h = chamber.height
        t = chamber.wall_thickness

        inner_w = max(w - 2 * t, 0.0)
        inner_l = max(l - 2 * t, 0.0)
        inner_h = max(h - t, 0.0)

        outer_vol = w * l * h
        inner_vol = inner_w * inner_l * inner_h
        conc_vol = outer_vol - inner_vol

        return ResolvedDistributionChamberElement(
            tag=chamber.tag,
            element=chamber,
            predefined_type=chamber.predefined_type,
            width=w,
            length=l,
            height=h,
            wall_thickness=t,
            concrete_volume=conc_vol,
            chamber_volume=inner_vol,
            position=(px, py, pz),
            layer=derive_default_layer(chamber),
        )

    def resolve_bridge(self, bridge: IfcBridge) -> ResolvedBridge:
        z_base = self.get_storey(bridge.placement.storey).elevation if bridge.placement.storey else 0.0

        if bridge.placement.from_grid and bridge.placement.to_grid:
            x1, y1 = self.get_grid_xy(bridge.placement.from_grid)
            x2, y2 = self.get_grid_xy(bridge.placement.to_grid)
            x1 += bridge.placement.offset_x
            y1 += bridge.placement.offset_y
            x2 += bridge.placement.offset_x
            y2 += bridge.placement.offset_y
            z = z_base + bridge.placement.offset_z
            span = math.hypot(x2 - x1, y2 - y1)
            if span <= 0:
                span = bridge.span_length
            deck_pos = ((x1 + x2) / 2.0, (y1 + y2) / 2.0, z)
        elif bridge.placement.grid:
            gx, gy = self.get_grid_xy(bridge.placement.grid)
            gx += bridge.placement.offset_x
            gy += bridge.placement.offset_y
            z = z_base + bridge.placement.offset_z
            deck_pos = (gx, gy, z)
            span = bridge.span_length
        else:
            z = z_base + bridge.placement.offset_z
            deck_pos = (bridge.placement.offset_x, bridge.placement.offset_y, z)
            span = bridge.span_length

        width = bridge.deck_width
        thick = bridge.deck_thickness
        deck_vol = span * width * thick

        pier_cnt = max(1, bridge.pier_count)
        pier_h = bridge.pier_height
        pier_dia = bridge.pier_diameter or 1.0

        if bridge.pier_shape == "RECTANGULAR":
            p_w = bridge.pier_width or pier_dia
            p_d = bridge.pier_depth or pier_dia
            vol_per_pier = p_w * p_d * pier_h
            pier_surf_area = (2.0 * (p_w + p_d)) * pier_h
        else:
            vol_per_pier = math.pi * ((pier_dia / 2.0) ** 2) * pier_h
            pier_surf_area = math.pi * pier_dia * pier_h

        piers_vol = pier_cnt * vol_per_pier
        total_vol = deck_vol + piers_vol

        deck_formwork = (span * width) + (2.0 * span * thick) + (2.0 * width * thick)
        piers_formwork = pier_cnt * pier_surf_area
        total_formwork = deck_formwork + piers_formwork

        pier_positions: List[Tuple[float, float, float]] = []
        for i in range(pier_cnt):
            frac = 0.5 if pier_cnt == 1 else i / (pier_cnt - 1)
            px = deck_pos[0] + (frac - 0.5) * span
            py = deck_pos[1]
            pz = deck_pos[2] - thick / 2.0 - pier_h / 2.0
            pier_positions.append((px, py, pz))

        return ResolvedBridge(
            tag=bridge.tag,
            element=bridge,
            predefined_type=bridge.predefined_type,
            span_length=span,
            deck_width=width,
            deck_thickness=thick,
            pier_height=pier_h,
            pier_count=pier_cnt,
            deck_concrete_volume=deck_vol,
            piers_concrete_volume=piers_vol,
            total_concrete_volume=total_vol,
            formwork_area=total_formwork,
            deck_position=deck_pos,
            pier_positions=pier_positions,
            layer=derive_default_layer(bridge),
        )

    def _extract_placement_centerline(self, placement: Any) -> List[Tuple[float, float, float]]:
        z_base = self.get_storey(placement.storey).elevation if placement.storey else 0.0
        pts: List[Tuple[float, float, float]] = []

        if placement.points:
            for pt in placement.points:
                pts.append((pt.x + placement.offset_x, pt.y + placement.offset_y, z_base + pt.z + placement.offset_z))
        elif placement.from_grid and placement.to_grid:
            x1, y1 = self.get_grid_xy(placement.from_grid)
            x2, y2 = self.get_grid_xy(placement.to_grid)
            x1 += placement.offset_x
            y1 += placement.offset_y
            x2 += placement.offset_x
            y2 += placement.offset_y
            z = z_base + placement.offset_z
            pts = [(x1, y1, z), (x2, y2, z)]
        elif placement.grid:
            gx, gy = self.get_grid_xy(placement.grid)
            gx += placement.offset_x
            gy += placement.offset_y
            z = z_base + placement.offset_z
            pts = [(gx, gy, z), (gx + 10.0, gy, z)]
        else:
            z = z_base + placement.offset_z
            pts = [(placement.offset_x, placement.offset_y, z), (placement.offset_x + 10.0, placement.offset_y, z)]
        return pts

    def resolve_railway(self, rw: IfcRailway) -> ResolvedRailway:
        pts = self._extract_placement_centerline(rw.placement)
        tot_length = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        return ResolvedRailway(
            tag=rw.tag,
            element=rw,
            predefined_type=rw.predefined_type,
            track_gauge=rw.track_gauge,
            total_length=tot_length,
            centerline_points=pts,
            layer=derive_default_layer(rw),
        )

    def resolve_railway_part(self, rwp: IfcRailwayPart) -> ResolvedRailwayPart:
        pts = self._extract_placement_centerline(rwp.placement)
        tot_length = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        return ResolvedRailwayPart(
            tag=rwp.tag,
            element=rwp,
            predefined_type=rwp.predefined_type,
            total_length=tot_length,
            centerline_points=pts,
            layer=derive_default_layer(rwp),
        )

    def resolve_track_element(self, te: IfcTrackElement) -> ResolvedTrackElement:
        pts = self._extract_placement_centerline(te.placement)
        tot_length = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        gauge = te.gauge or 1.435
        half_g = gauge / 2.0

        left_rail_pts: List[Tuple[float, float, float]] = []
        right_rail_pts: List[Tuple[float, float, float]] = []
        sleepers: List[ResolvedSleeper] = []

        # Generate left and right rail parallel offsets and sleeper positions along centerline
        for i in range(len(pts) - 1):
            p1 = pts[i]
            p2 = pts[i + 1]
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]
            dz = p2[2] - p1[2]
            seg_len = math.dist(p1, p2)
            if seg_len < 1e-6:
                continue

            # Unit tangent and perpendicular vectors in horizontal plane
            ux = dx / seg_len
            uy = dy / seg_len
            nx = -uy
            ny = ux
            yaw = math.atan2(dy, dx)

            # Left/Right rail points
            l1 = (p1[0] - nx * half_g, p1[1] - ny * half_g, p1[2])
            r1 = (p1[0] + nx * half_g, p1[1] + ny * half_g, p1[2])
            if not left_rail_pts:
                left_rail_pts.append(l1)
                right_rail_pts.append(r1)

            l2 = (p2[0] - nx * half_g, p2[1] - ny * half_g, p2[2])
            r2 = (p2[0] + nx * half_g, p2[1] + ny * half_g, p2[2])
            left_rail_pts.append(l2)
            right_rail_pts.append(r2)

            # Sleepers repetitive placement
            spacing = te.sleeper_spacing if te.sleeper_spacing > 0 else 0.60
            n_sleepers = max(1, int(round(seg_len / spacing)))
            for k in range(n_sleepers):
                frac = k / float(n_sleepers)
                sx = p1[0] + frac * dx
                sy = p1[1] + frac * dy
                sz = p1[2] + frac * dz
                sleepers.append(ResolvedSleeper(
                    tag=f"{te.tag}-Sleeper-{len(sleepers) + 1}",
                    position=(sx, sy, sz - te.sleeper_height / 2.0),
                    rotation_yaw=yaw,
                    length=te.sleeper_length,
                    width=te.sleeper_width,
                    height=te.sleeper_height,
                ))

        rail_type = te.predefined_type.upper()
        # For TURNOUT / SWITCH, compute dual/diverging track profile or angle
        if rail_type in ("TURNOUT", "SWITCH", "DERAILER"):
            turnout_ang = te.turnout_angle if te.turnout_angle is not None else 0.10  # rad
            # Add diverging turnout rail extension
            if len(pts) >= 2:
                last_p = pts[-1]
                p_prev = pts[-2]
                dx = last_p[0] - p_prev[0]
                dy = last_p[1] - p_prev[1]
                yaw = math.atan2(dy, dx)
                div_yaw = yaw + turnout_ang
                div_len = 10.0
                div_p = (last_p[0] + div_len * math.cos(div_yaw), last_p[1] + div_len * math.sin(div_yaw), last_p[2])
                pts.append(div_p)

        total_rail_len = tot_length * 2.0
        rail_weight = te.rail_weight_kg_m or 60.0
        total_rail_wt_kg = total_rail_len * rail_weight

        # Ballast prism volume calculation (subgrade volume per meter of track)
        ballast_width = gauge + 1.20
        ballast_depth = 0.35
        ballast_vol = tot_length * ballast_width * ballast_depth

        return ResolvedTrackElement(
            tag=te.tag,
            element=te,
            predefined_type=te.predefined_type,
            gauge=gauge,
            rail_profile=te.rail_profile or "UIC60",
            rail_weight_kg_m=rail_weight,
            track_length=tot_length,
            total_rail_length=total_rail_len,
            total_rail_weight_kg=total_rail_wt_kg,
            left_rail_points=left_rail_pts,
            right_rail_points=right_rail_pts,
            sleepers=sleepers,
            sleepers_count=len(sleepers),
            ballast_volume=ballast_vol,
            centerline_points=pts,
            layer=derive_default_layer(te),
        )

    def resolve_bridge_part(self, bridge_part: IfcBridgePart) -> ResolvedBridgePart:
        z_base = self.get_storey(bridge_part.placement.storey).elevation if bridge_part.placement.storey else 0.0

        if bridge_part.placement.position:
            px, py, pz = bridge_part.placement.position
            pos = (px, py, z_base + pz)
            span = bridge_part.span_length or 20.0
        elif bridge_part.placement.from_grid and bridge_part.placement.to_grid:
            x1, y1 = self.get_grid_xy(bridge_part.placement.from_grid)
            x2, y2 = self.get_grid_xy(bridge_part.placement.to_grid)
            x1 += bridge_part.placement.offset_x
            y1 += bridge_part.placement.offset_y
            x2 += bridge_part.placement.offset_x
            y2 += bridge_part.placement.offset_y
            z = z_base + bridge_part.placement.offset_z
            span = math.hypot(x2 - x1, y2 - y1)
            if span <= 0:
                span = bridge_part.span_length or 20.0
            pos = ((x1 + x2) / 2.0, (y1 + y2) / 2.0, z)
        elif bridge_part.placement.grid:
            gx, gy = self.get_grid_xy(bridge_part.placement.grid)
            gx += bridge_part.placement.offset_x
            gy += bridge_part.placement.offset_y
            z = z_base + bridge_part.placement.offset_z
            pos = (gx, gy, z)
            span = bridge_part.span_length or 20.0
        else:
            z = z_base + bridge_part.placement.offset_z
            pos = (bridge_part.placement.offset_x, bridge_part.placement.offset_y, z)
            span = bridge_part.span_length or 20.0

        width = bridge_part.part_width or 10.0
        thick = bridge_part.part_thickness or 0.30
        height = bridge_part.part_height or 2.0

        conc_vol = span * width * thick
        formwork = (span * width) + (2.0 * span * thick) + (2.0 * width * thick)

        return ResolvedBridgePart(
            tag=bridge_part.tag,
            element=bridge_part,
            predefined_type=bridge_part.predefined_type,
            bridge_tag=bridge_part.bridge,
            span_length=span,
            width=width,
            thickness=thick,
            height=height,
            concrete_volume=conc_vol,
            formwork_area=formwork,
            position=pos,
            layer=derive_default_layer(bridge_part),
        )

    def resolve_marine_facility(self, facility: IfcMarineFacility) -> ResolvedMarineFacility:
        st_elev = 0.0
        if facility.placement and facility.placement.storey and facility.placement.storey in self.storeys:
            st_elev = self.storeys[facility.placement.storey].elevation

        site_elev = facility.elevation if facility.elevation is not None else 0.0
        if facility.placement and facility.placement.elevation is not None:
            site_elev = facility.placement.elevation
        elif facility.placement and facility.placement.offset_z:
            site_elev = st_elev + facility.placement.offset_z
        else:
            site_elev = site_elev + st_elev

        off_x = facility.placement.offset_x if facility.placement else 0.0
        off_y = facility.placement.offset_y if facility.placement else 0.0

        b_coords = facility.boundary or (facility.placement.boundary if facility.placement else None) or []

        return ResolvedMarineFacility(
            tag=facility.tag,
            element=facility,
            name=facility.name or facility.tag,
            predefined_type=facility.predefined_type,
            site_elevation=site_elev,
            boundary_coordinates=b_coords,
            position=(off_x, off_y, site_elev),
            layer=derive_default_layer(facility),
        )

    def resolve_discrete_accessory(self, da: IfcDiscreteAccessory) -> ResolvedDiscreteAccessory:
        z_base = self.get_storey(da.placement.storey).elevation if da.placement and da.placement.storey else 0.0

        if da.placement and da.placement.position:
            px, py, pz = da.placement.position
            pos = (px, py, z_base + pz)
        elif da.placement and da.placement.grid:
            gx, gy = self.get_grid_xy(da.placement.grid)
            gx += da.placement.offset_x
            gy += da.placement.offset_y
            z = z_base + da.placement.offset_z
            pos = (gx, gy, z)
        else:
            off_x = da.placement.offset_x if da.placement else 0.0
            off_y = da.placement.offset_y if da.placement else 0.0
            off_z = da.placement.offset_z if da.placement else 0.0
            pos = (off_x, off_y, z_base + off_z)

        rot_val = da.placement.rotation if da.placement and da.placement.rotation is not None else (0.0, 0.0, 0.0)
        if isinstance(rot_val, (int, float)):
            rot = (0.0, 0.0, float(rot_val))
        elif isinstance(rot_val, (list, tuple)) and len(rot_val) >= 3:
            rot = (float(rot_val[0]), float(rot_val[1]), float(rot_val[2]))
        else:
            rot = (0.0, 0.0, 0.0)

        w = da.width if da.width > 0 else 0.20
        d = da.depth if da.depth > 0 else 0.20
        h = da.height if da.height > 0 else 0.30

        hw, hd, hh = w / 2.0, d / 2.0, h / 2.0
        bbox = {
            "min_x": pos[0] - hw,
            "max_x": pos[0] + hw,
            "min_y": pos[1] - hd,
            "max_y": pos[1] + hd,
            "min_z": pos[2],
            "max_z": pos[2] + h,
            "width": w,
            "depth": d,
            "height": h,
        }

        return ResolvedDiscreteAccessory(
            tag=da.tag,
            element=da,
            predefined_type=da.predefined_type,
            width=w,
            depth=d,
            height=h,
            position=pos,
            rotation=rot,
            bounding_box=bbox,
            layer=da.layer or "structure/accessories",
        )

    def resolve_bearing(self, bearing: IfcBearing) -> ResolvedBearing:
        z_base = self.get_storey(bearing.placement.storey).elevation if bearing.placement.storey else 0.0

        if bearing.placement.position:
            px, py, pz = bearing.placement.position
            pos = (px, py, z_base + pz)
        elif bearing.placement.grid:
            gx, gy = self.get_grid_xy(bearing.placement.grid)
            gx += bearing.placement.offset_x
            gy += bearing.placement.offset_y
            z = z_base + bearing.placement.offset_z
            pos = (gx, gy, z)
        else:
            z = z_base + bearing.placement.offset_z
            pos = (bearing.placement.offset_x, bearing.placement.offset_y, z)

        return ResolvedBearing(
            tag=bearing.tag,
            element=bearing,
            predefined_type=bearing.predefined_type,
            bridge_part_tag=bearing.bridge_part,
            width=bearing.width,
            depth=bearing.depth,
            height=bearing.height,
            position=pos,
            layer=derive_default_layer(bearing),
        )

    def resolve_mooring_device(self, md: IfcMooringDevice) -> ResolvedMooringDevice:
        z_base = self.get_storey(md.placement.storey).elevation if md.placement.storey else 0.0

        height_m = md.height_mm / 1000.0
        length_m = md.length_mm / 1000.0

        if md.fender_type in ("CONE", "CELL"):
            projection_m = height_m
        elif md.fender_type == "CYLINDRICAL":
            projection_m = height_m
        else:  # ARCH
            projection_m = height_m * 0.80

        frontal_panel_area = (length_m * height_m) if md.frontal_panel else 0.0

        quay_tag = md.quay_wall or md.marine_part or md.placement.quay_wall or md.placement.marine_part
        quay_part = None
        if quay_tag and hasattr(self, "_resolved_marine_parts"):
            quay_part = self._resolved_marine_parts.get(quay_tag)

        rot_deg = 0.0
        if md.placement.rotation is not None:
            if isinstance(md.placement.rotation, (int, float)):
                rot_deg = float(md.placement.rotation)
            elif isinstance(md.placement.rotation, (list, tuple)) and len(md.placement.rotation) >= 3:
                rot_deg = float(md.placement.rotation[2])

        pos = (0.0, 0.0, 0.0)
        normal_vec = (0.0, -1.0, 0.0)

        face = (md.placement.face or "FRONT").upper()

        ptype = str(md.predefined_type).upper()
        cap_tons = md.capacity_tons or (50.0 if ptype == "BOLLARD" else (10.0 if ptype == "CLEAT" else 0.0))
        base_w = md.base_plate_width or (0.60 if ptype == "BOLLARD" else (0.30 if ptype == "CLEAT" else 0.60))
        base_l = md.base_plate_length or (0.60 if ptype == "BOLLARD" else (0.50 if ptype == "CLEAT" else 0.60))
        bolts_cnt = md.anchor_bolts_count or (4 if ptype == "BOLLARD" else (2 if ptype == "CLEAT" else 4))
        bollard_t = md.bollard_type or (("TEE" if ptype == "BOLLARD" else "CLEAT") if ptype in ("BOLLARD", "CLEAT") else None)

        if quay_part:
            qx, qy, qz = quay_part.position
            L = quay_part.length
            W = quay_part.width
            deck_elev = quay_part.deck_elevation

            if ptype in ("BOLLARD", "CLEAT"):
                z_mount = qz + deck_elev + md.placement.offset_z
                if face in ("FRONT", "SOUTH"):
                    pos = (
                        qx + md.placement.offset_x,
                        qy - W / 2.0 + (base_w / 2.0) + md.placement.offset_y,
                        z_mount,
                    )
                    normal_vec = (0.0, -1.0, 0.0)
                    rot_deg = 0.0
                elif face in ("BACK", "NORTH"):
                    pos = (
                        qx + md.placement.offset_x,
                        qy + W / 2.0 - (base_w / 2.0) + md.placement.offset_y,
                        z_mount,
                    )
                    normal_vec = (0.0, 1.0, 0.0)
                    rot_deg = 180.0
                elif face in ("LEFT", "WEST"):
                    pos = (
                        qx - L / 2.0 + (base_l / 2.0) + md.placement.offset_x,
                        qy + md.placement.offset_y,
                        z_mount,
                    )
                    normal_vec = (-1.0, 0.0, 0.0)
                    rot_deg = 270.0
                elif face in ("RIGHT", "EAST"):
                    pos = (
                        qx + L / 2.0 - (base_l / 2.0) + md.placement.offset_x,
                        qy + md.placement.offset_y,
                        z_mount,
                    )
                    normal_vec = (1.0, 0.0, 0.0)
                    rot_deg = 90.0
                else:
                    pos = (
                        qx + md.placement.offset_x,
                        qy - W / 2.0 + (base_w / 2.0) + md.placement.offset_y,
                        z_mount,
                    )
                    normal_vec = (0.0, -1.0, 0.0)
                    rot_deg = 0.0
            else:
                z_mount = qz + deck_elev - (height_m / 2.0) + md.placement.offset_z
                if face in ("FRONT", "SOUTH"):
                    pos = (
                        qx + md.placement.offset_x,
                        qy - W / 2.0 + md.placement.offset_y,
                        z_mount,
                    )
                    normal_vec = (0.0, -1.0, 0.0)
                    rot_deg = 0.0
                elif face in ("BACK", "NORTH"):
                    pos = (
                        qx + md.placement.offset_x,
                        qy + W / 2.0 + md.placement.offset_y,
                        z_mount,
                    )
                    normal_vec = (0.0, 1.0, 0.0)
                    rot_deg = 180.0
                elif face in ("LEFT", "WEST"):
                    pos = (
                        qx - L / 2.0 + md.placement.offset_x,
                        qy + md.placement.offset_y,
                        z_mount,
                    )
                    normal_vec = (-1.0, 0.0, 0.0)
                    rot_deg = 270.0
                elif face in ("RIGHT", "EAST"):
                    pos = (
                        qx + L / 2.0 + md.placement.offset_x,
                        qy + md.placement.offset_y,
                        z_mount,
                    )
                    normal_vec = (1.0, 0.0, 0.0)
                    rot_deg = 90.0
                else:
                    pos = (
                        qx + md.placement.offset_x,
                        qy - W / 2.0 + md.placement.offset_y,
                        z_mount,
                    )
                    normal_vec = (0.0, -1.0, 0.0)
                    rot_deg = 0.0

            if md.placement.rotation is not None:
                rot_deg = float(md.placement.rotation) if isinstance(md.placement.rotation, (int, float)) else float(md.placement.rotation[2])
        elif md.placement.position:
            px, py, pz = md.placement.position
            pos = (px, py, z_base + pz)
            rad = math.radians(rot_deg)
            normal_vec = (-math.sin(rad), -math.cos(rad), 0.0)
        elif md.placement.grid:
            gx, gy = self.get_grid_xy(md.placement.grid)
            gx += md.placement.offset_x
            gy += md.placement.offset_y
            z = z_base + md.placement.offset_z
            pos = (gx, gy, z)
            rad = math.radians(rot_deg)
            normal_vec = (-math.sin(rad), -math.cos(rad), 0.0)
        else:
            z = z_base + md.placement.offset_z
            pos = (md.placement.offset_x, md.placement.offset_y, z)
            rad = math.radians(rot_deg)
            normal_vec = (-math.sin(rad), -math.cos(rad), 0.0)

        return ResolvedMooringDevice(
            tag=md.tag,
            element=md,
            predefined_type=md.predefined_type,
            fender_type=md.fender_type,
            bollard_type=bollard_t,
            capacity_tons=cap_tons,
            base_plate_width=base_w,
            base_plate_length=base_l,
            anchor_bolts_count=bolts_cnt,
            height_mm=md.height_mm,
            length_mm=md.length_mm,
            height_m=height_m,
            length_m=length_m,
            projection_m=projection_m,
            frontal_panel=md.frontal_panel,
            frontal_panel_area=frontal_panel_area,
            position=pos,
            normal_vector=normal_vec,
            rotation=rot_deg,
            quay_wall_tag=quay_tag,
            layer=derive_default_layer(md),
        )

    def resolve_marine_part(self, marine_part: IfcMarinePart) -> ResolvedMarinePart:
        z_base = self.get_storey(marine_part.placement.storey).elevation if marine_part.placement.storey else 0.0

        rot_deg = 0.0
        if marine_part.placement.rotation is not None:
            if isinstance(marine_part.placement.rotation, (int, float)):
                rot_deg = float(marine_part.placement.rotation)
            elif isinstance(marine_part.placement.rotation, (list, tuple)) and len(marine_part.placement.rotation) >= 3:
                rot_deg = float(marine_part.placement.rotation[2])

        if marine_part.placement.position:
            px, py, pz = marine_part.placement.position
            pos = (px, py, z_base + pz)
        elif marine_part.placement.from_grid and marine_part.placement.to_grid:
            x1, y1 = self.get_grid_xy(marine_part.placement.from_grid)
            x2, y2 = self.get_grid_xy(marine_part.placement.to_grid)
            x1 += marine_part.placement.offset_x
            y1 += marine_part.placement.offset_y
            x2 += marine_part.placement.offset_x
            y2 += marine_part.placement.offset_y
            z = z_base + marine_part.placement.offset_z
            pos = ((x1 + x2) / 2.0, (y1 + y2) / 2.0, z)
            if marine_part.placement.rotation is None:
                rot_deg = math.degrees(math.atan2(y2 - y1, x2 - x1))
        elif marine_part.placement.grid:
            gx, gy = self.get_grid_xy(marine_part.placement.grid)
            gx += marine_part.placement.offset_x
            gy += marine_part.placement.offset_y
            z = z_base + marine_part.placement.offset_z
            pos = (gx, gy, z)
        else:
            z = z_base + marine_part.placement.offset_z
            pos = (marine_part.placement.offset_x, marine_part.placement.offset_y, z)

        L = marine_part.length
        ptype = marine_part.predefined_type.upper() if marine_part.predefined_type else "BERTH"

        if ptype in ("SEAWALL", "GROYNE"):
            wall_h = marine_part.wall_height or marine_part.depth or 5.0
            base_w = marine_part.base_width or marine_part.width or 3.0
            crest_w = marine_part.crest_width or (base_w * 0.5)
            parapet_h = marine_part.parapet_height or 0.0

            if parapet_h > 0:
                wall_profile = [
                    (-base_w / 2.0, 0.0),
                    (base_w / 2.0, 0.0),
                    (crest_w / 2.0, wall_h),
                    (crest_w / 2.0, wall_h + parapet_h),
                    (-crest_w / 2.0 - 0.2, wall_h + parapet_h),
                    (-crest_w / 2.0, wall_h),
                ]
            else:
                wall_profile = [
                    (-base_w / 2.0, 0.0),
                    (base_w / 2.0, 0.0),
                    (crest_w / 2.0, wall_h),
                    (-crest_w / 2.0, wall_h),
                ]

            n_pts = len(wall_profile)
            sec_area = 0.0
            for i in range(n_pts):
                j = (i + 1) % n_pts
                sec_area += wall_profile[i][0] * wall_profile[j][1]
                sec_area -= wall_profile[j][0] * wall_profile[i][1]
            sec_area = abs(sec_area) / 2.0

            conc_vol = sec_area * L

            front_len = 0.0
            if parapet_h > 0:
                front_len += math.hypot(-crest_w / 2.0 - (-base_w / 2.0), wall_h - 0.0)
                front_len += math.hypot(-0.2, parapet_h)
                front_len += (crest_w + 0.2)
            else:
                front_len += math.hypot(-crest_w / 2.0 - (-base_w / 2.0), wall_h - 0.0)
                front_len += crest_w

            rear_len = math.hypot(crest_w / 2.0 - base_w / 2.0, wall_h + parapet_h)
            formwork = (front_len + rear_len) * L + 2.0 * sec_area

            key_w = base_w * 0.5
            key_h = max(0.5, wall_h * 0.2)
            key_trench_vol = key_w * key_h * L

            rad = math.radians(rot_deg)
            cos_a = math.cos(rad)
            sin_a = math.sin(rad)

            local_corners = [
                (-L / 2.0, -base_w / 2.0),
                (L / 2.0, -base_w / 2.0),
                (L / 2.0, base_w / 2.0),
                (-L / 2.0, base_w / 2.0),
            ]
            z_deck = pos[2] + marine_part.deck_elevation
            deck_boundary = []
            for lx, ly in local_corners:
                gx = pos[0] + (lx * cos_a - ly * sin_a)
                gy = pos[1] + (lx * sin_a + ly * cos_a)
                deck_boundary.append((gx, gy, z_deck))

            return ResolvedMarinePart(
                tag=marine_part.tag,
                element=marine_part,
                predefined_type=ptype,
                length=L,
                width=base_w,
                deck_thickness=wall_h,
                deck_elevation=marine_part.deck_elevation,
                depth=marine_part.depth,
                wall_height=wall_h,
                crest_width=crest_w,
                base_width=base_w,
                parapet_height=parapet_h,
                position=pos,
                rotation_angle=rot_deg,
                deck_boundary=deck_boundary,
                piles=[],
                concrete_volume=conc_vol,
                formwork_area=formwork,
                foundation_key_trench_volume=key_trench_vol,
                wall_profile_points=wall_profile,
                pile_count=0,
                pile_total_length=0.0,
                layer=marine_part.layer or derive_default_layer(marine_part),
            )

        crest_w = marine_part.crest_width if marine_part.crest_width is not None else marine_part.width
        crest_elev = marine_part.crest_elevation if marine_part.crest_elevation is not None else marine_part.deck_elevation
        W = marine_part.width
        t = marine_part.deck_thickness
        deck_elev = marine_part.deck_elevation
        depth = marine_part.depth
        slope_r = marine_part.slope_ratio if marine_part.slope_ratio is not None else 1.5

        if ptype in ("BREAKWATER", "REVETMENT"):
            H = depth + crest_elev if (depth + crest_elev) > 0 else depth
            if marine_part.base_width is not None:
                base_w = marine_part.base_width
            else:
                base_w = crest_w + 2.0 * H * slope_r

            xs_area = ((crest_w + base_w) / 2.0) * H
            core_rock_vol = xs_area * L
            conc_vol = 0.0
            formwork = 0.0
            W = crest_w
            t = 0.0
        else:
            base_w = crest_w
            H = depth
            xs_area = crest_w * marine_part.deck_thickness
            core_rock_vol = 0.0
            W = marine_part.width
            t = marine_part.deck_thickness
            conc_vol = L * W * t
            formwork = (L * W) + 2.0 * (L * t) + 2.0 * (W * t)

        rad = math.radians(rot_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)

        local_corners = [
            (-L / 2.0, -W / 2.0),
            (L / 2.0, -W / 2.0),
            (L / 2.0, W / 2.0),
            (-L / 2.0, W / 2.0),
        ]
        z_deck = pos[2] + crest_elev
        deck_boundary = []
        for lx, ly in local_corners:
            gx = pos[0] + (lx * cos_a - ly * sin_a)
            gy = pos[1] + (lx * sin_a + ly * cos_a)
            deck_boundary.append((gx, gy, z_deck))

        resolved_piles: List[ResolvedPile] = []
        if marine_part.piles and marine_part.piles.count > 0:
            p_cnt = marine_part.piles.count
            p_len = marine_part.piles.length
            p_dim = 0.40
            p_shape = "CIRCULAR"
            if marine_part.piles.profile:
                p_dim = (
                    marine_part.piles.profile.dimension
                    or marine_part.piles.profile.diameter
                    or (marine_part.piles.profile.radius * 2.0 if marine_part.piles.profile.radius else None)
                    or marine_part.piles.profile.width
                    or 0.40
                )
                p_shape = marine_part.piles.profile.shape or "CIRCULAR"

            cols = max(1, math.ceil(math.sqrt(p_cnt)))
            rows = max(1, math.ceil(p_cnt / cols))

            dx = (L * 0.8) / max(1, cols - 1) if cols > 1 else 0.0
            dy = (W * 0.8) / max(1, rows - 1) if rows > 1 else 0.0

            start_x = -(cols - 1) * dx / 2.0 if cols > 1 else 0.0
            start_y = -(rows - 1) * dy / 2.0 if rows > 1 else 0.0

            pile_idx = 0
            for r in range(rows):
                for c in range(cols):
                    if pile_idx >= p_cnt:
                        break
                    lx = start_x + c * dx
                    ly = start_y + r * dy
                    px = pos[0] + (lx * cos_a - ly * sin_a)
                    py = pos[1] + (lx * sin_a + ly * cos_a)
                    pz = z_deck
                    resolved_piles.append(
                        ResolvedPile(
                            tag=f"{marine_part.tag}-PILE-{pile_idx + 1}",
                            position=(px, py, pz),
                            length=p_len,
                            dimension=p_dim,
                            shape=p_shape,
                            material=marine_part.piles.material or marine_part.material,
                            layer=f"{marine_part.layer or 'civil/infrastructure/marine'}/piles",
                        )
                    )
                    pile_idx += 1

        chamber_L = getattr(marine_part, "chamber_length", 100.0) or 100.0
        chamber_W = getattr(marine_part, "chamber_width", 16.0) or 16.0
        wall_H = marine_part.wall_height if marine_part.wall_height is not None else (12.0 if ptype in ("LOCK", "CANAL") else 0.0)
        wall_T = getattr(marine_part, "wall_thickness", 2.5) or 2.5
        invert_T = getattr(marine_part, "invert_thickness", 2.0) or 2.0

        water_vol = 0.0
        u_profile: List[Tuple[float, float]] = []

        dock_L = marine_part.dock_length or L
        dock_W = marine_part.dock_width or W
        dock_D = marine_part.dock_depth or depth
        slope = marine_part.floor_slope or 0.0
        sill_elev = marine_part.sill_elevation or 0.0
        dock_floor_conc = 0.0
        dock_wall_conc = 0.0
        basin_excav = 0.0

        if ptype in ("LOCK", "CANAL"):
            L = chamber_L
            outer_W = chamber_W + 2.0 * wall_T
            total_H = wall_H + invert_T
            W = outer_W

            # 2D U-channel profile coordinates in local XY plane centered at (0,0)
            x_left_out = -outer_W / 2.0
            x_right_out = outer_W / 2.0
            x_left_in = -chamber_W / 2.0
            x_right_in = chamber_W / 2.0

            y_bottom_out = -total_H / 2.0
            y_top = total_H / 2.0
            y_invert_top = y_bottom_out + invert_T

            u_profile = [
                (x_left_out, y_bottom_out),
                (x_right_out, y_bottom_out),
                (x_right_out, y_top),
                (x_right_in, y_top),
                (x_right_in, y_invert_top),
                (x_left_in, y_invert_top),
                (x_left_in, y_top),
                (x_left_out, y_top),
            ]

            section_area = (outer_W * total_H) - (chamber_W * wall_H)
            conc_vol = section_area * chamber_L
            water_vol = chamber_L * chamber_W * wall_H

            # Formwork calculation for lock chamber
            formwork = ((chamber_W + 2.0 * wall_H) * chamber_L) + (2.0 * total_H * chamber_L) + (2.0 * section_area) + (outer_W * chamber_L)
        elif ptype in ("DRYDOCK", "SLIPWAY"):
            inclined_length = dock_L * math.sqrt(1.0 + slope * slope) if slope > 0 else dock_L
            dock_floor_conc = inclined_length * dock_W * t
            wall_thk = t
            dock_wall_conc = (2.0 * dock_L + dock_W) * dock_D * wall_thk
            conc_vol = dock_floor_conc + dock_wall_conc

            avg_depth = dock_D + 0.5 * slope * dock_L
            basin_excav = dock_L * dock_W * avg_depth
            formwork = (dock_L * dock_W) + 2.0 * (dock_L * dock_D) + (dock_W * dock_D)
        p_total_len = sum(p.length for p in resolved_piles)

        return ResolvedMarinePart(
            tag=marine_part.tag,
            element=marine_part,
            predefined_type=marine_part.predefined_type,
            length=L,
            width=W,
            deck_thickness=t,
            deck_elevation=crest_elev,
            depth=depth,
            crest_width=crest_w,
            crest_elevation=crest_elev,
            base_width=base_w,
            slope_ratio=slope_r,
            armor_weight_tons=marine_part.armor_weight_tons,
            core_rock_volume=core_rock_vol,
            cross_section_area=xs_area,
            chamber_length=chamber_L,
            chamber_width=chamber_W,
            wall_height=wall_H,
            wall_thickness=wall_T,
            invert_thickness=invert_T,
            chamber_water_volume=water_vol,
            u_channel_profile_points=u_profile,
            dock_length=dock_L,
            dock_width=dock_W,
            dock_depth=dock_D,
            floor_slope=slope,
            sill_elevation=sill_elev,
            position=pos,
            rotation_angle=rot_deg,
            deck_boundary=deck_boundary,
            piles=resolved_piles,
            concrete_volume=conc_vol,
            dock_floor_concrete_volume=dock_floor_conc,
            dock_wall_concrete_volume=dock_wall_conc,
            basin_excavation_volume=basin_excav,
            formwork_area=formwork,
            pile_count=len(resolved_piles),
            pile_total_length=p_total_len,
            layer=marine_part.layer or derive_default_layer(marine_part),
        )

    def resolve_navigation_element(self, nav_elem: IfcNavigationElement) -> ResolvedNavigationElement:
        z_base = self.get_storey(nav_elem.placement.storey).elevation if nav_elem.placement.storey else 0.0

        rot_deg = 0.0
        if nav_elem.placement.rotation is not None:
            if isinstance(nav_elem.placement.rotation, (int, float)):
                rot_deg = float(nav_elem.placement.rotation)
            elif isinstance(nav_elem.placement.rotation, (list, tuple)) and len(nav_elem.placement.rotation) >= 3:
                rot_deg = float(nav_elem.placement.rotation[2])

        if nav_elem.placement.position:
            px, py, pz = nav_elem.placement.position
            pos = (px, py, z_base + pz)
        elif nav_elem.placement.from_grid and nav_elem.placement.to_grid:
            x1, y1 = self.get_grid_xy(nav_elem.placement.from_grid)
            x2, y2 = self.get_grid_xy(nav_elem.placement.to_grid)
            x1 += nav_elem.placement.offset_x
            y1 += nav_elem.placement.offset_y
            x2 += nav_elem.placement.offset_x
            y2 += nav_elem.placement.offset_y
            z = z_base + nav_elem.placement.offset_z
            pos = ((x1 + x2) / 2.0, (y1 + y2) / 2.0, z)
            if nav_elem.placement.rotation is None:
                rot_deg = math.degrees(math.atan2(y2 - y1, x2 - x1))
        elif nav_elem.placement.grid:
            gx, gy = self.get_grid_xy(nav_elem.placement.grid)
            gx += nav_elem.placement.offset_x
            gy += nav_elem.placement.offset_y
            z = z_base + nav_elem.placement.offset_z
            pos = (gx, gy, z)
        else:
            z = z_base + nav_elem.placement.offset_z
            pos = (nav_elem.placement.offset_x, nav_elem.placement.offset_y, z)

        fh = nav_elem.focal_height
        chain_len = nav_elem.anchor_chain_length if nav_elem.anchor_chain_length is not None else 20.0
        ptype = nav_elem.predefined_type.upper()

        buoy_dia = 2.0 if ptype == "BUOY" else 1.0
        mast_h = fh if ptype in ("BEACON", "LIGHT") else max(1.5, fh * 0.5)

        return ResolvedNavigationElement(
            tag=nav_elem.tag,
            element=nav_elem,
            predefined_type=nav_elem.predefined_type,
            focal_height=fh,
            light_color=nav_elem.light_color,
            nominal_range_nm=nav_elem.nominal_range_nm,
            anchor_chain_length=chain_len,
            position=pos,
            rotation_angle=rot_deg,
            mast_height=mast_h,
            buoy_diameter=buoy_dia,
            layer=nav_elem.layer or derive_default_layer(nav_elem),
        )

    def resolve_distribution_flow_element(self, dfe: IfcDistributionFlowElement) -> ResolvedDistributionFlowElement:
        z_base = self.get_storey(dfe.placement.storey).elevation if dfe.placement.storey else 0.0

        p = dfe.placement
        span = float(dfe.internal_span)
        rise = float(dfe.internal_rise)
        t_wall = float(dfe.wall_thickness)
        t_slab = float(dfe.slab_thickness)
        cells = max(1, int(dfe.cell_count))

        outer_w = float(cells * span + (cells + 1) * t_wall)
        outer_h = float(rise + 2.0 * t_slab)
        void_area = float(cells * (span * rise))
        outer_area = outer_w * outer_h
        conc_sec_area = outer_area - void_area

        rot_deg = 0.0
        if p.rotation is not None:
            if isinstance(p.rotation, (int, float)):
                rot_deg = float(p.rotation)
            elif isinstance(p.rotation, (list, tuple)) and len(p.rotation) >= 3:
                rot_deg = float(p.rotation[2])

        slope_val = dfe.slope_pct
        if p.start_point and p.end_point:
            z1 = float(z_base + (p.inlet_elevation if p.inlet_elevation is not None else p.start_point[2]))
            z2 = float(z_base + (p.outlet_elevation if p.outlet_elevation is not None else p.end_point[2]))
            s_pt = (float(p.start_point[0]), float(p.start_point[1]), z1)
            e_pt = (float(p.end_point[0]), float(p.end_point[1]), z2)
            dx = e_pt[0] - s_pt[0]
            dy = e_pt[1] - s_pt[1]
            dz = z2 - z1
            plan_len = float(math.hypot(dx, dy))
            length = float(math.sqrt(dx * dx + dy * dy + dz * dz))
            rot_deg = float(math.degrees(math.atan2(dy, dx)))
            pos = ((s_pt[0] + e_pt[0]) / 2.0, (s_pt[1] + e_pt[1]) / 2.0, (s_pt[2] + e_pt[2]) / 2.0)
            if plan_len > 1e-6:
                slope_val = abs(dz) / plan_len * 100.0
        elif p.from_grid and p.to_grid:
            x1, y1 = self.get_grid_xy(p.from_grid)
            x2, y2 = self.get_grid_xy(p.to_grid)
            x1 += p.offset_x
            y1 += p.offset_y
            x2 += p.offset_x
            y2 += p.offset_y
            dx = x2 - x1
            dy = y2 - y1
            plan_len = float(math.hypot(dx, dy))
            rot_deg = float(math.degrees(math.atan2(dy, dx)))
            z1 = float(z_base + (p.inlet_elevation if p.inlet_elevation is not None else p.offset_z))
            if p.outlet_elevation is not None:
                z2 = float(z_base + p.outlet_elevation)
            else:
                z2 = float(z1 - (plan_len * (dfe.slope_pct / 100.0)))
            dz = z2 - z1
            length = float(math.sqrt(dx * dx + dy * dy + dz * dz))
            s_pt = (x1, y1, z1)
            e_pt = (x2, y2, z2)
            pos = ((x1 + x2) / 2.0, (y1 + y2) / 2.0, (z1 + z2) / 2.0)
            if plan_len > 1e-6:
                slope_val = abs(dz) / plan_len * 100.0
        elif p.grid:
            gx, gy = self.get_grid_xy(p.grid)
            gx += p.offset_x
            gy += p.offset_y
            length = float(dfe.length if dfe.length is not None else 10.0)
            rad = math.radians(rot_deg)
            z1 = float(z_base + (p.inlet_elevation if p.inlet_elevation is not None else p.offset_z))
            if p.outlet_elevation is not None:
                z2 = float(z_base + p.outlet_elevation)
                dz = z2 - z1
                if length > 1e-6:
                    slope_val = abs(dz) / length * 100.0
            else:
                z2 = float(z1 - (length * (dfe.slope_pct / 100.0)))
            s_pt = (gx, gy, z1)
            e_pt = (gx + length * math.cos(rad), gy + length * math.sin(rad), z2)
            pos = ((s_pt[0] + e_pt[0]) / 2.0, (s_pt[1] + e_pt[1]) / 2.0, (s_pt[2] + e_pt[2]) / 2.0)
        elif p.position:
            px, py, pz = p.position
            length = float(dfe.length if dfe.length is not None else 10.0)
            rad = math.radians(rot_deg)
            z1 = float(z_base + (p.inlet_elevation if p.inlet_elevation is not None else pz))
            if p.outlet_elevation is not None:
                z2 = float(z_base + p.outlet_elevation)
                dz = z2 - z1
                if length > 1e-6:
                    slope_val = abs(dz) / length * 100.0
            else:
                z2 = float(z1 - (length * (dfe.slope_pct / 100.0)))
            s_pt = (px, py, z1)
            e_pt = (px + length * math.cos(rad), py + length * math.sin(rad), z2)
            pos = ((s_pt[0] + e_pt[0]) / 2.0, (s_pt[1] + e_pt[1]) / 2.0, (s_pt[2] + e_pt[2]) / 2.0)
        else:
            length = float(dfe.length if dfe.length is not None else 10.0)
            rad = math.radians(rot_deg)
            z1 = float(z_base + (p.inlet_elevation if p.inlet_elevation is not None else p.offset_z))
            if p.outlet_elevation is not None:
                z2 = float(z_base + p.outlet_elevation)
                dz = z2 - z1
                if length > 1e-6:
                    slope_val = abs(dz) / length * 100.0
            else:
                z2 = float(z1 - (length * (dfe.slope_pct / 100.0)))
            s_pt = (p.offset_x, p.offset_y, z1)
            e_pt = (p.offset_x + length * math.cos(rad), p.offset_y + length * math.sin(rad), z2)
            pos = ((s_pt[0] + e_pt[0]) / 2.0, (s_pt[1] + e_pt[1]) / 2.0, (s_pt[2] + e_pt[2]) / 2.0)

        conc_vol = float(conc_sec_area * length)
        internal_perim = float(2.0 * (span + rise) * cells)
        external_perim = float(2.0 * (outer_w + outer_h))
        formwork = float((internal_perim + external_perim) * length)

        return ResolvedDistributionFlowElement(
            tag=dfe.tag,
            element=dfe,
            predefined_type=dfe.predefined_type,
            internal_span=span,
            internal_rise=rise,
            wall_thickness=t_wall,
            slab_thickness=t_slab,
            cell_count=cells,
            outer_width=outer_w,
            outer_height=outer_h,
            length=length,
            slope_pct=slope_val,
            concrete_volume=conc_vol,
            formwork_area=formwork,
            hydraulic_flow_area=void_area,
            start_point=s_pt,
            end_point=e_pt,
            position=pos,
            rotation_angle=rot_deg,
            layer=derive_default_layer(dfe),
        )


    def _resolve_element_ports(self, elem, host_pos: Tuple[float, float, float], rot_deg: float = 0.0) -> List[ResolvedPort]:
        resolved_ports = []
        if not hasattr(elem, "ports") or not elem.ports:
            return resolved_ports

        px, py, pz = host_pos
        rad = math.radians(rot_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)

        for port in elem.ports:
            ox, oy, oz = port.offset
            wx = px + ox * cos_a - oy * sin_a
            wy = py + ox * sin_a + oy * cos_a
            wz = pz + oz
            g_id = f"{elem.tag}:{port.port_id}"

            r_port = ResolvedPort(
                port_id=port.port_id,
                global_port_id=g_id,
                host_tag=elem.tag,
                element=port,
                world_position=(round(wx, 6), round(wy, 6), round(wz, 6)),
                flow_direction=port.flow_direction,
                connection_type=port.connection_type,
                nominal_diameter=port.nominal_diameter,
            )
            resolved_ports.append(r_port)
        return resolved_ports

    def _build_topology_graph(self, all_resolved_ports: List[ResolvedPort]) -> ResolvedTopologyGraph:
        ports_dict: Dict[str, ResolvedPort] = {p.global_port_id: p for p in all_resolved_ports}
        adj: Dict[str, List[str]] = {p.global_port_id: [] for p in all_resolved_ports}
        connected_edges: List[Tuple[str, str]] = []
        warnings: List[str] = []

        raw_connections = getattr(self.manifest, "connections", []) or []
        for conn in raw_connections:
            if not isinstance(conn, (list, tuple)) or len(conn) < 2:
                continue
            p1_id, p2_id = str(conn[0]), str(conn[1])
            if p1_id not in ports_dict:
                warnings.append(f"Connection references unknown port '{p1_id}'")
                continue
            if p2_id not in ports_dict:
                warnings.append(f"Connection references unknown port '{p2_id}'")
                continue

            p1 = ports_dict[p1_id]
            p2 = ports_dict[p2_id]

            # Validate flow direction continuity
            if p1.flow_direction == "SOURCE" and p2.flow_direction == "SOURCE":
                warnings.append(f"Incompatible flow direction between {p1_id} (SOURCE) and {p2_id} (SOURCE)")
            elif p1.flow_direction == "SINK" and p2.flow_direction == "SINK":
                warnings.append(f"Incompatible flow direction between {p1_id} (SINK) and {p2_id} (SINK)")

            if p2_id not in adj[p1_id]:
                adj[p1_id].append(p2_id)
            if p1_id not in adj[p2_id]:
                adj[p2_id].append(p1_id)
            connected_edges.append((p1_id, p2_id))

        dead_ends = [p_id for p_id, neighbors in adj.items() if len(neighbors) == 0]
        is_valid = len([w for w in warnings if "Incompatible" in w]) == 0

        return ResolvedTopologyGraph(
            ports=ports_dict,
            adjacency=adj,
            connected_edges=connected_edges,
            dead_ends=dead_ends,
            is_valid_continuity=is_valid,
            validation_warnings=warnings,
        )

    def resolve(self) -> ResolvedManifest:
        if self.manifest.geometry_rules is not None:
            from debim.geometry.loft import generate_curved_spine_columns, generate_loft_storey_elements
            loft_slabs, loft_walls = generate_loft_storey_elements(self.manifest)
            existing_tags = {e.tag for e in self.manifest.elements}
            for ls in loft_slabs:
                if ls.tag not in existing_tags:
                    self.manifest.elements.append(ls)
                    existing_tags.add(ls.tag)
            for lw in loft_walls:
                if lw.tag not in existing_tags:
                    self.manifest.elements.append(lw)
                    existing_tags.add(lw.tag)

            curved_cols = generate_curved_spine_columns(self.manifest)
            for cc in curved_cols:
                if cc.tag not in existing_tags:
                    self.manifest.elements.append(cc)
                    existing_tags.add(cc.tag)

            from debim.geometry.loft import generate_loft_diagrid_braces, generate_loft_ring_beams, generate_roof_crown_structure
            ring_beams = generate_loft_ring_beams(self.manifest)
            for rb in ring_beams:
                if rb.tag not in existing_tags:
                    self.manifest.elements.append(rb)
                    existing_tags.add(rb.tag)

            diag_braces = generate_loft_diagrid_braces(self.manifest)
            for db in diag_braces:
                if db.tag not in existing_tags:
                    self.manifest.elements.append(db)
                    existing_tags.add(db.tag)

            radial_spokes, comp_rings = generate_roof_crown_structure(self.manifest)
            for r_beam in (radial_spokes + comp_rings):
                if r_beam.tag not in existing_tags:
                    self.manifest.elements.append(r_beam)
                    existing_tags.add(r_beam.tag)

        facade_tess = None
        if self.manifest.facade and self.manifest.facade.envelope_skin and self.manifest.geometry_rules:
            from debim.geometry.tessellation import generate_facade_tessellation
            facade_tess = generate_facade_tessellation(self.manifest)

        resolved_manifest = ResolvedManifest(
            manifest=self.manifest,
            facade_tessellation=facade_tess,
            resolved_radial=self.radial_data,
            resolved_radial_grids=self.radial_grids,
        )

        # Resolve terrain mesh if configured under site.terrain
        if self.manifest.site and getattr(self.manifest.site, "terrain", None):
            try:
                from pathlib import Path
                from debim.terrain import SurveyData, generate_terrain_mesh
                t_cfg = self.manifest.site.terrain
                src_path = Path(t_cfg.source)
                if not src_path.exists() and hasattr(self.manifest, "_source_path") and self.manifest._source_path:
                    cand = Path(self.manifest._source_path).parent / t_cfg.source
                    if cand.exists():
                        src_path = cand

                if src_path.exists():
                    if src_path.suffix.lower() == ".json":
                        survey = SurveyData.from_json(src_path)
                    else:
                        survey = SurveyData.from_csv(src_path)

                    bnd = self.manifest.site.boundary
                    mesh = generate_terrain_mesh(
                        survey=survey,
                        boundary=bnd,
                        contour_interval=t_cfg.contour_interval,
                        clip_to_boundary=t_cfg.clip_to_boundary,
                    )
                    self.terrain_mesh = mesh
                    resolved_manifest.terrain_mesh = mesh
            except Exception:
                pass

        # Top-level standalone doors / windows mapped by host_wall
        standalone_openings_by_wall: Dict[str, List[Union[IfcDoor, IfcWindow]]] = {}
        for elem in self.manifest.elements:
            if isinstance(elem, (IfcDoor, IfcWindow)) and getattr(elem, "host_wall", None):
                standalone_openings_by_wall.setdefault(elem.host_wall, []).append(elem)

        # Pass 1: Resolve all walls first and store in lookup mapping
        for elem in self.manifest.elements:
            if isinstance(elem, IfcWall):
                # Attach any top-level openings targeting this host_wall into wall.children
                if elem.tag in standalone_openings_by_wall:
                    top_children = standalone_openings_by_wall[elem.tag]
                    existing_tags = {c.tag for c in elem.children}
                    for tc in top_children:
                        if tc.tag not in existing_tags:
                            elem.children.append(tc)
                            existing_tags.add(tc.tag)

                r_wall, doors, windows = self.resolve_wall(elem)
                self.walls_by_tag[elem.tag] = r_wall

        # Pass 2: Resolve all elements in order
        for built_sys in getattr(self.manifest, "systems", []) or []:
            if isinstance(built_sys, IfcBuiltSystem):
                r_bs = ResolvedBuiltSystem(
                    tag=built_sys.tag,
                    element=built_sys,
                    name=built_sys.name,
                    system_type=built_sys.system_type or "TRACKSYSTEM",
                    predefined_type=built_sys.predefined_type or "TRACKSYSTEM",
                    elements=built_sys.elements,
                )
                resolved_manifest.built_systems.append(r_bs)

        for elem in self.manifest.elements:
            if isinstance(elem, IfcFooting):
                r_footing = self.resolve_footing(elem)
                resolved_manifest.footings.append(r_footing)
                resolved_manifest.elements.append(r_footing)
            elif isinstance(elem, IfcSlab):
                r_slab = self.resolve_slab(elem)
                resolved_manifest.slabs.append(r_slab)
                resolved_manifest.elements.append(r_slab)
            elif isinstance(elem, IfcSpace) or (hasattr(elem, "class_") and elem.class_ == "IfcSpace"):
                r_space = self.resolve_space(elem)
                resolved_manifest.spaces.append(r_space)
                resolved_manifest.elements.append(r_space)
            elif isinstance(elem, IfcCovering):
                r_cov = self.resolve_covering(elem)
                resolved_manifest.coverings.append(r_cov)
                resolved_manifest.elements.append(r_cov)
            elif isinstance(elem, IfcStair):
                r_stair = self.resolve_stair(elem)
                resolved_manifest.stairs.append(r_stair)
                resolved_manifest.elements.append(r_stair)
            elif isinstance(elem, IfcStairFlight):
                r_flight = self.resolve_stair_flight(elem)
                resolved_manifest.stair_flights.append(r_flight)
                resolved_manifest.elements.append(r_flight)
            elif isinstance(elem, IfcRamp):
                r_ramp = self.resolve_ramp(elem)
                resolved_manifest.ramps.append(r_ramp)
                resolved_manifest.elements.append(r_ramp)
            elif isinstance(elem, IfcRailing):
                r_railing = self.resolve_railing(elem)
                resolved_manifest.railings.append(r_railing)
                resolved_manifest.elements.append(r_railing)
            elif isinstance(elem, IfcRoof):
                r_roof = self.resolve_roof(elem)
                resolved_manifest.roofs.append(r_roof)
                for child in r_roof.children:
                    if isinstance(child, ResolvedDoor):
                        resolved_manifest.doors.append(child)
                        resolved_manifest.elements.append(child)
                    elif isinstance(child, ResolvedWindow):
                        resolved_manifest.windows.append(child)
                        resolved_manifest.elements.append(child)
                resolved_manifest.elements.append(r_roof)
            elif isinstance(elem, IfcCurtainWall):
                r_cw = self.resolve_curtain_wall(elem)
                resolved_manifest.curtain_walls.append(r_cw)
                resolved_manifest.elements.append(r_cw)
            elif isinstance(elem, IfcPlate):
                r_plate = self.resolve_plate(elem)
                resolved_manifest.plates.append(r_plate)
                resolved_manifest.elements.append(r_plate)
            elif isinstance(elem, IfcColumn):
                r_col = self.resolve_column(elem)
                resolved_manifest.columns.append(r_col)
                resolved_manifest.elements.append(r_col)
            elif isinstance(elem, IfcBeam):
                r_beam = self.resolve_beam(elem)
                resolved_manifest.beams.append(r_beam)
                resolved_manifest.elements.append(r_beam)
            elif isinstance(elem, IfcMember):
                r_mem = self.resolve_member(elem)
                resolved_manifest.members.append(r_mem)
                resolved_manifest.elements.append(r_mem)
            elif isinstance(elem, IfcWall):
                r_wall = self.walls_by_tag[elem.tag]
                # Doors and windows were extracted during resolve_wall
                # We can re-extract or reuse doors/windows
                _, doors, windows = self.resolve_wall(elem)
                resolved_manifest.walls.append(r_wall)
                resolved_manifest.doors.extend(doors)
                resolved_manifest.windows.extend(windows)
                resolved_manifest.elements.extend(doors)
                resolved_manifest.elements.extend(windows)
                resolved_manifest.elements.append(r_wall)
            elif isinstance(elem, IfcPipeSegment):
                r_pipe = self.resolve_pipe(elem)
                resolved_manifest.pipes.append(r_pipe)
                resolved_manifest.elements.append(r_pipe)
            elif isinstance(elem, IfcCableCarrierSegment):
                r_conduit = self.resolve_conduit(elem)
                resolved_manifest.conduits.append(r_conduit)
                resolved_manifest.elements.append(r_conduit)
            elif isinstance(elem, IfcDuctSegment):
                r_duct = self.resolve_duct(elem)
                resolved_manifest.ducts.append(r_duct)
                resolved_manifest.elements.append(r_duct)
            elif isinstance(elem, IfcSanitaryTerminal):
                r_term = self.resolve_sanitary_terminal(elem)
                resolved_manifest.sanitary_terminals.append(r_term)
                resolved_manifest.elements.append(r_term)
                resolved_manifest.terminals.append(self.resolve_terminal(elem))
            elif isinstance(elem, IfcWasteTerminal):
                r_term = self.resolve_waste_terminal(elem)
                resolved_manifest.waste_terminals.append(r_term)
                resolved_manifest.elements.append(r_term)
                resolved_manifest.terminals.append(self.resolve_terminal(elem))
            elif isinstance(elem, (IfcDistributionBoard, IfcElectricDistributionBoard)):
                r_board = self.resolve_distribution_board(elem)
                resolved_manifest.distribution_boards.append(r_board)
                resolved_manifest.elements.append(r_board)
                resolved_manifest.terminals.append(self.resolve_terminal(elem))
            elif isinstance(elem, IfcLightFixture):
                r_light = self.resolve_light_fixture(elem)
                resolved_manifest.light_fixtures.append(r_light)
                resolved_manifest.elements.append(r_light)
                resolved_manifest.terminals.append(self.resolve_terminal(elem))
            elif isinstance(elem, IfcSwitchingDevice):
                r_sw = self.resolve_switch(elem)
                resolved_manifest.switches.append(r_sw)
                resolved_manifest.elements.append(r_sw)
                resolved_manifest.terminals.append(self.resolve_terminal(elem))
            elif isinstance(elem, IfcOutlet):
                r_out = self.resolve_outlet(elem)
                resolved_manifest.outlets.append(r_out)
                resolved_manifest.elements.append(r_out)
                resolved_manifest.terminals.append(self.resolve_terminal(elem))
            elif isinstance(elem, IfcAirTerminal):
                r_air = self.resolve_air_terminal(elem)
                resolved_manifest.air_terminals.append(r_air)
                resolved_manifest.elements.append(r_air)
                resolved_manifest.terminals.append(self.resolve_terminal(elem))
            elif isinstance(elem, IfcDamper):
                r_damper = self.resolve_damper(elem)
                resolved_manifest.dampers.append(r_damper)
                resolved_manifest.elements.append(r_damper)
                resolved_manifest.terminals.append(self.resolve_terminal(elem))
            elif isinstance(elem, IfcFlowController):
                r_fc = self.resolve_flow_controller(elem)
                resolved_manifest.flow_controllers.append(r_fc)
                resolved_manifest.elements.append(r_fc)
                resolved_manifest.terminals.append(self.resolve_terminal(elem))
            elif isinstance(elem, IfcUnitaryEquipment):
                r_eq = self.resolve_unitary_equipment(elem)
                resolved_manifest.unitary_equipments.append(r_eq)
                resolved_manifest.elements.append(r_eq)
                resolved_manifest.terminals.append(self.resolve_terminal(elem))
            elif isinstance(elem, IfcEarthworksElement):
                r_ew = self.resolve_earthworks_element(elem)
                resolved_manifest.earthworks_elements.append(r_ew)
                resolved_manifest.elements.append(r_ew)
            elif isinstance(elem, IfcEarthworksCut):
                r_cut = self.resolve_earthworks_cut(elem)
                resolved_manifest.earthworks_cuts.append(r_cut)
                resolved_manifest.elements.append(r_cut)
            elif isinstance(elem, IfcEarthworksFill):
                r_fill = self.resolve_earthworks_fill(elem)
                resolved_manifest.earthworks_fills.append(r_fill)
                resolved_manifest.elements.append(r_fill)
            elif isinstance(elem, IfcGeotechnicalStratum):
                r_strat = self.resolve_geotechnical_stratum(elem)
                resolved_manifest.geotechnical_strata.append(r_strat)
                resolved_manifest.elements.append(r_strat)
            elif isinstance(elem, IfcSoil):
                r_soil = self.resolve_soil(elem)
                resolved_manifest.soils.append(r_soil)
                resolved_manifest.elements.append(r_soil)
            elif isinstance(elem, IfcRetainingWall):
                r_rw = self.resolve_retaining_wall(elem)
                resolved_manifest.retaining_walls.append(r_rw)
                resolved_manifest.elements.append(r_rw)
            elif isinstance(elem, IfcAlignment):
                r_align = self.resolve_alignment(elem)
                resolved_manifest.alignments.append(r_align)
                resolved_manifest.elements.append(r_align)
            elif isinstance(elem, IfcRoad):
                r_road = self.resolve_road(elem)
                resolved_manifest.roads.append(r_road)
                resolved_manifest.elements.append(r_road)
            elif isinstance(elem, IfcPavement):
                r_pav = self.resolve_pavement(elem)
                resolved_manifest.pavements.append(r_pav)
                resolved_manifest.elements.append(r_pav)
            elif isinstance(elem, IfcKerb):
                r_kerb = self.resolve_kerb(elem)
                resolved_manifest.kerbs.append(r_kerb)
                resolved_manifest.elements.append(r_kerb)
            elif isinstance(elem, IfcImpactProtectionDevice):
                r_ip = self.resolve_impact_protection_device(elem)
                resolved_manifest.impact_protection_devices.append(r_ip)
                resolved_manifest.elements.append(r_ip)
            elif isinstance(elem, IfcDistributionChamberElement):
                r_dc = self.resolve_distribution_chamber(elem)
                resolved_manifest.distribution_chamber_elements.append(r_dc)
                resolved_manifest.elements.append(r_dc)
            elif isinstance(elem, (IfcFacilityPart, IfcRoadPart)):
                r_fp = self.resolve_facility_part(elem)
                resolved_manifest.facility_parts.append(r_fp)
                resolved_manifest.elements.append(r_fp)
            elif isinstance(elem, IfcBridge):
                r_bridge = self.resolve_bridge(elem)
                resolved_manifest.bridges.append(r_bridge)
                resolved_manifest.elements.append(r_bridge)
            elif isinstance(elem, IfcRailway):
                r_rw = self.resolve_railway(elem)
                resolved_manifest.railways.append(r_rw)
                resolved_manifest.elements.append(r_rw)
            elif isinstance(elem, IfcRailwayPart):
                r_rwp = self.resolve_railway_part(elem)
                resolved_manifest.railway_parts.append(r_rwp)
                resolved_manifest.elements.append(r_rwp)
            elif isinstance(elem, IfcTrackElement):
                r_te = self.resolve_track_element(elem)
                resolved_manifest.track_elements.append(r_te)
                resolved_manifest.elements.append(r_te)
            elif isinstance(elem, IfcBridgePart):
                r_bp = self.resolve_bridge_part(elem)
                resolved_manifest.bridge_parts.append(r_bp)
                resolved_manifest.elements.append(r_bp)
            elif isinstance(elem, IfcBearing):
                r_br = self.resolve_bearing(elem)
                resolved_manifest.bearings.append(r_br)
                resolved_manifest.elements.append(r_br)
            elif isinstance(elem, IfcDiscreteAccessory):
                r_da = self.resolve_discrete_accessory(elem)
                resolved_manifest.discrete_accessories.append(r_da)
                resolved_manifest.elements.append(r_da)
            elif isinstance(elem, IfcMarineFacility):
                r_mf = self.resolve_marine_facility(elem)
                resolved_manifest.marine_facilities.append(r_mf)
                resolved_manifest.elements.append(r_mf)
            elif isinstance(elem, IfcMarinePart):
                r_mp = self.resolve_marine_part(elem)
                self._resolved_marine_parts[r_mp.tag] = r_mp
                resolved_manifest.marine_parts.append(r_mp)
                resolved_manifest.elements.append(r_mp)
            elif isinstance(elem, IfcMooringDevice):
                r_md = self.resolve_mooring_device(elem)
                resolved_manifest.mooring_devices.append(r_md)
                resolved_manifest.elements.append(r_md)
            elif isinstance(elem, IfcNavigationElement):
                r_nav = self.resolve_navigation_element(elem)
                resolved_manifest.navigation_elements.append(r_nav)
                resolved_manifest.elements.append(r_nav)
            elif isinstance(elem, IfcDistributionFlowElement):
                r_dfe = self.resolve_distribution_flow_element(elem)
                resolved_manifest.distribution_flow_elements.append(r_dfe)
                resolved_manifest.elements.append(r_dfe)
            elif isinstance(elem, (IfcFurniture, IfcFurnishingElement)):
                r_furn = self.resolve_furniture(elem)
                resolved_manifest.furniture.append(r_furn)
                resolved_manifest.elements.append(r_furn)
            elif isinstance(elem, IfcChimney):
                r_chim = self.resolve_chimney(elem)
                resolved_manifest.chimneys.append(r_chim)
                resolved_manifest.elements.append(r_chim)
            elif isinstance(elem, IfcEnergyConversionDevice):
                r_ecd = self.resolve_energy_conversion_device(elem)
                resolved_manifest.energy_conversion_devices.append(r_ecd)
                resolved_manifest.elements.append(r_ecd)
            elif isinstance(elem, IfcFlowMovingDevice):
                r_fmd = self.resolve_flow_moving_device(elem)
                resolved_manifest.flow_moving_devices.append(r_fmd)
                resolved_manifest.elements.append(r_fmd)
            elif isinstance(elem, IfcCustomElement):
                r_custom = self.resolve_custom_element(elem)
                resolved_manifest.custom_elements.append(r_custom)
                resolved_manifest.elements.append(r_custom)
            elif isinstance(elem, IfcBuildingElementProxy):
                r_proxy = self.resolve_proxy(elem)
                resolved_manifest.proxies.append(r_proxy)
                resolved_manifest.elements.append(r_proxy)

        self._apply_wall_roof_clipping(resolved_manifest)
        self._deduplicate_stair_railing_posts(resolved_manifest)

        # Resolve marine facilities from SpatialStructure or ProjectManifest
        marine_facs = []
        if self.manifest.spatial_structure and self.manifest.spatial_structure.marine_facilities:
            marine_facs.extend(self.manifest.spatial_structure.marine_facilities)
        if self.manifest.marine_facilities:
            marine_facs.extend(self.manifest.marine_facilities)

        for mf in marine_facs:
            if not any(r.tag == mf.tag for r in resolved_manifest.marine_facilities):
                r_mf = self.resolve_marine_facility(mf)
                resolved_manifest.marine_facilities.append(r_mf)
                resolved_manifest.elements.append(r_mf)

        for proxy_elem in self.manifest.proxies:
            r_proxy = self.resolve_proxy(proxy_elem)
            resolved_manifest.proxies.append(r_proxy)
            resolved_manifest.elements.append(r_proxy)

        for fp_elem in getattr(self.manifest, "facility_parts", []) or []:
            r_fp = self.resolve_facility_part(fp_elem)
            resolved_manifest.facility_parts.append(r_fp)
            resolved_manifest.elements.append(r_fp)

        # Resolve topological MEP network systems
        for mep_sys in getattr(self.manifest, "mep_systems", []) or []:
            resolved_segs = self.resolve_mep_network(mep_sys)
            for seg in resolved_segs:
                if isinstance(seg, ResolvedPipeSegment):
                    resolved_manifest.pipes.append(seg)
                    resolved_manifest.elements.append(seg)
                elif isinstance(seg, ResolvedCableCarrierSegment):
                    resolved_manifest.conduits.append(seg)
                    resolved_manifest.elements.append(seg)

        # Resolve ports for all elements and proxies
        all_resolved_ports: List[ResolvedPort] = []
        all_manifest_elems = list(self.manifest.elements) + list(self.manifest.proxies)
        for elem in all_manifest_elems:
            r_elem = resolved_manifest.get_element_by_tag(elem.tag)
            if not r_elem:
                continue
            pos = (0.0, 0.0, 0.0)
            rot_deg = 0.0
            if hasattr(r_elem, "position"):
                pos = r_elem.position
            elif hasattr(r_elem, "start_point"):
                pos = r_elem.start_point

            if hasattr(r_elem, "rotation_angle"):
                rot_deg = r_elem.rotation_angle
            elif hasattr(r_elem, "rotation") and isinstance(r_elem.rotation, (int, float)):
                rot_deg = float(r_elem.rotation)
            elif hasattr(r_elem, "rotation") and isinstance(r_elem.rotation, (list, tuple)) and len(r_elem.rotation) >= 3:
                rot_deg = float(r_elem.rotation[2])

            elem_ports = self._resolve_element_ports(elem, pos, rot_deg)
            all_resolved_ports.extend(elem_ports)

        resolved_manifest.resolved_ports = all_resolved_ports
        resolved_manifest.topology_graph = self._build_topology_graph(all_resolved_ports)

        # Auto-detect MEP penetration sleeves for floor slabs, walls, and beams
        try:
            from debim.mep.penetration import detect_penetration_sleeves
            sleeves = detect_penetration_sleeves(self.manifest, resolved_manifest)
            resolved_manifest.penetration_sleeves = sleeves
        except Exception:
            pass

        # Resolve terrain mesh if configured under site.terrain
        if self.manifest.site and getattr(self.manifest.site, "terrain", None):
            try:
                from pathlib import Path
                from debim.terrain import SurveyData, generate_terrain_mesh
                t_cfg = self.manifest.site.terrain
                src_path = Path(t_cfg.source)
                if not src_path.exists() and hasattr(self.manifest, "_source_path") and self.manifest._source_path:
                    cand = Path(self.manifest._source_path).parent / t_cfg.source
                    if cand.exists():
                        src_path = cand

                if src_path.exists():
                    if src_path.suffix.lower() == ".json":
                        survey = SurveyData.from_json(src_path)
                    else:
                        survey = SurveyData.from_csv(src_path)

                    bnd = self.manifest.site.boundary
                    mesh = generate_terrain_mesh(
                        survey=survey,
                        boundary=bnd,
                        contour_interval=t_cfg.contour_interval,
                        clip_to_boundary=t_cfg.clip_to_boundary,
                    )
                    resolved_manifest.terrain_mesh = mesh
            except Exception:
                pass

        # Resolve earthwork cut & fill if site.grading is defined
        if self.manifest.site and getattr(self.manifest.site, "grading", None) and resolved_manifest.terrain_mesh:
            try:
                from debim.earthwork import calculate_cut_fill
                g_cfg = self.manifest.site.grading
                if g_cfg.building_pad:
                    pad = g_cfg.building_pad
                    pad_poly = pad.polygon
                    if not pad_poly:
                        pad_poly = self.manifest.site.boundary
                    if pad_poly:
                        res = calculate_cut_fill(
                            original_tin=resolved_manifest.terrain_mesh,
                            graded_pad_polygon=pad_poly,
                            pad_elevation=pad.elevation,
                            batter_slope=pad.batter_slope,
                        )
                        resolved_manifest.earthwork = res
            except Exception:
                pass

        return resolved_manifest

    def resolve_mep_network(
        self, system: MepNetworkSystem
    ) -> List[Union[ResolvedPipeSegment, ResolvedCableCarrierSegment]]:
        return resolve_mep_network(system, resolver=self)

    def resolve_facility_part(self, elem: Any) -> ResolvedFacilityPart:
        pos = (0.0, 0.0, 0.0)
        rot = 0.0
        placement = getattr(elem, "placement", None)
        if placement:
            pos = (
                float(getattr(placement, "offset_x", 0.0)),
                float(getattr(placement, "offset_y", 0.0)),
                float(getattr(placement, "offset_z", 0.0)),
            )
        return ResolvedFacilityPart(
            tag=elem.tag,
            element=elem,
            predefined_type=getattr(elem, "predefined_type", "ROADWAY"),
            facility=getattr(elem, "facility", None),
            name=getattr(elem, "name", None) or elem.tag,
            description=getattr(elem, "description", None),
            position=pos,
            rotation_angle=rot,
        )

    def resolve_proxy(self, proxy: IfcBuildingElementProxy) -> ResolvedProxy:
        storey_id = proxy.placement.storey
        storey = None
        if storey_id and storey_id in self.storeys:
            storey = self.storeys[storey_id]
        elif self.storeys:
            storey = next(iter(self.storeys.values()))

        st_elev = storey.elevation if storey else 0.0

        if proxy.placement.wall and proxy.placement.wall in self.walls_by_tag:
            r_wall = self.walls_by_tag[proxy.placement.wall]
            wall_elem = r_wall.element
            storey_id = proxy.placement.storey or wall_elem.placement.storey
            if storey_id in self.storeys:
                storey = self.storeys[storey_id]
                st_elev = storey.elevation

            x1, y1, _ = r_wall.start_point
            x2, y2, _ = r_wall.end_point
            wall_len = r_wall.length
            thickness = r_wall.thickness

            if wall_len > 0:
                ux = (x2 - x1) / wall_len
                uy = (y2 - y1) / wall_len
            else:
                ux, uy = 1.0, 0.0

            nx, ny = -uy, ux

            p_base_x = x1 + proxy.placement.distance * ux
            p_base_y = y1 + proxy.placement.distance * uy

            dims_obj = proxy.get_resolved_dimensions()
            w = dims_obj.width
            d = dims_obj.depth if dims_obj.depth is not None else w
            h = dims_obj.height

            standoff = proxy.placement.standoff
            if proxy.placement.side == "CENTER":
                offset_dist = 0.0
            elif proxy.placement.side == "EXTERIOR":
                offset_dist = -(thickness / 2.0 + standoff + d / 2.0)
            else:  # INTERIOR
                offset_dist = +(thickness / 2.0 + standoff + d / 2.0)

            px = p_base_x + offset_dist * nx
            py = p_base_y + offset_dist * ny
            pz = st_elev + proxy.placement.offset_z

            if proxy.placement.rotation is not None:
                if isinstance(proxy.placement.rotation, (int, float)):
                    rot = (0.0, 0.0, float(proxy.placement.rotation))
                else:
                    rot = tuple(float(r) for r in proxy.placement.rotation)
            else:
                if proxy.placement.side == "EXTERIOR":
                    rot_angle = math.degrees(math.atan2(-ny, -nx))
                else:
                    rot_angle = math.degrees(math.atan2(ny, nx))
                rot = (0.0, 0.0, rot_angle)

            world_pos = (px, py, pz)
        else:
            px, py, pz = 0.0, 0.0, 0.0
            if proxy.placement.position:
                px, py, pz = proxy.placement.position
                px += proxy.placement.offset_x
                py += proxy.placement.offset_y
                pz += proxy.placement.offset_z
            elif proxy.placement.grid:
                gx, gy = self.get_grid_xy(
                    proxy.placement.grid,
                    radial_name=getattr(proxy.placement, "radial", None),
                )
                off_x = proxy.placement.offset_x + (proxy.placement.offset[0] if proxy.placement.offset else 0.0)
                off_y = proxy.placement.offset_y + (proxy.placement.offset[1] if proxy.placement.offset else 0.0)
                off_z = proxy.placement.offset_z + (proxy.placement.offset[2] if proxy.placement.offset else 0.0)
                px = gx + off_x
                py = gy + off_y
                pz = off_z
            elif proxy.placement.offset:
                px = proxy.placement.offset_x + proxy.placement.offset[0]
                py = proxy.placement.offset_y + proxy.placement.offset[1]
                pz = proxy.placement.offset_z + proxy.placement.offset[2]
            else:
                px = proxy.placement.offset_x
                py = proxy.placement.offset_y
                pz = proxy.placement.offset_z

            world_pos = (px, py, st_elev + pz)

            dims_obj = proxy.get_resolved_dimensions()
            w = dims_obj.width
            d = dims_obj.depth if dims_obj.depth is not None else w
            h = dims_obj.height

            if proxy.placement.rotation is not None:
                if isinstance(proxy.placement.rotation, (int, float)):
                    rot = (0.0, 0.0, float(proxy.placement.rotation))
                else:
                    rot = tuple(float(r) for r in proxy.placement.rotation)
            else:
                rot = (0.0, 0.0, 0.0)

        vol = w * d * h
        footprint = w * d

        bbox = {
            "min_x": world_pos[0] - w / 2.0, "max_x": world_pos[0] + w / 2.0,
            "min_y": world_pos[1] - d / 2.0, "max_y": world_pos[1] + d / 2.0,
            "min_z": world_pos[2], "max_z": world_pos[2] + h,
            "width": w, "depth": d, "height": h,
            "volume": vol, "footprint_area": footprint,
        }

        ifc_cls = proxy.ifc_class or proxy.class_ or "IfcBuildingElementProxy"

        return ResolvedProxy(
            tag=proxy.tag,
            element=proxy,
            ifc_class=ifc_cls,
            predefined_type=proxy.predefined_type,
            position=world_pos,
            rotation=rot,
            dimensions=(w, d, h),
            bounding_box=bbox,
            properties=proxy.properties or {},
            color="#8B5CF6",
            layer=derive_default_layer(proxy),
        )


def resolve_manifest(manifest: ProjectManifest) -> ResolvedManifest:
    """Resolve a ProjectManifest into 3D world coordinates and geometric dimensions."""
    resolver = SpatialResolver(manifest)
    return resolver.resolve()
