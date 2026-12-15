# Function Diagram & Spatial Program — Custom Residence (10m × 20m)

## 1. Function Diagram (ผังความสัมพันธ์เชิงพื้นที่)

```mermaid
flowchart TD
    ROAD["ถนนคอนกรีตหน้าบ้าน 6.00 ม. (ด้านล่าง Y <= 0)"]
    PARK["จอดรถ 2.5 x 5.0 ม. (12.50 ตร.ม.)"]
    PORCH["เฉลียง 2.6 x 2.3 ม. (5.98 ตร.ม.)"]
    LIVING["รับแขก 3.0 x 3.0 ม. (9.00 ตร.ม.)"]
    HALL1["โถงชั้น 1: 4.0 x 3.0 ม. (12.00 ตร.ม.)"]
    DINING["อาหาร 2.0 x 3.0 ม. (6.00 ตร.ม.)"]
    KITCHEN["ครัว 2.0 x 3.0 ม. (6.00 ตร.ม.)"]
    BATH1["ห้องน้ำชั้น 1: 2.0 x 3.0 ม. (6.00 ตร.ม.)"]
    STAIR1["บันไดชั้น 1: 3.5 x 2.0 ม. (7.00 ตร.ม.)"]

    STAIR2["บันไดชั้น 2: 2.0 x 3.5 ม. (7.00 ตร.ม.)"]
    HALL2["โถงชั้น 2: 3.0 x 3.0 + 2.0 x 3.5 ม. (16.00 ตร.ม.)"]
    BATH2["ห้องน้ำชั้น 2: 2.0 x 3.5 ม. (7.00 ตร.ม.)"]
    BED1["ห้องนอน 1: 3.0 x 3.0 ม. (9.00 ตร.ม.)"]
    BED3["ห้องนอน 3: 3.0 x 3.0 ม. (9.00 ตร.ม.)"]
    BED4["ห้องนอน 4: 3.0 x 3.0 ม. (9.00 ตร.ม.)"]
    BALC1["ระเบียงห้องนอน 1: 1.0 x 3.0 ม. (3.00 ตร.ม.)"]
    BALC2["ระเบียงโถงชั้น 2: 1.0 x 3.0 ม. (3.00 ตร.ม.)"]
    BALC3["ระเบียงห้องนอน 3: 1.0 x 3.0 ม. (3.00 ตร.ม.)"]
    BALC4["ระเบียงห้องนอน 4: 1.0 x 3.0 ม. (3.00 ตร.ม.)"]

    ROAD --> PARK
    PARK --> PORCH
    PORCH --> LIVING
    LIVING --> HALL1
    HALL1 --> DINING
    DINING <--> KITCHEN
    HALL1 --> BATH1
    HALL1 --> STAIR1

    STAIR1 <== "ขึ้น-ลง ชั้น 2" ==> STAIR2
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
> - **ห้องน้ำชั้น 1 (`2×3`)** เข้าจาก **โถง (`4×3`)** โดยตรง ไม่เปิดประตูเข้าหาโซนอาหาร
> - **ครัว (`2×3`)** เชื่อมต่อกับ **อาหาร (`2×3`)** และวางโซนฝั่งซ้าย/หลังได้สะดวกต่อการเดินท่อน้ำทิ้งลงบ่อพัก `DRAIN-MH-01` (ซ้ายล่าง)

---

## 2. Spatial Program Summary (สรุปพื้นที่ใช้สอย)

| ชั้น | ห้อง / พื้นที่ | ขนาด (ม.) | พื้นที่ (ตร.ม.) | โซน |
|---|---|---:|---:|---|
| ชั้น 1 | จอดรถ | 2.50 × 5.00 | 12.50 | กึ่งสาธารณะ (หน้าบ้าน) |
| ชั้น 1 | เฉลียง | 2.60 × 2.30 | 5.98 | กึ่งสาธารณะ |
| ชั้น 1 | รับแขก | 3.00 × 3.00 | 9.00 | สาธารณะ |
| ชั้น 1 | โถง | 4.00 × 3.00 | 12.00 | จุดแจกทางเดิน |
| ชั้น 1 | อาหาร | 2.00 × 3.00 | 6.00 | กึ่งส่วนตัว |
| ชั้น 1 | ครัว | 2.00 × 3.00 | 6.00 | บริการ |
| ชั้น 1 | ห้องน้ำ 1 | 2.00 × 3.00 | 6.00 | บริการ |
| ชั้น 1 | บันได (ขึ้น) | 3.50 × 2.00 | 7.00 | สัญจรแนวดิ่ง |
| **รวมชั้น 1** | | | **64.48** | |
| ชั้น 2 | บันได (ลง) | 2.00 × 3.50 | 7.00 | สัญจรแนวดิ่ง |
| ชั้น 2 | โถงชั้น 2 (รวมพื้นที่ห้องนอน 2 เดิมหน้าบันได) | 2.00×3.50 + 3.00×3.00 | 16.00 | จุดแจกทางเดิน / นั่งเล่น |
| ชั้น 2 | ห้องน้ำ 2 | 2.00 × 3.50 | 7.00 | บริการ |
| ชั้น 2 | ห้องนอน 1 | 3.00 × 3.00 | 9.00 | ส่วนตัว |
| ชั้น 2 | ห้องนอน 3 | 3.00 × 3.00 | 9.00 | ส่วนตัว |
| ชั้น 2 | ห้องนอน 4 | 3.00 × 3.00 | 9.00 | ส่วนตัว |
| ชั้น 2 | ระเบียง (4 จุด) | 1.00 × 3.00 (×4) | 12.00 | กึ่งภายนอก |
| **รวมชั้น 2** | | | **69.00** | |
| **รวมทั้งหมด** | | | **119.28** | |

---

## 3. Site Fit & Thai Building Code Check (ที่ดิน 10 × 20 ม. = 200 ตร.ม.)

- **OSR (ที่ว่างปราศจากสิ่งปกคลุม):** `~67%` (ผ่านเกณฑ์ $\ge 30\%$ ของ กทม./กฎกระทรวง)
- **ระยะร่นด้านข้าง:** ที่ดินกว้าง `10.00` ม. หากเว้นระยะร่นช่องเปิดข้างละ `2.00` ม. จะเหลือความกว้างตัวบ้าน `6.00` ม. (พอดีกับ `2.0 + 4.0` หรือ `3.0 + 3.0` ม.!) หรือหากด้านใดเป็นผนังทึบเว้น `0.50` ม. จะได้ความกว้างอาคารมากขึ้น

---

## 4. Electrical System Diagram (ไดอะแกรมระบบไฟฟ้า: เมนไฟ → ตู้ไฟ → สวิตช์ → โหลดแยกตามห้อง)

```mermaid
flowchart LR
    MAIN["เมนไฟฟ้าหลัก (จากเสาไฟฟ้าหน้าบ้าน)"] --> DB["ตู้ไฟหลัก DB-FL1-MAIN<br/>(Consumer Unit 14 วงจร, โถงชั้น 1)"]

    %% ชั้น 1: แสงสว่าง & พัดลมดูดอากาศ
    DB -->|"วงจรแสงสว่าง L1 (FL1)"| SW_LIV["SW-FL1-LIVING<br/>(3 gangs)"]
    SW_LIV --> LGT_LIV["ห้องรับแขก<br/>LGT-FL1-LIV-01..04 (12W × 4)"]

    DB -->|"วงจรแสงสว่าง L1"| SW_HALL1["SW-FL1-HALL1<br/>(2 gangs)"]
    SW_HALL1 --> LGT_HALL1["โถงชั้น 1<br/>LGT-FL1-HALL1-01..04 (9W × 4)"]
    SW_HALL1 --> LGT_DIN["ห้องอาหาร<br/>LGT-FL1-DIN-01..02 (12W × 2)"]

    DB -->|"วงจรแสงสว่าง L1"| SW_BATH1["SW-FL1-BATH1<br/>(2 gangs)"]
    SW_BATH1 --> LGT_BATH1["ห้องน้ำ 1<br/>LGT-FL1-BATH1-01..02 (9W IP44 × 2)"]
    SW_BATH1 --> FAN_BATH1["พัดลมดูดอากาศห้องน้ำ 1<br/>FAN-FL1-BATH1-EXHAUST"]

    DB -->|"วงจรแสงสว่าง L1"| SW_KIT["SW-FL1-KITCHEN<br/>(2 gangs)"]
    SW_KIT --> LGT_KIT["ห้องครัว<br/>LGT-FL1-KIT-01..02 (15W × 2)"]
    SW_KIT --> FAN_KIT["พัดลมดูดอากาศครัว<br/>FAN-FL1-KITCHEN-EXHAUST"]

    %% ชั้น 2: แสงสว่าง & พัดลมดูดอากาศ (ผ่านท่อยืน COND-FL1-DB-RISER)
    DB -->|"COND-FL1-DB-RISER<br/>วงจรแสงสว่าง L2 (FL2)"| SW_BED1["SW-FL2-BED1<br/>(2 gangs)"]
    SW_BED1 --> LGT_BED1["ห้องนอน 1<br/>LGT-FL2-BED1-01..04 (9W × 4)"]
    SW_BED1 --> LGT_H2F["โถงชั้น 2 หน้า/กลาง/บันได<br/>LGT-FL2-HALL2F/M/STAIR2 (9W × 6)"]

    DB -->|"วงจรแสงสว่าง L2"| SW_BATH2["SW-FL2-BATH2<br/>(2 gangs)"]
    SW_BATH2 --> LGT_BATH2["ห้องน้ำ 2<br/>LGT-FL2-BATH2-01..02 (9W IP44 × 2)"]
    SW_BATH2 --> FAN_BATH2["พัดลมดูดอากาศห้องน้ำ 2<br/>FAN-FL2-BATH2-EXHAUST"]

    DB -->|"วงจรแสงสว่าง L2"| SW_BED3["SW-FL2-BED3<br/>(2 gangs)"]
    SW_BED3 --> LGT_BED3["ห้องนอน 3<br/>LGT-FL2-BED3-01..04 (9W × 4)"]

    DB -->|"วงจรแสงสว่าง L2"| SW_BED4["SW-FL2-BED4<br/>(2 gangs)"]
    SW_BED4 --> LGT_BED4["ห้องนอน 4<br/>LGT-FL2-BED4-01..04 (9W × 4)"]

    %% วงจรปลั๊กไฟ & เครื่องปรับอากาศ
    DB -->|"วงจรเต้ารับ P1 (FL1)"| OUT_FL1["เต้ารับชั้น 1<br/>OUT-FL1-LIV-TV (4g), LIV-SOFA (2g),<br/>DIN (2g), KIT-FRIDGE (2g),<br/>KIT-COUNTER (3g), BATH1 (1g WP)"]
    DB -->|"วงจรเต้ารับ P2 (FL2)"| OUT_FL2["เต้ารับชั้น 2<br/>OUT-FL2-BED1 (2g), BED3 (2g),<br/>BED4 (2g), BATH2 (1g WP)"]
    DB -->|"วงจรแอร์ AC1-AC4"| AC_UNITS["เครื่องปรับอากาศ<br/>AC-FL1-LIVING (18k BTU)<br/>AC-FL2-BED1/3/4 (12k BTU × 3)"]
    DB -->|"COND-FL1-TO-PUMP<br/>วงจรปั๊มน้ำ"| OUT_PUMP["เต้ารับกันน้ำหลังบ้าน<br/>OUT-GND-PUMP (1g WP)"] --> PUMP_E["ปั๊มน้ำอัตโนมัติ 250W<br/>PUMP-GND-AUTO-01"]
```

---

## 5. Plumbing & Sanitary System Diagram (ไดอะแกรมระบบประปาและสุขาภิบาล)

```mermaid
flowchart TD
    %% น้ำดี (Cold Water)
    WTR_MAIN["ประปาหลัก 4 นิ้ว (WTR-MAIN-4IN)"] --> WTR_METER["มิเตอร์น้ำ 2 นิ้ว (WTR-METER-01)"]
    WTR_METER -->|"PIPE-CW-MAIN-TO-TANK"| TANK_W["ถังเก็บน้ำสำเร็จรูป 1,500L<br/>(TANK-GND-WATER-1500L)"]
    TANK_W -->|"PIPE-CW-TANK-TO-PUMP"| PUMP_W["ปั๊มน้ำอัตโนมัติ 250W<br/>(PUMP-GND-AUTO-01)"]
    PUMP_W -->|"PIPE-CW-PUMP-TO-FL1-BATH"| FL1_BATH["ห้องน้ำ 1: WC, Basin, Shower"]
    FL1_BATH -->|"PIPE-CW-FL1-KITCHEN-BRANCH"| FL1_KIT["ห้องครัว: ซิงค์ล้างจาน (SAN-FL1-KIT-SINK)"]
    FL1_BATH -->|"PIPE-CW-RISER-FL1-FL2"| FL2_BATH["ห้องน้ำ 2: WC, Basin, Shower"]

    %% น้ำโสโครก (Soil / Blackwater)
    FL2_WC["ชักโครกชั้น 2 (SAN-FL2-BATH2-WC)"] -->|"PIPE-SOIL-FL2-WC-STACK (Ø100)"| FL1_WC["ชักโครกชั้น 1 (SAN-FL1-BATH1-WC)"]
    FL1_WC -->|"PIPE-SOIL-FL1-WC-TO-SAT (Ø100)"| SAT["ถังแซทฝังดิน 1,600L<br/>(TANK-GND-SEPTIC-1600L)"]
    SAT -->|"PIPE-SOIL-SAT-TO-MH01 (Ø100)"| MH01["บ่อพักระบายน้ำสาธารณะ<br/>(DRAIN-MH-01)"]

    %% น้ำทิ้ง (Waste / Greywater)
    FL2_WASTE["อ่างล้างหน้า + ฝักบัว + Floor Drain ชั้น 2 (SAN-FL2-BATH2-FD)"] -->|"PIPE-WASTE-FL2-STACK (Ø75)"| FL1_WASTE["อ่างล้างหน้า + ฝักบัว + Floor Drain ชั้น 1 (SAN-FL1-BATH1-FD)"]
    FL1_KIT_W["ซิงค์ล้างจานครัว"] -->|"PIPE-WASTE-KITCHEN-TO-WEST (Ø50)"| WASTE_LINE["ท่อน้ำทิ้งรวมฝั่งซ้าย"]
    FL1_WASTE --> WASTE_LINE
    WASTE_LINE -->|"PIPE-WASTE-BATH-TO-MH01 (Ø75)"| MH01

    %% น้ำฝน (Stormwater / Rain Gutters & Balcony Drains)
    ROOF_GUTTERS["รางน้ำฝน 0.40 ม. รอบหลังคาหลัก & จั่วหน้า<br/>GUTTER-MAIN-* / GUTTER-FRONT-*"] -->|"ท่อน้ำฝนหัก 45° ทะลุระเบียง<br/>RW-DS-*"| RW_DRAIN["ท่อระบายน้ำฝนคอนกรีต Ø0.30 ม.<br/>+ บ่อพักทุก 10 ม. (RW-MH-*)"]
    BALC_FD["เดรนพื้นระเบียง 1–4<br/>SAN-FL2-BALC1..4-FD"] -->|"ฝากเข้าท่อน้ำฝนแนวดิ่ง"| RW_DRAIN
    RW_DRAIN --> MH01
```

---

## 6. HVAC Refrigerant Diagram (ไดอะแกรมท่อทองแดงส่งน้ำยาแอร์)

```mermaid
flowchart LR
    AC1_IN["AC-FL1-LIVING-IN (18k BTU, z=+2.12)"] <-->|"REF-FL1-LIVING (Ø16mm ท่อทองแดง)"| AC1_OUT["AC-FL1-LIVING-OUT (z=+0.60)"]
    AC2_IN["AC-FL2-BED1-IN (12k BTU, z=+2.12)"] <-->|"REF-FL2-BED1 (Ø13mm ท่อทองแดง)"| AC2_OUT["AC-FL2-BED1-OUT (z=+0.60)"]
    AC3_IN["AC-FL2-BED3-IN (12k BTU, z=+2.12)"] <-->|"REF-FL2-BED3 (Ø13mm ท่อทองแดง)"| AC3_OUT["AC-FL2-BED3-OUT (z=+0.60)"]
    AC4_IN["AC-FL2-BED4-IN (12k BTU, z=+2.12)"] <-->|"REF-FL2-BED4 (Ø13mm ท่อทองแดง)"| AC4_OUT["AC-FL2-BED4-OUT (z=+0.60)"]
```
