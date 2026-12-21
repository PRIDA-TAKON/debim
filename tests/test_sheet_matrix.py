"""Tests for debim v2.3.0 sheet_matrix.yaml and dxf_style_v2.yaml templates."""

from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = REPO_ROOT / "src" / "debim" / "templates"
SHEET_MATRIX_PATH = TEMPLATES_DIR / "sheet_matrix.yaml"
DXF_STYLE_V2_PATH = TEMPLATES_DIR / "dxf_style_v2.yaml"

EXPECTED_DISCIPLINES = {"S", "A", "E", "AC", "SN", "FP", "L", "ID"}
VALID_VIEW_TYPES = {
    "floor_plan",
    "roof_plan",
    "ceiling_plan",
    "elevation",
    "section",
    "enlarged_plan",
    "detail",
    "schedule",
    "diagram",
}
REQUIRED_SHEET_KEYS = {
    "title_th",
    "title_en",
    "discipline",
    "default_scale",
    "view_type",
    "include_classes",
    "exclude_classes",
    "layers",
}
VALID_OVERFLOW_MODES = {"warn_clip", "auto_fit", "error"}


def test_sheet_matrix_parses_and_covers_all_disciplines():
    assert SHEET_MATRIX_PATH.exists(), f"Missing {SHEET_MATRIX_PATH}"
    data = yaml.safe_load(SHEET_MATRIX_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert "sheets" in data and isinstance(data["sheets"], dict)

    sheets = data["sheets"]
    assert len(sheets) > 0

    found_disciplines = set()
    for sheet_id, entry in sheets.items():
        assert isinstance(entry, dict), f"{sheet_id} must be a mapping"
        missing = REQUIRED_SHEET_KEYS - entry.keys()
        assert not missing, f"{sheet_id} missing required keys: {sorted(missing)}"

        assert entry["discipline"] in EXPECTED_DISCIPLINES, (
            f"{sheet_id} has invalid discipline: {entry['discipline']}"
        )
        found_disciplines.add(entry["discipline"])

        assert entry["view_type"] in VALID_VIEW_TYPES, (
            f"{sheet_id} has invalid view_type: {entry['view_type']}"
        )
        assert isinstance(entry["include_classes"], list)
        assert isinstance(entry["exclude_classes"], list)
        assert isinstance(entry["layers"], list) and len(entry["layers"]) > 0

        for cls in entry["include_classes"] + entry["exclude_classes"]:
            assert cls.startswith("Ifc"), f"{sheet_id} has non-IFC class: {cls}"

        if "cut_plane_z" in entry:
            assert isinstance(entry["cut_plane_z"], (int, float)), (
                f"{sheet_id} cut_plane_z must be numeric"
            )

    assert found_disciplines == EXPECTED_DISCIPLINES, (
        f"Missing disciplines: {sorted(EXPECTED_DISCIPLINES - found_disciplines)}"
    )


def test_dxf_style_v2_parses_and_has_required_keys():
    assert DXF_STYLE_V2_PATH.exists(), f"Missing {DXF_STYLE_V2_PATH}"
    data = yaml.safe_load(DXF_STYLE_V2_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict)

    for key in ("paper", "scale", "plot_style", "title_block", "overflow", "viewport", "sheets"):
        assert key in data, f"dxf_style_v2.yaml missing top-level key: {key}"

    assert data["paper"]["size"] in {"A4", "A3", "A2", "A1", "A0"}
    assert data["paper"]["orientation"] in {"landscape", "portrait"}
    assert data["overflow"] in VALID_OVERFLOW_MODES
    assert "mode" in data["plot_style"] and data["plot_style"]["mode"] in {"CTB", "STB"}
    assert "layers" in data["plot_style"] and isinstance(data["plot_style"]["layers"], dict)
    assert isinstance(data["title_block"], dict)
    assert "center" in data["viewport"]

    assert isinstance(data["sheets"], dict)
    assert "A-101" in data["sheets"]
    assert "A-401" in data["sheets"]
    assert "S-101" in data["sheets"]
