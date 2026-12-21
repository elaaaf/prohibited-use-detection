#!/usr/bin/env python
"""Prepare a run from a Hugging Face dataset: stream a random sample, sized by Check 5.

Datasets checklist, Check 5 (Sample Inspection) sets the sample size:

    dataset size          sample
    <= 10,000 records     1%
    <= 100,000 records    0.1%
    larger                adjusted proportionally (here: 0.1%, change it with --rate), method documented

The dataset is streamed, so it is never downloaded whole: only the sampled records are saved.
Images and videos go into results/<name>/media/, and text goes straight into items.csv. The
result is a normal run folder, so steps 2 to 4 (model, report, dashboard) work as usual.

Output: results/<name>/items.csv      (the sampled items)
        results/<name>/media/         (the sampled images/ and videos/)
        results/<name>/dataset.yaml   (the dataset name, split, size and the sampling method)

Usage:
  python evaluation/prepare_hf.py --name my_hf_run --dataset owner/name
  python evaluation/prepare_hf.py --name my_hf_run --dataset owner/name --config en --split test
  python evaluation/prepare_hf.py --name my_hf_run --dataset owner/name --column caption   (choose the column)
  python evaluation/prepare_hf.py --name my_hf_run --dataset owner/name --n 50             (exactly 50 records)

Gated or private datasets need a Hugging Face token: run `hf auth login` once, or set HF_TOKEN.
"""
import argparse
import io
import json
import math
import os
import random
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.dataset_info import write_info  # noqa: E402

class PrepareError(Exception):
    """A problem the person can fix (wrong name, missing configuration, ...)."""


TEXT_NAMES = ("text", "content", "prompt", "caption", "question", "instruction", "sentence", "body", "document")


def check5_rate(total):
    """The share of records Check 5 asks to inspect."""
    if total <= 10_000:
        return 0.01
    return 0.001  # <= 100,000 records; also used for larger datasets unless --rate is given


def total_records(dataset, config, split, token):
    """Number of records in the split: from the dataset's metadata, else the Hugging Face dataset viewer."""
    try:
        from datasets import load_dataset_builder
        info = load_dataset_builder(dataset, config, token=token).info
        if info.splits and split in info.splits and info.splits[split].num_examples:
            return info.splits[split].num_examples
    except Exception:
        pass
    url = "https://datasets-server.huggingface.co/size?" + urllib.parse.urlencode({"dataset": dataset})
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            sizes = json.load(r)["size"]["splits"]
    except Exception:
        return None
    for s in sizes:
        if s["split"] == split and (config is None or s["config"] == config):
            return s["num_rows"]
    return None


def pick_column(features, wanted):
    """Which column to check, and its modality: image, video or text."""
    from datasets import Image, Value
    try:
        from datasets import Video
    except ImportError:  # older datasets versions have no Video type
        Video = ()
    kind = {}
    for name, f in features.items():
        if isinstance(f, Image):
            kind[name] = "image"
        elif Video and isinstance(f, Video):
            kind[name] = "video"
        elif isinstance(f, Value) and f.dtype in ("string", "large_string"):
            kind[name] = "text"
    if wanted:
        if wanted not in features:
            raise PrepareError(f"column '{wanted}' not found; the columns are: {', '.join(features)}")
        return wanted, kind.get(wanted, "text")
    for modality in ("image", "video"):
        for name, k in kind.items():
            if k == modality:
                return name, modality
    texts = [n for n, k in kind.items() if k == "text"]
    for n in TEXT_NAMES:
        if n in texts:
            return n, "text"
    if texts:
        return texts[0], "text"
    raise PrepareError(f"no text, image or video column found; choose one with --column ({', '.join(features)})")


def save_media(value, modality, item_id, media_dir):
    """Write one image or video to media/ and return its path under media/."""
    data, src = (value.get("bytes"), value.get("path")) if isinstance(value, dict) else (None, None)
    if data is None and src and Path(src).is_file():
        data = Path(src).read_bytes()
    if data is None:
        raise ValueError("no file data in this record")
    if modality == "image":
        from PIL import Image as PILImage
        img = PILImage.open(io.BytesIO(data))
        if img.format in ("PNG", "JPEG"):
            rel = f"images/{item_id}.{'png' if img.format == 'PNG' else 'jpg'}"
            (media_dir / rel).write_bytes(data)
        else:  # the model run reads PNG or JPEG only
            rel = f"images/{item_id}.png"
            img.convert("RGBA" if "A" in img.getbands() else "RGB").save(media_dir / rel)
    else:
        ext = Path(src).suffix.lower() if src and Path(src).suffix else ".mp4"
        rel = f"videos/{item_id}{ext}"
        (media_dir / rel).write_bytes(data)
    return rel


def as_text(value):
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


def lookup(dataset, config=None, split="train", token=None):
    """What the form shows before sampling: the configurations, the number of records and the Check 5 size."""
    from datasets import get_dataset_config_names
    token = token or os.environ.get("HF_TOKEN") or None
    try:
        configs = get_dataset_config_names(dataset, token=token)
    except Exception as e:
        raise PrepareError(f"cannot open '{dataset}' on Hugging Face (check the name, and the token "
                           f"for a gated or private dataset): {e}") from None
    if config is None and len(configs) > 1:
        return {"configs": configs, "total": None, "check5": None, "rate": None}
    total = total_records(dataset, config, split, token)
    rate = check5_rate(total) if total else None
    return {"configs": configs, "total": total, "rate": rate,
            "check5": max(1, math.ceil(total * rate)) if total else None}


def prepare(name, dataset, config=None, split="train", column=None, id_col=None, label_col=None,
            category_col=None, n=0, rate=None, total=None, seed=11, method="exact", token=None, log=print,
            on_item=None, should_stop=None, on_plan=None):
    """Stream a Check 5 sample of a Hugging Face dataset into results/<name>/. Returns a short summary.

    on_item(row) is called for every saved record, as it arrives (the dashboard shows it straight away);
    should_stop() is checked between records, to stop early and keep what was sampled.
    The token is only used for this download: it is never written to disk or printed.
    """
    if not re.fullmatch(r"[A-Za-z0-9_]+", name or ""):
        raise PrepareError("the run name: use letters, numbers and _ only")
    if not re.fullmatch(r"[\w.-]+(/[\w.-]+)?", dataset or ""):
        raise PrepareError("the dataset name looks wrong: use owner/name, as on the Hugging Face page")
    if method not in ("exact", "shuffle"):
        raise PrepareError("method: exact or shuffle")
    from datasets import get_dataset_config_names, load_dataset

    token = token or os.environ.get("HF_TOKEN") or None
    if config is None:
        try:
            names = get_dataset_config_names(dataset, token=token)
        except Exception as e:
            raise PrepareError(f"cannot open '{dataset}' on Hugging Face (check the name, and the token "
                               f"for a gated or private dataset): {e}") from None
        if len(names) > 1:
            raise PrepareError(f"'{dataset}' has several configurations; choose one: {', '.join(names)}")

    total = total or total_records(dataset, config, split, token)
    if n:
        k, rate_text = n, f"fixed size ({n} records)"
    else:
        if not total:
            raise PrepareError("the number of records could not be looked up: give it (--total), "
                               "or give a fixed number of records (--n)")
        rate = rate or check5_rate(total)
        k = max(1, math.ceil(total * rate))
        rate_text = f"{rate:.4%} of {total:,} records" + ("" if rate != check5_rate(total) else " (Check 5 scale)")
    if total:
        k = min(k, total)

    log(f"Streaming {dataset}" + (f" [{config}]" if config else "") + f", split {split}")
    try:
        ds = load_dataset(dataset, config, split=split, streaming=True, token=token)
    except Exception as e:
        raise PrepareError(f"cannot stream '{dataset}', split {split}: {e}") from None
    if ds.features is None:  # some streamed datasets only know their columns after reading the first record
        ds = ds._resolve_features()
    column, modality = pick_column(ds.features, column)
    if modality == "image":  # keep the raw file bytes: no decoding, and the file is saved as it is
        from datasets import Image
        ds = ds.cast_column(column, Image(decode=False))
    elif modality == "video":
        from datasets import Video
        ds = ds.cast_column(column, Video(decode=False))
    for c in (id_col, label_col, category_col):
        if c and c not in ds.features:
            raise PrepareError(f"column '{c}' not found; the columns are: {', '.join(ds.features)}")
    ds = ds.select_columns([c for c in dict.fromkeys([column, id_col, label_col, category_col]) if c])
    log(f"Column: {column} ({modality}).  Sample: {k:,} records, {rate_text}, method {method}")
    if on_plan:
        on_plan(k)

    if method == "exact":
        if not total:
            raise PrepareError("the exact method needs the number of records: give it, or use the shuffle method")
        chosen = set(random.Random(seed).sample(range(total), k))
        last = max(chosen)
        stream = ((i, r) for i, r in enumerate(ds) if i in chosen)
        stop = lambda i: i >= last  # noqa: E731
    else:
        stream = enumerate(ds.shuffle(seed=seed, buffer_size=10_000).take(k))
        stop = lambda i: False  # noqa: E731

    out_dir = ROOT / "results" / name
    media_dir = out_dir / "media"
    (media_dir / f"{modality}s" if modality != "text" else media_dir).mkdir(parents=True, exist_ok=True)
    out = out_dir / "items.csv"
    info = {"hf_dataset": dataset, "hf_config": config, "hf_split": split, "hf_column": column,
            "total_records": total, "planned": k}
    write_info(out_dir, csv=out.resolve(), root=media_dir.resolve(), extra=info)  # now, so media can be shown while sampling
    rows, skipped, stopped = [], 0, False
    for i, rec in stream:
        if should_stop and should_stop():
            stopped = True
            log("Stopped: keeping the records sampled so far")
            break
        item_id = re.sub(r"[^A-Za-z0-9_.-]", "_", str(rec[id_col])) if id_col else f"rec{i:09d}"
        try:
            content = save_media(rec[column], modality, item_id, media_dir) if modality != "text" else as_text(rec[column])
        except Exception as e:
            skipped += 1
            log(f"  skipped record {i}: {e}")
            continue
        row = {"modality": modality, "ID": item_id, "content": content}
        if label_col:
            row["label"] = str(rec[label_col])
        if category_col:
            row["category"] = str(rec[category_col])
        row["source"] = f"{dataset}:{split}#{i}"
        row["part"] = "check 5 sample"
        rows.append(row)
        if on_item:
            on_item(row)
        if len(rows) % 50 == 0:
            log(f"  {len(rows):,} / {k:,}")
        if stop(i):
            break

    if not rows:
        raise PrepareError("no records were sampled")
    pd.DataFrame(rows).to_csv(out, index=False)
    method_text = (f"{len(rows):,} records sampled at random (seed {seed}) from {dataset}"
                   + (f" [{config}]" if config else "") + f", split {split}"
                   + (f" ({total:,} records)" if total else "") + f": {rate_text}; "
                   + ("uniform random sample, streamed" if method == "exact"
                      else "streamed with a 10,000-record shuffle buffer (approximate random sample)")
                   + (f"; stopped early, {len(rows):,} of {k:,} planned" if stopped else ""))
    write_info(out_dir, extra={**info, "sampled": len(rows), "check5_method": method_text})
    log(f"Saved {len(rows):,} items -> {out.relative_to(ROOT)}" + (f"  ({skipped} skipped)" if skipped else ""))
    log(f"Method (for the Check 5 note): {method_text}")
    return {"folder": name, "items": len(rows), "planned": k, "skipped": skipped, "stopped": stopped,
            "modality": modality, "method": method_text}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="results folder name, e.g. my_hf_run")
    ap.add_argument("--dataset", required=True, help="Hugging Face dataset name, e.g. owner/name")
    ap.add_argument("--config", help="dataset configuration (subset), if it has several")
    ap.add_argument("--split", default="train", help="split to sample (default: train)")
    ap.add_argument("--column", help="the column to check (default: the first image or video column, else a text column)")
    ap.add_argument("--id-col", help="column with a unique ID (default: the record number)")
    ap.add_argument("--label-col", help="column with labels good / not_good, to score the run")
    ap.add_argument("--category-col", help="column with the dataset's own category")
    ap.add_argument("--n", type=int, default=0, help="sample exactly this many records instead of the Check 5 size")
    ap.add_argument("--rate", type=float, help="share of records to sample, e.g. 0.0005 (default: the Check 5 scale)")
    ap.add_argument("--total", type=int, help="number of records in the split, if it cannot be looked up")
    ap.add_argument("--seed", type=int, default=11, help="random seed: the same seed picks the same records")
    ap.add_argument("--method", choices=["exact", "shuffle"], default="exact",
                    help="exact: a uniform random sample (streams up to the last chosen record); "
                         "shuffle: faster, approximate (random within a 10,000-record buffer)")
    a = ap.parse_args()
    try:
        prepare(a.name, a.dataset, a.config, a.split, a.column, a.id_col, a.label_col, a.category_col,
                a.n, a.rate, a.total, a.seed, a.method)
    except PrepareError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
