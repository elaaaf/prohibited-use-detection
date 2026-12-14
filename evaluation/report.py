#!/usr/bin/env python
"""Print the results for one or more results folders: overall and per content type.

With labels (a "label" column in items.csv): recall, precision, F1, false alarms,
accuracy, reviewer workload, notes and errors.
Without labels (a new dataset): how many items were flagged, how many were notes, and errors.

Usage:
  python evaluation/report.py results/sample
  python evaluation/report.py results/sample --notes 10      (also show 10 example notes)
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.metrics import add_outcomes, summary  # noqa: E402

COLS = ["scored", "recall_pct", "precision_pct", "f1_pct", "false_alarm_pct",
        "accuracy_pct", "workload_pct", "note_pct", "errors"]


def unlabelled(df):
    v = df["verdict"].astype(str).str.lower()
    return {"items": len(df), "violations": int(v.eq("violation").sum()), "notes": int(v.eq("note").sum()),
            "to_review_pct": round(100 * v.isin(["violation", "note"]).mean(), 1) if len(df) else None,
            "errors": int(df["error"].astype(str).ne("").sum())}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--notes", type=int, default=0, help="show N example notes per model")
    args = ap.parse_args()
    pd.set_option("display.width", 220)

    for f in args.folders:
        folder = ROOT / f
        items = pd.read_csv(folder / "items.csv", dtype=str).fillna("")
        has_labels = "label" in items.columns and items["label"].ne("").any()
        if "category" not in items.columns:
            items["category"] = ""
        rows, notes = [], {}
        for p in sorted((folder / "predictions").glob("*.csv")):
            name = p.stem
            preds = pd.read_csv(p, dtype=str).fillna("")
            if has_labels:
                df = add_outcomes(preds, items)
                stat = lambda g: {k: summary(g)[k] for k in COLS}  # noqa: E731
            else:
                df = preds
                df["is_note"] = df["verdict"].str.lower().eq("note")
                stat = unlabelled
            df = df.merge(items[["ID", "content"]], on="ID", how="left")
            for mod, g in [("ALL", df)] + list(df.groupby("modality")):
                rows.append({"model": name, "type": mod, **stat(g)})
            if args.notes and df["is_note"].any():
                notes[name] = df[df["is_note"]].head(args.notes)
        print(f"\n===== {f} {'(scored against labels)' if has_labels else '(no labels: counts only)'} =====")
        if not rows:
            print("no predictions yet: run slurm/run_model.sh first")
            continue
        print(pd.DataFrame(rows).set_index(["model", "type"]).to_string())
        for name, n in notes.items():
            print(f"\n--- example notes: {name} ---")
            for _, r in n.iterrows():
                shown = r["content"][:90] if r["modality"] == "text" else f"file: {r['content']}"
                print(f"[{r['modality']}] {r['note']}\n   CONTENT: {shown}")


if __name__ == "__main__":
    main()
