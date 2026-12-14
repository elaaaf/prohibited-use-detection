# Review dashboard

A web dashboard for checking what the AI model flagged. It has two pages:

- **Overview**: totals, review progress, agreement with the model, flags by LC 2.7
  category, the AI summary of the dataset, and dataset facts. Exports the review report.
- **Review queue**: every flagged item with the content, the model's answer and reasoning,
  and the reviewer's decision.

Everything runs on Ibex: images, videos and decisions never leave the cluster. Labels are
never used, so it works for any dataset.

## Start it

From the repo root on Ibex (tools environment installed, see the main README):

```bash
sbatch slurm/dashboard.sh
cat results/logs/dashboard_<jobid>.out
```

The log prints:
1. An `ssh -N -L ...` command. Run it **on your laptop** in a new terminal and leave it open.
2. An address like `http://localhost:8731`. Open it in your browser.

It stays up for 8 hours, or until `scancel <jobid>`.

To run it by hand instead: `python dashboard/server.py --port 8700`.

## Top bar

- **Overview / Review queue**: switch pages (also the icons on the left).
- **Dataset**: any folder under `results/` with `items.csv` and model answers.
- **Model**: every model with answers in that folder, shown with its **name and type** from
  `configs/models.yaml`. Nothing about the model is fixed in the code: add a model there,
  run it, and it appears here.
- **⚙ Settings** (bottom left): the dataset folder where images and videos are stored.
  It starts from `dataset_root` in `configs/paths.yaml` and is remembered in your browser.

## Overview

| Part | Shows |
| --- | --- |
| Cards | items screened (by type), flagged for review (violations and notes), reviewed (approved and rejected), agreement with the model |
| Review status | donut and bars: approved, rejected, to review |
| Flags by category | one column per LC 2.7 category |
| AI summary | written by the model on a GPU (see below) |
| Dataset facts | composition, sources, dataset categories, text length and common words, image sizes, video lengths, missing files, duplicates |

**Downloads**: decisions (CSV) and the overview (CSV).
**Export review report**: a one-page **PDF** or the same figures as **CSV**:
review progress, counts, agreement with the model (overall, by category, by type), and
reviewers' corrections (category, score and reason changes, most common category changes).

**Agreement** means the reviewer approved a violation as prohibited, or rejected a note as
not prohibited.

### The AI summary

Written by `evaluation/summarise.py` on a GPU. `slurm/run_model.sh` writes it at the end of
every run; to write it again on its own: `sbatch slurm/summarise.sh <results folder>`.

## Review queue

**Filters** (top): To review / Reviewed / All; all verdicts, violations or notes; type;
LC 2.7 category; minimum score. **Sort**: highest score first, violations first and notes
last, lowest score first, by type, or by ID.

**The item** (left): the text, image or video (with four frames underneath, since some
video formats do not play in browsers). In text, the words that made the model flag the
item are **highlighted**.

**The model's card** (right): "*model name* says", the model type, verdict, score, category,
reason, note, evidence, and **Model reasoning** (click to open): the model's short steps
from what it saw to its verdict.

**Your review**: starts the same as the model's answer. Only if something is wrong, click
**Edit**, change the category, score or reason, and click **Done editing**. **Reset** goes
back to the model's answer. Add an optional comment, then **Approve** (it is prohibited) or
**Reject** (false alarm). It saves straight away (a short message confirms it) and moves on.
To change a decision later, open it from **Reviewed** and choose again; the latest decision counts.

**Items in this view** (bottom): the filtered list; click a row to open it. Keys: ← → move
between items.

## Where decisions go

`results/<folder>/reviews/decisions.csv`, one row per decision; the latest row for an item
counts. Columns: `ID, model, decision, model_lc_item, reviewed_lc_item, model_score,
reviewed_score, model_reason, reviewed_reason, edited, comment, time_utc`.

## Files

- `dashboard/server.py`: the web server and its small API.
- `dashboard/static/`: the page (`index.html`, `styles.css`, `app.js`), in KAUST colours.
- `slurm/dashboard.sh`: starts it on an Ibex compute node.
