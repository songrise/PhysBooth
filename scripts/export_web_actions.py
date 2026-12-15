"""Refresh the static API reference from the local SDK without starting Blender."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from physbooth import action_schemas

if __name__ == "__main__":
    (ROOT / "website/actions.json").write_text(
        json.dumps(action_schemas(), indent=2) + "\n", encoding="utf-8"
    )
