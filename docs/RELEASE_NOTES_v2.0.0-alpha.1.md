# Release Notes: debim v2.0.0-alpha.1 (Rust Micro-Core & Pluggable Extension Ecosystem)

> **Release Tag:** `v2.0.0-alpha.1`  
> **Release Date:** 2026-11-30  
> **Architecture:** Rust Micro-Core Engine + Multi-Language IPC Extensions (RFC 0002)

---

## 🚀 Highlights & Breakthroughs

### 1. ⚡ ~600x Faster Startup & Sub-Millisecond Execution
- ยกเครื่องแกนกลางหลัก (Core Engine) สู่ภาษา **Rust (100% Native Machine Code)**
- **Startup Latency:** ลดลงจาก **8,540 ms (Python CLI เดิม)** เหลือเพียง **14.2 ms** (เฉลี่ย 10 รอบบน Windows)
- **Core Processing Speed:**
  - `debim validate`: **0.59 ms**
  - `debim qto`: **2.97 ms**
  - `debim boq`: **0.45 ms**
  - `debim audit`: **1.35 ms**
  - `debim compile` (Native): **1.96 ms**

### 2. 📦 126x Smaller Binary Footprint
- ลดขนาดไฟล์รันเดี่ยว (Standalone Executable) จาก **~199 MB (PyInstaller bundle)** เหลือเพียง **1.57 MB** (`debim.exe`)
- ขนาดไฟล์บีบอัดสำหรับดาวน์โหลด (`.zip`) เพียง **715 KB**

### 3. 🔌 Multi-Language Extension Ecosystem & IPC Bridge
- สถาปัตยกรรมแยกส่วนตาม [RFC 0002](file:///C:/Users/takon/OneDrive/Desktop/da/project-debim/43-debim/rfcs/0002-debim-cli-next-rust-core-and-extension-ecosystem.md)
- รองรับการเชื่อมต่อกับส่วนขยายภายนอก (Python, C++, WASM) ผ่าน **JSON Intermediate Representation (IR)** ทาง `STDIN`
- คำสั่งจัดการปลั๊กอินในตัว:
  ```bash
  debim ext list
  debim ext install <repo-url>
  debim ext link <path>
  ```
- มีส่วนขยายทางการ **`debim-ext-ifc`** ขับเคลื่อนด้วย `ifcopenshell 0.8.5` สำหรับงานคอมไพล์และแปลงโมเดล ISO 19650 IFC4

---

## 🛠️ Included Core Commands

| คำสั่ง | ความสามารถ | ความเร็วประมวลผล |
|---|---|---|
| `debim validate -m <file>` | ตรวจสอบความสมบูรณ์ของไวยากรณ์และ Schema | **0.59 ms** |
| `debim qto -m <file>` | ถอดปริมาณงานคอนกรีต ไม้แบบ เหล็กเสริม | **2.97 ms** |
| `debim boq -m <file>` | คำนวณราคาวัสดุ ค่าแรง และ Factor F (พรบ. ว480) | **0.45 ms** |
| `debim audit -m <file>` | ตรวจเสาลอย (Floating column), Clash, และกฎหมายอาคาร | **1.35 ms** |
| `debim compile -m <file>` | คอมไพล์โมเดลเป็น ISO 19650 IFC4 แบบ Zero-Dep | **1.96 ms** |
| `debim ir -m <file>` | ส่งออก Intermediate Representation ในรูปแบบ JSON | **1.10 ms** |
| `debim ext <subcommand>` | จัดการส่วนขยาย (List / Install / Link) | Instant |

---

## 📥 Artifacts & Checksums

| ไฟล์ดาวน์โหลด | ขนาด | SHA256 Checksum |
|---|---|---|
| `debim-v2.0.0-alpha.1-windows-x64.zip` | 715 KB | ตรวจสอบได้จากไฟล์ `.sha256` |
