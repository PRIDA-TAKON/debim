"""
Hybrid Rust-Python bridge for debim CLI.

Locates the bundled static Rust binary (`debim/_bin/debim[.exe]`) and dispatches
supported high-performance commands (`validate`, `audit`, `qto`, `boq`, `ir`,
`compile`, `ext`) directly to the Rust micro-core, while seamlessly falling back
to the Python engine for Python-only commands (`mcp`, `viewer`, `cad2d`, etc.)
or unsupported flags.

Environment overrides:
- DEBIM_ENGINE=rust   : force Rust execution
- DEBIM_ENGINE=python : force Python execution
- DEBIM_RUST_BIN      : explicit path to the debim Rust binary
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Tuple

_BIN_NAME = "debim.exe" if sys.platform == "win32" else "debim"

# Allowed flags per subcommand for safe Rust dispatch.
# If the user passes a Python-only flag, we fall back to Python automatically.
_RUST_SUPPORTED_FLAGS = {
    "init": {"-t", "--template", "--force"},
    "schema": {"-f", "--format"},
    "validate": {"-m", "--manifest", "-f", "--format", "--strict"},
    "audit": {"-m", "--manifest", "-r", "--rules"},
    "physics": {
        "-m", "--manifest",
        "-f", "--format",
        "--tol",
        "--ground-z",
        "--anchors",
        "--allow-lateral",
        "--no-allow-lateral",
    },
    "space-to-walls": {
        "-m", "--manifest",
        "-o", "--output",
        "--ext-thickness",
        "--int-thickness",
        "--auto-doors",
        "--with-stairs",
        "-f", "--format",
    },
    "frame": {
        "-m", "--manifest",
        "-o", "--output",
        "--target",
        "--floor-mode",
        "--roof-mode",
        "--spacing",
        "--spokes",
        "--ring-step",
        "-f", "--format",
    },
    "mcp": set(),
    "dxf-read": {"-i", "--input", "-f", "--format", "-o", "--output"},
    "qto": {"-m", "--manifest", "-f", "--format", "--formulas"},
    "boq": {"-m", "--manifest", "-p", "--prices", "--factor-f", "-o", "--output"},
    "ir": {"-m", "--manifest", "-o", "--output", "--pretty"},
    "compile": {"-m", "--manifest", "-o", "--output", "-b", "--backend", "--strict"},
    "diff": {"-p", "--prices", "-f", "--format"},
    "calc": {"-m", "--manifest", "-c", "--config", "-f", "--format", "-o", "--output"},
    "spec": {"compile", "-m", "--manifest", "--map", "-o", "--output"},
    "dxf": {
        "-m", "--manifest",
        "-o", "--output",
        "-s", "--storey",
        "--sheet",
        "--units",
        "--font",
        "--font-family",
        "--scale",
        "--no-hatch",
        "--no-dims",
        "--arch-only",
        "--blocks-dir",
        "--grid-ext-mm",
        "--dim-offset-1-mm",
        "--dim-offset-2-mm",
        "--arch-bg",
        "--strict",
    },
    "view": {"-m", "--manifest", "-o", "--output"},
    "import": {"-i", "--input", "-o", "--output"},
    "ext": {"list", "install", "link", "uninstall"},
}


def find_rust_binary() -> Optional[Path]:
    """Locate the Rust `debim` binary (env override -> bundled -> local dev build)."""
    env_bin = os.environ.get("DEBIM_RUST_BIN")
    if env_bin:
        p = Path(env_bin)
        if p.is_file():
            return p

    bundled = Path(__file__).resolve().parent / "_bin" / _BIN_NAME
    if bundled.is_file():
        return bundled

    # Dev checkout fallback: <repo>/debim-rs/target/release/debim[.exe]
    repo_root = Path(__file__).resolve().parents[2]
    dev_bin = repo_root / "debim-rs" / "target" / "release" / _BIN_NAME
    if dev_bin.is_file():
        return dev_bin

    return None


def _normalize_rust_args(raw_args: List[str]) -> Optional[List[str]]:
    """
    Validate and normalize CLI args for Rust `debim-cli`.
    Returns normalized args list if safe to run in Rust, or None to fall back to Python.
    """
    if not raw_args:
        return None

    subcmd = raw_args[0]
    if subcmd not in _RUST_SUPPORTED_FLAGS:
        return None

    rest = raw_args[1:]
    if any(a in ("-h", "--help") for a in rest):
        return None

    if subcmd == "ext":
        return raw_args

    allowed_flags = _RUST_SUPPORTED_FLAGS[subcmd]
    normalized: List[str] = [subcmd]
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok.startswith("-"):
            flag_name = tok.split("=", 1)[0]
            if flag_name not in allowed_flags:
                # Unknown / Python-only flag -> fall back to Python
                return None
            normalized.append(tok)
            if "=" not in tok and flag_name not in (
                "--pretty",
                "--strict",
                "--force",
                "--no-hatch",
                "--no-dims",
                "--arch-only",
                "--allow-lateral",
                "--no-allow-lateral",
                "--auto-doors",
                "--with-stairs",
            ):
                if i + 1 < len(rest):
                    normalized.append(rest[i + 1])
                    i += 2
                    continue
            i += 1
        else:
            # Allow a single positional manifest path (e.g. `debim validate house.debim`)
            if "-m" not in normalized and "--manifest" not in normalized:
                normalized.extend(["-m", tok])
                i += 1
            else:
                return None

    return normalized


def try_dispatch_rust(raw_args: List[str]) -> Optional[int]:
    """
    Attempt to execute `raw_args` using the bundled Rust binary.
    Returns the process exit code if executed, or None if Python should handle it.
    """
    engine = os.environ.get("DEBIM_ENGINE", "auto").strip().lower()
    if engine == "python":
        return None

    rust_bin = find_rust_binary()
    if rust_bin is None:
        return None

    if engine == "rust":
        cmd = [str(rust_bin), *raw_args]
    else:
        normalized = _normalize_rust_args(raw_args)
        if normalized is None:
            return None
        cmd = [str(rust_bin), *normalized]

    # Ensure executable bit on POSIX if extracted without +x
    if sys.platform != "win32" and not os.access(rust_bin, os.X_OK):
        try:
            rust_bin.chmod(rust_bin.stat().st_mode | 0o111)
        except OSError:
            return None

    proc = subprocess.run(cmd)
    return proc.returncode


def main_rust() -> None:
    """Direct entrypoint for `debim-rs` script (always runs the bundled Rust binary)."""
    rust_bin = find_rust_binary()
    if rust_bin is None:
        sys.stderr.write(
            "debim-rs binary not found in this installation. "
            "Install a platform wheel from PyPI or set DEBIM_RUST_BIN.\n"
        )
        sys.exit(1)

    if sys.platform != "win32" and not os.access(rust_bin, os.X_OK):
        try:
            rust_bin.chmod(rust_bin.stat().st_mode | 0o111)
        except OSError:
            pass

    proc = subprocess.run([str(rust_bin), *sys.argv[1:]])
    sys.exit(proc.returncode)
