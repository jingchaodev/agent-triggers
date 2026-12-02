"""Collection tooling. Importing this package makes the reference runtime importable from a repo checkout."""
import sys
from pathlib import Path

_RUNTIME = str(Path(__file__).resolve().parents[1] / "runtime")
if _RUNTIME not in sys.path:
    sys.path.insert(0, _RUNTIME)
