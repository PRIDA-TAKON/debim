# deBIM-AEC-Bench — 4-Layer Text-to-Construction-DXF Benchmark

Extends [`pridatakon/debim-qto-anti-hallucination-benchmark`](https://www.kaggle.com/datasets/pridatakon/debim-qto-anti-hallucination-benchmark) (100 TH/EN construction prompts + ground-truth QTO) into a **4-layer end-to-end Text-to-Construction-DXF benchmark** on Kaggle.

## 4-Layer Verification Pipeline

| Layer | Weight | Check | Pass Criteria |
|---|---:|---|---|
| **L1** | 20% | `debim validate -f json` + `debim physics -f json` | `valid == true` AND `physics.valid == true` (no floating elements) |
| **L2** | 35% | `debim qto -f json` vs ground truth | Every ground-truth metric within `--qto-tol` (default `2%`) |
| **L3** | 25% | DXF export (`overflow: auto_fit`) + `verify_dxf.py --strict-layers` | `>=1` sheet generated, `0` Layer `"0"` violations, `0` audit errors |
| **L4** | 20% | Linux `cadcraft-cli` PNG + `gemini-decision-2` (Decisions API) | Majority/50%+ sheets rated `PASS` |

*(If Layer 4 is skipped via `--skip-layer4`, composite score weights renormalize across L1–L3.)*

## Verified Benchmark Results (`gemini-3.5-flash-lite` + `gemini-decision-2`, `n = 200`)

Evaluated across `building_qto_benchmark_100_bilingual.csv` (**100 TH + 100 EN = 200 paired cases**, **`1,134` DXF/PNG sheets**, `0` Layer `"0"` violations, `0` audit errors, ~67 min on Kaggle):

| Metric | Overall (`n=200`) | TH (`n=100`) | EN (`n=100`) |
|---|---:|---:|---:|
| **`mean_aec_bench_score`** | **`82.33 / 100`** | **82.64** | 82.01 |
| `has_debim_rate` | **94.5%** | **98.0%** | 91.0% |
| **L1** (`validate` + `physics`) | **94.0%** | **97.0%** | 91.0% |
| **L2** (`qto` ≤ 2% tol) | **83.0%** | 78.0% | **88.0%** |
| **L2** `mean_qto_mape_pct` | 10.93% | 19.89% | **1.27%** |
| **L3** (DXF + `--strict-layers`) | **94.5%** | **98.0%** | 91.0% |
| **L4** (`gemini-decision-2` ≥50% PASS) | **37.5%** | **62.0%** | 13.0% |
| **`all_4_layers_pass_rate`** | **31.0%** | **49.0%** | 13.0% |

**Decisions API Verdicts (`1,134` sheets, 100% PNG rendered OK):** `PASS: 427 (37.7%)` · `MINOR_FIX: 309 (27.2%)` · `FAIL: 389 (34.3%)` · `MAJOR_FIX: 9 (0.8%)`

### Breakdown by Building Category (40 cases each: 20 TH + 20 EN)

| Category | Score | L1 | L2 (MAPE) | L3 | L4 | All 4 |
|---|---:|---:|---:|---:|---:|---:|
| **Single-Storey House** | **91.43** | 100.0% | **100.0% (0.00%)** | 100.0% | 32.5% | 32.5% |
| **Small Office Building** | **85.13** | 95.0% | 90.0% (0.37%) | 95.0% | 40.0% | 40.0% |
| **Garage with Workshop** | **84.59** | 92.5% | 92.5% (0.01%) | 92.5% | 35.0% | 35.0% |
| **Warehouse Facility** | **82.28** | 90.0% | 90.0% (0.01%) | 90.0% | 42.5% | 42.5% |
| **Two-Storey House** | **68.21** | 92.5% | **42.5% (53.95%)** | 95.0% | 37.5% | 5.0% |

## Files
- [`scripts/kaggle_aec_bench.py`](../../scripts/kaggle_aec_bench.py) — Standalone 4-layer CLI runner
- [`00_debim_aec_bench_runner.ipynb`](00_debim_aec_bench_runner.ipynb) — Turnkey Kaggle notebook (auto-installs Rust `_core`, Linux `cadcraft-cli`, and `google-genai>=3.2.0`)
- [`tests/test_kaggle_aec_bench.py`](../../tests/test_kaggle_aec_bench.py) — Unit & smoke tests

## Quick CLI Usage
```bash
# Dry-run schema check
python scripts/kaggle_aec_bench.py \
    --dataset-dir path/to/debim-qto-anti-hallucination-benchmark \
    --output-dir out/aec_bench \
    --run-id my_model \
    --dry-run

# Evaluate pre-generated .debim manifests from any LLM/SLM
python scripts/kaggle_aec_bench.py \
    --dataset-dir path/to/debim-qto-anti-hallucination-benchmark \
    --predictions-dir path/to/preds \
    --output-dir out/aec_bench \
    --run-id qwen25_coder_14b \
    --cadcraft-bin /path/to/cadcraft-cli
```

## Outputs (`<output_dir>/runs/<run_id>/`)
- `cases_eval.csv` — per-case L1–L4 metrics & composite `aec_bench_score` (`0–100`)
- `sheets_eval.csv` — per-sheet DXF verification + `gemini-decision-2` rubric scores & defect probabilities
- `summary.json` — leaderboard aggregate (Overall, TH vs EN, by category, verdict distribution)
- `artifacts/<case_id>/` — `model.debim`, `validate.json`, `physics.json`, `qto.json`, `verify_report.json`, `dxf/*.dxf`, `png/*.png`
