# RFC 0002: debim-next — High-Performance Rust Core & Pluggable Multi-Language Extension Ecosystem

- **RFC Number:** 0002
- **Author(s):** debim Core Architecture Team & PRIDA-TAKON
- **Status:** Proposed / Draft
- **Created Date:** 2026-11-30
- **Target Version:** debim CLI v2.0 (debim-next)

---

## 1. บทสรุปย่อ (Summary)

ข้อเสนอนี้กำหนดสถาปัตยกรรมยุคใหม่ของ **debim CLI (v2.0 / debim-next)** โดยปรับเปลี่ยนบทบาทของโปรแกรมออกเป็น 2 ชั้น:
1. **Core Engine (The Micro-Core in Rust):** พัฒนาด้วยภาษา **Rust** เพื่อทำหน้าที่เป็น Headless Engineering SSOT ที่มีขนาดเล็ก (< 20 MB), Startup Time ในระดับมิลลิวินาที (< 10 ms), ปลอดภัยต่อหน่วยความจำ, และประมวลผลเรขาคณิต/QTO ในระดับ Multi-threaded โดยไม่มี GIL Overhead
2. **Pluggable Extension Ecosystem (Decoupled Extensions):** แยกความสามารถเฉพาะทาง (เช่น ตัวแปลง IFC ด้วย `ifcopenshell`, ตัวแปลง 2D ด้วย `ezdxf`, การวิเคราะห์โครงสร้าง FEA, และการจำลองพลังงาน) ออกเป็นส่วนขยายอิสระที่รองรับหลายภาษา (**Python, Native Binary, WebAssembly**)
3. **Decentralized Distribution & Sharing Registry:** วางระบบการแชร์, ค้นหา, และติดตั้งส่วนขยายจากนักพัฒนาภายนอก (Community Extensions) ผ่านคำสั่ง `debim ext install` ในลักษณะคล้าย GitHub CLI / Homebrew

---

## 2. แรงจูงใจและปัญหาที่พบ (Motivation)

### 2.1 ปัญหาของ debim CLI (Python Monolith เดิม)
* **Startup Latency สูง (2 – 8 วินาที):** ปัจจุบันการ Import โมดูลวิทยาศาสตร์ (`pydantic`, `numpy`, `scipy`, `shapely`, `ezdxf`) ตั้งแต่เริ่มต้น ทำให้คำสั่งเล็กๆ อย่าง `debim --help` หรือ `debim validate` กินเวลาหลายวินาที ส่งผลกระทบอย่างรุนแรงต่อความเร็วของ AI Copilot ในการเรียก Tool Calling ซ้ำๆ
* **ขนาด Binary หนักเกินไป (~199 MB):** การแพ็ก CPython Runtime และ DLLs ด้วย PyInstaller มีขนาดใหญ่มาก ทำให้ยากต่อการนำไปใช้งานใน CI/CD, Container, และ Edge Environments
* **Coupling สูง:** ฟีเจอร์เฉพาะทางทั้งหมดถูกมัดรวมไว้ในแพ็กเกจเดียว ทำให้เมื่อผู้ใช้ต้องการเพียงแค่ฟังก์ชันคำนวณราคา (BOQ) กลับต้องติดตั้งไลบรารีแปลงไฟล์ IFC หรือ 3D Mesh ขนาดใหญ่ไปด้วย

### 2.2 โอกาสของการแยก Core และ Extension
* คำสั่งหลัก 85% ของการออกแบบอาคาร (`validate`, `qto`, `cost`, `audit`, `diff`) เป็นงาน **Pure Math + Polygon Geometry + JSON/YAML Parsing** ซึ่ง Rust ทำได้เร็วกว่า Python 50-100 เท่า
* งานเฉพาะทาง OpenBIM มีโมดูลแยกอยู่แล้ว การเปิดช่องให้เรียกใช้ไลบรารี Python เฉพาะจุดจะช่วยรักษา Ecosystem ที่มีอยู่ไว้ได้โดยไม่ต้องเขียนล้อเลื่อนใหม่

---

## 3. สถาปัตยกรรมระบบ (Architecture Overview)

```mermaid
flowchart TD
    User["วิศวกร / AI Copilot"] --> CLI["⚡ debim CLI (Rust Micro-Core)"]

    subgraph Core ["Rust Micro-Core (< 20MB, <10ms Startup)"]
        CLI --> Parser["Fast YAML/JSON Lexer & Validator"]
        Parser --> Spatial["Spatial Coordinate & Grid Resolver"]
        Spatial --> QTO["Deterministic QTO Engine (Concrete, Rebar, Formwork)"]
        Spatial --> BOQ["Cost & Pricing Solver (ว480 & Commercial)"]
        Spatial --> NativeSTEP["Minimal IFC4 STEP Exporter (Built-in)"]
        Spatial --> IR["Emit Intermediate Representation (Resolved Manifest JSON)"]
    end

    subgraph IPC ["Extension Dispatcher & IPC"]
        IR -->|JSON via Stdin / Shared Memory| ExtRunner["Extension Runner & Sandbox"]
    end

    subgraph Extensions ["Pluggable Extension Ecosystem"]
        ExtRunner -->|Python Runner (Isolated venv)| ExtIFC["debim-ifc (Python + ifcopenshell)"]
        ExtRunner -->|Python Runner| ExtCAD["debim-ingecad (Python + ezdxf)"]
        ExtRunner -->|Native Subprocess| ExtFEA["debim-fea (C++ / Fortran FEA)"]
        ExtRunner -->|Wasmtime Sandbox| ExtCustom["custom-rule.wasm (Rust/Go WASM)"]
    end
```

### 3.1 การจัดหมวดหมู่ฟีเจอร์ (Built-in vs Extensions)

| ความสามารถ | จัดอยู่ในส่วน | เหตุผล |
|---|---|---|
| **Syntax Validation & Schema Check** | **Core (Rust)** | ต้องเร็วระดับมิลลิวินาที ตรวจสอบได้ทันทีขณะพิมพ์โค้ด |
| **Grid & Spatial Offset Resolution** | **Core (Rust)** | หัวใจของ deBIM ในการคำนวณพิกัด $(X, Y, Z)$ |
| **QTO (ถอดปริมาณงานคอนกรีต/ไม้แบบ/เหล็ก)** | **Core (Rust)** | คณิตศาสตร์ระนาบและปริมาตร (Shoelace + Bounding) |
| **BOQ & Cost Calculation (พรบ.ว480)** | **Core (Rust)** | การจับคู่ราคาและคิด Factor F แบบ Deterministic |
| **Fast Minimal IFC4 Export** | **Core (Rust)** | สร้างไฟล์ `.ifc` พื้นฐานผ่าน STEP writer ในตัว โดยไม่ต้องพึ่งพาไลบรารีภายนอก |
| **Full ISO 19650 IFC4/4.3 (`ifcopenshell`)** | **Extension (`debim-ifc`)** | รองรับ BRep พื้นผิวโค้งขั้นสูง, mvdXML, bSDD |
| **2D Blueprint Drafting (`ezdxf`)** | **Extension (`debim-cad`)** | จัดหน้ากระดาษและเลเยอร์ส่งต่อให้ IngeCAD |
| **Structural Analysis (FEA / OpenSees)** | **Extension (`debim-fea`)** | คำนวณโมเมนต์ดัดและแรงเฉือนเฉพาะทาง |
| **Building Energy Simulation (EnergyPlus)** | **Extension (`debim-energy`)** | คำนวณความร้อนและแสงสว่าง |
| **Urban GIS Ingestion (OSM / GDAL)** | **Extension (`debim-gis`)** | นำเข้าข้อมูลผังเมืองขนาดใหญ่ |

---

## 4. โปรโตคอลการทำงานร่วมกับ Extension (Extension IPC & Protocol)

Core Engine สื่อสารกับ Extension ผ่าน **Standard Unix Philosophy: JSON over Stdin/Stdout**:

```mermaid
sequenceDiagram
    autonumber
    actor User as ผู้ใช้ / AI Copilot
    participant Core as debim (Rust Core)
    participant Ext as debim-ifc (Extension)

    User->>Core: debim ifc project.yaml -o output.ifc
    Core->>Core: 1. Parse YAML & Validate Schema
    Core->>Core: 2. Resolve Grids & Storeys (Spatial Math)
    Core->>Core: 3. Serialize to ResolvedManifest (JSON IR)
    Core->>Ext: 4. Spawn Subprocess & Stream JSON IR via STDIN<br>(Args: -o output.ifc, Env: DEBIM_IR_VERSION=1.0)
    Ext->>Ext: 5. Read STDIN & Compile IFC via ifcopenshell
    Ext-->>Core: 6. Stream Status/Logs to STDERR & Return Exit Code
    Core-->>User: 7. Output Success Report (< 100ms + Ext execution)
```

### 4.1 ข้อมูล Environment Variables ที่ส่งให้ Extension
เมื่อ Core เรียกใช้งาน Extension Process จะมีการตั้งค่าตัวแปรระบบส่งไปด้วย:
* `DEBIM_CLI_VERSION`: เวอร์ชันของ Rust Core (เช่น `2.0.0`)
* `DEBIM_IR_VERSION`: เวอร์ชันของ JSON IR Schema (เช่น `1.0.0`)
* `DEBIM_PROJECT_ROOT`: Absolute Path ของโฟลเดอร์โปรเจกต์ต้นทาง
* `DEBIM_SOURCE_MANIFEST`: Path ของไฟล์ `.debim` หรือ `project.yaml` ต้นฉบับ
* `DEBIM_CACHE_DIR`: ที่เก็บ Cache ชั่วคราว (`~/.debim/cache`)

### 4.2 มาตรฐาน JSON Intermediate Representation (IR Contract)
โครงสร้าง JSON IR ที่ส่งผ่าน `stdin` จะเทียบเท่ากับ `ResolvedManifest` ในสเปกเดิม แต่จัดระเบียบให้เบาและคำนวณง่าย:

```json
{
  "ir_version": "1.0.0",
  "project": {
    "id": "PRJ-HOUSE-01",
    "name": "Modern Residence",
    "crs": "EPSG:32647"
  },
  "spatial": {
    "storeys": [
      { "id": "L1", "name": "Level 1", "elevation": 0.0, "height": 3.5 }
    ],
    "grids": {
      "axes_x": { "A": 0.0, "B": 4.0 },
      "axes_y": { "1": 0.0, "2": 5.0 }
    }
  },
  "materials": [
    { "id": "CONC_240", "name": "Concrete 240 ksc", "unit_cost": 2100.0 }
  ],
  "elements": [
    {
      "id": "COL-L1-A1",
      "class": "IfcColumn",
      "material": "CONC_240",
      "storey": "L1",
      "global_transform": {
        "position": [0.0, 0.0, 0.0],
        "rotation": [0.0, 0.0, 0.0]
      },
      "geometry": {
        "shape": "EXTRUSION",
        "profile": { "type": "RECTANGLE", "x": 0.20, "y": 0.20 },
        "extrusion_vector": [0.0, 0.0, 3.5]
      },
      "qto": {
        "volume_m3": 0.14,
        "formwork_area_m2": 2.80,
        "weight_kg": 336.0
      },
      "properties": {}
    }
  ]
}
```

### 4.3 มาตรฐาน Exit Codes และการจัดการ Error
* **Exit Code `0`:** สำเร็จ (Success)
* **Exit Code `1`:** Validation / User Input Error (ข้อมูลโมเดลไม่ถูกต้อง)
* **Exit Code `2`:** Extension Runtime Missing (เช่น เครื่องไม่มี Python หรือ library ที่ต้องใช้)
* **Exit Code `3`:** Internal Execution / Crash Error

---

## 5. โครงสร้างซอร์สโค้ดภาษา Rust (Cargo Workspace Specification)

เพื่อให้พร้อมสำหรับการพัฒนาทันที โครงสร้างโปรเจกต์ Rust ถูกจัดเป็น **Cargo Workspace**:

```text
debim-rs/
├── Cargo.toml                      # Workspace Root
├── crates/
│   ├── debim-core/                 # [Library] แกนหลัก Pure Engineering Logic
│   │   ├── Cargo.toml
│   │   └── src/
│   │       ├── ast.rs              # AST Structs (Project, Storey, Elements)
│   │       ├── parser.rs           # Fast YAML/JSON Deserializer & Validator
│   │       ├── spatial.rs          # Grid arithmetic, Shoelace, Inset polygons
│   │       ├── qto.rs              # ปริมาตรคอนกรีต, พื้นที่ไม้แบบ, น้ำหนักเหล็ก
│   │       ├── boq.rs              # คำนวณราคาวัสดุ อิง ว480 และ Factor F
│   │       ├── step_writer.rs      # Native Minimal IFC4 STEP Physical File Writer
│   │       └── ir.rs               # JSON IR Serialization
│   │
│   ├── debim-cli/                  # [Binary Executable] ตัวรันคำสั่งหลัก
│   │   ├── Cargo.toml
│   │   └── src/
│   │       ├── main.rs
│   │       ├── args.rs             # CLI Arguments (Clap v4)
│   │       ├── commands/           # validate, qto, boq, diff, ext
│   │       └── extension/          # Discovery, Subprocess Runner, venv/uv manager
│   │
│   └── debim-wasm/                 # [WASM Library] สำหรับเบราว์เซอร์ / IngeTrazo
│       ├── Cargo.toml
│       └── src/lib.rs
```

### รายการ Rust Crates หลักที่ต้องใช้งาน
```toml
[workspace.dependencies]
clap = { version = "4.4", features = ["derive", "env"] } # CLI parsing รวดเร็ว
serde = { version = "1.0", features = ["derive"] }       # Data serialization
serde_yaml = "0.9"                                      # อ่านไฟล์ .debim YAML
serde_json = "1.0"                                      # อ่าน/เขียน JSON IR
rayon = "1.8"                                           # Multi-threading สำหรับ QTO/Spatial
geo = "0.28"                                            # Polygon math & boolean ops
thiserror = "1.0"                                       # Type-safe Error Handling
walkdir = "2.4"                                         # สแกน includes/**/*.yaml
tempfile = "3.9"                                        # สำหรับ IPC ชั่วคราว
```

---

## 6. การแชร์และการแจกจ่าย Extension ในชุมชน (Distribution & Sharing Model)

เพื่อให้ชุมชนสถาปนิกและวิศวกรสามารถพัฒนาและแชร์เครื่องมือของตนเองได้อย่างอิสระ debim-next กำหนดระบบแจกจ่ายไว้ **3 ช่องทาง**:

```mermaid
flowchart LR
    Dev["ผู้พัฒนา Extension"] -->|1. สร้าง Git Repo พร้อม manifest| Repo["GitHub / GitLab Repo"]
    Repo -->|Direct Share| UserA["debim ext install <user>/<repo>"]
    Repo -->|2. ส่ง PR จดทะเบียน| Registry["debim-community/registry"]
    Registry -->|Short Name Share| UserB["debim ext install <name>"]
    Repo -->|3. Local Build / Offline| UserC["debim ext link ./my-plugin"]
```

### 6.1 โครงสร้างไฟล์กำกับส่วนขยาย (`debim-extension.yaml`)
Extension ทุกตัวต้องมีไฟล์ `debim-extension.yaml` อยู่ที่ Root ของ Repository:

```yaml
schema: debim-extension/v1
name: ifc
version: 1.2.0
description: "Professional ISO 19650 IFC4/IFC4.3 compiler powered by ifcopenshell"
author: "debim-openbim-team"
license: MIT
repository: "https://github.com/project-debim/debim-ext-ifc"

commands:
  - name: ifc
    description: "Compile ResolvedManifest into international standard IFC format"
    usage: "debim ifc <manifest> [options]"

runtime:
  type: python                 # รูปแบบ: python | binary | wasm
  entrypoint: "main.py"
  python:
    version: ">=3.10"
    dependencies:
      - "ifcopenshell>=0.7.0"
      - "numpy>=1.24.0"
    # debim Core จะจัดการสร้าง isolated virtualenv ผ่าน uv ให้โดยอัตโนมัติ
    isolated_env: true
```

### 6.2 วิธีการค้นหาและติดตั้ง (CLI User Experience)

#### แบบที่ 1: ติดตั้งตรงจาก GitHub (Decentralized Direct Install)
ใครที่เขียน Extension เสร็จ สามารถส่งลิงก์ให้เพื่อนร่วมงานติดตั้งได้ทันที:
```bash
debim ext install prida/debim-ext-ifc
# หรือระบุ URL เต็ม
debim ext install https://github.com/somchai-eng/debim-fea.git
```

#### แบบที่ 2: ติดตั้งผ่าน Central Community Registry (Verified Extensions)
คล้ายระบบ Homebrew Formula หรือ Krew ของ Kubernetes:
* มี Git Repository ส่วนกลาง (`github.com/project-debim/registry`) เก็บ Metadata สรุปรายชื่อ Extension ที่ผ่านการทดสอบ
* ผู้ใช้งานค้นหาและติดตั้งด้วยชื่อสั้นๆ:
  ```bash
  debim ext search fea
  debim ext install fea
  debim ext update --all
  debim ext list
  ```

#### แบบที่ 3: Local Development Link (สำหรับนักพัฒนา)
สำหรับผู้ที่กำลังทดสอบหรือพัฒนา Extension บนเครื่องตนเอง:
```bash
cd ./my-custom-plugin
debim ext link .
```

### 6.3 การจัดการ Python Dependencies แบบ Zero-Friction (ด้วย `uv`)
ปัญหาใหญ่ที่สุดของปลั๊กอินภาษา Python คือผู้ใช้ทั่วไปติดตั้ง `pip` หรือจัดการ Python Virtual Environment ไม่เป็น
* **แนวทางแก้ไขของ debim-next:** ตัว Rust Core จะพ่วงไลบรารีจัดการ Environment หรือเรียกใช้ **`uv`** (Python package installer ในภาษา Rust) เบื้องหลัง
* เมื่อผู้ใช้สั่ง `debim ext install prida/debim-ext-ifc`
* debim Core จะสร้าง Virtual Environment แยกเฉพาะให้ใน `~/.debim/extensions/ifc/.venv/` และติดตั้ง dependencies อัตโนมัติ โดยที่ผู้ใช้ไม่ต้องเปิด Terminal ไปยุ่งกับ Python เลยแม้แต่น้อย

---

## 7. แผนงานการเปลี่ยนผ่าน (Migration & Roadmap)

1. **Phase 1: Quick-Win Optimization on Python (v1.5)**
   - ปรับปรุง `debim/cli.py` เดิมให้ทำ Lazy Import ทั้งหมด ลดเวลาเปิดคำสั่งพื้นฐานลงทันที
2. **Phase 2: Rust Core Prototype (v2.0-alpha)**
   - เขียน Parser, Grid Resolver, Inset Solver, และ QTO Engine ด้วยภาษา Rust
   - ทดสอบรัน Benchmark เปรียบเทียบกับ `benchmarks/benchmark_scalability.py`
3. **Phase 3: Extension Runner & Python IPC Bridge (v2.0-beta)**
   - แยก `compiler.py` ออกมาเป็น `debim-ext-ifc` ตัวแรก
   - พัฒนาคำสั่ง `debim ext` สำหรับจัดการ Extension
4. **Phase 4: Community Registry Launch (v2.0 GA)**
   - เปิดตัว GitHub Registry สาธารณะ พร้อมคู่มือและ Template ให้ชุมชนสร้างส่วนขยายของตนเอง

---

## 8. สรุปผลลัพธ์ที่คาดหวัง (Expected Impact)

* **ความเร็วของ AI Copilot:** ตอบสนองต่อคำสั่ง CAD/BIM ในเวลาเฉลี่ย < 20 ms
* **ความง่ายในการติดตั้ง:** ผู้ใช้ดาวน์โหลดไฟล์ Binary เดียว ขนาด ~15 MB ใช้งานได้ทันที
* **การขยายตัวของระบบนิเวศ (Ecosystem):** เปิดโอกาสให้นักพัฒนาภายนอกสามารถเพิ่มเครื่องมือวิศวกรรมเฉพาะทาง (ราคา, โครงสร้าง, พลังงาน, กฎหมาย) ได้อย่างอิสระโดยไม่ต้องแตะต้อง Core Codebase ของ debim
