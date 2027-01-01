"""
CLI interface for debim using standard library argparse and pure-Python formatting
"""

import argparse
import re
import sys
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
import yaml
from pydantic import ValidationError

if sys.platform == "win32":
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from debim.version import __version__, check_and_notify_updates
from debim.compiler import compile_to_ifc
from debim.ingest import ingest_dxf_file
from debim.bsdd import validate_manifest_psets, PropertyValidationStatus
from debim.scaffold import scaffold_element
from debim.cost import estimate_cost, generate_cost_template, load_price_catalog
from debim.qto import calculate_qto
from debim.resolver import resolve_manifest
from debim.schema import ProjectManifest, load_manifest, export_json_schema
from debim.loader import resolve_default_manifest_path
from debim.compliance import check_topological_continuity, detect_mep_structural_clashes
from debim.physics import check_physics
from debim.audit import run_5_layer_audit
from debim.flight_recorder import record_audit_telemetry
from debim.viewer import generate_viewer_html, serve_viewer
from debim.derive import derive_project_from_spaces
from debim.space_to_walls import generate_walls_from_spaces
from debim.function_diagram import analyze_function_diagram
from debim.mesh_parity import compare_3way_ifc_html, compare_html_ifc_parity
from debim.placement_sanity import run_placement_sanity
from debim.modular import bundle_manifest, split_manifest
from debim.spec.registry import SpecRegistryClient
from debim.docs.exemplar import (
    generate_exemplar_element,
    generate_exemplar_manifest,
    get_supported_exemplar_classes,
)
from debim.docs.thai_specs import get_thai_spec_clause, THAI_SPEC_LIBRARY
from debim.standards import sync_standards, list_standards
from debim.ci import compare_manifest_costs, run_pr_compliance_check, generate_pr_markdown_report
from debim.calc_cli import register_calc_parser
from debim.resolution.cli import register_resolution_parser

# --- Pure-Python Rich-like formatting helpers ---

_STYLE_MAP = {
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "blue": "\033[34m",
    "magenta": "\033[35m",
    "cyan": "\033[36m",
    "white": "\033[37m",
    "reset": "\033[0m",
}

def _color_tag_replacer(match: re.Match) -> str:
    tag = match.group(1).strip()
    if tag.startswith("/"):
        return _STYLE_MAP["reset"]

    parts = tag.split()
    codes = []
    for part in parts:
        if part in _STYLE_MAP:
            codes.append(_STYLE_MAP[part])
        elif part.startswith("#"):
            # Hex color or approximation, fallback to cyan/bold if hex
            codes.append("\033[36m")
    return "".join(codes) if codes else ""

def format_markup(text: str) -> str:
    """Convert Rich markup like [bold green]text[/bold green] to ANSI escape codes or clean text."""
    if not sys.stdout.isatty():
        # Strip markup if not tty
        return re.sub(r"\[/?[^\]]+\]", "", text)
    formatted = re.sub(r"\[([a-zA-Z0-9_#/ -]+)\]", _color_tag_replacer, text)
    return formatted

def strip_markup(text: str) -> str:
    """Remove markup tags and ANSI codes for calculating string lengths."""
    clean = re.sub(r"\[/?[^\]]+\]", "", text)
    clean = re.sub(r"\033\[[0-9;]*[a-zA-Z]", "", clean)
    return clean

class PureConsole:
    def print(self, *args, end: str = "\n", file=None):
        out_file = file or sys.stdout
        msg = " ".join(str(a) for a in args)
        out_file.write(format_markup(msg) + end)
        out_file.flush()

console = PureConsole()

class PurePanel:
    def __init__(self, renderable: str, title: Optional[str] = None, style: Optional[str] = None):
        self.renderable = renderable
        self.title = title
        self.style = style

    def __str__(self):
        lines = str(self.renderable).splitlines()
        max_len = max((len(strip_markup(l)) for l in lines), default=0)
        if self.title:
            max_len = max(max_len, len(strip_markup(self.title)))
        box_width = max_len + 4

        border_style = f"[{self.style}]" if self.style else ""
        border_end = f"[/{self.style}]" if self.style else ""

        top_title = f" {self.title} " if self.title else ""
        top_bar = "─" * (box_width - 2 - len(strip_markup(top_title)))
        res = [f"{border_style}┌{top_title}{top_bar}┐{border_end}"]

        for line in lines:
            padding = box_width - 4 - len(strip_markup(line))
            res.append(f"{border_style}│{border_end} {line}{' ' * padding} {border_style}│{border_end}")

        res.append(f"{border_style}└{'─' * (box_width - 2)}┘{border_end}")
        return "\n".join(res)

Panel = PurePanel

class PureTable:
    def __init__(
        self,
        title: Optional[str] = None,
        show_header: bool = True,
        header_style: Optional[str] = None,
        show_lines: bool = False,
    ):
        self.title = title
        self.show_header = show_header
        self.header_style = header_style or "bold cyan"
        self.columns: List[Dict[str, Any]] = []
        self.rows: List[List[str]] = []

    def add_column(self, name: str, style: Optional[str] = None, justify: str = "left", width: Optional[int] = None):
        self.columns.append({"name": name, "style": style or "", "justify": justify, "width": width})

    def add_row(self, *args):
        self.rows.append([str(a) for a in args])

    def __str__(self):
        col_widths = []
        for i, col in enumerate(self.columns):
            w = len(strip_markup(col["name"])) if self.show_header else 0
            for row in self.rows:
                if i < len(row):
                    w = max(w, len(strip_markup(row[i])))
            col_widths.append(w)

        lines = []
        if self.title:
            lines.append(f"[{self.header_style}]{self.title}[/{self.header_style}]")

        if self.show_header:
            header_cells = []
            for i, col in enumerate(self.columns):
                w = col_widths[i]
                c_text = col["name"]
                pad = w - len(strip_markup(c_text))
                if col["justify"] == "right":
                    cell = " " * pad + c_text
                elif col["justify"] == "center":
                    left = pad // 2
                    right = pad - left
                    cell = " " * left + c_text + " " * right
                else:
                    cell = c_text + " " * pad
                header_cells.append(cell)
            header_str = "  ".join(header_cells)
            lines.append(f"[{self.header_style}]{header_str}[/{self.header_style}]")
            lines.append("─" * len(strip_markup(header_str)))

        for row in self.rows:
            row_cells = []
            for i, col in enumerate(self.columns):
                w = col_widths[i]
                val = row[i] if i < len(row) else ""
                pad = w - len(strip_markup(val))
                if col["justify"] == "right":
                    cell = " " * pad + val
                elif col["justify"] == "center":
                    left = pad // 2
                    right = pad - left
                    cell = " " * left + val + " " * right
                else:
                    cell = val + " " * pad

                if col["style"] and not re.search(r"\[/?[a-zA-Z0-9_# -]+\]", cell):
                    cell = f"[{col['style']}]{cell}[/{col['style']}]"
                row_cells.append(cell)
            lines.append("  ".join(row_cells))

        return "\n".join(lines)

Table = PureTable


DEBIM_BANNER = (
    "\n"
    "[bold #00ffff]  ███╗   [/bold #00ffff]         [bold #00ffff]██████╗ [/bold #00ffff][bold #22d3ee]███████╗[/bold #22d3ee][bold #38bdf8]██████╗ [/bold #38bdf8][bold #60a5fa]██╗[/bold #60a5fa][bold #818cf8]███╗   ███╗[/bold #818cf8]\n"
    "[bold #00ffff]  ╚███╗  [/bold #00ffff]         [bold #00ffff]██╔══██╗[/bold #00ffff][bold #22d3ee]██╔════╝[/bold #22d3ee][bold #38bdf8]██╔══██╗[/bold #38bdf8][bold #60a5fa]██║[/bold #60a5fa][bold #818cf8]████╗ ████║[/bold #818cf8]\n"
    "[bold #00ffff]   ╚███╗ [/bold #00ffff]         [bold #00ffff]██║  ██║[/bold #00ffff][bold #22d3ee]█████╗  [/bold #22d3ee][bold #38bdf8]██████╔╝[/bold #38bdf8][bold #60a5fa]██║[/bold #60a5fa][bold #818cf8]██╔████╔██║[/bold #818cf8]\n"
    "[bold #00ffff]   ╔███╝ [/bold #00ffff]         [bold #00ffff]██║  ██║[/bold #00ffff][bold #22d3ee]██╔══╝  [/bold #22d3ee][bold #38bdf8]██╔══██╗[/bold #38bdf8][bold #60a5fa]██║[/bold #60a5fa][bold #818cf8]██║╚██╔╝██║[/bold #818cf8]\n"
    "[bold #00ffff]  ╔███╝  [/bold #00ffff] [bold #ffd700]██████╗[/bold #ffd700] [bold #00ffff]██████╔╝[/bold #00ffff][bold #22d3ee]███████╗[/bold #22d3ee][bold #38bdf8]██████╔╝[/bold #38bdf8][bold #60a5fa]██║[/bold #60a5fa][bold #818cf8]██║ ╚═╝ ██║[/bold #818cf8]\n"
    "[bold #00ffff]  ╚═══╝  [/bold #00ffff] [bold #ffd700]╚═════╝[/bold #ffd700] [bold #00ffff]╚═════╝ [/bold #00ffff][bold #22d3ee]╚══════╝[/bold #22d3ee][bold #38bdf8]╚═════╝ [/bold #38bdf8][bold #60a5fa]╚═╝[/bold #60a5fa][bold #818cf8]╚═╝     ╚═╝[/bold #818cf8]\n"
    "[dim #64748b]  -------------------------------------------------------------[/dim #64748b]\n"
    f"[bold #94a3b8]   Declarative BIM Compiler v{__version__}  |  Developer: Prida Takon[/bold #94a3b8]\n"
    "[bold #64748b]   Building-as-Code for AI Agents and Humans (@PRIDA-TAKON)[/bold #64748b]\n"
)


# --- Command Handlers ---

def _add_manifest_args(
    parser: argparse.ArgumentParser,
    help_text: str = "Path to project manifest",
    suppress_defaults: bool = False,
) -> None:
    """Register both positional manifest path and -m/--manifest consistently on a subcommand parser."""
    default_val = argparse.SUPPRESS if suppress_defaults else None
    parser.add_argument("positional_manifest", nargs="?", default=default_val, metavar="manifest", help=f"Positional {help_text.lower()}")
    parser.add_argument("-m", "--manifest", default=default_val, help=f"{help_text} (auto-detected if omitted)")


def _resolve_manifest(args) -> Path:
    """Resolve manifest path from either -m/--manifest or positional argument."""
    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    return resolve_default_manifest_path(manifest_target)


def cmd_init(args):
    project_dir = Path(args.name)
    if project_dir.exists():
        console.print(f"[bold red]Error:[/bold red] Directory '{args.name}' already exists.")
        sys.exit(1)

    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "assets").mkdir(exist_ok=True)
    (project_dir / "tests").mkdir(exist_ok=True)
    console.print(
        f"[bold green]Success:[/bold green] Initialized new debim project in [cyan]{args.name}[/cyan]"
    )


def cmd_validate(args):
    import json

    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    manifest = resolve_default_manifest_path(manifest_target)
    fmt = (getattr(args, "format", "text") or "text").lower()
    strict = bool(getattr(args, "strict", False))

    if not manifest.exists():
        if fmt == "json":
            payload = {
                "status": "error",
                "manifest": str(manifest),
                "valid": False,
                "error_count": 1,
                "warning_count": 0,
                "errors": [{"type": "FILE_NOT_FOUND", "message": f"Manifest '{manifest}' not found."}],
                "warnings": [],
            }
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    if fmt != "json":
        console.print(f"[bold green]Validating:[/bold green] {manifest}")

    warnings_list = []
    errors_list = []
    has_diagnostic_warnings = False
    try:
        manifest_obj = load_manifest(manifest)
        if fmt != "json":
            console.print("[bold green]Pydantic Schema Validation passed.[/bold green]")

        # 1. Topological continuity check
        resolved_manifest = resolve_manifest(manifest_obj)
        topo_warnings = check_topological_continuity(resolved_manifest)
        if topo_warnings:
            has_diagnostic_warnings = True
            for tw in topo_warnings:
                warnings_list.append({
                    "type": tw["type"],
                    "tag": tw["tag"],
                    "class": tw["class"],
                    "position": list(tw["position"]),
                    "message": tw["message"],
                })
            if fmt != "json":
                topo_table = Table(
                    title="Topological Continuity Diagnostic Warnings",
                    show_header=True,
                    header_style="bold yellow",
                )
                topo_table.add_column("Type", style="bold red")
                topo_table.add_column("Tag", style="bold yellow")
                topo_table.add_column("Class", style="white")
                topo_table.add_column("Position", style="cyan")
                topo_table.add_column("Message", style="dim")

                for tw in topo_warnings:
                    pos_str = f"({tw['position'][0]:.2f}, {tw['position'][1]:.2f}, {tw['position'][2]:.2f})"
                    topo_table.add_row(
                        tw["type"],
                        tw["tag"],
                        tw["class"],
                        pos_str,
                        tw["message"],
                    )
                console.print(topo_table)
        elif fmt != "json":
            console.print("[bold green]Topological Continuity Validation passed (no floating columns or unsupported beams).[/bold green]")

        # 2. MEP vs Structural AABB Clash Detection
        mep_clashes = detect_mep_structural_clashes(resolved_manifest)
        if mep_clashes:
            has_diagnostic_warnings = True
            for c in mep_clashes:
                warnings_list.append({
                    "type": "AABB_CLASH",
                    "mep_tag": c["mep_tag"],
                    "mep_class": c["mep_class"],
                    "struct_tag": c["struct_tag"],
                    "struct_class": c["struct_class"],
                    "message": c["message"],
                })
            if fmt != "json":
                clash_table = Table(
                    title="MEP vs Structural AABB Clash Detection Summary",
                    show_header=True,
                    header_style="bold yellow",
                )
                clash_table.add_column("MEP Tag", style="bold yellow")
                clash_table.add_column("MEP Class", style="cyan")
                clash_table.add_column("Structural Tag", style="bold magenta")
                clash_table.add_column("Structural Class", style="white")
                clash_table.add_column("Diagnostic Message", style="dim")

                for c in mep_clashes:
                    clash_table.add_row(
                        c["mep_tag"],
                        c["mep_class"],
                        c["struct_tag"],
                        c["struct_class"],
                        c["message"],
                    )
                console.print(clash_table)
        elif fmt != "json":
            console.print("[bold green]AABB Clash Detection passed (no MEP-structure intersections).[/bold green]")

        # 3. bSDD Property Sets validation
        pset_failed = False
        if getattr(args, "bsdd", True):
            pset_results = validate_manifest_psets(manifest_obj)
            if pset_results:
                has_pset_errors = False
                for r in pset_results:
                    if r.status in (PropertyValidationStatus.TYPE_MISMATCH, PropertyValidationStatus.VALUE_CONSTRAINT_VIOLATION):
                        has_pset_errors = True
                        errors_list.append({
                            "type": r.status.value,
                            "tag": r.element_tag,
                            "pset": r.pset_name,
                            "property": r.property_name,
                            "message": r.message,
                        })
                    elif r.status in (PropertyValidationStatus.NON_STANDARD_PROPERTY, PropertyValidationStatus.NON_STANDARD_PSET):
                        has_diagnostic_warnings = True
                        warnings_list.append({
                            "type": r.status.value,
                            "tag": r.element_tag,
                            "pset": r.pset_name,
                            "property": r.property_name,
                            "message": r.message,
                        })

                if fmt != "json":
                    table = Table(
                        title="buildingSMART bSDD Pset Validation Summary",
                        show_header=True,
                        header_style="bold cyan",
                    )
                    table.add_column("Tag", style="bold yellow")
                    table.add_column("Property Set", style="magenta")
                    table.add_column("Property", style="white")
                    table.add_column("Expected Type", style="cyan")
                    table.add_column("Status", justify="center")
                    table.add_column("Details", style="dim")

                    for r in pset_results:
                        if r.status in (PropertyValidationStatus.TYPE_MISMATCH, PropertyValidationStatus.VALUE_CONSTRAINT_VIOLATION):
                            status_str = f"[bold red]{r.status.value}[/bold red]"
                        elif r.status in (PropertyValidationStatus.NON_STANDARD_PROPERTY, PropertyValidationStatus.NON_STANDARD_PSET):
                            status_str = f"[yellow]{r.status.value}[/yellow]"
                        else:
                            status_str = f"[green]{r.status.value}[/green]"

                        table.add_row(
                            r.element_tag,
                            r.pset_name,
                            r.property_name,
                            r.expected_type or "-",
                            status_str,
                            r.message,
                        )

                    console.print(table)

                if getattr(args, "strict_psets", False) and (has_pset_errors or any(r.status != PropertyValidationStatus.VALID for r in pset_results)):
                    pset_failed = True

        has_errors = len(errors_list) > 0 or pset_failed
        exit_code = 1 if (has_errors or (strict and has_diagnostic_warnings)) else 0

        if fmt == "json":
            status_val = "error" if has_errors else ("warning" if has_diagnostic_warnings else "ok")
            payload = {
                "status": status_val,
                "manifest": str(manifest),
                "valid": exit_code == 0,
                "strict": strict,
                "error_count": len(errors_list),
                "warning_count": len(warnings_list),
                "counts": {
                    "elements": len(manifest_obj.elements),
                    "storeys": len(manifest_obj.spatial_structure.storeys),
                },
                "errors": errors_list,
                "warnings": warnings_list,
            }
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
            if exit_code != 0:
                sys.exit(exit_code)
            return

        if pset_failed:
            console.print("[bold red]Strict Pset Validation Failed! Non-compliant Property Sets detected.[/bold red]")
            sys.exit(1)

        if has_diagnostic_warnings:
            if strict:
                console.print("[bold red]Validation failed under --strict due to diagnostic warnings.[/bold red]")
                sys.exit(1)
            console.print("[bold yellow]Validation completed with diagnostic warnings (exit code 0; pass --strict to fail on warnings).[/bold yellow]")
        else:
            console.print("[bold green]Validation completed successfully with 0 warnings or errors.[/bold green]")

    except (ValidationError, ValueError) as e:
        if fmt == "json":
            payload = {
                "status": "error",
                "manifest": str(manifest),
                "valid": False,
                "error_count": 1,
                "warning_count": len(warnings_list),
                "errors": [{"type": type(e).__name__, "message": str(e)}],
                "warnings": warnings_list,
            }
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Validation Error:[/bold red]\n{e}")
        sys.exit(1)
    except SystemExit:
        raise
    except Exception as e:
        if fmt == "json":
            payload = {
                "status": "error",
                "manifest": str(manifest),
                "valid": False,
                "error_count": 1,
                "warning_count": len(warnings_list),
                "errors": [{"type": type(e).__name__, "message": str(e)}],
                "warnings": warnings_list,
            }
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Validation Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_derive(args):
    manifest_target = args.manifest or getattr(args, "positional_manifest", None)
    manifest_path = resolve_default_manifest_path(manifest_target)
    if not manifest_path.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest_path}' not found.")
        sys.exit(1)

    out_path = Path(args.output) if args.output else manifest_path.parent / "derived_project.debim"

    console.print(
        f"[bold green]Deriving structural & architectural BIM elements from:[/bold green] {manifest_path}"
    )

    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            raw_data = yaml.safe_load(f)

        derived_manifest = derive_project_from_spaces(raw_data)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        dump_data = derived_manifest.model_dump(by_alias=True, exclude_none=True)
        with open(out_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(dump_data, f, allow_unicode=True, sort_keys=False)

        elem_count = len(derived_manifest.elements)
        console.print(
            Panel(
                f"[bold green]debim Derive Auto-Framing Complete![/bold green]\n"
                f"[bold cyan]Input Floorplan:[/bold cyan] {manifest_path}\n"
                f"[bold cyan]Emitted Project Manifest:[/bold cyan] {out_path}\n"
                f"[bold cyan]Elements Derived:[/bold cyan] {elem_count} BIM elements\n"
                f"[dim]Run 'debim validate {out_path}' or 'debim compile -m {out_path}' to inspect.[/dim]",
                title="[bold green]debim Auto-Derivation Engine[/bold green]",
                style="green",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Derivation Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_space_to_walls(args):
    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    manifest_path = resolve_default_manifest_path(manifest_target)
    if not manifest_path.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest_path}' not found.")
        sys.exit(1)

    out_path = Path(args.output) if args.output else manifest_path.with_name(f"{manifest_path.stem}_walled{manifest_path.suffix}")

    try:
        updated_dict, report = generate_walls_from_spaces(
            manifest_path,
            ext_thickness=args.ext_thickness,
            int_thickness=args.int_thickness,
            ext_material=args.ext_material,
            int_material=args.int_material,
            door_width=args.door_width,
            door_height=args.door_height,
            auto_doors=args.auto_doors,
            with_stairs=args.with_stairs,
        )

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(updated_dict, f, allow_unicode=True, sort_keys=False)

        console.print(
            Panel(
                f"[bold green]Space-to-Walls Generation Complete![/bold green]\n"
                f"[bold cyan]Input Spaces:[/bold cyan] {manifest_path} ({report.spaces_processed} spaces across {', '.join(report.storeys_processed)})\n"
                f"[bold cyan]Output Manifest:[/bold cyan] {out_path}\n"
                f"[bold cyan]Walls Created:[/bold cyan] {report.walls_created} ({report.exterior_walls} exterior, {report.interior_walls} interior; skipped {report.walls_skipped_existing} existing)\n"
                f"[bold cyan]Doors Created:[/bold cyan] {report.doors_created} | [bold cyan]Stairs Created:[/bold cyan] {report.stairs_created}\n"
                f"[dim]Run 'debim validate -m {out_path}' or 'debim view -m {out_path} --no-browser' to inspect.[/dim]",
                title="[bold green]debim Space-Box-First Builder[/bold green]",
                style="green",
            )
        )
        for warn in report.warnings:
            console.print(f"[bold yellow]Warning:[/bold yellow] {warn}")
    except Exception as e:
        console.print(f"[bold red]Space-to-Walls Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_function_diagram(args):
    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    manifest_path = resolve_default_manifest_path(manifest_target)
    if not manifest_path.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest_path}' not found.")
        sys.exit(1)

    try:
        report = analyze_function_diagram(manifest_path, min_opening=args.min_opening)
    except Exception as e:
        console.print(f"[bold red]Function Diagram Error:[/bold red]\n{e}")
        sys.exit(1)

    fmt = args.format
    if fmt == "json":
        import json as _json
        print(_json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    elif fmt == "mermaid":
        print(report.to_mermaid())
    else:
        lines = [
            f"[bold cyan]Spaces ({len(report.spaces)}):[/bold cyan] {', '.join(report.spaces)}",
            f"[bold cyan]Passable Connections ({len(report.edges)}):[/bold cyan]",
        ]
        for e in report.edges:
            lines.append(f"  • [{e.storey}] {e.space_a} <--> {e.space_b} via {e.kind} ({e.via}, {e.width:.2f}m)")
        if not report.edges:
            lines.append("  (none)")

        lines.append(f"\n[bold cyan]Audit Issues (Errors: {report.error_count}, Warnings: {report.warning_count}):[/bold cyan]")
        if not report.issues:
            lines.append("  [bold green]✓ Function Diagram matches design with no anomalies![/bold green]")
        else:
            for iss in report.issues:
                color = "red" if iss.severity == "ERROR" else ("yellow" if iss.severity == "WARNING" else "dim")
                lines.append(f"  [{color}][{iss.severity}] {iss.code}:[/{color}] {iss.message}")

        lines.append("\n[bold cyan]Mermaid Graph:[/bold cyan]\n" + report.to_mermaid())
        console.print(
            Panel(
                "\n".join(lines),
                title="[bold green]debim Reverse Function Diagram Audit[/bold green]",
                style="cyan" if report.error_count == 0 else "red",
            )
        )

    if args.strict and report.error_count > 0:
        sys.exit(1)


def cmd_parity(args):
    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    manifest_path = resolve_default_manifest_path(manifest_target)
    if not manifest_path.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest_path}' not found.")
        sys.exit(1)

    ifc_path = Path(args.ifc) if args.ifc else None
    if ifc_path is not None and not ifc_path.exists():
        console.print(f"[bold red]Error:[/bold red] IFC file '{ifc_path}' not found.")
        sys.exit(1)

    orig_ifc_path = Path(args.orig_ifc) if getattr(args, "orig_ifc", None) else None
    if orig_ifc_path is not None and not orig_ifc_path.exists():
        console.print(f"[bold red]Error:[/bold red] Original IFC file '{orig_ifc_path}' not found.")
        sys.exit(1)

    if orig_ifc_path is not None:
        try:
            rep3 = compare_3way_ifc_html(orig_ifc_path, manifest_path, new_ifc_path=ifc_path)
        except Exception as e:
            console.print(f"[bold red]3-Way Parity Error:[/bold red]\n{e}")
            sys.exit(1)
        if args.format == "json":
            import json as _json
            print(_json.dumps(rep3.to_dict(), indent=2, ensure_ascii=False))
            return
        c3 = rep3.counts_by_status
        console.print(
            Panel(
                f"[bold cyan]Elements Compared:[/bold cyan] {len(rep3.entries)} tags\n"
                f"[bold green]MATCH_3WAY:[/bold green] {c3['MATCH_3WAY']} | "
                f"[bold yellow]DETAIL_GAP:[/bold yellow] {c3['DETAIL_GAP']} | "
                f"[bold red]LOST_IN_IMPORT:[/bold red] {c3['LOST_IN_IMPORT']} | "
                f"[bold red]LOST_IN_EXPORT:[/bold red] {c3['LOST_IN_EXPORT']} | "
                f"[bold magenta]EXTRA_IN_DERIVED:[/bold magenta] {c3['EXTRA_IN_DERIVED']}\n"
                f"[bold cyan]Total Triangles:[/bold cyan] Orig IFC = {rep3.total_orig_ifc_triangles} | "
                f"New IFC = {rep3.total_new_ifc_triangles} | HTML = {rep3.total_html_triangles}",
                title="[bold green]debim 3-Way Parity (Orig IFC vs New IFC vs HTML)[/bold green]",
                style="cyan",
            )
        )
        return

    try:
        report = compare_html_ifc_parity(
            manifest_path,
            ifc_path=ifc_path,
            use_rust_ir=not getattr(args, "python_viewer", False),
        )
    except Exception as e:
        console.print(f"[bold red]Parity Error:[/bold red]\n{e}")
        sys.exit(1)

    if args.format == "json":
        import json as _json
        print(_json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        return

    counts = report.counts_by_status
    console.print(
        Panel(
            f"[bold cyan]Elements Compared:[/bold cyan] {len(report.entries)} tags\n"
            f"[bold green]MATCH:[/bold green] {counts['MATCH']} | "
            f"[bold yellow]DETAIL_GAP:[/bold yellow] {counts['DETAIL_GAP']} | "
            f"[bold red]HTML_ONLY:[/bold red] {counts['HTML_ONLY']} | "
            f"[bold magenta]IFC_ONLY:[/bold magenta] {counts['IFC_ONLY']}\n"
            f"[bold cyan]Total Polygons:[/bold cyan] HTML = {report.total_html_faces} faces ({report.total_html_triangles} tris) "
            f"vs IFC = {report.total_ifc_faces} faces ({report.total_ifc_triangles} tris)",
            title="[bold green]debim HTML vs IFC Element-by-Element Parity[/bold green]",
            style="cyan",
        )
    )

    rows = [e for e in report.entries if not args.only_diffs or e.status != "MATCH"]
    if rows:
        tbl = Table(title="Per-Element Polygon Parity" + (" (Diffs Only)" if args.only_diffs else ""))
        tbl.add_column("Tag")
        tbl.add_column("Class")
        tbl.add_column("HTML (F/T/Parts)", justify="right")
        tbl.add_column("IFC (F/T/Parts)", justify="right")
        tbl.add_column("Status")
        limit = args.limit or len(rows)
        for e in rows[:limit]:
            tbl.add_row(
                e.tag,
                e.ifc_class,
                f"{e.html_faces}/{e.html_triangles}/{e.html_parts}",
                f"{e.ifc_faces}/{e.ifc_triangles}/{e.ifc_parts}",
                e.status,
            )
        console.print(tbl)
        if len(rows) > limit:
            console.print(f"[dim]... and {len(rows) - limit} more rows (use --limit 0 to show all).[/dim]")


def cmd_sanity(args):
    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    manifest_path = resolve_default_manifest_path(manifest_target)
    if not manifest_path.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest_path}' not found.")
        sys.exit(1)

    try:
        report = run_placement_sanity(manifest_path, check_viewer_sleeves=not args.no_viewer_sleeves)
    except Exception as e:
        console.print(f"[bold red]Sanity Check Error:[/bold red]\n{e}")
        sys.exit(1)

    if args.format == "json":
        import json as _json
        print(_json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        lines = [
            f"[bold cyan]Checked:[/bold cyan] {report.checked_devices} wall devices, "
            f"{report.checked_openings} openings, {report.checked_ac_outdoor} AC outdoor units, "
            f"{report.checked_sleeves} penetration sleeves",
            f"[bold cyan]Findings:[/bold cyan] Errors={report.error_count}, Warnings={report.warning_count}",
        ]
        if not report.issues:
            lines.append("[bold green]✓ All placement & orientation sanity checks passed![/bold green]")
        else:
            for iss in report.issues:
                color = "red" if iss.severity == "ERROR" else "yellow"
                lines.append(f"  [{color}][{iss.severity}] {iss.code} ({iss.tag}):[/{color}] {iss.message}")
                if iss.hint:
                    lines.append(f"      [dim]↳ Hint: {iss.hint}[/dim]")
        console.print(
            Panel(
                "\n".join(lines),
                title="[bold green]debim Placement & Orientation Sanity Audit[/bold green]",
                style="cyan" if report.error_count == 0 else "red",
            )
        )

    if args.strict and report.error_count > 0:
        sys.exit(1)


def cmd_fit(args):
    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    manifest_path = resolve_default_manifest_path(manifest_target)
    if not manifest_path.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest_path}' not found.")
        sys.exit(1)

    console.print(f"[bold green]Running 2D Furniture Fit Solver on:[/bold green] {manifest_path}")

    try:
        manifest_obj = load_manifest(manifest_path)
        space_filter = getattr(args, "space", None)

        from debim.solver import solve_manifest_furniture_fit
        fit_result = solve_manifest_furniture_fit(manifest_obj, space_tag_filter=space_filter)

        fit_table = Table(
            title=f"2D Furniture Fit Solver Report ({fit_result.total_solve_time_sec:.4f}s)",
            show_header=True,
            header_style="bold cyan",
        )
        fit_table.add_column("Space Tag", style="bold yellow")
        fit_table.add_column("Name", style="white")
        fit_table.add_column("Net Area (m²)", style="cyan", justify="right")
        fit_table.add_column("Req Area (m²)", style="magenta", justify="right")
        fit_table.add_column("Items", style="white", justify="right")
        fit_table.add_column("Walkway", style="green")
        fit_table.add_column("Status", style="bold")

        for s_res in fit_result.spaces:
            status_str = "[bold green]PASS[/bold green]" if s_res.passed else "[bold red]FAIL[/bold red]"
            walkway_str = "[green]Clear (≥0.60m)[/green]" if s_res.walkway_connected else "[red]Blocked[/red]"
            fit_table.add_row(
                s_res.space_tag,
                s_res.space_name or "-",
                f"{s_res.net_floor_area:.2f}",
                f"{s_res.total_required_area:.2f}",
                str(len(s_res.placements)),
                walkway_str,
                status_str,
            )

        console.print(fit_table)

        for s_res in fit_result.spaces:
            if s_res.placements:
                pos_str_list = []
                for p in s_res.placements:
                    pos_str_list.append(f"  • {p.ref} ({p.tag or '-'}): x={p.x:.2f}m, y={p.y:.2f}m, rot={p.rotation_deg:.0f}°")
                console.print(f"[bold cyan]Placed Coordinates for {s_res.space_tag}:[/bold cyan]\n" + "\n".join(pos_str_list))

            if s_res.errors:
                console.print(f"[bold red]Diagnostics for {s_res.space_tag}:[/bold red]")
                for err in s_res.errors:
                    console.print(f"  [red]• {err}[/red]")

        if not fit_result.passed:
            console.print("\n[bold red]Furniture Fit Check Failed: Undersized spaces, clearance clashes, or blocked walkways detected.[/bold red]")
            sys.exit(1)
        else:
            console.print("\n[bold green]Furniture Fit Check Passed: All furniture envelopes fit without overlaps and walkways clear.[/bold green]")

    except SystemExit:
        raise
    except Exception as e:
        console.print(f"[bold red]Error running fit solver:[/bold red] {e}")
        sys.exit(1)


def cmd_schema(args):
    import json

    if getattr(args, "compact", False):
        from debim.docs.ai_cheatsheet import render_ai_cheatsheet
        domain = getattr(args, "domain", "all") or "all"
        text = render_ai_cheatsheet(domain=domain)
        if args.output:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(text, encoding="utf-8")
            console.print(f"[bold green]Success:[/bold green] Wrote compact AI cheat sheet to [cyan]{out_path}[/cyan]")
        else:
            sys.stdout.write(text)
        return

    output_path = Path(args.output) if args.output else None
    schema_file = output_path or (Path("debim.schema.json") if args.vscode else None)
    schema = export_json_schema(output_path=schema_file, indent=args.indent)

    if schema_file:
        defs_count = len(schema.get("$defs", {}))
        console.print(
            f"[bold green]Success:[/bold green] Exported debim JSON Schema ({defs_count} definitions) to [cyan]{schema_file}[/cyan]"
        )
    else:
        sys.stdout.write(json.dumps(schema, indent=args.indent, ensure_ascii=False) + "\n")

    if args.vscode:
        vscode_dir = Path(".vscode")
        vscode_dir.mkdir(parents=True, exist_ok=True)
        settings_file = vscode_dir / "settings.json"
        settings_data = {}
        if settings_file.exists():
            try:
                with open(settings_file, "r", encoding="utf-8") as f:
                    settings_data = json.load(f)
            except Exception:
                settings_data = {}

        associations = settings_data.setdefault("files.associations", {})
        associations["*.debim"] = "yaml"
        yaml_schemas = settings_data.setdefault("yaml.schemas", {})
        schema_rel_path = f"./{schema_file.name if schema_file else 'debim.schema.json'}"
        patterns = ["project.yaml", "**/project.yaml", "*.debim.yaml", "**/*.debim.yaml", "*.debim", "**/*.debim"]
        yaml_schemas[schema_rel_path] = patterns

        with open(settings_file, "w", encoding="utf-8") as f:
            json.dump(settings_data, f, indent=2, ensure_ascii=False)
            f.write("\n")

        console.print(
            f"[bold green]Success:[/bold green] Configured [cyan]{settings_file}[/cyan] with schema mapping {patterns}."
        )


def cmd_split(args):
    manifest = _resolve_manifest(args)
    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    output_dir = Path(args.output_dir) if args.output_dir else None
    try:
        summary_info = split_manifest(
            manifest_path=manifest,
            output_dir=output_dir,
            by=args.by,
            backup=args.backup,
            dry_run=args.dry_run,
        )
    except Exception as e:
        console.print(f"[bold red]Error during split:[/bold red] {e}")
        sys.exit(1)

    title = "[bold cyan]debim Split (Preview / Dry Run)[/bold cyan]" if args.dry_run else "[bold green]debim Split Complete[/bold green]"
    table = Table(title=title, show_header=True, header_style="bold cyan")
    table.add_column("Module File", style="yellow")
    table.add_column("Elements", justify="right", style="green")

    for rel_path, count in summary_info["modules"].items():
        table.add_row(rel_path, str(count))

    console.print(table)
    total_elements = summary_info["total_elements"]
    num_modules = len(summary_info["modules"])

    if args.dry_run:
        console.print(
            Panel(
                f"[bold yellow]Dry-run preview:[/bold yellow] {total_elements} elements across {num_modules} modules.\n"
                f"Strategy: [cyan]{args.by}[/cyan]\n"
                "Run without [cyan]--dry-run[/cyan] to write modular manifest files to disk.",
                style="yellow",
            )
        )
    else:
        console.print(
            Panel(
                f"[bold green]Successfully decomposed[/bold green] [cyan]{manifest}[/cyan] into [yellow]{num_modules}[/yellow] modular files!\n"
                f"Total Elements: [green]{total_elements}[/green] | Strategy: [cyan]{args.by}[/cyan]\n"
                f"Root Manifest Updated: [cyan]{summary_info['root_file']}[/cyan] (with includes: [\"models/**/*.yaml\"])",
                style="green",
            )
        )


def cmd_bundle(args):
    manifest = _resolve_manifest(args)
    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    output = Path(args.output) if args.output else None
    try:
        bundled = bundle_manifest(manifest_path=manifest, output_path=output)
    except Exception as e:
        console.print(f"[bold red]Error during bundle:[/bold red] {e}")
        sys.exit(1)

    elem_count = len(bundled.get("elements", []))
    storey_count = len(bundled.get("spatial_structure", {}).get("storeys", []))
    mat_count = len(bundled.get("materials", []))

    if output is not None:
        console.print(
            Panel(
                f"[bold green]Successfully bundled modular manifest into:[/bold green] [cyan]{output}[/cyan]\n"
                f"Aggregated: [green]{elem_count}[/green] elements, [green]{storey_count}[/green] storeys, [green]{mat_count}[/green] materials.",
                title="[bold green]debim Bundle Complete[/bold green]",
                style="green",
            )
        )
    else:
        yaml_str = yaml.safe_dump(bundled, sort_keys=False, allow_unicode=True)
        print(yaml_str, end="")


def cmd_audit(args):
    from debim.rules_engine import evaluate_rule_template, list_rule_templates

    if getattr(args, "list_rules", False):
        templates = list_rule_templates()
        table = Table(title="Built-in Building Code & Zoning Rule Templates", show_header=True, header_style="bold cyan")
        table.add_column("ID (use with -r)", style="bold green")
        table.add_column("Jurisdiction", style="yellow")
        table.add_column("Name", style="white")
        for t in templates:
            table.add_row(t["id"], t["jurisdiction"], t["name"])
        console.print(table)
        return

    manifest_target = args.manifest or getattr(args, "positional_manifest", None)
    manifest_path = resolve_default_manifest_path(manifest_target)
    if not manifest_path.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest_path}' not found.")
        sys.exit(1)

    rules_arg = getattr(args, "rules", None)
    fmt = (getattr(args, "format", "text") or "text").lower()
    if rules_arg:
        import json as _json

        try:
            report = evaluate_rule_template(manifest_path, rules=rules_arg)
        except Exception as e:
            console.print(f"[bold red]Rule Template Error:[/bold red] {e}")
            sys.exit(1)

        if fmt == "json":
            print(_json.dumps(report.model_dump(), indent=2, ensure_ascii=False))
            if report.error_count > 0:
                sys.exit(1)
            return

        console.print(
            Panel(
                f"[bold cyan]{report.name}[/bold cyan]\n"
                f"[dim]Profile:[/dim] [green]{report.profile}[/green] | [dim]Jurisdiction:[/dim] [yellow]{report.jurisdiction}[/yellow]\n"
                f"[dim]Site:[/dim] {report.metrics.site_area_sqm:.1f} m² | "
                f"[dim]Footprint:[/dim] {report.metrics.footprint_area_sqm:.1f} m² | "
                f"[dim]GFA:[/dim] {report.metrics.gross_floor_area_sqm:.1f} m² | "
                f"[dim]Height:[/dim] {report.metrics.building_height_m:.2f} m ({report.metrics.num_storeys}F)\n"
                f"[dim]FAR:[/dim] [cyan]{report.metrics.far:.2f}[/cyan] | "
                f"[dim]BCR:[/dim] [cyan]{report.metrics.bcr*100:.1f}%[/cyan] | "
                f"[dim]OSR (site):[/dim] [cyan]{report.metrics.osr_to_site*100:.1f}%[/cyan] | "
                f"[dim]OSR (GFA):[/dim] [cyan]{report.metrics.osr_to_gfa*100:.1f}%[/cyan]\n"
                + (f"[yellow]{report.disclaimer}[/yellow]" if report.disclaimer else ""),
                title="[bold green]debim Rule Template Compliance Audit[/bold green]",
            )
        )
        for issue in report.issues:
            tag_str = f" ({issue.element_tag})" if issue.element_tag else ""
            if issue.severity == "Error":
                console.print(f"  [bold red]✖ ERROR  [/bold red] [{issue.rule_id}]{tag_str} {issue.message}")
            elif issue.severity == "Warning":
                console.print(f"  [bold yellow]▲ WARNING[/bold yellow] [{issue.rule_id}]{tag_str} {issue.message}")
            elif issue.severity == "Pass":
                console.print(f"  [bold green]✓ PASS   [/bold green] [{issue.rule_id}]{tag_str} {issue.message}")
            else:
                console.print(f"  [cyan]ℹ INFO   [/cyan] [{issue.rule_id}]{tag_str} {issue.message}")
        console.print(
            f"\n[bold]Summary:[/bold] [green]{report.passed_count} passed[/green] | "
            f"[yellow]{report.warning_count} warnings[/yellow] | "
            f"[red]{report.error_count} errors[/red]"
        )
        if report.error_count > 0:
            sys.exit(1)
        return

    apply_fixes = getattr(args, "fix", False)
    jurisdiction = getattr(args, "jurisdiction", "th") or "th"
    log_dir = Path(args.log_dir) if getattr(args, "log_dir", None) else Path("dist/audit")

    console.print(
        Panel(
            f"[bold cyan]debim 5-Layer Architectural & Engineering Audit Matrix[/bold cyan]\n"
            f"[dim]Manifest:[/dim] [yellow]{manifest_path}[/yellow] | [dim]Jurisdiction:[/dim] [green]{jurisdiction.upper()}[/green] | [dim]Auto-Fix Mode:[/dim] [cyan]{apply_fixes}[/cyan] | [dim]Log Dir:[/dim] [magenta]{log_dir}[/magenta]",
            title="[bold green]debim Audit Matrix Engine[/bold green]",
        )
    )

    try:
        report = run_5_layer_audit(manifest_path, apply_fixes=apply_fixes, jurisdiction=jurisdiction)
        json_p, md_p = record_audit_telemetry(report, log_dir=log_dir)

        # Print Layer Summary Table
        table = Table(
            title=f"Audit Summary Report ({report.total_checks} Checks, {report.total_violations} Violations)",
            show_header=True,
            header_style="bold cyan",
        )
        table.add_column("Layer", justify="center", style="bold yellow")
        table.add_column("Layer Name", style="white")
        table.add_column("Checks", justify="right", style="cyan")
        table.add_column("Violations", justify="right", style="magenta")
        table.add_column("Status", justify="center")

        for l_num, l_res in sorted(report.layers.items()):
            status_str = "[bold green]PASS[/bold green]" if l_res.passed else "[bold red]FAIL[/bold red]"
            table.add_row(
                str(l_num),
                l_res.layer_name,
                str(l_res.checks_count),
                str(l_res.violations_count),
                status_str,
            )

        console.print(table)

        # Print details of violations if any
        if report.total_violations > 0:
            console.print("\n[bold red]Detailed Audit Violations & Structured Remediations:[/bold red]")
            for l_num, l_res in sorted(report.layers.items()):
                if l_res.violations_count > 0:
                    for item in l_res.items:
                        console.print(f"  • [bold red][Layer {l_num} - {item.rule_code}][/bold red] {item.element_class or 'Global'} ({item.element_tag or '-'}): {item.message}")
                        if item.remediation:
                            rem = item.remediation
                            app_tag = "[bold green][APPLIED][/bold green]" if rem.applied else "[bold yellow][PROPOSED][/bold yellow]"
                            console.print(f"    [dim]↳ Remediation [{rem.fix_action}]: {rem.description} {app_tag}[/dim]")

        summary_msg = (
            f"[bold cyan]Overall Audit Result:[/bold cyan] {'[bold green]PASSED[/bold green]' if report.passed else '[bold red]VIOLATIONS DETECTED[/bold red]'}\n"
            f"[bold cyan]Remediations Applied:[/bold cyan] {report.remediations_applied}\n"
            f"[bold cyan]Telemetry Flight Logs Emitted:[/bold cyan] [green]{json_p}[/green] and [green]{md_p}[/green]\n"
            f"[dim]Execution time: {report.execution_time_sec:.4f}s[/dim]"
        )
        console.print(Panel(summary_msg, title="[bold green]Audit Flight Recorder Snapshot[/bold green]"))

        if getattr(args, "physics", False):
            phys_report = check_physics(manifest_path)
            if phys_report.valid:
                console.print(
                    f"[bold green]Physics Load-Path Check passed[/bold green] "
                    f"({phys_report.supported_elements.__len__()}/{phys_report.total_elements} elements grounded)."
                )
            else:
                console.print(
                    f"\n[bold red]Physics Load-Path Violations ({phys_report.error_count} floating element(s)):[/bold red]"
                )
                for err in phys_report.floating_elements:
                    console.print(
                        f"  • [bold red]{err.code}[/bold red] {err.ifc_class} ({err.tag}): "
                        f"z=({err.z_min:.3f}, {err.z_max:.3f}) | gap={err.vertical_gap_mm:.1f}mm | {err.hint}"
                    )
                sys.exit(1)

        if not report.passed and not apply_fixes:
            sys.exit(1)

    except SystemExit:
        raise
    except Exception as e:
        console.print(f"[bold red]Audit Matrix Execution Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_physics(args):
    import json

    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    manifest = resolve_default_manifest_path(manifest_target)
    fmt = (getattr(args, "format", "text") or "text").lower()
    tol = float(getattr(args, "tol", 0.005))
    ground_z = getattr(args, "ground_z", None)
    raw_anchors = getattr(args, "anchors", None) or []
    anchors: List[str] = []
    for item in raw_anchors:
        for part in str(item).split(","):
            part = part.strip()
            if part:
                anchors.append(part)
    allow_lateral = bool(getattr(args, "allow_lateral", True))

    if not manifest.exists():
        if fmt == "json":
            payload = {
                "status": "error",
                "valid": False,
                "manifest": str(manifest),
                "error_count": 1,
                "warning_count": 0,
                "errors": [{"code": "FILE_NOT_FOUND", "message": f"Manifest '{manifest}' not found."}],
                "warnings": [],
            }
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    try:
        report = check_physics(
            manifest,
            tol=tol,
            ground_z=ground_z,
            anchors=anchors,
            allow_lateral=allow_lateral,
        )
    except Exception as e:
        if fmt == "json":
            payload = {
                "status": "error",
                "valid": False,
                "manifest": str(manifest),
                "error_count": 1,
                "warning_count": 0,
                "errors": [{"code": "PHYSICS_EXECUTION_ERROR", "message": str(e)}],
                "warnings": [],
            }
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Physics Check Error:[/bold red] {e}")
        sys.exit(1)

    if fmt == "json":
        sys.stdout.write(json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n")
    else:
        console.print(
            f"[bold cyan]Physics Load-Path Check:[/bold cyan] {manifest} "
            f"(ground_z={report.ground_z:.3f}m, tol={report.tol}m, lateral={report.allow_lateral})"
        )
        if report.valid:
            console.print(
                f"[bold green]PASSED:[/bold green] All {report.total_elements} element(s) "
                f"have a valid load path ({len(report.anchored_elements)} anchor(s))."
            )
        else:
            table = Table(
                title=f"Floating / Unsupported Elements ({report.error_count})",
                show_header=True,
                header_style="bold red",
            )
            table.add_column("Code", style="bold red")
            table.add_column("Tag", style="bold yellow")
            table.add_column("Class", style="white")
            table.add_column("Storey", style="cyan")
            table.add_column("Z Range", style="dim")
            table.add_column("Nearest", style="magenta")
            table.add_column("Gap (mm)", justify="right", style="red")
            table.add_column("Hint", style="green")
            for err in report.floating_elements:
                table.add_row(
                    err.code,
                    err.tag,
                    err.ifc_class,
                    err.storey or "-",
                    f"({err.z_min:.3f}, {err.z_max:.3f})",
                    err.nearest_element or "-",
                    f"{err.vertical_gap_mm:.1f}",
                    err.hint,
                )
            console.print(table)

        if report.warnings:
            console.print(f"\n[bold yellow]Physics Warnings ({report.warning_count}):[/bold yellow]")
            for w in report.warnings:
                console.print(f"  • [bold yellow]{w.code}[/bold yellow] {w.tag} ({w.ifc_class}): {w.message}")

    if not report.valid:
        sys.exit(1)


def cmd_test(args):
    import subprocess

    test_dir = Path(args.test_dir)
    console.print(
        Panel(
            f"[bold cyan]Automated Building Compliance Engine & Pytest Checker[/bold cyan]\n"
            f"[dim]Running compliance rule suite in:[/dim] [yellow]{test_dir}[/yellow]",
            title="[bold green]debim Compliance Engine[/bold green]",
        )
    )

    cmd = [sys.executable, "-m", "pytest", str(test_dir), "-rA"]
    if args.verbose:
        cmd.append("-v")

    res = subprocess.run(cmd, capture_output=True, text=True)

    if res.stdout:
        console.print(res.stdout)
    if res.stderr:
        console.print(f"[dim]{res.stderr}[/dim]")

    if res.returncode == 0:
        console.print(
            Panel(
                "[bold green]ALL COMPLIANCE RULES PASSED ACCORDING TO BUILDING CODES![/bold green]",
                style="green",
            )
        )
    else:
        console.print(
            Panel(
                "[bold red]COMPLIANCE CHECKS FAILED! PLEASE REVIEW REGULATORY VIOLATIONS ABOVE.[/bold red]",
                style="red",
            )
        )

    sys.exit(res.returncode)


def cmd_summary(args):
    import json

    manifest = _resolve_manifest(args)
    prices = Path(args.prices)
    fmt = (getattr(args, "format", "text") or "text").lower()

    if not manifest.exists():
        if fmt == "json":
            sys.stdout.write(json.dumps({
                "status": "error",
                "manifest": str(manifest),
                "errors": [{"type": "FILE_NOT_FOUND", "message": f"Manifest '{manifest}' not found."}],
                "warnings": [],
            }, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    try:
        manifest_obj = load_manifest(manifest)
        resolved = resolve_manifest(manifest_obj)
        project_qto = calculate_qto(resolved)

        proj = manifest_obj.project
        axes_x = list(manifest_obj.grids.axes_x.values())
        axes_y = list(manifest_obj.grids.axes_y.values())
        min_x, max_x = (min(axes_x), max(axes_x)) if axes_x else (0.0, 0.0)
        min_y, max_y = (min(axes_y), max(axes_y)) if axes_y else (0.0, 0.0)
        span_x = max_x - min_x
        span_y = max_y - min_y
        bounding_area = span_x * span_y

        class_counts = {}
        for elem in manifest_obj.elements:
            cls = elem.class_
            class_counts[cls] = class_counts.get(cls, 0) + 1

        door_count = len(resolved.doors)
        window_count = len(resolved.windows)
        if door_count > 0:
            class_counts["IfcDoor"] = door_count
        if window_count > 0:
            class_counts["IfcWindow"] = window_count

        cost_str = "N/A (prices.json not found)"
        budget_info = None
        if prices.exists():
            try:
                price_catalog = load_price_catalog(prices)
                estimate = estimate_cost(project_qto, price_catalog, manifest_obj)
                cost_str = f"{estimate.grand_total:,.2f} {estimate.currency}"
                budget_info = {"grand_total": round(estimate.grand_total, 2), "currency": estimate.currency}
            except Exception:
                pass

        if fmt == "json":
            payload = {
                "status": "ok",
                "manifest": str(manifest),
                "project": {
                    "id": proj.id,
                    "name": proj.name,
                    "units": {
                        "length": proj.units.length,
                        "area": proj.units.area,
                        "volume": proj.units.volume,
                    },
                },
                "bounds": {
                    "x_min": min_x,
                    "x_max": max_x,
                    "x_span": span_x,
                    "y_min": min_y,
                    "y_max": max_y,
                    "y_span": span_y,
                    "bounding_area": bounding_area,
                },
                "storeys": [
                    {"id": s.id, "name": s.name, "elevation": s.elevation, "height": s.height}
                    for s in manifest_obj.spatial_structure.storeys
                ],
                "counts": class_counts,
                "quantities": {
                    "concrete_volume_m3": round(project_qto.total_concrete_volume, 4),
                    "formwork_area_m2": round(project_qto.total_formwork_area, 4),
                    "rebar_weight_kg": round(project_qto.total_rebar_weight, 4),
                },
                "estimated_budget": budget_info,
                "warnings": [],
                "errors": [],
            }
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
            return

        console.print(
            Panel(
                f"[bold cyan]Project Name:[/bold cyan] {proj.name}\n"
                f"[bold cyan]Project ID:[/bold cyan] {proj.id}\n"
                f"[bold cyan]Units:[/bold cyan] length={proj.units.length}, area={proj.units.area}, volume={proj.units.volume}",
                title="[bold green]Project Overview[/bold green]",
            )
        )

        site_table = Table(title="Site Bounds & Spatial Structure", show_header=True, header_style="bold cyan")
        site_table.add_column("Property", style="bold yellow")
        site_table.add_column("Value", style="white")

        site_table.add_row("X Range", f"{min_x:.2f} m to {max_x:.2f} m (Span: {span_x:.2f} m)")
        site_table.add_row("Y Range", f"{min_y:.2f} m to {max_y:.2f} m (Span: {span_y:.2f} m)")
        site_table.add_row("Bounding Area", f"{bounding_area:.2f} m2")

        storeys_str = ", ".join([f"{s.name} (+{s.elevation:.2f}m)" for s in manifest_obj.spatial_structure.storeys])
        site_table.add_row("Storeys", storeys_str)

        console.print(site_table)

        elem_table = Table(title="Element Statistics Breakdown", show_header=True, header_style="bold cyan")
        elem_table.add_column("IFC Class", style="bold green")
        elem_table.add_column("Count", justify="right", style="bold yellow")

        for cls, count in sorted(class_counts.items()):
            elem_table.add_row(cls, str(count))

        console.print(elem_table)

        qto_summary = (
            f"[bold cyan]Total Concrete Volume:[/bold cyan] {project_qto.total_concrete_volume:.3f} m3\n"
            f"[bold cyan]Total Formwork Area:[/bold cyan] {project_qto.total_formwork_area:.3f} m2\n"
            f"[bold cyan]Total Rebar Weight:[/bold cyan] {project_qto.total_rebar_weight:.3f} kg\n"
            f"[bold green]Estimated Budget:[/bold green] {cost_str}"
        )
        console.print(Panel(qto_summary, title="[bold green]QTO & Cost Snapshot[/bold green]"))

    except Exception as e:
        if fmt == "json":
            sys.stdout.write(json.dumps({
                "status": "error",
                "manifest": str(manifest),
                "errors": [{"type": type(e).__name__, "message": str(e)}],
                "warnings": [],
            }, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Summary Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_qto(args):
    import json

    manifest = _resolve_manifest(args)
    fmt = (getattr(args, "format", "text") or "text").lower()

    if not manifest.exists():
        if fmt == "json":
            sys.stdout.write(json.dumps({
                "status": "error",
                "manifest": str(manifest),
                "errors": [{"type": "FILE_NOT_FOUND", "message": f"Manifest '{manifest}' not found."}],
                "warnings": [],
            }, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    if fmt != "json":
        console.print(f"[bold blue]Calculating QTO for:[/bold blue] {manifest}")
    try:
        manifest_obj = load_manifest(manifest)
        project_qto = calculate_qto(manifest_obj)

        if fmt == "json":
            payload = {
                "status": "ok",
                "manifest": str(manifest),
                "counts": {
                    "elements": len(project_qto.elements),
                },
                "quantities": {
                    "concrete_volume_m3": round(project_qto.total_concrete_volume, 4),
                    "formwork_area_m2": round(project_qto.total_formwork_area, 4),
                    "rebar_weight_kg": round(project_qto.total_rebar_weight, 4),
                    "excavation_volume_m3": round(project_qto.total_excavation_volume, 4),
                    "lean_concrete_volume_m3": round(project_qto.total_lean_concrete_volume, 4),
                    "sand_bedding_volume_m3": round(project_qto.total_sand_bedding_volume, 4),
                    "structural_steel_weight_kg": round(project_qto.total_structural_steel_weight, 4),
                    "painting_area_m2": round(project_qto.total_painting_area, 4),
                    "timber_volume_m3": round(project_qto.total_timber_volume, 4),
                    "roof_covering_area_m2": round(project_qto.total_roof_covering_area, 4),
                },
                "elements": [
                    {
                        "tag": eqto.tag,
                        "class": eqto.element_class,
                        "material": eqto.material,
                        "concrete_volume_m3": round(eqto.concrete_volume, 4),
                        "formwork_area_m2": round(eqto.formwork_area, 4),
                        "rebar_weight_kg": round(eqto.total_rebar_weight, 4),
                    }
                    for eqto in project_qto.elements
                ],
                "warnings": [],
                "errors": [],
            }
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
            return

        table = Table(
            title="Quantitative Take-Off (QTO) Summary",
            show_header=True,
            header_style="bold cyan",
        )
        table.add_column("Tag", style="bold yellow")
        table.add_column("Class", style="green")
        table.add_column("Material", style="magenta")
        table.add_column("Concrete Vol (m3)", justify="right")
        table.add_column("Formwork Area (m2)", justify="right")
        table.add_column("Rebar Weight (kg)", justify="right")

        for eqto in project_qto.elements:
            table.add_row(
                eqto.tag,
                eqto.element_class,
                eqto.material or "-",
                f"{eqto.concrete_volume:.3f}",
                f"{eqto.formwork_area:.3f}",
                f"{eqto.total_rebar_weight:.3f}",
            )

        console.print(table)

        summary_text = (
            f"[bold cyan]Total Concrete Volume:[/bold cyan] {project_qto.total_concrete_volume:.3f} m3\n"
            f"[bold cyan]Total Formwork Area:[/bold cyan] {project_qto.total_formwork_area:.3f} m2\n"
            f"[bold cyan]Total Rebar Weight:[/bold cyan] {project_qto.total_rebar_weight:.3f} kg"
        )
        if project_qto.total_excavation_volume > 0 or project_qto.total_lean_concrete_volume > 0 or project_qto.total_sand_bedding_volume > 0:
            summary_text += (
                f"\n[bold magenta]--- Substructure & Earthwork ---[/bold magenta]\n"
                f"[bold cyan]Excavation (งานดินขุดฐานราก):[/bold cyan] {project_qto.total_excavation_volume:.2f} m3\n"
                f"[bold cyan]Lean Concrete (คอนกรีตหยาบ):[/bold cyan] {project_qto.total_lean_concrete_volume:.2f} m3\n"
                f"[bold cyan]Sand Bedding (ทรายหยาบรองฐานราก/พื้น):[/bold cyan] {project_qto.total_sand_bedding_volume:.2f} m3"
            )
        if project_qto.total_ceiling_gypsum_area > 0 or project_qto.total_ceiling_tbar_area > 0 or project_qto.total_ceiling_eaves_area > 0:
            summary_text += (
                f"\n[bold magenta]--- Ceilings (งานฝ้าเพดาน) ---[/bold magenta]\n"
                f"[bold cyan]Gypsum Ceiling (ฝ้ายิปซั่มฉาบเรียบ):[/bold cyan] {project_qto.total_ceiling_gypsum_area:.2f} m2\n"
                f"[bold cyan]T-Bar Ceiling (ฝ้าทีบาร์ทนชื้นห้องน้ำ):[/bold cyan] {project_qto.total_ceiling_tbar_area:.2f} m2\n"
                f"[bold cyan]Eaves Ceiling (ฝ้าชายคาระบายอากาศ):[/bold cyan] {project_qto.total_ceiling_eaves_area:.2f} m2"
            )
        if project_qto.total_floor_tile_area > 0 or project_qto.total_floor_polish_area > 0 or project_qto.total_skirting_length > 0:
            summary_text += (
                f"\n[bold magenta]--- Flooring & Finishes (งานปูพื้นและตกแต่งผิว) ---[/bold magenta]\n"
                f"[bold cyan]Ceramic Floor Tiles (ปูกระเบื้องเซรามิค):[/bold cyan] {project_qto.total_floor_tile_area:.2f} m2\n"
                f"[bold cyan]Polished Concrete (คอนกรีตขัดเรียบ/ขัดมัน):[/bold cyan] {project_qto.total_floor_polish_area:.2f} m2\n"
                f"[bold cyan]Skirting Board (บัวเชิงผนัง):[/bold cyan] {project_qto.total_skirting_length:.2f} m"
            )
        if project_qto.total_structural_steel_weight > 0 or project_qto.total_painting_area > 0 or project_qto.total_timber_volume > 0:
            summary_text += (
                f"\n[bold magenta]--- Structural Steel & Timber (งานโครงสร้างเหล็กและไม้) ---[/bold magenta]\n"
            )
            if project_qto.total_structural_steel_weight > 0:
                summary_text += f"[bold cyan]Structural Steel Weight (เหล็กรูปพรรณ):[/bold cyan] {project_qto.total_structural_steel_weight:.2f} kg ({project_qto.total_structural_steel_weight/1000.0:.3f} tons)\n"
            if project_qto.total_painting_area > 0:
                summary_text += f"[bold cyan]Painting Area (พื้นที่ทาสีจริง):[/bold cyan] {project_qto.total_painting_area:.2f} m2\n"
            if project_qto.total_weld_touchup_area > 0:
                summary_text += f"[bold cyan]Weld Touch-Up Area (พื้นที่สีกันสนิมรอยเชื่อม 10%):[/bold cyan] {project_qto.total_weld_touchup_area:.2f} m2\n"
            if project_qto.total_timber_volume > 0:
                summary_text += f"[bold cyan]Timber Volume (ปริมาตรไม้โครงสร้าง):[/bold cyan] {project_qto.total_timber_volume:.3f} m3\n"
        if project_qto.total_roof_covering_area > 0:
            summary_text += (
                f"\n[bold cyan]Roof Covering Tiles:[/bold cyan] {project_qto.total_roof_covering_area:.2f} m2\n"
                f"[bold cyan]Roof Structural Steel:[/bold cyan] {project_qto.total_roof_steel_weight:.2f} kg\n"
                f"[bold cyan]Roof Ridge/Hip Caps:[/bold cyan] {project_qto.total_roof_ridge_length + project_qto.total_roof_hip_length:.2f} m\n"
                f"[bold cyan]Roof Eaves Perimeter:[/bold cyan] {project_qto.total_roof_eaves_length:.2f} m"
            )
        total_pipe = (
            project_qto.total_cold_water_pipe_length
            + project_qto.total_soil_pipe_length
            + project_qto.total_waste_pipe_length
            + project_qto.total_vent_pipe_length
            + project_qto.total_drainage_pipe_length
            + project_qto.total_refrigerant_pipe_length
            + project_qto.total_condensate_pipe_length
        )
        if (
            total_pipe > 0
            or project_qto.total_sanitary_terminals_count > 0
            or project_qto.total_conduit_length > 0
            or project_qto.total_duct_length > 0
            or project_qto.total_air_terminals_count > 0
            or project_qto.total_unitary_equipment_count > 0
        ):
            summary_text += (
                f"\n[bold magenta]--- MEP System Totals ---[/bold magenta]\n"
                f"[bold cyan]Cold Water Pipe (ท่อน้ำดี):[/bold cyan] {project_qto.total_cold_water_pipe_length:.2f} m\n"
                f"[bold cyan]Soil & Waste Pipe (ท่อโสโครก/น้ำทิ้ง):[/bold cyan] {project_qto.total_soil_pipe_length + project_qto.total_waste_pipe_length:.2f} m\n"
                f"[bold cyan]Vent Pipe (ท่อระบายอากาศ):[/bold cyan] {project_qto.total_vent_pipe_length:.2f} m\n"
                f"[bold cyan]Pipe Fittings & Valves (ข้อต่อท่อ):[/bold cyan] {project_qto.total_pipe_fittings_count} items\n"
                f"[bold cyan]Sanitary Fixtures (สุขภัณฑ์/อุปกรณ์):[/bold cyan] {project_qto.total_sanitary_terminals_count} sets\n"
                f"[bold cyan]Electrical Conduits (ท่อร้อยสายไฟ):[/bold cyan] {project_qto.total_conduit_length:.2f} m\n"
                f"[bold cyan]Distribution Boards (ตู้ควบคุมไฟ):[/bold cyan] {project_qto.total_distribution_boards_count} sets\n"
                f"[bold cyan]Lighting Fixtures (ดวงโคม):[/bold cyan] {project_qto.total_lighting_fixtures_count} sets\n"
                f"[bold cyan]Switches & Outlets (สวิตช์/เต้ารับ):[/bold cyan] {project_qto.total_switches_count + project_qto.total_outlets_count} sets\n"
                f"[bold cyan]Refrigerant Pipe (ท่อน้ำยาแอร์):[/bold cyan] {project_qto.total_refrigerant_pipe_length:.2f} m\n"
                f"[bold cyan]HVAC Ducts (ท่อลมระบายอากาศ):[/bold cyan] {project_qto.total_duct_length:.2f} m\n"
                f"[bold cyan]Air Conditioners (เครื่องปรับอากาศ):[/bold cyan] {project_qto.total_unitary_equipment_count} sets\n"
                f"[bold cyan]Ventilation Fans & Hoods (พัดลมดูด/ฮูด):[/bold cyan] {project_qto.total_air_terminals_count} sets"
            )
        console.print(Panel(summary_text, title="[bold green]QTO Totals[/bold green]"))

    except Exception as e:
        if fmt == "json":
            sys.stdout.write(json.dumps({
                "status": "error",
                "manifest": str(manifest),
                "errors": [{"type": type(e).__name__, "message": str(e)}],
                "warnings": [],
            }, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]QTO Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_cost(args):
    manifest = _resolve_manifest(args)
    prices = Path(args.prices)
    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    prices_str = str(prices)
    if prices_str != "-" and not prices.exists():
        console.print(f"[bold red]Error:[/bold red] Price catalog '{prices}' not found.")
        sys.exit(1)

    console.print(
        f"[bold blue]Calculating project cost for:[/bold blue] {manifest} [blue]using[/blue] {prices}"
    )
    try:
        manifest_obj = load_manifest(manifest)
        project_qto = calculate_qto(manifest_obj)
        price_catalog = load_price_catalog(prices)

        estimate = estimate_cost(project_qto, price_catalog, manifest_obj)

        table = Table(
            title=f"Cost Estimate Summary ({estimate.currency})",
            show_header=True,
            header_style="bold cyan",
        )
        table.add_column("Code", style="bold yellow")
        table.add_column("Description", style="white")
        table.add_column("Unit", justify="center")
        table.add_column("Quantity", justify="right")
        table.add_column("Unit Mat", justify="right")
        table.add_column("Unit Labor", justify="right")
        table.add_column("Total Mat", justify="right")
        table.add_column("Total Labor", justify="right")
        table.add_column("Total Amount", justify="right", style="bold green")

        for item in estimate.line_items:
            table.add_row(
                item.code,
                item.name,
                item.unit,
                f"{item.quantity:.3f}",
                f"{item.unit_material_cost:,.2f}",
                f"{item.unit_labor_cost:,.2f}",
                f"{item.total_material_cost:,.2f}",
                f"{item.total_labor_cost:,.2f}",
                f"{item.total_amount:,.2f}",
            )

        console.print(table)

        summary_text = (
            f"[bold cyan]Total Material Cost:[/bold cyan] {estimate.total_material_cost:,.2f} {estimate.currency}\n"
            f"[bold cyan]Total Labor Cost:[/bold cyan] {estimate.total_labor_cost:,.2f} {estimate.currency}\n"
            f"[bold green]Grand Total Cost:[/bold green] {estimate.grand_total:,.2f} {estimate.currency}"
        )
        console.print(
            Panel(summary_text, title="[bold green]Project Budget Summary[/bold green]")
        )

        if args.output:
            csv_path = estimate.export_csv(Path(args.output))
            console.print(
                f"[bold green]Exported BOQ CSV to:[/bold green] [cyan]{csv_path}[/cyan]"
            )

    except Exception as e:
        console.print(f"[bold red]Cost Estimation Error:[/bold red]\n{e}")
        sys.exit(1)


# Thai Provincial Price Index Multiplier Lookup Table (Baseline: Bangkok / Central = 1.00)
PROVINCIAL_PRICE_INDEX: Dict[str, float] = {
    "BANGKOK": 1.00,
    "กรุงเทพมหานคร": 1.00,
    "NONTHABURI": 1.00,
    "PATHUM THANI": 1.00,
    "CHIANG MAI": 1.05,
    "เชียงใหม่": 1.05,
    "PHUKET": 1.15,
    "ภูเก็ต": 1.15,
    "CHON BURI": 1.02,
    "ชลบุรี": 1.02,
    "KHON KAEN": 1.06,
    "ขอนแก่น": 1.06,
    "SONGKHLA": 1.08,
    "สงขลา": 1.08,
}


def cmd_boq(args):
    import json

    manifest = _resolve_manifest(args)
    fmt = (getattr(args, "format", "text") or "text").lower()
    if not manifest.exists():
        if fmt == "json":
            sys.stdout.write(json.dumps({
                "status": "error",
                "manifest": str(manifest),
                "errors": [{"type": "FILE_NOT_FOUND", "message": f"Manifest '{manifest}' not found."}],
                "warnings": [],
            }, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    rules_mode = (args.rules or "cg-v480").lower()
    jurisdiction = getattr(args, "jurisdiction", "th") or "th"
    province_name = args.province.strip() if args.province else None
    province_mult = 1.00
    if province_name:
        prov_key = province_name.upper()
        province_mult = PROVINCIAL_PRICE_INDEX.get(prov_key, PROVINCIAL_PRICE_INDEX.get(province_name, 1.05))

    formulas_arg = getattr(args, "formulas", None)
    specs_arg = getattr(args, "specs", None)
    factor_f_arg = getattr(args, "factor_f", None)
    out_dir_arg = getattr(args, "out_dir", None)
    if any(x is not None for x in (formulas_arg, specs_arg, factor_f_arg, out_dir_arg)):
        from debim.final_boq import generate_final_boq

        prices_arg = getattr(args, "prices", None)
        if not prices_arg:
            console.print("[bold red]Error:[/bold red] Please supply -p / --prices when running configurable Final BOQ.")
            sys.exit(1)
        result = generate_final_boq(
            manifest_path=manifest,
            prices_path=prices_arg,
            specs_path=specs_arg,
            formulas_path=formulas_arg,
            factor_f_override=factor_f_arg,
            out_dir=out_dir_arg,
            province_multiplier=province_mult,
        )
        if fmt == "json":
            sys.stdout.write(json.dumps({
                "status": "ok",
                "project_id": result.project_id,
                "project_name": result.project_name,
                "direct_cost": round(result.direct_cost, 2),
                "subtotal_material": round(result.subtotal_material, 2),
                "subtotal_labor": round(result.subtotal_labor, 2),
                "factor_f": round(result.factor_f, 4),
                "grand_total": round(result.grand_total, 2),
                "gfa_m2": round(result.gfa_m2, 2),
                "in_scope_count": len(result.in_scope_rows),
                "out_of_scope_count": len(result.out_of_scope_rows),
                "accounted_elements": result.meta["accounted_elements"],
                "total_elements": result.meta["total_qto_elements"],
                "output_files": [str(p) for p in result.output_files],
            }, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold green]Final BOQ complete:[/bold green] {result.project_name} ({result.project_id})")
            console.print(f"  Elements accounted : {result.meta['accounted_elements']}/{result.meta['total_qto_elements']}")
            console.print(f"  Direct Cost        : {result.direct_cost:,.2f} THB (Mat {result.subtotal_material:,.2f} + Lab {result.subtotal_labor:,.2f})")
            console.print(f"  Factor F           : {result.factor_f:.4f}")
            console.print(f"  Grand Total        : [bold]{result.grand_total:,.2f} THB[/bold]" + (f" ({result.grand_total / result.gfa_m2:,.2f} THB/m²)" if result.gfa_m2 > 0 else ""))
            for fp in result.output_files:
                console.print(f"  -> {fp}")
        return

    if fmt != "json":
        console.print(
            f"[bold blue]Generating Bill of Quantities (BOQ) for:[/bold blue] {manifest} "
            f"[dim](Rules: {rules_mode.upper()}, Jurisdiction: {jurisdiction.upper()}, Province: {province_name or 'Bangkok Standard'}{f' [x{province_mult:.2f}]' if province_name else ''})[/dim]"
        )

    try:
        manifest_obj = load_manifest(manifest)
        project_qto = calculate_qto(manifest_obj)

        # Generate price catalog fallback if prices file not specified or missing
        prices_path = Path(args.prices) if args.prices else None
        if prices_path and prices_path.exists():
            price_catalog = load_price_catalog(prices_path)
        else:
            import tempfile
            with tempfile.NamedTemporaryFile(suffix=".yaml", delete=False) as tmp:
                tmp_path = Path(tmp.name)
            tmpl_path = generate_cost_template(manifest_obj, output_path=tmp_path)
            price_catalog = load_price_catalog(tmpl_path)
            try:
                tmp_path.unlink()
            except Exception:
                pass
            # Default realistic benchmark prices if template was newly generated
            for item in price_catalog.items.values():
                if item.unit.lower() == "m3":
                    item.material_cost = item.material_cost or 2400.0
                    item.labor_cost = item.labor_cost or 450.0
                elif item.unit.lower() == "m2":
                    item.material_cost = item.material_cost or 350.0
                    item.labor_cost = item.labor_cost or 120.0
                elif item.unit.lower() == "kg":
                    item.material_cost = item.material_cost or 32.0
                    item.labor_cost = item.labor_cost or 5.0
                elif item.unit.lower() == "m":
                    item.material_cost = item.material_cost or 180.0
                    item.labor_cost = item.labor_cost or 60.0
                else:
                    item.material_cost = item.material_cost or 1500.0
                    item.labor_cost = item.labor_cost or 500.0

        # Apply Provincial Price Index Multiplier
        if province_mult != 1.00:
            for item in price_catalog.items.values():
                item.material_cost = round(item.material_cost * province_mult, 2)
                item.labor_cost = round(item.labor_cost * province_mult, 2)

        use_standards = getattr(args, "standards", False)
        estimate = estimate_cost(project_qto, price_catalog, manifest_obj, use_standards=use_standards, jurisdiction=jurisdiction)
        proj_name = manifest_obj.project.name or "โครงการก่อสร้าง"

        # Generate Thai Standard BOQ Sheets (ปร.4, ปร.4(พ), ปร.5)
        pr4 = estimate.generate_pr4(project_name=proj_name)
        pr4_p = estimate.generate_pr4_p(project_qto, price_catalog, project_name=proj_name)
        pr5 = estimate.generate_pr5(project_name=proj_name)

        # 1. Print ANSI formatted summary table for แบบ ปร.4
        if fmt != "json":
            pr4_table = Table(
                title=f"แบบ ปร.4 - รายการปริมาณงานและราคา ({pr4.project_name})",
                show_header=True,
                header_style="bold cyan",
            )
            pr4_table.add_column("ลำดับ", justify="center", style="dim")
            pr4_table.add_column("รายการ (Description)", style="white")
            pr4_table.add_column("หน่วย", justify="center", style="cyan")
            pr4_table.add_column("จำนวน", justify="right", style="yellow")
            pr4_table.add_column("ค่าวัสดุรวม", justify="right")
            pr4_table.add_column("ค่าแรงงานรวม", justify="right")
            pr4_table.add_column("รวมเป็นเงิน (THB)", justify="right", style="bold green")

            for item in pr4.items:
                pr4_table.add_row(
                    str(item.item_no),
                    item.description,
                    item.unit,
                    f"{item.quantity:,.2f}",
                    f"{item.material_total_cost:,.2f}",
                    f"{item.labor_total_cost:,.2f}",
                    f"{item.total_amount:,.2f}",
                )
            console.print(pr4_table)

            # 2. Print Summary for แบบ ปร.4(พ)
            if pr4_p.items:
                pr4p_table = Table(
                    title=f"แบบ ปร.4(พ) - สรุปตารางเหล็กเสริมและไม้แบบ ({pr4_p.project_name})",
                    show_header=True,
                    header_style="bold magenta",
                )
                pr4p_table.add_column("หมวดงาน", style="cyan")
                pr4p_table.add_column("ประเภท / ขนาด", style="white")
                pr4p_table.add_column("ปริมาณ", justify="right", style="yellow")
                pr4p_table.add_column("หน่วย", justify="center")
                pr4p_table.add_column("รวมเป็นเงิน (THB)", justify="right", style="bold green")

                for item in pr4_p.items:
                    pr4p_table.add_row(
                        item.category,
                        item.bar_type_or_type,
                        f"{item.quantity:,.2f}",
                        item.unit,
                        f"{item.total_amount:,.2f}",
                    )
                console.print(pr4p_table)

            # 3. Print แบบ ปร.5 Summary Panel (Direct Cost + Factor F)
            summary_panel_text = (
                f"[bold cyan]โครงการ:[/bold cyan] {pr5.project_name}\n"
                f"[bold cyan]ราคาทุนทางตรง (Direct Cost):[/bold cyan] {pr5.direct_cost:,.2f} THB\n"
                f"[bold yellow]ตัวคูณ Factor F (กรมบัญชีกลาง ว480):[/bold yellow] [bold green]{pr5.factor_f:.4f}[/bold green]\n"
                f"[bold green]ราคากลางรวมค่าก่อสร้าง (Grand Total Construction Cost):[/bold green] [bold green]{pr5.total_construction_cost:,.2f} THB[/bold green]\n"
                f"[bold magenta]ปริมาณคาร์บอนแฝงรวม (Total Embodied Carbon):[/bold magenta] [bold cyan]{estimate.total_embodied_carbon:,.2f} kgCO2e[/bold cyan]\n"
                f"[dim](รวมภาษีมูลค่าเพิ่ม VAT 7% และ Factor F ตามประกาศกรมบัญชีกลาง ว480)[/dim]"
            )
            if province_name:
                summary_panel_text += f"\n[bold magenta]ดัชนีราคาจังหวัด ({province_name}):[/bold magenta] x{province_mult:.2f}"

            console.print(Panel(summary_panel_text, title="[bold green]แบบ ปร.5 - สรุปราคากลางค่าก่อสร้าง[/bold green]", style="green"))

        exported_path = None
        # 4. Handle --export-excel
        if args.export_excel:
            out_excel = Path(args.export_excel)
            out_excel.parent.mkdir(parents=True, exist_ok=True)

            try:
                import openpyxl
                from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

                wb = openpyxl.Workbook()

                # Sheet 1: ปร.5 Summary
                ws_pr5 = wb.active
                ws_pr5.title = "ปร.5 สรุปราคากลาง"
                ws_pr5.append(["แบบ ปร.5 - แบบสรุปค่าก่อสร้าง"])
                ws_pr5.append([f"โครงการ: {pr5.project_name}"])
                ws_pr5.append([])
                ws_pr5.append(["กลุ่มงาน / รายการ", "ค่างานต้นทุน (บาท)", "Factor F", "รวมค่าก่อสร้าง (บาท)"])
                ws_pr5.append(["1. กลุ่มงานอาคาร (Building Works)", pr5.direct_cost, pr5.factor_f, pr5.total_construction_cost])
                ws_pr5.append(["รวมราคากลางค่าก่อสร้างทั้งหมด", pr5.direct_cost, pr5.factor_f, pr5.total_construction_cost])

                # Sheet 2: ปร.4 Detail
                ws_pr4 = wb.create_sheet(title="ปร.4 รายการปริมาณงาน")
                ws_pr4.append(["แบบ ปร.4 - รายการปริมาณงานและราคา"])
                ws_pr4.append(["ลำดับ", "รายการ", "หน่วย", "จำนวน", "ค่าวัสดุต่อหน่วย", "ค่าวัสดุรวม", "ค่าแรงงานต่อหน่วย", "ค่าแรงงานรวม", "รวมเป็นเงิน"])
                for item in pr4.items:
                    ws_pr4.append([
                        item.item_no,
                        item.description,
                        item.unit,
                        item.quantity,
                        item.material_unit_cost,
                        item.material_total_cost,
                        item.labor_unit_cost,
                        item.labor_total_cost,
                        item.total_amount,
                    ])
                ws_pr4.append(["รวม", "รวมค่างานต้นทุนทางตรง", "", "", "", pr4.total_material_cost, "", pr4.total_labor_cost, pr4.total_direct_cost])

                # Sheet 3: ปร.4(พ) Rebar & Formwork
                ws_pr4p = wb.create_sheet(title="ปร.4(พ) เหล็กเสริม-ไม้แบบ")
                ws_pr4p.append(["แบบ ปร.4(พ) - แบบสรุปพิกัดตารางเหล็กเสริมและไม้แบบ"])
                ws_pr4p.append(["ลำดับ", "หมวดงาน", "ประเภท/ขนาด", "หน่วย", "ปริมาณ", "ค่าวัสดุต่อหน่วย", "ค่าแรงงานต่อหน่วย", "รวมเป็นเงิน"])
                for item in pr4_p.items:
                    ws_pr4p.append([
                        item.item_no,
                        item.category,
                        item.bar_type_or_type,
                        item.unit,
                        item.quantity,
                        item.unit_material_cost,
                        item.unit_labor_cost,
                        item.total_amount,
                    ])
                ws_pr4p.append(["รวม", "รวมตารางเหล็กเสริมและไม้แบบ", "", "", "", "", "", pr4_p.total_amount])

                wb.save(out_excel)
                exported_path = str(out_excel)
                if fmt != "json":
                    console.print(f"[bold green]Exported BOQ Excel spreadsheet to:[/bold green] [cyan]{out_excel}[/cyan]")

            except ImportError:
                # Fallback to CSV export if openpyxl is not installed
                csv_out = out_excel.with_suffix(".csv")
                estimate.export_csv(csv_out)
                exported_path = str(csv_out)
                if fmt != "json":
                    console.print(
                        f"[bold yellow]openpyxl not installed. Exported BOQ breakdown to CSV:[/bold yellow] [cyan]{csv_out}[/cyan]"
                    )

        if fmt == "json":
            payload = {
                "status": "ok",
                "manifest": str(manifest),
                "project_name": pr5.project_name,
                "rules": rules_mode,
                "jurisdiction": jurisdiction,
                "province": province_name or "Bangkok Standard",
                "province_multiplier": province_mult,
                "output_path": exported_path,
                "counts": {
                    "pr4_items": len(pr4.items),
                    "pr4_p_items": len(pr4_p.items),
                },
                "quantities": {
                    "concrete_volume_m3": round(project_qto.total_concrete_volume, 4),
                    "formwork_area_m2": round(project_qto.total_formwork_area, 4),
                    "rebar_weight_kg": round(project_qto.total_rebar_weight, 4),
                },
                "summary": {
                    "direct_cost": round(pr5.direct_cost, 2),
                    "factor_f": round(pr5.factor_f, 4),
                    "total_construction_cost": round(pr5.total_construction_cost, 2),
                    "total_embodied_carbon_kgco2e": round(estimate.total_embodied_carbon, 2),
                    "currency": "THB",
                },
                "pr4_items": [
                    {
                        "item_no": item.item_no,
                        "description": item.description,
                        "unit": item.unit,
                        "quantity": round(item.quantity, 4),
                        "material_total_cost": round(item.material_total_cost, 2),
                        "labor_total_cost": round(item.labor_total_cost, 2),
                        "total_amount": round(item.total_amount, 2),
                    }
                    for item in pr4.items
                ],
                "pr4_p_items": [
                    {
                        "item_no": item.item_no,
                        "category": item.category,
                        "type": item.bar_type_or_type,
                        "unit": item.unit,
                        "quantity": round(item.quantity, 4),
                        "total_amount": round(item.total_amount, 2),
                    }
                    for item in pr4_p.items
                ],
                "warnings": [],
                "errors": [],
            }
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
            return

    except Exception as e:
        if fmt == "json":
            sys.stdout.write(json.dumps({
                "status": "error",
                "manifest": str(manifest),
                "errors": [{"type": type(e).__name__, "message": str(e)}],
                "warnings": [],
            }, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]BOQ Generation Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_cost_template(args):
    manifest = _resolve_manifest(args)
    output = Path(args.output) if args.output else None

    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    if output is None:
        if args.modular:
            output = Path("prices/catalog.yaml")
        else:
            ext = "json" if args.format.lower() == "json" else "yaml"
            output = Path(f"prices.template.{ext}")

    console.print(
        f"[bold green]Generating cost template from:[/bold green] {manifest} -> [cyan]{output}[/cyan]"
    )
    try:
        out_path = generate_cost_template(
            manifest=manifest,
            output_path=output,
            format=args.format,
            modular=args.modular,
        )
        console.print(
            Panel(
                f"[bold green]Cost Catalog Template Generated Successfully![/bold green]\n"
                f"[bold cyan]Output File:[/bold cyan] {out_path}\n"
                f"[bold cyan]Modular Mode:[/bold cyan] {args.modular}\n"
                f"[dim]Populate material_cost and labor_cost fields to complete the pricing catalog.[/dim]",
                title="[bold green]debim Cost Template Generator[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Cost Template Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_compile(args):
    import json

    manifest = _resolve_manifest(args)
    output = Path(args.output)
    fmt = (getattr(args, "format", "text") or "text").lower()

    if not manifest.exists():
        if fmt == "json":
            sys.stdout.write(json.dumps({
                "status": "error",
                "manifest": str(manifest),
                "output_path": str(output),
                "errors": [{"type": "FILE_NOT_FOUND", "message": f"Manifest '{manifest}' not found."}],
                "warnings": [],
            }, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    if fmt != "json":
        console.print(
            f"[bold green]Compiling[/bold green] {manifest} -> [cyan]{output}[/cyan]"
        )
    try:
        manifest_obj = load_manifest(manifest)
        out_path = compile_to_ifc(manifest, output)
        file_size = out_path.stat().st_size
        if fmt == "json":
            payload = {
                "status": "ok",
                "manifest": str(manifest),
                "output_path": str(out_path),
                "file_size": file_size,
                "counts": {
                    "elements": len(manifest_obj.elements),
                    "storeys": len(manifest_obj.spatial_structure.storeys),
                },
                "warnings": [],
                "errors": [],
            }
            sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
            return
        console.print(
            Panel(
                f"[bold green]IFC4 Compilation Successful![/bold green]\n"
                f"[bold cyan]Output Path:[/bold cyan] {out_path}\n"
                f"[bold cyan]File Size:[/bold cyan] {file_size} bytes",
                title="[bold green]debim Compiler[/bold green]",
            )
        )
    except Exception as e:
        if fmt == "json":
            sys.stdout.write(json.dumps({
                "status": "error",
                "manifest": str(manifest),
                "output_path": str(output),
                "errors": [{"type": type(e).__name__, "message": str(e)}],
                "warnings": [],
            }, indent=2, ensure_ascii=False) + "\n")
        else:
            console.print(f"[bold red]Compilation Error:[/bold red]\n{e}")
        sys.exit(1)


def _parse_xyz_arg(raw: Optional[str], flag_name: str) -> Optional[Tuple[float, float, float]]:
    """Parse comma-separated 'x,y,z' CLI coordinate string."""
    if not raw:
        return None
    parts = [p.strip() for p in str(raw).split(",")]
    if len(parts) != 3:
        raise ValueError(f"{flag_name} must be 'x,y,z' (got '{raw}').")
    try:
        return (float(parts[0]), float(parts[1]), float(parts[2]))
    except ValueError as exc:
        raise ValueError(f"{flag_name} must contain 3 numeric coordinates (got '{raw}').") from exc


def cmd_view(args):
    manifest = _resolve_manifest(args)
    export_path = Path(args.export) if args.export else None
    screenshot_path = Path(args.screenshot) if getattr(args, "screenshot", None) else None

    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    try:
        camera_pos = _parse_xyz_arg(getattr(args, "camera", None), "--camera")
        camera_target = _parse_xyz_arg(getattr(args, "target", None), "--target")
        camera_view = getattr(args, "view", None)
        watch = getattr(args, "watch", True)
        html_content = generate_viewer_html(
            manifest,
            live_reload=watch and not export_path and not screenshot_path,
            camera_pos=camera_pos,
            camera_target=camera_target,
            camera_view=camera_view,
        )
        if screenshot_path:
            from debim.draw.png_export import screenshot_viewer_html

            res_path = screenshot_viewer_html(
                html_content=html_content,
                png_path=screenshot_path,
                width=getattr(args, "width", 1600),
                height=getattr(args, "height", 1000),
                camera_pos=camera_pos,
                camera_target=camera_target,
                camera_view=camera_view,
            )
            file_size = res_path.stat().st_size
            console.print(
                Panel(
                    f"[bold green]3D Viewer Screenshot Exported Successfully![/bold green]\n"
                    f"[bold cyan]PNG Path:[/bold cyan] {res_path}\n"
                    f"[bold cyan]File Size:[/bold cyan] {file_size} bytes",
                    title="[bold blue]debim Headless 3D Screenshot[/bold blue]",
                )
            )
            return
        if export_path:
            export_path.parent.mkdir(parents=True, exist_ok=True)
            export_path.write_text(html_content, encoding="utf-8")
            file_size = export_path.stat().st_size
            console.print(
                Panel(
                    f"[bold green]Viewer HTML Exported Successfully![/bold green]\n"
                    f"[bold cyan]Export Path:[/bold cyan] {export_path}\n"
                    f"[bold cyan]File Size:[/bold cyan] {file_size} bytes",
                    title="[bold blue]debim 3D Viewer Export[/bold blue]",
                )
            )
            return

        url = f"http://localhost:{args.port}"
        watch_status = (
            "[bold green]Live Hot-Reload Active[/bold green] (edits in VS Code update in real-time)"
            if watch
            else "[dim]Static[/dim]"
        )
        console.print(
            Panel(
                f"[bold green]Serving 3D Web Preview at:[/bold green] [cyan bold]{url}[/cyan bold]\n"
                f"[dim]Manifest:[/dim] [yellow]{manifest}[/yellow] — {watch_status}\n"
                f"[dim]Press Ctrl+C in terminal to stop server.[/dim]",
                title="[bold blue]debim 3D Live Viewer[/bold blue]",
            )
        )
        serve_viewer(
            html_content,
            port=args.port,
            open_browser=not args.no_browser,
            manifest_path=manifest,
            watch=watch,
        )
    except Exception as e:
        console.print(f"[bold red]Viewer Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_import(args):
    ifc_path = Path(args.ifc_path)
    output = Path(args.output)
    if not ifc_path.exists():
        console.print(f"[bold red]Error:[/bold red] IFC file '{ifc_path}' not found.")
        sys.exit(1)

    console.print(f"[bold green]Importing IFC:[/bold green] {ifc_path} -> [cyan]{output}[/cyan]")
    try:
        from debim.importer import import_ifc_to_manifest
        assets_dir = output.parent / "assets" if output.parent != Path(".") else Path("assets")
        manifest = import_ifc_to_manifest(ifc_path, bake_assets=args.bake_assets, assets_dir=assets_dir)

        import json
        data = json.loads(manifest.model_dump_json(by_alias=True, exclude_none=True))
        with open(output, "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)

        console.print(
            Panel(
                f"[bold green]IFC Successfully Imported to Declarative BIM![/bold green]\n"
                f"[cyan]Output YAML:[/cyan] {output}\n"
                f"[yellow]Elements Extracted:[/yellow] {len(manifest.elements)} elements\n"
                f"[magenta]Asset Baking Enabled:[/magenta] {args.bake_assets}\n"
                f"[dim]Run 'debim qto -m {output}' to calculate quantities & cost.[/dim]",
                title="[bold green]debim IFC Importer[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Import Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_ingest(args):
    file_path = Path(args.file_path)
    if not file_path.exists():
        console.print(f"[bold red]Error:[/bold red] File '{file_path}' not found.")
        sys.exit(1)

    output_dir = Path(args.output_dir) if args.output_dir else None
    console.print(f"[bold green]Ingesting CAD/PDF grid & column coordinates from:[/bold green] {file_path}")

    try:
        out_path = ingest_dxf_file(file_path, output_dir=output_dir)
        console.print(
            Panel(
                f"[bold green]CAD Ingestion & Scaffolding Complete![/bold green]\n"
                f"[bold cyan]Input CAD File:[/bold cyan] {file_path}\n"
                f"[bold cyan]Emitted Manifest:[/bold cyan] {out_path}\n"
                f"[dim]Run 'debim validate {out_path}' or 'debim view {out_path}' to inspect.[/dim]",
                title="[bold green]debim CAD Ingestion Assistant[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Ingestion Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_scan_ingest(args):
    pointcloud_file = Path(args.pointcloud)
    if not pointcloud_file.exists():
        console.print(f"[bold red]Error:[/bold red] Point cloud file '{pointcloud_file}' not found.")
        sys.exit(1)

    out_path = Path(args.output) if getattr(args, "output", None) else Path("project.yaml")
    console.print(f"[bold green]Ingesting 3D point cloud scan geometry from:[/bold green] {pointcloud_file}")

    try:
        from debim.scan.compiler import scan_ingest

        res_file = scan_ingest(pointcloud_file, output_path=out_path)
        manifest_obj = load_manifest(res_file)
        elem_count = len(manifest_obj.elements)
        wall_count = sum(1 for e in manifest_obj.elements if getattr(e, "class_", "") == "IfcWall")
        door_count = sum(len([c for c in getattr(e, "children", []) if getattr(c, "class_", "") == "IfcDoor"]) for e in manifest_obj.elements)
        window_count = sum(len([c for c in getattr(e, "children", []) if getattr(c, "class_", "") == "IfcWindow"]) for e in manifest_obj.elements)

        file_size = res_file.stat().st_size

        console.print(
            Panel(
                f"[bold green]3D Scan Point Cloud to .debim Ingestion Complete![/bold green]\n"
                f"[bold cyan]Input PLY File:[/bold cyan] {pointcloud_file}\n"
                f"[bold cyan]Emitted Manifest:[/bold cyan] {res_file} ({file_size:,} bytes)\n"
                f"[bold cyan]Elements Extracted:[/bold cyan] {elem_count} wall segments\n"
                f"  • Walls: [green]{wall_count}[/green]\n"
                f"  • Doors: [green]{door_count}[/green]\n"
                f"  • Windows: [green]{window_count}[/green]\n"
                f"[dim]Run 'debim validate {res_file}' or 'debim compile -m {res_file}' to render IFC4.[/dim]",
                title="[bold green]debim Point Cloud Scan Assistant[/bold green]",
                style="green",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Scan Ingestion Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_sync_propose(args):
    model_path = resolve_default_manifest_path(args.model)
    if not model_path.exists():
        console.print(f"[bold red]Error:[/bold red] Model file '{model_path}' not found.")
        sys.exit(1)

    scan_path = Path(args.scan)
    if not scan_path.exists():
        console.print(f"[bold red]Error:[/bold red] Scan / deviation file '{scan_path}' not found.")
        sys.exit(1)

    out_patch = Path(args.output) if args.output else Path("patch.json")
    threshold_mm = getattr(args, "threshold", 30.0)

    console.print(
        f"[bold green]Detecting As-built Spatial Discrepancies:[/bold green] {model_path} vs {scan_path} "
        f"[dim](Threshold: {threshold_mm:.1f}mm)[/dim]"
    )

    try:
        from debim.sync import detect_asbuilt_discrepancies, DeviationResult
        import json

        manifest_obj = load_manifest(model_path)
        resolved = resolve_manifest(manifest_obj)

        if scan_path.suffix.lower() == ".json":
            with open(scan_path, "r", encoding="utf-8") as f:
                scan_data = json.load(f)
        elif scan_path.suffix.lower() in (".yaml", ".yml"):
            with open(scan_path, "r", encoding="utf-8") as f:
                scan_data = yaml.safe_load(f)
        else:
            # Point cloud scan file (.ply / .xyz)
            from debim.scan.compiler import compile_scan_to_manifest
            scan_m = compile_scan_to_manifest(scan_path)
            scan_rm = resolve_manifest(scan_m)
            # Build deviation map matching tags or relative geometry
            scan_data = {"deviations": []}
            scan_elem_map = {e.tag: e for e in scan_rm.elements if hasattr(e, "tag")}
            for elem in resolved.elements:
                tag = getattr(elem, "tag", None)
                if tag and tag in scan_elem_map:
                    sc_e = scan_elem_map[tag]
                    m_pos = getattr(sc_e, "start_point", None) or getattr(sc_e, "center", None)
                    if m_pos:
                        scan_data["deviations"].append({"tag": tag, "measured_position": list(m_pos)})

        proposals = detect_asbuilt_discrepancies(
            model_elements=resolved.elements,
            scan_deviations=scan_data,
            threshold_mm=threshold_mm,
        )

        out_patch.parent.mkdir(parents=True, exist_ok=True)
        dump_proposals = [p.model_dump(by_alias=True, exclude_none=True) for p in proposals]
        with open(out_patch, "w", encoding="utf-8") as f:
            json.dump(dump_proposals, f, indent=2, ensure_ascii=False)

        prop_table = Table(
            title=f"As-built Discrepancy Proposals ({len(proposals)} detected)",
            show_header=True,
            header_style="bold cyan",
        )
        prop_table.add_column("Tag", style="bold yellow")
        prop_table.add_column("Class", style="white")
        prop_table.add_column("Field", style="magenta")
        prop_table.add_column("Current", justify="right")
        prop_table.add_column("Proposed", justify="right", style="bold green")
        prop_table.add_column("Deviation (mm)", justify="right", style="bold red")

        for p in proposals:
            prop_table.add_row(
                p.tag,
                p.element_class,
                p.field_name,
                str(p.current_value),
                str(p.proposed_value),
                f"{p.deviation_mm:.1f}",
            )

        console.print(prop_table)

        console.print(
            Panel(
                f"[bold green]Change Proposals Generated Successfully![/bold green]\n"
                f"[bold cyan]Input Model:[/bold cyan] {model_path}\n"
                f"[bold cyan]Input Scan:[/bold cyan] {scan_path}\n"
                f"[bold cyan]Discrepancies Detected:[/bold cyan] {len(proposals)} proposals\n"
                f"[bold cyan]Patch File Saved:[/bold cyan] {out_patch}\n"
                f"[dim]Run 'debim sync apply --model {model_path} --patch {out_patch}' to surgically update .debim file.[/dim]",
                title="[bold green]debim As-built Sync Propose[/bold green]",
                style="green",
            )
        )

    except Exception as e:
        console.print(f"[bold red]Sync Propose Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_sync_apply(args):
    model_path = resolve_default_manifest_path(args.model)
    if not model_path.exists():
        console.print(f"[bold red]Error:[/bold red] Model file '{model_path}' not found.")
        sys.exit(1)

    patch_path = Path(args.patch)
    if not patch_path.exists():
        console.print(f"[bold red]Error:[/bold red] Patch file '{patch_path}' not found.")
        sys.exit(1)

    out_path = Path(args.output) if args.output else model_path

    console.print(
        f"[bold green]Applying As-built Surgical AST Patch:[/bold green] {patch_path} -> [cyan]{out_path}[/cyan]"
    )

    try:
        from debim.sync import apply_asbuilt_patch, ChangeProposal
        import json

        with open(patch_path, "r", encoding="utf-8") as f:
            raw_proposals = json.load(f)

        proposals = [
            p if isinstance(p, ChangeProposal) else ChangeProposal(**p)
            for p in raw_proposals
        ]

        updated_content = apply_asbuilt_patch(
            source_debim_path=model_path,
            proposals=proposals,
            output_path=out_path,
        )

        console.print(
            Panel(
                f"[bold green]As-built AST Patch Applied Successfully![/bold green]\n"
                f"[bold cyan]Source Model:[/bold cyan] {model_path}\n"
                f"[bold cyan]Proposals Applied:[/bold cyan] {len(proposals)} updates\n"
                f"[bold cyan]Updated .debim File:[/bold cyan] {out_path}\n"
                f"[dim]All comments, whitespace, and structural elements remain 100% preserved.[/dim]",
                title="[bold green]debim As-built Sync Apply[/bold green]",
                style="green",
            )
        )

    except Exception as e:
        console.print(f"[bold red]Sync Apply Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_urban_ingest(args):
    bbox_str = getattr(args, "bbox", None)
    geojson_path = getattr(args, "geojson", None)
    osm_file = getattr(args, "from_file", None) or getattr(args, "osm_file", None)
    output_path = Path(args.output) if getattr(args, "output", None) else Path("urban_project.debim")
    epsg = getattr(args, "crs", 32647)

    if not bbox_str and not geojson_path and not osm_file:
        console.print("[bold red]Error:[/bold red] Must specify at least one input source: --bbox, --geojson, or --from-file.")
        sys.exit(1)

    console.print(f"[bold green]Ingesting Open GIS / OSM urban data to .debim manifest:[/bold green] -> [cyan]{output_path}[/cyan]")

    try:
        from debim.civil.gis_ingester import parse_bbox_string, ingest_gis_to_debim

        bbox_tuple = parse_bbox_string(bbox_str) if bbox_str else None

        out_file = ingest_gis_to_debim(
            bbox=bbox_tuple,
            geojson_path=geojson_path,
            osm_file_path=osm_file,
            output_path=output_path,
            crs_epsg=epsg,
        )

        manifest_obj = load_manifest(out_file)
        elem_count = len(manifest_obj.elements)
        road_count = sum(1 for e in manifest_obj.elements if getattr(e, "class_", "") == "IfcRoad")
        drain_count = sum(1 for e in manifest_obj.elements if getattr(e, "class_", "") == "IfcDistributionFlowElement")
        bldg_count = sum(1 for e in manifest_obj.elements if getattr(e, "class_", "") in ("IfcBuildingElementProxy", "IfcBuilding"))

        file_size = out_file.stat().st_size

        console.print(
            Panel(
                f"[bold green]Open GIS to .debim Urban Ingestion Complete![/bold green]\n"
                f"[bold cyan]Emitted Manifest:[/bold cyan] {out_file} ({file_size:,} bytes)\n"
                f"[bold cyan]Local CRS Projection:[/bold cyan] EPSG:{epsg} (UTM)\n"
                f"[bold cyan]Elements Extracted:[/bold cyan] {elem_count} urban elements\n"
                f"  • Buildings: [green]{bldg_count}[/green]\n"
                f"  • Roads: [green]{road_count}[/green]\n"
                f"  • Waterways / Drainage: [green]{drain_count}[/green]\n"
                f"[dim]Run 'debim validate {out_file}' or 'debim boq -m {out_file}' to evaluate quantities.[/dim]",
                title="[bold green]debim Urban GIS Ingest Engine[/bold green]",
                style="green",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Urban GIS Ingestion Error:[/bold red]\n{e}")
        sys.exit(1)


def _resolve_target_manifest(target_str: str) -> ProjectManifest:
    resolved = resolve_default_manifest_path(target_str)
    if resolved.exists() and resolved.is_file():
        return load_manifest(resolved)

    import subprocess
    if ":" in target_str:
        rev, rel_path = target_str.split(":", 1)
    else:
        rev = target_str
        rel_path = "project.yaml"

    try:
        res = subprocess.run(
            ["git", "show", f"{rev}:{rel_path}"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = yaml.safe_load(res.stdout)
        return ProjectManifest.model_validate(data)
    except Exception as e:
        raise ValueError(f"Could not load manifest from '{target_str}': {e}")


def cmd_diff_view(args):
    scan_file = getattr(args, "scan", None)
    if not scan_file:
        console.print("[bold red]Error:[/bold red] Missing --scan parameter for heatmap view.")
        sys.exit(1)

    scan_path = Path(scan_file)
    if not scan_path.exists():
        console.print(f"[bold red]Error:[/bold red] Scan file '{scan_path}' not found.")
        sys.exit(1)

    manifest_target = getattr(args, "model", None) or "project.yaml"
    model_path = resolve_default_manifest_path(manifest_target)
    if not model_path.exists():
        console.print(f"[bold red]Error:[/bold red] Model file '{model_path}' not found.")
        sys.exit(1)

    out_html = Path(args.output) if getattr(args, "output", None) else Path("heatmap.html")
    tolerance_mm = float(getattr(args, "tolerance", 10.0))

    console.print(
        f"[bold green]Generating Standalone 3D Heatmap Viewer:[/bold green] {scan_path} vs {model_path} "
        f"[dim](Tolerance: ±{tolerance_mm:.1f}mm)[/dim] -> [cyan]{out_html}[/cyan]"
    )

    try:
        from debim.diff.aligner import icp_fine_align
        from debim.diff.distance import calculate_element_deviations, compute_point_to_mesh_distance, get_element_mesh
        from debim.diff.heatmap import generate_deviation_heatmap
        from debim.diff.viewer_html import generate_heatmap_html
        from debim.scan.calibrator import load_ply, save_ply
        import numpy as np

        pts, _ = load_ply(scan_path)
        manifest_obj = load_manifest(model_path)
        resolved = resolve_manifest(manifest_obj)

        # 1. Extract surface points from model for ICP fine alignment
        model_surface_pts_list = []
        for elem in resolved.elements:
            verts, faces = get_element_mesh(elem)
            if verts.shape[0] > 0 and faces.shape[0] > 0:
                tri_a = verts[faces[:, 0]]
                tri_b = verts[faces[:, 1]]
                tri_c = verts[faces[:, 2]]
                centroids = (tri_a + tri_b + tri_c) / 3.0
                model_surface_pts_list.append(centroids)

        if model_surface_pts_list:
            model_surface_pts = np.vstack(model_surface_pts_list)
        else:
            model_surface_pts = np.zeros((1, 3), dtype=np.float64)

        # ICP Fine Alignment
        aligned_pts, T_matrix, icp_rmse = icp_fine_align(pts, model_surface_pts)

        # 2. Compute signed point-to-mesh deviations
        all_verts = []
        all_faces = []
        v_offset = 0
        for elem in resolved.elements:
            verts, faces = get_element_mesh(elem)
            if verts.shape[0] > 0 and faces.shape[0] > 0:
                all_verts.append(verts)
                all_faces.append(faces + v_offset)
                v_offset += verts.shape[0]

        if all_verts:
            cat_verts = np.vstack(all_verts)
            cat_faces = np.vstack(all_faces)
            dists, closest_pts = compute_point_to_mesh_distance(aligned_pts, cat_verts, cat_faces)

            # Determine signed deviation (+dev: protrusion, -dev: recess)
            vec_diff = aligned_pts - closest_pts
            # Simple sign heuristic based on distance vector direction relative to origin/centroid
            sign_dir = np.sign(np.sum(vec_diff * closest_pts, axis=1))
            sign_dir[sign_dir == 0] = 1.0
            signed_devs_mm = dists * sign_dir * 1000.0
        else:
            signed_devs_mm = np.zeros(aligned_pts.shape[0], dtype=np.float64)

        # 3. Generate heatmap result & export colorized PLY
        heatmap_res = generate_deviation_heatmap(aligned_pts, signed_devs_mm, tolerance_mm=tolerance_mm)
        colored_ply_path = out_html.parent / "colored_deviation.ply"
        heatmap_res.export_ply(colored_ply_path, binary=True)

        # 4. Generate 3D HTML heatmap viewer
        html_str = generate_heatmap_html(resolved, aligned_pts, signed_devs_mm, tolerance_mm=tolerance_mm)
        out_html.parent.mkdir(parents=True, exist_ok=True)
        out_html.write_text(html_str, encoding="utf-8")
        file_size = out_html.stat().st_size

        console.print(
            Panel(
                f"[bold green]3D Heatmap Viewer & ICP Alignment Complete![/bold green]\n"
                f"[bold cyan]Input Scan:[/bold cyan] {scan_path} ({len(pts):,} points)\n"
                f"[bold cyan]ICP Registration RMSE:[/bold cyan] {icp_rmse:.4f} m\n"
                f"[bold cyan]Tolerance Threshold:[/bold cyan] ±{tolerance_mm:.1f} mm\n"
                f"[bold cyan]Tolerance Pass Rate:[/bold cyan] [bold green]{heatmap_res.pass_percentage:.1f}%[/bold green]\n"
                f"[bold cyan]Colorized PLY Emitted:[/bold cyan] {colored_ply_path}\n"
                f"[bold cyan]HTML Viewer Emitted:[/bold cyan] {out_html} ({file_size:,} bytes)\n"
                f"[dim]Includes Interactive WebGL Viewer, Tolerance Slider & Compliance Dashboard.[/dim]",
                title="[bold green]debim 3D Heatmap Viewer Generator[/bold green]",
                style="green",
            )
        )

    except Exception as e:
        console.print(f"[bold red]Heatmap Viewer Generation Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_diff_calculate(args):
    scan_file = getattr(args, "scan", None)
    if not scan_file and getattr(args, "target_b", None):
        scan_file = args.target_b
    if not scan_file:
        console.print("[bold red]Error:[/bold red] Missing --scan parameter for distance calculation.")
        sys.exit(1)

    scan_path = Path(scan_file)
    if not scan_path.exists():
        console.print(f"[bold red]Error:[/bold red] Scan file '{scan_path}' not found.")
        sys.exit(1)

    manifest_target = getattr(args, "model", None) or "project.yaml"
    model_path = resolve_default_manifest_path(manifest_target)
    if not model_path.exists():
        console.print(f"[bold red]Error:[/bold red] Model file '{model_path}' not found.")
        sys.exit(1)

    out_json = Path(args.output) if getattr(args, "output", None) else Path("deviations.json")

    console.print(
        f"[bold green]Calculating Point-to-Mesh Geometric Deviations:[/bold green] {scan_path} vs {model_path} -> [cyan]{out_json}[/cyan]"
    )

    try:
        from debim.diff.distance import calculate_element_deviations
        from debim.scan.calibrator import load_ply
        import json

        pts, _ = load_ply(scan_path)
        manifest_obj = load_manifest(model_path)
        resolved = resolve_manifest(manifest_obj)

        dev_res = calculate_element_deviations(
            scan_points=pts,
            elements=resolved.elements,
        )

        out_json.parent.mkdir(parents=True, exist_ok=True)
        dump_data = dev_res.model_dump(by_alias=True, exclude_none=True)
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(dump_data, f, indent=2, ensure_ascii=False)

        dev_table = Table(
            title=f"Element Geometric Deviations ({len(dev_res.deviations)} evaluated)",
            show_header=True,
            header_style="bold cyan",
        )
        dev_table.add_column("Tag", style="bold yellow")
        dev_table.add_column("Points", justify="right", style="cyan")
        dev_table.add_column("Signed Dev (mm)", justify="right", style="bold green")
        dev_table.add_column("Abs Error (mm)", justify="right", style="bold yellow")
        dev_table.add_column("RMS Error (mm)", justify="right", style="magenta")
        dev_table.add_column("Max Error (mm)", justify="right", style="bold red")

        for d in dev_res.deviations:
            dev_table.add_row(
                d.tag,
                str(d.point_count or 0),
                f"{d.signed_deviation_mm or 0.0:.2f}",
                f"{d.absolute_error_mm or 0.0:.2f}",
                f"{d.rms_error_mm or 0.0:.2f}",
                f"{d.max_error_mm or 0.0:.2f}",
            )

        console.print(dev_table)

        console.print(
            Panel(
                f"[bold green]Geometric Point-to-Mesh Distance Calculation Complete![/bold green]\n"
                f"[bold cyan]Input Point Cloud Scan:[/bold cyan] {scan_path} ({len(pts):,} points)\n"
                f"[bold cyan]As-Planned Model:[/bold cyan] {model_path} ({len(resolved.elements)} elements)\n"
                f"[bold cyan]Deviations Output JSON:[/bold cyan] {out_json}\n"
                f"[dim]Run 'debim sync propose --model {model_path} --scan {out_json}' to derive AST patch proposals.[/dim]",
                title="[bold green]debim Point-to-Mesh Distance Engine[/bold green]",
                style="green",
            )
        )

    except Exception as e:
        console.print(f"[bold red]Distance Calculation Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_diff(args):
    if getattr(args, "target_a", None) == "view":
        return cmd_diff_view(args)

    if getattr(args, "target_a", None) == "calculate" or (getattr(args, "scan", None) is not None and getattr(args, "target_a", None) != "view"):
        return cmd_diff_calculate(args)

    if not getattr(args, "target_a", None) or not getattr(args, "target_b", None):
        console.print(
            "[bold red]Error:[/bold red] Revision diff requires two targets (e.g. 'debim diff target_a target_b') "
            "or distance calculation flag (e.g. 'debim diff calculate --scan <file.ply>')."
        )
        sys.exit(1)

    prices = Path(args.prices)
    try:
        manifest_a = _resolve_target_manifest(args.target_a)
    except Exception as e:
        console.print(f"[bold red]Error loading target A ({args.target_a}):[/bold red]\n{e}")
        sys.exit(1)

    try:
        manifest_b = _resolve_target_manifest(args.target_b)
    except Exception as e:
        console.print(f"[bold red]Error loading target B ({args.target_b}):[/bold red]\n{e}")
        sys.exit(1)

    console.print(f"[bold cyan]Comparing BIM Revisions:[/bold cyan] [yellow]{args.target_a}[/yellow] ➔ [green]{args.target_b}[/green]\n")

    qto_a = calculate_qto(manifest_a)
    qto_b = calculate_qto(manifest_b)

    cost_a = None
    cost_b = None
    if prices.exists():
        try:
            catalog = load_price_catalog(prices)
            cost_a = estimate_cost(qto_a, catalog, manifest_a)
            cost_b = estimate_cost(qto_b, catalog, manifest_b)
        except Exception:
            pass

    elems_a = {e.tag: e for e in manifest_a.elements}
    elems_b = {e.tag: e for e in manifest_b.elements}

    all_tags = sorted(list(set(elems_a.keys()) | set(elems_b.keys())))

    elem_table = Table(
        title="Element Changes Breakdown",
        show_header=True,
        header_style="bold cyan",
    )
    elem_table.add_column("Tag", style="bold yellow")
    elem_table.add_column("Class", style="white")
    elem_table.add_column("Change", justify="center")
    elem_table.add_column("Details", style="dim")

    added_count = 0
    removed_count = 0
    modified_count = 0

    for tag in all_tags:
        if tag in elems_b and tag not in elems_a:
            elem = elems_b[tag]
            elem_table.add_row(tag, elem.class_, "[bold green]+ Added[/bold green]", "New element introduced")
            added_count += 1
        elif tag in elems_a and tag not in elems_b:
            elem = elems_a[tag]
            elem_table.add_row(tag, elem.class_, "[bold red]- Removed[/bold red]", "Element deleted")
            removed_count += 1
        else:
            elem_a = elems_a[tag]
            elem_b = elems_b[tag]
            if elem_a.model_dump() != elem_b.model_dump():
                elem_table.add_row(tag, elem_b.class_, "[bold yellow]~ Modified[/bold yellow]", "Properties/geometry updated")
                modified_count += 1

    console.print(elem_table)

    def fmt_delta(val: float, unit: str = "", currency: str = "") -> str:
        prefix = f"{currency} " if currency else ""
        suffix = f" {unit}" if unit else ""
        if val > 1e-6:
            return f"[bold green]+{prefix}{val:,.3f}{suffix}[/bold green]"
        elif val < -1e-6:
            return f"[bold red]{prefix}{val:,.3f}{suffix}[/bold red]"
        else:
            return f"[dim]0.000{suffix}[/dim]"

    def fmt_cost_delta(val: float, currency: str = "THB") -> str:
        if val > 1e-2:
            return f"[bold green]+{val:,.2f} {currency}[/bold green]"
        elif val < -1e-2:
            return f"[bold red]{val:,.2f} {currency}[/bold red]"
        else:
            return f"[dim]0.00 {currency}[/dim]"

    d_conc = qto_b.total_concrete_volume - qto_a.total_concrete_volume
    d_form = qto_b.total_formwork_area - qto_a.total_formwork_area
    d_rebar = qto_b.total_rebar_weight - qto_a.total_rebar_weight

    qto_delta_table = Table(title="Quantity Take-Off (QTO) Deltas", show_header=True, header_style="bold cyan")
    qto_delta_table.add_column("Metric", style="bold yellow")
    qto_delta_table.add_column("Revision A", justify="right")
    qto_delta_table.add_column("Revision B", justify="right")
    qto_delta_table.add_column("Delta (Δ)", justify="right")

    qto_delta_table.add_row("Concrete Volume (m3)", f"{qto_a.total_concrete_volume:.3f}", f"{qto_b.total_concrete_volume:.3f}", fmt_delta(d_conc, "m3"))
    qto_delta_table.add_row("Formwork Area (m2)", f"{qto_a.total_formwork_area:.3f}", f"{qto_b.total_formwork_area:.3f}", fmt_delta(d_form, "m2"))
    qto_delta_table.add_row("Rebar Weight (kg)", f"{qto_a.total_rebar_weight:.3f}", f"{qto_b.total_rebar_weight:.3f}", fmt_delta(d_rebar, "kg"))

    console.print(qto_delta_table)

    if cost_a and cost_b:
        d_mat = cost_b.total_material_cost - cost_a.total_material_cost
        d_lab = cost_b.total_labor_cost - cost_a.total_labor_cost
        d_tot = cost_b.grand_total - cost_a.grand_total
        curr = cost_b.currency

        cost_delta_table = Table(title=f"Cost Variance Breakdown ({curr})", show_header=True, header_style="bold cyan")
        cost_delta_table.add_column("Cost Component", style="bold yellow")
        cost_delta_table.add_column("Revision A", justify="right")
        cost_delta_table.add_column("Revision B", justify="right")
        cost_delta_table.add_column("Variance (Δ)", justify="right")

        cost_delta_table.add_row("Material Cost", f"{cost_a.total_material_cost:,.2f}", f"{cost_b.total_material_cost:,.2f}", fmt_cost_delta(d_mat, curr))
        cost_delta_table.add_row("Labor Cost", f"{cost_a.total_labor_cost:,.2f}", f"{cost_b.total_labor_cost:,.2f}", fmt_cost_delta(d_lab, curr))
        cost_delta_table.add_row("Total Amount", f"{cost_a.grand_total:,.2f}", f"{cost_b.grand_total:,.2f}", fmt_cost_delta(d_tot, curr))

        console.print(cost_delta_table)

    summary_msg = (
        f"[bold yellow]Elements Changed:[/bold yellow] [green]+{added_count} Added[/green] | "
        f"[red]-{removed_count} Removed[/red] | [yellow]~{modified_count} Modified[/yellow]\n"
        f"[bold cyan]Net QTO Deltas:[/bold cyan] Δ Concrete: {d_conc:+.3f} m3, Δ Formwork: {d_form:+.3f} m2, Δ Rebar: {d_rebar:+.3f} kg"
    )
    if cost_a and cost_b:
        summary_msg += f"\n[bold green]Net Budget Variance:[/bold green] {cost_b.grand_total - cost_a.grand_total:+,.2f} {cost_b.currency}"

    console.print(Panel(summary_msg, title="[bold green]Diff Summary[/bold green]"))


def cmd_scaffold_element(args):
    class_name = args.class_name
    if not class_name.startswith("Ifc"):
        class_name = f"Ifc{class_name[0].upper()}{class_name[1:]}"

    dry_run = getattr(args, "dry_run", True)
    output_dir = Path(args.output_dir) if args.output_dir else None

    console.print(
        Panel(
            f"[bold cyan]debim Element Scaffolder[/bold cyan]\n"
            f"[bold yellow]Element Class:[/bold yellow] {class_name}\n"
            f"[bold yellow]Placement Type:[/bold yellow] {args.placement_type}\n"
            f"[bold yellow]Default Layer:[/bold yellow] {args.layer or 'derived'}\n"
            f"[bold yellow]Dry Run Mode:[/bold yellow] {dry_run}",
            title="[bold green]scaffold element[/bold green]",
        )
    )

    artifacts = scaffold_element(
        class_name=class_name,
        placement_type=args.placement_type,
        layer=args.layer,
        dry_run=dry_run,
        output_dir=output_dir,
    )

    if dry_run:
        console.print("[bold magenta]=== 1. Generated Pydantic v2 Model (for schema.py) ===[/bold magenta]")
        console.print(artifacts["schema_code"])

        console.print("\n[bold magenta]=== 2. Generated Resolver Logic (for resolver.py) ===[/bold magenta]")
        console.print(artifacts["resolver_code"])

        console.print("\n[bold magenta]=== 3. Generated QTO Formula (for qto.py) ===[/bold magenta]")
        console.print(artifacts["qto_code"])

        console.print("\n[bold magenta]=== 4. Generated Pytest Skeleton ===[/bold magenta]")
        console.print(artifacts["test_code"])

        console.print(
            Panel(
                "[bold green]Dry-run complete![/bold green] Pass [cyan]--no-dry-run -o <output_dir>[/cyan] to write files to disk.",
                style="green",
            )
        )
    else:
        if output_dir:
            console.print(
                Panel(
                    f"[bold green]Scaffold artifacts successfully written to:[/bold green] [cyan]{output_dir}[/cyan]",
                    style="green",
                )
            )
        else:
            console.print("[bold red]Error:[/bold red] --no-dry-run requires --output-dir (-o) specified.")
            sys.exit(1)


def cmd_draw_batch_pdf(args):
    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    manifest = resolve_default_manifest_path(manifest_target)
    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    out_pdf = Path(args.batch_pdf) if getattr(args, "batch_pdf", None) else (
        Path(args.output) if getattr(args, "output", None) else Path("dist/blueprints.pdf")
    )

    layout_str = (getattr(args, "layout", None) or "A3").upper().strip()
    scale_str = str(getattr(args, "scale", None) or "1:100").strip()
    sheets_dir = getattr(args, "sheets", None)

    console.print(
        f"[bold green]Plotting Multi-Sheet Blueprint Package to PDF:[/bold green] {manifest} -> [cyan]{out_pdf}[/cyan]\n"
        f"[dim](Layout: {layout_str}, Scale: {scale_str}, Custom Sheets: {sheets_dir or 'Auto-Generated Complete Set'})[/dim]"
    )

    try:
        from debim.draw import export_batch_pdf, generate_default_sheet_configs

        out_path = export_batch_pdf(
            manifest_or_resolved=manifest,
            output_path=out_pdf,
            sheets_dir_or_configs=sheets_dir,
            paper_size=layout_str,
            scale=scale_str,
        )

        file_size = out_path.stat().st_size
        manifest_obj = load_manifest(manifest)
        proj = manifest_obj.project
        eng_info = f"{proj.engineer_name} ({proj.engineer_license})" if proj.engineer_name else "N/A"
        arch_info = f"{proj.architect_name} ({proj.architect_license})" if proj.architect_name else "debim Engine"

        configs = generate_default_sheet_configs(manifest, paper_size=layout_str, scale=scale_str)
        sheet_count = len(configs)

        console.print(
            Panel(
                f"[bold green]Multi-Sheet Blueprint Batch PDF Plotting Complete![/bold green]\n"
                f"[bold cyan]Output PDF File:[/bold cyan] {out_path} ({file_size:,} bytes)\n"
                f"[bold cyan]Total Sheets Plotted:[/bold cyan] {sheet_count} pages\n"
                f"[bold cyan]Paper Space Layout:[/bold cyan] {layout_str} Landscape\n"
                f"[bold cyan]Plot Scale:[/bold cyan] {scale_str}\n"
                f"[bold cyan]Project Title:[/bold cyan] {proj.name}\n"
                f"[bold cyan]Lead Architect:[/bold cyan] {arch_info}\n"
                f"[bold cyan]Structural Engineer:[/bold cyan] {eng_info}\n"
                f"[bold green]PdfCraft Hand-off Ready:[/bold green] Vector SVG layout with digital signature & stamp area\n"
                f"[dim]Includes Cover & Sheet Index, Floor Plans, Roof Plan, Beam Layouts, Elevations, Sections, Schedules, RC Details & MEP Diagrams.[/dim]",
                title="[bold green]debim Blueprint Batch Plotter Engine[/bold green]",
                style="green",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Batch PDF Plotting Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_draw_view(args):
    manifest = _resolve_manifest(args)
    output = Path(getattr(args, "output", None) or "dist/viewer_2d.html")
    sheets_val = getattr(args, "sheets", None)
    sheets = Path(sheets_val) if sheets_val else None

    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    console.print(
        f"[bold green]Generating 2D Blueprint HTML Viewer:[/bold green] {manifest} -> [cyan]{output}[/cyan]"
    )
    try:
        from debim.draw import export_2d_viewer

        out_path = export_2d_viewer(
            manifest_or_resolved=manifest,
            output_path=output,
            sheets_dir_or_configs=sheets,
            scale=getattr(args, "scale", None),
        )

        file_size = out_path.stat().st_size
        console.print(
            Panel(
                f"[bold green]2D Blueprint Viewer Export Successful![/bold green]\n"
                f"[bold cyan]Output HTML File:[/bold cyan] {out_path}\n"
                f"[bold cyan]File Size:[/bold cyan] {file_size:,} bytes\n"
                f"[dim]Open in web browser for interactive 2D sheet inspection, pan-zoom & ruler measuring.[/dim]",
                title="[bold green]debim 2D Viewer Engine[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]2D Viewer Export Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_draw_export_dxf(args):
    manifest = _resolve_manifest(args)
    output = Path(getattr(args, "output", None) or "dist/plan.dxf")

    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    console.print(
        f"[bold green]Exporting 2D CAD DXF:[/bold green] {manifest} -> [cyan]{output}[/cyan]"
    )
    try:
        from debim.draw import export_2d_dxf

        manifest_obj = load_manifest(manifest)
        out_path = export_2d_dxf(
            manifest_or_resolved=manifest_obj,
            output_path=output,
            storey_id=args.storey,
            cut_offset_z=args.cut_offset_z,
            units=args.units,
        )

        import ezdxf
        dxf_doc = ezdxf.readfile(out_path)
        entity_count = len(list(dxf_doc.modelspace()))
        layer_names = [layer.dxf.name for layer in dxf_doc.layers]

        console.print(
            Panel(
                f"[bold green]2D AutoCAD DXF Export Successful![/bold green]\n"
                f"[bold cyan]Output File:[/bold cyan] {out_path}\n"
                f"[bold cyan]Entities Exported:[/bold cyan] {entity_count}\n"
                f"[bold cyan]CAD Units:[/bold cyan] {args.units.upper()} ($INSUNITS={dxf_doc.header.get('$INSUNITS', 4)})\n"
                f"[bold cyan]Exported Layers:[/bold cyan] {', '.join(layer_names)}",
                title="[bold green]debim 2D DXF Exporter Engine[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]DXF Export Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_export(args):
    manifest = _resolve_manifest(args)
    fmt = (args.format or "dxf").lower()
    out_path = Path(args.output) if args.output else Path(f"dist/drawing.{fmt}")

    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    console.print(f"[bold green]Exporting 2D CAD ({fmt.upper()}):[/bold green] {manifest} -> [cyan]{out_path}[/cyan]")
    try:
        if fmt == "dxf":
            from debim.cad2d import export_cad_dxf
            res_path = export_cad_dxf(
                manifest_or_resolved=manifest,
                output_path=out_path,
                storey_id=args.storey,
                drawing_type=args.type,
                units=args.units,
            )
        elif fmt == "png":
            from debim.draw.png_export import export_cad_png
            res_path = export_cad_png(
                manifest_or_resolved=manifest,
                output_path=out_path,
                storey_id=args.storey,
                drawing_type=args.type,
                width=getattr(args, "width", 1600),
                height=getattr(args, "height", 1200),
            )
        else:
            from debim.cad2d import export_cad_svg
            res_path = export_cad_svg(
                manifest_or_resolved=manifest,
                output_path=out_path,
                storey_id=args.storey,
                drawing_type=args.type,
            )

        console.print(
            Panel(
                f"[bold green]2D Multi-Discipline CAD Export Successful![/bold green]\n"
                f"[bold cyan]Output File:[/bold cyan] {res_path}\n"
                f"[bold cyan]Format:[/bold cyan] {fmt.upper()}",
                title="[bold green]debim CAD Exporter[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]CAD Export Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_draw_generate_vqa(args):
    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    manifest = Path(manifest_target) if manifest_target else None
    output = Path(getattr(args, "output", None) or "dist/vqa_dataset.json")
    image_dir = Path(args.image_dir)

    console.print(f"[bold green]Generating VQA MCQ Dataset:[/bold green] -> [cyan]{output}[/cyan]")
    try:
        if str(Path.cwd()) not in sys.path:
            sys.path.insert(0, str(Path.cwd()))
        from tools.generate_vqa_dataset import generate_vqa_dataset

        ds_data = generate_vqa_dataset(
            manifest_path=manifest,
            output_dataset_path=output,
            output_image_dir=image_dir,
            seed=args.seed,
        )

        q_count = ds_data.get("question_count", 0)
        cat_counts = ds_data.get("category_counts", {})
        cat_summary = ", ".join([f"{k}: {v}" for k, v in cat_counts.items()])

        console.print(
            Panel(
                f"[bold green]VQA Dataset Generation Successful![/bold green]\n"
                f"[bold cyan]Dataset Path:[/bold cyan] {output}\n"
                f"[bold cyan]Total Questions:[/bold cyan] {q_count}\n"
                f"[bold cyan]Category Breakdown:[/bold cyan] {cat_summary}\n"
                f"[bold cyan]Image Asset Path:[/bold cyan] {ds_data.get('image_path', '')}",
                title="[bold green]debim VQA Dataset Generator[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]VQA Dataset Generation Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_draw_benchmark_vqa(args):
    dataset = Path(args.dataset)
    output = Path(args.output)
    markdown_output = Path(args.markdown_output)

    console.print(f"[bold green]Running VQA Cognitive Benchmark:[/bold green] [yellow]{dataset}[/yellow]")
    try:
        if str(Path.cwd()) not in sys.path:
            sys.path.insert(0, str(Path.cwd()))
        from tools.benchmark_vqa_gemini import run_vqa_benchmark

        report = run_vqa_benchmark(
            dataset_path=dataset,
            api_key=args.api_key,
            model_name=args.model,
            mock_eval=args.mock_eval,
            rpm=args.rpm,
            tpm=args.tpm,
            thinking_budget=args.thinking_budget,
            output_report_path=output,
            output_markdown_path=markdown_output,
        )

        cat_str = ", ".join([f"{k}: {v:.1f}%" for k, v in report.category_accuracy.items()])

        console.print(
            Panel(
                f"[bold green]VQA Cognitive Benchmark Complete![/bold green]\n"
                f"[bold cyan]AI Model:[/bold cyan] {report.model_name}\n"
                f"[bold cyan]Overall Accuracy:[/bold cyan] [bold green]{report.overall_accuracy_pct:.2f}%[/bold green] ({report.correct_count}/{report.total_questions})\n"
                f"[bold cyan]Category Accuracy:[/bold cyan] {cat_str}\n"
                f"[bold cyan]Diagnostic Failure Cases:[/bold cyan] {len(report.diagnostic_failures)}\n"
                f"[bold cyan]JSON Report:[/bold cyan] {output}\n"
                f"[bold cyan]Markdown Report:[/bold cyan] {markdown_output}",
                title="[bold green]debim VQA Cognitive Benchmark Engine[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]VQA Benchmark Execution Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_frame(args):
    """Generate radial or orthogonal grid framing for roof/floor slabs."""
    import yaml
    from debim.framing_gen import apply_framing_to_manifest

    manifest_path = _resolve_manifest(args)
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    updated, counts = apply_framing_to_manifest(
        data,
        target=args.target,
        floor_mode=args.floor_mode,
        roof_mode=args.roof_mode,
        floor_tag=args.floor_tag,
        roof_tag=args.roof_tag,
        material_id=args.material,
        spacing=args.spacing,
        width=args.width,
        depth=args.depth,
    )
    out_path = Path(args.output) if args.output else manifest_path
    out_path.write_text(
        yaml.safe_dump(updated, allow_unicode=True, sort_keys=False, default_flow_style=None),
        encoding="utf-8",
    )
    print(f"Generated framing -> {out_path} (roof={counts['roof']}, floor={counts['floor']})")


def cmd_spec_build(args):
    manifest = _resolve_manifest(args)
    specs = Path(args.specs) if args.specs else None
    output = Path(args.output)

    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    console.print(f"[bold blue]Compiling Specification Book for:[/bold blue] {manifest}")
    if specs:
        console.print(f"[bold blue]Using Specs Path:[/bold blue] {specs}")

    try:
        from debim.spec.builder import build_specification_book

        book = build_specification_book(
            project_manifest=manifest,
            spec_manifest=specs,
            title=args.title,
        )

        saved_path = book.save(output_path=output, format=args.format)
        file_size = saved_path.stat().st_size

        table = Table(
            title="Specification Book Summary",
            show_header=True,
            header_style="bold cyan",
        )
        table.add_column("MasterFormat Division", style="bold yellow")
        table.add_column("Division Title", style="white")
        table.add_column("Specs Count", justify="right", style="green")

        for div_code, div_data in book.divisions.items():
            table.add_row(
                f"Division {div_code}",
                div_data["title"],
                str(len(div_data["specs"])),
            )

        console.print(table)

        summary_text = (
            f"[bold cyan]Project Name:[/bold cyan] {book.project_name} ({book.project_id})\n"
            f"[bold cyan]Active Specifications Included:[/bold cyan] {len(book.included_specs)} (zero unreferenced bloat)\n"
            f"[bold cyan]MasterFormat Divisions Covered:[/bold cyan] {len(book.divisions)}\n"
            f"[bold green]Output Specification Book:[/bold green] [cyan]{saved_path}[/cyan] ({file_size:,} bytes)"
        )
        console.print(
            Panel(
                summary_text,
                title="[bold green]debim Spec Book Build Complete[/bold green]",
                style="green",
            )
        )

    except SystemExit:
        raise
    except Exception as e:
        console.print(f"[bold red]Specification Book Build Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_spec_to_word(args):
    input_file = Path(args.input_file)
    if not input_file.exists():
        console.print(f"[bold red]Error:[/bold red] Input file '{input_file}' not found.")
        sys.exit(1)

    out_p = Path(args.output) if args.output else input_file.with_suffix(".docx")
    console.print(f"[bold blue]Converting specification book to MS Word:[/bold blue] {input_file} -> {out_p}")

    try:
        from debim.spec.docx_exporter import markdown_to_docx

        md_content = input_file.read_text(encoding="utf-8")
        saved_path = markdown_to_docx(md_content, out_p, title=args.title, font_name=args.font)
        file_size = saved_path.stat().st_size

        console.print(
            Panel(
                f"[bold green]MS Word Document Exported Successfully![/bold green]\n"
                f"[bold cyan]Input File:[/bold cyan] {input_file}\n"
                f"[bold cyan]Output File:[/bold cyan] [cyan]{saved_path}[/cyan] ({file_size:,} bytes)\n"
                f"[bold cyan]Font Family:[/bold cyan] {args.font}",
                title="[bold green]debim Spec Word Export[/bold green]",
                style="green",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Word Conversion Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_spec_audit(args):
    manifest = _resolve_manifest(args)
    specs = Path(args.specs) if args.specs else None

    if not manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest}' not found.")
        sys.exit(1)

    console.print(f"[bold blue]Auditing Specifications for:[/bold blue] {manifest}")
    if specs:
        console.print(f"[bold blue]Using Specs Path:[/bold blue] {specs}")

    try:
        from debim.spec import audit_project_specs, load_spec_manifest

        specs_manifest_obj = load_spec_manifest(specs) if specs else None
        res = audit_project_specs(manifest, specs_manifest_obj)

        table = Table(
            title="Material Specification Discrepancy Audit",
            show_header=True,
            header_style="bold cyan",
        )
        table.add_column("Material / Spec ID", style="bold white")
        table.add_column("Status", justify="center")
        table.add_column("Referenced Element Tags", style="dim")

        for mat_id in res.missing_specs:
            tags = ", ".join(res.element_material_map.get(mat_id, [])) or "(manifest declared)"
            table.add_row(
                mat_id,
                "[bold red]MISSING SPEC[/bold red]",
                tags,
            )

        for spec_id in res.unused_specs:
            table.add_row(
                spec_id,
                "[bold yellow]UNUSED / REDUNDANT[/bold yellow]",
                "(none)",
            )

        compliant_specs = set(res.referenced_materials).intersection(set(res.spec_ids))
        for mat_id in sorted(compliant_specs):
            tags = ", ".join(res.element_material_map.get(mat_id, [])) or "(manifest declared)"
            table.add_row(
                mat_id,
                "[bold green]MATCHED / OK[/bold green]",
                tags,
            )

        console.print(table)

        summary_text = (
            f"[bold]Referenced Materials:[/bold] {len(res.referenced_materials)}\n"
            f"[bold]Specification Packages:[/bold] {len(res.spec_ids)}\n"
            f"[bold red]Missing Specs:[/bold red] {len(res.missing_specs)}\n"
            f"[bold yellow]Unused / Redundant Specs:[/bold yellow] {len(res.unused_specs)}\n"
            f"[bold green]Compliant Specs:[/bold green] {len(compliant_specs)}"
        )

        title_style = "bold green" if res.is_compliant else "bold red"
        status_label = "COMPLIANT PASS" if res.is_compliant else "DISCREPANCIES DETECTED"
        console.print(
            Panel(
                summary_text,
                title=f"[{title_style}]Audit Summary: {status_label}[/{title_style}]",
            )
        )

        if args.strict and not res.is_compliant:
            sys.exit(1)

    except SystemExit:
        raise
    except Exception as e:
        console.print(f"[bold red]Specification Audit Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_progress_sync(args):
    schedule_target = getattr(args, "schedule", None) or getattr(args, "positional_schedule", None) or "schedule.yaml"
    schedule_path = Path(schedule_target)
    if not schedule_path.exists():
        console.print(f"[bold red]Error:[/bold red] Schedule file '{schedule_path}' not found.")
        sys.exit(1)

    scan_path = Path(args.scan)
    if not scan_path.exists():
        console.print(f"[bold red]Error:[/bold red] Scan file '{scan_path}' not found.")
        sys.exit(1)

    scan_date = args.date
    out_path = Path(args.output) if getattr(args, "output", None) else schedule_path
    model_path = Path(args.model) if getattr(args, "model", None) else None

    console.print(
        f"[bold green]Syncing 4D Site Scan with Schedule:[/bold green] {schedule_path} vs {scan_path} "
        f"[dim](Scan Date: {scan_date})[/dim] -> [cyan]{out_path}[/cyan]"
    )

    try:
        from debim.progress import sync_scan_to_schedule, calculate_evm_metrics
        from debim.schedule.solver import solve_schedule

        updated_manifest = sync_scan_to_schedule(
            manifest=schedule_path,
            scan_ply_path=scan_path,
            scan_date=scan_date,
            model_manifest=model_path,
        )

        out_path.parent.mkdir(parents=True, exist_ok=True)
        dump_data = updated_manifest.model_dump(by_alias=True, exclude_none=True)
        with open(out_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(dump_data, f, allow_unicode=True, sort_keys=False)

        result = solve_schedule(updated_manifest)
        evm = calculate_evm_metrics(updated_manifest, schedule_res=result)

        act_table = Table(
            title=f"Activity Actual Progress Updates (As of {scan_date})",
            show_header=True,
            header_style="bold cyan",
        )
        act_table.add_column("Activity ID", style="bold yellow")
        act_table.add_column("Activity Name", style="white")
        act_table.add_column("Status", justify="center")
        act_table.add_column("Progress %", justify="right", style="bold green")

        for a in updated_manifest.activities:
            st_color = "green" if a.status == "COMPLETED" else ("yellow" if a.status == "IN_PROGRESS" else "dim")
            act_table.add_row(
                a.id,
                a.name,
                f"[{st_color}]{a.status}[/{st_color}]",
                f"{a.progress_percent:.1f}%",
            )

        console.print(act_table)

        evm_text = (
            f"[bold cyan]As-Of Date:[/bold cyan] {evm.as_of_date}\n"
            f"[bold cyan]Budget at Completion (BAC):[/bold cyan] {evm.budget_at_completion:,.2f} THB\n"
            f"[bold cyan]Planned Value (PV):[/bold cyan] {evm.planned_value:,.2f} THB\n"
            f"[bold cyan]Earned Value (EV):[/bold cyan] {evm.earned_value:,.2f} THB\n"
            f"[bold cyan]Actual Cost (AC):[/bold cyan] {evm.actual_cost:,.2f} THB\n"
            f"[bold cyan]Schedule Variance (SV):[/bold cyan] {evm.schedule_variance:+,.2f} THB\n"
            f"[bold cyan]Cost Variance (CV):[/bold cyan] {evm.cost_variance:+,.2f} THB\n"
            f"[bold cyan]Schedule Performance Index (SPI):[/bold cyan] [bold green]{evm.schedule_performance_index:.2f}[/bold green]\n"
            f"[bold cyan]Cost Performance Index (CPI):[/bold cyan] [bold green]{evm.cost_performance_index:.2f}[/bold green]"
        )
        console.print(Panel(evm_text, title="[bold green]Earned Value Management (EVM) Metrics Snapshot[/bold green]", style="green"))

        ready_ms = [m for m in result.milestones if m.billing_status == "READY_FOR_BILLING"]
        console.print(
            Panel(
                f"[bold green]4D As-Built Progress Sync Complete![/bold green]\n"
                f"[bold cyan]Input Scan:[/bold cyan] {scan_path}\n"
                f"[bold cyan]Updated Schedule YAML:[/bold cyan] {out_path}\n"
                f"[bold cyan]Overall Progress:[/bold cyan] [bold green]{result.overall_progress_percent:.1f}%[/bold green]\n"
                f"[bold cyan]Milestones Ready for Billing:[/bold cyan] {len(ready_ms)} / {len(result.milestones)}",
                title="[bold green]debim 4D Progress Sync Engine[/bold green]",
                style="green",
            )
        )

    except Exception as e:
        console.print(f"[bold red]Progress Sync Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_ci_report(args):
    base_manifest = Path(args.base)
    head_manifest = Path(args.head)

    if not base_manifest.exists():
        console.print(f"[bold red]Error:[/bold red] Base manifest '{base_manifest}' not found.")
        sys.exit(1)
    if not head_manifest.exists():
        console.print(f"[bold red]Error:[/bold red] PR Head manifest '{head_manifest}' not found.")
        sys.exit(1)

    rules = getattr(args, "rules", "cg-v480") or "cg-v480"
    jurisdiction = getattr(args, "jurisdiction", "th") or "th"

    cost_diff = compare_manifest_costs(base_manifest, head_manifest, rules=rules)
    compliance = run_pr_compliance_check(head_manifest, jurisdiction=jurisdiction)

    md_report = generate_pr_markdown_report(cost_diff, compliance)

    output_path = Path(args.output) if args.output else None
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(md_report, encoding="utf-8")
        console.print(
            Panel(
                f"[bold green]PR Markdown Report Generated Successfully![/bold green]\n"
                f"[bold cyan]Base Manifest:[/bold cyan] {base_manifest}\n"
                f"[bold cyan]Head Manifest:[/bold cyan] {head_manifest}\n"
                f"[bold cyan]Output File:[/bold cyan] {output_path} ({output_path.stat().st_size:,} bytes)\n"
                f"[bold cyan]Compliance Status:[/bold cyan] [bold]{compliance.status}[/bold]\n"
                f"[bold cyan]Cost Variance:[/bold cyan] {cost_diff.delta_cost:+,.2f} {cost_diff.currency}",
                title="[bold green]debim CI PR Report Engine[/bold green]",
                style="green",
            )
        )
    else:
        sys.stdout.write(md_report + "\n")


def cmd_mcp(args):
    from debim.mcp import run_mcp_server
    run_mcp_server()


def cmd_spec_add(args):
    specs_dir = Path(args.specs_dir)
    cache_dir = Path(args.cache_dir) if args.cache_dir else None

    console.print(f"[bold cyan]Fetching specification package:[/bold cyan] [yellow]{args.pkg_name}[/yellow]...")
    try:
        client = SpecRegistryClient(cache_dir=cache_dir)
        installed_path = client.install_package(args.pkg_name, specs_dir=specs_dir, force=args.force)
        pkg = client.fetch_package(args.pkg_name, force=False)

        console.print(
            Panel(
                f"[bold green]Specification Package Installed Successfully![/bold green]\n"
                f"[bold cyan]Package Name:[/bold cyan] {pkg.name}\n"
                f"[bold cyan]Version:[/bold cyan] {pkg.version}\n"
                f"[bold cyan]Manufacturer:[/bold cyan] {pkg.manufacturer or 'N/A'}\n"
                f"[bold cyan]Installed Path:[/bold cyan] {installed_path}",
                title="[bold green]debim Spec Package Manager[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Error installing specification package '{args.pkg_name}':[/bold red]\n{e}")
        sys.exit(1)


def cmd_spec_list(args):
    specs_dir = Path(args.specs_dir)
    client = SpecRegistryClient()
    installed = client.list_installed_packages(specs_dir=specs_dir)

    if not installed:
        console.print(
            f"[yellow]No specification packages installed in '[cyan]{specs_dir}[/cyan]'.[/yellow]"
        )
        console.print("[dim]Use 'debim spec add <pkg_name>' to install material specifications.[/dim]")
        return

    table = Table(
        title=f"Installed Material Specification Packages ({specs_dir})",
        show_header=True,
        header_style="bold cyan",
    )
    table.add_column("Package Name", style="bold yellow")
    table.add_column("Version", justify="center", style="green")
    table.add_column("Category", style="magenta")
    table.add_column("Manufacturer", style="white")
    table.add_column("Path", style="dim")

    for item in installed:
        table.add_row(
            item["name"],
            item["version"],
            item["category"],
            item["manufacturer"],
            item["path"],
        )

    console.print(table)


def cmd_feedback(args):
    import json
    import webbrowser
    from debim.feedback import build_feedback_draft, submit_feedback_via_gh

    draft = build_feedback_draft(
        title=args.title,
        summary=args.summary,
        category=args.category,
        minimal_repro=args.repro,
        error_code=args.error_code,
        source="cli",
    )

    if getattr(args, "format", "text") == "json" and not args.submit and not args.open:
        sys.stdout.write(json.dumps(draft.to_dict(), indent=2, ensure_ascii=False) + "\n")
        return

    console.print(
        Panel(
            f"[bold cyan]Repo:[/bold cyan] {draft.repo}\n"
            f"[bold cyan]Title:[/bold cyan] {draft.title}\n"
            f"[bold cyan]Labels:[/bold cyan] {', '.join(draft.labels)}\n\n"
            f"{draft.body}\n"
            f"[bold green]Pre-filled GitHub Issue URL:[/bold green]\n{draft.issue_url}",
            title="[bold blue]deBIM Feedback Draft (Sanitized · Consent Required)[/bold blue]",
        )
    )

    if args.open:
        webbrowser.open(draft.issue_url)
        return

    if args.submit:
        if not args.yes:
            if not sys.stdin.isatty():
                console.print(
                    "[bold yellow]Consent required:[/bold yellow] Pass `--yes` after getting explicit user approval, "
                    "or open the pre-filled URL above."
                )
                sys.exit(2)
            ans = input(f"Submit this feedback to {draft.repo}? [y/N]: ").strip().lower()
            if ans not in ("y", "yes"):
                console.print("[dim]Cancelled. No data was sent.[/dim]")
                return
        try:
            url = submit_feedback_via_gh(draft)
            console.print(f"[bold green]Feedback submitted:[/bold green] {url}")
        except Exception as exc:
            console.print(f"[bold red]Feedback Submit Error:[/bold red] {exc}")
            sys.exit(1)


def cmd_docs_ai(args):
    from debim.docs.ai_cheatsheet import render_ai_cheatsheet

    domain = getattr(args, "domain", "all") or "all"
    text = render_ai_cheatsheet(domain=domain)
    output = getattr(args, "output", None)
    if output:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        console.print(f"[bold green]Success:[/bold green] Wrote AI cheat sheet to [cyan]{out_path}[/cyan]")
    else:
        sys.stdout.write(text)


def cmd_docs_directory(args):
    output = Path(args.output)
    console.print(f"[bold green]Generating BIM Class Directory Webpage:[/bold green] -> [cyan]{output}[/cyan]")
    try:
        from debim.docs import export_class_directory

        out_path = export_class_directory(output)
        file_size = out_path.stat().st_size
        console.print(
            Panel(
                f"[bold green]Class Directory Web Application Exported Successfully![/bold green]\n"
                f"[bold cyan]Output HTML File:[/bold cyan] {out_path}\n"
                f"[bold cyan]File Size:[/bold cyan] {file_size:,} bytes\n"
                f"[dim]Open in web browser for interactive 6D BIM class inspection & encyclopedia search.[/dim]",
                title="[bold green]debim Documentation Engine[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Docs Directory Export Error:[/bold red]\n{e}")
        sys.exit(1)


def _generate_docs_bundle(output_dir: Path, schema_version: str = "IFC4") -> Path:
    import json
    from debim.schema_registry import SchemaEntityRegistry

    output_dir.mkdir(parents=True, exist_ok=True)
    registry = SchemaEntityRegistry(schema_version)

    entities_dict = {}
    decl_names = sorted([decl.name() for decl in registry.schema.entities()])

    for name in decl_names:
        info = registry.get_entity_info(name)
        entities_dict[name] = {
            "name": info.name,
            "schema_version": info.schema_version,
            "is_abstract": info.is_abstract,
            "supertype": info.supertype,
            "subtypes": info.subtypes,
            "inheritance_chain": info.inheritance_chain,
            "is_product": info.is_product,
            "is_element": info.is_element,
            "is_spatial": info.is_spatial,
            "required_attributes": [a.model_dump() for a in info.required_attributes],
            "attributes": [a.model_dump() for a in info.attributes],
            "allowed_predefined_types": info.allowed_predefined_types,
            "default_psets": info.default_psets,
        }

    json_path = output_dir / "entities.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(entities_dict, f, indent=2, ensure_ascii=False)

    from debim.docs.generator import export_class_directory

    index_path = output_dir / "index.html"
    export_class_directory(index_path)

    demo_src = Path("examples/custom_house_10x20/viewer.html")
    if demo_src.exists():
        import shutil
        try:
            shutil.copyfile(demo_src, output_dir / "demo.html")
            ex_dir = output_dir / "examples" / "custom_house_10x20"
            ex_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(demo_src, ex_dir / "viewer.html")
        except Exception:
            pass

    content = index_path.read_text(encoding="utf-8")
    if "debim Interactive Class Directory" not in content:
        content = content.replace("<title>debim BIM Class Directory & Encyclopedia</title>", f"<title>debim Interactive Class Directory ({schema_version})</title>")
    if schema_version not in content:
        content = content.replace('<span class="badge-schema" id="badge-schema">IFC4</span>', f'<span class="badge-schema" id="badge-schema">{schema_version}</span>')
    index_path.write_text(content, encoding="utf-8")

    return output_dir


def cmd_docs_build(args):
    output_dir = Path(args.output_dir)
    console.print(f"[bold cyan]Building debim Class Directory ({args.schema_version}):[/bold cyan] -> [yellow]{output_dir}[/yellow]")
    try:
        out_p = _generate_docs_bundle(output_dir=output_dir, schema_version=args.schema_version)
        files = list(out_p.glob("*"))
        index_size = (out_p / "index.html").stat().st_size
        json_size = (out_p / "entities.json").stat().st_size

        console.print(
            Panel(
                f"[bold green]Interactive Class Directory Generated Successfully![/bold green]\n"
                f"[bold cyan]Bundle Path:[/bold cyan] {out_p.resolve()}\n"
                f"[bold cyan]Static Files Emitted:[/bold cyan] {len(files)} files\n"
                f"[bold cyan]index.html Size:[/bold cyan] {index_size:,} bytes\n"
                f"[bold cyan]entities.json Size:[/bold cyan] {json_size:,} bytes\n"
                f"[dim]Run 'debim docs serve' to launch preview HTTP server.[/dim]",
                title="[bold green]debim Documentation Engine[/bold green]",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Docs Build Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_docs_serve(args):
    import http.server
    import socketserver
    import webbrowser

    docs_dir = Path(args.docs_dir)
    if not docs_dir.exists() or not (docs_dir / "index.html").exists():
        console.print(f"[bold yellow]Documentation bundle not found in '{docs_dir}'. Building now...[/bold yellow]")
        _generate_docs_bundle(output_dir=docs_dir)

    url = f"http://localhost:{args.port}"
    console.print(
        Panel(
            f"[bold green]Serving debim Class Directory at:[/bold green] [cyan bold]{url}[/cyan bold]\n"
            f"[dim]Docs Directory:[/dim] [yellow]{docs_dir.resolve()}[/yellow]\n"
            f"[dim]Press Ctrl+C in terminal to stop server.[/dim]",
            title="[bold blue]debim Docs Live Preview[/bold blue]",
        )
    )

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(docs_dir.resolve()), **kw)

        def log_message(self, format, *a):
            pass

    if not args.no_browser:
        webbrowser.open(url)

    try:
        with socketserver.TCPServer(("0.0.0.0", args.port), Handler) as httpd:
            httpd.serve_forever()
    except KeyboardInterrupt:
        console.print("\n[dim]Stopped docs preview server.[/dim]")


def cmd_docs_exemplar(args):
    try:
        output_path = Path(args.output) if args.output else None
        manifest_obj = generate_exemplar_manifest(class_name=args.class_name)
        dict_data = manifest_obj.model_dump(by_alias=True, exclude_none=True)

        if args.format.lower() == "json":
            import json
            out_str = json.dumps(dict_data, indent=2, ensure_ascii=False) + "\n"
        else:
            out_str = yaml.safe_dump(dict_data, allow_unicode=True, sort_keys=False)

        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(out_str, encoding="utf-8")
            console.print(
                Panel(
                    f"[bold green]Exemplar Manifest Generated Successfully![/bold green]\n"
                    f"[bold cyan]Target Class:[/bold cyan] {args.class_name or 'ALL'}\n"
                    f"[bold cyan]Elements Generated:[/bold cyan] {len(manifest_obj.elements)}\n"
                    f"[bold cyan]Saved Path:[/bold cyan] {output_path}",
                    title="[bold green]debim Exemplar Generator[/bold green]",
                )
            )
        else:
            sys.stdout.write(out_str)

    except Exception as e:
        console.print(f"[bold red]Exemplar Generation Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_standards_sync(args):
    force = getattr(args, "force", True)
    console.print(f"[bold cyan]Syncing open standards catalogs from debim-standards (PRIDA-TAKON/debim-standards)...[/bold cyan]")
    try:
        results = sync_standards(force=force)
        sync_table = Table(
            title="debim-standards Catalog Synchronization Status",
            show_header=True,
            header_style="bold cyan",
        )
        sync_table.add_column("Catalog Name", style="bold yellow")
        sync_table.add_column("Status", justify="center")

        for cat, success in results.items():
            status_str = "[bold green]SYNCED / OK[/bold green]" if success else "[bold red]FAILED[/bold red]"
            sync_table.add_row(cat, status_str)

        console.print(sync_table)
        console.print("[bold green]Standards sync complete (~/.debim/standards_cache/).[/bold green]")
    except Exception as e:
        console.print(f"[bold red]Error syncing standards:[/bold red] {e}")
        sys.exit(1)


def cmd_standards_list(args):
    try:
        info = list_standards()
        table = Table(
            title="Available debim Open Standards Catalogs",
            show_header=True,
            header_style="bold cyan",
        )
        table.add_column("Catalog", style="bold yellow")
        table.add_column("Items Count", justify="right", style="cyan")
        table.add_column("Cached", justify="center")
        table.add_column("Sample Keys", style="dim")

        for cat, details in info.items():
            cached_str = "[bold green]YES[/bold green]" if details["cached"] else "[dim]NO[/dim]"
            sample_keys = ", ".join(details["keys"][:5])
            table.add_row(
                cat,
                str(details["count"]),
                cached_str,
                sample_keys,
            )

        console.print(table)
    except Exception as e:
        console.print(f"[bold red]Error listing standards:[/bold red] {e}")
        sys.exit(1)


def cmd_schedule_init(args):
    manifest_target = getattr(args, "manifest", None) or getattr(args, "positional_manifest", None)
    manifest_path = resolve_default_manifest_path(manifest_target)
    if not manifest_path.exists():
        console.print(f"[bold red]Error:[/bold red] Manifest '{manifest_path}' not found.")
        sys.exit(1)

    out_path = Path(args.output) if getattr(args, "output", None) else Path("schedule.yaml")

    console.print(
        f"[bold green]Extracting construction schedule & milestones from:[/bold green] {manifest_path} -> [cyan]{out_path}[/cyan]"
    )

    try:
        from debim.schedule import extract_activities_from_manifest

        manifest_obj = load_manifest(manifest_path)
        crashing_manifest = extract_activities_from_manifest(manifest_obj)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        dump_data = crashing_manifest.model_dump(by_alias=True, exclude_none=True)
        with open(out_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(dump_data, f, allow_unicode=True, sort_keys=False)

        act_count = len(crashing_manifest.activities)
        ms_count = len(crashing_manifest.milestones)
        total_baseline_cost = sum(a.normal_cost for a in crashing_manifest.activities)

        console.print(
            Panel(
                f"[bold green]4D Schedule Manifest Scaffolding Complete![/bold green]\n"
                f"[bold cyan]Input BIM Manifest:[/bold cyan] {manifest_path}\n"
                f"[bold cyan]Emitted Schedule YAML:[/bold cyan] {out_path}\n"
                f"[bold cyan]Activities Extracted:[/bold cyan] {act_count} construction tasks\n"
                f"[bold cyan]Payment Milestones Generated:[/bold cyan] {ms_count} milestones\n"
                f"[bold cyan]Total Baseline Cost:[/bold cyan] {total_baseline_cost:,.2f} THB\n"
                f"[bold cyan]Daily Overhead Cost:[/bold cyan] {crashing_manifest.overhead_per_day:,.2f} THB/day\n"
                f"[dim]Run 'debim schedule solve {out_path}' to perform CPM time-cost crashing.[/dim]",
                title="[bold green]debim Schedule Scaffolder[/bold green]",
                style="green",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Schedule Scaffolding Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_schedule_solve(args):
    schedule_target = getattr(args, "schedule_file", None) or getattr(args, "positional_schedule", None) or "schedule.yaml"
    schedule_path = Path(schedule_target)
    if not schedule_path.exists():
        console.print(f"[bold red]Error:[/bold red] Schedule file '{schedule_path}' not found.")
        sys.exit(1)

    out_path = Path(args.output) if getattr(args, "output", None) else Path("schedule.json")

    console.print(
        f"[bold green]Solving CPM Time-Cost Trade-Off (Crashing) for:[/bold green] {schedule_path} -> [cyan]{out_path}[/cyan]"
    )

    try:
        from debim.schedule import load_schedule_yaml, solve_schedule, dump_schedule_json

        crashing_manifest = load_schedule_yaml(schedule_path)
        result = solve_schedule(crashing_manifest)

        dump_schedule_json(result, out_path)

        ready_ms_count = sum(1 for m in result.milestones if m.billing_status in ("READY_FOR_BILLING", "PAID"))

        console.print(
            Panel(
                f"[bold green]CPM Schedule Solution & Optimization Complete![/bold green]\n"
                f"[bold cyan]Input Schedule YAML:[/bold cyan] {schedule_path}\n"
                f"[bold cyan]Emitted Result JSON:[/bold cyan] {out_path}\n"
                f"[bold cyan]Solver Status:[/bold cyan] [bold green]{result.status}[/bold green]\n"
                f"[bold cyan]Total Project Duration:[/bold cyan] {result.total_duration} days\n"
                f"[bold cyan]Direct Construction Cost:[/bold cyan] {result.total_direct_cost:,.2f} THB\n"
                f"[bold cyan]Indirect Overhead Cost:[/bold cyan] {result.total_indirect_cost:,.2f} THB\n"
                f"[bold green]Grand Total Cost:[/bold green] {result.total_cost:,.2f} THB\n"
                f"[bold cyan]Critical Path Activities:[/bold cyan] {len(result.critical_path)} tasks\n"
                f"[bold cyan]Milestones Ready for Billing:[/bold cyan] {ready_ms_count} / {len(result.milestones)}\n"
                f"[dim]Run 'debim schedule report {out_path}' to render Rich terminal reports.[/dim]",
                title="[bold green]debim Schedule Solver[/bold green]",
                style="green",
            )
        )
    except Exception as e:
        console.print(f"[bold red]Schedule Solver Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_schedule_report(args):
    result_target = getattr(args, "schedule_result", None) or getattr(args, "positional_result", None) or "schedule.json"
    result_path = Path(result_target)
    if not result_path.exists():
        console.print(f"[bold red]Error:[/bold red] Schedule result file '{result_path}' not found.")
        sys.exit(1)

    try:
        from debim.schedule import (
            load_schedule_json,
            render_schedule_table,
            render_milestone_table,
            render_scurve_summary,
        )

        result = load_schedule_json(result_path)

        sched_panel = render_schedule_table(result)
        ms_panel = render_milestone_table(result)
        sc_panel = render_scurve_summary(result)

        console.print(sched_panel)
        console.print(ms_panel)
        console.print(sc_panel)

    except Exception as e:
        console.print(f"[bold red]Schedule Report Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_schedule_view(args):
    result_target = getattr(args, "schedule_json", None) or getattr(args, "positional_schedule", None) or "schedule.json"
    result_path = Path(result_target)
    if not result_path.exists():
        console.print(f"[bold red]Error:[/bold red] Schedule result file '{result_path}' not found.")
        sys.exit(1)

    out_path = Path(args.output) if getattr(args, "output", None) else Path("schedule.html")
    model_path = Path(args.model) if getattr(args, "model", None) else None

    console.print(
        f"[bold green]Generating Standalone Interactive 4D Schedule Viewer HTML for:[/bold green] {result_path} -> [cyan]{out_path}[/cyan]"
    )

    try:
        from debim.schedule import load_schedule_json, generate_schedule_html

        schedule_res = load_schedule_json(result_path)

        manifest_obj = None
        if model_path and model_path.exists():
            manifest_obj = model_path

        html_str = generate_schedule_html(schedule_res, manifest_obj=manifest_obj)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_str, encoding="utf-8")
        file_size = out_path.stat().st_size

        console.print(
            Panel(
                f"[bold green]4D Schedule HTML Viewer Generation Complete![/bold green]\n"
                f"[bold cyan]Input Schedule Result:[/bold cyan] {result_path}\n"
                f"[bold cyan]3D BIM Model:[/bold cyan] {model_path or 'N/A'}\n"
                f"[bold cyan]Emitted HTML Viewer:[/bold cyan] {out_path} ({file_size:,} bytes)\n"
                f"[dim]Includes Interactive Gantt Chart, Dynamic S-Curve, Payment Cards, and 4D Three.js WebGL Player.[/dim]",
                title="[bold green]debim 4D Schedule Viewer Generator[/bold green]",
                style="green",
            )
        )

        if getattr(args, "open_browser", False) or getattr(args, "open", False):
            import webbrowser
            webbrowser.open(f"file://{out_path.resolve()}")

    except Exception as e:
        console.print(f"[bold red]Schedule Viewer Generation Error:[/bold red]\n{e}")
        sys.exit(1)


def cmd_docs_export_data(args):
    output_dir = Path(args.output_dir)
    try:
        output_dir.mkdir(parents=True, exist_ok=True)

        full_manifest = generate_exemplar_manifest(class_name="ALL")
        full_yaml_path = output_dir / "exemplar_all.debim.yaml"
        full_yaml_path.write_text(
            yaml.safe_dump(full_manifest.model_dump(by_alias=True, exclude_none=True), allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )

        exemplars_dir = output_dir / "exemplars"
        exemplars_dir.mkdir(exist_ok=True)
        supported = get_supported_exemplar_classes()
        for cls_name in supported:
            elem_data = generate_exemplar_element(cls_name)
            cls_file = exemplars_dir / f"{cls_name.lower()}.yaml"
            cls_file.write_text(yaml.safe_dump(elem_data, allow_unicode=True, sort_keys=False), encoding="utf-8")

        specs_dir = output_dir / "specs_thai"
        specs_dir.mkdir(exist_ok=True)
        for code, clause in THAI_SPEC_LIBRARY.items():
            code_slug = code.replace(" ", "_")
            spec_file = specs_dir / f"masterformat_{code_slug}.md"
            spec_file.write_text(clause.to_markdown(), encoding="utf-8")

        console.print(
            Panel(
                f"[bold green]Exemplar & Thai Specs Data Exported Successfully![/bold green]\n"
                f"[bold cyan]Output Directory:[/bold cyan] {output_dir}\n"
                f"[bold cyan]Classes Exported:[/bold cyan] {len(supported)} individual YAML exemplars\n"
                f"[bold cyan]Thai Specs Exported:[/bold cyan] {len(THAI_SPEC_LIBRARY)} MasterFormat division Markdown specs",
                title="[bold green]debim Docs Exporter[/bold green]",
            )
        )

    except Exception as e:
        console.print(f"[bold red]Docs Export Error:[/bold red]\n{e}")
        sys.exit(1)


# --- Argparse Parser Construction ---

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="debim",
        description="Minimal Declarative BIM (Building-as-Code) engine",
    )
    parser.add_argument("-v", "--version", action="store_true", help="Show debim version")
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress update check and non-essential output")

    subparsers = parser.add_subparsers(dest="subcommand", help="Available subcommands")

    # init
    p_init = subparsers.add_parser("init", help="Create a new project scaffold")
    p_init.add_argument("name", help="Name of the new project directory")
    p_init.set_defaults(func=cmd_init)

    # validate
    p_validate = subparsers.add_parser("validate", help="Validate project.yaml schema, topology, and bSDD Psets")
    _add_manifest_args(p_validate)
    bsdd_group = p_validate.add_mutually_exclusive_group()
    bsdd_group.add_argument("--bsdd", dest="bsdd", action="store_true", default=True, help="Perform buildingSMART bSDD Property Set validation")
    bsdd_group.add_argument("--no-bsdd", dest="bsdd", action="store_false", help="Disable bSDD validation")
    p_validate.add_argument("--strict-psets", action="store_true", default=False, help="Fail validation if non-compliant Pset types or values are found")
    p_validate.add_argument("--strict", action="store_true", default=False, help="Treat diagnostic warnings as errors (exit code 1)")
    p_validate.add_argument("-f", "--format", choices=["text", "json"], default="text", help="Output format (text or json)")
    p_validate.set_defaults(func=cmd_validate)

    # derive
    p_derive = subparsers.add_parser("derive", help="Derive complete BIM model from relative touching spaces")
    _add_manifest_args(p_derive, "Path to floorplan manifest")
    p_derive.add_argument("-o", "--output", help="Output path for emitted project manifest")
    p_derive.set_defaults(func=cmd_derive)

    # space-to-walls
    p_space_walls = subparsers.add_parser(
        "space-to-walls",
        help="Generate deduplicated exterior/interior walls, doors, and optional stairs from settled IfcSpace boxes",
    )
    _add_manifest_args(p_space_walls, "Path to space-box manifest (.debim/.yaml)")
    p_space_walls.add_argument("-o", "--output", help="Output manifest path (default: <stem>_walled.debim)")
    p_space_walls.add_argument("--ext-thickness", type=float, default=0.15, help="Exterior wall thickness in meters (default: 0.15)")
    p_space_walls.add_argument("--int-thickness", type=float, default=0.10, help="Interior shared wall thickness in meters (default: 0.10)")
    p_space_walls.add_argument("--ext-material", default="WALL_EXT_BRICK", help="Exterior wall material ID (default: WALL_EXT_BRICK)")
    p_space_walls.add_argument("--int-material", default="WALL_INT_BLOCK", help="Interior wall material ID (default: WALL_INT_BLOCK)")
    p_space_walls.add_argument("--door-width", type=float, default=0.90, help="Default door width in meters (default: 0.90)")
    p_space_walls.add_argument("--door-height", type=float, default=2.00, help="Default door height in meters (default: 2.00)")
    p_space_walls.add_argument("--auto-doors", action="store_true", help="Also place doors on shared walls >= door_width + 0.20m even without must_connect")
    p_space_walls.add_argument("--with-stairs", action="store_true", help="Auto-generate IfcStair in spaces tagged/typed as STAIR across storeys")
    p_space_walls.set_defaults(func=cmd_space_to_walls)

    # function-diagram
    p_func_diag = subparsers.add_parser(
        "function-diagram",
        help="Reconstruct actual passable Function Diagram (doors, open boundaries, stairs) and compare against design",
    )
    _add_manifest_args(p_func_diag, "Path to project manifest (.debim/.yaml)")
    p_func_diag.add_argument("-f", "--format", choices=["text", "json", "mermaid"], default="text", help="Output format")
    p_func_diag.add_argument("--min-opening", type=float, default=0.60, help="Minimum human-passable opening width in meters (default: 0.60)")
    p_func_diag.add_argument("--strict", action="store_true", help="Exit with code 1 if any ERROR-level diagram anomaly is found")
    p_func_diag.set_defaults(func=cmd_function_diagram)

    # parity
    p_parity = subparsers.add_parser(
        "parity",
        help="Compare HTML viewer vs IFC4 polygon/triangle counts element-by-element (by tag)",
    )
    _add_manifest_args(p_parity, "Path to project manifest (.debim/.yaml)")
    p_parity.add_argument("--ifc", help="Optional pre-compiled .ifc file (auto-compiles if omitted)")
    p_parity.add_argument("--orig-ifc", help="Optional original .ifc file for 3-way parity (Orig IFC vs New IFC vs HTML)")
    p_parity.add_argument("-f", "--format", choices=["text", "json"], default="text", help="Output format")
    p_parity.add_argument("--only-diffs", action="store_true", help="Show only non-MATCH tags (DETAIL_GAP, HTML_ONLY, IFC_ONLY)")
    p_parity.add_argument("--limit", type=int, default=40, help="Max rows to display in text table (0 = all, default: 40)")
    p_parity.add_argument("--python-viewer", action="store_true", help="Force Python viewer.py HTML extraction instead of Rust `debim ir` fast path")
    p_parity.set_defaults(func=cmd_parity)

    # sanity
    p_sanity = subparsers.add_parser(
        "sanity",
        help="Audit MEP/fixture placement & orientation (switches in windows, AC facing wall, sleeve alignment)",
    )
    _add_manifest_args(p_sanity, "Path to project manifest (.debim/.yaml)")
    p_sanity.add_argument("-f", "--format", choices=["text", "json"], default="text", help="Output format")
    p_sanity.add_argument("--no-viewer-sleeves", action="store_true", help="Skip HTML viewer sleeve axis check")
    p_sanity.add_argument("--strict", action="store_true", help="Exit with code 1 if any ERROR-level issue is found")
    p_sanity.set_defaults(func=cmd_sanity)

    # audit
    p_audit = subparsers.add_parser("audit", help="Run 5-Layer Architectural & Engineering Audit Matrix")
    _add_manifest_args(p_audit)
    p_audit.add_argument("-j", "--jurisdiction", default="th", help="Building control regulations jurisdiction (default: 'th', e.g. 'sg', 'us', 'uk')")
    p_audit.add_argument("-r", "--rules", help="Path to custom audit rules YAML/JSON or built-in template name (e.g. th_mr55_full, bma_ordinance_2544, bkk_zone_y3, bkk_zone_k1)")
    p_audit.add_argument("--list-rules", action="store_true", help="List available built-in law and zoning rule templates")
    p_audit.add_argument("-f", "--format", default="text", help="Output format when using --rules: text or json")
    p_audit.add_argument("--fix", action="store_true", help="Apply auto-fix structured remediations")
    p_audit.add_argument("--log-dir", help="Directory path to export telemetry audit_log.json and audit_report.md")
    p_audit.add_argument("--physics", action="store_true", default=False, help="Run 3D load-path physics check for floating elements")
    p_audit.set_defaults(func=cmd_audit)

    # physics
    p_physics = subparsers.add_parser("physics", help="Check 3D load path and detect floating / unsupported elements")
    _add_manifest_args(p_physics)
    p_physics.add_argument("-f", "--format", choices=["text", "json"], default="text", help="Output format (text or json)")
    p_physics.add_argument("--tol", type=float, default=0.005, help="Contact/overlap tolerance in meters (default: 0.005)")
    p_physics.add_argument("--ground-z", type=float, default=None, help="Reference ground elevation in meters (default: auto)")
    p_physics.add_argument(
        "--anchors",
        action="append",
        default=[],
        help="Anchor selector (e.g. storey:SUBGRADE, class:IfcFooting, layer:existing/*, tag:EXISTING-*)",
    )
    lateral_group = p_physics.add_mutually_exclusive_group()
    lateral_group.add_argument("--allow-lateral", dest="allow_lateral", action="store_true", default=True, help="Allow lateral connections (default: enabled)")
    lateral_group.add_argument("--no-allow-lateral", dest="allow_lateral", action="store_false", help="Require vertical bearing only")
    p_physics.set_defaults(func=cmd_physics)

    # fit
    p_fit = subparsers.add_parser("fit", help="Run 2D geometric furniture fit solver and clearance check")
    _add_manifest_args(p_fit)
    p_fit.add_argument("--space", help="Filter fit solver check to specific space tag")
    p_fit.set_defaults(func=cmd_fit)

    # schema
    p_schema = subparsers.add_parser("schema", help="Export debim language specification as JSON Schema")
    p_schema.add_argument("-o", "--output", help="Target file path to write JSON schema")
    p_schema.add_argument("--indent", type=int, default=2, help="JSON indentation level")
    p_schema.add_argument("--vscode", action="store_true", help="Configure .vscode/settings.json with schema mapping")
    p_schema.add_argument("--compact", action="store_true", help="Output compact single-page AI cheat sheet instead of full JSON Schema")
    p_schema.add_argument(
        "--domain",
        choices=["all", "arch", "struct", "mep", "infra"],
        default="all",
        help="Filter compact AI cheat sheet by domain (default: all)",
    )
    p_schema.set_defaults(func=cmd_schema)

    # split
    p_split = subparsers.add_parser("split", help="Split monolithic project.yaml into modular files")
    _add_manifest_args(p_split)
    p_split.add_argument("-o", "--output-dir", help="Target output directory")
    p_split.add_argument("-b", "--by", default="system", help="Decomposition strategy: 'system' or 'storey'")
    backup_group = p_split.add_mutually_exclusive_group()
    backup_group.add_argument("--backup", dest="backup", action="store_true", default=True, help="Create backup of original manifest")
    backup_group.add_argument("--no-backup", dest="backup", action="store_false", help="Do not create backup")
    p_split.add_argument("--dry-run", action="store_true", help="Preview decomposition without writing files")
    p_split.set_defaults(func=cmd_split)

    # bundle
    p_bundle = subparsers.add_parser("bundle", help="Bundle modular project manifest into single file")
    _add_manifest_args(p_bundle)
    p_bundle.add_argument("-o", "--output", help="Output path for bundled single-file manifest")
    p_bundle.set_defaults(func=cmd_bundle)

    # test
    p_test = subparsers.add_parser("test", help="Run building law & compliance test suite")
    p_test.add_argument("-t", "--tests", dest="test_dir", default="tests", help="Directory containing compliance tests")
    p_test.add_argument("-v", "--verbose", action="store_true", help="Display verbose pytest output")
    p_test.set_defaults(func=cmd_test)

    # summary / info
    p_summary = subparsers.add_parser("summary", help="Print high-level project summary table")
    _add_manifest_args(p_summary)
    p_summary.add_argument("-p", "--prices", default="prices.json", help="Path to price catalog")
    p_summary.add_argument("-f", "--format", choices=["text", "json"], default="text", help="Output format (text or json)")
    p_summary.set_defaults(func=cmd_summary)

    p_info = subparsers.add_parser("info", help=argparse.SUPPRESS)
    _add_manifest_args(p_info)
    p_info.add_argument("-p", "--prices", default="prices.json")
    p_info.add_argument("-f", "--format", choices=["text", "json"], default="text", help="Output format (text or json)")
    p_info.set_defaults(func=cmd_summary)

    # qto
    p_qto = subparsers.add_parser("qto", help="Calculate Quantitative Take-Off (QTO)")
    _add_manifest_args(p_qto)
    p_qto.add_argument("-f", "--format", choices=["text", "json"], default="text", help="Output format (text or json)")
    p_qto.set_defaults(func=cmd_qto)

    # cost
    p_cost = subparsers.add_parser("cost", help="Calculate cost estimate or generate price catalog template")
    p_cost.add_argument("-m", "--manifest", default=None, help="Path to project manifest (auto-detected if omitted)")
    p_cost.add_argument("-p", "--prices", default="prices.json", help="Path or '-' to read price catalog")
    p_cost.add_argument("-o", "--output", help="Path to export BOQ CSV")

    cost_subparsers = p_cost.add_subparsers(dest="cost_subcommand")
    p_cost_template = cost_subparsers.add_parser("template", help="Generate price catalog template")
    _add_manifest_args(p_cost_template)
    p_cost_template.add_argument("-o", "--output", help="Path for generated template file")
    p_cost_template.add_argument("--format", default="yaml", help="Output format (yaml or json)")
    mod_group = p_cost_template.add_mutually_exclusive_group()
    mod_group.add_argument("--modular", dest="modular", action="store_true", help="Generate modular folder structure")
    mod_group.add_argument("--no-modular", dest="modular", action="store_false", default=False)
    p_cost_template.set_defaults(func=cmd_cost_template)
    p_cost.set_defaults(func=cmd_cost)

    # boq
    p_boq = subparsers.add_parser("boq", help="Generate Bill of Quantities (BOQ) with Thai Public Works pricing rules")
    _add_manifest_args(p_boq)
    p_boq.add_argument("-j", "--jurisdiction", default="th", help="Pricing catalog jurisdiction (default: 'th', e.g. 'sg', 'us', 'uk')")
    p_boq.add_argument("--rules", default="cg-v480", help="Pricing rules standard (e.g. 'cg-v480' for Thai CGD v480)")
    p_boq.add_argument("-p", "--prices", help="Path to price catalog file")
    p_boq.add_argument("--formulas", help="Path to custom formulas.yaml / formulas.json (waste %, Factor F, Out-of-Scope rules)")
    p_boq.add_argument("-s", "--specs", help="Path to specs.yaml manifest to compile specifications.md alongside Final BOQ")
    p_boq.add_argument("--factor-f", type=float, default=None, help="Explicit Factor F override (overrides formulas.yaml & CGD v480 table)")
    p_boq.add_argument("-o", "--out-dir", help="Output directory for boq_final.csv, boq_final.md, and specifications.md")
    p_boq.add_argument("--standards", action="store_true", help="Populate unit pricing and embodied carbon from debim-standards CGD v480 catalog")
    p_boq.add_argument("--province", help="Select provincial price index multiplier")
    p_boq.add_argument("--export-excel", help="Target Excel (.xlsx) file path to export BOQ sheets")
    p_boq.add_argument("-f", "--format", choices=["text", "json"], default="text", help="Output format (text or json)")
    p_boq.set_defaults(func=cmd_boq)

    # standards
    p_standards = subparsers.add_parser("standards", help="Manage and sync open standards catalogs (PRIDA-TAKON/debim-standards)")
    standards_subparsers = p_standards.add_subparsers(dest="standards_subcommand")

    p_std_sync = standards_subparsers.add_parser("sync", help="Prefetch and cache latest standards catalogs")
    p_std_sync.add_argument("-f", "--force", action="store_true", default=True, help="Force refresh standards cache")
    p_std_sync.set_defaults(func=cmd_standards_sync)

    p_std_list = standards_subparsers.add_parser("list", help="List available standards catalogs and metrics")
    p_std_list.set_defaults(func=cmd_standards_list)

    # export
    p_export = subparsers.add_parser("export", help="Export 2D multi-discipline CAD drawings (DXF/SVG/PNG)")
    _add_manifest_args(p_export)
    p_export.add_argument("-f", "--format", choices=["dxf", "svg", "png"], default="dxf", help="Export format (dxf, svg, or png)")
    p_export.add_argument("-o", "--output", help="Output file path")
    p_export.add_argument("-s", "--storey", help="Target storey ID")
    p_export.add_argument("-t", "--type", choices=["floor_plan", "section", "mep", "all"], default="all", help="Drawing type")
    p_export.add_argument("-u", "--units", choices=["mm", "m"], default="mm", help="CAD units (mm or m)")
    p_export.add_argument("--width", type=int, default=1600, help="PNG viewport width in pixels (when -f png)")
    p_export.add_argument("--height", type=int, default=1200, help="PNG viewport height in pixels (when -f png)")
    p_export.set_defaults(func=cmd_export)

    # compile
    p_compile = subparsers.add_parser("compile", help="Compile project.yaml to IFC4 format")
    _add_manifest_args(p_compile)
    p_compile.add_argument("-o", "--output", default="dist/model.ifc", help="Output IFC file path")
    p_compile.add_argument("-f", "--format", choices=["text", "json"], default="text", help="Output format (text or json)")
    p_compile.add_argument("--strict", action="store_true", default=False, help="Enable strict schema and topology checks before compiling")
    p_compile.set_defaults(func=cmd_compile)

    # view
    p_view = subparsers.add_parser("view", help="Launch local 3D preview server or export HTML")
    _add_manifest_args(p_view)
    p_view.add_argument("-p", "--port", type=int, default=8000, help="Port to serve 3D viewer")
    p_view.add_argument("--no-browser", action="store_true", help="Do not open web browser automatically")
    watch_group = p_view.add_mutually_exclusive_group()
    watch_group.add_argument("-w", "--watch", dest="watch", action="store_true", default=True, help="Enable automatic live hot-reload")
    watch_group.add_argument("--no-watch", dest="watch", action="store_false", help="Disable live hot-reload")
    p_view.add_argument("-e", "--export", "-o", "--output", dest="export", help="Export standalone 3D/2D HTML viewer file")
    p_view.add_argument("--screenshot", help="Render headless 3D viewer screenshot to a PNG file")
    p_view.add_argument("--width", type=int, default=1600, help="Screenshot viewport width in pixels")
    p_view.add_argument("--height", type=int, default=1000, help="Screenshot viewport height in pixels")
    p_view.add_argument("--camera", help="Camera position 'x,y,z' in meters for 3D viewer / screenshot")
    p_view.add_argument("--target", help="Camera look-at target 'x,y,z' in meters for 3D viewer / screenshot")
    p_view.add_argument("--view", choices=["iso", "top", "front", "side"], help="Camera preset view for 3D viewer / screenshot")
    p_view.set_defaults(func=cmd_view)

    # import
    p_import = subparsers.add_parser("import", help="Import an IFC file and convert to project.yaml")
    p_import.add_argument("ifc_path", help="Path to input IFC file (.ifc)")
    p_import.add_argument("-o", "--output", default="project.yaml", help="Output project manifest path")
    bake_group = p_import.add_mutually_exclusive_group()
    bake_group.add_argument("--bake-assets", dest="bake_assets", action="store_true", help="Automated GLB asset baker")
    bake_group.add_argument("--no-bake-assets", dest="bake_assets", action="store_false", default=False)
    p_import.set_defaults(func=cmd_import)

    # ingest
    p_ingest = subparsers.add_parser("ingest", help="Extract grid labels and dimensions from DXF/CAD into project.debim")
    p_ingest.add_argument("file_path", help="Path to input DXF/CAD drawing file")
    p_ingest.add_argument("-o", "--out", dest="output_dir", help="Output directory path for generated project.debim")
    p_ingest.set_defaults(func=cmd_ingest)

    # scan
    p_scan = subparsers.add_parser("scan", help="Point cloud scan processing & ingestion commands")
    scan_subparsers = p_scan.add_subparsers(dest="scan_subcommand")

    p_scan_ingest = scan_subparsers.add_parser("ingest", help="Ingest .ply point cloud scan into declarative .debim project manifest")
    p_scan_ingest.add_argument("pointcloud", help="Path to input point cloud file (.ply)")
    p_scan_ingest.add_argument("-o", "--out", "--output", dest="output", default="project.yaml", help="Output project manifest path")
    p_scan_ingest.set_defaults(func=cmd_scan_ingest)

    # sync
    p_sync = subparsers.add_parser("sync", help="As-built change detection and smart AST patcher commands")
    sync_subparsers = p_sync.add_subparsers(dest="sync_subcommand")

    p_sync_prop = sync_subparsers.add_parser("propose", help="Detect as-built spatial discrepancies and generate patch proposals")
    p_sync_prop.add_argument("-m", "--model", default="project.yaml", help="Path to source project.debim or model file")
    p_sync_prop.add_argument("-s", "--scan", required=True, help="Path to point cloud scan or deviation JSON/YAML file")
    p_sync_prop.add_argument("-o", "--output", default="patch.json", help="Target output patch proposals JSON file path")
    p_sync_prop.add_argument("-t", "--threshold", type=float, default=30.0, help="Spatial discrepancy tolerance threshold in mm (default: 30.0)")
    p_sync_prop.set_defaults(func=cmd_sync_propose)

    p_sync_apply = sync_subparsers.add_parser("apply", help="Apply surgical AST patch updating .debim file coordinates")
    p_sync_apply.add_argument("-m", "--model", default="project.yaml", help="Path to source project.debim file to update")
    p_sync_apply.add_argument("-p", "--patch", required=True, help="Path to input patch.json file")
    p_sync_apply.add_argument("-o", "--output", help="Output file path (default: update source model in-place)")
    p_sync_apply.set_defaults(func=cmd_sync_apply)

    # urban
    p_urban = subparsers.add_parser("urban", help="Urban GIS and OpenStreetMap site commands")
    urban_subparsers = p_urban.add_subparsers(dest="urban_subcommand")

    p_urban_ingest = urban_subparsers.add_parser("ingest", help="Ingest OpenStreetMap (Overpass API) or GeoJSON into .debim urban schema")
    p_urban_ingest.add_argument("--bbox", help="Bounding box coordinates (e.g. '13.75,100.50,13.76,100.51' - south,west,north,east)")
    p_urban_ingest.add_argument("--geojson", help="Path to input GeoJSON file")
    p_urban_ingest.add_argument("--from-file", "--osm-file", dest="from_file", help="Path to input OSM JSON file")
    p_urban_ingest.add_argument("-o", "--output", default="urban_project.debim", help="Target output .debim file path")
    p_urban_ingest.add_argument("--crs", type=int, default=32647, help="Target EPSG UTM CRS code (default: 32647)")
    p_urban_ingest.set_defaults(func=cmd_urban_ingest)

    # diff
    p_diff = subparsers.add_parser("diff", help="Git-aware manifest comparison and point-to-mesh geometric distance engine")
    p_diff.add_argument("target_a", nargs="?", help="First target (file path or git rev for revision diff, 'calculate', or 'view')")
    p_diff.add_argument("target_b", nargs="?", help="Second target (file path or git rev for revision diff)")
    p_diff.add_argument("-p", "--prices", default="prices.json", help="Path to price catalog")
    p_diff.add_argument("--scan", help="Path to real-world point cloud scan file (.ply)")
    p_diff.add_argument("-m", "--model", help="Path to as-planned debim project manifest file (.debim / project.yaml)")
    p_diff.add_argument("-t", "--tolerance", type=float, default=10.0, help="Deviation tolerance threshold in mm for heatmap visualization (default: 10.0)")
    p_diff.add_argument("-o", "--output", help="Target output file path for calculated element deviations JSON or 3D HTML heatmap viewer")
    p_diff.set_defaults(func=cmd_diff)

    # scaffold
    p_scaffold = subparsers.add_parser("scaffold", help="Developer scaffolding commands")
    scaffold_subparsers = p_scaffold.add_subparsers(dest="scaffold_subcommand")
    p_scaffold_elem = scaffold_subparsers.add_parser("element", help="Generate code skeleton for a new element class")
    p_scaffold_elem.add_argument("class_name", help="BIM Element class name")
    p_scaffold_elem.add_argument("-p", "--placement-type", default="grid", help="Placement geometry type")
    p_scaffold_elem.add_argument("-l", "--layer", help="Default hierarchical layer path")
    dry_group = p_scaffold_elem.add_mutually_exclusive_group()
    dry_group.add_argument("--dry-run", dest="dry_run", action="store_true", default=True, help="Print generated code to stdout")
    dry_group.add_argument("--no-dry-run", dest="dry_run", action="store_false", help="Write generated code to disk")
    p_scaffold_elem.add_argument("-o", "--output-dir", help="Directory path to emit generated code")
    p_scaffold_elem.set_defaults(func=cmd_scaffold_element)

    # draw
    p_draw = subparsers.add_parser("draw", help="2D Architectural Blueprint & CAD export commands")
    p_draw.add_argument("positional_manifest", nargs="?", help="Positional path to project manifest")
    p_draw.add_argument("-m", "--manifest", help="Path to project manifest")
    p_draw.add_argument("--layout", default=None, help="Paper space size layout ('A3', 'A2', 'A1', 'A0', 'A4')")
    p_draw.add_argument("--scale", default=None, help="Standard drawing scale ratio e.g. '1:100' or '1:50'")
    p_draw.add_argument("--batch-pdf", help="Target output PDF file path for multi-sheet blueprint plotting")
    p_draw.add_argument("--sheets", help="Directory containing custom sheet configs or single sheet file")
    p_draw.add_argument("-o", "--output", help="Output file path destination")
    p_draw.set_defaults(func=cmd_draw_batch_pdf)

    draw_subparsers = p_draw.add_subparsers(dest="draw_subcommand")

    p_draw_batch = draw_subparsers.add_parser("batch-pdf", help="Batch plot consolidated multi-sheet vector PDF blueprints")
    _add_manifest_args(p_draw_batch, suppress_defaults=True)
    p_draw_batch.add_argument("--layout", default=argparse.SUPPRESS, help="Paper space size layout ('A3', 'A2', 'A1', 'A0', 'A4')")
    p_draw_batch.add_argument("--scale", default=argparse.SUPPRESS, help="Standard drawing scale ratio e.g. '1:100' or '1:50'")
    p_draw_batch.add_argument("-o", "--output", dest="batch_pdf", default=argparse.SUPPRESS, help="Output PDF file path")
    p_draw_batch.add_argument("--batch-pdf", default=argparse.SUPPRESS, help="Alias for output PDF file path")
    p_draw_batch.add_argument("--sheets", default=argparse.SUPPRESS, help="Directory containing custom sheet configs")
    p_draw_batch.set_defaults(func=cmd_draw_batch_pdf)

    p_draw_view = draw_subparsers.add_parser("view", help="Generate standalone interactive 2D HTML blueprint viewer")
    _add_manifest_args(p_draw_view, suppress_defaults=True)
    p_draw_view.add_argument("--sheets", default=argparse.SUPPRESS, help="Directory containing sheet configs or single sheet file")
    p_draw_view.add_argument("--scale", default=argparse.SUPPRESS, help="Standard drawing scale ratio e.g. '1:100', '1:200' or '200'")
    p_draw_view.add_argument("-o", "--output", default=argparse.SUPPRESS, help="Output 2D HTML viewer file path")
    p_draw_view.set_defaults(func=cmd_draw_view)

    p_draw_dxf = draw_subparsers.add_parser("export-dxf", help="Export 2D floor plan to AutoCAD DXF")
    _add_manifest_args(p_draw_dxf, suppress_defaults=True)
    p_draw_dxf.add_argument("-o", "--output", default=argparse.SUPPRESS, help="Output DXF file path")
    p_draw_dxf.add_argument("-s", "--storey", help="Target storey ID to slice")
    p_draw_dxf.add_argument("-u", "--units", default="mm", help="Output DXF length units ('mm' or 'm')")
    p_draw_dxf.add_argument("--cut-offset-z", type=float, default=1.20, help="Cut-plane elevation offset above storey")
    p_draw_dxf.set_defaults(func=cmd_draw_export_dxf)

    def _cmd_draw_styled_dxf(args):
        from debim.document import readfile
        from debim.draw.styled_dxf import load_sheet_matrix

        doc = readfile(_resolve_manifest(args))
        out_target = getattr(args, "output", None) or "dist/plan_styled.dxf"
        selected_sheets: list[str] = []
        if getattr(args, "sheet", None):
            selected_sheets.append(args.sheet.strip())
        if getattr(args, "sheets", None):
            selected_sheets.extend([s.strip() for s in args.sheets.split(",") if s.strip()])
        if getattr(args, "discipline", None):
            wanted = {d.strip().upper() for d in args.discipline.split(",") if d.strip()}
            matrix = load_sheet_matrix()
            for sid, spec in matrix.items():
                if str(spec.get("discipline", "")).upper() in wanted and sid not in selected_sheets:
                    selected_sheets.append(sid)

        script_path = getattr(args, "script", None)
        if not selected_sheets:
            out = doc.export_dxf(out_target, style=args.style, storey=args.storey, script=script_path)
            console.print(f"[bold green]✓ Styled 2D DXF exported to {out}[/bold green]")
        elif len(selected_sheets) == 1:
            out = doc.export_dxf(
                out_target,
                style=args.style,
                storey=args.storey,
                sheet=selected_sheets[0],
                script=script_path,
            )
            console.print(f"[bold green]✓ Styled 2D DXF ({selected_sheets[0]}) exported to {out}[/bold green]")
        else:
            out_dir = Path(out_target)
            if out_dir.suffix.lower() == ".dxf":
                out_dir = out_dir.parent
            out_dir.mkdir(parents=True, exist_ok=True)
            for sid in selected_sheets:
                sheet_out = out_dir / f"{sid}.dxf"
                doc.export_dxf(
                    sheet_out,
                    style=args.style,
                    storey=args.storey,
                    sheet=sid,
                    script=script_path,
                )
                console.print(f"[bold green]✓ {sid} -> {sheet_out}[/bold green]")

    p_draw_styled_dxf = draw_subparsers.add_parser(
        "dxf",
        help="Direct .debim -> Production 2D DXF v2.3.0 (42 sheets, ISO lineweights, Paper Space)",
        description=(
            "Compile .debim manifests directly to ISO-layered 2D DXF sheets driven by dxf_style_v2.yaml.\n"
            "Use `debim draw sheets` to list all 42 supported sheet IDs by discipline.\n"
            "Supports title_block.mode (auto | builtin | byo), annotative scale (paper_mm * scale_den * mm_to_model),\n"
            "and self-healing warnings (W_SHEET_OVERFLOW, W_NO_BATHROOM_FOUND, W_NO_STAIR_FOUND, W_NO_OPENING_FOUND)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  debim draw sheets --discipline A,S\n"
            "  debim draw dxf -m project.debim --sheet A-101 --style src/debim/templates/dxf_style_v2.yaml -o A-101.dxf\n"
            "  debim draw dxf -m project.debim --sheets A-001,A-101,A-401,A-402,A-601,S-505 -o dist/dxf/\n"
            "  python scripts/verify_dxf.py --dir dist/dxf/ --strict-layers"
        ),
    )
    _add_manifest_args(p_draw_styled_dxf, "Path to .debim manifest", suppress_defaults=True)
    p_draw_styled_dxf.add_argument("--style", help="Path to dxf_style_v2.yaml (units, paper, scale, title_block.mode, bathroom/stair/rebar/opening specs)")
    p_draw_styled_dxf.add_argument("-s", "--storey", help="Target storey ID (optional; auto-resolved per sheet)")
    p_draw_styled_dxf.add_argument("--sheet", help="Single standard sheet ID (see `debim draw sheets`)")
    p_draw_styled_dxf.add_argument("--sheets", help="Comma-separated sheet IDs (e.g. A-101,S-101,A-401)")
    p_draw_styled_dxf.add_argument("--discipline", help="Comma-separated disciplines (A,S,E,SN,AC)")
    p_draw_styled_dxf.add_argument("--script", help="Path to custom Python plot script hook")
    p_draw_styled_dxf.add_argument("-o", "--output", default=argparse.SUPPRESS, help="Output DXF file or directory path")
    p_draw_styled_dxf.set_defaults(func=_cmd_draw_styled_dxf)

    def _cmd_draw_sheets(args):
        import json as _json
        from debim.draw.dxf_renderers.drawing_index import DISCIPLINE_ORDER, load_index_entries

        disc_raw = getattr(args, "discipline", None)
        disc_filter = [d.strip().upper() for d in str(disc_raw).split(",") if d.strip()] if disc_raw else list(DISCIPLINE_ORDER)
        grouped = load_index_entries(disc_filter, supported_only=True)
        if getattr(args, "format", "text") == "json":
            print(_json.dumps(grouped, ensure_ascii=False, indent=2))
            return
        total = 0
        for d_key, rows in grouped.items():
            if not rows:
                continue
            print(f"\n[{d_key}] ({len(rows)} sheets)")
            for r in rows:
                total += 1
                print(f"  {r['sheet_no']:<7} {r['scale']:<6} {r['title_en']} | {r['title_th']}")
        print(f"\nTotal supported sheets: {total}")

    p_draw_sheets = draw_subparsers.add_parser(
        "sheets",
        help="List all 42 supported Production 2D DXF Compiler v2.3.0 sheets",
    )
    p_draw_sheets.add_argument("--discipline", help="Filter disciplines (comma-separated, e.g. A,S,E,SN,AC)")
    p_draw_sheets.add_argument("--format", choices=("text", "json"), default="text", help="Output format (text | json)")
    p_draw_sheets.set_defaults(func=_cmd_draw_sheets)

    p_draw_vqa = draw_subparsers.add_parser("generate-vqa", help="Generate 2D Construction Blueprint VQA MCQ Dataset")
    _add_manifest_args(p_draw_vqa, suppress_defaults=True)
    p_draw_vqa.add_argument("-o", "--output", default=argparse.SUPPRESS, help="Output VQA dataset JSON path")
    p_draw_vqa.add_argument("--image-dir", default="dist/vqa_images", help="Directory to export rendered 2D SVG images")
    p_draw_vqa.add_argument("--seed", type=int, default=42, help="Random seed")
    p_draw_vqa.set_defaults(func=cmd_draw_generate_vqa)

    p_draw_bench = draw_subparsers.add_parser("benchmark-vqa", help="Run 2D Construction Blueprint VQA Cognitive Benchmark")
    p_draw_bench.add_argument("-d", "--dataset", default="dist/vqa_dataset.json", help="Path to VQA dataset JSON")
    p_draw_bench.add_argument("-k", "--api-key", help="Gemini API key")
    p_draw_bench.add_argument("-m", "--model", default="models/gemini-3.8-live-extended-thinking", help="Gemini multimodal model")
    p_draw_bench.add_argument("--thinking-budget", type=int, default=2048, help="Thinking budget")
    p_draw_bench.add_argument("--mock-eval", action="store_true", help="Perform mock evaluation")
    p_draw_bench.add_argument("-o", "--output", default="dist/benchmark_vqa_report.json", help="Output JSON report path")
    p_draw_bench.add_argument("--markdown-output", default="dist/benchmark_vqa_report.md", help="Output Markdown report path")
    p_draw_bench.add_argument("--rpm", type=int, default=60, help="Requests per minute rate limit")
    p_draw_bench.add_argument("--tpm", type=int, default=65000, help="Tokens per minute budget limit")
    p_draw_bench.set_defaults(func=cmd_draw_benchmark_vqa)

    # frame
    p_frame = subparsers.add_parser("frame", help="Generate radial or orthogonal grid timber/steel framing for slabs and roofs")
    _add_manifest_args(p_frame)
    p_frame.add_argument("-o", "--output", help="Output .debim file path (defaults to overwriting input)")
    p_frame.add_argument("--target", choices=["roof", "floor", "both"], default="both", help="Which slab(s) to frame")
    p_frame.add_argument("--floor-mode", choices=["radial", "grid"], default="radial", help="Floor framing pattern")
    p_frame.add_argument("--roof-mode", choices=["radial", "grid"], default="radial", help="Roof framing pattern")
    p_frame.add_argument("--floor-tag", default="SPACE-1-FLOOR", help="Target floor slab tag")
    p_frame.add_argument("--roof-tag", default="SPACE-3-ROOF", help="Target roof slab tag")
    p_frame.add_argument("--material", default="TIMBER_FRAMING_50X100", help="Material ID for framing beams")
    p_frame.add_argument("--spacing", type=float, default=0.60, help="Grid joist spacing in meters (for grid mode)")
    p_frame.add_argument("--width", type=float, default=0.05, help="Framing member width in meters")
    p_frame.add_argument("--depth", type=float, default=0.10, help="Framing member depth in meters")
    p_frame.set_defaults(func=cmd_frame)

    # spec
    p_spec = subparsers.add_parser("spec", help="Material specification management & auditing")
    spec_subparsers = p_spec.add_subparsers(dest="spec_subcommand")

    p_spec_build = spec_subparsers.add_parser("build", help="Compile a Specification Book")
    _add_manifest_args(p_spec_build)
    p_spec_build.add_argument("-s", "--specs", help="Path to material specifications manifest or directory")
    p_spec_build.add_argument("-o", "--output", default="dist/specifications.md", help="Output file path")
    p_spec_build.add_argument("-f", "--format", help="Output format override")
    p_spec_build.add_argument("-t", "--title", default="ARCHITECTURAL MATERIAL SPECIFICATIONS BOOK", help="Title of Specification Book")
    p_spec_build.set_defaults(func=cmd_spec_build)

    p_spec_word = spec_subparsers.add_parser("to-word", help="Convert Markdown specification book to MS Word")
    p_spec_word.add_argument("input_file", help="Path to input Markdown specification file")
    p_spec_word.add_argument("-o", "--output", help="Output destination Word file path")
    p_spec_word.add_argument("--font", default="TH Sarabun PSK", help="Primary font family")
    p_spec_word.add_argument("-t", "--title", help="Document title")
    p_spec_word.set_defaults(func=cmd_spec_to_word)

    p_spec_docx = spec_subparsers.add_parser("to-docx", help=argparse.SUPPRESS)
    p_spec_docx.add_argument("input_file")
    p_spec_docx.add_argument("-o", "--output")
    p_spec_docx.add_argument("--font", default="TH Sarabun PSK")
    p_spec_docx.add_argument("-t", "--title")
    p_spec_docx.set_defaults(func=cmd_spec_to_word)

    p_spec_audit = spec_subparsers.add_parser("audit", help="Cross-reference project manifest elements with specs")
    _add_manifest_args(p_spec_audit)
    p_spec_audit.add_argument("-s", "--specs", help="Path to material specifications manifest or directory")
    strict_group = p_spec_audit.add_mutually_exclusive_group()
    strict_group.add_argument("--strict", dest="strict", action="store_true", help="Exit code 1 if discrepancies exist")
    strict_group.add_argument("--no-strict", dest="strict", action="store_false", default=False)
    p_spec_audit.set_defaults(func=cmd_spec_audit)

    p_spec_add = spec_subparsers.add_parser("add", help="Install specification package into project local specs/")
    p_spec_add.add_argument("pkg_name", help="Package identifier")
    p_spec_add.add_argument("-s", "--specs-dir", default="specs", help="Target project directory")
    p_spec_add.add_argument("-f", "--force", action="store_true", help="Bypass local cache")
    p_spec_add.add_argument("--cache-dir", help="Custom registry cache directory")
    p_spec_add.set_defaults(func=cmd_spec_add)

    p_spec_list = spec_subparsers.add_parser("list", help="List installed specification packages")
    p_spec_list.add_argument("-s", "--specs-dir", default="specs", help="Directory containing installed packages")
    p_spec_list.set_defaults(func=cmd_spec_list)

    # schedule
    p_schedule = subparsers.add_parser("schedule", help="4D BIM scheduling, CPM crashing, milestones, and S-Curve reporting")
    schedule_subparsers = p_schedule.add_subparsers(dest="schedule_subcommand")

    p_sched_init = schedule_subparsers.add_parser("init", help="Extract activities and generate schedule.yaml from project manifest")
    p_sched_init.add_argument("positional_manifest", nargs="?", help="Positional path to project manifest file")
    p_sched_init.add_argument("-m", "--manifest", help="Path to project manifest file")
    p_sched_init.add_argument("-o", "--output", default="schedule.yaml", help="Target output schedule.yaml path")
    p_sched_init.set_defaults(func=cmd_schedule_init)

    p_sched_solve = schedule_subparsers.add_parser("solve", help="Solve CPM time-cost crashing and evaluate milestones & S-curve")
    p_sched_solve.add_argument("positional_schedule", nargs="?", help="Positional path to schedule.yaml file")
    p_sched_solve.add_argument("-s", "--schedule-file", help="Path to schedule.yaml file")
    p_sched_solve.add_argument("-o", "--output", default="schedule.json", help="Target output schedule.json path")
    p_sched_solve.set_defaults(func=cmd_schedule_solve)

    p_sched_report = schedule_subparsers.add_parser("report", help="Display rich terminal schedule, milestone, and S-curve report")
    p_sched_report.add_argument("positional_result", nargs="?", help="Positional path to schedule.json file")
    p_sched_report.add_argument("-r", "--schedule-result", help="Path to schedule.json file")
    p_sched_report.set_defaults(func=cmd_schedule_report)

    p_sched_view = schedule_subparsers.add_parser("view", help="Generate standalone interactive HTML 4D schedule viewer")
    p_sched_view.add_argument("positional_schedule", nargs="?", help="Positional path to schedule.json file")
    p_sched_view.add_argument("-s", "--schedule-json", help="Path to schedule.json file")
    p_sched_view.add_argument("-m", "--model", help="Path to project.debim or project.yaml 3D BIM model file")
    p_sched_view.add_argument("-o", "--output", default="schedule.html", help="Target output schedule.html path")
    p_sched_view.add_argument("--open", dest="open_browser", action="store_true", help="Open generated HTML viewer in default browser")
    p_sched_view.set_defaults(func=cmd_schedule_view)

    # progress
    p_progress = subparsers.add_parser("progress", help="4D site scan progress tracking & EVM sync")
    progress_subparsers = p_progress.add_subparsers(dest="progress_subcommand")

    p_prog_sync = progress_subparsers.add_parser("sync", help="Synchronize 4D site scan point cloud with construction schedule")
    p_prog_sync.add_argument("positional_schedule", nargs="?", help="Positional path to schedule.yaml file")
    p_prog_sync.add_argument("-s", "--schedule", help="Path to schedule.yaml file")
    p_prog_sync.add_argument("--scan", required=True, help="Path to weekly site scan file (.ply)")
    p_prog_sync.add_argument("-d", "--date", required=True, help="Scan capture date (YYYY-MM-DD)")
    p_prog_sync.add_argument("-o", "--output", help="Output path for updated schedule.yaml")
    p_prog_sync.add_argument("-m", "--model", help="Path to 3D BIM model manifest file (.debim / project.yaml)")
    p_prog_sync.set_defaults(func=cmd_progress_sync)

    # ci
    p_ci = subparsers.add_parser("ci", help="GitHub Actions & PR Bot CI reporting commands")
    ci_subparsers = p_ci.add_subparsers(dest="ci_subcommand")

    p_ci_rep = ci_subparsers.add_parser("report", help="Generate PR compliance and QTO/Cost diff Markdown report")
    p_ci_rep.add_argument("--base", required=True, help="Path to Base branch project manifest (.debim / project.yaml)")
    p_ci_rep.add_argument("--head", required=True, help="Path to PR Head branch project manifest (.debim / project.yaml)")
    p_ci_rep.add_argument("-o", "--output", help="Target output file path to write PR Markdown report")
    p_ci_rep.add_argument("--rules", default="cg-v480", help="Pricing & QTO rules standard (default: 'cg-v480')")
    p_ci_rep.add_argument("-j", "--jurisdiction", default="th", help="Building control regulations jurisdiction (default: 'th')")
    p_ci_rep.set_defaults(func=cmd_ci_report)

    # mcp
    p_mcp = subparsers.add_parser("mcp", help="Start Model Context Protocol (MCP) server")
    p_mcp.set_defaults(func=cmd_mcp)

    # feedback (consent-first bug/DX reporting)
    p_feedback = subparsers.add_parser("feedback", help="Draft or submit sanitized bug/DX feedback to deBIM maintainers")
    p_feedback.add_argument("--title", required=True, help="Short title describing the bug, friction, or request")
    p_feedback.add_argument("--summary", "--body", dest="summary", required=True, help="Detailed explanation of what happened")
    p_feedback.add_argument("--category", choices=["bug", "dx", "schema", "feature"], default="dx", help="Feedback category")
    p_feedback.add_argument("--repro", help="Optional minimal .debim YAML snippet or command")
    p_feedback.add_argument("--error-code", help="Optional diagnostic code (e.g. E106_MISSING_PLACEMENT)")
    p_feedback.add_argument("-f", "--format", choices=["text", "json"], default="text", help="Output format")
    p_feedback.add_argument("--open", action="store_true", help="Open pre-filled GitHub Issue URL in default browser")
    p_feedback.add_argument("--submit", action="store_true", help="Submit issue via authenticated `gh` CLI (requires confirmation)")
    p_feedback.add_argument("-y", "--yes", action="store_true", help="Confirm submission after explicit user approval")
    p_feedback.set_defaults(func=cmd_feedback)

    # docs
    p_docs = subparsers.add_parser("docs", help="Interactive Class Directory documentation engine")
    p_docs.add_argument("--ai", action="store_true", help="Print compact single-page AI cheat sheet for authoring .debim manifests")
    p_docs.add_argument(
        "--domain",
        choices=["all", "arch", "struct", "mep", "infra"],
        default="all",
        help="Filter compact AI cheat sheet by domain (when used with --ai)",
    )
    p_docs.add_argument("-o", "--output", help="Optional output file path (when used with --ai)")
    p_docs.set_defaults(func=lambda a: cmd_docs_ai(a) if getattr(a, "ai", False) else p_docs.print_help())
    docs_subparsers = p_docs.add_subparsers(dest="docs_subcommand")

    p_docs_dir = docs_subparsers.add_parser("directory", help="Export interactive BIM Class Directory web app")
    p_docs_dir.add_argument("-o", "--output", default="dist/class_directory.html", help="Output HTML path")
    p_docs_dir.set_defaults(func=cmd_docs_directory)

    p_docs_view = docs_subparsers.add_parser("view", help=argparse.SUPPRESS)
    p_docs_view.add_argument("-o", "--output", default="dist/class_directory.html")
    p_docs_view.set_defaults(func=cmd_docs_directory)

    p_docs_build = docs_subparsers.add_parser("build", help="Generates complete interactive debim Class Directory static site")
    p_docs_build.add_argument("-o", "--output-dir", default="dist/docs", help="Output directory")
    p_docs_build.add_argument("-s", "--schema-version", default="IFC4", help="Target IFC Schema version")
    p_docs_build.set_defaults(func=cmd_docs_build)

    p_docs_serve = docs_subparsers.add_parser("serve", help="Local HTTP server to preview class encyclopedia", description="Spins up a local HTTP server to preview the class encyclopedia in the browser")
    p_docs_serve.add_argument("-d", "--docs-dir", default="dist/docs", help="Directory containing built docs site")
    p_docs_serve.add_argument("-p", "--port", type=int, default=8000, help="Port to serve preview")
    p_docs_serve.add_argument("--no-browser", action="store_true", help="Do not open web browser automatically")
    p_docs_serve.set_defaults(func=cmd_docs_serve)

    p_docs_ex = docs_subparsers.add_parser("exemplar", help="Generate exemplar .debim manifest")
    p_docs_ex.add_argument("-c", "--class-name", help="Target IFC class name or 'ALL'")
    p_docs_ex.add_argument("-o", "--output", help="Path to write generated exemplar YAML")
    p_docs_ex.add_argument("-f", "--format", default="yaml", help="Output format ('yaml' or 'json')")
    p_docs_ex.set_defaults(func=cmd_docs_exemplar)

    p_docs_exp = docs_subparsers.add_parser("export-data", help="Export complete exemplar manifests and Thai spec clauses")
    p_docs_exp.add_argument("-o", "--output-dir", default="dist/docs", help="Target output directory")
    p_docs_exp.set_defaults(func=cmd_docs_export_data)

    # calc (physical engineering calculations)
    register_calc_parser(subparsers)

    # resolution (AI-driven clash resolution & visual funnel engine)
    register_resolution_parser(subparsers)

    return parser


# --- App Wrapper for Typer Compatibility in tests & entrypoints ---

class AppWrapper:
    """Wrapper that emulates typer.Typer interface for backwards-compatibility in existing code/tests."""
    def __call__(self, args: Optional[List[str]] = None):
        return main(args)

    def invoke(self, args: Optional[List[str]] = None):
        return main(args)

app = AppWrapper()


def main(args: Optional[List[str]] = None):
    if args is None:
        raw_args = sys.argv[1:]
        # Hybrid Rust-first fast path for interactive/agent CLI invocations
        from debim.rust_bridge import try_dispatch_rust
        rc = try_dispatch_rust(raw_args)
        if rc is not None:
            sys.exit(rc)
    else:
        raw_args = list(args)

    parser = build_parser()
    parsed_args = parser.parse_args(raw_args)

    if parsed_args.version:
        console.print(DEBIM_BANNER)
        console.print(
            f"[bold cyan]debim[/bold cyan] version [bold green]{__version__}[/bold green] "
            f"| Developer: [bold #38bdf8]Prida Takon[/bold #38bdf8] ([dim]@PRIDA-TAKON[/dim])"
        )
        check_and_notify_updates(console=console, quiet=parsed_args.quiet, ctx=parsed_args)
        sys.exit(0)

    if not parsed_args.subcommand:
        console.print(DEBIM_BANNER)
        parser.print_help()
        check_and_notify_updates(console=console, quiet=parsed_args.quiet, ctx=parsed_args)
        sys.exit(0)

    # Check for sub-subcommands if not handled
    if parsed_args.subcommand == "cost" and hasattr(parsed_args, "cost_subcommand") and not parsed_args.cost_subcommand:
        # Ran `debim cost` directly
        pass
    elif parsed_args.subcommand == "scaffold" and not getattr(parsed_args, "scaffold_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)
    elif parsed_args.subcommand == "draw" and not getattr(parsed_args, "draw_subcommand", None):
        pass
    elif parsed_args.subcommand == "spec" and not getattr(parsed_args, "spec_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)
    elif parsed_args.subcommand == "docs" and not getattr(parsed_args, "docs_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)
    elif parsed_args.subcommand == "standards" and not getattr(parsed_args, "standards_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)
    elif parsed_args.subcommand == "scan" and not getattr(parsed_args, "scan_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)
    elif parsed_args.subcommand == "sync" and not getattr(parsed_args, "sync_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)
    elif parsed_args.subcommand == "urban" and not getattr(parsed_args, "urban_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)
    elif parsed_args.subcommand == "schedule" and not getattr(parsed_args, "schedule_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)
    elif parsed_args.subcommand == "progress" and not getattr(parsed_args, "progress_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)
    elif parsed_args.subcommand == "ci" and not getattr(parsed_args, "ci_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)
    elif parsed_args.subcommand == "calc" and not getattr(parsed_args, "calc_subcommand", None):
        parser.parse_args([parsed_args.subcommand, "--help"])
        sys.exit(0)

    check_and_notify_updates(console=console, quiet=parsed_args.quiet, ctx=parsed_args)

    if hasattr(parsed_args, "func"):
        parsed_args.func(parsed_args)
    else:
        parser.print_help()
        sys.exit(0)


if __name__ == "__main__":
    main()
