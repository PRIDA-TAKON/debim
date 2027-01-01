# Company Template Profiles (`en` vs `th`)

Both profiles run on the **exact same `../project.debim`** (identical deterministic raw quantities), demonstrating how different companies swap their own **specs**, **prices**, and **formulas** without modifying the BIM model or engine code.

| Profile | Language | Currency | Waste (Conc/FW/Rebar) | Factor F | FX (`USD->THB`) | Assemblies |
|---|---|---|---|---|---|---|
| `en/` | English | `THB` | 5% / 5% / 10% | `auto` (CGD v480) | `34.50` | Wall mix, Screed mix, DB12 bar->kg, HVAC USD->THB |
| `th/` | Thai | `THB` | 3% / 3% / 7% | `1.2500` (fixed) | `35.00` | Wall mix (Company B), DB12 bar->kg |

## Run Either Profile

```bash
# Company A — English (THB)
debim boq -m examples/custom_house_10x20/project.debim \
  --formulas examples/custom_house_10x20/profiles/en/formulas.yaml \
  -p examples/custom_house_10x20/profiles/en/prices.yaml \
  -s examples/custom_house_10x20/profiles/en/specs.yaml \
  -o examples/custom_house_10x20/output

# Company B — Thai (THB)
debim boq -m examples/custom_house_10x20/project.debim \
  --formulas examples/custom_house_10x20/profiles/th/formulas.yaml \
  -p examples/custom_house_10x20/profiles/th/prices.yaml \
  -s examples/custom_house_10x20/profiles/th/specs.yaml \
  -o examples/custom_house_10x20/output_th
```
