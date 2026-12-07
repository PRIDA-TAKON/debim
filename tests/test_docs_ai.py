"""Tests for Issue #571: `debim docs --ai` and `debim schema --compact` AI cheat sheet."""

import re
from pathlib import Path
import yaml

from debim.cli import build_parser
from debim.docs.ai_cheatsheet import render_ai_cheatsheet
from debim.schema import ProjectManifest


def test_ai_cheatsheet_contains_key_classes_and_enums():
    md = render_ai_cheatsheet()
    for token in (
        "IfcColumn",
        "IfcBeam",
        "IfcWall",
        "IfcCurtainWall",
        "IfcSlab",
        "IfcRoof",
        "IfcStair",
        "IfcDoor",
        "IfcWindow",
        "IfcFooting",
        "IfcFurniture",
        "BOX",
        "STRAIGHT",
        "POST_AND_BEAM",
        "METERS",
    ):
        assert token in md, f"Missing expected token '{token}' in AI cheat sheet"


def test_ai_cheatsheet_yaml_snippets_validate_as_manifest():
    md = render_ai_cheatsheet()
    blocks = re.findall(r"```yaml\n(.*?)```", md, flags=re.DOTALL)
    assert len(blocks) >= 2
    skeleton = yaml.safe_load(blocks[0])
    elements_doc = yaml.safe_load(blocks[1])
    skeleton["elements"] = elements_doc["elements"]
    manifest = ProjectManifest.model_validate(skeleton)
    assert len(manifest.elements) >= 9


def test_cli_docs_ai_and_schema_compact(capsys, tmp_path: Path):
    parser = build_parser()

    args = parser.parse_args(["docs", "--ai"])
    args.func(args)
    out = capsys.readouterr().out
    assert "Compact AI Authoring Cheat Sheet" in out

    out_file = tmp_path / "ai_ref.md"
    args2 = parser.parse_args(["schema", "--compact", "-o", str(out_file)])
    args2.func(args2)
    assert out_file.exists()
    assert "IfcColumn" in out_file.read_text(encoding="utf-8")
