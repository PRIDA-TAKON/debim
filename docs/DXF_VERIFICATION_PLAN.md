# DXF Verification Plan & 2D Viewport Framing Specification

> **สถานะ:** Design Spec / Test Plan for `debim v2.3.0` Production DXF Compiler  
> **เอกสารที่เกี่ยวข้อง:** [ROADMAP_V2.3.0_ECOSYSTEM_DXF.md](ROADMAP_V2.3.0_ECOSYSTEM_DXF.md) | [STANDARD_DRAWING_SHEETS.md](STANDARD_DRAWING_SHEETS.md)

เอกสารนี้กำหนด 2 เรื่องหลักก่อนลงมือพัฒนาคอมไพเลอร์ DXF ระดับโปรดักชั่น:
1. **กระบวนการทดสอบและตรวจสอบ DXF อัตโนมัติ (800+ คลาส และ 371 IFC Dataset)**
2. **กติกาการจัดตำแหน่งชิ้นงานในแผ่นกระดาษ 2D เมื่อวางตามสเกลแล้วล้นกรอบ (Overflow & Viewport Framing)**

---

## ส่วนที่ 1: กระบวนการพัฒนาและทดสอบ 4 ขั้นตอน

### Stage 1 — Class Gallery (800+ คลาส → `.debim` → DXF)
- แบ่งคลาสทั้งหมดออกเป็น **6–8 Rendering Archetypes** แทนการเขียนโค้ดแยก 800 ตัว:
  1. Linear / Extruded (`IfcWall`, `IfcBeam`, `IfcMember`, `IfcRailing`)
  2. Polygon / Slab (`IfcSlab`, `IfcRoof`, `IfcSpace`, `IfcCovering`)
  3. Vertical / Column (`IfcColumn`, `IfcPile`, `IfcFooting`)
  4. Curved / Arc (ผนังโค้ง, บันไดวน, ราวจับโค้ง)
  5. Hosted Opening (`IfcDoor`, `IfcWindow` พร้อมสัญลักษณ์บานเปิด)
  6. Block / Symbol (`dxf_block` สำหรับสุขภัณฑ์, โคมไฟ, แอร์, เฟอร์นิเจอร์, ต้นไม้)
  7. Pipe / Duct / Routing (`IfcPipeSegment`, `IfcDuctSegment`, `IfcCableCarrierSegment`)
  8. Mesh / Proxy Fallback (2D footprint projection จากเรขาคณิต 3D)
- สร้างไฟล์ทดสอบ **Class Gallery `.debim`** เรียงชิ้นงานเป็นตารางกริดพร้อมป้ายชื่อคลาสใต้ชิ้น → คอมไพล์เป็น DXF ไฟล์เดียว เพื่อเปิดตรวจด้วยตาผ่าน **CADCraft** ได้ครบทุกคลาสในรอบเดียว

### Stage 2 — Sheet-to-Class Visibility Matrix
- กำหนดไฟล์แมปปิ้งกลาง (เช่น `sheet_matrix.yaml`) ระบุว่าหน้ามาตรฐานแต่ละรหัส (`S-*`, `A-*`, `E-*`, `AC-*`, `SN-*`, `FP-*`, `L-*`, `ID-*`) ต้องแสดง/ซ่อน IFC classes และ layers ใดบ้าง รวมถึงระดับตัด (`cut_plane_z`)

### Stage 3 — Real Project Proof (`examples/custom_house_10x20`)
- ใช้ [examples/custom_house_10x20/project.debim](../examples/custom_house_10x20/project.debim) คอมไพล์ออกทุกหน้ามาตรฐานเป็น `.dxf`
- ตรวจสอบทั้งด้วยสคริปต์อัตโนมัติและตรวจด้วยตาผ่าน **CADCraft**

### Stage 4 — Bulk Regression (371 IFC Dataset)
- Pipeline: `IFC (371 files)` → `.debim` → `DXF`
- รันสคริปต์ตรวจสอบอัตโนมัติ 5 มิติ (ไม่ใช้ GUI) และออกรายงานรวม `dxf_regression_report.json`

---

## ส่วนที่ 2: สคริปต์ตรวจ DXF อัตโนมัติ (เทียบเท่าการนับสามเหลี่ยมใน 3D)

ตอนคอมไพล์ DXF ให้ฝัง **`tag` ของแต่ละ element ลงใน DXF `XDATA`** (หรือ `BLOCK`/`ATTRIB`) เพื่อจับคู่ย้อนกลับกับโมเดล `.debim` ได้แบบ 100% แล้วใช้ `ezdxf` ตรวจ 5 มิติ:

| มิติที่ตรวจ | เทียบเท่าใน 3D | วิธีตรวจใน 2D DXF (`ezdxf`) | สิ่งที่จับได้ |
|---|---|---|---|
| **1. Entity / Tag Count** | นับจำนวนชิ้นงาน | นับ unique `tag` ใน DXF เทียบกับจำนวน element ใน `.debim` ที่ผ่าน visibility filter ของหน้านั้น | ชิ้นหาย, ชิ้นซ้ำ, คลาสตกหล่น |
| **2. BBox & Centroid Parity** | ตำแหน่ง 3D mesh | เทียบ `(min_x, min_y, max_x, max_y)` และ `centroid` ของ entity ตาม `tag` กับ projection 2D จากโมเดล 3D (`tol ≤ 1–5 mm`) | วางผิดที่, หมุนผิดแกน, เยื้องกริด |
| **3. 2D Complexity & Area/Length** | **นับสามเหลี่ยม / vertex** | นับจำนวน primitives (`LINE`, `ARC`, `CIRCLE`, `LWPOLYLINE` vertices, `HATCH`, `INSERT`) + เทียบ **พื้นที่ footprint / ความยาวรวม** กับค่าจาก 3D (`±1%`) | โค้งเพี้ยนเป็นเส้นตรง, ชิ้นกลายเป็น 0×0, วงบานประตูหาย |
| **4. Layer & Block Integrity** | Material / Asset ref | ทุก entity ต้องอยู่บน Layer ที่ถูกต้อง (ไม่หลุดไป Layer `0`) และ `INSERT` ชี้ไป block ที่มีจริงใน `doc.blocks` | Layer มั่ว, `dxf_block` พัง |
| **5. File Sanity (`doc.audit()`)** | Watertight / valid mesh | รัน `doc.audit()` + เช็คว่าไม่มี `NaN`, `Inf`, หรือพิกัดหลุดขอบ (`> 1e6`) | ไฟล์เสียเปิดใน CADCraft/AutoCAD ไม่ได้ |

> **สำหรับกรณี fail ใน 371 ไฟล์:** รายงานเหตุผล (`missing_tag`, `bbox_mismatch`, `zero_area`, `broken_block`, `audit_error`) และ render PNG thumbnail เฉพาะไฟล์ที่ fail เพื่อเปิดดูด้วยตาคู่กับ CADCraft

---

## ส่วนที่ 3: การจัดการเมื่อวางตามสเกลแล้วล้นแผ่นกระดาษ (Overflow & Viewport Framing)

### 3.1 หลักการสำคัญ: **ห้ามลดสเกลเงียบๆ เอง (No Silent Rescaling)**
งานแบบก่อสร้างยึดสเกลจริง (เช่น `1:100` ต้องเป็น `1:100` จริง) หากชิ้นงานล้นพื้นที่พิมพ์ (`printable_area` = ขนาดกระดาษ − margins − Title Block):
- ระบบต้อง **ฟ้อง Warning Log (`W_SHEET_OVERFLOW`)** ระบุ:
  - รหัสแผ่นและสเกลปัจจุบัน
  - ระยะที่ล้นแกน X / Y (หน่วย mm บนกระดาษ)
  - รายการ `tags` ที่หลุดนอกกรอบ (หรือบางส่วน)
  - คำแนะนำสเกล/ขนาดกระดาษถัดไปที่วางพอดี (เช่น *"แนะนำสเกล 1:150 หรือเปลี่ยนกระดาษเป็น A2"*)
- **ใช้ DXF Paper Space `VIEWPORT` (clip ตามกรอบ)** ชี้ไปที่ Model Space `1:1`: ส่วนที่เกินขอบแผ่นจะถูกซ่อนเฉพาะในหน้าพิมพ์ แต่ **ข้อมูลจริงใน Model Space ไม่ถูกลบหาย** วิศวกรสามารถขยับ/ขยาย Viewport ใน CADCraft หรือ AutoCAD ได้เสมอ

### 3.2 นโยบายเมื่อล้นแผ่น (`overflow`)
| ค่า | พฤติกรรม | เหมาะกับ |
|---|---|---|
| `warn_clip` *(Default)* | คงสเกลเดิม, พ่น `W_SHEET_OVERFLOW`, ตัดแสดงผลเฉพาะในกรอบ viewport | แบบก่อสร้างจริงทุกหมวด |
| `auto_fit` | ย่อสเกลลงอัตโนมัติให้พอดีแผ่น + พ่น Info Log แจ้งสเกลจริงที่ใช้ | หน้าสังเขป / preview / Class Gallery |
| `error` | หยุดพร้อม exit code ≠ 0 | CI / Strict mode |

### 3.3 จุดอ้างอิงกลางแผ่น (`viewport.center`)
เรียงตามลำดับการใช้งานจริง:
1. **`"auto"` *(Default)*:** ใช้จุดกึ่งกลาง `content_bbox` ของ element ที่ผ่าน visibility filter ในหน้านั้น
2. **`grid: ["X5", "Y8"]`:** เอาจุดตัดแกนกริดที่ระบุมาวางกลางแผ่น (เหมาะกับแปลนพื้นและโครงสร้าง)
3. **`space: "LIVING_ROOM"` หรือ `tag: "AC-01"`:** เอาห้องหรือชิ้นงานที่ระบุมาวางกลางแผ่น (เหมาะกับแบบขยาย `A-401`, `SN-401`, `ID-201`)
4. **`point: [x, y]`:** ระบุพิกัด 2D (เมตร) เองตรงๆ
5. **`crop_box: [min_x, min_y, max_x, max_y]` *(optional)*:** เจาะเฉพาะกรอบพื้นที่ที่ต้องการแสดง (เช่น Split Plan / Zone A, Zone B)

### 3.4 ตัวอย่างคอนฟิกใน `dxf_style.yaml`
```yaml
paper:
  size: "A3"
  orientation: "landscape"
scale: "1:100"
overflow: "warn_clip"           # warn_clip | auto_fit | error

viewport:
  center: "auto"                # ค่าเริ่มต้นสำหรับทุกหน้า

# Override เฉพาะหน้าที่ต้องการเจาะหรือจัดตำแหน่งเอง
sheets:
  A-101:
    scale: "1:100"
    overflow: "warn_clip"
    viewport:
      center:
        grid: ["X5", "Y8"]      # บังคับเอาจุดตัดกริด X5,Y8 ไว้กลางแผ่น
      offset_mm: [0, 0]         # ขยับละเอียดบนกระดาษ (มม.)
      clip: true

  A-401:
    scale: "1:25"
    viewport:
      center:
        space: "BATHROOM_1"     # แบบขยายห้องน้ำ: เอาห้องน้ำไว้กลางแผ่น
      clip: true

  S-101:
    scale: "1:100"
    viewport:
      crop_box: [0.0, 0.0, 12.0, 10.0]  # ตัดแสดงเฉพาะ Zone A (เมตร)
```

### 3.5 รูปแบบ Log ตัวอย่างเมื่อล้นแผ่น
```text
WARN [W_SHEET_OVERFLOW] Sheet A-101 (A3 landscape @ 1:100):
  Printable area: 370.0 x 267.0 mm
  Content size:   420.0 x 240.0 mm (overflow X: +50.0 mm)
  Center anchor:  grid ["X5", "Y8"]
  Clipped tags:   3 element(s) outside viewport (FENCE_E, GATE_E, TREE_04)
  Hint:           Use scale 1:150, switch paper to A2, or define sheets.A-101.viewport.crop_box
```
