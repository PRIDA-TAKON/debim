"""Modular DXF entity renderers for debim styled_dxf exporter."""

from debim.draw.dxf_renderers.helpers import (
    DEBIM_APPID,
    DxfRenderContext,
    attach_xdata,
    classify_wall_face_finish,
    default_floor_finish_code,
    ensure_appid,
    ensure_linetypes,
    layer_role_for_class,
    point_in_polygon,
    point_to_segment_dist,
    polygon_centroid,
    rotated_rect,
    should_include_class,
    space_category,
    update_bbox,
    wall_quad,
)

__all__ = [
    "DEBIM_APPID",
    "DxfRenderContext",
    "attach_xdata",
    "classify_wall_face_finish",
    "default_floor_finish_code",
    "ensure_appid",
    "ensure_linetypes",
    "layer_role_for_class",
    "point_in_polygon",
    "point_to_segment_dist",
    "polygon_centroid",
    "rotated_rect",
    "should_include_class",
    "space_category",
    "update_bbox",
    "wall_quad",
]
