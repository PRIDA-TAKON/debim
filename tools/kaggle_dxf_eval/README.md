# Kaggle 2D DXF Benchmark & Multi-Model Evaluation Templates

Split into **1 immutable base dataset notebook** + **1 evaluator notebook per model**, all sharing the exact same schema (`models.csv`, `sheets.csv`, `layout_decisions.csv`, `sheet_rubric.csv`, `raw_responses.jsonl`).

## Notebooks
| Notebook | Purpose |
|---|---|
| `00_base_batch_371_ifc.ipynb` | Converts 371 `.ifc` → `.debim` → default DXF → union tag parity → Linux `cadcraft-cli` PNG |
| `01_eval_gemini_decision_2.ipynb` | Evaluates base dataset with `gemini-decision-2` (Google Decisions API, zero output tokens) |
| `02_eval_gemini_decision_1.ipynb` | Head-to-head baseline using `gemini-decision-1` with identical rubric |
| `03_eval_template_custom_model.ipynb` | Template to plug in any local VLM (e.g. Qwen2.5-VL / Gemma 3) or API model |

## Scripts Used
- [`scripts/kaggle_dxf_batch.py`](../../scripts/kaggle_dxf_batch.py)
- [`scripts/kaggle_dxf_eval_decisions.py`](../../scripts/kaggle_dxf_eval_decisions.py)

## Quick Local Dry Run
```bash
python scripts/kaggle_dxf_batch.py --help
python scripts/kaggle_dxf_eval_decisions.py --help
```

## Linux `cadcraft-cli`
Download the Linux x86_64 archive (`.tar.gz`, `.deb`, or `.AppImage`) from [CADCraft GitHub Releases](https://github.com/storytold/cadcraft/releases) (or mount it as a Kaggle Dataset) and pass `--cadcraft-bin /path/to/cadcraft-cli`.
