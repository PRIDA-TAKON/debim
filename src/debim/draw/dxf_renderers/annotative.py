"""Annotative Text & Scale Engine for debim v2.3.0.

Standardizes physical print sizes across both Model Space and Paper Space using:
    model_size = paper_mm * scale_den * mm_to_model

Supports standard architectural/engineering scales (1:20, 1:25, 1:50, 1:100, 1:200, NTS),
TEXT/MTEXT heights, DIMENSION overrides (dimtxt/dimasz/dimexo/dimexe/dimgap),
grid bubble radii, and ISO lineweight plot preview reporting.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

ISO_LINEWEIGHTS: Tuple[int, ...] = (
    0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53,
    60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211,
)

STANDARD_SCALE_DENOMINATORS: Tuple[int, ...] = (20, 25, 50, 100, 200)

# Standard Thai architectural/engineering drafting text heights on printed paper (mm)
DEFAULT_PAPER_TEXT_MM: Dict[str, float] = {
    "title": 4.5,
    "subtitle": 3.2,
    "header": 2.8,
    "bubble": 2.5,
    "room": 2.2,
    "body": 2.0,
    "dim": 2.0,
    "small": 1.7,
    "note": 1.8,
}

# Standard dimension ratios relative to dim text height on paper
DIM_RATIOS: Dict[str, float] = {
    "dimasz": 0.72,   # arrow / tick size
    "dimexo": 0.35,   # extension line offset from origin
    "dimexe": 0.45,   # extension line overshoot past dim line
    "dimgap": 0.25,   # gap between dim line and text
}


def snap_iso_lineweight(lw: int) -> int:
    """Snap an arbitrary lineweight (hundredths of mm) to the nearest ISO standard value."""
    return min(ISO_LINEWEIGHTS, key=lambda std: abs(std - int(lw)))


def parse_scale_label(value: Any, default_den: float = 100.0) -> Tuple[str, float, bool]:
    """Parse a scale setting into `(label, denominator, is_nts)`.

    Examples:
        "1:25" -> ("1:25", 25.0, False)
        "1:100" -> ("1:100", 100.0, False)
        "NTS" -> ("NTS", 100.0, True)
        50 -> ("1:50", 50.0, False)
    """
    if value is None:
        den = float(default_den)
        return f"1:{int(round(den))}", den, False
    if isinstance(value, (int, float)) and value > 0:
        den = float(value)
        return f"1:{int(round(den))}", den, False
    s = str(value).strip().upper()
    if s in ("NTS", "NOT TO SCALE", "NONE", "N.T.S."):
        return "NTS", float(default_den), True
    if ":" in s:
        parts = s.split(":", 1)
        try:
            num, den = float(parts[0]), float(parts[1])
            if num > 0 and den > 0:
                eff = den / num
                return f"1:{int(round(eff))}", eff, False
        except ValueError:
            pass
    try:
        v = float(s)
        if v > 0:
            return f"1:{int(round(v))}", v, False
    except ValueError:
        pass
    den = float(default_den)
    return f"1:{int(round(den))}", den, False


@dataclass(frozen=True)
class AnnotativeScaleSpec:
    """Single source of truth converting printed paper mm to model/paper DXF units."""

    scale_label: str
    scale_den: float
    unit_scale: float
    is_nts: bool = False
    is_paper_space: bool = False

    @property
    def mm_to_model(self) -> float:
        """Factor converting 1 mm on paper (at 1:1) to DXF drawing units."""
        if self.is_paper_space:
            return 1.0
        return self.unit_scale / 1000.0

    @property
    def factor(self) -> float:
        """Total multiplier from desired paper mm to DXF coordinate units."""
        if self.is_paper_space:
            return 1.0
        return self.scale_den * self.mm_to_model

    def to_model(self, paper_mm: float) -> float:
        """Convert desired printed size (mm on paper) to DXF units."""
        return float(paper_mm) * self.factor

    def to_paper_mm(self, model_size: float) -> float:
        """Convert a DXF drawing size back to its actual printed size (mm on paper)."""
        f = self.factor
        if f <= 0:
            return 0.0
        return float(model_size) / f

    def text_height(self, role: str = "body", override_paper_mm: Optional[float] = None) -> float:
        """Return DXF TEXT/MTEXT height for a semantic role."""
        paper_mm = (
            float(override_paper_mm)
            if override_paper_mm is not None
            else DEFAULT_PAPER_TEXT_MM.get(role, DEFAULT_PAPER_TEXT_MM["body"])
        )
        return self.to_model(paper_mm)

    def dim_override(
        self,
        ts_name: str,
        dimdec: int = 2,
        paper_mm: float = 2.0,
        dimlfac: float = 1.0,
    ) -> Dict[str, Any]:
        """Build a standardized ezdxf DIMENSION override dictionary."""
        dimtxt = self.to_model(paper_mm)
        return {
            "dimlfac": float(dimlfac),
            "dimtxt": dimtxt,
            "dimasz": dimtxt * DIM_RATIOS["dimasz"],
            "dimexo": dimtxt * DIM_RATIOS["dimexo"],
            "dimexe": dimtxt * DIM_RATIOS["dimexe"],
            "dimgap": dimtxt * DIM_RATIOS["dimgap"],
            "dimtxsty": ts_name,
            "dimdec": int(dimdec),
            "dimzin": 0,
            "dimdsep": ord("."),
        }

    def bubble_radius(self, label_str: str, paper_mm: float = 2.5) -> float:
        """Return grid/callout bubble radius sized to printed paper mm and label length."""
        bh = self.to_model(paper_mm)
        return max(bh * 1.15, bh * (0.38 * len(str(label_str)) + 0.40))

    def symbol_size(self, paper_mm: float) -> float:
        """Convert a target printed symbol dimension (mm on paper) to DXF units."""
        return self.to_model(paper_mm)

    def triangle_tag_dims(self, code: str, text_paper_mm: float = 1.65, height_ratio: float = 2.35) -> Tuple[float, float, float]:
        """Return `(text_h, tri_height, half_base)` for annotative triangular finish tags."""
        th = self.to_model(text_paper_mm)
        tri_h = th * height_ratio
        half_b = max(tri_h * 0.72, th * (0.58 * len(str(code)) + 0.42))
        return th, tri_h, half_b

    def elevation_key_radius(self, paper_mm: float = 2.8) -> float:
        """Return annotative radius for interior elevation key markers (A/B/C/D)."""
        return self.to_model(paper_mm)

    def paper_space_spec(self) -> "AnnotativeScaleSpec":
        """Return the matching 1:1 Paper Space (mm) annotative spec."""
        return AnnotativeScaleSpec(
            scale_label="1:1",
            scale_den=1.0,
            unit_scale=1000.0,
            is_nts=False,
            is_paper_space=True,
        )

    @classmethod
    def from_scale(
        cls,
        scale: Any,
        unit_scale: float = 1.0,
        default_den: float = 100.0,
    ) -> "AnnotativeScaleSpec":
        label, den, is_nts = parse_scale_label(scale, default_den=default_den)
        return cls(
            scale_label=label,
            scale_den=den,
            unit_scale=float(unit_scale),
            is_nts=is_nts,
            is_paper_space=False,
        )


def lineweight_plot_preview(layer_weights: Dict[str, int]) -> List[Dict[str, Any]]:
    """Generate a deterministic plot preview table classifying layer ISO lineweights."""
    preview: List[Dict[str, Any]] = []
    for lname in sorted(layer_weights.keys()):
        raw_lw = int(layer_weights[lname])
        iso_lw = snap_iso_lineweight(raw_lw)
        mm = iso_lw / 100.0
        if mm >= 0.45:
            stroke = "heavy_cut"
        elif mm >= 0.30:
            stroke = "medium_cut"
        elif mm >= 0.20:
            stroke = "primary"
        else:
            stroke = "fine"
        preview.append({
            "layer": lname,
            "raw_lineweight": raw_lw,
            "iso_lineweight": iso_lw,
            "plot_mm": round(mm, 2),
            "is_iso_valid": raw_lw in ISO_LINEWEIGHTS,
            "stroke_class": stroke,
        })
    return preview


def audit_paper_text_sizes(
    doc: Any,
    spec: AnnotativeScaleSpec,
    min_paper_mm: float = 1.0,
    max_paper_mm: float = 8.0,
) -> Dict[str, Any]:
    """Audit Model Space TEXT/MTEXT heights in actual printed paper mm."""
    msp = doc.modelspace()
    samples: List[Dict[str, Any]] = []
    out_of_range: List[Dict[str, Any]] = []
    for ent in msp:
        et = ent.dxftype()
        if et == "TEXT":
            model_h = float(ent.dxf.height)
            text = str(ent.dxf.text)
        elif et == "MTEXT":
            model_h = float(ent.dxf.char_height)
            text = str(ent.text)
        else:
            continue
        paper_mm = spec.to_paper_mm(model_h)
        rec = {
            "type": et,
            "layer": ent.dxf.layer,
            "model_h": round(model_h, 5),
            "paper_mm": round(paper_mm, 3),
            "text": text[:32],
        }
        samples.append(rec)
        if paper_mm < min_paper_mm - 0.05 or paper_mm > max_paper_mm + 0.05:
            out_of_range.append(rec)
    return {
        "scale": spec.scale_label,
        "count": len(samples),
        "out_of_range": out_of_range,
        "min_found_mm": min((s["paper_mm"] for s in samples), default=0.0),
        "max_found_mm": max((s["paper_mm"] for s in samples), default=0.0),
    }
