# deBIM 2D DXF & Multimodal CAD QA Benchmark (370 IFC Corpus)

Ready-to-publish **Kaggle Dataset Card** generated automatically by [`scripts/package_kaggle_dataset.py`](../../scripts/package_kaggle_dataset.py).

## Verified Benchmark Results (`main @ 174387f`)
- **Corpus:** `370` license-clean IFC files (`04_opensourceBIM_IFC_files/` `CC BY-ND 4.0` removed)
- **Pipeline:** `363 / 370` imported to `.debim` → `354 / 363` exported to ISO-layered DXF (**`2,124` sheets**) → **`354 / 354` (100%)** rendered to PNG via headless Linux `cadcraft-cli`
- **CAD Sanity:** **`0` Layer 0 violations**, **`0` DXF audit errors**
- **`full_building` Union Tag Parity:** median **`77.42%`**

### Verified BEFORE → AFTER Improvement (`gemini-decision-2`, `n = 2,124` sheets)
| Metric | BEFORE (`GX_*/GY_*`, `ACI 8`) | AFTER (`X1/Y1` + compact + stagger + `ACI 9`) | Delta |
|---|---:|---:|---:|
| `PASS` verdicts (all sheets) | 375 (17.7%) | **567 (26.7%)** | **+192 (+51.2%)** |
| `MAJOR_FIX` verdicts (all sheets) | 121 | **58** | **-63 (-52.1%)** |
| `full_building` `legibility` (0–4) | 1.337 | **2.539** | **+1.202 (+90.0%)** |
| `full_building` `p_text_overlap >= 0.5` | 161 / 198 (81.3%) | **64 / 198 (32.3%)** | **-97 (-60.2%)** |
| `A-101` `PASS` count | 18 | **140** | **+122** |
| `S-101` `PASS` count | 0 | **20** | **+20** |
| `S-102` `PASS` count | 5 | **27** | **+22** |

## Usage
```bash
python scripts/package_kaggle_dataset.py \
    --dataset-dir path/to/debim_dxf_371_dataset \
    --eval-dir path/to/debim_dxf_371_eval/evals/gemini-decision-2 \
    --dataset-id pridatakon/debim-dxf-370-benchmark
```
