#!/usr/bin/env python
"""Prepare a run: choose the items the model will check, and remember where the dataset is.

By default every item in the dataset is used. Give --n to try a smaller random sample first.

The dataset's item list needs three columns: ID, modality (text, image or video) and content
(the text itself, or the file path of the image or video under the dataset folder).
Other columns (label, category, source) are kept if present.

Output: results/<name>/items.csv     (the chosen items)
        results/<name>/dataset.yaml  (where the dataset lives, used by the model run and the dashboard)

Usage:
  python evaluation/prepare.py --name my_run                     (every item; dataset from configs/paths.yaml)
  python evaluation/prepare.py --name my_test --n 200            (200 random items, to try things out)
  python evaluation/prepare.py --name my_run \\
      --csv /path/to/dataset/all_labels.csv --root /path/to/dataset   (a dataset not in configs/paths.yaml)
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.dataset_info import default_paths, write_info  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="results folder name, e.g. my_run")
    ap.add_argument("--n", type=int, default=0, help="number of random items (default 0 = every item)")
    ap.add_argument("--seed", type=int, default=11, help="random seed for --n: the same seed picks the same items")
    ap.add_argument("--exclude", nargs="*", default=[],
                    help="items.csv files from earlier runs: their items are left out")
    ap.add_argument("--csv", help="the dataset's item list (default: all_labels_csv in configs/paths.yaml)")
    ap.add_argument("--root", help="the dataset folder, with the images and videos (default: dataset_root in configs/paths.yaml)")
    args = ap.parse_args()

    paths = default_paths()
    if not (args.csv or paths.get("all_labels_csv")) or not (args.root or paths.get("dataset_root")):
        sys.exit("no dataset given: pass --csv and --root, or make configs/paths.yaml "
                 "(cp configs/paths.example.yaml configs/paths.yaml, then edit the two paths)")
    csv = Path(args.csv or paths["all_labels_csv"])
    root = Path(args.root or paths["dataset_root"])
    if not csv.is_file():
        sys.exit(f"item list not found: {csv}")
    if not root.is_dir():
        sys.exit(f"dataset folder not found: {root}")
    df = pd.read_csv(csv, dtype=str, low_memory=False).fillna("")
    missing = {"ID", "modality", "content"} - set(df.columns)
    if missing:
        sys.exit(f"{csv} is missing the column(s): {', '.join(sorted(missing))}")

    used = set()
    for e in args.exclude:
        used |= set(pd.read_csv(ROOT / e, dtype=str)["ID"])
    pool = df[~df["ID"].isin(used)]
    if args.n:
        chosen = pool.sample(min(args.n, len(pool)), random_state=args.seed).assign(part="random sample")
    else:
        chosen = pool.assign(part="all items")

    keep = [c for c in ["modality", "ID", "content", "label", "category", "source", "part"] if c in chosen.columns]
    chosen = chosen[keep].sort_values("modality").reset_index(drop=True)
    out = ROOT / "results" / args.name / "items.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    chosen.to_csv(out, index=False)
    write_info(out.parent, csv=csv.resolve(), root=root.resolve())
    print(f"Saved {len(chosen)} items -> {out.relative_to(ROOT)}")
    print(f"Dataset: {root.resolve()}  (saved in {(out.parent / 'dataset.yaml').relative_to(ROOT)})")
    print(chosen.groupby("modality").size().to_string())


if __name__ == "__main__":
    main()
