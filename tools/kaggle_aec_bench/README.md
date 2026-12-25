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
