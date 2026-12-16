import math
from debim.framing_gen import (
    apply_framing_to_manifest,
    extract_slab_circle_params,
    generate_grid_slab_framing,
    generate_radial_slab_framing,
)


def _circle_pts(r: float, n: int = 32):
    return [
        [round(r * math.cos(2 * math.pi * i / n), 4), round(r * math.sin(2 * math.pi * i / n), 4)]
        for i in range(n)
    ]


def test_radial_roof_with_void():
    beams = generate_radial_slab_framing(
        tag_prefix="RF-FRM",
        material="TIMBER",
        storey="ROOF",
        offset_z=0.1,
        r_outer=6.15,
        r_inner=2.40,
        angles_deg=[i * 22.5 for i in range(16)],
        ring_radii=[2.40, 3.60, 6.125],
    )
    spokes = [b for b in beams if "-SPK-" in b["tag"]]
    rings = [b for b in beams if "-RNG" in b["tag"]]
    assert len(spokes) == 16
    assert len(rings) == 16 * 3
    for spk in spokes:
        p1 = spk["placement"]["from_pos"]
        assert math.hypot(p1[0], p1[1]) >= 2.45


def test_grid_floor_clipped_to_circle():
    boundary = [tuple(p) for p in _circle_pts(6.15, 64)]
    beams = generate_grid_slab_framing(
        tag_prefix="FL-FRM",
        material="TIMBER",
        storey="GL",
        offset_z=0.1,
        boundary=boundary,
        spacing_x=0.60,
        spacing_y=0.60,
    )
    assert len(beams) > 20
    for b in beams:
        p1 = b["placement"]["from_pos"]
        p2 = b["placement"]["to_pos"]
        assert math.hypot(p1[0], p1[1]) <= 6.16
        assert math.hypot(p2[0], p2[1]) <= 6.16


def test_apply_framing_to_manifest_both_modes():
    manifest = {
        "schema": "IFC4-Minimal",
        "project": {"id": "T", "name": "Test"},
        "spatial_structure": {
            "storeys": [
                {"id": "GL", "elevation": 0.0, "height": 0.1},
                {"id": "ROOF", "elevation": 2.5, "height": 0.1},
            ]
        },
        "grids": {"radial": {"axes_r": {"R1": 3.6, "R2": 6.15}, "axes_theta": {f"G{i}": i * 22.5 for i in range(16)}}},
        "materials": [],
        "elements": [
            {
                "class": "IfcSlab",
                "tag": "SPACE-1-FLOOR",
                "thickness": 0.1,
                "placement": {"storey": "GL", "offset_z": 0.1, "boundary": _circle_pts(6.15)},
            },
            {
                "class": "IfcSlab",
                "tag": "SPACE-3-ROOF",
                "thickness": 0.1,
                "placement": {
                    "storey": "ROOF",
                    "offset_z": 0.1,
                    "boundary": _circle_pts(6.15),
                    "voids": [_circle_pts(2.40)],
                },
            },
        ],
    }
    params = extract_slab_circle_params(manifest["elements"][1])
    assert math.isclose(params["r_outer"], 6.15, abs_tol=1e-2)
    assert math.isclose(params["r_inner"], 2.40, abs_tol=1e-2)

    updated, counts = apply_framing_to_manifest(manifest, target="both", floor_mode="grid", roof_mode="radial")
    assert counts["roof"] > 0
    assert counts["floor"] > 0
    # Idempotent re-run
    updated2, counts2 = apply_framing_to_manifest(updated, target="both", floor_mode="radial", roof_mode="radial")
    assert counts2["roof"] == counts["roof"]
    assert counts2["floor"] > 0
