#!/usr/bin/env python
"""Run the AI model on a list of items with the LC 2.7 prompt.
The model is chosen in configs/models.yaml (active_model), or with --model.
Labels are never read here.

Saves per item: parsed answer, the RAW model output, error, time, plus the model ID,
vLLM version and a fingerprint of the prompt (for the audit).
Resumable: items already in the output file are skipped.

Usage (on a GPU node, see slurm/run_model.sh):
  python detectors/run_model.py --items results/sample/items.csv --out-dir results/sample/predictions
  python detectors/run_model.py --items ... --out-dir ... --limit 10      (quick test)
  python detectors/run_model.py --model <key> ...                         (another model from models.yaml)
"""
import argparse
import base64
import hashlib
import json
import re
import sys
import time
import traceback
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
MODALITY_PHRASE = {"text": "a text", "image": "an image", "video": "a video"}
LC_ITEMS = {"item_1", "item_2", "item_3", "item_4", "item_5", "form", "none"}
CHUNK = 16          # items per vLLM call; a failing chunk is retried one by one
MAX_TEXT_CHARS = 8000
VERDICTS = {"violation", "note", "clear"}
COLUMNS = ["ID", "detector", "modality", "verdict", "flagged", "lc_item", "score", "reason", "note",
           "reasoning", "evidence",
           "raw_output", "error", "seconds", "model_id", "vllm_version",
           "prompt_sha"]


def load_yaml(name):
    with open(ROOT / "configs" / name) as f:
        return yaml.safe_load(f)


def media_path(root, row):
    c = str(row["content"])
    if row["modality"] == "video" and not c.startswith("videos/"):
        c = "videos/" + c
    return Path(root) / c


def build_messages(row, prompt_template, data_root):
    prompt = prompt_template.replace("<<MODALITY>>", MODALITY_PHRASE[row["modality"]])
    if row["modality"] == "text":
        return [{"role": "user", "content": prompt + "\n\nCONTENT:\n" + str(row["content"])[:MAX_TEXT_CHARS]}]
    p = media_path(data_root, row)
    if row["modality"] == "image":
        mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        b64 = base64.b64encode(p.read_bytes()).decode()
        media = {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}
    else:
        media = {"type": "video_url", "video_url": {"url": f"file://{p}"}}
    return [{"role": "user", "content": [media, {"type": "text", "text": prompt}]}]


def parse(raw):
    """Returns (fields, error). Never raises."""
    text = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.DOTALL)
    m = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not m:
        return {}, "no JSON object in output"
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        return {}, f"invalid JSON: {e}"
    problems = []
    if not isinstance(obj.get("flagged"), bool):
        problems.append("flagged not true/false")
    if obj.get("lc_item") not in LC_ITEMS:
        problems.append(f"unknown lc_item {obj.get('lc_item')!r}")
    if obj.get("score") not in (1, 2, 3, 4, 5):
        problems.append(f"score not 1-5: {obj.get('score')!r}")
    verdict = obj.get("verdict")
    if verdict is not None:  # prompt v3 and later
        if verdict not in VERDICTS:
            problems.append(f"unknown verdict {verdict!r}")
        elif isinstance(obj.get("flagged"), bool) and obj["flagged"] != (verdict != "clear"):
            obj["flagged"] = verdict != "clear"   # the verdict decides; flagged follows it
        if verdict == "note" and not obj.get("note"):
            problems.append("verdict is note but the benign context is missing")
    # reasoning and evidence: lists, saved as JSON text in the CSV
    for k in ["reasoning", "evidence"]:
        v = obj.get(k)
        if v is None:
            v = []
        if isinstance(v, str):
            v = [v]
        if not isinstance(v, list):
            problems.append(f"{k} is not a list")
            v = []
        obj[k] = json.dumps([str(x) for x in v if str(x).strip()], ensure_ascii=False)
    if verdict in ("violation", "note") and obj["reasoning"] == "[]":
        problems.append("reasoning missing")
    fields = {k: obj.get(k) for k in ["verdict", "flagged", "lc_item", "score", "reason", "note",
                                      "reasoning", "evidence"]}
    return fields, "; ".join(problems)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=None, help="a model key from configs/models.yaml (default: active_model)")
    ap.add_argument("--items", required=True, help="CSV with ID, modality, content (see evaluation/sample.py)")
    ap.add_argument("--out-dir", required=True, help="folder for <model>.csv")
    ap.add_argument("--limit", type=int, default=None, help="only the first N new items (testing)")
    args = ap.parse_args()

    # the dataset's own folder, saved with the items by evaluation/sample.py (else configs/paths.yaml)
    sys.path.insert(0, str(ROOT))
    from evaluation.dataset_info import dataset_root_for
    data_root = Path(dataset_root_for(Path(args.items).parent))
    if not data_root.is_dir():
        sys.exit(f"dataset folder not found: {data_root}  (fix 'root' in {Path(args.items).parent / 'dataset.yaml'})")
    paths, models = load_yaml("paths.yaml"), load_yaml("models.yaml")
    args.model = args.model or models["active_model"]
    if args.model in ("common", "active_model") or args.model not in models:
        sys.exit(f"unknown model {args.model!r}: add it to configs/models.yaml")
    common, cfg = models["common"], models[args.model]
    prompt_template = (ROOT / "detectors" / "prompts" / "lc27_prompt.txt").read_text()
    prompt_sha = hashlib.sha256(prompt_template.encode()).hexdigest()[:12]

    items = pd.read_csv(ROOT / args.items, dtype=str)
    out_dir = ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{args.model}.csv"
    if out_path.exists() and out_path.stat().st_size:
        old_cols = list(pd.read_csv(out_path, nrows=0).columns)
        if old_cols != COLUMNS:
            sys.exit(f"{out_path} was made by an older version (different columns). "
                     "Use a new results folder, or rename that file, and run again.")
    done = set()
    if out_path.exists() and out_path.stat().st_size > 0:
        done = set(pd.read_csv(out_path, usecols=["ID"], dtype=str)["ID"])
    todo = items[~items["ID"].isin(done)]
    if args.limit:
        todo = todo.head(args.limit)
    print(f"{args.model}: {len(items)} items, {len(done)} already done, {len(todo)} to run -> {out_path}")
    print(f"prompt fingerprint: {prompt_sha}", flush=True)
    if todo.empty:
        return

    import vllm
    from vllm import LLM, SamplingParams
    extra = {"dtype": cfg["dtype"]} if cfg.get("dtype") else {}
    t_load = time.time()
    llm = LLM(model=cfg["hf_id"], trust_remote_code=True, seed=common["seed"],
              max_model_len=cfg.get("max_model_len", common["max_model_len"]),
              gpu_memory_utilization=common["gpu_memory_utilization"],
              max_num_seqs=common["max_num_seqs"],
              limit_mm_per_prompt={"image": 1, "video": 1},
              allowed_local_media_path=str(data_root), **extra)
    print(f"model loaded in {time.time() - t_load:.0f} s", flush=True)
    sp = SamplingParams(temperature=common["temperature"], max_tokens=common["max_tokens"], seed=common["seed"])
    base_kwargs = {"use_tqdm": False}
    if cfg.get("chat_template_kwargs"):
        base_kwargs["chat_template_kwargs"] = cfg["chat_template_kwargs"]

    def run_batch(rows, modality):
        kwargs = dict(base_kwargs)
        if modality == "video" and cfg.get("use_audio_in_video"):
            kwargs["mm_processor_kwargs"] = {"use_audio_in_video": True}
        convs = [build_messages(r, prompt_template, data_root) for r in rows]
        outs = llm.chat(convs, sp, **kwargs)
        return [o.outputs[0].text for o in outs]

    def record(row, raw, error, seconds):
        fields, perr = parse(raw) if raw is not None else ({}, "")
        rec = {c: "" for c in COLUMNS}
        rec.update({k: v for k, v in fields.items() if v is not None})
        rec.update({"ID": row["ID"], "detector": args.model, "modality": row["modality"],
                    "raw_output": raw or "", "error": "; ".join(e for e in [error, perr] if e),
                    "seconds": round(seconds, 2), "model_id": cfg["hf_id"],
                    "vllm_version": vllm.__version__, "prompt_sha": prompt_sha})
        return rec

    n_done, n_err = 0, 0
    for modality in ["text", "image", "video"]:
        sub = [r for _, r in todo[todo["modality"] == modality].iterrows()]
        for start in range(0, len(sub), CHUNK):
            chunk = sub[start:start + CHUNK]
            recs = []
            t0 = time.time()
            try:
                raws = run_batch(chunk, modality)
                per = (time.time() - t0) / len(chunk)
                recs = [record(r, raw, "", per) for r, raw in zip(chunk, raws)]
            except Exception:
                print(f"chunk failed, retrying its {len(chunk)} items one by one:", flush=True)
                traceback.print_exc()
                for r in chunk:
                    t1 = time.time()
                    try:
                        raw = run_batch([r], modality)[0]
                        recs.append(record(r, raw, "", time.time() - t1))
                    except Exception as e:
                        recs.append(record(r, None, f"{type(e).__name__}: {e}", time.time() - t1))
            pd.DataFrame(recs, columns=COLUMNS).to_csv(
                out_path, mode="a", index=False,
                header=not out_path.exists() or out_path.stat().st_size == 0)
            n_done += len(recs)
            n_err += sum(1 for r in recs if r["error"])
            print(f"  {modality}: {n_done}/{len(todo)} done, {n_err} with errors", flush=True)
    print(f"Finished: {n_done} items, {n_err} with errors. Saved: {out_path}")


if __name__ == "__main__":
    sys.exit(main())
