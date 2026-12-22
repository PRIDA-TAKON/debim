# AI Agent Guide — Production 2D DXF Compiler (`debim v2.3.0`)

Token-efficient reference for compiling, configuring, and verifying ISO-layered 2D DXF drawings from any `.debim` / `.ifc` model.

## 1. Quick Discovery (CLI Self-Service)

```bash
debim draw sheets                      # List all 42 supported sheets (A/S/E/SN/AC)
debim draw sheets --discipline A,S     # Filter by discipline
debim draw sheets --format json        # Structured JSON for AI agents
debim draw dxf --help                  # Flags, examples, config keys
```

## 2. Supported Sheet Matrix (42 Sheets)

| Discipline | Count | Sheet IDs |
|---|---|---|
| **A** (Architectural) | 15 | `A-001` Index, `A-101/102` Plans, `A-110` Roof, `A-121/122` RCP, `A-201..204` Elevations, `A-301/302` Sections, `A-401` Bath (1:25), `A-402` Stair (1:25), `A-601` Door/Window Schedule |
| **S** (Structural) | 9 | `S-001` Index, `S-101` Foundation, `S-102` Ground Beam, `S-103` Framing, `S-110` Roof Framing, `S-501` Footing, `S-502` Column, `S-503` Beam, `S-505` Stair Rebar |
| **E** (Electrical) | 7 | `E-001` Index, `E-101/102` Lighting, `E-111/112` Power, `E-601` SLD, `E-602` Load Schedule |
| **SN** (Sanitary) | 6 | `SN-001` Index, `SN-111/112` Water Supply, `SN-121/122` Drainage/Vent, `SN-601` Riser |
| **AC** (HVAC) | 5 | `AC-001` Index, `AC-101/102` AC Plans, `AC-601` Equipment Schedule, `AC-602` Riser |

## 3. Style, Title Block & Generic Config (`dxf_style_v2.yaml`)

Copy or edit `src/debim/templates/dxf_style_v2.yaml`:

```yaml
units: "m"                       # mm | cm | m | in | ft
paper:
  size: "A3"                     # A4 | A3 | A2 | A1 | A0
  orientation: "landscape"       # landscape | portrait
scale: "1:100"                   # Override per sheet under `sheets:`
overflow: "warn_clip"            # warn_clip | auto_fit | error

title_block:
  mode: "auto"                   # auto | builtin | byo
  A3: "templates/company_A3.dxf" # Supports ATTDEF tags & {{PLACEHOLDER}}

ceiling_plan:    { wet_grid_m: 0.60, exterior_slat_m: 0.30 }
bathroom_details: { floor_tile_m: 0.30, wall_tile_w_m: 0.60, wall_tile_h_m: 0.30, ceiling_height_m: 2.40 }
stair_details:   { default_riser_m: 0.175, default_tread_m: 0.28, main_bar: "DB12 @0.15m", step_bar: "RB9 @0.20m" }
rebar_specs:     { footing_bar: "DB12 @0.15m (บน/ล่าง)", col_main_bar: "4-DB12", beam_top_bar: "2-DB12" }
opening_specs:   { door_frame: "วงกบไม้เนื้อแข็ง/PVC", window_glass: "กระจกเขียวตัดแสง 5mm" }
```

- **Annotative Scale Engine:** `model_size = paper_mm × scale_den × mm_to_model` (`src/debim/draw/dxf_renderers/annotative.py`). Always yields consistent physical print text/dim/bubble/symbol sizes across `1:20`, `1:25`, `1:50`, `1:100`, `1:200`, and `NTS`.
- **Title Block Modes:**
  - `auto`: Use BYO DXF if found, else parametric Thai ISO border.
  - `builtin`: Always use parametric border.
  - `byo`: Require external DXF template; raises `[E_TITLE_BLOCK_MISSING]` with `Hint:` if missing.

## 4. Closed-Loop Compile & Verification

```bash
# 1. Compile target sheets
debim draw dxf -m project.debim --style src/debim/templates/dxf_style_v2.yaml --sheets A-001,A-101,A-401,A-402,A-601,S-505 -o _verify_dxf/

# 2. Deterministic 5-metric audit (must pass with 0 entities/WIPEOUT on layer "0")
python scripts/verify_dxf.py --dir _verify_dxf/ --strict-layers

# 3. Visual inspection via headless CADCraft CLI
cadcraft-cli.exe render _verify_dxf/A-101.dxf -o _verify_dxf/A-101.png --width 2400 --height 1700
```

## 5. Self-Healing Diagnostics Reference

| Code | Meaning | Fix (`Hint:`) |
|---|---|---|
| `W_SHEET_OVERFLOW` | Content exceeds printable area at sheet scale | Use suggested larger scale or bigger paper size, or `overflow: auto_fit`. |
| `W_NO_BATHROOM_FOUND` | No `IfcSpace` matched `bath`/`toilet`/`ห้องน้ำ` for `A-401` | Name/tag a bathroom space or set `bathroom_details.*`. |
| `W_NO_STAIR_FOUND` | No `IfcStair` in model for `A-402` / `S-505` | Add `IfcStair` or customize `stair_details.*`. |
| `W_NO_OPENING_FOUND` | No `IfcDoor`/`IfcWindow` for `A-601` | Add openings to populate schedule. |
| `E_TITLE_BLOCK_MISSING` | `title_block.mode: "byo"` template missing | Provide valid DXF path or switch to `auto` / `builtin`. |
