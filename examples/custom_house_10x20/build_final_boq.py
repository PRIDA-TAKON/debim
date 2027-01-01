#!/usr/bin/env python3
"""
Final BOQ & Specification Book Builder for examples/custom_house_10x20.

Thin wrapper around `debim.final_boq.generate_final_boq`.
Equivalent CLI command:
  debim boq -m project.debim --formulas formulas.yaml -p prices.yaml -s specs.yaml -o output
"""

from pathlib import Path
from debim.final_boq import generate_final_boq

HERE = Path(__file__).resolve().parent


def main() -> None:
    result = generate_final_boq(
        manifest_path=HERE / "project.debim",
        formulas_path=HERE / "formulas.yaml",
        prices_path=HERE / "prices.yaml",
        specs_path=HERE / "specs.yaml",
        out_dir=HERE / "output",
    )
    print("=== FINAL BOQ & SPEC GENERATED ===")
    print(f"Elements accounted : {result.meta['accounted_elements']}/{result.meta['total_qto_elements']} (unmatched: {len(result.meta['unmatched_tags'])})")
    print(f"In-scope line items: {len(result.in_scope_rows)} | Out-of-scope items: {len(result.out_of_scope_rows)}")
    print(f"Direct Cost        : {result.direct_cost:,.2f} THB")
    print(f"Factor F           : {result.factor_f:.4f}")
    gfa_str = f" ({result.grand_total / result.gfa_m2:,.2f} THB/m² over {result.gfa_m2:.2f} m²)" if result.gfa_m2 > 0 else ""
    print(f"Grand Total        : {result.grand_total:,.2f} THB{gfa_str}")
    print("Outputs written    :")
    for fp in result.output_files:
        print(f"  - {fp}")


if __name__ == "__main__":
    main()
