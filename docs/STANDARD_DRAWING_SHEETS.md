# มาตรฐานรายการหน้าแบบก่อสร้างสำหรับ DXF Compiler (Standard Construction Drawing Sheet Index)

> **สถานะ:** Specification / Reference for `debim v2.3.0` Production DXF Compiler  
> **เอกสารที่เกี่ยวข้อง:** [ROADMAP_V2.3.0_ECOSYSTEM_DXF.md](ROADMAP_V2.3.0_ECOSYSTEM_DXF.md) | [ROADMAP_2D_DRAWINGS.md](ROADMAP_2D_DRAWINGS.md)  
> **มาตรฐานอ้างอิง:** ธรรมเนียมการเขียนแบบก่อสร้างไทย (สมาคมสถาปนิกสยามฯ / วสท. / กรมโยธาธิการและผังเมือง)

เอกสารนี้กำหนด **รายการหน้าแบบมาตรฐานที่ควรมีครบทั้ง 7 หมวดวิชาชีพ** เพื่อให้ผู้ใช้งาน (สถาปนิก, วิศวกร, ดราฟต์แมน) นำไฟล์ `.dxf` ที่คอมไพล์จาก `debim` ไปทำงานต่อจนจบเล่มแบบก่อสร้างจริงได้ทันที

---

## 0. โครงสร้างการตั้งชื่อและเลขแผ่น (Sheet Numbering Convention)

| หมวดวิชาชีพ | Prefix | ตัวอย่าง | หมายเหตุ |
|---|---|---|---|
| เอกสารทั่วไป / หน้าปกรวม | `G` | `G-001` | ใช้ร่วมทั้งเล่ม หรือแยกปกตามหมวด |
| โครงสร้าง (Structural) | `S` | `S-101` | แยกเป็นเล่มย่อยตามวิศวกรโครงสร้าง |
| สถาปัตยกรรม (Architectural) | `A` | `A-101` | หมวดหลักของอาคาร |
| ระบบไฟฟ้าและสื่อสาร (Electrical & Telecom) | `E` (หรือ `EE`) | `E-101` | รวมระบบไฟกำลัง แสงสว่าง สื่อสาร ล่อฟ้า |
| ระบบปรับอากาศและระบายอากาศ (HVAC / Mechanical) | `AC` (หรือ `M`) | `AC-101` | แยกงานปรับอากาศ เติมอากาศ และระบายอากาศ |
| ระบบสุขาภิบาลและดับเพลิง (Sanitary & Fire Protection) | `SN` / `FP` | `SN-101`, `FP-101` | แยก Prefix เพื่อให้กรองเลเยอร์/ตรวจแบบง่าย |
| ภูมิทัศน์ (Landscape) | `L` | `L-101` | งานผังบริเวณ Hardscape / Softscape |
| ตกแต่งภายใน (Interior Design) | `ID` | `ID-101` | งานฝ้า พื้น ผนัง เฟอร์นิเจอร์บิวท์อิน |

**หลักการจัดกลุ่มหลักสิบ/หลักร้อย (ใช้เหมือนกันทุกหมวด):**
- `x-00x` — ปก, สารบัญแบบ, สัญลักษณ์, ข้อกำหนดทั่วไป (Cover, Index, Legend, General Notes)
- `x-10x` — แปลน (Plans)
- `x-20x` — รูปด้าน (Elevations)
- `x-30x` — รูปตัด (Sections)
- `x-40x` — แบบขยายพื้นที่/ผังขยาย (Enlarged Plans / Callouts)
- `x-50x` — แบบขยายรายละเอียด (Standard & Construction Details)
- `x-60x` — ตารางรายการ/ไดอะแกรมระบบ (Schedules, Riser / Single-Line Diagrams)

---

## 1. หมวดโครงสร้าง (Structural — `S`)

| รหัสแผ่น | ชื่อแผ่น (TH) | ชื่อแผ่น (EN) | สเกลแนะนำ | แหล่งข้อมูลจาก debim |
|---|---|---|---|---|
| `S-001` | ปกและสารบัญแบบโครงสร้าง | Cover & Drawing Index | — | Sheet Index generator |
| `S-002` | รายการประกอบแบบและข้อกำหนดทั่วไปโครงสร้าง | Structural General Notes & Legend | — | Template / Text block |
| `S-003` | มาตรฐานการต่อเหล็ก ระยะทาบ ระยะหุ้ม และข้อกำหนดวัสดุ | Standard Rebar & Concrete Specifications | NTS | Template / Standard block |
| `S-101` | แปลนฐานรากและเสาเข็ม | Pile & Foundation Plan | 1:100 / 1:50 | Projection (`IfcFooting`, `IfcPile`, Grid) |
| `S-102` | แปลนคานคอดินและเสาตอม่อ | Ground Beam & Stub Column Plan | 1:100 / 1:50 | Projection (`IfcBeam`, `IfcColumn`, `IfcSlab`) |
| `S-103..10x` | แปลนโครงสร้างพื้นและคานแต่ละชั้น (FL1, FL2, ...) | Structural Framing & Slab Plan (per storey) | 1:100 / 1:50 | Projection (`IfcBeam`, `IfcSlab`, `IfcColumn`) |
| `S-110` | แปลนโครงสร้างหลังคา | Roof Framing Plan | 1:100 / 1:50 | Projection (`IfcMember`, `IfcBeam`, `IfcRoof`) |
| `S-301` | รูปตัดโครงสร้างหลัก | Key Structural Sections | 1:100 / 1:50 | Section cut (`Ifc*` structural) |
| `S-501` | แบบขยายฐานรากและเสาตอม่อ | Footing & Pile Cap Details | 1:20 / 1:25 | Detail blocks + reinforcement params |
| `S-502` | แบบขยายเสา | Column Details & Schedule | 1:20 / 1:25 | Detail blocks (`IfcColumn` schedule) |
| `S-503` | แบบขยายคาน | Beam Details & Schedule | 1:20 / 1:25 | Detail blocks (`IfcBeam` schedule) |
| `S-504` | แบบขยายพื้นและช่องเปิด | Slab Details & Openings | 1:20 / 1:25 | Detail blocks (`IfcSlab` schedule) |
| `S-505` | แบบขยายบันไดโครงสร้าง | Structural Stair Details | 1:25 / 1:20 | Section + Detail (`IfcStair`) |
| `S-506` | แบบขยายโครงสร้างหลังคาและจุดต่อเหล็ก | Roof Truss / Steel Connection Details | 1:20 / 1:10 | Detail blocks (`IfcMember` / connections) |
| `S-507` | แบบขยายโครงสร้างอื่นๆ (บ่อน้ำ, ถังเก็บน้ำ, รั้ว, กำแพงกันดิน) | Misc. Structural Details (Water Tank, Fence, Retaining Wall) | 1:25 / 1:20 | Detail blocks |

---

## 2. หมวดสถาปัตยกรรม (Architectural — `A`)

| รหัสแผ่น | ชื่อแผ่น (TH) | ชื่อแผ่น (EN) | สเกลแนะนำ | แหล่งข้อมูลจาก debim |
|---|---|---|---|---|
| `A-001` | ปกและสารบัญแบบสถาปัตยกรรม | Cover & Drawing Index | — | Sheet Index generator |
| `A-002` | สัญลักษณ์ คำย่อ และรายการประกอบแบบสถาปัตยกรรม | Legend, Abbreviations & General Notes | — | Template / Text block |
| `A-003` | ผังบริเวณและระยะร่นตามกฎหมาย | Site Plan, Setbacks & Area Summary | 1:200 / 1:100 | Projection (`site`, footprint, setbacks, OSR/FAR) |
| `A-101..10x` | แปลนพื้นสถาปัตยกรรมแต่ละชั้น (FL1, FL2, ...) | Architectural Floor Plans (per storey) | 1:100 / 1:50 | Horizontal cut `z=+1.20m` (walls, doors, windows, stairs, room tags, dims) |
| `A-110` | แปลนหลังคาและทางระบายน้ำฝน | Roof Plan | 1:100 | Top projection (`IfcRoof`, gutters, downspouts) |
| `A-121..12x` | แปลนฝ้าเพดาน (RCP) แต่ละชั้น | Reflected Ceiling Plans (per storey) | 1:100 / 1:50 | Ceiling projection (`IfcCovering`, lighting positions) |
| `A-131..13x` | แปลนวัสดุปูพื้นแต่ละชั้น | Floor Finish Plans (per storey) | 1:100 / 1:50 | Space floor finish mapping (`IfcSpace.floor_material`) |
| `A-201..204` | รูปด้านอาคาร 4 ด้าน (หน้า, หลัง, ซ้าย, ขวา) | Building Elevations (North/South/East/West) | 1:100 / 1:50 | Elevation projection |
| `A-301..302` | รูปตัดอาคาร (A-A, B-B และตัดผ่านบันได/ห้องน้ำ) | Building Sections | 1:100 / 1:50 | Section cut |
| `A-401` | แบบขยายห้องน้ำ (แปลนและรูปด้านในทุกด้าน) | Enlarged Toilet / Bathroom Plans & Elevations | 1:25 / 1:20 | Enlarged projection + sanitary `dxf_block` |
| `A-402` | แบบขยายบันได ราวกันตก และทางลาด | Enlarged Stair, Railing & Ramp Details | 1:25 / 1:20 | Enlarged plan + section (`IfcStair`, `IfcRailing`) |
| `A-403` | แบบขยายผนังกันเปื้อน เคาน์เตอร์ครัว และช่องชาร์ป | Enlarged Kitchen & Shaft Details | 1:25 / 1:20 | Enlarged projection |
| `A-501` | แบบขยายรายละเอียดผนัง (Wall Section & Partition Types) | Wall Types & Construction Details | 1:10 / 1:20 | Wall layers (`IfcWall.layers`) |
| `A-502` | แบบขยายชายคา รางน้ำ ฝ้าภายนอก และกันซึม | Eaves, Gutter, Waterproofing & Roof Edge Details | 1:10 / 1:20 | Section callouts |
| `A-503` | แบบขยายรั้ว ประตูรั้ว ป้าย และงานภายนอกอาคาร | Fence, Gate & Exterior Details | 1:25 / 1:20 | Plan + Elevation + Detail |
| `A-601` | ตารางและแบบขยายประตู-หน้าต่าง (Door & Window Schedule) | Door & Window Types & Schedule | 1:25 / 1:20 | Auto schedule (`IfcDoor`, `IfcWindow`) |
| `A-602` | ตารางรายการวัสดุผิว (พื้น ผนัง ฝ้า) | Room Finish Schedule | — | Auto schedule (`IfcSpace`, `materials`) |

---

## 3. หมวดระบบไฟฟ้าและสื่อสาร (Electrical & Communication — `E`)

| รหัสแผ่น | ชื่อแผ่น (TH) | ชื่อแผ่น (EN) | สเกลแนะนำ | แหล่งข้อมูลจาก debim |
|---|---|---|---|---|
| `E-001` | ปกและสารบัญแบบไฟฟ้าและสื่อสาร | Cover & Drawing Index | — | Sheet Index generator |
| `E-002` | สัญลักษณ์ไฟฟ้า คำย่อ และข้อกำหนดทั่วไป | Electrical Symbols, Legend & Notes | — | Template + `dxf_block` legend |
| `E-101..10x` | แปลนไฟฟ้าแสงสว่างแต่ละชั้น | Lighting Plans (per storey) | 1:100 / 1:50 | Arch underlay + lighting/switch `dxf_block` & wiring arcs |
| `E-111..11x` | แปลนปลั๊กไฟและไฟฟ้ากำลังแต่ละชั้น | Power & Receptacle Plans (per storey) | 1:100 / 1:50 | Arch underlay + outlet/DB/equipment `dxf_block` |
| `E-121..12x` | แปลนระบบสื่อสาร (LAN, โทรศัพท์, TV/MATV, CCTV, Access Control) | Telecom, Data & Security Plans | 1:100 / 1:50 | Arch underlay + low-voltage `dxf_block` |
| `E-131..13x` | แปลนระบบแจ้งเหตุเพลิงไหม้ (Fire Alarm) | Fire Alarm System Plans | 1:100 / 1:50 | Arch underlay + detector/bell/MCP `dxf_block` |
| `E-141` | แปลนระบบสายล่อฟ้าและระบบต่อลงดิน | Lightning Protection & Grounding Plan | 1:100 | Roof/Ground projection + grounding loop |
| `E-151` | แปลนเมนไฟฟ้าภายนอกอาคาร (มิเตอร์/หม้อแปลง/เสาไฟฟ้า/บ่อพัก) | Site Electrical & Feeder Routing Plan | 1:200 / 1:100 | Site underlay + underground conduit/manholes |
| `E-501` | แบบขยายการติดตั้ง (ความสูงสวิตช์/ปลั๊ก, บ่อดิน, รางสาย, ช่องชาร์ป) | Typical Electrical Installation Details | NTS / 1:20 | Standard detail blocks |
| `E-601` | ผังเส้นเดียวไฟฟ้า (Single-Line Diagram — MDB / DB / SDB) | Electrical Single-Line Diagram | NTS | Diagram generator (`mep_diagrams.py`) |
| `E-602` | ตารางโหลดไฟฟ้า (Load Schedule) | Panel Load Schedules | — | Auto calc / schedule (`calc_electrical.yaml`) |
| `E-603` | ผังระบบสื่อสารและระบบแจ้งเหตุเพลิงไหม้ (Riser Diagram) | Telecom / CCTV / Fire Alarm Riser Diagrams | NTS | Diagram generator |

---

## 4. หมวดระบบปรับอากาศและระบายอากาศ (HVAC / Mechanical — `AC` / `M`)

| รหัสแผ่น | ชื่อแผ่น (TH) | ชื่อแผ่น (EN) | สเกลแนะนำ | แหล่งข้อมูลจาก debim |
|---|---|---|---|---|
| `AC-001` | ปกและสารบัญแบบปรับอากาศและระบายอากาศ | Cover & Drawing Index | — | Sheet Index generator |
| `AC-002` | สัญลักษณ์ คำย่อ และข้อกำหนดทั่วไปงานเครื่องกล/แอร์ | HVAC Symbols, Legend & General Notes | — | Template + `dxf_block` legend |
| `AC-101..10x` | แปลนระบบปรับอากาศและท่อลมแต่ละชั้น (FCU, ท่อลม, หัวจ่ายลม) | Air-Conditioning & Ducting Plans | 1:100 / 1:50 | Arch underlay + vendor AC `dxf_block` + ducts |
| `AC-111..11x` | แปลนท่อน้ำยา ท่อน้ำเย็น และท่อน้ำทิ้งแอร์แต่ละชั้น | Refrigerant / Chilled Water & Condensate Piping Plans | 1:100 / 1:50 | Arch underlay + MEP pipe routing |
| `AC-121..12x` | แปลนระบบระบายอากาศและเติมอากาศบริสุทธิ์ (Exhaust / Fresh Air) | Ventilation & Exhaust Plans | 1:100 / 1:50 | Arch underlay + fan/grille/duct `dxf_block` |
| `AC-131` | แปลนตำแหน่งคอยล์ร้อน/เครื่องจักรบนดาดฟ้าหรือภายนอก | Condensing Unit / Rooftop Equipment Plan | 1:100 | Roof/Site underlay + CDU `dxf_block` |
| `AC-301` | รูปตัดแนวท่อลมและระยะความสูงใต้ฝ้า (Coordination Section) | Key Ductwork & Clearance Sections | 1:50 / 1:25 | Section cut (structure + ceiling + duct) |
| `AC-501` | แบบขยายการติดตั้งแอร์, แท่นเครื่อง, ขายึดท่อ, หุ้มฉนวน และกับดักน้ำทิ้ง | Typical HVAC Installation Details | NTS / 1:20 | Standard / vendor detail blocks |
| `AC-601` | ตารางรายการเครื่องจักรปรับอากาศและพัดลม (Equipment Schedule) | AC & Ventilation Equipment Schedule | — | Auto schedule (from `Ifc*` / vendor `spec.yaml`) |
| `AC-602` | ผังการไหลระบบปรับอากาศ/ระบายอากาศ (Schematic / Riser Diagram) | Refrigerant / Drain / Airflow Riser Diagrams | NTS | Diagram generator |

---

## 5. หมวดระบบสุขาภิบาลและดับเพลิง (Sanitary & Fire Protection — `SN` / `FP`)

### 5.1 ระบบสุขาภิบาล (`SN`)

| รหัสแผ่น | ชื่อแผ่น (TH) | ชื่อแผ่น (EN) | สเกลแนะนำ | แหล่งข้อมูลจาก debim |
|---|---|---|---|---|
| `SN-001` | ปกและสารบัญแบบสุขาภิบาล | Cover & Drawing Index | — | Sheet Index generator |
| `SN-002` | สัญลักษณ์ คำย่อ และข้อกำหนดทั่วไปงานสุขาภิบาล | Sanitary Symbols, Legend & Notes | — | Template + `dxf_block` legend |
| `SN-101` | ผังระบบสุขาภิบาลภายนอกอาคาร (มิเตอร์น้ำ, ถังเก็บน้ำ, บำบัด, บ่อพัก, รางระบาย) | Site Water Supply, Wastewater & Storm Drain Plan | 1:200 / 1:100 | Site underlay + underground pipes/tanks/manholes |
| `SN-111..11x` | แปลนท่อน้ำดีแต่ละชั้น (น้ำเย็น/น้ำร้อน) | Cold & Hot Water Supply Plans (per storey) | 1:100 / 1:50 | Arch underlay + pipe routing + valve `dxf_block` |
| `SN-121..12x` | แปลนท่อน้ำทิ้ง น้ำเสีย และท่ออากาศแต่ละชั้น | Soil, Waste & Vent Piping Plans (per storey) | 1:100 / 1:50 | Arch underlay + drain/vent routing + floor drains |
| `SN-131` | แปลนระบายน้ำฝนหลังคาและระเบียง | Roof & Storm Drainage Plan | 1:100 | Roof underlay + downspouts |
| `SN-401` | แบบขยายท่อห้องน้ำ (Enlarged Toilet Piping Plan) | Enlarged Restroom Piping Plans | 1:25 / 1:20 | Enlarged projection + fixture `dxf_block` |
| `SN-501` | แบบขยายถังเก็บน้ำ, ปั๊มน้ำ, บ่อบำบัด, บ่อดักไขมัน และบ่อพัก | Tank, Pump, Septic, Grease Trap & Manhole Details | 1:25 / 1:20 | Standard / vendor detail blocks |
| `SN-601` | ไดอะแกรมแนวดิ่งท่อน้ำดีและท่อระบาย (Riser & Isometric Diagrams) | Water Supply & Drainage Riser Diagrams | NTS | Diagram generator |
| `SN-602` | ตารางรายการสุขภัณฑ์และปั๊มน้ำ (Fixture & Pump Schedule) | Sanitary Fixture & Pump Schedule | — | Auto schedule (`IfcSanitaryTerminal`, `IfcPump`) |

### 5.2 ระบบดับเพลิง (`FP`) *(สำหรับอาคารที่เข้าข่ายกฎหมายควบคุมอาคาร)*

| รหัสแผ่น | ชื่อแผ่น (TH) | ชื่อแผ่น (EN) | สเกลแนะนำ | แหล่งข้อมูลจาก debim |
|---|---|---|---|---|
| `FP-001` | สัญลักษณ์ คำย่อ และข้อกำหนดระบบดับเพลิง | Fire Protection Legend & Notes | — | Template |
| `FP-101..10x` | แปลนท่อดับเพลิง ตู้สายฉีดน้ำ (FHC) หัวสปริงเกลอร์ และถังดับเพลิง | Fire Protection / Sprinkler & Extinguisher Plans | 1:100 | Arch underlay + sprinkler/FHC/extinguisher `dxf_block` |
| `FP-501` | แบบขยายห้องปั๊มดับเพลิง, วาล์ว, หัวรับน้ำดับเพลิง | Fire Pump & Typical Installation Details | 1:25 / 1:20 | Standard detail blocks |
| `FP-601` | ไดอะแกรมระบบดับเพลิงและตารางรายการอุปกรณ์ | Fire Protection Riser Diagram & Schedule | NTS | Diagram / Schedule generator |

---

## 6. หมวดภูมิทัศน์ (Landscape — `L`)

| รหัสแผ่น | ชื่อแผ่น (TH) | ชื่อแผ่น (EN) | สเกลแนะนำ | แหล่งข้อมูลจาก debim |
|---|---|---|---|---|
| `L-001` | ปก สารบัญ และข้อกำหนดทั่วไปงานภูมิทัศน์ | Cover, Index & Landscape General Notes | — | Sheet Index / Template |
| `L-101` | ผังรวมภูมิทัศน์ (Master Landscape Plan) | Master Landscape Plan | 1:200 / 1:100 | Site + building footprint + landscape elements |
| `L-102` | ผังกำหนดตำแหน่งและระดับ (Setting-Out & Grading Plan) | Setting-Out, Levels & Surface Drainage Plan | 1:200 / 1:100 | Site contours / elevations / dimensions |
| `L-103` | ผังงานดาดแข็ง (Hardscape Plan — ทางเดิน, ลานจอด, ขอบคันหิน, ศาลา) | Hardscape & Paving Plan | 1:100 | Slabs/paving/curbs projection |
| `L-104` | ผังงานปลูกต้นไม้และพืชคลุมดิน (Softscape / Planting Plan) | Planting Plan | 1:100 | Tree/shrub `dxf_block` symbols + tags |
| `L-105` | ผังระบบไฟส่องสว่างภายนอกและระบบรดน้ำอัตโนมัติ | Landscape Lighting & Irrigation Plan | 1:100 | Underlay + fixture/sprinkler `dxf_block` |
| `L-501` | แบบขยายพื้นทางเดิน บ่อน้ำ สระว่ายน้ำ ม้านั่ง และรายละเอียดปลูกต้นไม้ | Hardscape, Water Feature & Planting Details | 1:20 / 1:10 | Standard detail blocks |
| `L-601` | ตารางรายการพันธุ์ไม้และวัสดุปูพื้นภายนอก | Plant & Exterior Material Schedule | — | Auto schedule |

---

## 7. หมวดตกแต่งภายใน (Interior Design — `ID`)

| รหัสแผ่น | ชื่อแผ่น (TH) | ชื่อแผ่น (EN) | สเกลแนะนำ | แหล่งข้อมูลจาก debim |
|---|---|---|---|---|
| `ID-001` | ปก สารบัญ สัญลักษณ์ และข้อกำหนดงานตกแต่งภายใน | Cover, Index, Legend & General Notes | — | Sheet Index / Template |
| `ID-101..10x` | แปลนจัดวางเฟอร์นิเจอร์แต่ละชั้น (Furniture Layout Plan) | Furniture Layout Plans (per storey) | 1:50 / 1:100 | Arch underlay + `IfcFurniture` / vendor `dxf_block` |
| `ID-111..11x` | แปลนฝ้าตกแต่งและซ่อนไฟแต่ละชั้น | Interior Reflected Ceiling Plans | 1:50 | Ceiling geometry + lighting fixtures |
| `ID-121..12x` | แปลนลายวัสดุปูพื้นตกแต่งแต่ละชั้น | Interior Floor Pattern & Finish Plans | 1:50 | Floor finish zones + hatching |
| `ID-131..13x` | แปลนตำแหน่งสวิตช์ ปลั๊ก และจุดไฟตกแต่ง (ประสานงาน EE) | Interior Electrical Coordination Plans | 1:50 | Underlay + outlet/switch coordination |
| `ID-201..20x` | รูปด้านภายในแต่ละห้อง (Interior Elevations — A/B/C/D) | Interior Room Elevations | 1:25 / 1:20 | Room-bounded interior elevations |
| `ID-401..40x` | แบบขยายเฟอร์นิเจอร์บิวท์อิน (ตู้เสื้อผ้า, เคาน์เตอร์, ครัว, ชั้นทีวี) | Built-in Millwork & Joinery Details | 1:20 / 1:10 | Plan + Elevation + Section |
| `ID-501` | แบบขยายบัวพื้น บัวฝ้า คิ้วสเตนเลส และรอยต่อวัสดุ | Trim, Molding & Material Transition Details | 1:5 / 1:10 | Standard detail blocks |
| `ID-601` | ตารางรายการเฟอร์นิเจอร์ลอยตัว โคมไฟ และวัสดุตกแต่ง (FF&E Schedule) | FF&E & Finish Schedule | — | Auto schedule (`IfcFurniture`, `materials`, vendor `spec.yaml`) |

---

## 8. มาตรฐาน DXF กลางเพื่อให้ทำงานต่อใน CAD ได้จริง (Production Checklist)

ทุกแผ่น `.dxf` ที่ `debim` ส่งออกควรผ่านเกณฑ์ขั้นต่ำต่อไปนี้:

1. **หน่วยและสเกล Model Space 1:1:** วาดโมเดลจริงด้วยหน่วยคงที่ (แนะนำ `mm` หรือ `m` ตามค่าใน `--unit`) และจัดการสเกล (`1:100`, `1:50`, `1:20`) ใน **Paper Space / Layout Viewport**
2. **โครงสร้าง Layer มาตรฐานแยกตามหมวด:** ใช้ Prefix ชัดเจน เช่น `S-GRID`, `S-COLS`, `S-BEAM`, `A-WALL`, `A-DOOR`, `A-WIN`, `E-LIGHT`, `E-POWER`, `AC-EQUIP`, `AC-DUCT`, `SN-SUPPLY`, `SN-DRAIN`, `FP-SPRK`, `L-PLANT`, `ID-FURN`
3. **Reusable DXF Blocks (`INSERT`) & `WIPEOUT` Mask:** รองรับ **`dxf_block`** จากแพ็กเกจผู้ผลิต (เช่น แอร์ สุขภัณฑ์ โคมไฟ ประตู หน้าต่าง เฟอร์นิเจอร์) โดยไม่ระเบิด (explode) เป็นเส้นย่อยกระจัดกระจาย และบล็อกที่วางทับผนัง/ลายแฮทควรฝัง **`WIPEOUT`** ไว้ล่างสุดของ draw order ภายใน block พร้อมซ่อนกรอบตอนพิมพ์ (`WIPEOUTFRAME = 0`) เพื่อให้เลื่อนย้ายใน CAD ได้ทันทีโดยไม่ต้อง trim ลายแฮท (ส่วนบล็อกกริดหรือสัญลักษณ์เส้นบางไม่ควรใส่ `WIPEOUT` เต็มกล่อง)
4. **Text / Dimension / Lineweight:** ใช้สไตล์ข้อความที่รองรับภาษาไทย/Unicode, ตั้งค่า `DIMSTYLE` ที่สเกลชัดเจน และแยกสี/Lineweight ตามหลักพิมพ์แบบ (CTB/STB)
5. **Title Block & Sheet Metadata:** แนบชื่อโครงการ เลขแผ่น ชื่อแผ่น สเกล Revision วันที่ และชื่อผู้รับผิดชอบจาก `project` อัตโนมัติ

---

## 9. ลำดับความสำคัญในการพัฒนาเข้า `debim` DXF Compiler

เพื่อให้ส่งมอบคุณค่าเร็วที่สุด แนะนำให้พัฒนาเป็น 3 ระลอก:

1. **ชุดหลัก (MVP Production):** `G/A-001..003`, `A-101..10x`, `A-110`, `A-201..204`, `A-301..302`, `A-601..602`, `S-101..103`, `S-110`
2. **ชุดระบบอาคาร (MEP Core + Vendor `dxf_block`):** `E-101..11x`, `E-601..602`, `AC-101..12x`, `AC-601`, `SN-101..131`, `SN-601..602`, `FP-101..10x`
3. **ชุดขยายและงานตกแต่ง (Full Construction Set):** `S-501..507`, `A-401..503`, `L-101..601`, `ID-101..601`

---

## 10. ขอบเขตคอนฟิก, สคริปต์พลอตส่วนตัว และคำสั่งคอมไพล์เลือกหน้า

เพื่อให้ตัวคอมไพล์ดูแลรักษาง่ายและไม่บวม **จำกัดขอบเขตมาตรฐานใน core ไว้เพียง 7 หมวดข้างต้น** ส่วนรูปแบบเฉพาะทางที่นอกเหนือจากนี้ให้ผู้ใช้ต่อยอดผ่าน custom script ของตัวเอง

### 10.1 ค่าคอนฟิกขั้นต่ำ (`dxf_style.yaml`)
รองรับเฉพาะค่าที่จำเป็นต่อการพลอตแบบจริง:
```yaml
paper:
  size: "A3"            # A4, A3, A2, A1, A0
  orientation: "landscape"
scale: "1:100"          # สเกลเริ่มต้น (override รายแผ่นได้)
plot_style:
  mode: "CTB"           # CTB / STB
  file: "thai_std.ctb"  # หรือ mapping layer -> color / lineweight / linetype
  layers:
    A-WALL: { color: 7, lineweight_mm: 0.35 }
    S-COLS: { color: 1, lineweight_mm: 0.40 }
    E-LIGHT: { color: 3, lineweight_mm: 0.18 }
title_block:            # Optional: ไม่ระบุจะใช้ default ในตัว
  A3: "templates/company_title_A3.dxf"
  A1: "templates/company_title_A1.dxf"
```

### 10.2 Title Block ("Bring Your Own DXF Title Block")
รองรับความแตกต่างของกรอบแบบแต่ละบริษัทโดยไม่ทำให้ core บวม:
1. **Default Built-in:** หากไม่ระบุ `title_block` จะใช้กรอบมาตรฐานเรียบๆ ในตัว พร้อมพิมพ์ได้ทันที
2. **Custom DXF Title Block (`title_block.<size>`):** บริษัทนำไฟล์ `.dxf` กรอบแบบเดิมของตัวเอง (โลโก้, เส้นกรอบ, ช่องลายเซ็น, ฟอนต์) มาวาง AutoCAD `ATTDEF` หรือ Text placeholder ตามชื่อมาตรฐาน แล้ว `debim` จะ `INSERT` ลงใน Paper Space และเติมค่าให้อัตโนมัติ (ช่องใดไม่มีในไฟล์จะข้ามโดยไม่ error)
   - Tag มาตรฐาน: `PROJECT_NAME`, `PROJECT_ID`, `SHEET_NO`, `SHEET_TITLE`, `DISCIPLINE`, `SCALE`, `PAPER_SIZE`, `REVISION`, `DATE`, `DRAWN_BY`, `CHECKED_BY`, `APPROVED_BY`, `ARCHITECT`, `ENGINEER`, `OWNER`
3. **Custom Plot Script (`--script`):** สำหรับกรณีที่มีตรรกะสลับกรอบหรือเงื่อนไขการเติมข้อมูลเฉพาะองค์กร

### 10.3 ช่องทางเขียนสคริปต์พลอตแบบส่วนตัว (Custom Plot Script Hook)
เปิดให้แต่ละบุคคลหรือองค์กรเก็บสคริปต์สร้างแบบเฉพาะตัวแยกไว้ในโปรเจกต์ตัวเองได้ โดยไม่ต้องแก้โค้ดหลักของ `debim`:
- เรียกผ่าน `--script path/to/my_plot.py` (หรือวางไว้ในโฟลเดอร์ `scripts/` ของโปรเจกต์)
- ตัว `debim` จะส่ง resolved model + layer config + `ezdxf` document/canvas ให้สคริปต์ไปจัดหน้า ใส่ Title Block หรือพลอตแบบเฉพาะทางต่อเองได้

### 10.4 คำสั่งคอมไพล์แบบเลือกหน้า (Selective Compilation)
ป้องกันปัญหาแบบทั้งเล่มมีหลายสิบหน้าแล้วแก้แค่หน้าเดียวต้องคอมไพล์ใหม่ทั้งหมด:
```bash
# คอมไพล์เฉพาะ 1 หน้า
debim draw dxf -m project.debim --sheet A-101

# คอมไพล์หลายหน้าที่เลือก
debim draw dxf -m project.debim --sheets A-101,A-201,S-101

# คอมไพล์ทั้งหมวดวิชาชีพ (จาก 7 หมวดหลัก)
debim draw dxf -m project.debim --discipline A
debim draw dxf -m project.debim --discipline S,E

# คอมไพล์ด้วยคอนฟิกกระดาษ/สเกล/plotstyle และสคริปต์ส่วนตัว
debim draw dxf -m project.debim --sheet A-101 --config dxf_style.yaml --script scripts/my_plot.py
```
