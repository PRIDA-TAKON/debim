# Final BOQ — Custom Design Residence (10m x 20m) (`PRJ-CUSTOM-10X20`)

## Input Configuration

- **Currency:** `THB`
- **Formulas:** `formulas.yaml` *(Concrete waste +5.0%, Formwork +5.0%, Rebar +10.0%)*
- **Prices:** `prices.yaml`
- **Specs:** `specs.yaml`

## Project Summary

- **Gross Space Area (`IfcSpace`, 20 zones):** 157.80 m2
- **Direct Cost Subtotal:** 2,048,373.14 THB *(Material 1,505,637.47 + Labor 542,735.67)*
- **Factor F:** 1.2980 *(`auto`)*
- **Grand Total:** **2,658,788.33 THB**
- **Unit Cost per m2 (Direct Cost):** 12,980.82 THB/m2
- **Unit Cost per m2 (incl. Factor F):** **16,849.10 THB/m2**
- **Model Coverage Audit:** Accounted `679/679` elements (unmatched: 0)

## Summary by Division

| Division | Material (THB) | Labor (THB) | Total (THB) | Share |
|---|---:|---:|---:|---:|
| 1. Substructure & Foundation | 51,717.96 | 26,101.56 | 77,819.52 | 3.8% |
| 2. Structural Concrete | 464,419.53 | 120,001.79 | 584,421.32 | 28.5% |
| 3. Structural Steel & Metals | 219,569.52 | 101,409.23 | 320,978.75 | 15.7% |
| 4. Architecture & Finishes | 238,154.78 | 128,261.79 | 366,416.56 | 17.9% |
| 5. Roofing & Accessories | 103,504.67 | 44,666.01 | 148,170.68 | 7.2% |
| 6. Doors, Windows & Glazing | 139,769.00 | 26,696.50 | 166,465.50 | 8.1% |
| 7. Plumbing, Sanitary & Drainage | 127,605.52 | 48,084.73 | 175,690.24 | 8.6% |
| 8. HVAC & Ventilation | 129,038.30 | 25,079.60 | 154,117.90 | 7.5% |
| 9. Electrical Systems | 31,858.20 | 22,434.46 | 54,292.66 | 2.7% |
| **Direct Cost Subtotal** | **1,505,637.47** | **542,735.67** | **2,048,373.14** | **100.0%** |
| **Grand Total (x Factor F 1.2980)** | — | — | **2,658,788.33** | — |

## Itemized Bill of Quantities

### 1. Substructure & Foundation

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-LEAN-CONC` | Lean Concrete Blinding under Footings (1:3:5) | 1.44 | m3 | 1,650.00 | 2,382.60 | 320.00 | 462.08 | **2,844.68** | From foundation QTO |
| `MAT-PILE-CHIP` | Pile Head Cutting, Chipping & Disposal | 30.00 | ea | 0.00 | 0.00 | 180.00 | 5,400.00 | **5,400.00** |  |
| `MAT-PILE-DRIVE` | Pile Driving / Hydraulic Pressing (incl. Rig Mobilization) | 30.00 | ea | 0.00 | 0.00 | 650.00 | 19,500.00 | **19,500.00** | Incl. rig mobilization |
| `MAT-PILE-HEX20` | Precast Hexagonal Concrete Pile 0.20m x 6.00m | 180.00 | m | 260.00 | 46,800.00 | 0.00 | 0.00 | **46,800.00** | 30 piles |
| `MAT-SAND-BEDDING` | Compacted Coarse Sand Bedding under Footings & Slabs | 5.28 | m3 | 480.00 | 2,535.36 | 140.00 | 739.48 | **3,274.84** | From foundation QTO |
### 2. Structural Concrete

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-CONC-STR-240` | Ready-Mix Structural Concrete 240 ksc (Footing/Column/Beam/Slab/Stair) | 54.12 | m3 | 2,150.00 | 116,359.04 | 395.00 | 21,377.59 | **137,736.63** | Waste +5.0% (raw 51.54) — F1-X2-Y2_7, F1-X4_5-Y2_7, F1-X8-Y2_7, F1-X4_5-Y5, F1-X8-Y5 (+173) |
| `MAT-FORMWORK` | Concrete Formwork (Net of Reuse Allowance) | 509.31 | m2 | 320.00 | 162,980.74 | 135.00 | 68,757.50 | **231,738.24** | Excl. out-of-scope/screed formwork (214.05 m2) — Waste +5.0% (raw 485.06) |
| `MAT-REBAR-DB12` | Deformed Rebar DB12 (SD40) — Converted from Price per 10m Bar to THB/kg | 2,439.46 | kg | 28.49 | 69,502.88 | 4.50 | 10,977.57 | **80,480.45** | Building RC structure only — Waste +10.0% (raw 2,217.69) |
| `MAT-REBAR-DB12_20` | Deformed Rebar DB12/20 (SD40) incl. Tie Wire | 132.13 | kg | 28.50 | 3,765.76 | 4.50 | 594.59 | **4,360.36** | Building RC structure only — Waste +10.0% (raw 120.12) |
| `MAT-REBAR-DB16` | Deformed Rebar DB16 (SD40) incl. Tie Wire | 55.20 | kg | 28.50 | 1,573.16 | 4.50 | 248.39 | **1,821.55** | Building RC structure only — Waste +10.0% (raw 50.18) |
| `MAT-REBAR-RB6_9` | Round Rebar RB6/9 (SR24) Stirrups & Tie Wire | 24.02 | kg | 27.50 | 660.66 | 4.80 | 115.32 | **775.98** | Building RC structure only — Waste +10.0% (raw 21.84) |
| `MAT-REBAR-RB9` | Round Rebar RB9 (SR24) incl. Tie Wire | 3,984.63 | kg | 27.50 | 109,577.28 | 4.50 | 17,930.83 | **127,508.11** | Building RC structure only — Waste +10.0% (raw 3,622.39) |
### 3. Structural Steel & Metals

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-GATE-FRONT` | Front Sliding Steel Gate (incl. Rollers & Track) | 3.50 | m2 | 2,400.00 | 8,400.00 | 650.00 | 2,275.00 | **10,675.00** | GATE-FRONT-SLIDING |
| `MAT-SS-304` | Stainless Steel Grade 304 Round Tube Railing | 286.69 | kg | 135.00 | 38,703.15 | 45.00 | 12,901.05 | **51,604.19** | RL-FL2-BALC1, RL-FL2-BALC2, RL-FL2-BALC3, RL-FL2-BALC4 |
| `MAT-STEEL-SS400` | Structural Steel SS400 (Columns/Beams/Stair Rail) with Primer | 4,790.73 | kg | 36.00 | 172,466.37 | 18.00 | 86,233.18 | **258,699.55** | RL-FL2-STAIR, SC-FRONT-X2-Y2_7, SC-FRONT-X5-Y2_7, SC-FRONT-X8-Y2_7, SC-FRONT-X5-Y5 (+40) |
### 4. Architecture & Finishes

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-CEILING-GYPSUM-9MM` | Gypsum Board Ceiling 9mm on Galvanized Steel Frame (Painted) | 79.35 | m2 | 240.00 | 19,044.90 | 140.00 | 11,109.53 | **30,154.43** | CEIL-FL1-LIVING, CEIL-FL1-HALL1, CEIL-FL1-DINING, CEIL-FL1-KITCHEN, CEIL-FL2-BED1 (+5) |
| `MAT-CEILING-GYPSUM-MR-9MM` | Moisture-Resistant Gypsum Ceiling 9mm on Galvanized Steel Frame (Painted) | 12.70 | m2 | 290.00 | 3,683.91 | 150.00 | 1,905.47 | **5,589.37** | CEIL-FL1-BATH1, CEIL-FL2-BATH2 |
| `MAT-CEILING-WPC-SLAT` | Prefabricated WPC Wood Slat Ceiling on Box Steel Frame | 63.62 | m2 | 780.00 | 49,623.60 | 280.00 | 17,813.60 | **67,437.20** | CEIL-EAVE-MAIN-WEST, CEIL-EAVE-MAIN-EAST, CEIL-EAVE-MAIN-SOUTH, CEIL-EAVE-MAIN-NORTH, CEIL-EAVE-FRONT-WEST (+2) |
| `MAT-FLOOR-FIN` | Cement-Sand Floor Screed Topping 5cm (Computed from Raw Materials) | 154.05 | m2 | 107.80 | 16,606.59 | 95.00 | 14,634.75 | **31,241.34** | Screed topping (no structural rebar/formwork) — SLAB-FL1-PARK, SLAB-FL1-PORCH, SLAB-FL1-PORCH-STEP-TOP, SLAB-FL1-LIVING, SLAB-FL1-MAIN-FRONT (+12) |
| `MAT-PLYWOOD-18MM` | Moisture-Resistant Plywood Backing 18mm (Bathroom Mirrors) | 2.00 | set | 850.00 | 1,700.00 | 350.00 | 700.00 | **2,400.00** | PLY-FL1-BATH1-BACKING, PLY-FL2-BATH2-BACKING |
| `MAT-TILE-GRANITO-60X60` | Granitto Floor Tile 60x60cm (incl. Adhesive & Grout) | 30.70 | m2 | 420.00 | 12,895.31 | 220.00 | 6,754.69 | **19,650.00** | COV-FL1-BATH1-FLOOR, COV-FL1-REAR-YARD-FLOOR, COV-FL2-BATH2-FLOOR |
| `MAT-WALL-EXT` | Exterior Masonry Wall 15cm (incl. 2-Side Plaster, Lintels & Stiffeners) | 175.01 | m2 | 420.00 | 73,506.20 | 220.00 | 38,503.25 | **112,009.45** | W-FL1-EXT-HALL-FRONT, W-FL1-EXT-LIV-LEFT, W-FL1-EXT-LIV-FRONT, W-FL2-EXT-LIV-GABLE, W-FL1-EXT-LIV-RIGHT (+7) |
| `MAT-WALL-INT` | Interior AAC Block Wall 10cm (Plastered Both Sides — Computed from Raw Materials) | 173.96 | m2 | 303.50 | 52,796.51 | 190.00 | 33,052.40 | **85,848.91** | W-FL1-INT-Y11, W-FL1-INT-X4, W-FL1-INT-X6, W-FL2-INT-X5-FRONT, W-FL2-INT-Y11 (+7) |
| `MAT-WOOD-SIDING` | Painted Horizontal Wood Plank Gable Siding (incl. Backing) | 18.04 | m2 | 460.00 | 8,297.76 | 210.00 | 3,788.11 | **12,085.86** | GABLE-BACKING-FRONT, GABLE-SIDING-FRONT-01, GABLE-SIDING-FRONT-02, GABLE-SIDING-FRONT-03, GABLE-SIDING-FRONT-04 (+5) |
### 5. Roofing & Accessories

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-FASCIA` | Fiber-Cement Fascia Board (Painted) | 69.40 | m | 210.00 | 14,574.00 | 110.00 | 7,634.00 | **22,208.00** | Perimeter eaves |
| `MAT-INSULATION` | Reflective Aluminum Foil Roof Insulation | 168.18 | m2 | 110.00 | 18,499.45 | 45.00 | 7,567.96 | **26,067.41** | Under-roof foil insulation |
| `MAT-RIDGE-CAP` | Ridge & Hip Cap Tiles (Dry Ridge System) | 35.31 | m | 280.00 | 9,887.54 | 120.00 | 4,237.52 | **14,125.06** | Ridge 9.70 m + Hip 25.61 m |
| `MAT-ROOF-TILE` | Concrete Roof Tile (CPAC Monier) | 168.18 | m2 | 360.00 | 60,543.67 | 150.00 | 25,226.53 | **85,770.20** | ROOF-MAIN-HIP, ROOF-FRONT-GABLE |
### 6. Doors, Windows & Glazing

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-DOOR-ALUM-GLASS` | Powder-Coated Aluminum & 6mm Clear Glass Door/Window | 24.00 | m2 | 3,600.00 | 86,400.00 | 600.00 | 14,400.00 | **100,800.00** | WIN-FL1-LIV-LEFT, WIN-FL1-DIN-RIGHT, D-FL2-BALC1, D-FL2-BALC3, D-FL2-BALC2 (+1) |
| `MAT-DOOR-WOOD` | Solid Wood Door Assembly (Frame, Leaf, Hinges & Lockset) | 17.01 | m2 | 2,900.00 | 49,329.00 | 650.00 | 11,056.50 | **60,385.50** | D-FL1-PARK-HALL, D-FL1-LIVING, D-FL1-REAR, D-FL1-BATH1, D-FL1-KITCHEN (+4) |
| `MAT-LOUVER-PVC` | PVC Exhaust Fan Wall Opening & Louver Grille | 3.00 | set | 380.00 | 1,140.00 | 180.00 | 540.00 | **1,680.00** | OPEN-FAN-FL1-BATH1, OPEN-FAN-FL1-KITCHEN, OPEN-FAN-FL2-BATH2 |
| `MAT-MIRROR-6MM` | Silvered Mirror Glass 6mm (Polished Edge) | 2.00 | set | 1,450.00 | 2,900.00 | 350.00 | 700.00 | **3,600.00** | MIR-FL1-BATH1-MIRROR, MIR-FL2-BATH2-MIRROR |
### 7. Plumbing, Sanitary & Drainage

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-BRASS-FIT` | Brass Valve, Water Meter & Fittings | 2.00 | set | 1,200.00 | 2,400.00 | 400.00 | 800.00 | **3,200.00** | WTR-VALVE-2IN, WTR-METER-01 |
| `MAT-CHROME-FIXTURE` | Chrome-Plated Brass Plumbing Fixture (Shower/Bidet/Faucet/Drain) | 10.00 | set | 950.00 | 9,500.00 | 300.00 | 3,000.00 | **12,500.00** | SAN-FL1-BATH1-BIDET, SAN-FL1-BATH1-SHOWER, SAN-FL2-BATH2-BIDET, SAN-FL2-BATH2-SHOWER, SAN-FL1-BATH1-FD (+5) |
| `MAT-MANHOLE-RC` | Precast RC Drainage Manhole with Cover | 8.00 | set | 1,400.00 | 11,200.00 | 600.00 | 4,800.00 | **16,000.00** | DRAIN-MH-01, RW-MH-WEST-NW, RW-MH-WEST-MID, RW-MH-WEST-Y2_7, RW-MH-EAST-NE (+3) |
| `MAT-PUMP-AUTO` | Automatic Domestic Water Pump with Base Pad | 1.00 | set | 7,500.00 | 7,500.00 | 1,500.00 | 1,500.00 | **9,000.00** | PUMP-GND-AUTO-01 |
| `MAT-PVC-PIPE` | Rigid PVC Water & Drainage Pipe Class 13.5/8.5 (incl. Fittings) | 214.52 | m | 110.00 | 23,597.73 | 65.00 | 13,944.11 | **37,541.85** | WTR-MAIN-4IN, WTR-TEE-4X2, WTR-BR-2IN-01, WTR-STUB-2IN, PIPE-CW-MAIN-DROP (+58) |
| `MAT-RC-PIPE-600` | Reinforced Concrete Drainage Pipe Dia 0.30-0.60m (incl. Excavation) | 57.11 | m | 620.00 | 35,407.78 | 280.00 | 15,990.61 | **51,398.39** | DRAIN-PUB-600, RW-DRAIN-WEST-NW-TO-MID, RW-DRAIN-WEST-MID-TO-Y2_7, RW-DRAIN-WEST-Y2_7-TO-MH01, RW-DRAIN-EAST-NE-TO-MID (+3) |
| `MAT-SANITARY-CERAMIC` | Vitreous China Sanitary Ware (WC / Wash Basin) | 4.00 | set | 3,800.00 | 15,200.00 | 750.00 | 3,000.00 | **18,200.00** | SAN-FL1-BATH1-BASIN, SAN-FL1-BATH1-WC, SAN-FL2-BATH2-BASIN, SAN-FL2-BATH2-WC |
| `MAT-SINK-SS` | Stainless Steel Drop-In Kitchen Sink (1 Bowl, 1 Drainer) | 1.00 | set | 3,200.00 | 3,200.00 | 650.00 | 650.00 | **3,850.00** | SAN-FL1-KIT-SINK-1_BOWL_1_DRAINER |
| `MAT-TANK-PE-1500L` | PE Water Storage Tank 1,500L / Septic Tank 1,600L | 2.00 | set | 9,800.00 | 19,600.00 | 2,200.00 | 4,400.00 | **24,000.00** | TANK-GND-WATER-1500L, TANK-GND-SEPTIC-1600L |
### 8. HVAC & Ventilation

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-COPPER-REF` | Insulated Copper Refrigerant Pipe | 7.33 | m | 260.00 | 1,905.80 | 120.00 | 879.60 | **2,785.40** | REF-FL1-LIVING, REF-FL2-BED1, REF-FL2-BED3, REF-FL2-BED4 |
| `MAT-HVAC-UNIT` | Split-Type Air Conditioner / Exhaust Fan (Converted from USD -> THB) | 11.00 | set | 11,557.50 | 127,132.50 | 2,200.00 | 24,200.00 | **151,332.50** | AC-FL1-LIVING-IN, AC-FL1-LIVING-OUT, AC-FL2-BED1-IN, AC-FL2-BED1-OUT, AC-FL2-BED3-IN (+6) |
### 9. Electrical Systems

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-CONDUIT-PVC` | Electrical uPVC Conduit Class 8.5 (incl. Fittings & Clamps) | 248.37 | m | 38.00 | 9,438.20 | 28.00 | 6,954.46 | **16,392.66** | ELEC-MAIN-POLE-DROP, ELEC-MAIN-UG-FRONT, ELEC-MAIN-UG-WEST, ELEC-MAIN-UG-ENTRY, ELEC-MAIN-WALL-RISER (+131) |
| `MAT-ELEC-DOWNLIGHT` | Recessed LED Downlight Fixture (incl. Branch Wiring) | 34.00 | ea | 280.00 | 9,520.00 | 220.00 | 7,480.00 | **17,000.00** | LGT-FL1-LIV-01, LGT-FL1-LIV-02, LGT-FL1-LIV-03, LGT-FL1-LIV-04, LGT-FL1-HALL1-01 (+29) |
| `MAT-ELEC-PVC` | Switches, Grounded Outlets & Main Consumer Unit | 20.00 | ea | 260.00 | 5,200.00 | 240.00 | 4,800.00 | **10,000.00** | DB-FL1-MAIN, SW-FL1-LIVING, SW-FL1-HALL1, SW-FL1-BATH1, SW-FL1-KITCHEN (+15) |
| `MAT-ELEC-TBD` | Electric Meter & Main Feeder Cable [needs_review: cable size TBD] | 1.00 | set | 4,500.00 | 4,500.00 | 2,000.00 | 2,000.00 | **6,500.00** | [needs_review] Provisional estimate — ELEC-METER-01 |
| `MAT-WOOD-POLE` | Treated Round Timber Utility Pole 0.20m x 6.50m (incl. Footing) | 1.00 | set | 3,200.00 | 3,200.00 | 1,200.00 | 1,200.00 | **4,400.00** | POLE-ELEC-WOOD-01 |

## Out-of-Scope Items (Excluded from Construction Cost Total)

| Code | Description | Quantity | Unit | Notes |
|---|---|---:|---|---|
| `EXCL-IFCFURNITURE-KITCHEN_COUNTER_MAT` | L-Shaped Kitchen Counter & Granite Top (IfcFurniture) | 2.00 | ea | Excluded from construction cost total (listed to confirm 100% BIM element coverage with no dropped items) — FURN-FL1-KIT-COUNTER-L1, FURN-FL1-KIT-COUNTER-L2 |
| `EXCL-IFCFURNITURE-STAINLESS_SINK` | Kitchen Appliance / Refrigerator (IfcFurniture) | 1.00 | ea | Excluded from construction cost total (listed to confirm 100% BIM element coverage with no dropped items) — FURN-FL1-KIT-FRIDGE |
| `EXCL-IFCFURNITURE-UPHOLSTERY_FABRIC` | Upholstered Furniture — Sofa/Beds (IfcFurniture) | 4.00 | ea | Excluded from construction cost total (listed to confirm 100% BIM element coverage with no dropped items) — FURN-FL1-LIV-SOFA, FURN-FL2-BED1-BED, FURN-FL2-BED3-BED, FURN-FL2-BED4-BED |
| `EXCL-IFCFURNITURE-WOOD_FURNITURE` | Loose Wood Furniture — Tables/Chairs (IfcFurniture) | 6.00 | ea | Excluded from construction cost total (listed to confirm 100% BIM element coverage with no dropped items) — FURN-FL1-LIV-COFFEE-TABLE, FURN-FL1-DIN-TABLE, FURN-FL1-DIN-CHAIR-1, FURN-FL1-DIN-CHAIR-2, FURN-FL1-DIN-CHAIR-3 (+1) |
| `EXCL-ROAD` | Public Concrete Front Road (IfcRoad + Road Slab) | 60.00 | m2 | Excluded from construction cost total (listed to confirm 100% BIM element coverage with no dropped items) — ROAD-FRONT-6M, SLAB-ROAD-FRONT-6M |
| `EXCL-SOIL` | Existing Site Ground Plane (IfcSoil) | 0.00 | m2 | Excluded from construction cost total (listed to confirm 100% BIM element coverage with no dropped items) — SITE-GROUND-00 |

> **Note:** All items listed above are **excluded** from Direct Cost, Factor F, and cost per m2. They are included with quantities solely to verify 100% BIM model coverage with zero dropped elements.

## Technical Notes & Review Checklist (`needs_review`)

- **Pending review (`needs_review`):** `MAT-ELEC-TBD`
- **Declared materials with no referencing elements:** `CONC_PILE`, `CONC_SLAB`
- **Additional roof framing QTO:** Purlin length 497.18 m | Rafter length 296.39 m
