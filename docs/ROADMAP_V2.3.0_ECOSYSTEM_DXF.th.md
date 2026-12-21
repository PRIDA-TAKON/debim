# Roadmap v2.3.0 — Production DXF & Vendor Package Ecosystem

> **ภาษา:** [English](ROADMAP_V2.3.0_ECOSYSTEM_DXF.md) | ภาษาไทย  
> **สถานะ:** Planned  
> **เวอร์ชันฐาน:** `v2.2.9` ([pyproject.toml](../pyproject.toml), [Cargo.toml](../debim-rs/Cargo.toml))  
> **เวอร์ชันเป้าหมาย:** `v2.3.0` (Minor release — **100% Backward Compatible** กับ `.debim` schema เดิม)

---

## เหตุผลที่เลือกเลขเวอร์ชัน `v2.3.0` (ไม่ใช่ `v3.0.0`)

- ไม่มีการเปลี่ยนแปลง `ProjectManifest` เดิมแบบ Breaking Change
- ทุกความสามารถใหม่เป็นแบบ **Additive Only** (เพิ่ม optional keys/fields เช่น `packages:`, `dxf_block`, และไฟล์ `debim.lock`)
- โปรเจกต์เดิมจาก `v2.2.x` ยังคงรัน `validate`, `compile`, `view`, `qto` ได้เหมือนเดิม 100%

---

## หลักการออกแบบ (Scope Discipline)

`debim` มุ่งเป็น **Core Compiler ที่แม่นยำและเป็นกลาง** (แนวเดียวกับ Unix philosophy) ไม่ผูกติดกับฟอร์แมตเอกสารที่แต่ละองค์กรใช้ต่างกัน:

| ส่วน | บทบาทของ `debim v2.3.0` |
|---|---|
| **IFC4 Compiler** | ระดับ Production (คงมาตรฐานเดิม) |
| **3D HTML Viewer** | ระดับ Production (รองรับ `.glb` / `.gltf` จากแพ็กเกจ) |
| **2D DXF Compiler** | **อัปเกรดเป็นระดับ Production** เทียบเท่า IFC และ 3D HTML |
| **QTO / BOQ** | ส่งออก **QTO JSON / CSV** แบบ Deterministic — ให้ผู้ใช้เขียนสคริปต์/ผูกสูตร BOQ ของตัวเอง |
| **Specification** | พ่น **Spec Raw Text / Markdown / JSON** เฉพาะรุ่นที่ใช้จริง — ให้ผู้ใช้จัดหน้าเล่มสเปคเอง |

---

## ลำดับการทำงาน (Phases)

### Phase 1: Production 2D DXF Compiler
ยกระดับคอมไพเลอร์ DXF (`src/debim/draw/dxf.py` และ `debim-rs`) ให้พร้อมสำหรับงานเขียนแบบก่อสร้างจริง:
- [ ] รองรับ optional field **`dxf_block`** บน `ComponentDefinition` / `Element` เพื่อดึงบล็อก 2D จากไฟล์ `.dxf` ของผู้ผลิตมาวางตามพิกัดและมุมหมุนได้จริง (บล็อกที่วางทับผนัง/ลายแฮทควรฝัง `WIPEOUT` ไว้ล่างสุดของ draw order พร้อมตั้ง `WIPEOUTFRAME = 0`)
- [ ] มาตรฐาน Layer, Lineweight, Scale (`mm` / `m`), Dimension และตัวอักษร Unicode/ภาษาไทยที่เปิดใน AutoCAD, ZWCAD, และ LibreCAD ได้ตรงกัน
- [ ] เพิ่ม automated tests ตรวจ Parity ระหว่างเรขาคณิต 3D (IFC / Viewer) กับแปลน 2D (DXF)

### Phase 2: Vendor Package Contract (Git-Native)
ล็อกโครงสร้างมาตรฐานขั้นต่ำสำหรับแพ็กเกจสินค้าแบบ **1 Repo = 1 ซีรีส์สินค้า (หลายรุ่น)** เพื่อให้ผู้ผลิตอัปเดตผ่าน Git Public Repo ฟรี:
- [ ] กำหนดสเปค **`package.yaml`** (ชื่อองค์กร, ชื่อซีรีส์, เวอร์ชัน, mapping ระหว่างรุ่น ↔ `components.debim` ↔ `.glb` ↔ `dxf_block` ↔ `spec.yaml` ↔ `prices.yaml`)
- [ ] เพิ่ม optional top-level key **`packages:`** ใน `ProjectManifest` (ต่อยอดจาก `SpecRegistryClient` ใน `src/debim/spec/registry.py`) ให้ตัว Resolver แตกข้อมูลเข้า memory ก่อนส่งเข้า Compiler
- [ ] รองรับไฟล์ **`debim.lock`** (ล็อกเวอร์ชัน + hash) เพื่อความ Deterministic เมื่อผู้ผลิตอัปเดตราคารายปี

```yaml
# ตัวอย่างการใช้งานฝั่งวิศวกร/สถาปนิก (ไม่กี่บรรทัด)
packages:
  - "ac-corp/split-type:2026.1"

elements:
  - class: ComponentInstance
    component: "ac-corp/split-type/MSY-18000"
    tag: "AC-LIVING"
    placement: { grid: ["2", "B"], storey: "FL1" }
```

### Phase 3: Clean Raw Data Exports (QTO & Spec)
- [ ] ยืนยันให้ `debim qto` ส่งออก JSON/CSV พร้อม `package`, `component`, `sku`/`model`, และ `unit_price_ref` เพื่อให้ผู้ใช้เอาไปสร้าง BOQ ของตัวเองได้ง่าย
- [ ] เพิ่ม/ปรับปรุงคำสั่งส่งออกสเปคแบบ **deduplicated raw text / Markdown / JSON** เฉพาะสินค้าและวัสดุที่ถูกใช้จริงในโมเดล

### Phase 4: `debim-vendor-template` (GitHub Template Repo)
สร้าง GitHub Template Repository แยกต่างหาก เพื่อให้ผู้ผลิตกด **"Use this template"** แล้วให้ AI ของวิศวกรผู้ผลิตจัดการข้อมูลจาก PDF/Excel ได้ทันที:
```text
debim-vendor-template/
├── AGENTS.md                   # คู่มือ step-by-step สำหรับ AI ของผู้ผลิต (หน่วย, tag, validate loop)
├── README.md                   # คู่มือ 1 หน้า + ตัวอย่าง Prompt สำหรับวิศวกร
├── package.yaml                # metadata บริษัท, ซีรีส์สินค้า, เวอร์ชัน
├── components.debim            # ตัวอย่างสินค้า 2–3 รุ่นที่ validate ผ่านจริง
├── spec.yaml                   # ตัวอย่างสเปควิศวกรรม
├── prices.yaml                 # ตัวอย่าง Unit Price ประจำปี
├── models/sample.glb           # ตัวอย่าง 3D asset น้ำหนักเบา
├── dxf/sample_blocks.dxf       # ตัวอย่าง 2D CAD block
└── .github/workflows/
    └── validate.yml            # CI ฟรี: ตรวจ schema + ตรวจขนาดไฟล์ทุกครั้งที่ push
```

---

## Non-Goals (ตั้งใจไม่ทำใน `v2.3.0`)

- ไม่สร้างระบบจัดหน้าเล่มสเปค Word/PDF แบบตายตัว
- ไม่สร้างหรือบังคับเทมเพลต Excel BOQ เฉพาะองค์กร
- ไม่บังคับโฮสติ้งกลาง — แพ็กเกจเก็บไว้บน Git repository มาตรฐานได้โดยตรง

---

## เกณฑ์เสร็จสิ้นของ `v2.3.0` (Definition of Done)

1. `debim` คอมไพล์โปรเจกต์ตัวอย่างที่ใช้ `packages:` + `ComponentInstance` ออกเป็น **IFC4**, **3D HTML (`.glb`)**, และ **2D DXF (`dxf_block`)** ได้ครบและผ่านการตรวจสอบ
2. `debim qto` และ Spec export ส่งออกข้อมูลสะอาดพร้อมนำไปต่อยอดเป็น BOQ และเล่มสเปคเอง
3. `debim-vendor-template` พร้อมใช้งานจริงบน GitHub พร้อม `AGENTS.md` และ GitHub Actions CI ที่รันผ่านสีเขียว
4. โปรเจกต์เดิมทั้งหมดใน `tests/` และ `examples/` ยังคงผ่านโดยไม่ต้องแก้ไฟล์เดิม
