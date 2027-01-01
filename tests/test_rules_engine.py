"""Unit tests for the swappable construction law & zoning rule template engine."""

from pathlib import Path
import pytest

from debim.rules_engine import (
    evaluate_rule_template,
    list_rule_templates,
    load_rule_template,
)


EXAMPLE_HOUSE = Path(__file__).resolve().parent.parent / "examples" / "custom_house_10x20" / "project.debim"


def test_list_builtin_templates():
    templates = list_rule_templates()
    ids = {t["id"] for t in templates}
    for expected in (
        "th_mr55_full",
        "bma_ordinance_2544",
        "bkk_zone_y3",
        "bkk_zone_y5",
        "bkk_zone_p3",
        "bkk_zone_k1",
    ):
        assert expected in ids


def test_extends_inheritance_and_disclaimer():
    th = load_rule_template("th_mr55_full")
    assert th.disclaimer != ""
    assert th.min_ceiling_height_m == 2.60
    assert th.min_stair_width_m == 0.80

    bma = load_rule_template("bma_ordinance_2544")
    assert bma.min_stair_width_m == 0.90
    assert bma.min_door_width_m == 0.80
    assert bma.min_ceiling_height_m == 2.60  # inherited
    assert bma.disclaimer != ""

    y3 = load_rule_template("bkk_zone_y3")
    assert y3.max_far == 2.50
    assert y3.max_bcr == 0.70
    assert y3.min_osr == 0.125
    assert y3.osr_mode == "to_gfa"
    assert y3.min_stair_width_m == 0.90  # inherited through bma -> th_mr55_full


def test_switch_templates_on_custom_house_10x20():
    assert EXAMPLE_HOUSE.exists()

    rep_th = evaluate_rule_template(EXAMPLE_HOUSE, "th_mr55_full")
    assert rep_th.metrics.site_area_sqm == pytest.approx(200.0, rel=1e-2)
    assert rep_th.metrics.far > 0.50
    assert rep_th.error_count == 0
    assert rep_th.disclaimer != ""

    rep_y3 = evaluate_rule_template(EXAMPLE_HOUSE, "bkk_zone_y3")
    assert rep_y3.error_count == 0
    assert rep_y3.passed_count >= 4

    rep_k1 = evaluate_rule_template(EXAMPLE_HOUSE, "bkk_zone_k1")
    err_ids = {i.rule_id for i in rep_k1.issues if i.severity == "Error"}
    assert "ZONING_MAX_FAR" in err_ids
    assert "ZONING_MAX_BCR" in err_ids
    assert "ZONING_MIN_OSR" in err_ids


def test_custom_yaml_override_file(tmp_path: Path):
    custom = tmp_path / "local_law.yaml"
    custom.write_text(
        """
extends: "th_mr55_full"
profile: "LOCAL_TEST"
max_far: 0.40
severity_overrides:
  ZONING_MAX_FAR: "Warning"
""",
        encoding="utf-8",
    )
    rep = evaluate_rule_template(EXAMPLE_HOUSE, custom)
    assert rep.profile == "LOCAL_TEST"
    far_issues = [i for i in rep.issues if i.rule_id == "ZONING_MAX_FAR"]
    assert len(far_issues) == 1
    assert far_issues[0].severity == "Warning"
