"""Plain facts about a dataset and its screening results, used by the dashboard's
Dataset overview and by the AI summary (evaluation/summarise.py). No labels are used.

compute_facts() returns {table title: DataFrame}. Media files are opened only for a
random sample (max_media per type), so it stays quick on large datasets.
"""
import re
from collections import Counter
from pathlib import Path

import pandas as pd

STOP = set("""a an the and or of to in on for with by from at as is are was were be been being it its this that
these those he she they them his her their we you i not no but if then than so such which who whom whose what
when where how also into over under after before during about between other more most some any all each one two
three can could may might will would should has have had do does did there here very new first last used use
using known called s p de la le el del st""".split())


def _num(x):
    return f"{x:,.0f}" if abs(x) >= 10 else f"{x:.1f}"


def compute_facts(items, preds=None, data_root=None, max_media=200, seed=3):
    """items: ID, modality, content (+ optional source, category). preds: the model's answers."""
    items = items.fillna("")
    facts = {}
    n = len(items)

    # ---- composition
    comp = items["modality"].value_counts().rename_axis("type").to_frame("items")
    comp["share %"] = (100 * comp["items"] / max(n, 1)).round(1)
    facts["Composition"] = comp

    if "source" in items.columns and items["source"].ne("").any():
        src = items["source"].replace("", "(none)").value_counts().head(10).rename_axis("source").to_frame("items")
        facts["Top sources"] = src
    if "category" in items.columns and items["category"].ne("").any():
        cat = items["category"].replace("", "(none)").value_counts().head(15).rename_axis("dataset category").to_frame("items")
        facts["Top dataset categories"] = cat

    # ---- data quality
    quality = {
        "duplicate IDs": int(items["ID"].duplicated().sum()),
        "duplicate content": int(items[items["content"].ne("")]["content"].duplicated().sum()),
        "empty content": int(items["content"].eq("").sum()),
    }

    # ---- text
    text = items[items["modality"] == "text"]["content"]
    if len(text):
        words = text.str.split().str.len()
        facts["Text"] = pd.DataFrame({"value": {
            "text items": f"{len(text):,}",
            "words per item (median)": _num(words.median()),
            "words per item (shortest / longest)": f"{int(words.min()):,} / {int(words.max()):,}",
            "total words": f"{int(words.sum()):,}",
        }})
        counts = Counter(w for t in text.str.lower() for w in re.findall(r"[a-z][a-z\-]{2,}", t) if w not in STOP)
        facts["Most common words in text"] = pd.DataFrame(counts.most_common(10), columns=["word", "count"]).set_index("word")

    # ---- images and videos
    root = Path(data_root) if data_root else None
    for kind in ["image", "video"]:
        media = items[items["modality"] == kind]
        if not len(media):
            continue
        ext = media["content"].str.extract(r"\.([A-Za-z0-9]+)$")[0].str.lower().fillna("(none)")
        rows = {f"{kind} items": f"{len(media):,}",
                "file formats": ", ".join(f"{e} ({c})" for e, c in ext.value_counts().items())}
        if root and root.is_dir():
            sample = media.sample(min(max_media, len(media)), random_state=seed)
            paths = [root / (c if kind == "image" or c.startswith("videos/") else "videos/" + c) for c in sample["content"]]
            missing = sum(not p.exists() for p in paths)
            rows[f"missing files (of {len(paths)} checked)"] = f"{missing}"
            if kind == "image":
                sizes = []
                try:
                    from PIL import Image
                    for p in paths:
                        if p.exists():
                            try:
                                with Image.open(p) as im:
                                    sizes.append(im.size)
                            except Exception:
                                pass
                except ImportError:
                    pass
                if sizes:
                    w = pd.Series([s[0] for s in sizes]); h = pd.Series([s[1] for s in sizes])
                    rows["size, median (width × height)"] = f"{int(w.median())} × {int(h.median())} px"
                    rows["size, smallest / largest width"] = f"{int(w.min())} / {int(w.max())} px"
            else:
                durs = []
                try:
                    import cv2
                    for p in paths:
                        if p.exists():
                            cap = cv2.VideoCapture(str(p))
                            fps, frames = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
                            cap.release()
                            if fps and frames:
                                durs.append(frames / fps)
                except ImportError:
                    pass
                if durs:
                    d = pd.Series(durs)
                    rows["length, median"] = f"{d.median():.0f} s"
                    rows["length, shortest / longest"] = f"{d.min():.0f} s / {d.max():.0f} s"
                    rows["total length"] = (f"{d.sum() / 60:.0f} min" if d.sum() >= 60 else f"{d.sum():.0f} s") + " (of the files checked)"
        facts["Images" if kind == "image" else "Videos"] = pd.DataFrame({"value": rows})

    facts["Data quality"] = pd.DataFrame({"value": {k: f"{v:,}" for k, v in quality.items()}})

    # ---- screening results
    if preds is not None and len(preds):
        p = preds.fillna("")
        v = p["verdict"].str.lower() if "verdict" in p.columns else pd.Series("", index=p.index)
        score = pd.to_numeric(p.get("score", pd.Series(dtype=str)), errors="coerce")
        facts["Screening results"] = pd.DataFrame({"value": {
            "violations": f"{int(v.eq('violation').sum()):,}",
            "notes (sensitive but harmless)": f"{int(v.eq('note').sum()):,}",
            "clear": f"{int(v.eq('clear').sum()):,}",
            "sent to review (violations + notes)": f"{int(v.isin(['violation', 'note']).sum()):,} "
                                                   f"({100 * v.isin(['violation', 'note']).mean():.1f}%)",
            "average score of flagged items": (f"{score[v.isin(['violation', 'note'])].mean():.1f} / 5"
                                               if score[v.isin(['violation', 'note'])].notna().any() else "-"),
            "items with an error": f"{int(p.get('error', pd.Series('', index=p.index)).ne('').sum()):,}",
        }})
    return facts


def facts_as_text(facts):
    """The same facts as plain text, for the AI summary."""
    out = []
    def fmt(x):
        return f"{int(x):,}" if isinstance(x, float) and x.is_integer() else str(x)

    for title, t in facts.items():
        out.append(f"{title.upper()}:")
        t = t.astype(object).map(fmt)
        for idx, r in t.iterrows():
            out.append(f"- {idx}: " + ", ".join(f"{c} {r[c]}" if c != "value" else f"{r[c]}" for c in t.columns))
        out.append("")
    return "\n".join(out)
