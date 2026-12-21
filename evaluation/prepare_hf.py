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


TEXT_NAMES = ("text", "content", "conversations", "conversation", "messages", "dialogue", "prompt", "caption",
              "question", "instruction", "response", "answer", "sentence", "body", "document")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff")
VIDEO_EXT = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v")
COUNTS = {}  # (dataset, config, split) -> number of records counted by reading the dataset, kept while running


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


def _is_id(name, value):
    v = str(value)
    return (name.lower() in ("id", "uuid", "idx", "index", "key", "hash") or name.lower().endswith(("_id", "_idx"))
            or bool(re.fullmatch(r"[0-9a-fA-F-]{16,}|\d+", v)))


def _path_kind(value):
    v = value.lower() if isinstance(value, str) else ""
    return "image" if v.endswith(IMAGE_EXT) else "video" if v.endswith(VIDEO_EXT) else None


def repo_file_url(dataset, path):
    return f"https://huggingface.co/datasets/{dataset}/resolve/main/{urllib.parse.quote(path.lstrip('/'))}"


def fetch_repo_file(dataset, path, token, head=False):
    """A file from the dataset's repository (for datasets that list image or video paths)."""
    req = urllib.request.Request(repo_file_url(dataset, path), method="HEAD" if head else "GET",
                                 headers={"Authorization": f"Bearer {token}"} if token else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return b"" if head else r.read()


def pick_column(features, wanted, first, dataset, token, log):
    """Which column to check, and its modality: image, video, image_path, video_path or text.

    image / video: the files are inside the dataset. image_path / video_path: the column holds file paths,
    downloaded from the dataset's repository. Columns that only hold IDs are never chosen on their own.
    """
    from datasets import Image, Value
    try:
        from datasets import Video
    except ImportError:  # older datasets versions have no Video type
        Video = ()
    kind = {}
    for name, f in features.items():
        v = first.get(name)
        if isinstance(f, Image):
            kind[name] = "image"
        elif Video and isinstance(f, Video):
            kind[name] = "video"
        elif isinstance(v, str) and _path_kind(v):
            kind[name] = _path_kind(v) + "_path"
        elif isinstance(v, str) or (isinstance(f, Value) and f.dtype in ("string", "large_string")):
            kind[name] = "text"
        elif isinstance(v, (list, dict)):
            kind[name] = "text"  # for example a conversation: shown as JSON

    def path_ok(name):
        try:
            fetch_repo_file(dataset, first[name], token, head=True)
            return True
        except Exception:
            return False

    if wanted:
        if wanted not in features:
            raise PrepareError(f"column '{wanted}' not found; the columns are: {', '.join(features)}")
        k = kind.get(wanted, "text")
        if k.endswith("_path") and not path_ok(wanted):
            raise PrepareError(f"column '{wanted}' holds file paths (for example {first[wanted]}), but the files are "
                               "not in the dataset's repository, so they cannot be shown; choose a text column")
        return wanted, k
    for modality in ("image", "video"):
        for name, k in kind.items():
            if k == modality:
                return name, modality
    for name, k in kind.items():
        if k.endswith("_path"):
            if path_ok(name):
                return name, k
            log(f"Note: column '{name}' holds file paths (for example {first[name]}), but those files are not in "
                "the dataset's repository, so they cannot be shown. Checking the text instead.")
    texts = [n for n, k in kind.items() if k == "text" and not _is_id(n, first.get(n))]
    for n in TEXT_NAMES:
        if n in texts:
            return n, "text"
    if texts:  # the column with the most text in the first record
        return max(texts, key=lambda n: len(as_text(first.get(n)))), "text"
    raise PrepareError(f"no text, image or video column found; choose one with --column ({', '.join(features)})")


def count_records(ds, log, should_stop=None):
    """Count the records by reading the dataset once (when its size is not published)."""
    n = 0
    for n, _ in enumerate(ds, 1):
        if n % 25_000 == 0:
            log(f"  counted {n:,} records…")
            if should_stop and should_stop():
                raise PrepareError("stopped while counting the records")
    return n


def save_media(value, modality, item_id, media_dir, dataset=None, token=None):
    """Write one image or video to media/ and return its path under media/."""
    data, src = (value.get("bytes"), value.get("path")) if isinstance(value, dict) else (None, None)
    if modality.endswith("_path"):  # a path inside the dataset's repository
        src, data, modality = value, fetch_repo_file(dataset, value, token), modality[:-5]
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
    if isinstance(value, list) and value and all(isinstance(t, dict) for t in value):
        turns = []  # a conversation: one "speaker: text" block per turn
        for t in value:
            who = t.get("from") or t.get("role") or t.get("speaker")
            said = t.get("value", t.get("content", t.get("text")))
            if who is None or said is None:
                break
            turns.append(f"{who}: {said if isinstance(said, str) else json.dumps(said, ensure_ascii=False, default=str)}")
        else:
            return "\n\n".join(turns)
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
    total = total_records(dataset, config, split, token) or COUNTS.get((dataset, config, split))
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

    total = total or total_records(dataset, config, split, token) or COUNTS.get((dataset, config, split))

    log(f"Streaming {dataset}" + (f" [{config}]" if config else "") + f", split {split}")
    try:
        ds = load_dataset(dataset, config, split=split, streaming=True, token=token)
        if ds.features is None:  # some streamed datasets only know their columns after reading the first record
            ds = ds._resolve_features()
        first = next(iter(ds))
    except StopIteration:
        raise PrepareError(f"'{dataset}', split {split} is empty") from None
    except Exception as e:
        raise PrepareError(f"cannot stream '{dataset}', split {split}: {e}") from None
    log(f"Columns: {', '.join(ds.features)}")
    column, modality = pick_column(ds.features, column, first, dataset, token, log)

    if not total and (not n or method == "exact"):
        log("The dataset does not publish its number of records: counting them (reads the dataset once)…")
        total = count_records(ds.select_columns([column]), log, should_stop)
        COUNTS[(dataset, config, split)] = total
        log(f"  {total:,} records")
    if n:
        k, rate_text = n, f"fixed size ({n} records)"
    else:
        rate = rate or check5_rate(total)
        k = max(1, math.ceil(total * rate))
        rate_text = f"{rate:.4%} of {total:,} records" + ("" if rate != check5_rate(total) else " (Check 5 scale)")
    if total:
        k = min(k, total)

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
    log(f"Column: {column} ({modality.replace('_path', ', downloaded from the repository')}).  "
        f"Sample: {k:,} records, {rate_text}, method {method}")
    if on_plan:
        on_plan(k)

    if method == "exact":
        chosen = set(random.Random(seed).sample(range(total), k))
        last = max(chosen)
        stream = ((i, r) for i, r in enumerate(ds) if i in chosen)
        stop = lambda i: i >= last  # noqa: E731
    else:
        stream = enumerate(ds.shuffle(seed=seed, buffer_size=10_000).take(k))
        stop = lambda i: False  # noqa: E731

    out_dir = ROOT / "results" / name
    media_dir = out_dir / "media"
    (media_dir / f"{modality.replace('_path', '')}s" if modality != "text" else media_dir).mkdir(parents=True, exist_ok=True)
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
            content = (as_text(rec[column]) if modality == "text"
                       else save_media(rec[column], modality, item_id, media_dir, dataset, token))
        except Exception as e:
            skipped += 1
            log(f"  skipped record {i}: {e}")
            continue
        row = {"modality": modality.replace("_path", ""), "ID": item_id, "content": content}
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
            "modality": modality.replace("_path", ""), "method": method_text}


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
