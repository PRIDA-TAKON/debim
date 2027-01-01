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
   - 1.1 [CONC_STR_240 - คอนกรีตผสมเสร็จโครงสร้าง 240 ksc (มอก. 213-2560)](#section-1-1)
   - 1.2 [CONC_PILE - เสาเข็มคอนกรีตอัดแรงรูปหกเหลี่ยม 0.20 ม. ยาว 6.00 ม.](#section-1-2)
2. **Division 04 - Masonry**
   - 2.1 [WALL_EXT_BRICK - ผนังก่ออิฐภายนอก หนา 15 ซม. ฉาบปูนเรียบ 2 ด้าน](#section-2-1)
   - 2.2 [WALL_INT_BLOCK - ผนังก่ออิฐมวลเบาภายใน หนา 10 ซม. ฉาบปูนเรียบ 2 ด้าน](#section-2-2)
3. **Division 05 - Metals**
   - 3.1 [STEEL_SS400 - เหล็กรูปพรรณโครงสร้าง SS400 ทาสีกันสนิม](#section-3-1)
   - 3.2 [STAINLESS_STEEL - ราวกันตกสแตนเลส เกรด 304](#section-3-2)
4. **Division 06 - Wood, Plastics, and Composites**
   - 4.1 [WOOD_POLE - เสาไฟฟ้าไม้กลมอาบน้ำยา Ø0.20 ม.](#section-4-1)
   - 4.2 [PLYWOOD_MARINE - ไม้อัดกันชื้น หนา 18 มม.](#section-4-2)
   - 4.3 [WOOD_PAINTED_SIDING - ไม้ฝาตีแนวนอนหน้าจั่วทาสี](#section-4-3)
5. **Division 07 - Thermal and Moisture Protection**
   - 5.1 [ROOF_TILE - กระเบื้องหลังคาคอนกรีต (CPAC Monier)](#section-5-1)
6. **Division 08 - Openings**
   - 6.1 [WOOD_DOOR - ประตูไม้สำเร็จรูปพร้อมวงกบและอุปกรณ์](#section-6-1)
   - 6.2 [ALUM_GLASS - ประตู-หน้าต่างอลูมิเนียมกระจกใส 6 มม.](#section-6-2)
   - 6.3 [MIRROR_GLASS - กระจกเงาเจียรริม หนา 6 มม.](#section-6-3)
7. **Division 09 - Finishes**
   - 7.1 [FLOOR_FINISH - งานเทปูนทรายปรับระดับพื้นหนา 5 ซม.](#section-7-1)
   - 7.2 [GYPSUM_CEILING_9MM - ฝ้าเพดานยิปซั่มบอร์ด 9 มม. โครงเหล็กชุบสังกะสี](#section-7-2)
   - 7.3 [GYPSUM_CEILING_9MM_MR - ฝ้าเพดานยิปซั่มบอร์ดทนชื้น 9 มม.](#section-7-3)
   - 7.4 [GRANITO_TILE_30X60 - กระเบื้องแกรนิตโต้ผนัง 30x60 ซม.](#section-7-4)
   - 7.5 [GRANITO_TILE_60X60 - กระเบื้องแกรนิตโต้พื้น 60x60 ซม.](#section-7-5)
   - 7.6 [WPC_CEILING_SLAT - ฝ้าระแนงไม้เทียม WPC สำเร็จรูป](#section-7-6)
8. **Division 12 - Furnishings**
   - 8.1 [KITCHEN_COUNTER_MAT - เคาน์เตอร์ครัวรูปตัวแอล (นอกเหนือขอบเขต)](#section-8-1)
   - 8.2 [WOOD_FURNITURE - เฟอร์นิเจอร์ไม้ลอยตัว (นอกเหนือขอบเขต)](#section-8-2)
   - 8.3 [UPHOLSTERY_FABRIC - เฟอร์นิเจอร์บุผ้า (นอกเหนือขอบเขต)](#section-8-3)
9. **Division 22 - Plumbing**
   - 9.1 [PVC_PIPE - ท่อ PVC แข็ง ชั้น 13.5/8.5](#section-9-1)
   - 9.2 [BRASS_BRONZE - วาล์วทองเหลือง มิเตอร์น้ำ และปั๊มน้ำอัตโนมัติ](#section-9-2)
   - 9.3 [PE_WATER_TANK - ถังเก็บน้ำ PE 1,500 ล. และถังบำบัด 1,600 ล.](#section-9-3)
   - 9.4 [CERAMIC_SANITARY - สุขภัณฑ์เซรามิกเคลือบขาว](#section-9-4)
   - 9.5 [CHROME_BRASS - ก๊อกน้ำ ฝักบัว สายฉีดชำระชุบโครเมียม](#section-9-5)
   - 9.6 [STAINLESS_SINK - ซิงค์ล้างจานสแตนเลส 1 หลุม 1 ที่พักจาน](#section-9-6)
10. **Division 23 - Heating, Ventilating, and Air Conditioning (HVAC)**
   - 10.1 [COPPER_PIPE - ท่อทองแดงส่งน้ำยาแอร์หุ้มฉนวน](#section-10-1)
   - 10.2 [HVAC_UNIT - เครื่องปรับอากาศแยกส่วน Inverter และพัดลมดูดอากาศ](#section-10-2)
11. **Division 26 - Electrical**
   - 11.1 [ELEC_CABLE_TBD - มิเตอร์ไฟฟ้าและสายเมนเข้าอาคาร [needs_review]](#section-11-1)
   - 11.2 [CONDUIT_PVC - ท่อร้อยสายไฟ uPVC ชั้น 8.5](#section-11-2)
   - 11.3 [PLASTIC_PVC - สวิตช์ เต้ารับมีกราวด์ และตู้ควบคุมไฟฟ้า](#section-11-3)
   - 11.4 [LED_DOWNLIGHT - โคมไฟดาวน์ไลท์ LED ฝังฝ้าเพดาน](#section-11-4)
12. **Division 31 - Earthwork**
   - 12.1 [GROUND_SOIL - แผ่นระดับดินเดิม +0.00 ม. (นอกเหนือขอบเขต)](#section-12-1)
13. **Division 32 - Exterior Improvements**
   - 13.1 [CONCRETE_ROAD - ถนนคอนกรีตสาธารณะหน้าบ้าน (นอกเหนือขอบเขต)](#section-13-1)
14. **Division 33 - Utilities**
   - 14.1 [CONCRETE_PIPE - ท่อระบายน้ำ คสล. พร้อมบ่อพัก](#section-14-1)
15. **Division 99 - Division 99**
   - 15.1 [CONC_SLAB - Reinforced Concrete Slab 240 ksc](#section-15-1)

---

## Detailed Material Specifications

### Division 03: Division 03 - Concrete

#### <a id='section-1-1'></a>1.1 CONC_STR_240 - คอนกรีตผสมเสร็จโครงสร้าง 240 ksc (มอก. 213-2560)

- **Specification ID:** `CONC_STR_240`
- **Material Name:** คอนกรีตผสมเสร็จโครงสร้าง 240 ksc (มอก. 213-2560)
- **MasterFormat Code:** `03 30 00 - Cast-in-Place Concrete`
- **Installed Elements:** `F1-X2-Y2_7`, `F1-X4_5-Y2_7`, `F1-X8-Y2_7`, `F1-X4_5-Y5`, `F1-X8-Y5`, `F1-X2-Y8`, `F1-X5-Y8`, `F1-X8-Y8`, `F1-X2-Y11`, `F1-X5-Y11`, `F1-X8-Y11`, `F1-X2-Y14_5`, `F1-X5-Y14_5`, `F1-X8-Y14_5`, `F1-X2-Y17_5`, `F1-X5-Y17_5`, `F1-X8-Y17_5`, `C-GND-X2-Y2_7`, `C-GND-X4_5-Y2_7`, `C-GND-X8-Y2_7`, `C-GND-X4_5-Y5`, `C-GND-X8-Y5`, `C-GND-X2-Y8`, `C-GND-X5-Y8`, `C-GND-X8-Y8`, `C-GND-X2-Y11`, `C-GND-X5-Y11`, `C-GND-X8-Y11`, `C-GND-X2-Y14_5`, `C-GND-X5-Y14_5`, `C-GND-X8-Y14_5`, `C-GND-X2-Y17_5`, `C-GND-X5-Y17_5`, `C-GND-X8-Y17_5`, `C-FL1-X2-Y2_7`, `C-FL1-X4_5-Y2_7`, `C-FL1-X8-Y2_7`, `C-FL1-X4_5-Y5`, `C-FL1-X8-Y5`, `C-FL1-X2-Y8`, `C-FL1-X5-Y8`, `C-FL1-X8-Y8`, `C-FL1-X2-Y11`, `C-FL1-X5-Y11`, `C-FL1-X8-Y11`, `C-FL1-X2-Y14_5`, `C-FL1-X5-Y14_5`, `C-FL1-X8-Y14_5`, `C-FL1-X2-Y17_5`, `C-FL1-X5-Y17_5`, `C-FL1-X8-Y17_5`, `C-FL2-X2-Y8`, `C-FL2-X5-Y8`, `C-FL2-X8-Y8`, `C-FL2-X2-Y11`, `C-FL2-X5-Y11`, `C-FL2-X8-Y11`, `C-FL2-X2-Y14_5`, `C-FL2-X5-Y14_5`, `C-FL2-X8-Y14_5`, `C-FL2-X2-Y17_5`, `C-FL2-X5-Y17_5`, `C-FL2-X8-Y17_5`, `B-FL1-Y2_7-A`, `B-FL1-Y2_7-B`, `B-FL1-Y5-B`, `B-FL1-Y8-A`, `B-FL1-Y8-B`, `B-FL1-Y11-A`, `B-FL1-Y11-B`, `B-FL1-Y14_5-A`, `B-FL1-Y14_5-B`, `B-FL1-Y17_5-A`, `B-FL1-Y17_5-B`, `B-FL1-X2-1`, `B-FL1-X2-2`, `B-FL1-X2-3`, `B-FL1-X2-4`, `B-FL1-X4_5-1`, `B-FL1-X4_5-2`, `B-FL1-X5-2`, `B-FL1-X5-3`, `B-FL1-X5-4`, `B-FL1-X8-0`, `B-FL1-X8-1`, `B-FL1-X8-2`, `B-FL1-X8-3`, `B-FL1-X8-4`, `B-FL2-Y2_7-A`, `B-FL2-Y2_7-B`, `B-FL2-Y5-B`, `B-FL2-X2-1`, `B-FL2-X4_5-1`, `B-FL2-X4_5-2`, `B-FL2-X8-0`, `B-FL2-X8-1`, `B-FL2-Y8-A`, `B-FL2-Y8-B`, `B-FL2-Y11-A`, `B-FL2-Y11-B`, `B-FL2-Y14_5-A`, `B-FL2-Y14_5-B`, `B-FL2-Y17_5-A`, `B-FL2-Y17_5-B`, `B-FL2-X2-2`, `B-FL2-X2-3`, `B-FL2-X2-4`, `B-FL2-X5-2`, `B-FL2-X5-3`, `B-FL2-X5-4`, `B-FL2-X6-3-VOID`, `B-FL2-X8-2`, `B-FL2-X8-3`, `B-FL2-X8-4`, `B-ROOF-Y8-A`, `B-ROOF-Y8-B`, `B-ROOF-Y11-A`, `B-ROOF-Y11-B`, `B-ROOF-Y14_5-A`, `B-ROOF-Y14_5-B`, `B-ROOF-Y17_5-A`, `B-ROOF-Y17_5-B`, `B-ROOF-X2-2`, `B-ROOF-X2-3`, `B-ROOF-X2-4`, `B-ROOF-X5-2`, `B-ROOF-X5-3`, `B-ROOF-X5-4`, `B-ROOF-X8-2`, `B-ROOF-X8-3`, `B-ROOF-X8-4`, `STR-SLAB-FL1-PARK`, `STR-SLAB-FL1-PORCH`, `STR-SLAB-FL1-PORCH-STEP`, `STR-SLAB-FL1-LIVING`, `STR-SLAB-FL1-MAIN-FRONT`, `STR-SLAB-FL1-MAIN-EAST`, `STR-SLAB-FL1-BATH1`, `STR-SLAB-FL1-REAR-YARD`, `SLAB-GND-APRON-WEST`, `SLAB-GND-APRON-EAST`, `SLAB-GND-APRON-FRONT`, `SLAB-GND-APRON-REAR`, `STEP-FL1-REAR-YARD-PERIMETER`, `STR-SLAB-FL2-FRONT`, `STR-SLAB-FL2-MID`, `STR-SLAB-FL2-BATH2`, `STR-SLAB-FL2-STAIR-TOP`, `STR-SLAB-FL2-REAR`, `STR-SLAB-FL2-BALC-1`, `STR-SLAB-FL2-BALC-2`, `STR-SLAB-FL2-BALC-3`, `STR-SLAB-FL2-BALC-4`, `STAIR-MAIN-01`, `B-FL2-BALC1-S`, `B-FL2-BALC1-N`, `B-FL2-BALC1-W`, `B-FL2-BALC2-S`, `B-FL2-BALC2-N`, `B-FL2-BALC2-E`, `B-FL2-BALC3-S`, `B-FL2-BALC3-N`, `B-FL2-BALC3-W`, `B-FL2-BALC4-S`, `B-FL2-BALC4-N`, `B-FL2-BALC4-E`, `CURB-FL2-BALC1-S`, `CURB-FL2-BALC1-W`, `CURB-FL2-BALC1-N`, `CURB-FL2-BALC2-S`, `CURB-FL2-BALC2-E`, `CURB-FL2-BALC2-N`, `CURB-FL2-BALC3-S`, `CURB-FL2-BALC3-W`, `CURB-FL2-BALC3-N`, `CURB-FL2-BALC4-S`, `CURB-FL2-BALC4-E`, `CURB-FL2-BALC4-N`

**Execution & Specification Clauses:**
##### General Properties
- กำลังอัดประลัยทรงกระบอกไม่น้อยกว่า 240 ksc ที่อายุ 28 วัน (Slump 100 ± 25 มม.)
##### Application System
- เทต่อเนื่อง จี้คอนกรีตให้แน่น และบ่มชุ่มชื้นอย่างน้อย 7 วัน

---

#### <a id='section-1-2'></a>1.2 CONC_PILE - เสาเข็มคอนกรีตอัดแรงรูปหกเหลี่ยม 0.20 ม. ยาว 6.00 ม.

- **Specification ID:** `CONC_PILE`
- **Material Name:** เสาเข็มคอนกรีตอัดแรงรูปหกเหลี่ยม 0.20 ม. ยาว 6.00 ม.
- **MasterFormat Code:** `03 41 00 - Precast Structural Concrete`
- **Installed Elements:** `F1-X2-Y2_7`, `F1-X4_5-Y2_7`, `F1-X8-Y2_7`, `F1-X4_5-Y5`, `F1-X8-Y5`, `F1-X2-Y8`, `F1-X5-Y8`, `F1-X8-Y8`, `F1-X2-Y11`, `F1-X5-Y11`, `F1-X8-Y11`, `F1-X2-Y14_5`, `F1-X5-Y14_5`, `F1-X8-Y14_5`, `F1-X2-Y17_5`, `F1-X5-Y17_5`, `F1-X8-Y17_5`

**Execution & Specification Clauses:**
##### General Properties
- คอนกรีตเสาเข็มกำลังอัดไม่น้อยกว่า 350 ksc พร้อมสกัดหัวเสาเข็มเชื่อมฐานราก

---

### Division 04: Division 04 - Masonry

#### <a id='section-2-1'></a>2.1 WALL_EXT_BRICK - ผนังก่ออิฐภายนอก หนา 15 ซม. ฉาบปูนเรียบ 2 ด้าน

- **Specification ID:** `WALL_EXT_BRICK`
- **Material Name:** ผนังก่ออิฐภายนอก หนา 15 ซม. ฉาบปูนเรียบ 2 ด้าน
- **MasterFormat Code:** `04 22 00 - Concrete Unit Masonry`
- **Installed Elements:** `W-FL1-EXT-HALL-FRONT`, `W-FL1-EXT-LIV-LEFT`, `W-FL1-EXT-LIV-FRONT`, `W-FL2-EXT-LIV-GABLE`, `W-FL1-EXT-LIV-RIGHT`, `W-FL1-EXT-LEFT`, `W-FL1-EXT-RIGHT`, `W-FL1-EXT-REAR`, `W-FL2-EXT-FRONT`, `W-FL2-EXT-REAR`, `W-FL2-EXT-LEFT`, `W-FL2-EXT-RIGHT`

---

#### <a id='section-2-2'></a>2.2 WALL_INT_BLOCK - ผนังก่ออิฐมวลเบาภายใน หนา 10 ซม. ฉาบปูนเรียบ 2 ด้าน

- **Specification ID:** `WALL_INT_BLOCK`
- **Material Name:** ผนังก่ออิฐมวลเบาภายใน หนา 10 ซม. ฉาบปูนเรียบ 2 ด้าน
- **MasterFormat Code:** `04 22 00 - Concrete Unit Masonry`
- **Installed Elements:** `W-FL1-INT-Y11`, `W-FL1-INT-X4`, `W-FL1-INT-X6`, `W-FL2-INT-X5-FRONT`, `W-FL2-INT-Y11`, `W-FL2-INT-X4`, `W-FL2-INT-Y14_5`, `W-FL2-INT-X5-REAR`, `WALL-FENCE-WEST`, `WALL-FENCE-EAST`, `WALL-FENCE-NORTH`, `WALL-FENCE-SOUTH`

---

### Division 05: Division 05 - Metals

#### <a id='section-3-1'></a>3.1 STEEL_SS400 - เหล็กรูปพรรณโครงสร้าง SS400 ทาสีกันสนิม

- **Specification ID:** `STEEL_SS400`
- **Material Name:** เหล็กรูปพรรณโครงสร้าง SS400 ทาสีกันสนิม
- **MasterFormat Code:** `05 12 00 - Structural Steel Framing`
- **Installed Elements:** `RL-FL2-STAIR`, `SC-FRONT-X2-Y2_7`, `SC-FRONT-X5-Y2_7`, `SC-FRONT-X8-Y2_7`, `SC-FRONT-X5-Y5`, `SC-FRONT-X8-Y5`, `SC-ROOF-X2-Y8`, `SC-ROOF-X5-Y8`, `SC-ROOF-X8-Y8`, `SC-ROOF-X2-Y11`, `SC-ROOF-X5-Y11`, `SC-ROOF-X8-Y11`, `SC-ROOF-X2-Y14_5`, `SC-ROOF-X5-Y14_5`, `SC-ROOF-X8-Y14_5`, `SC-ROOF-X2-Y17_5`, `SC-ROOF-X5-Y17_5`, `SC-ROOF-X8-Y17_5`, `SB-FRONT-Y2_7-A`, `SB-FRONT-Y2_7-B`, `SB-FRONT-Y5-B`, `SB-FRONT-X2-1`, `SB-FRONT-X8-0`, `SB-FRONT-X8-1`, `SB-ROOF-Y8-A`, `SB-ROOF-Y8-B`, `SB-ROOF-Y11-A`, `SB-ROOF-Y11-B`, `SB-ROOF-Y14_5-A`, `SB-ROOF-Y14_5-B`, `SB-ROOF-Y17_5-A`, `SB-ROOF-Y17_5-B`, `SB-ROOF-X2-2`, `SB-ROOF-X2-3`, `SB-ROOF-X2-4`, `SB-ROOF-X5-2`, `SB-ROOF-X5-3`, `SB-ROOF-X5-4`, `SB-ROOF-X8-2`, `SB-ROOF-X8-3`, `SB-ROOF-X8-4`, `WALL-FENCE-SOUTH`, `CB-EAVE-FRONT-X2`, `CB-EAVE-FRONT-X5`, `CB-EAVE-FRONT-X8`, `B-EAVE-FRONT`

---

#### <a id='section-3-2'></a>3.2 STAINLESS_STEEL - ราวกันตกสแตนเลส เกรด 304

- **Specification ID:** `STAINLESS_STEEL`
- **Material Name:** ราวกันตกสแตนเลส เกรด 304
- **MasterFormat Code:** `05 52 13 - Pipe and Tube Railings`
- **Installed Elements:** `RL-FL2-BALC1`, `RL-FL2-BALC2`, `RL-FL2-BALC3`, `RL-FL2-BALC4`

---

### Division 06: Division 06 - Wood, Plastics, and Composites

#### <a id='section-4-1'></a>4.1 WOOD_POLE - เสาไฟฟ้าไม้กลมอาบน้ำยา Ø0.20 ม.

- **Specification ID:** `WOOD_POLE`
- **Material Name:** เสาไฟฟ้าไม้กลมอาบน้ำยา Ø0.20 ม.
- **MasterFormat Code:** `06 13 00 - Heavy Timber Construction`
- **Installed Elements:** `POLE-ELEC-WOOD-01`

---

#### <a id='section-4-2'></a>4.2 PLYWOOD_MARINE - ไม้อัดกันชื้น หนา 18 มม.

- **Specification ID:** `PLYWOOD_MARINE`
- **Material Name:** ไม้อัดกันชื้น หนา 18 มม.
- **MasterFormat Code:** `06 16 00 - Sheathing`
- **Installed Elements:** `PLY-FL1-BATH1-BACKING`, `PLY-FL2-BATH2-BACKING`

---

#### <a id='section-4-3'></a>4.3 WOOD_PAINTED_SIDING - ไม้ฝาตีแนวนอนหน้าจั่วทาสี

- **Specification ID:** `WOOD_PAINTED_SIDING`
- **Material Name:** ไม้ฝาตีแนวนอนหน้าจั่วทาสี
- **MasterFormat Code:** `06 42 00 - Wood Paneling`
- **Installed Elements:** `GABLE-BACKING-FRONT`, `GABLE-SIDING-FRONT-01`, `GABLE-SIDING-FRONT-02`, `GABLE-SIDING-FRONT-03`, `GABLE-SIDING-FRONT-04`, `GABLE-SIDING-FRONT-05`, `GABLE-SIDING-FRONT-06`, `GABLE-SIDING-FRONT-07`, `GABLE-SIDING-FRONT-08`, `GABLE-SIDING-FRONT-09`

---

### Division 07: Division 07 - Thermal and Moisture Protection

#### <a id='section-5-1'></a>5.1 ROOF_TILE - กระเบื้องหลังคาคอนกรีต (CPAC Monier)

- **Specification ID:** `ROOF_TILE`
- **Material Name:** กระเบื้องหลังคาคอนกรีต (CPAC Monier)
- **MasterFormat Code:** `07 32 16 - Concrete Roof Tiles`
- **Installed Elements:** `ROOF-MAIN-HIP`, `ROOF-FRONT-GABLE`

---

### Division 08: Division 08 - Openings

#### <a id='section-6-1'></a>6.1 WOOD_DOOR - ประตูไม้สำเร็จรูปพร้อมวงกบและอุปกรณ์

- **Specification ID:** `WOOD_DOOR`
- **Material Name:** ประตูไม้สำเร็จรูปพร้อมวงกบและอุปกรณ์
- **MasterFormat Code:** `08 14 00 - Wood Doors`
- **Installed Elements:** `W-FL1-EXT-HALL-FRONT`, `W-FL1-EXT-LIV-FRONT`, `W-FL1-EXT-REAR`, `W-FL1-INT-Y11`, `W-FL2-INT-X5-FRONT`, `W-FL2-INT-X4`, `W-FL2-INT-Y14_5`

---

#### <a id='section-6-2'></a>6.2 ALUM_GLASS - ประตู-หน้าต่างอลูมิเนียมกระจกใส 6 มม.

- **Specification ID:** `ALUM_GLASS`
- **Material Name:** ประตู-หน้าต่างอลูมิเนียมกระจกใส 6 มม.
- **MasterFormat Code:** `08 51 13 - Aluminum Windows`
- **Installed Elements:** `W-FL1-EXT-LIV-LEFT`, `W-FL1-EXT-RIGHT`, `W-FL2-EXT-LEFT`, `W-FL2-EXT-RIGHT`

---

#### <a id='section-6-3'></a>6.3 MIRROR_GLASS - กระจกเงาเจียรริม หนา 6 มม.

- **Specification ID:** `MIRROR_GLASS`
- **Material Name:** กระจกเงาเจียรริม หนา 6 มม.
- **MasterFormat Code:** `08 83 00 - Mirrors`
- **Installed Elements:** `MIR-FL1-BATH1-MIRROR`, `MIR-FL2-BATH2-MIRROR`

---

### Division 09: Division 09 - Finishes

#### <a id='section-7-1'></a>7.1 FLOOR_FINISH - งานเทปูนทรายปรับระดับพื้นหนา 5 ซม.

- **Specification ID:** `FLOOR_FINISH`
- **Material Name:** งานเทปูนทรายปรับระดับพื้นหนา 5 ซม.
- **MasterFormat Code:** `09 05 61 - Common Work Results for Flooring`
- **Installed Elements:** `SLAB-FL1-PARK`, `SLAB-FL1-PORCH`, `SLAB-FL1-PORCH-STEP-TOP`, `SLAB-FL1-LIVING`, `SLAB-FL1-MAIN-FRONT`, `SLAB-FL1-MAIN-EAST`, `SLAB-FL1-BATH1`, `SLAB-FL1-REAR-YARD`, `SLAB-FL2-FRONT`, `SLAB-FL2-MID`, `SLAB-FL2-BATH2`, `SLAB-FL2-STAIR-TOP`, `SLAB-FL2-REAR`, `SLAB-FL2-BALC-1`, `SLAB-FL2-BALC-2`, `SLAB-FL2-BALC-3`, `SLAB-FL2-BALC-4`

---

#### <a id='section-7-2'></a>7.2 GYPSUM_CEILING_9MM - ฝ้าเพดานยิปซั่มบอร์ด 9 มม. โครงเหล็กชุบสังกะสี

- **Specification ID:** `GYPSUM_CEILING_9MM`
- **Material Name:** ฝ้าเพดานยิปซั่มบอร์ด 9 มม. โครงเหล็กชุบสังกะสี
- **MasterFormat Code:** `09 29 00 - Gypsum Board`
- **Installed Elements:** `CEIL-FL1-LIVING`, `CEIL-FL1-HALL1`, `CEIL-FL1-DINING`, `CEIL-FL1-KITCHEN`, `CEIL-FL2-BED1`, `CEIL-FL2-HALL2-FRONT`, `CEIL-FL2-HALL2-MID`, `CEIL-FL2-STAIR2`, `CEIL-FL2-BED3`, `CEIL-FL2-BED4`

---

#### <a id='section-7-3'></a>7.3 GYPSUM_CEILING_9MM_MR - ฝ้าเพดานยิปซั่มบอร์ดทนชื้น 9 มม.

- **Specification ID:** `GYPSUM_CEILING_9MM_MR`
- **Material Name:** ฝ้าเพดานยิปซั่มบอร์ดทนชื้น 9 มม.
- **MasterFormat Code:** `09 29 00 - Gypsum Board`
- **Installed Elements:** `CEIL-FL1-BATH1`, `CEIL-FL2-BATH2`

---

#### <a id='section-7-4'></a>7.4 GRANITO_TILE_30X60 - กระเบื้องแกรนิตโต้ผนัง 30x60 ซม.

- **Specification ID:** `GRANITO_TILE_30X60`
- **Material Name:** กระเบื้องแกรนิตโต้ผนัง 30x60 ซม.
- **MasterFormat Code:** `09 30 13 - Ceramic Tiling`
- **Installed Elements:** `TILE-FL1-BATH1-WALL-LEFT`, `TILE-FL1-BATH1-WALL-RIGHT`, `TILE-FL1-BATH1-WALL-NORTH`, `TILE-FL1-BATH1-WALL-SOUTH-L`, `TILE-FL1-BATH1-WALL-SOUTH-R`, `TILE-FL1-BATH1-WALL-SOUTH-TOP`, `TILE-FL2-BATH2-WALL-LEFT`, `TILE-FL2-BATH2-WALL-SOUTH`, `TILE-FL2-BATH2-WALL-NORTH`, `TILE-FL2-BATH2-WALL-RIGHT-S`, `TILE-FL2-BATH2-WALL-RIGHT-N`, `TILE-FL2-BATH2-WALL-RIGHT-TOP`

---

#### <a id='section-7-5'></a>7.5 GRANITO_TILE_60X60 - กระเบื้องแกรนิตโต้พื้น 60x60 ซม.

- **Specification ID:** `GRANITO_TILE_60X60`
- **Material Name:** กระเบื้องแกรนิตโต้พื้น 60x60 ซม.
- **MasterFormat Code:** `09 30 13 - Ceramic Tiling`
- **Installed Elements:** `COV-FL1-BATH1-FLOOR`, `COV-FL1-REAR-YARD-FLOOR`, `COV-FL2-BATH2-FLOOR`

---

#### <a id='section-7-6'></a>7.6 WPC_CEILING_SLAT - ฝ้าระแนงไม้เทียม WPC สำเร็จรูป

- **Specification ID:** `WPC_CEILING_SLAT`
- **Material Name:** ฝ้าระแนงไม้เทียม WPC สำเร็จรูป
- **MasterFormat Code:** `09 54 26 - Suspended Wood Ceilings`
- **Installed Elements:** `CEIL-EAVE-MAIN-WEST`, `CEIL-EAVE-MAIN-EAST`, `CEIL-EAVE-MAIN-SOUTH`, `CEIL-EAVE-MAIN-NORTH`, `CEIL-EAVE-FRONT-WEST`, `CEIL-EAVE-FRONT-EAST`, `CEIL-EAVE-FRONT-SOUTH`

---

### Division 12: Division 12 - Furnishings

#### <a id='section-8-1'></a>8.1 KITCHEN_COUNTER_MAT - เคาน์เตอร์ครัวรูปตัวแอล (นอกเหนือขอบเขต)

- **Specification ID:** `KITCHEN_COUNTER_MAT`
- **Material Name:** เคาน์เตอร์ครัวรูปตัวแอล (นอกเหนือขอบเขต)
- **MasterFormat Code:** `12 35 30 - Residential Casework`
- **Installed Elements:** `FURN-FL1-KIT-COUNTER-L1`, `FURN-FL1-KIT-COUNTER-L2`

---

#### <a id='section-8-2'></a>8.2 WOOD_FURNITURE - เฟอร์นิเจอร์ไม้ลอยตัว (นอกเหนือขอบเขต)

- **Specification ID:** `WOOD_FURNITURE`
- **Material Name:** เฟอร์นิเจอร์ไม้ลอยตัว (นอกเหนือขอบเขต)
- **MasterFormat Code:** `12 50 00 - Furniture`
- **Installed Elements:** `FURN-FL1-LIV-COFFEE-TABLE`, `FURN-FL1-DIN-TABLE`, `FURN-FL1-DIN-CHAIR-1`, `FURN-FL1-DIN-CHAIR-2`, `FURN-FL1-DIN-CHAIR-3`, `FURN-FL1-DIN-CHAIR-4`

---

#### <a id='section-8-3'></a>8.3 UPHOLSTERY_FABRIC - เฟอร์นิเจอร์บุผ้า (นอกเหนือขอบเขต)

- **Specification ID:** `UPHOLSTERY_FABRIC`
- **Material Name:** เฟอร์นิเจอร์บุผ้า (นอกเหนือขอบเขต)
- **MasterFormat Code:** `12 52 00 - Seating & Bedding`
- **Installed Elements:** `FURN-FL1-LIV-SOFA`, `FURN-FL2-BED1-BED`, `FURN-FL2-BED3-BED`, `FURN-FL2-BED4-BED`

---

### Division 22: Division 22 - Plumbing

#### <a id='section-9-1'></a>9.1 PVC_PIPE - ท่อ PVC แข็ง ชั้น 13.5/8.5

- **Specification ID:** `PVC_PIPE`
- **Material Name:** ท่อ PVC แข็ง ชั้น 13.5/8.5
- **MasterFormat Code:** `22 11 16 - Domestic Water Piping`
- **Installed Elements:** `WTR-MAIN-4IN`, `WTR-TEE-4X2`, `WTR-BR-2IN-01`, `WTR-STUB-2IN`, `PIPE-CW-MAIN-DROP`, `PIPE-CW-MAIN-WEST-YARD`, `PIPE-CW-MAIN-TURN-TANK`, `PIPE-CW-MAIN-RISER-TANK`, `PIPE-CW-TANK-TO-PUMP`, `PIPE-CW-PUMP-TO-WEST`, `PIPE-CW-PUMP-TO-FL1-BATH`, `PIPE-CW-FL1-BASIN-BRANCH`, `PIPE-CW-FL1-KITCHEN-BRANCH`, `PIPE-CW-RISER-FL1-FL2`, `PIPE-CW-FL2-BATH2-HEADER`, `PIPE-CW-FL2-BASIN-BRANCH`, `PIPE-CW-FL2-SHOWER-RISER`, `PIPE-SOIL-FL2-WC-BRANCH`, `PIPE-SOIL-FL1-WC-BRANCH`, `PIPE-SOIL-FL2-WC-STACK`, `PIPE-SOIL-FL1-WC-TO-SAT`, `PIPE-SOIL-SAT-TO-WEST`, `PIPE-SOIL-SAT-TO-MH01`, `PIPE-WASTE-FL1-BASIN-BRANCH`, `PIPE-WASTE-FL2-BASIN-BRANCH`, `PIPE-WASTE-FL2-STACK`, `PIPE-WASTE-FL2-STACK-OUT`, `PIPE-WASTE-KITCHEN-DROP`, `PIPE-WASTE-KITCHEN-TO-WEST`, `PIPE-WASTE-BATH-TO-MH01`, `CONDENSATE-FL1-LIVING`, `CONDENSATE-FL2-BED1`, `CONDENSATE-FL2-BED3`, `CONDENSATE-FL2-BED4`, `PIPE-WASTE-FL1-FD-BRANCH`, `PIPE-WASTE-BALC1-FD`, `PIPE-WASTE-BALC2-FD`, `PIPE-WASTE-BALC3-FD`, `PIPE-WASTE-BALC4-FD`, `GUTTER-MAIN-WEST`, `GUTTER-MAIN-EAST`, `GUTTER-MAIN-SOUTH`, `GUTTER-MAIN-NORTH`, `GUTTER-FRONT-WEST`, `GUTTER-FRONT-EAST`, `RW-DS-MAIN-SW-ELBOW45`, `RW-DS-MAIN-SW-VERT`, `RW-DS-MAIN-SW-TAIL`, `RW-DS-MAIN-NW-ELBOW45`, `RW-DS-MAIN-NW-VERT`, `RW-DS-MAIN-NW-TAIL`, `RW-DS-MAIN-SE-ELBOW45`, `RW-DS-MAIN-SE-VERT`, `RW-DS-MAIN-SE-TAIL`, `RW-DS-MAIN-NE-ELBOW45`, `RW-DS-MAIN-NE-VERT`, `RW-DS-MAIN-NE-TAIL`, `RW-DS-FRONT-W-ELBOW45`, `RW-DS-FRONT-W-VERT`, `RW-DS-FRONT-W-TAIL`, `RW-DS-FRONT-E-ELBOW45`, `RW-DS-FRONT-E-VERT`, `RW-DS-FRONT-E-TAIL`

---

#### <a id='section-9-2'></a>9.2 BRASS_BRONZE - วาล์วทองเหลือง มิเตอร์น้ำ และปั๊มน้ำอัตโนมัติ

- **Specification ID:** `BRASS_BRONZE`
- **Material Name:** วาล์วทองเหลือง มิเตอร์น้ำ และปั๊มน้ำอัตโนมัติ
- **MasterFormat Code:** `22 11 23 - Domestic Water Pumps & Valves`
- **Installed Elements:** `WTR-VALVE-2IN`, `WTR-METER-01`, `PUMP-GND-AUTO-01`

---

#### <a id='section-9-3'></a>9.3 PE_WATER_TANK - ถังเก็บน้ำ PE 1,500 ล. และถังบำบัด 1,600 ล.

- **Specification ID:** `PE_WATER_TANK`
- **Material Name:** ถังเก็บน้ำ PE 1,500 ล. และถังบำบัด 1,600 ล.
- **MasterFormat Code:** `22 12 16 - Facility Potable-Water Storage Tanks`
- **Installed Elements:** `TANK-GND-WATER-1500L`, `TANK-GND-SEPTIC-1600L`

---

#### <a id='section-9-4'></a>9.4 CERAMIC_SANITARY - สุขภัณฑ์เซรามิกเคลือบขาว

- **Specification ID:** `CERAMIC_SANITARY`
- **Material Name:** สุขภัณฑ์เซรามิกเคลือบขาว
- **MasterFormat Code:** `22 41 00 - Residential Plumbing Fixtures`
- **Installed Elements:** `SAN-FL1-BATH1-BASIN`, `SAN-FL1-BATH1-WC`, `SAN-FL2-BATH2-BASIN`, `SAN-FL2-BATH2-WC`

---

#### <a id='section-9-5'></a>9.5 CHROME_BRASS - ก๊อกน้ำ ฝักบัว สายฉีดชำระชุบโครเมียม

- **Specification ID:** `CHROME_BRASS`
- **Material Name:** ก๊อกน้ำ ฝักบัว สายฉีดชำระชุบโครเมียม
- **MasterFormat Code:** `22 41 00 - Residential Plumbing Fixtures`
- **Installed Elements:** `SAN-FL1-BATH1-BIDET`, `SAN-FL1-BATH1-SHOWER`, `SAN-FL2-BATH2-BIDET`, `SAN-FL2-BATH2-SHOWER`, `SAN-FL1-BATH1-FD`, `SAN-FL2-BATH2-FD`, `SAN-FL2-BALC1-FD`, `SAN-FL2-BALC2-FD`, `SAN-FL2-BALC3-FD`, `SAN-FL2-BALC4-FD`

---

#### <a id='section-9-6'></a>9.6 STAINLESS_SINK - ซิงค์ล้างจานสแตนเลส 1 หลุม 1 ที่พักจาน

- **Specification ID:** `STAINLESS_SINK`
- **Material Name:** ซิงค์ล้างจานสแตนเลส 1 หลุม 1 ที่พักจาน
- **MasterFormat Code:** `22 41 16 - Commercial/Residential Sinks`
- **Installed Elements:** `FURN-FL1-KIT-FRIDGE`, `SAN-FL1-KIT-SINK-1_BOWL_1_DRAINER`

---

### Division 23: Division 23 - Heating, Ventilating, and Air Conditioning (HVAC)

#### <a id='section-10-1'></a>10.1 COPPER_PIPE - ท่อทองแดงส่งน้ำยาแอร์หุ้มฉนวน

- **Specification ID:** `COPPER_PIPE`
- **Material Name:** ท่อทองแดงส่งน้ำยาแอร์หุ้มฉนวน
- **MasterFormat Code:** `23 23 00 - Refrigerant Piping`
- **Installed Elements:** `REF-FL1-LIVING`, `REF-FL2-BED1`, `REF-FL2-BED3`, `REF-FL2-BED4`

---

#### <a id='section-10-2'></a>10.2 HVAC_UNIT - เครื่องปรับอากาศแยกส่วน Inverter และพัดลมดูดอากาศ

- **Specification ID:** `HVAC_UNIT`
- **Material Name:** เครื่องปรับอากาศแยกส่วน Inverter และพัดลมดูดอากาศ
- **MasterFormat Code:** `23 81 26 - Split-System Air-Conditioners`
- **Installed Elements:** `AC-FL1-LIVING-IN`, `AC-FL1-LIVING-OUT`, `AC-FL2-BED1-IN`, `AC-FL2-BED1-OUT`, `AC-FL2-BED3-IN`, `AC-FL2-BED3-OUT`, `AC-FL2-BED4-IN`, `AC-FL2-BED4-OUT`, `FAN-FL1-BATH1-EXHAUST`, `FAN-FL2-BATH2-EXHAUST`, `FAN-FL1-KITCHEN-EXHAUST`

---

### Division 26: Division 26 - Electrical

#### <a id='section-11-1'></a>11.1 ELEC_CABLE_TBD - มิเตอร์ไฟฟ้าและสายเมนเข้าอาคาร [needs_review]

- **Specification ID:** `ELEC_CABLE_TBD`
- **Material Name:** มิเตอร์ไฟฟ้าและสายเมนเข้าอาคาร [needs_review]
- **MasterFormat Code:** `26 05 19 - Low-Voltage Electrical Power Conductors and Cables`
- **Installed Elements:** `ELEC-METER-01`

---

#### <a id='section-11-2'></a>11.2 CONDUIT_PVC - ท่อร้อยสายไฟ uPVC ชั้น 8.5

- **Specification ID:** `CONDUIT_PVC`
- **Material Name:** ท่อร้อยสายไฟ uPVC ชั้น 8.5
- **MasterFormat Code:** `26 05 33 - Raceway and Boxes for Electrical Systems`
- **Installed Elements:** `ELEC-MAIN-POLE-DROP`, `ELEC-MAIN-UG-FRONT`, `ELEC-MAIN-UG-WEST`, `ELEC-MAIN-UG-ENTRY`, `ELEC-MAIN-WALL-RISER`, `COND-FL1-DB-RISER`, `COND-FL1-TRUNK-SOUTH`, `COND-FL1-TRUNK-NORTH`, `COND-FL1-TRUNK-EAST`, `COND-FL2-TRUNK-SOUTH`, `COND-FL2-TRUNK-NORTH-1`, `COND-FL2-TRUNK-NORTH-2`, `COND-FL1-TO-PUMP-STUB`, `COND-FL1-TO-PUMP`, `COND-FL1-TO-PUMP-DROP`, `COND-BR-LGT-FL1-LIV-01`, `COND-DROP-LGT-FL1-LIV-01`, `COND-BR-LGT-FL1-LIV-02`, `COND-DROP-LGT-FL1-LIV-02`, `COND-BR-LGT-FL1-LIV-03`, `COND-DROP-LGT-FL1-LIV-03`, `COND-BR-LGT-FL1-LIV-04`, `COND-DROP-LGT-FL1-LIV-04`, `COND-BR-LGT-FL1-HALL1-01`, `COND-DROP-LGT-FL1-HALL1-01`, `COND-BR-LGT-FL1-HALL1-02`, `COND-DROP-LGT-FL1-HALL1-02`, `COND-BR-LGT-FL1-HALL1-03`, `COND-DROP-LGT-FL1-HALL1-03`, `COND-BR-LGT-FL1-HALL1-04`, `COND-DROP-LGT-FL1-HALL1-04`, `COND-BR-LGT-FL1-DIN-01`, `COND-DROP-LGT-FL1-DIN-01`, `COND-BR-LGT-FL1-DIN-02`, `COND-DROP-LGT-FL1-DIN-02`, `COND-BR-LGT-FL1-BATH1-01`, `COND-DROP-LGT-FL1-BATH1-01`, `COND-BR-LGT-FL1-BATH1-02`, `COND-DROP-LGT-FL1-BATH1-02`, `COND-BR-LGT-FL1-KIT-01`, `COND-DROP-LGT-FL1-KIT-01`, `COND-DROP-LGT-FL1-KIT-02`, `COND-BR-LGT-FL2-BED1-01`, `COND-DROP-LGT-FL2-BED1-01`, `COND-BR-LGT-FL2-BED1-02`, `COND-DROP-LGT-FL2-BED1-02`, `COND-BR-LGT-FL2-BED1-03`, `COND-DROP-LGT-FL2-BED1-03`, `COND-BR-LGT-FL2-BED1-04`, `COND-DROP-LGT-FL2-BED1-04`, `COND-BR-LGT-FL2-HALL2F-01`, `COND-DROP-LGT-FL2-HALL2F-01`, `COND-DROP-LGT-FL2-HALL2F-02`, `COND-BR-LGT-FL2-BATH2-01`, `COND-DROP-LGT-FL2-BATH2-01`, `COND-BR-LGT-FL2-BATH2-02`, `COND-DROP-LGT-FL2-BATH2-02`, `COND-BR-LGT-FL2-HALL2M-01`, `COND-DROP-LGT-FL2-HALL2M-01`, `COND-BR-LGT-FL2-HALL2M-02`, `COND-DROP-LGT-FL2-HALL2M-02`, `COND-BR-LGT-FL2-STAIR2-01`, `COND-DROP-LGT-FL2-STAIR2-01`, `COND-BR-LGT-FL2-STAIR2-02`, `COND-DROP-LGT-FL2-STAIR2-02`, `COND-BR-LGT-FL2-BED3-01`, `COND-DROP-LGT-FL2-BED3-01`, `COND-BR-LGT-FL2-BED3-02`, `COND-DROP-LGT-FL2-BED3-02`, `COND-BR-LGT-FL2-BED3-03`, `COND-DROP-LGT-FL2-BED3-03`, `COND-BR-LGT-FL2-BED3-04`, `COND-DROP-LGT-FL2-BED3-04`, `COND-BR-LGT-FL2-BED4-01`, `COND-DROP-LGT-FL2-BED4-01`, `COND-BR-LGT-FL2-BED4-02`, `COND-DROP-LGT-FL2-BED4-02`, `COND-BR-LGT-FL2-BED4-03`, `COND-DROP-LGT-FL2-BED4-03`, `COND-BR-LGT-FL2-BED4-04`, `COND-DROP-LGT-FL2-BED4-04`, `COND-BR-SW-FL1-LIVING`, `COND-DROP-SW-FL1-LIVING`, `COND-BR-SW-FL1-HALL1`, `COND-DROP-SW-FL1-HALL1`, `COND-BR-SW-FL1-BATH1`, `COND-DROP-SW-FL1-BATH1`, `COND-BR-SW-FL1-KITCHEN`, `COND-DROP-SW-FL1-KITCHEN`, `COND-BR-SW-FL2-BED1`, `COND-DROP-SW-FL2-BED1`, `COND-BR-SW-FL2-BATH2`, `COND-DROP-SW-FL2-BATH2`, `COND-BR-SW-FL2-BED3`, `COND-DROP-SW-FL2-BED3`, `COND-BR-SW-FL2-BED4`, `COND-DROP-SW-FL2-BED4`, `COND-BR-OUT-FL1-LIV-TV`, `COND-DROP-OUT-FL1-LIV-TV`, `COND-BR-OUT-FL1-LIV-SOFA`, `COND-DROP-OUT-FL1-LIV-SOFA`, `COND-BR-OUT-FL1-DIN`, `COND-DROP-OUT-FL1-DIN`, `COND-BR-OUT-FL1-KIT-FRIDGE`, `COND-DROP-OUT-FL1-KIT-FRIDGE`, `COND-BR-OUT-FL1-KIT-COUNTER`, `COND-DROP-OUT-FL1-KIT-COUNTER`, `COND-BR-OUT-FL1-BATH1`, `COND-DROP-OUT-FL1-BATH1`, `COND-BR-OUT-FL2-BED1`, `COND-DROP-OUT-FL2-BED1`, `COND-BR-OUT-FL2-BED3`, `COND-DROP-OUT-FL2-BED3`, `COND-BR-OUT-FL2-BED4`, `COND-DROP-OUT-FL2-BED4`, `COND-BR-OUT-FL2-BATH2`, `COND-DROP-OUT-FL2-BATH2`, `COND-BR-AC-FL1-LIVING-IN`, `COND-DROP-AC-FL1-LIVING-IN`, `COND-BR-AC-FL2-BED1-IN`, `COND-DROP-AC-FL2-BED1-IN`, `COND-BR-AC-FL2-BED3-IN`, `COND-DROP-AC-FL2-BED3-IN`, `COND-BR-AC-FL2-BED4-IN`, `COND-DROP-AC-FL2-BED4-IN`, `COND-BR-FAN-FL1-BATH1-EXHAUST`, `COND-DROP-FAN-FL1-BATH1-EXHAUST`, `COND-BR-FAN-FL2-BATH2-EXHAUST`, `COND-DROP-FAN-FL2-BATH2-EXHAUST`, `COND-BR-FAN-FL1-KITCHEN-EXHAUST`, `COND-DROP-FAN-FL1-KITCHEN-EXHAUST`, `COND-PWR-AC-FL1-LIVING-OUT`, `COND-PWR-AC-FL2-BED1-OUT`, `COND-PWR-AC-FL2-BED3-OUT`, `COND-PWR-AC-FL2-BED4-OUT`, `COND-PWR-PUMP-FEED`

---

#### <a id='section-11-3'></a>11.3 PLASTIC_PVC - สวิตช์ เต้ารับมีกราวด์ และตู้ควบคุมไฟฟ้า

- **Specification ID:** `PLASTIC_PVC`
- **Material Name:** สวิตช์ เต้ารับมีกราวด์ และตู้ควบคุมไฟฟ้า
- **MasterFormat Code:** `26 27 26 - Wiring Devices`
- **Installed Elements:** `W-FL1-EXT-LEFT`, `W-FL1-EXT-REAR`, `W-FL2-EXT-LEFT`, `DB-FL1-MAIN`, `SW-FL1-LIVING`, `SW-FL1-HALL1`, `SW-FL1-BATH1`, `SW-FL1-KITCHEN`, `SW-FL2-BED1`, `SW-FL2-BATH2`, `SW-FL2-BED3`, `SW-FL2-BED4`, `OUT-FL1-LIV-TV`, `OUT-FL1-LIV-SOFA`, `OUT-FL1-DIN`, `OUT-FL1-KIT-FRIDGE`, `OUT-FL1-KIT-COUNTER`, `OUT-FL1-BATH1`, `OUT-FL2-BED1`, `OUT-FL2-BED3`, `OUT-FL2-BED4`, `OUT-FL2-BATH2`, `OUT-GND-PUMP`

---

#### <a id='section-11-4'></a>11.4 LED_DOWNLIGHT - โคมไฟดาวน์ไลท์ LED ฝังฝ้าเพดาน

- **Specification ID:** `LED_DOWNLIGHT`
- **Material Name:** โคมไฟดาวน์ไลท์ LED ฝังฝ้าเพดาน
- **MasterFormat Code:** `26 51 19 - LED Interior Lighting`
- **Installed Elements:** `LGT-FL1-LIV-01`, `LGT-FL1-LIV-02`, `LGT-FL1-LIV-03`, `LGT-FL1-LIV-04`, `LGT-FL1-HALL1-01`, `LGT-FL1-HALL1-02`, `LGT-FL1-HALL1-03`, `LGT-FL1-HALL1-04`, `LGT-FL1-DIN-01`, `LGT-FL1-DIN-02`, `LGT-FL1-BATH1-01`, `LGT-FL1-BATH1-02`, `LGT-FL1-KIT-01`, `LGT-FL1-KIT-02`, `LGT-FL2-BED1-01`, `LGT-FL2-BED1-02`, `LGT-FL2-BED1-03`, `LGT-FL2-BED1-04`, `LGT-FL2-HALL2F-01`, `LGT-FL2-HALL2F-02`, `LGT-FL2-BATH2-01`, `LGT-FL2-BATH2-02`, `LGT-FL2-HALL2M-01`, `LGT-FL2-HALL2M-02`, `LGT-FL2-STAIR2-01`, `LGT-FL2-STAIR2-02`, `LGT-FL2-BED3-01`, `LGT-FL2-BED3-02`, `LGT-FL2-BED3-03`, `LGT-FL2-BED3-04`, `LGT-FL2-BED4-01`, `LGT-FL2-BED4-02`, `LGT-FL2-BED4-03`, `LGT-FL2-BED4-04`

---

### Division 31: Division 31 - Earthwork

#### <a id='section-12-1'></a>12.1 GROUND_SOIL - แผ่นระดับดินเดิม +0.00 ม. (นอกเหนือขอบเขต)

- **Specification ID:** `GROUND_SOIL`
- **Material Name:** แผ่นระดับดินเดิม +0.00 ม. (นอกเหนือขอบเขต)
- **MasterFormat Code:** `31 20 00 - Earth Moving`
- **Installed Elements:** `SITE-GROUND-00`

---

### Division 32: Division 32 - Exterior Improvements

#### <a id='section-13-1'></a>13.1 CONCRETE_ROAD - ถนนคอนกรีตสาธารณะหน้าบ้าน (นอกเหนือขอบเขต)

- **Specification ID:** `CONCRETE_ROAD`
- **Material Name:** ถนนคอนกรีตสาธารณะหน้าบ้าน (นอกเหนือขอบเขต)
- **MasterFormat Code:** `32 13 13 - Concrete Paving`
- **Installed Elements:** `ROAD-FRONT-6M`, `SLAB-ROAD-FRONT-6M`

---

### Division 33: Division 33 - Utilities

#### <a id='section-14-1'></a>14.1 CONCRETE_PIPE - ท่อระบายน้ำ คสล. พร้อมบ่อพัก

- **Specification ID:** `CONCRETE_PIPE`
- **Material Name:** ท่อระบายน้ำ คสล. พร้อมบ่อพัก
- **MasterFormat Code:** `33 41 00 - Subdrainage`
- **Installed Elements:** `DRAIN-PUB-600`, `DRAIN-MH-01`, `RW-MH-WEST-NW`, `RW-MH-WEST-MID`, `RW-MH-WEST-Y2_7`, `RW-MH-EAST-NE`, `RW-MH-EAST-MID`, `RW-MH-EAST-Y2_7`, `RW-MH-EAST-SE`, `RW-DRAIN-WEST-NW-TO-MID`, `RW-DRAIN-WEST-MID-TO-Y2_7`, `RW-DRAIN-WEST-Y2_7-TO-MH01`, `RW-DRAIN-EAST-NE-TO-MID`, `RW-DRAIN-EAST-MID-TO-Y2_7`, `RW-DRAIN-EAST-Y2_7-TO-SE`, `RW-DRAIN-EAST-SE-TO-MH01`

---

### Division 99: Division 99 - Division 99

#### <a id='section-15-1'></a>15.1 CONC_SLAB - Reinforced Concrete Slab 240 ksc

- **Specification ID:** `CONC_SLAB`
- **Material Name:** Reinforced Concrete Slab 240 ksc
- **MasterFormat Code:** `99 00 00`

---
