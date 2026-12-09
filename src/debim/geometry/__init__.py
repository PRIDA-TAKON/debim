"""
Geometry module for debim.
"""

from debim.geometry.arc import (
    ArcGeometry,
    arc_point_and_tangent_at_distance,
    arc_wall_footprint,
    compute_arc_geometry,
    create_curved_wall,
    sample_arc_points,
)
from debim.geometry.loft import (
    evaluate_loft_boundary,
    evaluate_loft_radii,
    generate_curved_spine_columns,
    generate_loft_storey_elements,
)
from debim.geometry.stairs import (
    calculate_stair_parameters,
    generate_parametric_stair,
    generate_stair_railings,
)

__all__ = [
    "ArcGeometry",
    "arc_point_and_tangent_at_distance",
    "arc_wall_footprint",
    "compute_arc_geometry",
    "create_curved_wall",
    "sample_arc_points",
    "evaluate_loft_boundary",
    "evaluate_loft_radii",
    "generate_curved_spine_columns",
    "generate_loft_storey_elements",
    "calculate_stair_parameters",
    "generate_stair_railings",
    "generate_parametric_stair",
]
