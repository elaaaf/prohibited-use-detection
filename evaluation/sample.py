#!/usr/bin/env python
"""Pick a random sample of items from the dataset to run the model on.

The sample keeps the natural mix of the dataset (not balanced). Because video is a
small share of most datasets, you can add extra random videos with --video-top-up.

Output: results/<name>/items.csv     (ID, modality, content, label, category, source, part)
        results/<name>/dataset.yaml  (where the dataset lives, used by the model run and the dashboard)

Usage:
  python evaluation/sample.py --name sample                     (400 items, dataset from configs/paths.yaml)
  python evaluation/sample.py --name sample --n 1000 --video-top-up 20
  python evaluation/sample.py --name new_data --n 0 \
      --csv /path/to/dataset/all_labels.csv \
      --root /path/to/dataset             (every item of another dataset)
"""
import argparse
from pathlib import Path

import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.dataset_info import default_paths, write_info  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="results folder name, e.g. sample")
    ap.add_argument("--n", type=int, default=400, help="number of random items (0 = all)")
    ap.add_argument("--video-top-up", type=int, default=0, help="extra random videos")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--exclude", nargs="*", default=[], help="items.csv files whose items to leave out")
    ap.add_argument("--csv", help="the dataset's list of items (default: all_labels_csv in configs/paths.yaml)")
    ap.add_argument("--root", help="folder with the dataset's images/ and videos/ (default: dataset_root in configs/paths.yaml)")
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

    main_part = pool if args.n == 0 else pool.sample(min(args.n, len(pool)), random_state=args.seed)
    chosen = [main_part.assign(part="random")]
    if args.video_top_up:
        videos = pool[(pool["modality"] == "video") & ~pool["ID"].isin(main_part["ID"])]
        chosen.append(videos.sample(min(args.video_top_up, len(videos)), random_state=args.seed)
                      .assign(part="video top-up"))
    chosen = pd.concat(chosen)

    keep = [c for c in ["modality", "ID", "content", "label", "category", "source", "part"] if c in chosen.columns]
    chosen = chosen[keep].sort_values(["part", "modality"]).reset_index(drop=True)
    out = ROOT / "results" / args.name / "items.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    chosen.to_csv(out, index=False)
    write_info(out.parent, csv=csv.resolve(), root=root.resolve())
    print(f"Saved {len(chosen)} items -> {out.relative_to(ROOT)}")
    print(f"Dataset: {root.resolve()}  (saved in {(out.parent / 'dataset.yaml').relative_to(ROOT)})")
    print(chosen.groupby(["part", "modality"]).size().to_string())


if __name__ == "__main__":
    main()
