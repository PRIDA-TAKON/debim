"""
Lightweight IR-driven HTML/Three.js 3D Viewer for deBIM v2.0.0.

Consumes `debim ir` JSON directly (from the Rust micro-core) and generates a
standalone 1-click HTML 3D viewer using THREE.InstancedMesh for high-FPS
rendering of large buildings (columns, beams, walls in single draw calls).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Union

PathLike = Union[str, Path]

_TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "viewer_3d.html"


def render_ir_viewer_html(ir: Dict[str, Any]) -> str:
    """Render a standalone HTML/Three.js InstancedMesh 3D viewer from deBIM JSON IR."""
    project_name = str(ir.get("project_name") or ir.get("resolved", {}).get("project_name") or "deBIM Model")
    ir_json = json.dumps(ir, ensure_ascii=False)
    template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    return (
        template
        .replace("__PROJECT_NAME__", project_name)
        .replace("__IR_JSON__", ir_json)
    )


def export_ir_to_html(ir: Dict[str, Any], output_path: PathLike) -> Path:
    """Write standalone HTML/Three.js 3D viewer file from deBIM JSON IR."""
    html = render_ir_viewer_html(ir)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
