# Function Diagram & Spatial Program — Custom Residence (10m × 20m)

## 1. Function Diagram (Spatial Connectivity)

```mermaid
flowchart TD
    ROAD["Front Concrete Road 6.00 m (South Y <= 0)"]
    PARK["Carport 2.5 x 5.3 m (EL +0.05 m)"]
    PORCH["Porch 3.5 x 2.3 m (EL +0.45 m + 1 Step)"]
    LIVING["Living Room 3.5 x 3.0 m (EL +0.50 m)"]
    HALL1["Ground Hall: 4.0 x 3.0 m (EL +0.50 m)"]
    DINING["Dining Room 2.0 x 3.0 m (EL +0.50 m)"]
    KITCHEN["Kitchen 2.0 x 3.5 m (EL +0.50 m)"]
    BATH1["Bathroom 1: 2.0 x 3.5 m (EL +0.45 m)"]
    STAIR1["Staircase 1: 2.0 x 3.5 m (EL +0.50 m)"]
    REAR_YARD["Rear Service Yard: 6.0 x 3.0 m (EL +0.45 m, Granito 60x60)"]

    STAIR2["Staircase 2: 2.0 x 3.5 m (7.00 sq.m)"]
    HALL2["Upper Hall: 3.0 x 3.0 + 2.0 x 3.5 m (16.00 sq.m)"]
    BATH2["Bathroom 2: 2.0 x 3.5 m (EL +3.45 m)"]
    BED1["Bedroom 1: 3.0 x 3.0 m (9.00 sq.m)"]
    BED3["Bedroom 3: 3.0 x 3.0 m (9.00 sq.m)"]
    BED4["Bedroom 4: 3.0 x 3.0 m (9.00 sq.m)"]
    BALC1["Balcony 1 (Bed 1): 1.0 x 3.0 m (EL +3.45 m)"]
    BALC2["Balcony 2 (Upper Hall): 1.0 x 3.0 m (EL +3.45 m)"]
    BALC3["Balcony 3 (Bed 3): 1.0 x 3.0 m (EL +3.45 m)"]
    BALC4["Balcony 4 (Bed 4): 1.0 x 3.0 m (EL +3.45 m)"]

    ROAD --> PARK
    PARK -->|"1 Step (+0.05 -> +0.25 -> +0.45)"| PORCH
    PORCH --> LIVING
    LIVING --> HALL1
    HALL1 --> DINING
    DINING <--> KITCHEN
    KITCHEN --> REAR_YARD
    HALL1 --> BATH1
    HALL1 --> STAIR1

    STAIR1 <== "Up / Down to 2nd Floor" ==> STAIR2
    STAIR2 --> HALL2
    HALL2 --> BATH2
    HALL2 --> BALC2
    HALL2 --> BED1
    HALL2 --> BED3
    HALL2 --> BED4
    BED1 --> BALC1
    BED3 --> BALC3
    BED4 --> BALC4
```

> [!NOTE]
> **Negative Adjacency & Flow Notes:**
> - **Bathroom 1 (`2×3.5 m`)** is accessed directly from **Ground Hall (`4×3 m`)**, never opening directly into the dining zone.
> - **Kitchen (`2×3.5 m`)** connects directly to **Dining (`2×3 m`)** and is positioned on the left/rear wet zone for short, direct gravity drainage to `DRAIN-MH-01` (bottom-left).

---

## 2. Spatial Program Summary

| Storey | Room / Space | Dimensions (m) | Area (m²) | Zone |
|---|---|---:|---:|---|
| 1st Floor | Carport (+0.05 m) | 2.50 × 5.30 | 13.25 | Semi-Public (Front) |
| 1st Floor | Porch (+0.45 m + 1 Step) | 3.50 × 2.30 | 8.05 | Semi-Public |
| 1st Floor | Living Room (+0.50 m) | 3.50 × 3.00 | 10.50 | Public |
| 1st Floor | Ground Hall (+0.50 m) | 4.00 × 3.00 | 12.00 | Circulation Hub |
| 1st Floor | Dining Room (+0.50 m) | 2.00 × 3.00 | 6.00 | Semi-Private |
| 1st Floor | Kitchen (+0.50 m) | 2.00 × 3.50 | 7.00 | Service |
| 1st Floor | Bathroom 1 (+0.45 m) | 2.00 × 3.50 | 7.00 | Service |
| 1st Floor | Staircase 1 (Up, +0.50 m) | 2.00 × 3.50 | 7.00 | Vertical Circulation |
| 1st Floor | Rear Service Yard (+0.45 m, Concrete + Granito 60×60) | 6.00 × 3.00 | 18.00 | Service / Semi-Outdoor |
| **1st Floor Total** | | | **88.80** | |
| 2nd Floor | Staircase 2 (Down) | 2.00 × 3.50 | 7.00 | Vertical Circulation |
| 2nd Floor | Upper Hall (Incl. Front Living/Hall Area) | 2.00×3.50 + 3.00×3.00 | 16.00 | Circulation / Family |
| 2nd Floor | Bathroom 2 (+3.45 m) | 2.00 × 3.50 | 7.00 | Service |
| 2nd Floor | Bedroom 1 | 3.00 × 3.00 | 9.00 | Private |
| 2nd Floor | Bedroom 3 | 3.00 × 3.00 | 9.00 | Private |
| 2nd Floor | Bedroom 4 | 3.00 × 3.00 | 9.00 | Private |
| 2nd Floor | Balconies (4 Units, +3.45 m) | 1.00 × 3.00 (×4) | 12.00 | Semi-Outdoor |
| **2nd Floor Total** | | | **69.00** | |
| **Grand Total** | | | **157.80** | |

- **Eaves & Exterior Soffits:** Extended eaves (`1.30 m` on the main hip roof, `0.90 m` on the front gable roof) with prefabricated WPC wood slat soffit ceilings on box steel framing at `+6.80 m` / `+3.80 m`.

---

## 3. Site Fit & Thai Building Code Check (10 × 20 m Lot = 200 m²)

- **OSR (Open Space Ratio):** `~67%` (Passes Thai MR / BMA requirement of $\ge 30\%$)
- **Side Setbacks:** On a `10.00 m` wide lot, maintaining `2.00 m` side setbacks for walls with openings leaves `6.00 m` building width (`X=2.00` to `X=8.00`).

---

## 4. Electrical System Diagram (Main Feeder → Panel → Switches → Room Loads)

```mermaid
flowchart LR
    MAIN["Round Timber Pole (POLE-ELEC-WOOD-01)<br/>Electric Meter (ELEC-METER-01)"] -->|"Underground Conduit (-0.50 m, THW 2x16 sq.mm.)<br/>ELEC-MAIN-POLE-DROP -> UG-FRONT -> UG-WEST -> WALL-RISER"| DB["Main Panel DB-FL1-MAIN<br/>(14-Circuit Consumer Unit, FL1 Hall)"]

    %% 1st Floor: Lighting & Exhaust Fans
    DB -->|"Lighting Circuit L1 (FL1)"| SW_LIV["SW-FL1-LIVING<br/>(3 gangs)"]
    SW_LIV --> LGT_LIV["Living Room<br/>LGT-FL1-LIV-01..04 (12W × 4)"]

    DB -->|"Lighting Circuit L1"| SW_HALL1["SW-FL1-HALL1<br/>(2 gangs)"]
    SW_HALL1 --> LGT_HALL1["Ground Hall<br/>LGT-FL1-HALL1-01..04 (9W × 4)"]
    SW_HALL1 --> LGT_DIN["Dining Room<br/>LGT-FL1-DIN-01..02 (12W × 2)"]

    DB -->|"Lighting Circuit L1"| SW_BATH1["SW-FL1-BATH1<br/>(2 gangs)"]
    SW_BATH1 --> LGT_BATH1["Bathroom 1<br/>LGT-FL1-BATH1-01..02 (9W IP44 × 2)"]
    SW_BATH1 --> FAN_BATH1["Bath 1 Exhaust Fan<br/>FAN-FL1-BATH1-EXHAUST"]

    DB -->|"Lighting Circuit L1"| SW_KIT["SW-FL1-KITCHEN<br/>(2 gangs)"]
    SW_KIT --> LGT_KIT["Kitchen<br/>LGT-FL1-KIT-01..02 (15W × 2)"]
    SW_KIT --> FAN_KIT["Kitchen Exhaust Fan<br/>FAN-FL1-KITCHEN-EXHAUST"]

    %% 2nd Floor: Lighting & Exhaust Fans (via COND-FL1-DB-RISER)
    DB -->|"COND-FL1-DB-RISER<br/>Lighting Circuit L2 (FL2)"| SW_BED1["SW-FL2-BED1<br/>(2 gangs)"]
    SW_BED1 --> LGT_BED1["Bedroom 1<br/>LGT-FL2-BED1-01..04 (9W × 4)"]
    SW_BED1 --> LGT_H2F["Upper Hall Front/Mid/Stair 2<br/>LGT-FL2-HALL2F/M/STAIR2 (9W × 6)"]

    DB -->|"Lighting Circuit L2"| SW_BATH2["SW-FL2-BATH2<br/>(2 gangs)"]
    SW_BATH2 --> LGT_BATH2["Bathroom 2<br/>LGT-FL2-BATH2-01..02 (9W IP44 × 2)"]
    SW_BATH2 --> FAN_BATH2["Bath 2 Exhaust Fan<br/>FAN-FL2-BATH2-EXHAUST"]

    DB -->|"Lighting Circuit L2"| SW_BED3["SW-FL2-BED3<br/>(2 gangs)"]
    SW_BED3 --> LGT_BED3["Bedroom 3<br/>LGT-FL2-BED3-01..04 (9W × 4)"]

    DB -->|"Lighting Circuit L2"| SW_BED4["SW-FL2-BED4<br/>(2 gangs)"]
    SW_BED4 --> LGT_BED4["Bedroom 4<br/>LGT-FL2-BED4-01..04 (9W × 4)"]

    %% Receptacles, AC & Water Pump
    DB -->|"Power Circuit P1 (FL1)"| OUT_FL1["FL1 Outlets<br/>OUT-FL1-LIV-TV (4g), LIV-SOFA (2g),<br/>DIN (2g), KIT-FRIDGE (2g),<br/>KIT-COUNTER (3g), BATH1 (1g WP)"]
    DB -->|"Power Circuit P2 (FL2)"| OUT_FL2["FL2 Outlets<br/>OUT-FL2-BED1 (2g), BED3 (2g),<br/>BED4 (2g), BATH2 (1g WP)"]
    DB -->|"AC Circuits AC1-AC4"| AC_UNITS["Air Conditioning<br/>AC-FL1-LIVING (18k BTU)<br/>AC-FL2-BED1/3/4 (12k BTU × 3)"]
    DB -->|"COND-FL1-TO-PUMP-STUB -> TO-PUMP -> DROP<br/>Pump Circuit"| OUT_PUMP["Rear Weatherproof Outlet<br/>OUT-GND-PUMP (1g WP)"] --> PUMP_E["Auto Water Pump 250W<br/>PUMP-GND-AUTO-01"]
```

---

## 5. Plumbing & Sanitary System Diagram

```mermaid
flowchart TD
    %% Cold Water
    WTR_MAIN["Public Water Main 4-in (WTR-MAIN-4IN)"] --> WTR_METER["Water Meter 2-in (WTR-METER-01)"]
    WTR_METER -->|"WTR-STUB-2IN -> PIPE-CW-MAIN-DROP<br/>-> WEST-YARD (X=1.50) -> TURN-TANK"| TANK_W["1,500L Water Storage Tank<br/>(TANK-GND-WATER-1500L)"]
    TANK_W -->|"PIPE-CW-TANK-TO-PUMP"| PUMP_W["Auto Water Pump 250W<br/>(PUMP-GND-AUTO-01)"]
    PUMP_W -->|"PIPE-CW-PUMP-TO-WEST -> TO-FL1-BATH (+0.90)"| FL1_BATH["Bathroom 1: WC, Basin, Shower"]
    FL1_BATH -->|"PIPE-CW-FL1-KITCHEN-BRANCH"| FL1_KIT["Kitchen Sink (SAN-FL1-KIT-SINK)"]
    FL1_BATH -->|"PIPE-CW-RISER-FL1-FL2 -> HEADER (+3.90) -> SHOWER-RISER (+4.45)"| FL2_BATH["Bathroom 2: WC, Basin, Shower"]

    %% Soil / Blackwater
    FL2_WC["FL2 WC (SAN-FL2-BATH2-WC)"] -->|"BRANCH -> PIPE-SOIL-FL2-WC-STACK (Ø100)"| FL1_WC["FL1 WC (SAN-FL1-BATH1-WC)"]
    FL1_WC -->|"BRANCH -> PIPE-SOIL-FL1-WC-TO-SAT (Ø100)"| SAT["1,600L Underground Septic Tank<br/>(TANK-GND-SEPTIC-1600L)"]
    SAT -->|"PIPE-SOIL-SAT-TO-WEST (X=1.35 Clear of Footings) -> TO-MH01 (Ø100, slope >= 1%)"| MH01["Public Drainage Manhole<br/>(DRAIN-MH-01)"]

    %% Waste / Greywater
    FL2_WASTE["FL2 Basin + Shower + Floor Drain (SAN-FL2-BATH2-FD)"] -->|"PIPE-WASTE-FL2-STACK (Ø75) -> STACK-OUT"| FL1_WASTE["FL1 Basin + Shower + Floor Drain (SAN-FL1-BATH1-FD)"]
    FL1_KIT_W["Kitchen Sink"] -->|"KITCHEN-DROP -> KITCHEN-TO-WEST (Ø50, slope 2%)"| WASTE_LINE["West Combined Waste Drain"]
    FL1_WASTE --> WASTE_LINE
    WASTE_LINE -->|"PIPE-WASTE-BATH-TO-MH01 (Ø75)"| MH01

    %% Stormwater / Rain Gutters & Balcony Drains
    ROOF_GUTTERS["0.40 m Rain Gutters: Main Roof (1.30 m Eave) & Front Gable (0.90 m Eave)<br/>GUTTER-MAIN-* / GUTTER-FRONT-*"] -->|"45° Offset & Wall-Hugging Downspouts (X=1.82 / 8.18)<br/>RW-DS-*"| RW_DRAIN["Ø0.30 m Concrete Storm Drains (slope >= 1%)<br/>+ Catch Basins every 10 m & at Y2_7 (RW-MH-*)"]
    BALC_FD["Balcony 1–4 Floor Drains<br/>SAN-FL2-BALC1..4-FD"] -->|"PIPE-WASTE-BALC1..4-FD (Ø50)"| RW_DRAIN
    RW_DRAIN --> MH01
```

---

## 6. HVAC Refrigerant Diagram (Insulated Copper Lines)

```mermaid
flowchart LR
    AC1_IN["AC-FL1-LIVING-IN (18k BTU, z=+2.12)"] <-->|"REF-FL1-LIVING (Ø16mm Copper)"| AC1_OUT["AC-FL1-LIVING-OUT (z=+0.60)"]
    AC2_IN["AC-FL2-BED1-IN (12k BTU, z=+2.12)"] <-->|"REF-FL2-BED1 (Ø13mm Copper)"| AC2_OUT["AC-FL2-BED1-OUT (z=+0.60)"]
    AC3_IN["AC-FL2-BED3-IN (12k BTU, z=+2.12)"] <-->|"REF-FL2-BED3 (Ø13mm Copper)"| AC3_OUT["AC-FL2-BED3-OUT (z=+0.60)"]
    AC4_IN["AC-FL2-BED4-IN (12k BTU, z=+2.12)"] <-->|"REF-FL2-BED4 (Ø13mm Copper)"| AC4_OUT["AC-FL2-BED4-OUT (z=+0.60)"]
```

---

## 7. HVAC Condensate Drain Diagram (Ø20mm PVC)

```mermaid
flowchart LR
    AC1_IN -->|"CONDENSATE-FL1-LIVING (Ø20mm, slope 2%)"| DRAIN_E["East Perimeter Drain"]
    AC2_IN -->|"CONDENSATE-FL2-BED1 (Ø20mm, slope 2%)"| RW_SW["RW-DS-MAIN-SW-VERT (X=1.82)"]
    AC3_IN -->|"CONDENSATE-FL2-BED3 (Ø20mm, slope 2%)"| RW_NW["RW-DS-MAIN-NW-VERT (X=1.82)"]
    AC4_IN -->|"CONDENSATE-FL2-BED4 (Ø20mm, slope 2%)"| RW_NE["RW-DS-MAIN-NE-VERT (X=8.18)"]
```
