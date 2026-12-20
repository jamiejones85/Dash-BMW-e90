"""Shared conftest: tools in tools/ are flat scripts without __init__.py
(this is intentional: they are used both as CLIs and as libraries via
`python3 script.py` / `from script import func`). To make them importable
in tests without reinstalling a package, add the needed directories to
sys.path here once for the entire pytest session.
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

for sub in ("tools/re", "tools/check_firmware", "tools/patcher"):
    p = str(REPO_ROOT / sub)
    if p not in sys.path:
        sys.path.insert(0, p)
