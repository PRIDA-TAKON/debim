# Material Specifications — Custom Design Residence (10m x 20m)

**Project Name:** Custom Design Residence (10m x 20m)
**Project ID:** PRJ-CUSTOM-10X20
**Date Generated:** 2027-01-01 01:55
**Engine:** debim Specification Compiler v1.0

---

## Project Information

- **Building Name:** Custom Design Residence (10m x 20m) (`PRJ-CUSTOM-10X20`)
- **Description:** Interactive step-by-step architectural design on a 10x20m vertical (portrait) plot at ground level +0.00m
- **Storeys/Levels:** Ground Level (+0.00), First Floor (+0.50), Second Floor (+3.50), Roof Level (+6.50)
- **Active Specification Packages:** 38
- **Referenced Materials Count:** 38

---

## Table of Contents

1. **Division 03 - Concrete**
   - 1.1 [CONC_STR_240 - Cast-in-Place Structural Concrete 240 ksc (24 MPa)](#section-1-1)
   - 1.2 [CONC_PILE - Precast Hexagonal Prestressed Concrete Pile (0.20m x 6.00m)](#section-1-2)
2. **Division 04 - Masonry**
   - 2.1 [WALL_EXT_BRICK - Exterior Masonry Wall 15cm (Plastered Both Sides)](#section-2-1)
   - 2.2 [WALL_INT_BLOCK - Interior AAC Lightweight Block Wall 10cm (Plastered Both Sides)](#section-2-2)
3. **Division 05 - Metals**
   - 3.1 [STEEL_SS400 - Structural Steel SS400 (Roof Framing, Stair Rail & Sliding Gate)](#section-3-1)
   - 3.2 [STAINLESS_STEEL - Stainless Steel Grade 304 Round Tube Railing](#section-3-2)
4. **Division 06 - Wood, Plastics, and Composites**
   - 4.1 [WOOD_POLE - Treated Round Timber Utility Pole (0.20m x 6.50m)](#section-4-1)
   - 4.2 [PLYWOOD_MARINE - Moisture-Resistant Plywood Backing 18mm](#section-4-2)
   - 4.3 [WOOD_PAINTED_SIDING - Painted Horizontal Wood Plank Gable Siding](#section-4-3)
5. **Division 07 - Thermal and Moisture Protection**
   - 5.1 [ROOF_TILE - Concrete Roof Tile (CPAC Monier)](#section-5-1)
6. **Division 08 - Openings**
   - 6.1 [WOOD_DOOR - Solid Wood Door Assembly (Frame, Leaf & Hardware)](#section-6-1)
   - 6.2 [ALUM_GLASS - Aluminum & Glazed Doors/Windows (6mm Clear Glass)](#section-6-2)
   - 6.3 [MIRROR_GLASS - Silvered Mirror Glass 6mm (Polished Edge)](#section-6-3)
7. **Division 09 - Finishes**
   - 7.1 [FLOOR_FINISH - Cement-Sand Floor Screed Topping (5cm Avg.)](#section-7-1)
   - 7.2 [GYPSUM_CEILING_9MM - Gypsum Board Ceiling 9mm on Galvanized Steel Frame](#section-7-2)
   - 7.3 [GYPSUM_CEILING_9MM_MR - Moisture-Resistant Gypsum Board Ceiling 9mm](#section-7-3)
   - 7.4 [GRANITO_TILE_30X60 - Granitto Wall Tile 30x60cm](#section-7-4)
   - 7.5 [GRANITO_TILE_60X60 - Granitto Floor Tile 60x60cm](#section-7-5)
   - 7.6 [WPC_CEILING_SLAT - Prefabricated WPC Wood Slat Ceiling on Box Steel Frame](#section-7-6)
8. **Division 12 - Furnishings**
   - 8.1 [KITCHEN_COUNTER_MAT - L-Shaped Kitchen Counter & Granite Top (Out of Scope)](#section-8-1)
   - 8.2 [WOOD_FURNITURE - Loose Wood Furniture (Out of Scope)](#section-8-2)
   - 8.3 [UPHOLSTERY_FABRIC - Upholstered Sofa & Beds (Out of Scope)](#section-8-3)
9. **Division 22 - Plumbing**
   - 9.1 [PVC_PIPE - Rigid PVC Water & Drainage Pipe Class 13.5 / 8.5](#section-9-1)
   - 9.2 [BRASS_BRONZE - Brass Valves, Water Meter & Automatic Pump](#section-9-2)
   - 9.3 [PE_WATER_TANK - PE Water Storage Tank 1,500L & Septic Tank 1,600L](#section-9-3)
   - 9.4 [CERAMIC_SANITARY - Vitreous China Sanitary Ware (WC & Wash Basin)](#section-9-4)
   - 9.5 [CHROME_BRASS - Chrome-Plated Brass Plumbing Fixtures](#section-9-5)
   - 9.6 [STAINLESS_SINK - Stainless Steel Drop-In Kitchen Sink (1 Bowl, 1 Drainer)](#section-9-6)
10. **Division 23 - Heating, Ventilating, and Air Conditioning (HVAC)**
   - 10.1 [COPPER_PIPE - Insulated Copper Refrigerant Piping](#section-10-1)
   - 10.2 [HVAC_UNIT - Split-Type Inverter Air Conditioner & Exhaust Fans](#section-10-2)
11. **Division 26 - Electrical**
   - 11.1 [ELEC_CABLE_TBD - Electric Meter & Main Feeder Cable [needs_review: cable size TBD]](#section-11-1)
   - 11.2 [CONDUIT_PVC - Electrical uPVC Conduit Class 8.5](#section-11-2)
   - 11.3 [PLASTIC_PVC - Wiring Devices & Main Consumer Unit (Switches, Outlets, DB)](#section-11-3)
   - 11.4 [LED_DOWNLIGHT - Recessed LED Downlight Fixture](#section-11-4)
12. **Division 31 - Earthwork**
   - 12.1 [GROUND_SOIL - Existing Site Ground Plane +0.00m (Out of Scope)](#section-12-1)
13. **Division 32 - Exterior Improvements**
   - 13.1 [CONCRETE_ROAD - Public Concrete Pavement 280 ksc (Out of Scope)](#section-13-1)
14. **Division 33 - Utilities**
   - 14.1 [CONCRETE_PIPE - Reinforced Concrete Drainage Pipe & Precast Manholes](#section-14-1)
15. **Division 99 - Division 99**
   - 15.1 [CONC_SLAB - Reinforced Concrete Slab 240 ksc](#section-15-1)

---

## Detailed Material Specifications

### Division 03: Division 03 - Concrete

#### <a id='section-1-1'></a>1.1 CONC_STR_240 - Cast-in-Place Structural Concrete 240 ksc (24 MPa)

- **Specification ID:** `CONC_STR_240`
- **Material Name:** Cast-in-Place Structural Concrete 240 ksc (24 MPa)
- **MasterFormat Code:** `03 30 00 - Cast-in-Place Concrete`
- **Installed Elements:** `F1-X2-Y2_7`, `F1-X4_5-Y2_7`, `F1-X8-Y2_7`, `F1-X4_5-Y5`, `F1-X8-Y5`, `F1-X2-Y8`, `F1-X5-Y8`, `F1-X8-Y8`, `F1-X2-Y11`, `F1-X5-Y11`, `F1-X8-Y11`, `F1-X2-Y14_5`, `F1-X5-Y14_5`, `F1-X8-Y14_5`, `F1-X2-Y17_5`, `F1-X5-Y17_5`, `F1-X8-Y17_5`, `C-GND-X2-Y2_7`, `C-GND-X4_5-Y2_7`, `C-GND-X8-Y2_7`, `C-GND-X4_5-Y5`, `C-GND-X8-Y5`, `C-GND-X2-Y8`, `C-GND-X5-Y8`, `C-GND-X8-Y8`, `C-GND-X2-Y11`, `C-GND-X5-Y11`, `C-GND-X8-Y11`, `C-GND-X2-Y14_5`, `C-GND-X5-Y14_5`, `C-GND-X8-Y14_5`, `C-GND-X2-Y17_5`, `C-GND-X5-Y17_5`, `C-GND-X8-Y17_5`, `C-FL1-X2-Y2_7`, `C-FL1-X4_5-Y2_7`, `C-FL1-X8-Y2_7`, `C-FL1-X4_5-Y5`, `C-FL1-X8-Y5`, `C-FL1-X2-Y8`, `C-FL1-X5-Y8`, `C-FL1-X8-Y8`, `C-FL1-X2-Y11`, `C-FL1-X5-Y11`, `C-FL1-X8-Y11`, `C-FL1-X2-Y14_5`, `C-FL1-X5-Y14_5`, `C-FL1-X8-Y14_5`, `C-FL1-X2-Y17_5`, `C-FL1-X5-Y17_5`, `C-FL1-X8-Y17_5`, `C-FL2-X2-Y8`, `C-FL2-X5-Y8`, `C-FL2-X8-Y8`, `C-FL2-X2-Y11`, `C-FL2-X5-Y11`, `C-FL2-X8-Y11`, `C-FL2-X2-Y14_5`, `C-FL2-X5-Y14_5`, `C-FL2-X8-Y14_5`, `C-FL2-X2-Y17_5`, `C-FL2-X5-Y17_5`, `C-FL2-X8-Y17_5`, `B-FL1-Y2_7-A`, `B-FL1-Y2_7-B`, `B-FL1-Y5-B`, `B-FL1-Y8-A`, `B-FL1-Y8-B`, `B-FL1-Y11-A`, `B-FL1-Y11-B`, `B-FL1-Y14_5-A`, `B-FL1-Y14_5-B`, `B-FL1-Y17_5-A`, `B-FL1-Y17_5-B`, `B-FL1-X2-1`, `B-FL1-X2-2`, `B-FL1-X2-3`, `B-FL1-X2-4`, `B-FL1-X4_5-1`, `B-FL1-X4_5-2`, `B-FL1-X5-2`, `B-FL1-X5-3`, `B-FL1-X5-4`, `B-FL1-X8-0`, `B-FL1-X8-1`, `B-FL1-X8-2`, `B-FL1-X8-3`, `B-FL1-X8-4`, `B-FL2-Y2_7-A`, `B-FL2-Y2_7-B`, `B-FL2-Y5-B`, `B-FL2-X2-1`, `B-FL2-X4_5-1`, `B-FL2-X4_5-2`, `B-FL2-X8-0`, `B-FL2-X8-1`, `B-FL2-Y8-A`, `B-FL2-Y8-B`, `B-FL2-Y11-A`, `B-FL2-Y11-B`, `B-FL2-Y14_5-A`, `B-FL2-Y14_5-B`, `B-FL2-Y17_5-A`, `B-FL2-Y17_5-B`, `B-FL2-X2-2`, `B-FL2-X2-3`, `B-FL2-X2-4`, `B-FL2-X5-2`, `B-FL2-X5-3`, `B-FL2-X5-4`, `B-FL2-X6-3-VOID`, `B-FL2-X8-2`, `B-FL2-X8-3`, `B-FL2-X8-4`, `B-ROOF-Y8-A`, `B-ROOF-Y8-B`, `B-ROOF-Y11-A`, `B-ROOF-Y11-B`, `B-ROOF-Y14_5-A`, `B-ROOF-Y14_5-B`, `B-ROOF-Y17_5-A`, `B-ROOF-Y17_5-B`, `B-ROOF-X2-2`, `B-ROOF-X2-3`, `B-ROOF-X2-4`, `B-ROOF-X5-2`, `B-ROOF-X5-3`, `B-ROOF-X5-4`, `B-ROOF-X8-2`, `B-ROOF-X8-3`, `B-ROOF-X8-4`, `STR-SLAB-FL1-PARK`, `STR-SLAB-FL1-PORCH`, `STR-SLAB-FL1-PORCH-STEP`, `STR-SLAB-FL1-LIVING`, `STR-SLAB-FL1-MAIN-FRONT`, `STR-SLAB-FL1-MAIN-EAST`, `STR-SLAB-FL1-BATH1`, `STR-SLAB-FL1-REAR-YARD`, `SLAB-GND-APRON-WEST`, `SLAB-GND-APRON-EAST`, `SLAB-GND-APRON-FRONT`, `SLAB-GND-APRON-REAR`, `STEP-FL1-REAR-YARD-PERIMETER`, `STR-SLAB-FL2-FRONT`, `STR-SLAB-FL2-MID`, `STR-SLAB-FL2-BATH2`, `STR-SLAB-FL2-STAIR-TOP`, `STR-SLAB-FL2-REAR`, `STR-SLAB-FL2-BALC-1`, `STR-SLAB-FL2-BALC-2`, `STR-SLAB-FL2-BALC-3`, `STR-SLAB-FL2-BALC-4`, `STAIR-MAIN-01`, `B-FL2-BALC1-S`, `B-FL2-BALC1-N`, `B-FL2-BALC1-W`, `B-FL2-BALC2-S`, `B-FL2-BALC2-N`, `B-FL2-BALC2-E`, `B-FL2-BALC3-S`, `B-FL2-BALC3-N`, `B-FL2-BALC3-W`, `B-FL2-BALC4-S`, `B-FL2-BALC4-N`, `B-FL2-BALC4-E`, `CURB-FL2-BALC1-S`, `CURB-FL2-BALC1-W`, `CURB-FL2-BALC1-N`, `CURB-FL2-BALC2-S`, `CURB-FL2-BALC2-E`, `CURB-FL2-BALC2-N`, `CURB-FL2-BALC3-S`, `CURB-FL2-BALC3-W`, `CURB-FL2-BALC3-N`, `CURB-FL2-BALC4-S`, `CURB-FL2-BALC4-E`, `CURB-FL2-BALC4-N`

**Industry Standards & Compliance:**
  - **ASTM:** ASTM C94 / ACI 318

**Execution & Specification Clauses:**
##### General Properties
- Ready-mixed structural concrete with minimum 28-day cylinder compressive strength fc' = 240 ksc (24 MPa).
- Slump 100 +/- 25 mm for footings, columns, beams, slabs, and stairs.
- Deformed reinforcing bars DB (SD40, TIS 24-2559) and round bars RB (SR24, TIS 20-2559).
##### Surface Preparation
- Verify formwork alignment, rebar placement, and concrete cover per structural drawings.
- Clean formwork interior free of debris, soil, and standing water before placement.
##### Application System
- Place continuously and consolidate with mechanical vibrators to eliminate honeycombing.
- Cure continuously for minimum 7 days after stripping formwork.

---

#### <a id='section-1-2'></a>1.2 CONC_PILE - Precast Hexagonal Prestressed Concrete Pile (0.20m x 6.00m)

- **Specification ID:** `CONC_PILE`
- **Material Name:** Precast Hexagonal Prestressed Concrete Pile (0.20m x 6.00m)
- **MasterFormat Code:** `03 41 00 - Precast Structural Concrete`
- **Installed Elements:** `F1-X2-Y2_7`, `F1-X4_5-Y2_7`, `F1-X8-Y2_7`, `F1-X4_5-Y5`, `F1-X8-Y5`, `F1-X2-Y8`, `F1-X5-Y8`, `F1-X8-Y8`, `F1-X2-Y11`, `F1-X5-Y11`, `F1-X8-Y11`, `F1-X2-Y14_5`, `F1-X5-Y14_5`, `F1-X8-Y14_5`, `F1-X2-Y17_5`, `F1-X5-Y17_5`, `F1-X8-Y17_5`

**Execution & Specification Clauses:**
##### General Properties
- Precast prestressed hexagonal pile, nominal size 0.20m x 6.00m per segment.
- Minimum concrete cylinder strength 350 ksc.
##### Surface Preparation
- Survey and stake exact pile centerlines per foundation layout.
##### Application System
- Drive or hydraulically press to target depth or last-10-blows set approved by the structural engineer.
- Cut and chip pile heads and embed dowel bars into RC footings.

---

### Division 04: Division 04 - Masonry

#### <a id='section-2-1'></a>2.1 WALL_EXT_BRICK - Exterior Masonry Wall 15cm (Plastered Both Sides)

- **Specification ID:** `WALL_EXT_BRICK`
- **Material Name:** Exterior Masonry Wall 15cm (Plastered Both Sides)
- **MasterFormat Code:** `04 22 00 - Concrete Unit Masonry`
- **Installed Elements:** `W-FL1-EXT-HALL-FRONT`, `W-FL1-EXT-LIV-LEFT`, `W-FL1-EXT-LIV-FRONT`, `W-FL2-EXT-LIV-GABLE`, `W-FL1-EXT-LIV-RIGHT`, `W-FL1-EXT-LEFT`, `W-FL1-EXT-RIGHT`, `W-FL1-EXT-REAR`, `W-FL2-EXT-FRONT`, `W-FL2-EXT-REAR`, `W-FL2-EXT-LEFT`, `W-FL2-EXT-RIGHT`

**Execution & Specification Clauses:**
##### General Properties
- Nominal 150mm plastered exterior masonry wall with RC lintels and stiffener columns at all openings and max 3.00m spacing.
- Waterproofed cement-sand plaster, average 15mm thickness per face.
##### Surface Preparation
- Pre-dampen masonry units before laying; roughen and dampen RC column/beam contact faces before plastering.
##### Application System
- Lay plumb and level in running bond; apply 2-coat plaster finish and allow curing before alkali-resistant primer.

---

#### <a id='section-2-2'></a>2.2 WALL_INT_BLOCK - Interior AAC Lightweight Block Wall 10cm (Plastered Both Sides)

- **Specification ID:** `WALL_INT_BLOCK`
- **Material Name:** Interior AAC Lightweight Block Wall 10cm (Plastered Both Sides)
- **MasterFormat Code:** `04 22 00 - Concrete Unit Masonry`
- **Installed Elements:** `W-FL1-INT-Y11`, `W-FL1-INT-X4`, `W-FL1-INT-X6`, `W-FL2-INT-X5-FRONT`, `W-FL2-INT-Y11`, `W-FL2-INT-X4`, `W-FL2-INT-Y14_5`, `W-FL2-INT-X5-REAR`, `WALL-FENCE-WEST`, `WALL-FENCE-EAST`, `WALL-FENCE-NORTH`, `WALL-FENCE-SOUTH`

**Execution & Specification Clauses:**
##### General Properties
- 75mm AAC blocks laid with thin-bed polymer-modified mortar and plastered 12.5mm per side (100mm nominal total).
##### Surface Preparation
- Brush dust off blocks and install steel wall ties into RC columns every 400-500mm.
##### Application System
- Lay with approved thin-bed adhesive, plaster both sides with AAC-compatible render, and reinforce column-wall joints with fiberglass mesh.

---

### Division 05: Division 05 - Metals

#### <a id='section-3-1'></a>3.1 STEEL_SS400 - Structural Steel SS400 (Roof Framing, Stair Rail & Sliding Gate)

- **Specification ID:** `STEEL_SS400`
- **Material Name:** Structural Steel SS400 (Roof Framing, Stair Rail & Sliding Gate)
- **MasterFormat Code:** `05 12 00 - Structural Steel Framing`
- **Installed Elements:** `RL-FL2-STAIR`, `SC-FRONT-X2-Y2_7`, `SC-FRONT-X5-Y2_7`, `SC-FRONT-X8-Y2_7`, `SC-FRONT-X5-Y5`, `SC-FRONT-X8-Y5`, `SC-ROOF-X2-Y8`, `SC-ROOF-X5-Y8`, `SC-ROOF-X8-Y8`, `SC-ROOF-X2-Y11`, `SC-ROOF-X5-Y11`, `SC-ROOF-X8-Y11`, `SC-ROOF-X2-Y14_5`, `SC-ROOF-X5-Y14_5`, `SC-ROOF-X8-Y14_5`, `SC-ROOF-X2-Y17_5`, `SC-ROOF-X5-Y17_5`, `SC-ROOF-X8-Y17_5`, `SB-FRONT-Y2_7-A`, `SB-FRONT-Y2_7-B`, `SB-FRONT-Y5-B`, `SB-FRONT-X2-1`, `SB-FRONT-X8-0`, `SB-FRONT-X8-1`, `SB-ROOF-Y8-A`, `SB-ROOF-Y8-B`, `SB-ROOF-Y11-A`, `SB-ROOF-Y11-B`, `SB-ROOF-Y14_5-A`, `SB-ROOF-Y14_5-B`, `SB-ROOF-Y17_5-A`, `SB-ROOF-Y17_5-B`, `SB-ROOF-X2-2`, `SB-ROOF-X2-3`, `SB-ROOF-X2-4`, `SB-ROOF-X5-2`, `SB-ROOF-X5-3`, `SB-ROOF-X5-4`, `SB-ROOF-X8-2`, `SB-ROOF-X8-3`, `SB-ROOF-X8-4`, `WALL-FENCE-SOUTH`, `CB-EAVE-FRONT-X2`, `CB-EAVE-FRONT-X5`, `CB-EAVE-FRONT-X8`, `B-EAVE-FRONT`

**Industry Standards & Compliance:**
  - **ASTM:** ASTM A36

**Execution & Specification Clauses:**
##### General Properties
- Hot-rolled/cold-formed structural steel sections and hollow tubes, minimum yield strength Fy = 235 MPa (2,400 ksc).
##### Surface Preparation
- Wire-brush and degrease all steel surfaces; grind weld spatter smooth before priming.
##### Application System
- Weld continuously per structural drawings; apply 2 coats zinc-phosphate/red-oxide primer and 2 coats enamel topcoat.

---

#### <a id='section-3-2'></a>3.2 STAINLESS_STEEL - Stainless Steel Grade 304 Round Tube Railing

- **Specification ID:** `STAINLESS_STEEL`
- **Material Name:** Stainless Steel Grade 304 Round Tube Railing
- **MasterFormat Code:** `05 52 13 - Pipe and Tube Railings`
- **Installed Elements:** `RL-FL2-BALC1`, `RL-FL2-BALC2`, `RL-FL2-BALC3`, `RL-FL2-BALC4`

**Execution & Specification Clauses:**
##### General Properties
- Grade 304 stainless steel round tube railings for second-floor balconies, minimum height 0.90m.
##### Surface Preparation
- Check anchor baseplate alignment against RC slab/beam edges.
##### Application System
- TIG-weld all joints continuously, polish welds to match finish, and seal baseplate penetrations.

---

### Division 06: Division 06 - Wood, Plastics, and Composites

#### <a id='section-4-1'></a>4.1 WOOD_POLE - Treated Round Timber Utility Pole (0.20m x 6.50m)

- **Specification ID:** `WOOD_POLE`
- **Material Name:** Treated Round Timber Utility Pole (0.20m x 6.50m)
- **MasterFormat Code:** `06 13 00 - Heavy Timber Construction`
- **Installed Elements:** `POLE-ELEC-WOOD-01`

**Execution & Specification Clauses:**
##### General Properties
- Pressure-treated round timber utility pole, 0.20m dia x 6.50m length, supporting incoming electrical service drop.
##### Surface Preparation
- Excavate pole socket and pour concrete collar footing.
##### Application System
- Plumb pole vertically and mount electrical rack, insulators, and underground riser conduit.

---

#### <a id='section-4-2'></a>4.2 PLYWOOD_MARINE - Moisture-Resistant Plywood Backing 18mm

- **Specification ID:** `PLYWOOD_MARINE`
- **Material Name:** Moisture-Resistant Plywood Backing 18mm
- **MasterFormat Code:** `06 16 00 - Sheathing`
- **Installed Elements:** `PLY-FL1-BATH1-BACKING`, `PLY-FL2-BATH2-BACKING`

**Execution & Specification Clauses:**
##### General Properties
- 18mm moisture-resistant plywood backing panel for bathroom mirrors and wall-mounted accessories.
##### Surface Preparation
- Seal all cut edges against moisture prior to installation.
##### Application System
- Fix plumb to masonry wall using stainless steel screws and anchors.

---

#### <a id='section-4-3'></a>4.3 WOOD_PAINTED_SIDING - Painted Horizontal Wood Plank Gable Siding

- **Specification ID:** `WOOD_PAINTED_SIDING`
- **Material Name:** Painted Horizontal Wood Plank Gable Siding
- **MasterFormat Code:** `06 42 00 - Wood Paneling`
- **Installed Elements:** `GABLE-BACKING-FRONT`, `GABLE-SIDING-FRONT-01`, `GABLE-SIDING-FRONT-02`, `GABLE-SIDING-FRONT-03`, `GABLE-SIDING-FRONT-04`, `GABLE-SIDING-FRONT-05`, `GABLE-SIDING-FRONT-06`, `GABLE-SIDING-FRONT-07`, `GABLE-SIDING-FRONT-08`, `GABLE-SIDING-FRONT-09`

**Execution & Specification Clauses:**
##### General Properties
- Exterior-grade horizontal lap siding planks installed on the front roof gable.
##### Surface Preparation
- Install backing panel and galvanized steel furring frame level and true.
##### Application System
- Fix planks overlapping from bottom up; fill fastener heads and apply 2 coats exterior acrylic paint.

---

### Division 07: Division 07 - Thermal and Moisture Protection

#### <a id='section-5-1'></a>5.1 ROOF_TILE - Concrete Roof Tile (CPAC Monier)

- **Specification ID:** `ROOF_TILE`
- **Material Name:** Concrete Roof Tile (CPAC Monier)
- **MasterFormat Code:** `07 32 16 - Concrete Roof Tiles`
- **Installed Elements:** `ROOF-MAIN-HIP`, `ROOF-FRONT-GABLE`

**Execution & Specification Clauses:**
##### General Properties
- Interlocking concrete roof tiles complete with dry ridge/hip caps, fiber-cement fascia boards, and reflective foil insulation.
##### Surface Preparation
- Verify steel purlin spacing and alignment per manufacturer installation manual.
##### Application System
- Lay tiles from eaves to ridge in staggered bond, screw-fasten per wind-uplift schedule, and install dry ridge system.

---

### Division 08: Division 08 - Openings

#### <a id='section-6-1'></a>6.1 WOOD_DOOR - Solid Wood Door Assembly (Frame, Leaf & Hardware)

- **Specification ID:** `WOOD_DOOR`
- **Material Name:** Solid Wood Door Assembly (Frame, Leaf & Hardware)
- **MasterFormat Code:** `08 14 00 - Wood Doors`
- **Installed Elements:** `W-FL1-EXT-HALL-FRONT`, `W-FL1-EXT-LIV-FRONT`, `W-FL1-EXT-REAR`, `W-FL1-INT-Y11`, `W-FL2-INT-X5-FRONT`, `W-FL2-INT-X4`, `W-FL2-INT-Y14_5`

**Execution & Specification Clauses:**
##### General Properties
- Single/double swing solid wood door with hardwood/WPC frame, 3 stainless hinges, and lever lockset.
##### Surface Preparation
- Verify rough opening width, height, plumb, and square.
##### Application System
- Anchor frame securely, fill perimeter gap with PU foam or mortar, and adjust leaf for smooth latching.

---

#### <a id='section-6-2'></a>6.2 ALUM_GLASS - Aluminum & Glazed Doors/Windows (6mm Clear Glass)

- **Specification ID:** `ALUM_GLASS`
- **Material Name:** Aluminum & Glazed Doors/Windows (6mm Clear Glass)
- **MasterFormat Code:** `08 51 13 - Aluminum Windows`
- **Installed Elements:** `W-FL1-EXT-LIV-LEFT`, `W-FL1-EXT-RIGHT`, `W-FL2-EXT-LEFT`, `W-FL2-EXT-RIGHT`

**Execution & Specification Clauses:**
##### General Properties
- Powder-coated aluminum frames (1.5mm min wall thickness) glazed with 6mm clear tempered/tinted glass and hardware.
##### Surface Preparation
- Inspect plaster reveals and sills for levelness and drainage slope.
##### Application System
- Fasten outer frame plumb and seal entire exterior perimeter with neutral-cure silicone sealant.

---

#### <a id='section-6-3'></a>6.3 MIRROR_GLASS - Silvered Mirror Glass 6mm (Polished Edge)

- **Specification ID:** `MIRROR_GLASS`
- **Material Name:** Silvered Mirror Glass 6mm (Polished Edge)
- **MasterFormat Code:** `08 83 00 - Mirrors`
- **Installed Elements:** `MIR-FL1-BATH1-MIRROR`, `MIR-FL2-BATH2-MIRROR`

**Execution & Specification Clauses:**
##### General Properties
- Copper-free silvered mirror glass, 6mm thick with flat polished edges, mounted above bathroom basins.
##### Surface Preparation
- Ensure moisture-resistant plywood backing is clean, dry, and flat.
##### Application System
- Mount using neutral mirror adhesive and stainless steel retainer clips.

---

### Division 09: Division 09 - Finishes

#### <a id='section-7-1'></a>7.1 FLOOR_FINISH - Cement-Sand Floor Screed Topping (5cm Avg.)

- **Specification ID:** `FLOOR_FINISH`
- **Material Name:** Cement-Sand Floor Screed Topping (5cm Avg.)
- **MasterFormat Code:** `09 05 61 - Common Work Results for Flooring`
- **Installed Elements:** `SLAB-FL1-PARK`, `SLAB-FL1-PORCH`, `SLAB-FL1-PORCH-STEP-TOP`, `SLAB-FL1-LIVING`, `SLAB-FL1-MAIN-FRONT`, `SLAB-FL1-MAIN-EAST`, `SLAB-FL1-BATH1`, `SLAB-FL1-REAR-YARD`, `SLAB-FL2-FRONT`, `SLAB-FL2-MID`, `SLAB-FL2-BATH2`, `SLAB-FL2-STAIR-TOP`, `SLAB-FL2-REAR`, `SLAB-FL2-BALC-1`, `SLAB-FL2-BALC-2`, `SLAB-FL2-BALC-3`, `SLAB-FL2-BALC-4`

**Execution & Specification Clauses:**
##### General Properties
- Non-structural cement-sand screed topping, average 50mm thickness, to receive floor finishes (no structural rebar).
##### Surface Preparation
- Clean RC slab substrate and apply bonding agent before pouring screed.
##### Application System
- Screed to finished floor level and slope wet areas, balconies, and parking bay toward floor drains.

---

#### <a id='section-7-2'></a>7.2 GYPSUM_CEILING_9MM - Gypsum Board Ceiling 9mm on Galvanized Steel Frame

- **Specification ID:** `GYPSUM_CEILING_9MM`
- **Material Name:** Gypsum Board Ceiling 9mm on Galvanized Steel Frame
- **MasterFormat Code:** `09 29 00 - Gypsum Board`
- **Installed Elements:** `CEIL-FL1-LIVING`, `CEIL-FL1-HALL1`, `CEIL-FL1-DINING`, `CEIL-FL1-KITCHEN`, `CEIL-FL2-BED1`, `CEIL-FL2-HALL2-FRONT`, `CEIL-FL2-HALL2-MID`, `CEIL-FL2-STAIR2`, `CEIL-FL2-BED3`, `CEIL-FL2-BED4`

**Execution & Specification Clauses:**
##### General Properties
- 9mm standard recessed-edge gypsum board suspended on galvanized C-line steel framing.
##### Surface Preparation
- Complete and test all MEP services above ceiling before boarding.
##### Application System
- Screw-fix panels, tape and skim joints in 3 coats, sand smooth, prime, and apply 2 coats matte ceiling paint.

---

#### <a id='section-7-3'></a>7.3 GYPSUM_CEILING_9MM_MR - Moisture-Resistant Gypsum Board Ceiling 9mm

- **Specification ID:** `GYPSUM_CEILING_9MM_MR`
- **Material Name:** Moisture-Resistant Gypsum Board Ceiling 9mm
- **MasterFormat Code:** `09 29 00 - Gypsum Board`
- **Installed Elements:** `CEIL-FL1-BATH1`, `CEIL-FL2-BATH2`

**Execution & Specification Clauses:**
##### General Properties
- 9mm green moisture-resistant gypsum board for ground- and second-floor bathrooms.
##### Surface Preparation
- Inspect exhaust ducting and access hatches above ceiling before closing.
##### Application System
- Install on galvanized steel framing, finish joints with MR compound, prime, and apply 2 coats anti-fungal paint.

---

#### <a id='section-7-4'></a>7.4 GRANITO_TILE_30X60 - Granitto Wall Tile 30x60cm

- **Specification ID:** `GRANITO_TILE_30X60`
- **Material Name:** Granitto Wall Tile 30x60cm
- **MasterFormat Code:** `09 30 13 - Ceramic Tiling`
- **Installed Elements:** `TILE-FL1-BATH1-WALL-LEFT`, `TILE-FL1-BATH1-WALL-RIGHT`, `TILE-FL1-BATH1-WALL-NORTH`, `TILE-FL1-BATH1-WALL-SOUTH-L`, `TILE-FL1-BATH1-WALL-SOUTH-R`, `TILE-FL1-BATH1-WALL-SOUTH-TOP`, `TILE-FL2-BATH2-WALL-LEFT`, `TILE-FL2-BATH2-WALL-SOUTH`, `TILE-FL2-BATH2-WALL-NORTH`, `TILE-FL2-BATH2-WALL-RIGHT-S`, `TILE-FL2-BATH2-WALL-RIGHT-N`, `TILE-FL2-BATH2-WALL-RIGHT-TOP`

**Execution & Specification Clauses:**
##### General Properties
- Low-absorption granitto wall tile, 300x600mm, for bathroom wet walls.
##### Surface Preparation
- Verify wall plaster is plumb and square; apply waterproofing up to 1.80m in shower zones.
##### Application System
- Fix with vertical-grade tile adhesive, finish external corners with trim strips, and grout with anti-fungal grout.

---

#### <a id='section-7-5'></a>7.5 GRANITO_TILE_60X60 - Granitto Floor Tile 60x60cm

- **Specification ID:** `GRANITO_TILE_60X60`
- **Material Name:** Granitto Floor Tile 60x60cm
- **MasterFormat Code:** `09 30 13 - Ceramic Tiling`
- **Installed Elements:** `COV-FL1-BATH1-FLOOR`, `COV-FL1-REAR-YARD-FLOOR`, `COV-FL2-BATH2-FLOOR`

**Execution & Specification Clauses:**
##### General Properties
- Rectified porcelain/granitto floor tile, 600x600mm, slip-resistant finish (R10+) for bathrooms and rear yard.
##### Surface Preparation
- Apply flexible waterproofing membrane in wet areas and verify flood test before tiling.
##### Application System
- Set with polymer-modified tile adhesive, 2mm joint spacing, and anti-fungal cementitious grout.

---

#### <a id='section-7-6'></a>7.6 WPC_CEILING_SLAT - Prefabricated WPC Wood Slat Ceiling on Box Steel Frame

- **Specification ID:** `WPC_CEILING_SLAT`
- **Material Name:** Prefabricated WPC Wood Slat Ceiling on Box Steel Frame
- **MasterFormat Code:** `09 54 26 - Suspended Wood Ceilings`
- **Installed Elements:** `CEIL-EAVE-MAIN-WEST`, `CEIL-EAVE-MAIN-EAST`, `CEIL-EAVE-MAIN-SOUTH`, `CEIL-EAVE-MAIN-NORTH`, `CEIL-EAVE-FRONT-WEST`, `CEIL-EAVE-FRONT-EAST`, `CEIL-EAVE-FRONT-SOUTH`

**Execution & Specification Clauses:**
##### General Properties
- Weather- and termite-resistant WPC wood slat soffit panels mounted on painted box-steel framing.
##### Surface Preparation
- Install steel sub-frame at specified centers with insect mesh behind ventilation gaps.
##### Application System
- Fasten slats with uniform shadow gaps and cap perimeters with matching trim.

---

### Division 12: Division 12 - Furnishings

#### <a id='section-8-1'></a>8.1 KITCHEN_COUNTER_MAT - L-Shaped Kitchen Counter & Granite Top (Out of Scope)

- **Specification ID:** `KITCHEN_COUNTER_MAT`
- **Material Name:** L-Shaped Kitchen Counter & Granite Top (Out of Scope)
- **MasterFormat Code:** `12 35 30 - Residential Casework`
- **Installed Elements:** `FURN-FL1-KIT-COUNTER-L1`, `FURN-FL1-KIT-COUNTER-L2`

**Execution & Specification Clauses:**
##### General Properties
- Built-in kitchen counter casework (excluded from base construction cost; priced separately as interior fit-out).

---

#### <a id='section-8-2'></a>8.2 WOOD_FURNITURE - Loose Wood Furniture (Out of Scope)

- **Specification ID:** `WOOD_FURNITURE`
- **Material Name:** Loose Wood Furniture (Out of Scope)
- **MasterFormat Code:** `12 50 00 - Furniture`
- **Installed Elements:** `FURN-FL1-LIV-COFFEE-TABLE`, `FURN-FL1-DIN-TABLE`, `FURN-FL1-DIN-CHAIR-1`, `FURN-FL1-DIN-CHAIR-2`, `FURN-FL1-DIN-CHAIR-3`, `FURN-FL1-DIN-CHAIR-4`

**Execution & Specification Clauses:**
##### General Properties
- Coffee table, dining table, and chairs (excluded from construction cost total).

---

#### <a id='section-8-3'></a>8.3 UPHOLSTERY_FABRIC - Upholstered Sofa & Beds (Out of Scope)

- **Specification ID:** `UPHOLSTERY_FABRIC`
- **Material Name:** Upholstered Sofa & Beds (Out of Scope)
- **MasterFormat Code:** `12 52 00 - Seating & Bedding`
- **Installed Elements:** `FURN-FL1-LIV-SOFA`, `FURN-FL2-BED1-BED`, `FURN-FL2-BED3-BED`, `FURN-FL2-BED4-BED`

**Execution & Specification Clauses:**
##### General Properties
- Living room sofa and bedroom beds (excluded from construction cost total).

---

### Division 22: Division 22 - Plumbing

#### <a id='section-9-1'></a>9.1 PVC_PIPE - Rigid PVC Water & Drainage Pipe Class 13.5 / 8.5

- **Specification ID:** `PVC_PIPE`
- **Material Name:** Rigid PVC Water & Drainage Pipe Class 13.5 / 8.5
- **MasterFormat Code:** `22 11 16 - Domestic Water Piping`
- **Installed Elements:** `WTR-MAIN-4IN`, `WTR-TEE-4X2`, `WTR-BR-2IN-01`, `WTR-STUB-2IN`, `PIPE-CW-MAIN-DROP`, `PIPE-CW-MAIN-WEST-YARD`, `PIPE-CW-MAIN-TURN-TANK`, `PIPE-CW-MAIN-RISER-TANK`, `PIPE-CW-TANK-TO-PUMP`, `PIPE-CW-PUMP-TO-WEST`, `PIPE-CW-PUMP-TO-FL1-BATH`, `PIPE-CW-FL1-BASIN-BRANCH`, `PIPE-CW-FL1-KITCHEN-BRANCH`, `PIPE-CW-RISER-FL1-FL2`, `PIPE-CW-FL2-BATH2-HEADER`, `PIPE-CW-FL2-BASIN-BRANCH`, `PIPE-CW-FL2-SHOWER-RISER`, `PIPE-SOIL-FL2-WC-BRANCH`, `PIPE-SOIL-FL1-WC-BRANCH`, `PIPE-SOIL-FL2-WC-STACK`, `PIPE-SOIL-FL1-WC-TO-SAT`, `PIPE-SOIL-SAT-TO-WEST`, `PIPE-SOIL-SAT-TO-MH01`, `PIPE-WASTE-FL1-BASIN-BRANCH`, `PIPE-WASTE-FL2-BASIN-BRANCH`, `PIPE-WASTE-FL2-STACK`, `PIPE-WASTE-FL2-STACK-OUT`, `PIPE-WASTE-KITCHEN-DROP`, `PIPE-WASTE-KITCHEN-TO-WEST`, `PIPE-WASTE-BATH-TO-MH01`, `CONDENSATE-FL1-LIVING`, `CONDENSATE-FL2-BED1`, `CONDENSATE-FL2-BED3`, `CONDENSATE-FL2-BED4`, `PIPE-WASTE-FL1-FD-BRANCH`, `PIPE-WASTE-BALC1-FD`, `PIPE-WASTE-BALC2-FD`, `PIPE-WASTE-BALC3-FD`, `PIPE-WASTE-BALC4-FD`, `GUTTER-MAIN-WEST`, `GUTTER-MAIN-EAST`, `GUTTER-MAIN-SOUTH`, `GUTTER-MAIN-NORTH`, `GUTTER-FRONT-WEST`, `GUTTER-FRONT-EAST`, `RW-DS-MAIN-SW-ELBOW45`, `RW-DS-MAIN-SW-VERT`, `RW-DS-MAIN-SW-TAIL`, `RW-DS-MAIN-NW-ELBOW45`, `RW-DS-MAIN-NW-VERT`, `RW-DS-MAIN-NW-TAIL`, `RW-DS-MAIN-SE-ELBOW45`, `RW-DS-MAIN-SE-VERT`, `RW-DS-MAIN-SE-TAIL`, `RW-DS-MAIN-NE-ELBOW45`, `RW-DS-MAIN-NE-VERT`, `RW-DS-MAIN-NE-TAIL`, `RW-DS-FRONT-W-ELBOW45`, `RW-DS-FRONT-W-VERT`, `RW-DS-FRONT-W-TAIL`, `RW-DS-FRONT-E-ELBOW45`, `RW-DS-FRONT-E-VERT`, `RW-DS-FRONT-E-TAIL`

**Execution & Specification Clauses:**
##### General Properties
- Supply lines: PVC Class 13.5; waste/soil lines: PVC Class 8.5 with solvent-weld fittings.
##### Surface Preparation
- Cut square, deburr ends, and clean surfaces prior to solvent cementing.
##### Application System
- Lay drainage pipes at min 1:100 slope and perform hydrostatic pressure test before concealing.

---

#### <a id='section-9-2'></a>9.2 BRASS_BRONZE - Brass Valves, Water Meter & Automatic Pump

- **Specification ID:** `BRASS_BRONZE`
- **Material Name:** Brass Valves, Water Meter & Automatic Pump
- **MasterFormat Code:** `22 11 23 - Domestic Water Pumps & Valves`
- **Installed Elements:** `WTR-VALVE-2IN`, `WTR-METER-01`, `PUMP-GND-AUTO-01`

**Execution & Specification Clauses:**
##### General Properties
- Brass gate/ball valves, potable water meter, and automatic domestic booster pump.
##### Application System
- Mount pump on vibration-isolating pad with bypass valves and electrical grounding.

---

#### <a id='section-9-3'></a>9.3 PE_WATER_TANK - PE Water Storage Tank 1,500L & Septic Tank 1,600L

- **Specification ID:** `PE_WATER_TANK`
- **Material Name:** PE Water Storage Tank 1,500L & Septic Tank 1,600L
- **MasterFormat Code:** `22 12 16 - Facility Potable-Water Storage Tanks`
- **Installed Elements:** `TANK-GND-WATER-1500L`, `TANK-GND-SEPTIC-1600L`

**Execution & Specification Clauses:**
##### General Properties
- Food-grade opaque PE above-ground water tank (1,500L) and underground anaerobic septic tank (1,600L).
##### Application System
- Place water tank on flat RC pad; bury septic tank on RC base slab with sand backfill and vent pipe.

---

#### <a id='section-9-4'></a>9.4 CERAMIC_SANITARY - Vitreous China Sanitary Ware (WC & Wash Basin)

- **Specification ID:** `CERAMIC_SANITARY`
- **Material Name:** Vitreous China Sanitary Ware (WC & Wash Basin)
- **MasterFormat Code:** `22 41 00 - Residential Plumbing Fixtures`
- **Installed Elements:** `SAN-FL1-BATH1-BASIN`, `SAN-FL1-BATH1-WC`, `SAN-FL2-BATH2-BASIN`, `SAN-FL2-BATH2-WC`

**Execution & Specification Clauses:**
##### General Properties
- Water-saving white vitreous china toilets and wash basins complete with traps and pop-up wastes.
##### Application System
- Install with wax ring / stainless anchors, seal edges with anti-fungal silicone, and leak-test.

---

#### <a id='section-9-5'></a>9.5 CHROME_BRASS - Chrome-Plated Brass Plumbing Fixtures

- **Specification ID:** `CHROME_BRASS`
- **Material Name:** Chrome-Plated Brass Plumbing Fixtures
- **MasterFormat Code:** `22 41 00 - Residential Plumbing Fixtures`
- **Installed Elements:** `SAN-FL1-BATH1-BIDET`, `SAN-FL1-BATH1-SHOWER`, `SAN-FL2-BATH2-BIDET`, `SAN-FL2-BATH2-SHOWER`, `SAN-FL1-BATH1-FD`, `SAN-FL2-BATH2-FD`, `SAN-FL2-BALC1-FD`, `SAN-FL2-BALC2-FD`, `SAN-FL2-BALC3-FD`, `SAN-FL2-BALC4-FD`

**Execution & Specification Clauses:**
##### General Properties
- Chrome-plated brass shower heads, bidet sprays, faucets, and floor drains.
##### Application System
- Install with PTFE thread tape and verify zero leaks under operating pressure.

---

#### <a id='section-9-6'></a>9.6 STAINLESS_SINK - Stainless Steel Drop-In Kitchen Sink (1 Bowl, 1 Drainer)

- **Specification ID:** `STAINLESS_SINK`
- **Material Name:** Stainless Steel Drop-In Kitchen Sink (1 Bowl, 1 Drainer)
- **MasterFormat Code:** `22 41 16 - Commercial/Residential Sinks`
- **Installed Elements:** `FURN-FL1-KIT-FRIDGE`, `SAN-FL1-KIT-SINK-1_BOWL_1_DRAINER`

**Execution & Specification Clauses:**
##### General Properties
- SUS 304 drop-in kitchen sink complete with strainer waste and odor trap. (Note: refrigerator modeled in IfcFurniture is listed under Out of Scope.)
##### Application System
- Seal drop-in rim watertight to countertop with neutral silicone.

---

### Division 23: Division 23 - Heating, Ventilating, and Air Conditioning (HVAC)

#### <a id='section-10-1'></a>10.1 COPPER_PIPE - Insulated Copper Refrigerant Piping

- **Specification ID:** `COPPER_PIPE`
- **Material Name:** Insulated Copper Refrigerant Piping
- **MasterFormat Code:** `23 23 00 - Refrigerant Piping`
- **Installed Elements:** `REF-FL1-LIVING`, `REF-FL2-BED1`, `REF-FL2-BED3`, `REF-FL2-BED4`

**Industry Standards & Compliance:**
  - **ASTM:** ASTM B280

**Execution & Specification Clauses:**
##### General Properties
- Seamless copper refrigerant tubing wrapped in closed-cell elastomeric foam insulation.
##### Application System
- Bend with tube benders (no kinking), vacuum-evacuate lines, and leak-test before charging refrigerant.

---

#### <a id='section-10-2'></a>10.2 HVAC_UNIT - Split-Type Inverter Air Conditioner & Exhaust Fans

- **Specification ID:** `HVAC_UNIT`
- **Material Name:** Split-Type Inverter Air Conditioner & Exhaust Fans
- **MasterFormat Code:** `23 81 26 - Split-System Air-Conditioners`
- **Installed Elements:** `AC-FL1-LIVING-IN`, `AC-FL1-LIVING-OUT`, `AC-FL2-BED1-IN`, `AC-FL2-BED1-OUT`, `AC-FL2-BED3-IN`, `AC-FL2-BED3-OUT`, `AC-FL2-BED4-IN`, `AC-FL2-BED4-OUT`, `FAN-FL1-BATH1-EXHAUST`, `FAN-FL2-BATH2-EXHAUST`, `FAN-FL1-KITCHEN-EXHAUST`

**Execution & Specification Clauses:**
##### General Properties
- Inverter split-type indoor/outdoor AC units and bathroom/kitchen exhaust fans.
##### Application System
- Install outdoor units on anti-vibration brackets, insulate condensate drains, and commission cooling performance.

---

### Division 26: Division 26 - Electrical

#### <a id='section-11-1'></a>11.1 ELEC_CABLE_TBD - Electric Meter & Main Feeder Cable [needs_review: cable size TBD]

- **Specification ID:** `ELEC_CABLE_TBD`
- **Material Name:** Electric Meter & Main Feeder Cable [needs_review: cable size TBD]
- **MasterFormat Code:** `26 05 19 - Low-Voltage Electrical Power Conductors and Cables`
- **Installed Elements:** `ELEC-METER-01`

**Execution & Specification Clauses:**
##### General Properties
- Provisional allowance for utility meter and main feeder cable pending final load calculation by the electrical engineer.
##### Application System
- Confirm main breaker and feeder sizing with MEA/PEA before procurement.

---

#### <a id='section-11-2'></a>11.2 CONDUIT_PVC - Electrical uPVC Conduit Class 8.5

- **Specification ID:** `CONDUIT_PVC`
- **Material Name:** Electrical uPVC Conduit Class 8.5
- **MasterFormat Code:** `26 05 33 - Raceway and Boxes for Electrical Systems`
- **Installed Elements:** `ELEC-MAIN-POLE-DROP`, `ELEC-MAIN-UG-FRONT`, `ELEC-MAIN-UG-WEST`, `ELEC-MAIN-UG-ENTRY`, `ELEC-MAIN-WALL-RISER`, `COND-FL1-DB-RISER`, `COND-FL1-TRUNK-SOUTH`, `COND-FL1-TRUNK-NORTH`, `COND-FL1-TRUNK-EAST`, `COND-FL2-TRUNK-SOUTH`, `COND-FL2-TRUNK-NORTH-1`, `COND-FL2-TRUNK-NORTH-2`, `COND-FL1-TO-PUMP-STUB`, `COND-FL1-TO-PUMP`, `COND-FL1-TO-PUMP-DROP`, `COND-BR-LGT-FL1-LIV-01`, `COND-DROP-LGT-FL1-LIV-01`, `COND-BR-LGT-FL1-LIV-02`, `COND-DROP-LGT-FL1-LIV-02`, `COND-BR-LGT-FL1-LIV-03`, `COND-DROP-LGT-FL1-LIV-03`, `COND-BR-LGT-FL1-LIV-04`, `COND-DROP-LGT-FL1-LIV-04`, `COND-BR-LGT-FL1-HALL1-01`, `COND-DROP-LGT-FL1-HALL1-01`, `COND-BR-LGT-FL1-HALL1-02`, `COND-DROP-LGT-FL1-HALL1-02`, `COND-BR-LGT-FL1-HALL1-03`, `COND-DROP-LGT-FL1-HALL1-03`, `COND-BR-LGT-FL1-HALL1-04`, `COND-DROP-LGT-FL1-HALL1-04`, `COND-BR-LGT-FL1-DIN-01`, `COND-DROP-LGT-FL1-DIN-01`, `COND-BR-LGT-FL1-DIN-02`, `COND-DROP-LGT-FL1-DIN-02`, `COND-BR-LGT-FL1-BATH1-01`, `COND-DROP-LGT-FL1-BATH1-01`, `COND-BR-LGT-FL1-BATH1-02`, `COND-DROP-LGT-FL1-BATH1-02`, `COND-BR-LGT-FL1-KIT-01`, `COND-DROP-LGT-FL1-KIT-01`, `COND-DROP-LGT-FL1-KIT-02`, `COND-BR-LGT-FL2-BED1-01`, `COND-DROP-LGT-FL2-BED1-01`, `COND-BR-LGT-FL2-BED1-02`, `COND-DROP-LGT-FL2-BED1-02`, `COND-BR-LGT-FL2-BED1-03`, `COND-DROP-LGT-FL2-BED1-03`, `COND-BR-LGT-FL2-BED1-04`, `COND-DROP-LGT-FL2-BED1-04`, `COND-BR-LGT-FL2-HALL2F-01`, `COND-DROP-LGT-FL2-HALL2F-01`, `COND-DROP-LGT-FL2-HALL2F-02`, `COND-BR-LGT-FL2-BATH2-01`, `COND-DROP-LGT-FL2-BATH2-01`, `COND-BR-LGT-FL2-BATH2-02`, `COND-DROP-LGT-FL2-BATH2-02`, `COND-BR-LGT-FL2-HALL2M-01`, `COND-DROP-LGT-FL2-HALL2M-01`, `COND-BR-LGT-FL2-HALL2M-02`, `COND-DROP-LGT-FL2-HALL2M-02`, `COND-BR-LGT-FL2-STAIR2-01`, `COND-DROP-LGT-FL2-STAIR2-01`, `COND-BR-LGT-FL2-STAIR2-02`, `COND-DROP-LGT-FL2-STAIR2-02`, `COND-BR-LGT-FL2-BED3-01`, `COND-DROP-LGT-FL2-BED3-01`, `COND-BR-LGT-FL2-BED3-02`, `COND-DROP-LGT-FL2-BED3-02`, `COND-BR-LGT-FL2-BED3-03`, `COND-DROP-LGT-FL2-BED3-03`, `COND-BR-LGT-FL2-BED3-04`, `COND-DROP-LGT-FL2-BED3-04`, `COND-BR-LGT-FL2-BED4-01`, `COND-DROP-LGT-FL2-BED4-01`, `COND-BR-LGT-FL2-BED4-02`, `COND-DROP-LGT-FL2-BED4-02`, `COND-BR-LGT-FL2-BED4-03`, `COND-DROP-LGT-FL2-BED4-03`, `COND-BR-LGT-FL2-BED4-04`, `COND-DROP-LGT-FL2-BED4-04`, `COND-BR-SW-FL1-LIVING`, `COND-DROP-SW-FL1-LIVING`, `COND-BR-SW-FL1-HALL1`, `COND-DROP-SW-FL1-HALL1`, `COND-BR-SW-FL1-BATH1`, `COND-DROP-SW-FL1-BATH1`, `COND-BR-SW-FL1-KITCHEN`, `COND-DROP-SW-FL1-KITCHEN`, `COND-BR-SW-FL2-BED1`, `COND-DROP-SW-FL2-BED1`, `COND-BR-SW-FL2-BATH2`, `COND-DROP-SW-FL2-BATH2`, `COND-BR-SW-FL2-BED3`, `COND-DROP-SW-FL2-BED3`, `COND-BR-SW-FL2-BED4`, `COND-DROP-SW-FL2-BED4`, `COND-BR-OUT-FL1-LIV-TV`, `COND-DROP-OUT-FL1-LIV-TV`, `COND-BR-OUT-FL1-LIV-SOFA`, `COND-DROP-OUT-FL1-LIV-SOFA`, `COND-BR-OUT-FL1-DIN`, `COND-DROP-OUT-FL1-DIN`, `COND-BR-OUT-FL1-KIT-FRIDGE`, `COND-DROP-OUT-FL1-KIT-FRIDGE`, `COND-BR-OUT-FL1-KIT-COUNTER`, `COND-DROP-OUT-FL1-KIT-COUNTER`, `COND-BR-OUT-FL1-BATH1`, `COND-DROP-OUT-FL1-BATH1`, `COND-BR-OUT-FL2-BED1`, `COND-DROP-OUT-FL2-BED1`, `COND-BR-OUT-FL2-BED3`, `COND-DROP-OUT-FL2-BED3`, `COND-BR-OUT-FL2-BED4`, `COND-DROP-OUT-FL2-BED4`, `COND-BR-OUT-FL2-BATH2`, `COND-DROP-OUT-FL2-BATH2`, `COND-BR-AC-FL1-LIVING-IN`, `COND-DROP-AC-FL1-LIVING-IN`, `COND-BR-AC-FL2-BED1-IN`, `COND-DROP-AC-FL2-BED1-IN`, `COND-BR-AC-FL2-BED3-IN`, `COND-DROP-AC-FL2-BED3-IN`, `COND-BR-AC-FL2-BED4-IN`, `COND-DROP-AC-FL2-BED4-IN`, `COND-BR-FAN-FL1-BATH1-EXHAUST`, `COND-DROP-FAN-FL1-BATH1-EXHAUST`, `COND-BR-FAN-FL2-BATH2-EXHAUST`, `COND-DROP-FAN-FL2-BATH2-EXHAUST`, `COND-BR-FAN-FL1-KITCHEN-EXHAUST`, `COND-DROP-FAN-FL1-KITCHEN-EXHAUST`, `COND-PWR-AC-FL1-LIVING-OUT`, `COND-PWR-AC-FL2-BED1-OUT`, `COND-PWR-AC-FL2-BED3-OUT`, `COND-PWR-AC-FL2-BED4-OUT`, `COND-PWR-PUMP-FEED`

**Execution & Specification Clauses:**
##### General Properties
- Flame-retardant uPVC electrical conduits with junction boxes and mounting clamps.
##### Application System
- Run conduits plumb/level with clamp spacing not exceeding 1.20m.

---

#### <a id='section-11-3'></a>11.3 PLASTIC_PVC - Wiring Devices & Main Consumer Unit (Switches, Outlets, DB)

- **Specification ID:** `PLASTIC_PVC`
- **Material Name:** Wiring Devices & Main Consumer Unit (Switches, Outlets, DB)
- **MasterFormat Code:** `26 27 26 - Wiring Devices`
- **Installed Elements:** `W-FL1-EXT-LEFT`, `W-FL1-EXT-REAR`, `W-FL2-EXT-LEFT`, `DB-FL1-MAIN`, `SW-FL1-LIVING`, `SW-FL1-HALL1`, `SW-FL1-BATH1`, `SW-FL1-KITCHEN`, `SW-FL2-BED1`, `SW-FL2-BATH2`, `SW-FL2-BED3`, `SW-FL2-BED4`, `OUT-FL1-LIV-TV`, `OUT-FL1-LIV-SOFA`, `OUT-FL1-DIN`, `OUT-FL1-KIT-FRIDGE`, `OUT-FL1-KIT-COUNTER`, `OUT-FL1-BATH1`, `OUT-FL2-BED1`, `OUT-FL2-BED3`, `OUT-FL2-BED4`, `OUT-FL2-BATH2`, `OUT-GND-PUMP`

**Execution & Specification Clauses:**
##### General Properties
- Main consumer unit with MCB/RCBO protection, light switches, and grounded duplex outlets.
##### Application System
- Mount at standard EIT heights; verify polarity and ground resistance <= 5 Ohms.

---

#### <a id='section-11-4'></a>11.4 LED_DOWNLIGHT - Recessed LED Downlight Fixture

- **Specification ID:** `LED_DOWNLIGHT`
- **Material Name:** Recessed LED Downlight Fixture
- **MasterFormat Code:** `26 51 19 - LED Interior Lighting`
- **Installed Elements:** `LGT-FL1-LIV-01`, `LGT-FL1-LIV-02`, `LGT-FL1-LIV-03`, `LGT-FL1-LIV-04`, `LGT-FL1-HALL1-01`, `LGT-FL1-HALL1-02`, `LGT-FL1-HALL1-03`, `LGT-FL1-HALL1-04`, `LGT-FL1-DIN-01`, `LGT-FL1-DIN-02`, `LGT-FL1-BATH1-01`, `LGT-FL1-BATH1-02`, `LGT-FL1-KIT-01`, `LGT-FL1-KIT-02`, `LGT-FL2-BED1-01`, `LGT-FL2-BED1-02`, `LGT-FL2-BED1-03`, `LGT-FL2-BED1-04`, `LGT-FL2-HALL2F-01`, `LGT-FL2-HALL2F-02`, `LGT-FL2-BATH2-01`, `LGT-FL2-BATH2-02`, `LGT-FL2-HALL2M-01`, `LGT-FL2-HALL2M-02`, `LGT-FL2-STAIR2-01`, `LGT-FL2-STAIR2-02`, `LGT-FL2-BED3-01`, `LGT-FL2-BED3-02`, `LGT-FL2-BED3-03`, `LGT-FL2-BED3-04`, `LGT-FL2-BED4-01`, `LGT-FL2-BED4-02`, `LGT-FL2-BED4-03`, `LGT-FL2-BED4-04`

**Execution & Specification Clauses:**
##### General Properties
- 9-12W recessed LED downlight with integrated driver.
##### Application System
- Cut ceiling openings cleanly, terminate wiring inside enclosed connectors, and test switching circuits.

---

### Division 31: Division 31 - Earthwork

#### <a id='section-12-1'></a>12.1 GROUND_SOIL - Existing Site Ground Plane +0.00m (Out of Scope)

- **Specification ID:** `GROUND_SOIL`
- **Material Name:** Existing Site Ground Plane +0.00m (Out of Scope)
- **MasterFormat Code:** `31 20 00 - Earth Moving`
- **Installed Elements:** `SITE-GROUND-00`

**Execution & Specification Clauses:**
##### General Properties
- Reference 200 m2 parcel ground plane modeled for site context only (excluded from construction cost total).

---

### Division 32: Division 32 - Exterior Improvements

#### <a id='section-13-1'></a>13.1 CONCRETE_ROAD - Public Concrete Pavement 280 ksc (Out of Scope)

- **Specification ID:** `CONCRETE_ROAD`
- **Material Name:** Public Concrete Pavement 280 ksc (Out of Scope)
- **MasterFormat Code:** `32 13 13 - Concrete Paving`
- **Installed Elements:** `ROAD-FRONT-6M`, `SLAB-ROAD-FRONT-6M`

**Execution & Specification Clauses:**
##### General Properties
- Adjacent 6.00m-wide public concrete road modeled for site context only (excluded from house construction cost).

---

### Division 33: Division 33 - Utilities

#### <a id='section-14-1'></a>14.1 CONCRETE_PIPE - Reinforced Concrete Drainage Pipe & Precast Manholes

- **Specification ID:** `CONCRETE_PIPE`
- **Material Name:** Reinforced Concrete Drainage Pipe & Precast Manholes
- **MasterFormat Code:** `33 41 00 - Subdrainage`
- **Installed Elements:** `DRAIN-PUB-600`, `DRAIN-MH-01`, `RW-MH-WEST-NW`, `RW-MH-WEST-MID`, `RW-MH-WEST-Y2_7`, `RW-MH-EAST-NE`, `RW-MH-EAST-MID`, `RW-MH-EAST-Y2_7`, `RW-MH-EAST-SE`, `RW-DRAIN-WEST-NW-TO-MID`, `RW-DRAIN-WEST-MID-TO-Y2_7`, `RW-DRAIN-WEST-Y2_7-TO-MH01`, `RW-DRAIN-EAST-NE-TO-MID`, `RW-DRAIN-EAST-MID-TO-Y2_7`, `RW-DRAIN-EAST-Y2_7-TO-SE`, `RW-DRAIN-EAST-SE-TO-MH01`

**Execution & Specification Clauses:**
##### General Properties
- RC drainage pipes Dia 0.30m (site storm drains) and Dia 0.60m (public connection) with precast RC manholes.
##### Surface Preparation
- Excavate trench, compact 100mm sand bedding, and verify invert elevations.
##### Application System
- Joint pipes with cement-sand mortar collars and connect neatly into precast manholes.

---

### Division 99: Division 99 - Division 99

#### <a id='section-15-1'></a>15.1 CONC_SLAB - Reinforced Concrete Slab 240 ksc

- **Specification ID:** `CONC_SLAB`
- **Material Name:** Reinforced Concrete Slab 240 ksc
- **MasterFormat Code:** `99 00 00`

---
