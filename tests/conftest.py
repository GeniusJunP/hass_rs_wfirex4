"""Import the modules without Home Assistant as rs_wfirex4.*, skipping __init__.py."""

import sys
import types
from pathlib import Path

_PACKAGE = types.ModuleType("rs_wfirex4")
_PACKAGE.__path__ = [str(Path(__file__).parent.parent / "custom_components/rs_wfirex4")]
sys.modules["rs_wfirex4"] = _PACKAGE
