"""The floor plan and service rules, for any node or launch file.

    from hotel_layout import ROOT, layout, service
    layout()["rooms"][103]["stop"]     # {"x": ..., "y": ..., "yaw": ...}
    service()["rules"]["pickup_timeout_s"]

The numbers live in config/ and the geometry in tools/layout.py; this package only finds them. Set HOTEL_ROOT if
the packages are installed somewhere outside the repository.
"""
import importlib.util
import os
from functools import lru_cache
from pathlib import Path

import yaml

_MARK = Path("config") / "hotel_layout.yaml"


def _find_root():
    if os.environ.get("HOTEL_ROOT"):
        starts = [Path(os.environ["HOTEL_ROOT"])]
    else:
        starts = [Path(p) for p in os.environ.get("AMENT_PREFIX_PATH", "").split(os.pathsep) if p]
        starts += [Path(__file__).resolve(), Path(__file__).absolute()]
    for start in starts:
        for folder in (start, *start.parents):
            if (folder / _MARK).exists():
                return folder
    raise FileNotFoundError(f"could not find {_MARK}; set HOTEL_ROOT to the repository folder")


ROOT = _find_root()

_spec = importlib.util.spec_from_file_location("hotel_layout._tool", ROOT / "tools" / "layout.py")
_tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_tool)

load, derive = _tool.load, _tool.derive


@lru_cache(maxsize=1)
def config():
    """config/hotel_layout.yaml as written."""
    return load()


@lru_cache(maxsize=1)
def layout():
    """Every derived position: rooms, dock, walls, solids, keepouts, robot."""
    return derive(config())


@lru_cache(maxsize=1)
def service():
    """config/service.yaml: names, rules and the menu."""
    return yaml.safe_load((ROOT / "config" / "service.yaml").read_text())
