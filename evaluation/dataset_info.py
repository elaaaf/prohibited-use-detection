"""Where each dataset lives.

Every results folder can hold a small dataset.yaml that remembers the dataset it came from:

    csv:  /path/to/dataset/all_labels.csv   # the list of items
    root: /path/to/dataset                  # where images/ and videos/ are

It is written by evaluation/prepare.py (--csv, --root), and can be changed later if the
dataset moves (edit the file, or use Settings on the dashboard). Folders without one fall
back to configs/paths.yaml.

configs/paths.yaml is kept out of git, so the real data location is not published. Make it
from the example: cp configs/paths.example.yaml configs/paths.yaml, then edit the two paths.
"""
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
INFO = "dataset.yaml"


PATHS = ROOT / "configs" / "paths.yaml"


def default_paths():
    """The default dataset location from configs/paths.yaml (empty if the file is not made yet)."""
    if not PATHS.exists():
        return {}
    with open(PATHS) as f:
        return yaml.safe_load(f) or {}


def read_info(results_dir):
    p = Path(results_dir) / INFO
    if p.exists():
        with open(p) as f:
            return yaml.safe_load(f) or {}
    return {}


def dataset_root_for(results_dir):
    """The folder with this dataset's images and videos."""
    return str(read_info(results_dir).get("root") or default_paths().get("dataset_root", ""))


def write_info(results_dir, csv=None, root=None, extra=None):
    """Create or update dataset.yaml, keeping fields that are not given."""
    info = read_info(results_dir)
    info.update(extra or {})
    if csv is not None:
        info["csv"] = str(csv)
    if root is not None:
        info["root"] = str(root)
    info["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    p = Path(results_dir) / INFO
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w") as f:
        f.write("# Where this dataset lives (see evaluation/dataset_info.py). Edit if the dataset moves.\n")
        yaml.safe_dump(info, f, sort_keys=False)
    return info
