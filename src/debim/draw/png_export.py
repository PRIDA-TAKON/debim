"""Headless PNG preview exporter for 2D CAD plans (SVG -> PNG) and 3D HTML viewer screenshots."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Optional, Tuple, Union


def _launch_headless_chromium(p: Any, extra_args: Optional[list] = None) -> Any:
    """Launch headless Chromium, falling back to system Edge/Chrome channels if Playwright binaries are absent."""
    kwargs: dict = {"headless": True}
    if extra_args:
        kwargs["args"] = extra_args
    last_err: Optional[Exception] = None
    for channel in (None, "chrome", "msedge"):
        try:
            call_kwargs = dict(kwargs)
            if channel:
                call_kwargs["channel"] = channel
            return p.chromium.launch(**call_kwargs)
        except Exception as exc:
            last_err = exc
    assert last_err is not None
    raise last_err


def rasterize_svg_to_png(
    svg_path: Union[str, Path],
    png_path: Union[str, Path],
    width: int = 1600,
    height: int = 1200,
) -> Path:
    """Rasterize an SVG file to a headless PNG image using available backends."""
    src = Path(svg_path)
    dst = Path(png_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    svg_text = src.read_text(encoding="utf-8")

    # 1. Try cairosvg (fast, lightweight)
    try:
        import cairosvg  # type: ignore

        cairosvg.svg2png(
            bytestring=svg_text.encode("utf-8"),
            write_to=str(dst),
            output_width=width,
            output_height=height,
            background_color="white",
        )
        return dst
    except ImportError:
        pass

    # 2. Try Playwright Chromium (already in dev dependencies)
    try:
        from playwright.sync_api import sync_playwright  # type: ignore

        html = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<style>html,body{margin:0;padding:0;background:#ffffff;width:100%;height:100%;"
            "display:flex;align-items:center;justify-content:center;overflow:hidden;}"
            "svg{max-width:100%;max-height:100%;width:auto;height:auto;}</style>"
            f"</head><body>{svg_text}</body></html>"
        )
        with sync_playwright() as p:
            browser = _launch_headless_chromium(p)
            try:
                page = browser.new_page(viewport={"width": width, "height": height})
                page.set_content(html, wait_until="load")
                page.screenshot(path=str(dst), type="png")
            finally:
                browser.close()
        return dst
    except ImportError:
        pass

    # 3. Try PyMuPDF (fitz)
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(src))
        try:
            page = doc[0]
            scale_x = width / max(page.rect.width, 1.0)
            scale_y = height / max(page.rect.height, 1.0)
            scale = min(scale_x, scale_y)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            pix.save(str(dst))
        finally:
            doc.close()
        return dst
    except ImportError:
        pass

    raise RuntimeError(
        "No headless PNG rasterizer backend found. Install either "
        "`playwright` (`pip install playwright && playwright install chromium`), "
        "`cairosvg`, or `pymupdf`."
    )


def export_cad_png(
    manifest_or_resolved: Any,
    output_path: Union[str, Path],
    storey_id: Optional[str] = None,
    drawing_type: str = "all",
    width: int = 1600,
    height: int = 1200,
) -> Path:
    """Export 2D CAD floor plan / section / MEP view directly to a headless PNG."""
    from debim.cad2d import export_cad_svg

    dst = Path(output_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_svg = Path(tmpdir) / "plan.svg"
        export_cad_svg(
            manifest_or_resolved=manifest_or_resolved,
            output_path=tmp_svg,
            storey_id=storey_id,
            drawing_type=drawing_type,
        )
        return rasterize_svg_to_png(tmp_svg, dst, width=width, height=height)


def screenshot_viewer_html(
    html_content: str,
    png_path: Union[str, Path],
    width: int = 1600,
    height: int = 1000,
    wait_ms: int = 1000,
    camera_pos: Optional[Tuple[float, float, float]] = None,
    camera_target: Optional[Tuple[float, float, float]] = None,
    camera_view: Optional[str] = None,
) -> Path:
    """Render standalone 3D viewer HTML in headless Chromium and save a PNG screenshot."""
    from urllib.parse import urlencode

    dst = Path(png_path)
    dst.parent.mkdir(parents=True, exist_ok=True)

    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Headless 3D screenshot requires Playwright. "
            "Install with: pip install playwright && playwright install chromium"
        ) from exc

    query_params = {}
    if camera_pos is not None:
        query_params["cam"] = f"{camera_pos[0]},{camera_pos[1]},{camera_pos[2]}"
    if camera_target is not None:
        query_params["target"] = f"{camera_target[0]},{camera_target[1]},{camera_target[2]}"
    if camera_view:
        query_params["view"] = camera_view

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_html = Path(tmpdir) / "viewer.html"
        tmp_html.write_text(html_content, encoding="utf-8")
        target_url = tmp_html.as_uri()
        if query_params:
            target_url = f"{target_url}?{urlencode(query_params)}"
        with sync_playwright() as p:
            browser = _launch_headless_chromium(
                p, extra_args=["--use-gl=angle", "--use-angle=swiftshader"]
            )
            try:
                page = browser.new_page(viewport={"width": width, "height": height})
                page.goto(target_url, wait_until="domcontentloaded")
                page.wait_for_timeout(wait_ms)
                page.screenshot(path=str(dst), type="png")
            finally:
                browser.close()
    return dst
