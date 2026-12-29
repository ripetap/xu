#!/usr/bin/env python3
"""Compatibility shim forwarding to the standalone xullm repository's test_xullm.py."""

from __future__ import annotations

import sys
from pathlib import Path

from companion_repos import xullm_source_root


def _load_xullm_tests():
    xullm_scripts = xullm_source_root() / "scripts"
    target = xullm_scripts / "test_xullm.py"
    if not target.is_file():
        raise FileNotFoundError(
            f"Missing standalone xullm checkout at {xullm_scripts.parent}; "
            "clone https://github.com/xu-language/xullm as a sibling directory or set XU_XULLM_ROOT"
        )
    if str(xullm_scripts) not in sys.path:
        sys.path.insert(0, str(xullm_scripts))


_load_xullm_tests()
from test_xullm import *  # noqa: E402, F401, F403
from test_xullm import main  # noqa: E402

if __name__ == "__main__":
    main()
