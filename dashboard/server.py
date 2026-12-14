"""Review dashboard: the web server.

Serves the dashboard page (dashboard/static/) and a small JSON API that reads the
results folders, saves reviewers' decisions and builds the review report.
Everything stays on Ibex; open it through an SSH tunnel (see slurm/dashboard.sh).

Start it (tools environment, from the repo root):
  python dashboard/server.py --port 8700
"""
import argparse
import fcntl
import io
import json
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.dataset_facts import compute_facts  # noqa: E402
from evaluation.dataset_info import dataset_root_for, read_info, write_info  # noqa: E402

RESULTS = ROOT / "results"
STATIC = Path(__file__).parent / "static"
LC_NAMES = {
    "item_1": "Weapons", "item_2": "Missiles and rockets", "item_3": "Nuclear",
    "item_4": "Weapons production", "item_5": "Biological and chemical",
    "form": "Surveillance and military use", "none": "None",
}
DECISION_COLUMNS = ["ID", "model", "decision",
                    "model_lc_item", "reviewed_lc_item", "model_score", "reviewed_score",
                    "model_reason", "reviewed_reason", "edited", "comment", "time_utc"]

app = FastAPI(title="Prohibited-use review dashboard", docs_url=None, redoc_url=None)


# ------------------------------------------------------------------ settings and files
def load_yaml(name):
    with open(ROOT / "configs" / name) as f:
        return yaml.safe_load(f) or {}


def model_info():
    """{key: {name, type}} for every model in configs/models.yaml."""
    cfg = load_yaml("models.yaml")
    return {k: {"name": v.get("name", k), "type": v.get("type", "")}
            for k, v in cfg.items() if isinstance(v, dict) and k != "common"}


def folder_path(folder):
    d = (RESULTS / folder).resolve()
    if RESULTS.resolve() not in d.parents or not d.is_dir():
        raise HTTPException(404, f"no results folder {folder!r}")
    return d


def items_path(d):
    for name in ("items.csv", "pilot_items.csv"):
        if (d / name).exists():
            return d / name
    return None


def available_models(d):
    """Models with an answers file in this folder: known ones first, in models.yaml order."""
    info = model_info()
    have = {p.stem for p in (d / "predictions").glob("*.csv")} if (d / "predictions").is_dir() else set()
    known = [k for k in info if k in have]
    # an answers file from a model that is not in models.yaml still shows, under its file name
    extra = sorted(k for k in have - set(info) if _is_model_file(d / "predictions" / f"{k}.csv"))
    return known + extra


def _is_model_file(p):
    try:
        return "verdict" in pd.read_csv(p, nrows=0).columns
    except Exception:
        return False


def results_folders():
    out = []
    if RESULTS.exists():
        for d in RESULTS.iterdir():
            if d.is_dir() and items_path(d) and available_models(d):
                mtime = max(p.stat().st_mtime for p in (d / "predictions").glob("*.csv"))
                out.append((mtime, d.name))
    return [name for _, name in sorted(out, reverse=True)]


def _mtime(p):
    return p.stat().st_mtime if p.exists() else 0


@lru_cache(maxsize=16)
def _load_answers(folder, model, stamp):
    d = RESULTS / folder
    items = pd.read_csv(items_path(d), dtype=str).fillna("")
    preds = pd.read_csv(d / "predictions" / f"{model}.csv", dtype=str).fillna("")
    if "verdict" not in preds.columns:
        preds["verdict"] = preds["flagged"].str.lower().map({"true": "violation"}).fillna("clear")
    for c in ["lc_item", "score", "reason", "note", "reasoning", "evidence", "error", "prompt_sha", "model_id"]:
        if c not in preds.columns:
            preds[c] = ""
    keep = [c for c in ["ID", "modality", "content"] if c in items.columns]
    return preds.drop(columns=[c for c in ["modality"] if c in preds.columns]).merge(
        items[keep], on="ID", how="left")


def load_answers(folder, model):
    d = folder_path(folder)
    p = d / "predictions" / f"{model}.csv"
    if not p.exists():
        raise HTTPException(404, f"no answers from {model!r} in {folder!r}")
    return _load_answers(folder, model, (_mtime(p), _mtime(items_path(d)))).copy()


def json_list(text):
    try:
        v = json.loads(text) if text else []
        return [str(x) for x in v] if isinstance(v, list) else [str(v)]
    except (json.JSONDecodeError, TypeError):
        return [text] if text else []


# ------------------------------------------------------------------ decisions
def decisions_file(folder):
    return folder_path(folder) / "reviews" / "decisions.csv"


def load_decisions(folder):
    p = decisions_file(folder)
    if not p.exists():
        return pd.DataFrame(columns=DECISION_COLUMNS)
    return pd.read_csv(p, dtype=str).fillna("").reindex(columns=DECISION_COLUMNS, fill_value="")


def latest(decisions, model):
    return decisions[decisions["model"] == model].drop_duplicates(["ID"], keep="last")


def save_decision(folder, row):
    p = decisions_file(folder)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a+", newline="") as f:
        fcntl.flock(f, fcntl.LOCK_EX)              # two open pages can save at once
        f.seek(0)
        header = f.readline().strip().split(",")
        if header != [""] and header != DECISION_COLUMNS:    # file from an older version: add the new columns
            f.seek(0)
            old = pd.read_csv(f, dtype=str).fillna("").reindex(columns=DECISION_COLUMNS, fill_value="")
            f.seek(0)
            f.truncate()
            old.to_csv(f, index=False)
        f.seek(0, 2)
        pd.DataFrame([row], columns=DECISION_COLUMNS).to_csv(f, index=False, header=f.tell() == 0)
        fcntl.flock(f, fcntl.LOCK_UN)


def agrees(verdict, decision):
    """The reviewer agrees with the model when a violation is approved as prohibited,
    or a note (sensitive but harmless) is rejected as not prohibited."""
    return (verdict == "violation" and decision == "approve") or (verdict == "note" and decision == "reject")


# ------------------------------------------------------------------ figures for the overview and report
def review_figures(folder, model):
    a = load_answers(folder, model)
    flagged = a[a["verdict"].isin(["violation", "note"])].copy()
    last = latest(load_decisions(folder), model).set_index("ID")
    flagged["decision"] = flagged["ID"].map(last["decision"]).astype(object).fillna("")
    reviewed = flagged[flagged["decision"] != ""].copy()
    reviewed["agree"] = [agrees(v, d) for v, d in zip(reviewed["verdict"], reviewed["decision"])]
    lr = last.loc[last.index.intersection(reviewed["ID"])]

    def rate(g):
        return round(100 * g["agree"].mean(), 1) if len(g) else None

    def by(col, names=None):
        rows = []
        for key, g in reviewed.groupby(col):
            rows.append({"group": (names or {}).get(key, key), "reviewed": len(g), "agree": int(g["agree"].sum()),
                         "agreement_pct": rate(g)})
        return sorted(rows, key=lambda r: -r["reviewed"])

    changes = lr[lr["reviewed_lc_item"].ne("") & lr["reviewed_lc_item"].ne(lr["model_lc_item"])]
    pairs = (changes["model_lc_item"].map(LC_NAMES).fillna(changes["model_lc_item"]) + " → "
             + changes["reviewed_lc_item"].map(LC_NAMES).fillna(changes["reviewed_lc_item"])).value_counts()
    return {
        "items": len(a),
        "by_type": {t: int(n) for t, n in a["modality"].value_counts().items()},
        "violations": int(a["verdict"].eq("violation").sum()),
        "notes": int(a["verdict"].eq("note").sum()),
        "clear": int(a["verdict"].eq("clear").sum()),
        "errors": int(a["error"].ne("").sum()),
        "flagged": len(flagged),
        "flagged_pct": round(100 * len(flagged) / max(len(a), 1), 1),
        "approved": int(flagged["decision"].eq("approve").sum()),
        "rejected": int(flagged["decision"].eq("reject").sum()),
        "to_review": int(flagged["decision"].eq("").sum()),
        "agreement_pct": rate(reviewed),
        "agreement_by_type": by("modality"),
        "agreement_by_category": by("lc_item", LC_NAMES),
        "flags_by_category": [{"group": LC_NAMES.get(k, k), "key": k, "flagged": int(n)}
                              for k, n in flagged["lc_item"].value_counts().items()],
        "flags_by_type": [{"group": k, "flagged": int(n)} for k, n in flagged["modality"].value_counts().items()],
        "corrections": {
            "edited": int(lr["edited"].eq("yes").sum()),
            "category_changed": int(len(changes)),
            "score_changed": int((lr["reviewed_score"].ne("") & lr["reviewed_score"].ne(lr["model_score"])).sum()),
            "reason_changed": int((lr["reviewed_reason"].ne("")
                                   & lr["reviewed_reason"].str.strip().ne(lr["model_reason"].str.strip())).sum()),
            "top_category_changes": [{"change": k, "count": int(v)} for k, v in pairs.head(5).items()],
        },
        "prompt_versions": sorted(x for x in a["prompt_sha"].unique() if x),
        "model_ids": sorted(x for x in a["model_id"].unique() if x),
    }


def _fmt(x):
    if isinstance(x, float):
        return f"{int(x):,}" if x.is_integer() else f"{x:,.1f}"
    if isinstance(x, int):
        return f"{x:,}"
    return str(x)


@lru_cache(maxsize=8)
def _facts(folder, model, data_root, stamp):  # data_root is part of the cache key: a moved dataset is re-read
    d = RESULTS / folder
    items = pd.read_csv(items_path(d), dtype=str).fillna("")
    items = items.drop(columns=[c for c in ["label"] if c in items.columns])   # labels are never used
    preds = pd.read_csv(d / "predictions" / f"{model}.csv", dtype=str).fillna("")
    facts = compute_facts(items, preds, data_root or None)
    facts.pop("Screening results", None)
    return {title: {"columns": [t.index.name or ""] + [c if c != "value" else "" for c in t.columns],
                    "rows": [[str(i)] + [_fmt(x) for x in r] for i, r in zip(t.index, t.values.tolist())]}
            for title, t in facts.items()}


# ------------------------------------------------------------------ API
@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text()


@app.get("/api/config")
def config():
    paths = load_yaml("paths.yaml")
    info = model_info()
    out = []
    for f in results_folders():
        d = RESULTS / f
        models = []
        for k in available_models(d):
            p = d / "predictions" / f"{k}.csv"
            try:
                v = pd.read_csv(p, usecols=lambda c: c == "verdict", dtype=str)["verdict"]
                flagged = int(v.isin(["violation", "note"]).sum())
            except Exception:
                flagged = None
            models.append({"key": k, **info.get(k, {"name": k, "type": ""}), "flagged": flagged})
        try:
            n_items = sum(1 for _ in pd.read_csv(items_path(d), usecols=["ID"], dtype=str)["ID"])
        except Exception:
            n_items = None
        updated = max(p.stat().st_mtime for p in (d / "predictions").glob("*.csv"))
        decisions = decisions_file(f)
        root = dataset_root_for(d)
        out.append({"name": f, "items": n_items, "root": root, "root_ok": Path(root).is_dir() if root else False, "updated": datetime.fromtimestamp(updated, timezone.utc).isoformat(),
                    "reviewed": int(len(load_decisions(f).drop_duplicates(["ID", "model"]))) if decisions.exists() else 0,
                    "has_summary": any(d.glob("summary_*.md")), "models": models})
    return {"folders": out, "lc_names": LC_NAMES, "default_root": paths.get("dataset_root", "")}


class RootChange(BaseModel):
    folder: str
    root: str


@app.post("/api/dataset_root")
def set_dataset_root(c: RootChange):
    """Change where a dataset's images and videos are (when the dataset has moved)."""
    d = folder_path(c.folder)
    root = Path(c.root.strip()).expanduser()
    if not root.is_absolute() or not root.is_dir():
        raise HTTPException(400, f"folder not found on Ibex: {c.root}")
    write_info(d, root=root.resolve())
    _facts.cache_clear()
    return {"ok": True, "root": str(root.resolve()), "info": read_info(d)}


@app.get("/api/overview")
def overview(folder: str, model: str):
    d = folder_path(folder)
    data_root = dataset_root_for(d)
    p = d / "predictions" / f"{model}.csv"
    fig = review_figures(folder, model)
    summary_file = d / f"summary_{model}.md"
    summary = summary_file.read_text() if summary_file.exists() else ""
    facts = _facts(folder, model, data_root, (_mtime(p), _mtime(items_path(d))))
    return {**fig, "summary": summary, "facts": facts}


@app.get("/api/items")
def items(folder: str, model: str):
    a = load_answers(folder, model)
    flagged = a[a["verdict"].isin(["violation", "note"])]
    decs = load_decisions(folder)
    decs = decs[decs["model"] == model]
    last = decs.drop_duplicates(["ID"], keep="last").set_index("ID")
    out = []
    for _, r in flagged.iterrows():
        d = last.loc[r["ID"]] if r["ID"] in last.index else None
        history = decs[decs["ID"] == r["ID"]][["decision", "reviewed_lc_item", "reviewed_score",
                                               "edited", "comment", "time_utc"]].to_dict("records")
        out.append({
            "id": r["ID"], "type": r.get("modality", ""), "content": r["content"] if r.get("modality") == "text" else "",
            "file": r["content"] if r.get("modality") != "text" else "",
            "verdict": r["verdict"], "lc_item": r["lc_item"] or "none", "score": r["score"],
            "reason": r["reason"], "note": r["note"],
            "reasoning": json_list(r["reasoning"]), "evidence": json_list(r["evidence"]),
            "status": {"approve": "approved", "reject": "rejected"}.get(d["decision"], "") if d is not None else "",
            "review": None if d is None else {
                "decision": d["decision"], "lc_item": d["reviewed_lc_item"], "score": d["reviewed_score"],
                "reason": d["reviewed_reason"], "edited": d["edited"], "comment": d["comment"], "time": d["time_utc"]},
            "history": history,
        })
    return out


def _media_file(data_root, rel, kind):
    root = Path(data_root).resolve()
    rel = rel if kind != "video" or rel.startswith("videos/") else "videos/" + rel
    p = (root / rel).resolve()
    if root not in p.parents or not p.is_file():
        raise HTTPException(404, f"file not found: {root / rel}")
    return p


@app.get("/api/media")
def media(folder: str, file: str, type: str = "image"):
    return FileResponse(_media_file(dataset_root_for(folder_path(folder)), file, type))


@app.get("/api/frames")
def frames(folder: str, file: str, n: int = Query(4, ge=1, le=8)):
    """A few frames of a video as JPEGs (base64), for files the browser cannot play."""
    import base64

    import cv2
    p = _media_file(dataset_root_for(folder_path(folder)), file, "video")
    cap = cv2.VideoCapture(str(p))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    out = []
    for k in range(n):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (k + 1) / (n + 1)))
        ok, frame = cap.read()
        if ok:
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            out.append("data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode())
    cap.release()
    return out


class Decision(BaseModel):
    folder: str
    model: str
    id: str
    decision: str
    lc_item: str
    score: str
    reason: str
    comment: str = ""


@app.post("/api/decision")
def decision(d: Decision):
    if d.decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be approve or reject")
    a = load_answers(d.folder, d.model)
    row = a[a["ID"] == d.id]
    if row.empty:
        raise HTTPException(404, f"no item {d.id!r}")
    r = row.iloc[0]
    lc = d.lc_item if d.lc_item in LC_NAMES else (r["lc_item"] or "none")
    edited = lc != (r["lc_item"] or "none") or d.score != r["score"] or d.reason.strip() != r["reason"].strip()
    save_decision(d.folder, {
        "ID": d.id, "model": d.model, "decision": d.decision,
        "model_lc_item": r["lc_item"], "reviewed_lc_item": lc,
        "model_score": r["score"], "reviewed_score": d.score,
        "model_reason": r["reason"], "reviewed_reason": d.reason.strip(),
        "edited": "yes" if edited else "no", "comment": d.comment.strip(),
        "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    return {"ok": True, "edited": edited}


def _csv(df, name):
    return Response(df.to_csv(index=False), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/download/decisions")
def download_decisions(folder: str, model: str):
    a = load_answers(folder, model)
    last = latest(load_decisions(folder), model)
    extra = a[["ID", "modality", "verdict", "note", "reasoning", "evidence"]]
    return _csv(last.merge(extra, on="ID", how="left"), f"decisions_{folder}_{model}.csv")


def report_tables(folder, model):
    f = review_figures(folder, model)
    info = model_info().get(model, {"name": model, "type": ""})
    head = [("Dataset", folder), ("Model", f"{info['name']} ({info['type']})" if info["type"] else info["name"]),
            ("Prompt version", ", ".join(f["prompt_versions"]) or "-"),
            ("Created", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")),
            ("Review progress", f"{f['approved'] + f['rejected']} of {f['flagged']} flagged items reviewed")]
    counts = [("Items screened", f["items"]), ("Flagged (violations and notes)", f["flagged"]),
              ("Violations", f["violations"]), ("Notes", f["notes"]), ("Approved as prohibited", f["approved"]),
              ("Rejected as not prohibited", f["rejected"]), ("Still to review", f["to_review"])]
    c = f["corrections"]
    corr = [("Answers edited by reviewers", c["edited"]), ("Category changed", c["category_changed"]),
            ("Score changed", c["score_changed"]), ("Reason changed", c["reason_changed"])]
    return f, head, counts, corr


@app.get("/api/report.csv")
def report_csv(folder: str, model: str):
    f, head, counts, corr = report_tables(folder, model)
    rows = [{"section": "Report", "item": k, "value": v} for k, v in head]
    rows += [{"section": "Counts", "item": k, "value": v} for k, v in counts]
    rows += [{"section": "Agreement", "item": "Overall", "value": f["agreement_pct"]}]
    rows += [{"section": "Agreement by type", "item": r["group"], "value": r["agreement_pct"],
              "reviewed": r["reviewed"]} for r in f["agreement_by_type"]]
    rows += [{"section": "Agreement by category", "item": r["group"], "value": r["agreement_pct"],
              "reviewed": r["reviewed"]} for r in f["agreement_by_category"]]
    rows += [{"section": "Corrections", "item": k, "value": v} for k, v in corr]
    rows += [{"section": "Most common category changes", "item": r["change"], "value": r["count"]}
             for r in f["corrections"]["top_category_changes"]]
    return _csv(pd.DataFrame(rows), f"review_report_{folder}_{model}.csv")


@app.get("/api/report.pdf")
def report_pdf(folder: str, model: str):
    from reportlab.graphics.charts.barcharts import HorizontalBarChart
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    teal, orange, ink, grey = (colors.HexColor(x) for x in ("#00A6AA", "#F18F00", "#1F2A2E", "#80715D"))
    f, head, counts, corr = report_tables(folder, model)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=14 * mm, bottomMargin=12 * mm)
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=22, textColor=ink, spaceAfter=4)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=10.5, textColor=teal, spaceBefore=7, spaceAfter=3)
    small = ParagraphStyle("s", fontName="Helvetica", fontSize=8.5, leading=12, textColor=grey)

    def table(rows, widths, bold_first=False):
        t = Table([[str(a), str(b)] for a, b in rows], colWidths=widths)
        t.setStyle(TableStyle([
            ("FONT", (0, 0), (-1, -1), "Helvetica", 9), ("TEXTCOLOR", (0, 0), (-1, -1), ink),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("LINEBELOW", (0, 0), (-1, -2), 0.3, colors.HexColor("#E3E3E0")),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]))
        return t

    story = [Paragraph("Review report", h1),
             Paragraph(" · ".join(f"{k}: {v}" for k, v in head), small), Spacer(1, 5)]
    agree = "-" if f["agreement_pct"] is None else f"{f['agreement_pct']}%"
    kpi = Table([[str(f["flagged"]), str(f["approved"] + f["rejected"]), agree, str(f["corrections"]["edited"])],
                 ["flagged items", "reviewed", "agreement with the model", "answers edited"]],
                colWidths=[44 * mm] * 4)
    kpi.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 18), ("FONT", (0, 1), (-1, 1), "Helvetica", 8),
        ("TEXTCOLOR", (0, 0), (-1, 0), teal), ("TEXTCOLOR", (0, 1), (-1, 1), grey),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3F8F8")), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, 0), 7), ("BOTTOMPADDING", (0, 1), (-1, 1), 7)]))
    left = table(counts, [62 * mm, 20 * mm])
    right = table(corr + [(r["change"], r["count"]) for r in f["corrections"]["top_category_changes"]],
                  [72 * mm, 14 * mm])
    two = Table([[Paragraph("Counts", h2), Paragraph("Corrections by reviewers", h2)], [left, right]],
                colWidths=[88 * mm, 90 * mm])
    two.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story += [kpi, two]

    cats = [r for r in f["agreement_by_category"] if r["agreement_pct"] is not None][:7]
    story.append(Paragraph("Agreement with the model, by LC 2.7 category (% of reviewed items)", h2))
    if cats:
        d = Drawing(178 * mm, 12 + 13 * len(cats))
        ch = HorizontalBarChart()
        ch.x, ch.y, ch.width, ch.height = 62 * mm, 4, 100 * mm, 13 * len(cats)
        ch.data = [[r["agreement_pct"] for r in reversed(cats)]]
        ch.categoryAxis.categoryNames = [f"{r['group']} ({r['reviewed']})" for r in reversed(cats)]
        ch.categoryAxis.labels.fontSize, ch.categoryAxis.labels.fontName = 8, "Helvetica"
        ch.categoryAxis.labels.dx, ch.categoryAxis.labels.boxAnchor = -4, "e"
        ch.valueAxis.valueMin, ch.valueAxis.valueMax, ch.valueAxis.valueStep = 0, 100, 25
        ch.valueAxis.labels.fontSize, ch.valueAxis.labels.fontName = 7, "Helvetica"
        ch.bars[0].fillColor, ch.bars[0].strokeColor = teal, None
        ch.barLabelFormat, ch.barLabels.fontSize, ch.barLabels.dx = "%.0f%%", 7, 10
        ch.barLabels.fontName = "Helvetica"
        d.add(ch)
        story.append(d)
    else:
        story.append(Paragraph("No items reviewed yet.", small))
    story.append(Paragraph("Agreement by content type", h2))
    story.append(table([(r["group"], "-" if r["agreement_pct"] is None else f"{r['agreement_pct']}%  "
                         f"({r['reviewed']} reviewed)") for r in f["agreement_by_type"]] or [("-", "-")],
                       [62 * mm, 40 * mm]))
    story += [Spacer(1, 8), Paragraph(
        "Agreement: the reviewer approved a violation as prohibited, or rejected a note as not prohibited. "
        "Corrections compare the reviewer's latest category, score and reason with the model's answer.", small)]
    doc.build(story)
    return Response(buf.getvalue(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="review_report_{folder}_{model}.pdf"'})


@app.get("/api/download/overview")
def download_overview(folder: str, model: str):
    o = overview(folder, model)
    rows = [{"section": "Totals", "group": k, "value": o[k]} for k in
            ["items", "violations", "notes", "clear", "flagged", "to_review", "approved", "rejected", "errors"]]
    rows += [{"section": "Flags by category", "group": r["group"], "value": r["flagged"]} for r in o["flags_by_category"]]
    rows += [{"section": "Flags by type", "group": r["group"], "value": r["flagged"]} for r in o["flags_by_type"]]
    for title, t in o["facts"].items():
        rows += [{"section": f"Dataset · {title}", "group": r[0], "value": " | ".join(r[1:])} for r in t["rows"]]
    return _csv(pd.DataFrame(rows), f"overview_{folder}_{model}.csv")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.exception_handler(HTTPException)
def http_error(_, exc):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


if __name__ == "__main__":
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8700)
    ap.add_argument("--host", default="0.0.0.0")
    args = ap.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
