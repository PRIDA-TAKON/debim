#!/usr/bin/env bash
# VM development environment setup for debim (debim-rs + Python DXF audit + CADCraft CLI).
# Usage: bash scripts/setup_vm.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
echo "==> Setting up debim VM environment in: ${REPO_ROOT}"

# 1. System packages: Thai TTF fonts for CADCraft/DXF rendering & build prerequisites
if command -v apt-get >/dev/null 2>&1; then
  echo "==> Installing Thai fonts and build tools..."
  sudo apt-get update -qq
  sudo apt-get install -y -qq fonts-thai-tlwg fonts-noto-core pkg-config libssl-dev >/dev/null || true
fi

# 2. Python DXF verification dependencies
if command -v python3 >/dev/null 2>&1; then
  echo "==> Installing Python DXF verification tools (ezdxf, Pillow)..."
  python3 -m pip install -q --upgrade ezdxf pillow
fi

# 3. Build debim-cli (Rust micro-core)
if command -v cargo >/dev/null 2>&1; then
  echo "==> Checking debim-rs workspace..."
  (cd "${REPO_ROOT}/debim-rs" && cargo build -p debim-cli --release)
else
  echo "WARNING: cargo not found. Install Rust toolchain via https://rustup.rs" >&2
fi

# 4. Install headless CADCraft CLI (https://github.com/storytold/cadcraft)
if command -v cadcraft-cli >/dev/null 2>&1 || command -v cadcraft-cli.exe >/dev/null 2>&1; then
  echo "==> cadcraft-cli already installed: $(command -v cadcraft-cli || command -v cadcraft-cli.exe)"
elif command -v cargo >/dev/null 2>&1; then
  echo "==> Installing cadcraft-cli from https://github.com/storytold/cadcraft ..."
  cargo install --git https://github.com/storytold/cadcraft --locked cadcraft-cli \
    || echo "WARNING: cargo install cadcraft-cli failed; download a release binary from https://github.com/storytold/cadcraft/releases" >&2
else
  echo "WARNING: Skipping cadcraft-cli install (cargo not available)." >&2
fi

echo "==> Done! Verify with:"
echo "    debim-rs/target/release/debim --help"
echo "    python3 scripts/verify_dxf.py --help"
echo "    cadcraft-cli --help   # (if installed)"
