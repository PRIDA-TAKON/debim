"""
Core 2D Cut-Plane & Geometry Projection Engine for debim.
Slices 3D BIM models at horizontal cut-planes and generates 2D projection primitives
(Cut Polygons, Projection Polygons, Centerlines, and Grid Lines).
"""

import math
from typing import Any, Dict, List, Literal, Optional, Tuple, Union
from pydantic import BaseModel, ConfigDict, Field
from shapely.affinity import rotate
from shapely.geometry import (
    LineString,
    MultiLineString,
    MultiPolygon,
    Point,
    Polygon,
)
from shapely.geometry.base import BaseGeometry

from debim.geometry.arc import (
    ArcGeometry,
    arc_point_and_tangent_at_distance,
    arc_wall_footprint,
    sample_arc_points,
)
from debim.resolver import (
    ResolvedBeam,
    ResolvedColumn,
    ResolvedCovering,
    ResolvedCurtainWall,
    ResolvedCustomElement,
    ResolvedDoor,
    ResolvedFlowController,
    ResolvedManifest,
    ResolvedPipeSegment,
    ResolvedPlate,
    ResolvedProxy,
    ResolvedRailing,
    ResolvedRamp,
    ResolvedSanitaryTerminal,
    ResolvedSlab,
    ResolvedStair,
    ResolvedStairFlight,
    ResolvedStairStep,
    ResolvedTerminal,
    ResolvedWall,
    ResolvedWasteTerminal,
    ResolvedWindow,
    SpatialResolver,
)
from debim.schema import (
    BoxProfile,
    CircularProfile,
    EllipseProfile,
    ProjectManifest,
)


def coords_from_geometry(geom: BaseGeometry) -> List[List[Tuple[float, float]]]:
    """Extract coordinate rings/loops from a Shapely geometry object."""
    coords_list: List[List[Tuple[float, float]]] = []
    if geom.is_empty:
        return coords_list

    if isinstance(geom, Polygon):
        ext = [(round(float(x), 4), round(float(y), 4)) for x, y in geom.exterior.coords]
        coords_list.append(ext)
        for interior in geom.interiors:
            hole = [(round(float(x), 4), round(float(y), 4)) for x, y in interior.coords]
            coords_list.append(hole)
    elif isinstance(geom, MultiPolygon):
        for poly in geom.geoms:
            coords_list.extend(coords_from_geometry(poly))
    elif isinstance(geom, (LineString, MultiLineString)):
        if isinstance(geom, LineString):
            pts = [(round(float(x), 4), round(float(y), 4)) for x, y in geom.coords]
            coords_list.append(pts)
        else:
            for line in geom.geoms:
                pts = [(round(float(x), 4), round(float(y), 4)) for x, y in line.coords]
                coords_list.append(pts)
    return coords_list


class CutElement(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element_class: str
    category: Literal["heavy_cut", "medium_cut", "low_projection"]
    geometry: Union[Polygon, MultiPolygon]
    polygon_coords: List[List[Tuple[float, float]]] = Field(default_factory=list)
    centerline: Optional[Union[LineString, Point]] = None
    layer: Optional[str] = None
    hatch_pattern: Optional[str] = None
    properties: Dict[str, Any] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        if not self.polygon_coords and self.geometry is not None:
            self.polygon_coords = coords_from_geometry(self.geometry)


class ProjectionElement(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    tag: str
    element_class: str
    category: Literal["low_projection", "medium_cut", "heavy_cut"]
    geometry: Union[Polygon, MultiPolygon, LineString, MultiLineString]
    polygon_coords: List[List[Tuple[float, float]]] = Field(default_factory=list)
    layer: Optional[str] = None
    properties: Dict[str, Any] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        if not self.polygon_coords and self.geometry is not None:
            self.polygon_coords = coords_from_geometry(self.geometry)


class GridLine2D(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    id: str
    axis: Literal["X", "Y"]
    position: float
    start: Tuple[float, float]
    end: Tuple[float, float]
    line: LineString


class CutPlaneResult(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    storey_id: str
    storey_name: str
    storey_elevation: float
    cut_offset_z: float
    cut_elevation: float
    cut_elements: List[CutElement] = Field(default_factory=list)
    projection_elements: List[ProjectionElement] = Field(default_factory=list)
    grid_lines: List[GridLine2D] = Field(default_factory=list)
    bounds: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # min_x, min_y, max_x, max_y

    @property
    def heavy_cut_elements(self) -> List[CutElement]:
        return [e for e in self.cut_elements if e.category == "heavy_cut"]

    @property
    def medium_cut_elements(self) -> List[CutElement]:
        return [e for e in self.cut_elements if e.category == "medium_cut"]

    @property
    def low_projection_elements(self) -> List[ProjectionElement]:
        return [e for e in self.projection_elements if e.category == "low_projection"]


def _is_load_bearing_wall(wall: ResolvedWall) -> bool:
    """Determine if a wall is structural / load-bearing (Heavy Cut)."""
    tag_upper = wall.tag.upper()
    mat_upper = (wall.element.material or "").upper()
    layer_lower = (wall.layer or "").lower()

    # Structural indicators in tag
    if any(k in tag_upper for k in ["CORE", "LOAD", "BEARING", "SHEAR", "COL"]):
        return True

    # Glass / partition indicators
    if "GLASS" in tag_upper or "GLASS" in mat_upper or "PARTITION" in tag_upper:
        return False

    # Thickness and material threshold: walls with thickness >= 0.12m and masonry/concrete
    if wall.thickness >= 0.12:
        return True

    return False


def _create_rotated_box(
    cx: float, cy: float, width: float, depth: float, angle_degrees: float
) -> Polygon:
    """Create a 2D box polygon centered at (cx, cy) with rotation."""
    hw = width / 2.0
    hd = depth / 2.0
    box_poly = Polygon([
        (cx - hw, cy - hd),
        (cx + hw, cy - hd),
        (cx + hw, cy + hd),
        (cx - hw, cy + hd),
    ])
    if abs(angle_degrees) > 1e-4:
        box_poly = rotate(box_poly, angle_degrees, origin=(cx, cy))
    return box_poly


def slice_storey(
    manifest_or_resolved: Union[ProjectManifest, ResolvedManifest],
    storey_id: str,
    cut_offset_z: float = 1.20,
) -> CutPlaneResult:
    """
    Slice the 3D building model at a horizontal cut-plane (Z = Storey_Elevation + cut_offset_z)
    and return structured 2D geometry primitives (Cut Polygons, Projection Polygons, Grid Lines).
    """
    if isinstance(manifest_or_resolved, ProjectManifest):
        resolved = SpatialResolver(manifest_or_resolved).resolve()
        manifest = manifest_or_resolved
    else:
        resolved = manifest_or_resolved
        manifest = resolved.manifest

    storey = None
    for s in manifest.spatial_structure.storeys:
        if s.id == storey_id:
            storey = s
            break
    if storey is None:
        raise ValueError(f"Storey ID '{storey_id}' not found in spatial structure.")

    storey_elev = storey.elevation
    cut_elev = storey_elev + cut_offset_z

    cut_elements: List[CutElement] = []
    projection_elements: List[ProjectionElement] = []

    # Track all 2D points to calculate bounding box
    all_2d_points: List[Tuple[float, float]] = []

    # 1. Process Walls
    for wall in resolved.walls:
        w_base_z = wall.start_point[2]
        w_top_z = w_base_z + wall.height

        # Check if storey matches or cut-plane intersects wall vertical span
        if not (w_base_z <= cut_elev <= w_top_z):
            continue

        x1, y1 = wall.start_point[0], wall.start_point[1]
        x2, y2 = wall.end_point[0], wall.end_point[1]
        all_2d_points.extend([(x1, y1), (x2, y2)])

        length = wall.length
        thickness = wall.thickness

        if length <= 0:
            continue

        ht = thickness / 2.0
        wall_arc: Optional[ArcGeometry] = None
        if getattr(wall, "is_curved", False) and wall.arc_center is not None and wall.arc_radius is not None:
            wall_arc = ArcGeometry(
                center=wall.arc_center,
                radius=wall.arc_radius,
                start_angle=wall.arc_start_angle or 0.0,
                end_angle=(wall.arc_start_angle or 0.0) + (wall.arc_sweep_rad or 0.0),
                sweep_angle=wall.arc_sweep_rad or 0.0,
                arc_length=wall.length,
                segments=wall.arc_segments,
            )
            footprint = arc_wall_footprint(wall_arc, thickness)
            wall_poly = Polygon(footprint)
            all_2d_points.extend(footprint)
            wall_centerline = LineString(sample_arc_points(wall_arc))
            ux = (x2 - x1) / max(math.hypot(x2 - x1, y2 - y1), 1e-9)
            uy = (y2 - y1) / max(math.hypot(x2 - x1, y2 - y1), 1e-9)
        else:
            ux = (x2 - x1) / length
            uy = (y2 - y1) / length
            nx, ny = -uy, ux  # Normal vector

            p0 = (x1 + ht * nx, y1 + ht * ny)
            p1 = (x2 + ht * nx, y2 + ht * ny)
            p2 = (x2 - ht * nx, y2 - ht * ny)
            p3 = (x1 - ht * nx, y1 - ht * ny)

            wall_poly = Polygon([p0, p1, p2, p3])
            all_2d_points.extend([p0, p1, p2, p3])
            wall_centerline = LineString([(x1, y1), (x2, y2)])

        # Subtract door/window openings that cut through Z_cut
        for child in wall.children:
            c_base_z = w_base_z + child.sill_height
            c_top_z = c_base_z + child.height

            # Is the opening cut at cut_elev?
            if c_base_z <= cut_elev <= c_top_z:
                d1 = child.offset_distance
                w_child = child.width
                d2 = d1 + w_child

                if wall_arc is not None:
                    c_center_x, c_center_y, wall_angle_deg = arc_point_and_tangent_at_distance(
                        wall_arc, d1 + w_child / 2.0
                    )
                    tan_rad = math.radians(wall_angle_deg)
                    c_ux, c_uy = math.cos(tan_rad), math.sin(tan_rad)
                    c_nx, c_ny = -c_uy, c_ux
                    opening_poly = _create_rotated_box(
                        c_center_x, c_center_y, w_child, thickness + 0.04, wall_angle_deg
                    )
                    wall_poly = wall_poly.difference(opening_poly)
                else:
                    c_ux, c_uy = ux, uy
                    c_nx, c_ny = -c_uy, c_ux
                    # Opening subtract polygon
                    o0 = (x1 + d1 * c_ux + (ht + 0.02) * c_nx, y1 + d1 * c_uy + (ht + 0.02) * c_ny)
                    o1 = (x1 + d2 * c_ux + (ht + 0.02) * c_nx, y1 + d2 * c_uy + (ht + 0.02) * c_ny)
                    o2 = (x1 + d2 * c_ux - (ht + 0.02) * c_nx, y1 + d2 * c_uy - (ht + 0.02) * c_ny)
                    o3 = (x1 + d1 * c_ux - (ht + 0.02) * c_nx, y1 + d1 * c_uy - (ht + 0.02) * c_ny)
                    opening_poly = Polygon([o0, o1, o2, o3])

                    wall_poly = wall_poly.difference(opening_poly)

                    # Add cut primitive for Door or Window
                    c_center_x = x1 + (d1 + w_child / 2.0) * c_ux
                    c_center_y = y1 + (d1 + w_child / 2.0) * c_uy
                    wall_angle_deg = math.degrees(math.atan2(c_uy, c_ux))

                f_thick = getattr(child, "frame_thickness", 0.05) or 0.05
                frame_poly = _create_rotated_box(c_center_x, c_center_y, w_child, f_thick, wall_angle_deg)

                elem_cls = "IfcDoor" if isinstance(child, ResolvedDoor) else "IfcWindow"
                op_raw = getattr(child.element, "operation_type", None) or getattr(child, "operation_type", None) or ""
                op_upper = str(op_raw).upper()

                # For doors, generate door leaf line and 90-degree swing arc projection
                if isinstance(child, ResolvedDoor):
                    door_w = child.width
                    is_double = "DOUBLE" in op_upper or "DOUBLE" in child.tag.upper() or door_w >= 1.60
                    is_sliding = "SLID" in op_upper or "SLID" in child.tag.upper()

                    if is_double:
                        # Double swing door: two leaves swinging from opposite jambs
                        w_half = door_w / 2.0
                        # Left leaf
                        h1_x = x1 + d1 * ux
                        h1_y = y1 + d1 * uy
                        l1_x = h1_x + w_half * (-uy)
                        l1_y = h1_y + w_half * ux
                        # Right leaf
                        h2_x = x1 + d2 * ux
                        h2_y = y1 + d2 * uy
                        l2_x = h2_x + w_half * (-uy)
                        l2_y = h2_y + w_half * ux

                        projection_elements.append(ProjectionElement(
                            tag=f"{child.tag}-Leaf-Left",
                            element_class="IfcDoorLeaf",
                            category="low_projection",
                            geometry=LineString([(h1_x, h1_y), (l1_x, l1_y)]),
                            layer=f"{child.layer}/leaf",
                            properties={
                                "host_door": child.tag,
                                "is_double": True,
                                "leaf_side": "left",
                                "width": w_half,
                                "hinge_point": (h1_x, h1_y),
                                "swing_vector": (-uy, ux),
                            },
                        ))
                        projection_elements.append(ProjectionElement(
                            tag=f"{child.tag}-Leaf-Right",
                            element_class="IfcDoorLeaf",
                            category="low_projection",
                            geometry=LineString([(h2_x, h2_y), (l2_x, l2_y)]),
                            layer=f"{child.layer}/leaf",
                            properties={
                                "host_door": child.tag,
                                "is_double": True,
                                "leaf_side": "right",
                                "width": w_half,
                                "hinge_point": (h2_x, h2_y),
                                "swing_vector": (-uy, ux),
                            },
                        ))
                    elif is_sliding:
                        # Sliding door: leaf lines parallel to wall
                        pass
                    else:
                        # Single swing door: one leaf
                        hinge_x = x1 + d1 * ux
                        hinge_y = y1 + d1 * uy
                        leaf_x = hinge_x + door_w * (-uy)
                        leaf_y = hinge_y + door_w * ux
                        door_leaf_geom = LineString([(hinge_x, hinge_y), (leaf_x, leaf_y)])

                        projection_elements.append(ProjectionElement(
                            tag=f"{child.tag}-Leaf",
                            element_class="IfcDoorLeaf",
                            category="low_projection",
                            geometry=door_leaf_geom,
                            layer=f"{child.layer}/leaf",
                            properties={
                                "host_door": child.tag,
                                "is_double": False,
                                "width": child.width,
                                "hinge_point": (hinge_x, hinge_y),
                                "swing_vector": (-uy, ux),
                            },
                        ))

                # Identify window type
                win_sliding = False
                win_awning = False
                if elem_cls == "IfcWindow":
                    win_sliding = "SLID" in op_upper or "SLID" in child.tag.upper()
                    win_awning = "AWN" in op_upper or "CASE" in op_upper or "กระทุ้ง" in getattr(child.element, "name", "").lower()

                cut_elements.append(CutElement(
                    tag=child.tag,
                    element_class=elem_cls,
                    category="medium_cut",
                    geometry=frame_poly,
                    centerline=LineString([(x1 + d1 * ux, y1 + d1 * uy), (x1 + d2 * ux, y1 + d2 * uy)]),
                    layer=child.layer,
                    properties={
                        "host_wall": wall.tag,
                        "width": child.width,
                        "height": child.height,
                        "sill_height": child.sill_height,
                        "frame_thickness": f_thick,
                        "has_leaf": isinstance(child, ResolvedDoor),
                        "operation_type": op_upper or ("DOUBLE_SWING" if (isinstance(child, ResolvedDoor) and (child.width >= 1.6 or "DOUBLE" in child.tag.upper())) else "SINGLE_SWING"),
                        "is_double": isinstance(child, ResolvedDoor) and (child.width >= 1.6 or "DOUBLE" in child.tag.upper() or "DOUBLE" in op_upper),
                        "is_sliding": (isinstance(child, ResolvedDoor) and ("SLID" in op_upper or "SLID" in child.tag.upper())) or win_sliding,
                        "is_awning": win_awning,
                        "wall_angle_deg": wall_angle_deg,
                        "center": (c_center_x, c_center_y),
                    },
                ))

        category: Literal["heavy_cut", "medium_cut"] = (
            "heavy_cut" if _is_load_bearing_wall(wall) else "medium_cut"
        )
        mat_lower = (wall.element.material or "").lower()
        w_hatch = "concrete" if ("conc" in mat_lower or "คอนกรีต" in mat_lower or _is_load_bearing_wall(wall)) else "wall"

        cut_elements.append(CutElement(
            tag=wall.tag,
            element_class="IfcWall",
            category=category,
            geometry=wall_poly,
            centerline=wall_centerline,
            layer=wall.layer,
            hatch_pattern=w_hatch,
            properties={
                "material": wall.element.material,
                "thickness": wall.thickness,
                "height": wall.height,
                "hatch_pattern": w_hatch,
            },
        ))

    # 2. Process Columns
    for col in resolved.columns:
        z1 = min(col.start_point[2], col.end_point[2])
        z2 = max(col.start_point[2], col.end_point[2])

        if not (z1 <= cut_elev <= z2):
            continue

        # Position at cut_elev
        if abs(z2 - z1) > 1e-4:
            t_val = (cut_elev - col.start_point[2]) / (col.end_point[2] - col.start_point[2])
            cx = col.start_point[0] + t_val * (col.end_point[0] - col.start_point[0])
            cy = col.start_point[1] + t_val * (col.end_point[1] - col.start_point[1])
        else:
            cx, cy = col.start_point[0], col.start_point[1]

        all_2d_points.append((cx, cy))

        prof = col.element.profile
        if isinstance(prof, BoxProfile) or getattr(prof, "shape", "BOX") == "BOX":
            w = prof.width
            d = prof.depth
            poly = Polygon([
                (cx - w / 2.0, cy - d / 2.0),
                (cx + w / 2.0, cy - d / 2.0),
                (cx + w / 2.0, cy + d / 2.0),
                (cx - w / 2.0, cy + d / 2.0),
            ])
        elif isinstance(prof, CircularProfile) or getattr(prof, "shape", "") == "CIRCULAR":
            r = prof.radius or 0.15
            poly = Point(cx, cy).buffer(r)
        elif isinstance(prof, EllipseProfile) or getattr(prof, "shape", "") == "ELLIPSE":
            a = prof.semi_major_axis or 0.15
            b = prof.semi_minor_axis or 0.10
            # Approximate ellipse
            poly = Point(cx, cy).buffer(a)
        else:
            w = getattr(prof, "width", 0.30)
            d = getattr(prof, "depth", 0.30)
            poly = Polygon([
                (cx - w / 2.0, cy - d / 2.0),
                (cx + w / 2.0, cy - d / 2.0),
                (cx + w / 2.0, cy + d / 2.0),
                (cx - w / 2.0, cy + d / 2.0),
            ])

        cut_elements.append(CutElement(
            tag=col.tag,
            element_class="IfcColumn",
            category="heavy_cut",
            geometry=poly,
            centerline=Point(cx, cy),
            layer=col.layer,
            hatch_pattern="concrete",
            properties={
                "material": col.element.material,
                "height": col.height,
                "hatch_pattern": "concrete",
            },
        ))

    # 2b. Process Beams
    for beam in resolved.beams:
        x1, y1, z1 = beam.start_point
        x2, y2, z2 = beam.end_point
        all_2d_points.extend([(x1, y1), (x2, y2)])

        b_width = beam.width
        b_depth = beam.depth

        z_top = max(z1, z2)
        z_soffit = min(z1, z2) - b_depth

        # Check if cut-plane intersects or views the beam
        is_cut = (z_soffit <= cut_elev <= z_top)
        is_projection = (z_top >= storey_elev and z_soffit <= cut_elev + 2.0)

        if not (is_cut or is_projection):
            continue

        dx = x2 - x1
        dy = y2 - y1
        span = math.hypot(dx, dy)
        if span <= 0:
            continue

        ux = dx / span
        uy = dy / span
        nx, ny = -uy, ux

        hw = b_width / 2.0
        p0 = (x1 + hw * nx, y1 + hw * ny)
        p1 = (x2 + hw * nx, y2 + hw * ny)
        p2 = (x2 - hw * nx, y2 - hw * ny)
        p3 = (x1 - hw * nx, y1 - hw * ny)

        beam_poly = Polygon([p0, p1, p2, p3])
        all_2d_points.extend([p0, p1, p2, p3])

        if is_cut:
            cut_elements.append(CutElement(
                tag=beam.tag,
                element_class="IfcBeam",
                category="medium_cut",
                geometry=beam_poly,
                centerline=LineString([(x1, y1), (x2, y2)]),
                layer=beam.layer,
                properties={
                    "material": beam.element.material,
                    "width": b_width,
                    "depth": b_depth,
                    "span_length": beam.span_length,
                },
            ))
        else:
            projection_elements.append(ProjectionElement(
                tag=beam.tag,
                element_class="IfcBeam",
                category="low_projection",
                geometry=beam_poly,
                layer=beam.layer,
                properties={
                    "material": beam.element.material,
                    "width": b_width,
                    "depth": b_depth,
                    "span_length": beam.span_length,
                },
            ))

    # 3. Process Floor Slabs (Low Projection)
    for slab in resolved.slabs:
        s_z = slab.center[2]
        # Slab below cut_elev
        if s_z <= cut_elev:
            pts_2d = [(p[0], p[1]) for p in slab.polygon]
            all_2d_points.extend(pts_2d)

            if len(pts_2d) >= 3:
                s_poly = Polygon(pts_2d)

                # Subtract voids if present
                for void_pts_3d in slab.voids:
                    v_pts_2d = [(vp[0], vp[1]) for vp in void_pts_3d]
                    if len(v_pts_2d) >= 3:
                        v_poly = Polygon(v_pts_2d)
                        s_poly = s_poly.difference(v_poly)

                projection_elements.append(ProjectionElement(
                    tag=slab.tag,
                    element_class="IfcSlab",
                    category="low_projection",
                    geometry=s_poly,
                    layer=slab.layer,
                    properties={
                        "material": slab.element.material,
                        "thickness": slab.thickness,
                        "area": slab.area,
                    },
                ))

    # 4. Process Stairs (Low Projection / Cut)
    for stair in resolved.stairs:
        for step in stair.steps:
            if step.position[2] <= cut_elev:
                if step.polygon and len(step.polygon) >= 3:
                    st_pts_2d = [(p[0], p[1]) for p in step.polygon]
                    st_poly = Polygon(st_pts_2d)
                else:
                    scx, scy, _ = step.position
                    st_poly = _create_rotated_box(scx, scy, step.width, step.tread, math.degrees(step.rotation))

                projection_elements.append(ProjectionElement(
                    tag=f"{stair.tag}-Step-{step.step_index}",
                    element_class="IfcStairStep",
                    category="low_projection",
                    geometry=st_poly,
                    layer=stair.layer,
                    properties={
                        "flight": step.flight_tag,
                        "riser": step.riser,
                        "tread": step.tread,
                        "step_index": step.step_index,
                    },
                ))

        # Add Walking Line, Up Arrow and Break Line for each flight
        for flight in getattr(stair, "flights", []) or []:
            sx, sy = flight.start_point[0], flight.start_point[1]
            ex, ey = flight.end_point[0], flight.end_point[1]
            dx, dy = ex - sx, ey - sy
            flen = math.hypot(dx, dy)
            if flen > 1e-4:
                ux, uy = dx / flen, dy / flen
                # Walking line along flight centerline
                walk_geom = LineString([(sx, sy), (ex, ey)])
                projection_elements.append(ProjectionElement(
                    tag=f"{flight.tag}-WalkLine",
                    element_class="IfcStairWalkingLine",
                    category="low_projection",
                    geometry=walk_geom,
                    layer=f"{stair.layer}/walkline",
                    properties={
                        "start": (sx, sy),
                        "end": (ex, ey),
                        "direction": (ux, uy),
                        "length": flen,
                        "flight_width": flight.width,
                        "label": "UP",
                    },
                ))

                # Architectural zigzag break line across flight
                mx, my = (sx + ex) / 2.0, (sy + ey) / 2.0
                px, py = -uy, ux  # perpendicular normal
                hw = flight.width * 0.60
                b0 = (mx - px * hw, my - py * hw)
                b1 = (mx - px * (hw * 0.20) - ux * 0.15, my - py * (hw * 0.20) - uy * 0.15)
                b2 = (mx + px * (hw * 0.20) + ux * 0.15, my + py * (hw * 0.20) + uy * 0.15)
                b3 = (mx + px * hw, my + py * hw)
                break_geom = LineString([b0, b1, b2, b3])
                projection_elements.append(ProjectionElement(
                    tag=f"{flight.tag}-BreakLine",
                    element_class="IfcStairBreakLine",
                    category="low_projection",
                    geometry=break_geom,
                    layer=f"{stair.layer}/breakline",
                    properties={
                        "center": (mx, my),
                        "flight_width": flight.width,
                    },
                ))

    # 5. Process Proxies
    for proxy in resolved.proxies:
        px, py, pz = proxy.position
        w, d, h = proxy.dimensions
        p_base_z = pz
        p_top_z = pz + h
        rot_z = proxy.rotation[2] if (proxy.rotation and len(proxy.rotation) >= 3) else 0.0

        all_2d_points.append((px, py))
        proxy_poly = _create_rotated_box(px, py, w, d, rot_z)

        # Detect if proxy represents stage, counter, or furniture
        proxy_tag_u = (proxy.tag or "").upper()
        proxy_pt_u = str(proxy.predefined_type or "").upper()
        if "STAGE" in proxy_tag_u or "STAGE" in proxy_pt_u:
            sym = "STAGE"
        elif "COUNTER" in proxy_tag_u or "COUNTER" in proxy_pt_u or "BAR" in proxy_tag_u:
            sym = "COUNTER"
        else:
            sym = proxy_pt_u or "GENERIC"

        proxy_props = {
            "ifc_class": proxy.ifc_class,
            "predefined_type": proxy.predefined_type,
            "symbol_type": sym,
            "dimensions": proxy.dimensions,
            "center": (px, py),
            "rotation_deg": rot_z,
        }

        if p_base_z <= cut_elev <= p_top_z:
            cut_elements.append(CutElement(
                tag=proxy.tag,
                element_class=proxy.ifc_class,
                category="medium_cut",
                geometry=proxy_poly,
                centerline=Point(px, py),
                layer=proxy.layer,
                properties=proxy_props,
            ))
        elif p_top_z <= cut_elev:
            projection_elements.append(ProjectionElement(
                tag=proxy.tag,
                element_class=proxy.ifc_class,
                category="low_projection",
                geometry=proxy_poly,
                layer=proxy.layer,
                properties=proxy_props,
            ))

    # 6. Process Furniture (Low Projection / Medium Cut)
    for furn in getattr(resolved, "furniture", []) or []:
        if furn.position[2] <= cut_elev:
            fx, fy, _ = furn.position
            all_2d_points.append((fx, fy))
            w, d, _ = furn.dimensions
            rot_raw = 0.0
            if furn.rotation:
                if isinstance(furn.rotation, (int, float)):
                    rot_raw = float(furn.rotation)
                elif len(furn.rotation) >= 3:
                    rot_raw = float(furn.rotation[2])
            rot_z_deg = rot_raw if abs(rot_raw) > 2.0 * math.pi else math.degrees(rot_raw)
            furn_poly = _create_rotated_box(fx, fy, w, d, rot_z_deg)

            # Classify Architectural 2D Symbol Type
            p_type = getattr(furn, "predefined_type", None) or getattr(furn.element, "predefined_type", None) or ""
            name = getattr(furn.element, "name", "") or ""
            tag = furn.tag or ""
            combined_text = f"{p_type} {tag} {name}".upper()

            if "CHAIR" in combined_text or "เก้าอี้" in name or "STOOL" in combined_text or "SEAT" in combined_text:
                sym_type = "CHAIR"
            elif "SOFA" in combined_text or "โซฟา" in name or "COUCH" in combined_text:
                sym_type = "SOFA"
            elif "BED" in combined_text or "เตียง" in name:
                sym_type = "BED"
            elif "COUNTER" in combined_text or "เคาน์เตอร์" in name or "เคาเตอร์" in name or "CASHIER" in combined_text or "BAR" in combined_text:
                sym_type = "COUNTER"
            elif "DESK" in combined_text:
                sym_type = "DESK"
            elif "TABLE" in combined_text or "โต๊ะ" in name:
                sym_type = "TABLE"
            else:
                sym_type = "GENERIC"

            projection_elements.append(ProjectionElement(
                tag=furn.tag,
                element_class=furn.ifc_class,
                category="low_projection",
                geometry=furn_poly,
                layer=furn.layer,
                properties={
                    "furniture_type": sym_type,
                    "symbol_type": sym_type,
                    "predefined_type": p_type or sym_type,
                    "name": name,
                    "center": (fx, fy),
                    "rotation_deg": rot_z_deg,
                    "dimensions": furn.dimensions,
                },
            ))

    # 7. Process Discrete Accessories (Cut / Low Projection)
    for da in getattr(resolved, "discrete_accessories", []) or []:
        z_base = da.position[2]
        z_top = z_base + da.height
        if z_base <= cut_elev <= z_top or z_base <= cut_elev:
            dx, dy, _ = da.position
            all_2d_points.append((dx, dy))
            rot_deg = da.rotation[2] if isinstance(da.rotation, (list, tuple)) and len(da.rotation) >= 3 else 0.0
            da_poly = _create_rotated_box(dx, dy, da.width, da.depth, rot_deg)

            cat = "medium_cut" if z_base <= cut_elev <= z_top else "low_projection"
            if cat == "medium_cut":
                cut_elements.append(CutElement(
                    tag=da.tag,
                    element_class="IfcDiscreteAccessory",
                    category="medium_cut",
                    geometry=da_poly,
                    layer=da.layer,
                    properties={
                        "predefined_type": da.predefined_type,
                        "width": da.width,
                        "depth": da.depth,
                        "height": da.height,
                    },
                ))
            else:
                projection_elements.append(ProjectionElement(
                    tag=da.tag,
                    element_class="IfcDiscreteAccessory",
                    category="low_projection",
                    geometry=da_poly,
                    layer=da.layer,
                    properties={
                        "predefined_type": da.predefined_type,
                        "width": da.width,
                        "depth": da.depth,
                        "height": da.height,
                    },
                ))

    # 8. Process Sanitary & MEP Terminals (Low Projection)
    for term in resolved.sanitary_terminals:
        if term.position[2] <= cut_elev:
            tx, ty, _ = term.position
            all_2d_points.append((tx, ty))
            w, d, _ = term.dimensions
            term_poly = _create_rotated_box(tx, ty, w, d, term.rotation)

            tag_u = term.tag.upper()
            name_u = getattr(term.element, "name", "").upper() if hasattr(term, "element") else ""
            term_u = str(getattr(term, "terminal_type", "")).upper()
            comb = f"{tag_u} {name_u} {term_u}"

            if "WC" in comb or "TOILET" in comb or "สุขภัณฑ์" in name_u or "ชักโครก" in name_u:
                s_type = "WC"
            elif "BASIN" in comb or "SINK" in comb or "อ่างล้าง" in name_u or "LAVATORY" in comb:
                s_type = "WASHBASIN"
            elif "BATH" in comb or "TUB" in comb or "อ่างอาบน้ำ" in name_u:
                s_type = "BATHTUB"
            elif "URINAL" in comb or "โถปัสสาวะ" in name_u:
                s_type = "URINAL"
            else:
                s_type = "GENERIC"

            projection_elements.append(ProjectionElement(
                tag=term.tag,
                element_class="IfcSanitaryTerminal",
                category="low_projection",
                geometry=term_poly,
                layer=term.layer,
                properties={
                    "sanitary_type": s_type,
                    "symbol_type": s_type,
                    "terminal_type": term.terminal_type,
                    "center": (tx, ty),
                    "rotation_deg": term.rotation,
                    "dimensions": term.dimensions,
                },
            ))

    # Process Custom Elements & IfcFlowFitting (Cut & Low Projection)
    from debim.resolver import ResolvedSweptDisk
    for custom in getattr(resolved, "custom_elements", []) or []:
        elem_cls = "IfcFlowFitting" if ("fitting" in (custom.layer or "").lower() or "fitting" in custom.tag.lower() or any(kw in custom.tag.lower() for kw in ["elbow", "tee", "transition", "bend", "reducer"])) else "IfcCustomElement"
        if custom.resolved_solid and isinstance(custom.resolved_solid, ResolvedSweptDisk):
            s = custom.resolved_solid
            min_z = s.bounding_box.get("min_z", s.centroid[2] - 0.1)
            max_z = s.bounding_box.get("max_z", s.centroid[2] + 0.1)

            cx, cy = s.centroid[0], s.centroid[1]
            all_2d_points.append((cx, cy))
            r = s.radius
            fit_poly = Point(cx, cy).buffer(r)

            if min_z <= cut_elev <= max_z:
                cut_elements.append(CutElement(
                    tag=custom.tag,
                    element_class=elem_cls,
                    category="medium_cut",
                    geometry=fit_poly,
                    layer=custom.layer,
                    properties={"radius": r, "centroid": s.centroid},
                ))
            elif max_z <= cut_elev:
                projection_elements.append(ProjectionElement(
                    tag=custom.tag,
                    element_class=elem_cls,
                    category="low_projection",
                    geometry=fit_poly,
                    layer=custom.layer,
                    properties={"radius": r, "centroid": s.centroid},
                ))
        else:
            cx, cy, cz = custom.position
            all_2d_points.append((cx, cy))
            if custom.dimensions:
                w = custom.dimensions.width
                d = custom.dimensions.depth if custom.dimensions.depth is not None else w
                h = custom.dimensions.height
            else:
                w, d, h = 0.3, 0.3, 0.3

            c_base_z = cz
            c_top_z = cz + h
            rot_z = custom.rotation[2] if (custom.rotation and len(custom.rotation) >= 3) else 0.0
            custom_poly = _create_rotated_box(cx, cy, w, d, rot_z)

            if c_base_z <= cut_elev <= c_top_z:
                cut_elements.append(CutElement(
                    tag=custom.tag,
                    element_class=elem_cls,
                    category="medium_cut",
                    geometry=custom_poly,
                    centerline=Point(cx, cy),
                    layer=custom.layer,
                    properties={
                        "layer": custom.layer,
                        "dimensions": [w, d, h],
                    },
                ))
            elif c_top_z <= cut_elev:
                projection_elements.append(ProjectionElement(
                    tag=custom.tag,
                    element_class=elem_cls,
                    category="low_projection",
                    geometry=custom_poly,
                    layer=custom.layer,
                    properties={
                        "layer": custom.layer,
                        "dimensions": [w, d, h],
                    },
                ))

    # Process Flow Controllers (Cut & Low Projection)
    for fc in getattr(resolved, "flow_controllers", []):
        fc_base_z = fc.position[2]
        fc_top_z = fc_base_z + fc.dimensions[2]
        cx, cy, _ = fc.position
        all_2d_points.append((cx, cy))
        w, d = fc.dimensions[0], fc.dimensions[1]
        fc_poly = _create_rotated_box(cx, cy, w, d, fc.rotation_angle)

        if fc_base_z <= cut_elev <= fc_top_z:
            cut_elements.append(CutElement(
                tag=fc.tag,
                element_class="IfcFlowController",
                category="medium_cut",
                geometry=fc_poly,
                centerline=Point(cx, cy),
                layer=fc.layer,
                properties={
                    "controller_type": fc.controller_type,
                    "predefined_type": fc.predefined_type,
                    "air_flow_rate_m3h": fc.air_flow_rate_m3h,
                },
            ))
        elif fc_base_z < cut_elev:
            projection_elements.append(ProjectionElement(
                tag=fc.tag,
                element_class="IfcFlowController",
                category="low_projection",
                geometry=fc_poly,
                layer=fc.layer,
                properties={
                    "controller_type": fc.controller_type,
                    "predefined_type": fc.predefined_type,
                },
            ))

    for term in resolved.waste_terminals:
        if term.position[2] <= cut_elev:
            tx, ty, _ = term.position
            all_2d_points.append((tx, ty))
            w, d, _ = term.dimensions
            term_poly = _create_rotated_box(tx, ty, w, d, term.rotation)

            projection_elements.append(ProjectionElement(
                tag=term.tag,
                element_class="IfcWasteTerminal",
                category="low_projection",
                geometry=term_poly,
                layer=term.layer,
                properties={
                    "terminal_type": term.terminal_type,
                    "dimensions": term.dimensions,
                },
            ))

    # 6. Process Coverings (Low Projection)
    for cov in getattr(resolved, "coverings", []) or []:
        cov_z = cov.center[2]
        if cov_z <= cut_elev:
            if cov.polygon and len(cov.polygon) >= 3:
                c_pts_2d = [(p[0], p[1]) for p in cov.polygon]
                all_2d_points.extend(c_pts_2d)
                cov_poly = Polygon(c_pts_2d)
            else:
                cx, cy = cov.center[0], cov.center[1]
                all_2d_points.append((cx, cy))
                w = math.sqrt(cov.area) if cov.area > 0 else 1.0
                cov_poly = _create_rotated_box(cx, cy, w, w, 0.0)

            projection_elements.append(ProjectionElement(
                tag=cov.tag,
                element_class="IfcCovering",
                category="low_projection",
                geometry=cov_poly,
                layer=cov.layer,
                properties={
                    "covering_type": cov.covering_type,
                    "material": cov.element.material if cov.element else None,
                    "thickness": cov.thickness,
                    "area": cov.area,
                },
            ))

    # 7. Calculate Bounding Box
    if all_2d_points:
        xs = [p[0] for p in all_2d_points]
        ys = [p[1] for p in all_2d_points]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
    else:
        grid_x_vals = list(manifest.grids.axes_x.values())
        grid_y_vals = list(manifest.grids.axes_y.values())
        min_x = min(grid_x_vals) if grid_x_vals else 0.0
        max_x = max(grid_x_vals) if grid_x_vals else 10.0
        min_y = min(grid_y_vals) if grid_y_vals else 0.0
        max_y = max(grid_y_vals) if grid_y_vals else 10.0

    margin = 2.0
    bbox_min_x = min_x - margin
    bbox_max_x = max_x + margin
    bbox_min_y = min_y - margin
    bbox_max_y = max_y + margin

    # 7. Generate Grid Lines (GridLine2D)
    grid_lines_2d: List[GridLine2D] = []

    # X-Axes (Vertical grid lines along X)
    for g_id, x_pos in manifest.grids.axes_x.items():
        line = LineString([(x_pos, bbox_min_y), (x_pos, bbox_max_y)])
        grid_lines_2d.append(GridLine2D(
            id=g_id,
            axis="X",
            position=x_pos,
            start=(x_pos, bbox_min_y),
            end=(x_pos, bbox_max_y),
            line=line,
        ))

    # Y-Axes (Horizontal grid lines along Y)
    for g_id, y_pos in manifest.grids.axes_y.items():
        line = LineString([(bbox_min_x, y_pos), (bbox_max_x, y_pos)])
        grid_lines_2d.append(GridLine2D(
            id=g_id,
            axis="Y",
            position=y_pos,
            start=(bbox_min_x, y_pos),
            end=(bbox_max_x, y_pos),
            line=line,
        ))

    return CutPlaneResult(
        storey_id=storey.id,
        storey_name=storey.name,
        storey_elevation=storey.elevation,
        cut_offset_z=cut_offset_z,
        cut_elevation=cut_elev,
        cut_elements=cut_elements,
        projection_elements=projection_elements,
        grid_lines=grid_lines_2d,
        bounds=(round(bbox_min_x, 4), round(bbox_min_y, 4), round(bbox_max_x, 4), round(bbox_max_y, 4)),
    )


def project_2d_floor_plan(
    manifest_or_resolved: Union[ProjectManifest, ResolvedManifest],
    storey_id: str,
    cut_offset_z: float = 1.20,
) -> CutPlaneResult:
    """Alias for slice_storey."""
    return slice_storey(manifest_or_resolved, storey_id, cut_offset_z)
