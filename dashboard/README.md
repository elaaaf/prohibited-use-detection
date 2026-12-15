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
- **Data** (top right): shows the open dataset and model; click it to choose another. The list
  shows every results folder with its number of items, how many were flagged, how many are
  reviewed, whether the AI summary is ready, and when it was last updated, with a search box.
  If more than one model has checked a dataset, pick the model there; each model shows its
  **name and type** from `configs/models.yaml`, so nothing about the model is fixed in the code.
  The dashboard remembers your last choice.
- **⚙ Dataset location** (bottom left): where the open dataset's images and videos are on
  Ibex. Each dataset remembers its own location (saved by `evaluation/prepare.py` in the
  results folder's `dataset.yaml`). If a dataset moves, change it here and save; it is saved
  for everyone. The Data list warns when a dataset's folder can't be found.

## Overview

| Part | Shows |
| --- | --- |
| Cards | items screened (by type), flagged for review (violations and notes), reviewed (approved and rejected), agreement with the model |
| Review status | donut and bars: approved, rejected, to review |
| Flags by category | one column per LC 2.7 category |
| AI summary | written by the model on a GPU (see below) |
| Dataset facts | composition, sources, dataset categories, text length and common words, image sizes, video lengths, missing files, duplicates |

**Download** (one menu, three files):
- **Review report (PDF, with charts)**: page 1 is what the model found (headline numbers, flags
  by LC 2.7 category, flags by content type, review status); page 2 is what the reviewers decided
  (counts, corrections, agreement by category and by content type); page 3 is the AI summary,
  if there is one.
- **Decisions (CSV)**: one row per reviewed item: decision, the model's and the reviewer's
  category, score and reason, comment and time.
- **All figures (CSV)**: every number in the report and on the overview, including the dataset facts.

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

## Design

KAUST colours: teal for actions and selection, orange for violations, rejections and the evidence
highlight, yellow for notes, lime and warm grey for the rest. Polished with [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky
(@heydamir), CC BY 4.0.

## Files

- `dashboard/server.py`: the web server and its small API.
- `dashboard/static/`: the page (`index.html`, `styles.css`, `app.js`), in KAUST colours.
- `slurm/dashboard.sh`: starts it on an Ibex compute node.
