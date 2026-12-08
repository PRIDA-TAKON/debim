"""
Unit tests for QTO Engine (debim.qto).
"""

import pytest
from debim.qto import (
    calculate_qto,
    compute_watertight_mesh_volume,
    get_bar_unit_weight,
    parse_footing_mesh,
    parse_main_bars,
    parse_stirrups,
)
from debim.schema import load_manifest


def test_compute_watertight_mesh_volume():
    """Verify compute_watertight_mesh_volume returns exact volume via Divergence Theorem."""
    import numpy as np

    # Test unit cube centered at origin [-0.5, 0.5]^3 (Volume = 1.0)
    verts = np.array([
        [-0.5, -0.5, -0.5],
        [ 0.5, -0.5, -0.5],
        [ 0.5,  0.5, -0.5],
        [-0.5,  0.5, -0.5],
        [-0.5, -0.5,  0.5],
        [ 0.5, -0.5,  0.5],
        [ 0.5,  0.5,  0.5],
        [-0.5,  0.5,  0.5],
    ], dtype=np.float64)

    # 12 triangular faces of cube
    faces = np.array([
        [0, 2, 1], [0, 3, 2],  # Bottom (-Z)
        [4, 5, 6], [4, 6, 7],  # Top (+Z)
        [0, 1, 5], [0, 5, 4],  # Front (-Y)
        [2, 3, 7], [2, 7, 6],  # Back (+Y)
        [0, 4, 7], [0, 7, 3],  # Left (-X)
        [1, 2, 6], [1, 6, 5],  # Right (+X)
    ], dtype=np.int32)

    vol = compute_watertight_mesh_volume(verts, faces)
    assert vol == pytest.approx(1.0, rel=1e-5)


def test_bar_unit_weight_lookup_and_fallback():
    # Known standard weights
    assert get_bar_unit_weight("RB6") == pytest.approx(0.222, rel=1e-3)
    assert get_bar_unit_weight("RB9") == pytest.approx(0.499, rel=1e-3)
    assert get_bar_unit_weight("DB12") == pytest.approx(0.888, rel=1e-3)
    assert get_bar_unit_weight("DB16") == pytest.approx(1.578, rel=1e-3)
    assert get_bar_unit_weight("DB20") == pytest.approx(2.466, rel=1e-3)
    assert get_bar_unit_weight("DB25") == pytest.approx(3.853, rel=1e-3)

    # Fallback formula: diameter_mm^2 / 162.0
    # For T10 -> 100 / 162 = 0.61728...
    assert get_bar_unit_weight("T10") == pytest.approx(100.0 / 162.0, rel=1e-3)
    assert get_bar_unit_weight("UNKNOWN") == 0.0


def test_parse_main_bars():
    weights, total = parse_main_bars("4-DB16", element_length=3.5)
    # 4 * 3.5 * 1.578 = 22.092
    assert weights["DB16"] == pytest.approx(22.092, rel=1e-2)
    assert total == pytest.approx(22.092, rel=1e-2)

    # Combined notation "2-DB16 + 3-DB20"
    w_comb, tot_comb = parse_main_bars("2-DB16 + 3-DB20", element_length=4.0)
    # 2 * 4.0 * 1.578 = 12.624
    # 3 * 4.0 * 2.466 = 29.592
    assert w_comb["DB16"] == pytest.approx(12.624, rel=1e-2)
    assert w_comb["DB20"] == pytest.approx(29.592, rel=1e-2)
    assert tot_comb == pytest.approx(42.216, rel=1e-2)


def test_parse_stirrups():
    # RB6 @ 0.15m for col height 3.5m, w=0.2m, d=0.2m
    # perim = 0.8m, num = int(3.5/0.15)+1 = 24
    # weight = 24 * 0.8 * 0.222 = 4.2624
    w_dict, total = parse_stirrups("RB6 @ 0.15m", element_length=3.5, width=0.2, depth=0.2)
    assert w_dict["RB6"] == pytest.approx(4.2624, rel=1e-2)
    assert total == pytest.approx(4.2624, rel=1e-2)


def test_parse_footing_mesh():
    # DB12 @ 0.15m across bar_length=1.2m, distribution_length=1.2m
    # num_bars = int(1.2 / 0.15) + 1 = 9
    # total_len = 9 * 1.2 = 10.8m
    # unit weight DB12 = 0.888 kg/m -> 10.8 * 0.888 = 9.5904 kg
    w_dict, total = parse_footing_mesh("DB12 @ 0.15m", bar_length=1.2, distribution_length=1.2)
    assert w_dict["DB12"] == pytest.approx(9.5904, rel=1e-3)
    assert total == pytest.approx(9.5904, rel=1e-3)

    # 4-DB16 main bar syntax fallback
    w_dict_mb, total_mb = parse_footing_mesh("4-DB16", bar_length=1.5, distribution_length=1.5)
    # 4 * 1.5 * 1.578 = 9.468 kg
    assert w_dict_mb["DB16"] == pytest.approx(9.468, rel=1e-3)
    assert total_mb == pytest.approx(9.468, rel=1e-3)


def test_townhouse_qto_calculations(sample_project_path):
    manifest = load_manifest(sample_project_path)
    qto = calculate_qto(manifest)

    # Column C-A1
    col_qto = qto.get_element("C-A1")
    assert col_qto is not None
    assert col_qto.concrete_volume == pytest.approx(0.140, rel=1e-2)
    assert col_qto.formwork_area == pytest.approx(2.800, rel=1e-2)
    assert col_qto.total_rebar_weight == pytest.approx(26.354, rel=1e-2)

    # Beam B-A1_B1 (Gross formwork = 4.00 m², Net after column C-A1 deduction = 3.92 m²)
    beam_qto = qto.get_element("B-A1_B1")
    assert beam_qto is not None
    assert beam_qto.concrete_volume == pytest.approx(0.320, rel=1e-2)
    assert beam_qto.formwork_area == pytest.approx(3.920, rel=1e-2)
    assert beam_qto.total_rebar_weight == pytest.approx(58.384, rel=1e-2)

    # Wall W-A1_A2 (AAC masonry: 0 concrete, 0 formwork, 13.70 m2 masonry)
    wall_qto = qto.get_element("W-A1_A2")
    assert wall_qto is not None
    assert wall_qto.concrete_volume == 0.0
    assert wall_qto.formwork_area == 0.0
    assert wall_qto.wall_masonry_area == pytest.approx(13.70, rel=1e-2)
    assert wall_qto.total_rebar_weight == 0.0

    # Project QTO Totals
    # Total Concrete Volume (Columns + Beams): 0.140 + 0.320 = 0.460 m³
    assert qto.total_concrete_volume == pytest.approx(0.460, rel=1e-2)

    # Total Formwork Area (Columns + Beams): 2.80 + 3.92 = 6.72 m²
    assert qto.total_formwork_area == pytest.approx(6.720, rel=1e-2)

    # Total Rebar Weight: 26.3544 + 58.3836 = 84.738 kg
    assert qto.total_rebar_weight == pytest.approx(84.738, rel=1e-2)


def test_footing_substructure_qto():
    from debim.resolver import ResolvedCustomElement
    from debim.schema import IfcCustomElement, CustomElementPlacement
    from debim.qto import calculate_element_qto

    footing_elem = IfcCustomElement(
        **{
            "class": "IfcCustomElement",
            "tag": "F2-TEST",
            "name": "Footing F2",
            "source": "assets/footing_f2.glb",
            "placement": CustomElementPlacement(position=(0.0, 0.0, 0.0), storey="GL"),
        }
    )
    resolved = ResolvedCustomElement(
        tag="F2-TEST",
        element=footing_elem,
        position=(0.0, 0.0, 0.0),
    )
    eqto = calculate_element_qto(resolved)
    assert eqto.concrete_volume == pytest.approx(0.960, rel=1e-2)
    assert eqto.formwork_area == pytest.approx(3.680, rel=1e-2)
    assert eqto.total_rebar_weight > 0.0
    assert eqto.substructure is not None
    assert eqto.substructure.lean_concrete_volume == pytest.approx(0.120, rel=1e-2)
    assert eqto.substructure.sand_bedding_volume == pytest.approx(0.060, rel=1e-2)
    assert eqto.substructure.pile_count == 2
    assert eqto.substructure.pile_total_length == pytest.approx(24.0, rel=1e-2)


def test_ifcfooting_with_piles_qto():
    from debim.resolver import ResolvedFooting, ResolvedPile
    from debim.schema import IfcFooting, FootingProfile, FootingPlacement, FootingPiles, PileProfile, FootingReinforcement
    from debim.qto import calculate_element_qto

    footing_elem = IfcFooting(
        **{
            "class": "IfcFooting",
            "tag": "F4-01",
            "material": "CONC_240",
            "profile": FootingProfile(width=1.20, depth=1.20, thickness=0.40),
            "placement": FootingPlacement(grid=("1", "A"), storey="L1"),
            "reinforcement": FootingReinforcement(
                mesh_x="DB12 @ 0.15m",
                mesh_y="DB12 @ 0.15m",
            ),
            "piles": FootingPiles(
                count=4,
                profile=PileProfile(shape="HEXAGONAL", dimension=0.15),
                length=6.00,
            ),
        }
    )
    resolved = ResolvedFooting(
        tag="F4-01",
        element=footing_elem,
        position=(0.0, 0.0, -1.50),
        width=1.20,
        depth=1.20,
        thickness=0.40,
        piles=[
            ResolvedPile(
                tag=f"F4-01-P{i+1}",
                position=(0.0, 0.0, -1.50),
                length=6.00,
                dimension=0.15,
                shape="HEXAGONAL",
            )
            for i in range(4)
        ],
    )
    eqto = calculate_element_qto(resolved)
    assert eqto.concrete_volume == pytest.approx(1.20 * 1.20 * 0.40, rel=1e-3)
    assert eqto.formwork_area == pytest.approx(2.0 * (1.20 + 1.20) * 0.40, rel=1e-3)
    assert eqto.rebar_weights["DB12"] == pytest.approx(2 * 9.5904, rel=1e-3)
    assert eqto.total_rebar_weight == pytest.approx(19.1808, rel=1e-3)
    assert eqto.substructure is not None
    assert eqto.substructure.pile_count == 4
    assert eqto.substructure.pile_total_length == pytest.approx(24.0, rel=1e-3)
    assert eqto.substructure.pile_chipping_count == 4
    assert eqto.substructure.lean_concrete_volume == pytest.approx(1.20 * 1.20 * 0.10, rel=1e-3)
    assert eqto.substructure.sand_bedding_volume == pytest.approx(1.20 * 1.20 * 0.05, rel=1e-3)


def test_slab_qto():
    from debim.resolver import ResolvedSlab
    from debim.schema import IfcSlab, SlabPlacement, SlabReinforcement
    from debim.qto import calculate_element_qto

    slab_elem = IfcSlab(
        **{
            "class": "IfcSlab",
            "tag": "S-01",
            "material": "MAT_CONC",
            "thickness": 0.10,
            "slab_type": "SOLID",
            "placement": SlabPlacement(
                boundary=[("1", "A"), ("2", "A"), ("2", "B"), ("1", "B")],
                storey="L1",
            ),
            "reinforcement": SlabReinforcement(mesh="Wire Mesh Ø 4mm @ 0.20m"),
        }
    )
    resolved = ResolvedSlab(
        tag="S-01",
        element=slab_elem,
        polygon=[(0.0, 0.0, 3.5), (4.0, 0.0, 3.5), (4.0, 5.0, 3.5), (0.0, 5.0, 3.5)],
        thickness=0.10,
        area=20.0,
        center=(2.0, 2.5, 3.5),
    )
    eqto = calculate_element_qto(resolved)
    assert eqto.concrete_volume == pytest.approx(2.0, rel=1e-3)  # 20.0 m2 * 0.10m = 2.0 m3
    assert eqto.formwork_area == pytest.approx(20.0, rel=1e-3)  # Soffit area
    assert eqto.total_rebar_weight > 0.0


def test_stair_qto():
    from debim.schema import IfcStair, StairPlacement, StairLanding, StairStepConfig, StairReinforcement
    from debim.resolver import ResolvedStair, ResolvedStairFlight
    from debim.qto import calculate_element_qto

    stair_elem = IfcStair(
        **{
            "class": "IfcStair",
            "tag": "ST-01",
            "material": "MAT_CONC",
            "stair_type": "DOG_LEG",
            "width": 1.00,
            "waist_thickness": 0.12,
            "placement": StairPlacement(
                grid_anchor=("1", "A"),
                from_storey="L1",
                to_storey="L2",
            ),
            "landing": StairLanding(
                elevation=1.875,
                depth=1.00,
                thickness=0.12,
            ),
            "steps": StairStepConfig(
                tread=0.25,
                riser=0.1875,
            ),
            "reinforcement": StairReinforcement(
                main="DB12 @ 0.15m",
                temperature="RB9 @ 0.20m",
            ),
        }
    )

    resolved = ResolvedStair(
        tag="ST-01",
        element=stair_elem,
        flights=[
            ResolvedStairFlight(
                tag="ST-01-F1",
                start_point=(0.0, 0.0, 0.0),
                end_point=(0.0, 2.50, 1.875),
                width=1.00,
                waist_thickness=0.12,
                run_length=2.50,
                rise_height=1.875,
                slope_length=3.125,
                n_risers=10,
                tread=0.25,
                riser=0.1875,
            ),
            ResolvedStairFlight(
                tag="ST-01-F2",
                start_point=(1.0, 3.50, 1.875),
                end_point=(1.0, 1.00, 3.75),
                width=1.00,
                waist_thickness=0.12,
                run_length=2.50,
                rise_height=1.875,
                slope_length=3.125,
                n_risers=10,
                tread=0.25,
                riser=0.1875,
            ),
        ],
        landing_polygon=[(0.0, 2.5, 1.875), (2.0, 2.5, 1.875), (2.0, 3.5, 1.875), (0.0, 3.5, 1.875)],
        landing_thickness=0.12,
        landing_area=2.0,
        total_concrete_volume=1.25,
        total_formwork_area=11.5,
    )

    eqto = calculate_element_qto(resolved)
    assert eqto.concrete_volume == 1.25
    assert eqto.formwork_area == 11.5
    assert eqto.total_rebar_weight > 0.0


def test_wall_finishes_qto():
    from debim.resolver import ResolvedWall, ResolvedDoor
    from debim.schema import IfcWall, WallPlacement, WallFinishesConfig, IfcDoor, Dimensions
    from debim.qto import calculate_element_qto

    wall_elem = IfcWall(
        **{
            "class": "IfcWall",
            "tag": "WALL-TEST-01",
            "material": "BRICK_MON",
            "thickness": 0.10,
            "height": 3.00,
            "placement": WallPlacement(from_grid=("1", "A"), to_grid=("2", "A"), storey="L1"),
            "children": [
                IfcDoor(
                    **{
                        "class": "IfcDoor",
                        "tag": "D-01",
                        "dimensions": Dimensions(width=1.00, height=2.00),
                        "offset_distance": 1.00,
                        "sill_height": 0.0,
                    }
                )
            ],
            "finishes": WallFinishesConfig(
                plaster="BOTH",
                interior_finish="TILES",
                exterior_finish="PAINT",
                tile_height=2.00,
            ),
        }
    )

    resolved = ResolvedWall(
        tag="WALL-TEST-01",
        element=wall_elem,
        start_point=(0.0, 0.0, 0.0),
        end_point=(4.0, 0.0, 0.0),
        length=4.00,
        thickness=0.10,
        height=3.00,
        children=[
            ResolvedDoor(
                tag="D-01",
                element=wall_elem.children[0],
                position=(1.0, 0.0, 0.0),
                width=1.00,
                height=2.00,
                offset_distance=1.00,
                sill_height=0.0,
            )
        ],
    )

    eqto = calculate_element_qto(resolved)
    # Net wall area one side = (4.0 * 3.0) - (1.0 * 2.0) = 12.0 - 2.0 = 10.0 m²
    assert eqto.wall_finishes is not None
    assert eqto.wall_finishes.net_area_one_side == pytest.approx(10.0)
    # Plaster both sides = 2 * 10.0 = 20.0 m²
    assert eqto.wall_finishes.plaster_area == pytest.approx(20.0)
    # Exterior paint = 10.0 m²
    assert eqto.wall_finishes.paint_exterior_area == pytest.approx(10.0)
    # Tile height is 2.00 out of 3.00m = ratio 2/3 of 10.0 m² = 6.667 m²
    assert eqto.wall_finishes.tile_area == pytest.approx(10.0 * (2.0 / 3.0))
    # Interior paint is remaining 1/3 = 3.333 m²
    assert eqto.wall_finishes.paint_interior_area == pytest.approx(10.0 * (1.0 / 3.0))


def test_resolved_door_and_window_qto():
    from debim.resolver import ResolvedDoor, ResolvedWindow
    from debim.schema import IfcDoor, IfcWindow, Dimensions
    from debim.qto import calculate_element_qto

    door_elem = IfcDoor(
        class_="IfcDoor",
        tag="D-01",
        material="DOOR_MAT",
        dimensions=Dimensions(width=0.90, height=2.00),
        offset_distance=1.0,
        sill_height=0.0,
    )
    r_door = ResolvedDoor(
        tag="D-01",
        element=door_elem,
        position=(1.0, 0.0, 0.0),
        width=0.90,
        height=2.00,
        offset_distance=1.0,
        sill_height=0.0,
    )
    door_qto = calculate_element_qto(r_door)
    assert door_qto.tag == "D-01"
    assert door_qto.element_class == "IfcDoor"
    assert door_qto.material == "DOOR_MAT"
    assert door_qto.mep is not None
    assert door_qto.mep.count == 1
    assert door_qto.mep.width == pytest.approx(0.90)
    assert door_qto.mep.height == pytest.approx(2.00)

    win_elem = IfcWindow(
        class_="IfcWindow",
        tag="W-01",
        material="WIN_MAT",
        dimensions=Dimensions(width=1.20, height=1.50),
        offset_distance=2.0,
        sill_height=0.80,
    )
    r_win = ResolvedWindow(
        tag="W-01",
        element=win_elem,
        position=(2.0, 0.0, 0.80),
        width=1.20,
        height=1.50,
        offset_distance=2.0,
        sill_height=0.80,
    )
    win_qto = calculate_element_qto(r_win)
    assert win_qto.tag == "W-01"
    assert win_qto.element_class == "IfcWindow"
    assert win_qto.material == "WIN_MAT"
    assert win_qto.mep is not None
    assert win_qto.mep.count == 1
    assert win_qto.mep.width == pytest.approx(1.20)
    assert win_qto.mep.height == pytest.approx(1.50)


def test_project_qto_opening_counts_and_wall_deductions():
    from debim.schema import (
        ProjectManifest,
        ProjectInfo,
        Grids,
        SpatialStructure,
        Storey,
        IfcWall,
        IfcDoor,
        IfcWindow,
        Dimensions,
        WallPlacement,
        WallFinishesConfig,
        Material,
    )
    from debim.cost import PriceCatalog, PriceItem, estimate_cost

    door = IfcDoor(
        class_="IfcDoor",
        tag="D-MAIN",
        material="MAT_WOOD_DOOR",
        dimensions=Dimensions(width=1.00, height=2.00),  # Area = 2.0 m²
        offset_distance=1.0,
        sill_height=0.0,
    )
    window = IfcWindow(
        class_="IfcWindow",
        tag="W-FRONT",
        material="MAT_ALUM_WIN",
        dimensions=Dimensions(width=1.50, height=1.20),  # Area = 1.8 m²
        offset_distance=3.0,
        sill_height=0.90,
    )

    wall = IfcWall(
        class_="IfcWall",
        tag="W-01",
        material="BRICK_MON",
        thickness=0.10,
        height=3.00,
        placement=WallPlacement(from_grid=("1", "A"), to_grid=("2", "A"), storey="L1"),
        children=[door, window],
        finishes=WallFinishesConfig(
            plaster="BOTH",
            interior_finish="PAINT",
            exterior_finish="PAINT",
        ),
    )

    manifest = ProjectManifest(
        project=ProjectInfo(id="PROJ-01", name="Test Opening Deductions"),
        grids=Grids(axes_x={"1": 0.0, "2": 6.0}, axes_y={"A": 0.0}),
        spatial_structure=SpatialStructure(
            storeys=[Storey(id="L1", name="Level 1", elevation=0.0, height=3.00)]
        ),
        materials=[
            Material(id="BRICK_MON", name="Mon Brick", category="masonry", unit_cost_ref="MAT-BRICK"),
            Material(id="MAT_WOOD_DOOR", name="Timber Door", category="architecture", unit_cost_ref="MAT-DOOR"),
            Material(id="MAT_ALUM_WIN", name="Aluminum Window", category="architecture", unit_cost_ref="MAT-WIN"),
        ],
        elements=[wall],
    )

    qto = calculate_qto(manifest)

    # Gross wall area = 6.0m * 3.0m = 18.0 m²
    # Opening area = (1.00 * 2.00) + (1.50 * 1.20) = 2.00 + 1.80 = 3.80 m²
    # Net wall area = 18.0 - 3.80 = 14.20 m²
    assert qto.total_doors_count == 1
    assert qto.total_windows_count == 1
    assert qto.total_openings_area == pytest.approx(3.80)

    # Wall masonry area (volume / thickness) = 14.20 m²
    assert qto.total_wall_masonry_area == pytest.approx(14.20)
    # Both sides plaster = 2 * 14.20 = 28.40 m²
    assert qto.total_wall_plaster_area == pytest.approx(28.40)

    # Check unit cost mapping for doors and windows
    catalog = PriceCatalog(
        currency="THB",
        items={
            "MAT-DOOR": PriceItem(name="Timber Door", unit="set", material_cost=4000.0, labor_cost=500.0),
            "MAT-WIN": PriceItem(name="Aluminum Window", unit="m2", material_cost=1500.0, labor_cost=300.0),
        },
    )

    cost_est = estimate_cost(qto, catalog, manifest)
    item_map = {item.code: item for item in cost_est.line_items}

    assert "MAT-DOOR" in item_map
    assert item_map["MAT-DOOR"].quantity == pytest.approx(1.0)
    assert item_map["MAT-DOOR"].total_amount == pytest.approx(4500.0)

    assert "MAT-WIN" in item_map
    # Window priced per m² -> quantity should be opening area 1.80 m²
    assert item_map["MAT-WIN"].quantity == pytest.approx(1.80)
    assert item_map["MAT-WIN"].total_amount == pytest.approx(1.80 * 1800.0)


