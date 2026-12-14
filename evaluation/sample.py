#!/usr/bin/env python
"""Pick a random sample of items from the dataset to run the model on.

The sample keeps the natural mix of the dataset (not balanced). Because video is a
small share of most datasets, you can add extra random videos with --video-top-up.

Output: results/<name>/items.csv   (ID, modality, content, label, category, source, part)

Usage:
  python evaluation/sample.py --name sample                     (400 items)
  python evaluation/sample.py --name sample --n 1000 --video-top-up 20
  python evaluation/sample.py --name all --n 0                  (every item in the dataset)
"""
import argparse
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="results folder name, e.g. sample")
    ap.add_argument("--n", type=int, default=400, help="number of random items (0 = all)")
    ap.add_argument("--video-top-up", type=int, default=0, help="extra random videos")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--exclude", nargs="*", default=[], help="items.csv files whose items to leave out")
    args = ap.parse_args()

    with open(ROOT / "configs" / "paths.yaml") as f:
        paths = yaml.safe_load(f)
    df = pd.read_csv(paths["all_labels_csv"], dtype=str, low_memory=False).fillna("")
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
    print(f"Saved {len(chosen)} items -> {out.relative_to(ROOT)}")
    print(chosen.groupby(["part", "modality"]).size().to_string())


if __name__ == "__main__":
    main()
