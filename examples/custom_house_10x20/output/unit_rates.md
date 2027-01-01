# Unit Rate Analysis — Custom Design Residence (10m x 20m) (`PRJ-CUSTOM-10X20`)

- **Target Currency:** `THB`
- **Exchange Rates:** 1 USD = 34.5000 THB

---

## `MAT-WALL-INT` — Interior AAC Block Wall 10cm (Plastered Both Sides — Computed from Raw Materials)

- **Unit:** `m2` | **Material/Unit:** 303.50 THB | **Labor/Unit:** 190.00 THB | **Total Unit Rate:** **493.50 THB**

| Ref | Component | Qty/Unit | Waste% | Effective Qty | Unit | Rate (THB) | Mat Cost | Lab Cost | Notes |
|---|---|---:|---:|---:|---|---:|---:|---:|---|
| `RAW-AAC-BLOCK-75MM` | AAC Lightweight Block 7.5cm (20x60cm) | 8.3300 | 5.0% | 8.7465 | block | 26.00 | 227.41 | 0.00 | AAC block 20x60cm |
| `RAW-CEMENT-BAG-50KG` | Blended Portland Cement (50 kg bag) | 0.3400 | 5.0% | 0.3570 | bag | 145.00 | 51.77 | 0.00 |  |
| `RAW-SAND-FINE` | Fine River Sand (Masonry / Plaster / Screed) | 0.0420 | 10.0% | 0.0462 | m3 | 520.00 | 24.02 | 0.00 |  |
| `RAW-WATER` | Clean Mixing Water | 0.0150 | 0.0% | 0.0150 | m3 | 20.00 | 0.30 | 0.00 |  |

## `MAT-FLOOR-FIN` — Cement-Sand Floor Screed Topping 5cm (Computed from Raw Materials)

- **Unit:** `m2` | **Material/Unit:** 107.80 THB | **Labor/Unit:** 95.00 THB | **Total Unit Rate:** **202.80 THB**

| Ref | Component | Qty/Unit | Waste% | Effective Qty | Unit | Rate (THB) | Mat Cost | Lab Cost | Notes |
|---|---|---:|---:|---:|---|---:|---:|---:|---|
| `RAW-CEMENT-BAG-50KG` | Blended Portland Cement (50 kg bag) | 0.4800 | 5.0% | 0.5040 | bag | 145.00 | 73.08 | 0.00 |  |
| `RAW-SAND-FINE` | Fine River Sand (Masonry / Plaster / Screed) | 0.0600 | 10.0% | 0.0660 | m3 | 520.00 | 34.32 | 0.00 |  |
| `RAW-WATER` | Clean Mixing Water | 0.0200 | 0.0% | 0.0200 | m3 | 20.00 | 0.40 | 0.00 |  |

## `MAT-REBAR-DB12` — Deformed Rebar DB12 (SD40) — Converted from Price per 10m Bar to THB/kg

- **Unit:** `kg` | **Material/Unit:** 28.49 THB | **Labor/Unit:** 4.50 THB | **Total Unit Rate:** **32.99 THB**

| Ref | Component | Qty/Unit | Waste% | Effective Qty | Unit | Rate (THB) | Mat Cost | Lab Cost | Notes |
|---|---|---:|---:|---:|---|---:|---:|---:|---|
| `RAW-DB12-10M-BAR` | Deformed Rebar DB12 (SD40) 10m Bar (8.88 kg/bar) | 0.1126 | 0.0% | 0.1126 | bar | 253.00 | 28.49 | 0.00 | Unit conversion: 10m bar (8.88 kg/bar) -> kg |

## `MAT-HVAC-UNIT` — Split-Type Air Conditioner / Exhaust Fan (Converted from USD -> THB)

- **Unit:** `set` | **Material/Unit:** 11,557.50 THB | **Labor/Unit:** 2,200.00 THB | **Total Unit Rate:** **13,757.50 THB**

| Ref | Component | Qty/Unit | Waste% | Effective Qty | Unit | Rate (THB) | Mat Cost | Lab Cost | Notes |
|---|---|---:|---:|---:|---|---:|---:|---:|---|
| `RAW-HVAC-IMPORT-USD` | Imported Air Conditioner Unit (USD Reference Price) | 1.0000 | 0.0% | 1.0000 | set | 11,557.50 | 11,557.50 | 0.00 | FX conversion USD -> THB via exchange_rates |
