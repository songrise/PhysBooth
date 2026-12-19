"""Location of the separate static site checkout used by SDK exporters."""
import os
from pathlib import Path

SDK_ROOT = Path(__file__).resolve().parents[1]
SITE = Path(os.environ.get("PHYSBOOTH_WEBSITE", SDK_ROOT.parent / "PhysBooth-website")).expanduser().resolve()
