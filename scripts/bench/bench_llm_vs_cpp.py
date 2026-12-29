#!/usr/bin/env python3
"""Compatibility shim forwarding to the standalone xullm repository's bench_vs_cpp.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[1])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from companion_repos import xullm_source_root


def _load_target():
    xullm_scripts = xullm_source_root() / "scripts"
    target = xullm_scripts / "bench_vs_cpp.py"
    if not target.is_file():
        raise FileNotFoundError(
            f"Missing standalone xullm checkout at {xullm_scripts.parent}; "
            "clone https://github.com/xu-language/xullm as a sibling directory or set XU_XULLM_ROOT"
        )
    if str(xullm_scripts) not in sys.path:
        sys.path.insert(0, str(xullm_scripts))
    spec = importlib.util.spec_from_file_location("xullm_bench_vs_cpp", target)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    _load_target().main()


if __name__ == "__main__":
    main()
