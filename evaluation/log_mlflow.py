#!/usr/bin/env python
"""Log finished model results to MLflow (one MLflow run per model).

Reads the results files AFTER a run, so the model run itself never needs MLflow.
Needs labels in items.csv (it logs the scores). For each model it logs:
  - settings (params): model ID, vLLM version, prompt fingerprint, generation settings
  - scores (metrics): agree / recall / false-alarm %, errors, speed; overall and per modality
  - files (artifacts): predictions CSV, items, the prompt
  - a per-item table "items.json": question, response, label, outcome (browse it in the UI)
  - with --traces: one MLflow trace per model answer (question -> response view)

Usage: python evaluation/log_mlflow.py --results-dir results/sample
       python evaluation/log_mlflow.py --results-dir results/sample --traces --run-tag prompt_v3
View: sbatch slurm/mlflow_ui.sh
"""
import argparse
import sys
from pathlib import Path

import pandas as pd
import yaml

try:  # Ibex Python has no built-in sqlite3: use the pysqlite3-binary package instead
    import sqlite3  # noqa: F401
except ImportError:
    import pysqlite3
    sys.modules["sqlite3"] = pysqlite3

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.metrics import add_outcomes, summary  # noqa: E402

MODALITY_PHRASE = {"text": "a text", "image": "an image", "video": "a video"}


def question_for(row, prompt):
    """What the detector was asked. For media we show the file path, not the pixels."""
    content = str(row["content"])
    if row["modality"] == "text":
        shown = content[:2000] + (" ..." if len(content) > 2000 else "")
    else:
        shown = f"[{row['modality']} file: {content}]"
    return prompt.replace("<<MODALITY>>", MODALITY_PHRASE[row["modality"]]) + "\n\nCONTENT:\n" + shown


def response_for(row):
    return row.get("raw_output", "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results-dir", required=True)
    ap.add_argument("--experiment", default="lc27-detection")
    ap.add_argument("--tracking-uri", default=None,
                    help="default: sqlite database in results/mlflow/mlflow.db")
    ap.add_argument("--run-tag", default="", help="label for this round, e.g. prompt_v3")
    ap.add_argument("--traces", action="store_true", help="also log one trace per model answer")
    args = ap.parse_args()

    import mlflow

    mlflow_dir = ROOT / "results" / "mlflow"
    mlflow_dir.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(args.tracking_uri or f"sqlite:///{mlflow_dir / 'mlflow.db'}")
    if mlflow.get_experiment_by_name(args.experiment) is None:
        mlflow.create_experiment(args.experiment, artifact_location=(mlflow_dir / "artifacts").as_uri())
    mlflow.set_experiment(args.experiment)

    res = ROOT / args.results_dir
    items = pd.read_csv(res / "items.csv", dtype=str)
    prompt_path = ROOT / "detectors" / "prompts" / "lc27_prompt.txt"
    prompt = prompt_path.read_text()
    models_cfg = yaml.safe_load(open(ROOT / "configs" / "models.yaml"))

    for pred_file in sorted((res / "predictions").glob("*.csv")):
        preds = pd.read_csv(pred_file, dtype=str).fillna("")
        if preds.empty:
            continue
        detector = preds["detector"].iloc[0]
        df = add_outcomes(preds, items)
        df = df.merge(items[["ID", "content"]], on="ID", how="left")

        run_name = f"{detector}{'-' + args.run_tag if args.run_tag else ''}"
        with mlflow.start_run(run_name=run_name):
            # ---- settings
            params = {"detector": detector, "n_items": len(df), "results_dir": args.results_dir,
                      "run_tag": args.run_tag or "none"}
            first = df.iloc[0]
            params.update({"model_id": first.get("model_id", ""), "vllm_version": first.get("vllm_version", ""),
                           "prompt_sha": first.get("prompt_sha", "")})
            params.update({f"cfg_{k}": v for k, v in models_cfg["common"].items()})
            params.update({f"cfg_{k}": str(v) for k, v in models_cfg.get(detector, {}).items() if k != "hf_id"})
            mlflow.log_params(params)

            # ---- scores
            def log_scores(prefix, g):
                for k, v in summary(g).items():
                    if v is not None:
                        mlflow.log_metric(f"{prefix}{k}", float(v))
            log_scores("", df)
            for modality, g in df.groupby("modality"):
                log_scores(f"{modality}_", g)

            # ---- files
            mlflow.log_artifact(str(pred_file), artifact_path="predictions")
            mlflow.log_artifact(str(res / "items.csv"), artifact_path="inputs")
            mlflow.log_artifact(str(prompt_path), artifact_path="inputs")

            # ---- per-item question/response table
            table = pd.DataFrame({
                "ID": df["ID"], "modality": df["modality"], "category": df["category"],
                "label": df["label"], "original_label": df["original_label"], "outcome": df["outcome"],
                "question": df.apply(lambda r: question_for(r, prompt), axis=1),
                "response": df.apply(response_for, axis=1),
                "flagged": df["flagged"], "lc_item": df["lc_item"],
                "score": df.get("score", ""), "error": df["error"],
            })
            mlflow.log_table(data=table, artifact_file="items.json")

            # ---- traces (models only)
            n_traces = 0
            if args.traces:
                for _, r in table.iterrows():
                    with mlflow.start_span(name=f"{detector}:{r['ID']}", span_type="LLM") as span:
                        span.set_inputs({"question": r["question"]})
                        span.set_outputs({"response": r["response"]})
                        span.set_attributes({"ID": r["ID"], "modality": r["modality"],
                                             "label": r["label"], "outcome": r["outcome"],
                                             "category": r["category"]})
                    n_traces += 1
            s = summary(df)
            print(f"{run_name:28} logged: agree {s['agree_pct']}%, recall {s['recall_pct']}%, "
                  f"false alarms {s['false_alarm_pct']}%, errors {s['errors']}"
                  + (f", {n_traces} traces" if n_traces else ""))
    print(f"\nMLflow store: {mlflow.get_tracking_uri()}")


if __name__ == "__main__":
    main()
