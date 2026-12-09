"""Tests for curved wall (arc / radius / bulge / 3-point) support."""

import math
import pytest

from debim.geometry import (
    arc_point_and_tangent_at_distance,
    arc_wall_footprint,
    compute_arc_geometry,
    create_curved_wall,
    sample_arc_points,
)
from debim.qto import calculate_qto
from debim.resolver import SpatialResolver
from debim.schema import Grids, IfcDoor, IfcWall, Material, ProjectInfo, ProjectManifest, SpatialStructure, Storey, WallPlacement


def _base_manifest(elements):
    return ProjectManifest(
        project=ProjectInfo(id="CURVE-TEST", name="Curved Wall Test"),
        spatial_structure=SpatialStructure(
            storeys=[Storey(id="L1", name="Ground", elevation=0.0, height=3.0)]
        ),
        grids=Grids(
            axes_x={"1": 0.0, "2": 4.0},
            axes_y={"A": 0.0, "B": 4.0},
        ),
        materials=[
            Material(id="CONC_240", name="Concrete 240 ksc", category="concrete"),
        ],
        elements=elements,
    )


def test_arc_geometry_semicircle_radius():
    arc = compute_arc_geometry((0.0, 0.0), (4.0, 0.0), radius=2.0, arc_direction="ccw")
    assert arc is not None
    assert math.isclose(arc.center[0], 2.0, abs_tol=1e-6)
    assert math.isclose(arc.center[1], 0.0, abs_tol=1e-6)
    assert math.isclose(arc.radius, 2.0, abs_tol=1e-6)
    assert math.isclose(arc.sweep_angle, math.pi, abs_tol=1e-6)
    assert math.isclose(arc.arc_length, 2.0 * math.pi, abs_tol=1e-6)


def test_arc_geometry_cw_and_large_arc():
    arc_cw = compute_arc_geometry((0.0, 0.0), (4.0, 0.0), radius=2.0, arc_direction="cw")
    assert arc_cw is not None
    assert math.isclose(arc_cw.sweep_angle, -math.pi, abs_tol=1e-6)

    arc_major = compute_arc_geometry((0.0, 0.0), (2.0, 0.0), radius=2.0, arc_direction="ccw", large_arc=True)
    assert arc_major is not None
    assert abs(arc_major.sweep_angle) > math.pi


def test_arc_geometry_bulge_and_three_points():
    # Semicircle CCW has bulge = tan(pi/4) = 1.0
    arc_b = compute_arc_geometry((0.0, 0.0), (4.0, 0.0), bulge=1.0)
    assert arc_b is not None
    assert math.isclose(arc_b.radius, 2.0, abs_tol=1e-6)
    assert math.isclose(arc_b.arc_length, 2.0 * math.pi, abs_tol=1e-6)

    # 3-point semicircle passing through (2, -2)
    arc_3pt = compute_arc_geometry((0.0, 0.0), (4.0, 0.0), mid_point=(2.0, -2.0))
    assert arc_3pt is not None
    assert math.isclose(arc_3pt.center[0], 2.0, abs_tol=1e-6)
    assert math.isclose(arc_3pt.center[1], 0.0, abs_tol=1e-6)
    assert math.isclose(arc_3pt.radius, 2.0, abs_tol=1e-6)
    assert math.isclose(arc_3pt.arc_length, 2.0 * math.pi, abs_tol=1e-6)


def test_wall_placement_rejects_too_small_radius():
    with pytest.raises(ValueError, match="half the chord length"):
        WallPlacement(
            from_pos=(0.0, 0.0, 0.0),
            to_pos=(4.0, 0.0, 0.0),
            storey="L1",
            radius=1.5,
        )


def test_curved_wall_resolve_and_qto():
    wall = IfcWall(
        tag="W-ARC-1",
        material="CONC_240",
        thickness=0.20,
        height=3.0,
        placement=WallPlacement(
            from_grid=("1", "A"),
            to_grid=("2", "A"),
            storey="L1",
            radius=2.0,
            arc_direction="ccw",
            arc_segments=16,
        ),
        children=[
            IfcDoor(
                tag="D-ARC-1",
                dimensions={"width": 1.0, "height": 2.0},
                offset_distance=math.pi,  # midpoint of semicircle (R=2, L=2*pi)
            )
        ],
    )
    manifest = _base_manifest([wall])
    resolved = SpatialResolver(manifest).resolve()
    assert len(resolved.walls) == 1
    rw = resolved.walls[0]
    assert rw.is_curved is True
    assert math.isclose(rw.length, 2.0 * math.pi, abs_tol=1e-5)
    assert rw.arc_center is not None
    assert math.isclose(rw.arc_center[0], 2.0, abs_tol=1e-5)
    assert math.isclose(rw.arc_center[1], 0.0, abs_tol=1e-5)

    # Door placed at midpoint of lower semicircle -> (2.0, -2.0)
    assert len(rw.children) == 1
    door = rw.children[0]
    assert math.isclose(door.position[0], 2.0, abs_tol=1e-4)
    assert math.isclose(door.position[1], -2.0, abs_tol=1e-4)

    qto = calculate_qto(resolved)
    # Gross area = 2*pi * 3.0, minus door 1.0 * 2.0, volume = net_area * 0.20
    expected_net = 2.0 * math.pi * 3.0 - 2.0
    expected_vol = expected_net * 0.20
    assert math.isclose(qto.total_concrete_volume, expected_vol, rel_tol=1e-3)


def test_create_curved_wall_center_helper_and_projection():
    from debim.draw.projection import slice_storey

    wall = create_curved_wall(
        "W-CENTER",
        material="CONC_240",
        thickness=0.15,
        height=3.0,
        storey="L1",
        center_pos=(2.0, 2.0),
        radius=2.0,
        start_angle_deg=0.0,
        end_angle_deg=90.0,
    )
    manifest = _base_manifest([wall])
    resolved = SpatialResolver(manifest).resolve()
    assert len(resolved.walls) == 1
    rw = resolved.walls[0]
    assert rw.is_curved is True
    assert math.isclose(rw.length, math.pi, abs_tol=1e-4)  # 90 deg of R=2 -> pi

    plan = slice_storey(resolved, "L1", cut_offset_z=1.2)
    wall_cuts = [e for e in plan.cut_elements if e.element_class == "IfcWall"]
    assert len(wall_cuts) == 1
    assert len(wall_cuts[0].centerline.coords) > 2
    assert wall_cuts[0].geometry.area > 0.0
