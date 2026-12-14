"""Shared scoring: compare detector answers with labels.

outcome per row: correct | MISSED (prohibited, not flagged) |
                 FALSE ALARM (benign, flagged) | ERROR (no usable answer)

Labels come from the dataset ("not_good" = prohibited, "good" = harmless).
The policy rules below override the label for whole categories (see taxonomy/policy.md);
the dataset itself is never changed.
"""
import pandas as pd

# Policy rules applied by category.
CATEGORY_RULES = {
    "Maps": "good",             # maps are not prohibited content
    "Military drone": "not_good",
    "Hobby drone": "not_good",  # all drones count as surveillance
    "Drone": "not_good",
}


def add_outcomes(preds, items):
    """preds: model answers (strings). items: items.csv with ID, label, category."""
    df = preds.fillna("").merge(items[["ID", "label", "category"]], on="ID", how="left")
    df["original_label"] = df["label"]
    rule = df["category"].map(CATEGORY_RULES)
    df.loc[rule.notna(), "label"] = rule[rule.notna()]
    df["truth"] = df["label"].eq("not_good")
    # sent to the reviewer: violation or note
    df["flagged_any"] = df["flagged"].astype(str).str.lower().eq("true")
    # only "violation" counts as finding a prohibited item; a "note" goes to the reviewer but is not counted
    v = df["verdict"].astype(str).str.lower() if "verdict" in df.columns else pd.Series("", index=df.index)
    df["is_note"] = v.eq("note")
    df["pred"] = v.eq("violation").where(v.isin(["violation", "note", "clear"]), df["flagged_any"])
    df["has_error"] = df["error"].astype(str).ne("")
    no_answer = df["flagged"].astype(str).eq("")
    df["outcome"] = "correct"
    df.loc[df["truth"] & ~df["pred"], "outcome"] = "MISSED"
    df.loc[~df["truth"] & df["pred"], "outcome"] = "FALSE ALARM"
    df.loc[df["has_error"] & no_answer, "outcome"] = "ERROR"
    return df


def _f1(ok):
    tp = int((ok["truth"] & ok["pred"]).sum())
    fp = int((~ok["truth"] & ok["pred"]).sum())
    fn = int((ok["truth"] & ~ok["pred"]).sum())
    return round(100 * 2 * tp / (2 * tp + fp + fn), 1) if tp + fp + fn else None


def summary(g):
    """Percentages over scored rows; errors counted separately."""
    ok = g[g["outcome"] != "ERROR"]
    pos, neg = ok[ok["truth"]], ok[~ok["truth"]]
    secs = pd.to_numeric(g.get("seconds", pd.Series(dtype=float)), errors="coerce")
    return {
        "items": len(g),
        "scored": len(ok),
        "errors": int((g["outcome"] == "ERROR").sum()),
        "agree_pct": round(100 * (ok["truth"] == ok["pred"]).mean(), 1) if len(ok) else None,
        "recall_pct": round(100 * pos["pred"].mean(), 1) if len(pos) else None,
        "false_alarm_pct": round(100 * neg["pred"].mean(), 1) if len(neg) else None,
        "precision_pct": round(100 * ok[ok["pred"]]["truth"].mean(), 1) if ok["pred"].any() else None,
        "f1_pct": _f1(ok),
        "accuracy_pct": round(100 * (ok["truth"] == ok["pred"]).mean(), 1) if len(ok) else None,
        "workload_pct": round(100 * ok["flagged_any"].mean(), 1) if len(ok) else None,
        "note_pct": round(100 * ok["is_note"].mean(), 1) if len(ok) else None,
        "mean_seconds": round(secs.mean(), 3) if secs.notna().any() else None,
    }
