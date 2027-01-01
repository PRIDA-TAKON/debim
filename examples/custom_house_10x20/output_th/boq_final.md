# Final BOQ — Custom Design Residence (10m x 20m) (`PRJ-CUSTOM-10X20`)

## Input Configuration

- **Currency:** `THB`
- **Formulas:** `formulas.yaml` *(Concrete waste +3.0%, Formwork +3.0%, Rebar +7.0%)*
- **Prices:** `prices.yaml`
- **Specs:** `specs.yaml`

## Project Summary

- **Gross Space Area (`IfcSpace`, 20 zones):** 157.80 m2
- **Direct Cost Subtotal:** 1,931,568.24 THB *(Material 1,427,039.59 + Labor 504,528.64)*
- **Factor F:** 1.2500 *(`1.25`)*
- **Grand Total:** **2,414,460.29 THB**
- **Unit Cost per m2 (Direct Cost):** 12,240.61 THB/m2
- **Unit Cost per m2 (incl. Factor F):** **15,300.76 THB/m2**
- **Model Coverage Audit:** Accounted `679/679` elements (unmatched: 0)

## Summary by Division

| Division | Material (THB) | Labor (THB) | Total (THB) | Share |
|---|---:|---:|---:|---:|
| 1. Substructure & Foundation | 49,740.12 | 24,819.86 | 74,559.98 | 3.9% |
| 2. Structural Concrete | 435,614.95 | 109,741.57 | 545,356.52 | 28.2% |
| 3. Structural Steel & Metals | 210,424.97 | 95,583.43 | 306,008.40 | 15.8% |
| 4. Architecture & Finishes | 229,853.96 | 119,516.53 | 349,370.48 | 18.1% |
| 5. Roofing & Accessories | 97,729.56 | 42,460.68 | 140,190.23 | 7.3% |
| 6. Doors, Windows & Glazing | 132,127.50 | 24,526.00 | 156,653.50 | 8.1% |
| 7. Plumbing, Sanitary & Drainage | 120,219.61 | 44,479.92 | 164,699.53 | 8.5% |
| 8. HVAC & Ventilation | 121,695.85 | 22,842.95 | 144,538.80 | 7.5% |
| 9. Electrical Systems | 29,633.08 | 20,557.72 | 50,190.80 | 2.6% |
| **Direct Cost Subtotal** | **1,427,039.59** | **504,528.64** | **1,931,568.24** | **100.0%** |
| **Grand Total (x Factor F 1.2500)** | — | — | **2,414,460.29** | — |

## Itemized Bill of Quantities

### 1. Substructure & Foundation

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-LEAN-CONC` | คอนกรีตหยาบรองก้นฐานราก (1:3:5) | 1.44 | m3 | 1,600.00 | 2,310.40 | 300.00 | 433.20 | **2,743.60** | From foundation QTO |
| `MAT-PILE-CHIP` | ตัดและสกัดหัวเสาเข็ม | 30.00 | ต้น | 0.00 | 0.00 | 170.00 | 5,100.00 | **5,100.00** |  |
| `MAT-PILE-DRIVE` | ค่าแรงตอก/กดเสาเข็ม | 30.00 | ต้น | 0.00 | 0.00 | 620.00 | 18,600.00 | **18,600.00** | Incl. rig mobilization |
| `MAT-PILE-HEX20` | เสาเข็มหกเหลี่ยม 0.20 ม. ยาว 6.00 ม. | 180.00 | m | 250.00 | 45,000.00 | 0.00 | 0.00 | **45,000.00** | 30 piles |
| `MAT-SAND-BEDDING` | ทรายหยาบรองก้นฐานรากบดอัด | 5.28 | m3 | 460.00 | 2,429.72 | 130.00 | 686.66 | **3,116.38** | From foundation QTO |
### 2. Structural Concrete

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-CONC-STR-240` | คอนกรีตผสมเสร็จโครงสร้าง 240 ksc | 53.09 | m3 | 2,080.00 | 110,426.41 | 380.00 | 20,174.06 | **130,600.46** | Waste +3.0% (raw 51.54) — F1-X2-Y2_7, F1-X4_5-Y2_7, F1-X8-Y2_7, F1-X4_5-Y5, F1-X8-Y5 (+173) |
| `MAT-FORMWORK` | ไม้แบบหล่อคอนกรีต (หักใช้ซ้ำ) | 499.61 | m2 | 300.00 | 149,884.07 | 125.00 | 62,451.70 | **212,335.77** | Excl. out-of-scope/screed formwork (214.05 m2) — Waste +3.0% (raw 485.06) |
| `MAT-REBAR-DB12` | เหล็กเส้นข้ออ้อย DB12 (SD40) แปลงจากราคาต่อเส้น (10 ม.) เป็นบาท/กก. | 2,372.93 | kg | 27.70 | 65,736.79 | 4.20 | 9,966.30 | **75,703.09** | Building RC structure only — Waste +7.0% (raw 2,217.69) |
| `MAT-REBAR-DB12_20` | เหล็กข้ออ้อย DB12/20 (SD40) รวมลวดผูก | 128.53 | kg | 27.80 | 3,573.09 | 4.20 | 539.82 | **4,112.91** | Building RC structure only — Waste +7.0% (raw 120.12) |
| `MAT-REBAR-DB16` | เหล็กข้ออ้อย DB16 (SD40) รวมลวดผูก | 53.69 | kg | 27.80 | 1,492.67 | 4.20 | 225.51 | **1,718.18** | Building RC structure only — Waste +7.0% (raw 50.18) |
| `MAT-REBAR-RB6_9` | เหล็กเส้นกลม RB6/9 (SR24) ปลอก/ลวดผูก | 23.37 | kg | 26.80 | 626.28 | 4.50 | 105.16 | **731.44** | Building RC structure only — Waste +7.0% (raw 21.84) |
| `MAT-REBAR-RB9` | เหล็กเส้นกลม RB9 (SR24) รวมลวดผูก | 3,875.96 | kg | 26.80 | 103,875.64 | 4.20 | 16,279.02 | **120,154.66** | Building RC structure only — Waste +7.0% (raw 3,622.39) |
### 3. Structural Steel & Metals

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-GATE-FRONT` | ประตูรั้วหน้าบ้านเหล็กบานเลื่อน | 3.50 | m2 | 2,250.00 | 7,875.00 | 600.00 | 2,100.00 | **9,975.00** | GATE-FRONT-SLIDING |
| `MAT-SS-304` | ราวกันตกสแตนเลส เกรด 304 | 286.69 | kg | 130.00 | 37,269.70 | 42.00 | 12,040.98 | **49,310.67** | RL-FL2-BALC1, RL-FL2-BALC2, RL-FL2-BALC3, RL-FL2-BALC4 |
| `MAT-STEEL-SS400` | เหล็กรูปพรรณโครงสร้าง SS400 ทาสีกันสนิม | 4,790.73 | kg | 34.50 | 165,280.27 | 17.00 | 81,442.45 | **246,722.72** | RL-FL2-STAIR, SC-FRONT-X2-Y2_7, SC-FRONT-X5-Y2_7, SC-FRONT-X8-Y2_7, SC-FRONT-X5-Y5 (+40) |
### 4. Architecture & Finishes

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-CEILING-GYPSUM-9MM` | ฝ้าเพดานยิปซั่มบอร์ด 9 มม. ทาสี | 79.35 | m2 | 225.00 | 17,854.59 | 130.00 | 10,315.99 | **28,170.58** | CEIL-FL1-LIVING, CEIL-FL1-HALL1, CEIL-FL1-DINING, CEIL-FL1-KITCHEN, CEIL-FL2-BED1 (+5) |
| `MAT-CEILING-GYPSUM-MR-9MM` | ฝ้าเพดานยิปซั่มบอร์ดทนชื้น 9 มม. ทาสี | 12.70 | m2 | 275.00 | 3,493.36 | 140.00 | 1,778.44 | **5,271.80** | CEIL-FL1-BATH1, CEIL-FL2-BATH2 |
| `MAT-CEILING-WPC-SLAT` | ฝ้าระแนงไม้เทียม WPC โครงเหล็กกล่อง | 63.62 | m2 | 740.00 | 47,078.80 | 260.00 | 16,541.20 | **63,620.00** | CEIL-EAVE-MAIN-WEST, CEIL-EAVE-MAIN-EAST, CEIL-EAVE-MAIN-SOUTH, CEIL-EAVE-MAIN-NORTH, CEIL-EAVE-FRONT-WEST (+2) |
| `MAT-FLOOR-FIN` | เทปูนทรายปรับระดับพื้นหนา 5 ซม. | 154.05 | m2 | 135.00 | 20,796.75 | 90.00 | 13,864.50 | **34,661.25** | Screed topping (no structural rebar/formwork) — SLAB-FL1-PARK, SLAB-FL1-PORCH, SLAB-FL1-PORCH-STEP-TOP, SLAB-FL1-LIVING, SLAB-FL1-MAIN-FRONT (+12) |
| `MAT-PLYWOOD-18MM` | ไม้อัดกันชื้น 18 มม. เสริมหลังกระจกเงา | 2.00 | set | 800.00 | 1,600.00 | 320.00 | 640.00 | **2,240.00** | PLY-FL1-BATH1-BACKING, PLY-FL2-BATH2-BACKING |
| `MAT-TILE-GRANITO-60X60` | ปูกระเบื้องแกรนิตโต้พื้น 60x60 ซม. | 30.70 | m2 | 390.00 | 11,974.22 | 210.00 | 6,447.66 | **18,421.87** | COV-FL1-BATH1-FLOOR, COV-FL1-REAR-YARD-FLOOR, COV-FL2-BATH2-FLOOR |
| `MAT-WALL-EXT` | ผนังก่ออิฐภายนอก 15 ซม. ฉาบ 2 ด้าน | 175.01 | m2 | 400.00 | 70,005.91 | 205.00 | 35,878.03 | **105,883.93** | W-FL1-EXT-HALL-FRONT, W-FL1-EXT-LIV-LEFT, W-FL1-EXT-LIV-FRONT, W-FL2-EXT-LIV-GABLE, W-FL1-EXT-LIV-RIGHT (+7) |
| `MAT-WALL-INT` | งานผนังก่ออิฐมวลเบาภายใน 10 ซม. ฉาบปูน 2 ด้าน (สูตรบริษัท B) | 173.96 | m2 | 282.33 | 49,113.34 | 175.00 | 30,443.00 | **79,556.34** | W-FL1-INT-Y11, W-FL1-INT-X4, W-FL1-INT-X6, W-FL2-INT-X5-FRONT, W-FL2-INT-Y11 (+7) |
| `MAT-WOOD-SIDING` | ไม้ฝาตีแนวนอนหน้าจั่วทาสี | 18.04 | m2 | 440.00 | 7,936.98 | 200.00 | 3,607.72 | **11,544.70** | GABLE-BACKING-FRONT, GABLE-SIDING-FRONT-01, GABLE-SIDING-FRONT-02, GABLE-SIDING-FRONT-03, GABLE-SIDING-FRONT-04 (+5) |
### 5. Roofing & Accessories

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-FASCIA` | เชิงชายไม้สังเคราะห์ทาสี | 69.40 | m | 195.00 | 13,533.00 | 105.00 | 7,287.00 | **20,820.00** | Perimeter eaves |
| `MAT-INSULATION` | ฉนวนสะท้อนความร้อนใต้หลังคา | 168.18 | m2 | 100.00 | 16,817.69 | 40.00 | 6,727.07 | **23,544.76** | Under-roof foil insulation |
| `MAT-RIDGE-CAP` | ครอบสันหลังคาและตะเข้สัน (Dry Ridge) | 35.31 | m | 265.00 | 9,357.85 | 115.00 | 4,060.96 | **13,418.81** | Ridge 9.70 m + Hip 25.61 m |
| `MAT-ROOF-TILE` | มุงกระเบื้องหลังคาคอนกรีต (CPAC) | 168.18 | m2 | 345.00 | 58,021.02 | 145.00 | 24,385.65 | **82,406.66** | ROOF-MAIN-HIP, ROOF-FRONT-GABLE |
### 6. Doors, Windows & Glazing

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-DOOR-ALUM-GLASS` | ชุดประตู-หน้าต่างอลูมิเนียมกระจกใส 6 มม. | 24.00 | m2 | 3,400.00 | 81,600.00 | 550.00 | 13,200.00 | **94,800.00** | WIN-FL1-LIV-LEFT, WIN-FL1-DIN-RIGHT, D-FL2-BALC1, D-FL2-BALC3, D-FL2-BALC2 (+1) |
| `MAT-DOOR-WOOD` | ชุดประตูไม้พร้อมวงกบและอุปกรณ์ | 17.01 | m2 | 2,750.00 | 46,777.50 | 600.00 | 10,206.00 | **56,983.50** | D-FL1-PARK-HALL, D-FL1-LIVING, D-FL1-REAR, D-FL1-BATH1, D-FL1-KITCHEN (+4) |
| `MAT-LOUVER-PVC` | ช่องเปิดบานเกล็ดพัดลมดูดอากาศ | 3.00 | set | 350.00 | 1,050.00 | 160.00 | 480.00 | **1,530.00** | OPEN-FAN-FL1-BATH1, OPEN-FAN-FL1-KITCHEN, OPEN-FAN-FL2-BATH2 |
| `MAT-MIRROR-6MM` | กระจกเงาเจียรริม หนา 6 มม. | 2.00 | set | 1,350.00 | 2,700.00 | 320.00 | 640.00 | **3,340.00** | MIR-FL1-BATH1-MIRROR, MIR-FL2-BATH2-MIRROR |
### 7. Plumbing, Sanitary & Drainage

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-BRASS-FIT` | วาล์วทองเหลืองและมิเตอร์น้ำ | 2.00 | set | 1,100.00 | 2,200.00 | 380.00 | 760.00 | **2,960.00** | WTR-VALVE-2IN, WTR-METER-01 |
| `MAT-CHROME-FIXTURE` | ก๊อก/ฝักบัว/สายฉีดชำระทองเหลืองชุบโครเมียม | 10.00 | set | 880.00 | 8,800.00 | 280.00 | 2,800.00 | **11,600.00** | SAN-FL1-BATH1-BIDET, SAN-FL1-BATH1-SHOWER, SAN-FL2-BATH2-BIDET, SAN-FL2-BATH2-SHOWER, SAN-FL1-BATH1-FD (+5) |
| `MAT-MANHOLE-RC` | บ่อพักระบายน้ำ คสล. สำเร็จรูป | 8.00 | set | 1,300.00 | 10,400.00 | 550.00 | 4,400.00 | **14,800.00** | DRAIN-MH-01, RW-MH-WEST-NW, RW-MH-WEST-MID, RW-MH-WEST-Y2_7, RW-MH-EAST-NE (+3) |
| `MAT-PUMP-AUTO` | ชุดปั๊มน้ำอัตโนมัติพร้อมแท่นรอง | 1.00 | set | 7,200.00 | 7,200.00 | 1,400.00 | 1,400.00 | **8,600.00** | PUMP-GND-AUTO-01 |
| `MAT-PVC-PIPE` | ท่อ PVC ชั้น 13.5/8.5 รวมข้อต่อ | 214.52 | m | 105.00 | 22,525.11 | 60.00 | 12,871.49 | **35,396.60** | WTR-MAIN-4IN, WTR-TEE-4X2, WTR-BR-2IN-01, WTR-STUB-2IN, PIPE-CW-MAIN-DROP (+58) |
| `MAT-RC-PIPE-600` | ท่อระบายน้ำ คสล. Ø0.30-0.60 ม. | 57.11 | m | 590.00 | 33,694.50 | 260.00 | 14,848.43 | **48,542.93** | DRAIN-PUB-600, RW-DRAIN-WEST-NW-TO-MID, RW-DRAIN-WEST-MID-TO-Y2_7, RW-DRAIN-WEST-Y2_7-TO-MH01, RW-DRAIN-EAST-NE-TO-MID (+3) |
| `MAT-SANITARY-CERAMIC` | ชุดสุขภัณฑ์เซรามิก (โถ/อ่างล้างหน้า) | 4.00 | set | 3,500.00 | 14,000.00 | 700.00 | 2,800.00 | **16,800.00** | SAN-FL1-BATH1-BASIN, SAN-FL1-BATH1-WC, SAN-FL2-BATH2-BASIN, SAN-FL2-BATH2-WC |
| `MAT-SINK-SS` | อ่างล้างจานสแตนเลส 1 หลุม 1 ที่พักจาน | 1.00 | set | 3,000.00 | 3,000.00 | 600.00 | 600.00 | **3,600.00** | SAN-FL1-KIT-SINK-1_BOWL_1_DRAINER |
| `MAT-TANK-PE-1500L` | ถังเก็บน้ำ PE 1,500 ล. / ถังบำบัด 1,600 ล. | 2.00 | set | 9,200.00 | 18,400.00 | 2,000.00 | 4,000.00 | **22,400.00** | TANK-GND-WATER-1500L, TANK-GND-SEPTIC-1600L |
### 8. HVAC & Ventilation

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-COPPER-REF` | ท่อทองแดงส่งน้ำยาแอร์หุ้มฉนวน | 7.33 | m | 245.00 | 1,795.85 | 115.00 | 842.95 | **2,638.80** | REF-FL1-LIVING, REF-FL2-BED1, REF-FL2-BED3, REF-FL2-BED4 |
| `MAT-HVAC-UNIT` | เครื่องปรับอากาศแยกส่วน / พัดลมดูดอากาศ | 11.00 | set | 10,900.00 | 119,900.00 | 2,000.00 | 22,000.00 | **141,900.00** | AC-FL1-LIVING-IN, AC-FL1-LIVING-OUT, AC-FL2-BED1-IN, AC-FL2-BED1-OUT, AC-FL2-BED3-IN (+6) |
### 9. Electrical Systems

| Code | Description | Net Qty | Unit | Mat Rate | Mat Total | Lab Rate | Lab Total | Total (THB) | Notes |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| `MAT-CONDUIT-PVC` | ท่อร้อยสายไฟ uPVC ชั้น 8.5 | 248.37 | m | 35.00 | 8,693.08 | 26.00 | 6,457.72 | **15,150.80** | ELEC-MAIN-POLE-DROP, ELEC-MAIN-UG-FRONT, ELEC-MAIN-UG-WEST, ELEC-MAIN-UG-ENTRY, ELEC-MAIN-WALL-RISER (+131) |
| `MAT-ELEC-DOWNLIGHT` | โคมไฟดาวน์ไลท์ LED ฝังฝ้า (รวมสายไฟย่อย) | 34.00 | จุด | 260.00 | 8,840.00 | 200.00 | 6,800.00 | **15,640.00** | LGT-FL1-LIV-01, LGT-FL1-LIV-02, LGT-FL1-LIV-03, LGT-FL1-LIV-04, LGT-FL1-HALL1-01 (+29) |
| `MAT-ELEC-PVC` | สวิตช์ เต้ารับมีกราวด์ และตู้ควบคุมไฟฟ้า | 20.00 | จุด | 245.00 | 4,900.00 | 220.00 | 4,400.00 | **9,300.00** | DB-FL1-MAIN, SW-FL1-LIVING, SW-FL1-HALL1, SW-FL1-BATH1, SW-FL1-KITCHEN (+15) |
| `MAT-ELEC-TBD` | มิเตอร์ไฟฟ้าและสายเมน [needs_review: รอสรุปขนาดสาย] | 1.00 | set | 4,200.00 | 4,200.00 | 1,800.00 | 1,800.00 | **6,000.00** | [needs_review] Provisional estimate — ELEC-METER-01 |
| `MAT-WOOD-POLE` | เสาไฟฟ้าไม้กลมอาบน้ำยา Ø0.20 ม. ยาว 6.50 ม. | 1.00 | set | 3,000.00 | 3,000.00 | 1,100.00 | 1,100.00 | **4,100.00** | POLE-ELEC-WOOD-01 |

## Out-of-Scope Items (Excluded from Construction Cost Total)

| Code | Description | Quantity | Unit | Notes |
|---|---|---:|---|---|
| `EXCL-IFCFURNITURE-KITCHEN_COUNTER_MAT` | L-Shaped Kitchen Counter & Granite Top (IfcFurniture) | 2.00 | ea | ไม่รวมในยอดราคาก่อสร้าง (แสดงไว้เพื่อยืนยันว่าตรวจสอบครบทุกรายการในโมเดล BIM ไม่มีตกหล่น) — FURN-FL1-KIT-COUNTER-L1, FURN-FL1-KIT-COUNTER-L2 |
| `EXCL-IFCFURNITURE-STAINLESS_SINK` | Kitchen Appliance / Refrigerator (IfcFurniture) | 1.00 | ea | ไม่รวมในยอดราคาก่อสร้าง (แสดงไว้เพื่อยืนยันว่าตรวจสอบครบทุกรายการในโมเดล BIM ไม่มีตกหล่น) — FURN-FL1-KIT-FRIDGE |
| `EXCL-IFCFURNITURE-UPHOLSTERY_FABRIC` | Upholstered Furniture — Sofa/Beds (IfcFurniture) | 4.00 | ea | ไม่รวมในยอดราคาก่อสร้าง (แสดงไว้เพื่อยืนยันว่าตรวจสอบครบทุกรายการในโมเดล BIM ไม่มีตกหล่น) — FURN-FL1-LIV-SOFA, FURN-FL2-BED1-BED, FURN-FL2-BED3-BED, FURN-FL2-BED4-BED |
| `EXCL-IFCFURNITURE-WOOD_FURNITURE` | Loose Wood Furniture — Tables/Chairs (IfcFurniture) | 6.00 | ea | ไม่รวมในยอดราคาก่อสร้าง (แสดงไว้เพื่อยืนยันว่าตรวจสอบครบทุกรายการในโมเดล BIM ไม่มีตกหล่น) — FURN-FL1-LIV-COFFEE-TABLE, FURN-FL1-DIN-TABLE, FURN-FL1-DIN-CHAIR-1, FURN-FL1-DIN-CHAIR-2, FURN-FL1-DIN-CHAIR-3 (+1) |
| `EXCL-ROAD` | Public Concrete Front Road (IfcRoad + Road Slab) | 60.00 | m2 | ไม่รวมในยอดราคาก่อสร้าง (แสดงไว้เพื่อยืนยันว่าตรวจสอบครบทุกรายการในโมเดล BIM ไม่มีตกหล่น) — ROAD-FRONT-6M, SLAB-ROAD-FRONT-6M |
| `EXCL-SOIL` | Existing Site Ground Plane (IfcSoil) | 0.00 | m2 | ไม่รวมในยอดราคาก่อสร้าง (แสดงไว้เพื่อยืนยันว่าตรวจสอบครบทุกรายการในโมเดล BIM ไม่มีตกหล่น) — SITE-GROUND-00 |

> **Note:** All items listed above are **excluded** from Direct Cost, Factor F, and cost per m2. They are included with quantities solely to verify 100% BIM model coverage with zero dropped elements.

## Technical Notes & Review Checklist (`needs_review`)

- **Pending review (`needs_review`):** `MAT-ELEC-TBD`
- **Declared materials with no referencing elements:** `CONC_PILE`, `CONC_SLAB`
- **Additional roof framing QTO:** Purlin length 497.18 m | Rafter length 296.39 m
