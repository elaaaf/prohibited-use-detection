# Review dashboard

A web page for checking what the AI model flagged.

- **Overview**: the numbers, the charts, the AI summary of the dataset, and the downloads.
- **Review queue**: each flagged item, the model's answer, and the reviewer's decision.

Everything runs on Ibex: images, videos and decisions never leave the cluster. It does not
use labels, so it works for any dataset.

## Start it

**On Ibex**, from the repo folder:

```bash
sbatch slurm/dashboard.sh
cat results/logs/dashboard_JOB_ID.out      # JOB_ID = the number sbatch printed
```

**On your laptop**, open a new terminal, paste the `ssh -N -L ...` line from the log, enter
your password, and leave the window open.

**In your browser**, open the address from the log, for example `http://localhost:8734`.

It stays up for 8 hours, or until `scancel JOB_ID`. To run it by hand instead:
`python dashboard/server.py --port 8700`.

## Choosing the data

- **Data** (top right) shows the open run and model. Click it to choose another: the list
  shows each run's items, flagged, reviewed, whether the AI summary is ready, and when it was
  last updated, with a search box. If more than one model checked a run, choose the model
  there. The dashboard remembers your last choice.
- **Dataset location** (gear icon, bottom left) shows where the open run's images and videos
  are. If the dataset moves, change it here and save; it is saved for everyone. The Data list
  warns when a run's folder can't be found.
- **Sample a Hugging Face dataset** (download icon, bottom left): type the dataset name
  (`owner/name`), a Hugging Face token if the dataset is gated or private, and a run name.
  It streams a random sample sized by Check 5 into `results/<run name>/` and shows its
  progress. The token is used for that download only: it is not saved or logged. Then run
  the model on it (`sbatch slurm/run_model.sh <run name>`); it appears under **Data** once
  the model has finished. The dashboard's node needs internet access for this.
- Model names and types come from `configs/models.yaml`, so nothing about the model is fixed
  in the code.

## Overview

| Part | Shows |
| --- | --- |
| Cards | items screened (by type), flagged for review (violations and notes), still to review, agreement with the model |
| Flags by LC 2.7 category | one column per category |
| Review status | approved, rejected and still to review |
| AI summary | a written summary of the dataset, by the model |
| Dataset facts | composition, sources, dataset categories, text length and common words, image sizes, video lengths, missing files, duplicates |

**Agreement** means the reviewer approved a violation, or rejected a note.

**Download** has three files:

- **Review report (PDF, with charts)**: page 1 is what the model found (headline numbers,
  flags by category and by type, review status); page 2 is what the reviewers decided (counts,
  corrections, agreement by category and by type); page 3 is the AI summary, if there is one.
- **Decisions (CSV)**: one row per reviewed item: the decision, the model's and the reviewer's
  category, score and reason, the comment and the time.
- **All figures (CSV)**: every number in the report and on the overview, including the dataset facts.

The AI summary is written at the end of every model run. To write it again on its own:
`sbatch slurm/summarise.sh RUN` (`RUN` = the results folder name).

## Review queue

1. **Filter** (top): to review, reviewed or all; verdict; type; category; minimum score.
   **Sort** by score, verdict (violations first), type or ID.
2. **Look at the item** (left): the text, image or video. In text, the words that made the
   model flag it are **highlighted**. Videos also show four frames, because some formats do not
   play in browsers.
3. **Read the model's answer** (right): verdict, score, category, reason, note, evidence, and
   **Model reasoning** (click to open): its short steps from what it saw to its verdict.
4. **Decide** in **Your review**. It starts as the model's answer. If something is wrong,
   click **Edit**, change the category, score or reason, then **Done editing** (**Reset** goes
   back to the model's answer). Add a comment if useful, then click **Approve** (prohibited)
   or **Reject** (false alarm). It saves straight away and moves to the next item.

To change a decision later, open the item from **Reviewed** and choose again; the latest
decision counts. **Items in this view** (bottom) lists the filtered items with the reviewer's
category and score where they changed them; click a row to open it. The ← → keys move between
items.

## Where decisions are saved

`results/RUN/reviews/decisions.csv`, one row per decision; the latest row for an item counts.
The model's own answer is always kept next to the reviewer's. Columns: `ID, model, decision,
model_lc_item, reviewed_lc_item, model_score, reviewed_score, model_reason, reviewed_reason,
edited, comment, time_utc`.

## Files

- `dashboard/server.py`: the web server.
- `dashboard/static/`: the page (`index.html`, `styles.css`, `app.js`).
- `slurm/dashboard.sh`: starts it on an Ibex node.

Design: KAUST colours (teal for actions, orange for violations and the evidence highlight,
yellow for notes, lime and warm grey for the rest). Polished with
[unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky (@heydamir), CC BY 4.0.
