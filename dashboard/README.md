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

### Share the dashboard with another reviewer

One dashboard job can serve several people at once: everyone opens it through their own SSH
tunnel to the same node and port. Nothing else is needed on Ibex.

1. **You** start the dashboard as above (`sbatch slurm/dashboard.sh`) and open its log.
2. The log has a **TO SHARE IT** part with an `ssh` line. Send it to the other person. They
   run it **on their own laptop**, with **their own Ibex username** in place of
   `THEIR_IBEX_USERNAME`, enter their own Ibex password and leave the window open.
3. They open the same address, for example `http://localhost:8734`, and choose the run under **Data**.

- **They need an Ibex account.** The tunnel goes through the Ibex login node, so it only
  works for someone who can log in to Ibex. They do **not** need access to your files: the
  dashboard runs as you and reads your `results/` and dataset.
- **Decisions are shared.** Both reviewers save to the same `reviews/decisions.csv`, and the
  latest decision for an item counts. Split the work (for example by type or category
  with the filters), so you do not decide the same item twice. The file does not record
  who made each decision.
- **The link works while the job runs:** 8 hours, or until `scancel JOB_ID`. For a longer
  session, change `#SBATCH --time=08:00:00` at the top of `slurm/dashboard.sh`. If the job
  ends, start it again and send the new `ssh` line: the node and port change every time.
- **The dashboard has no password.** Anyone logged in to Ibex who knows the node and port
  could open it. Send the `ssh` line only to the person you are sharing with, and stop the
  job (`scancel JOB_ID`) when you are done.

## Choosing the data

- **Data** (top right) shows the open run and model. Click it to choose another: the list
  shows each run's items, flagged, reviewed, whether the AI summary is ready, and when it was
  last updated, with a search box. If more than one model checked a run, choose the model
  there. The dashboard remembers your last choice.
- **Dataset location** (gear icon, bottom left) shows where the open run's images and videos
  are. If the dataset moves, change it here and save; it is saved for everyone. The Data list
  warns when a run's folder can't be found.
- **Samples** page (Check 5 sample inspection, no model needed): type a Hugging Face dataset
  (`owner/name`) and the number of samples; the page shows the dataset's size and the Check 5
  sample size (1% up to 10,000 records, 0.1% above) as a suggestion. **Start sampling**
  streams the records into `results/<run name>/`; they appear on the page as they arrive,
  with the log in the **console** beside the form (and in the dashboard job's log). Click a
  sample to open it large, ← → to move. **Stop** keeps what was sampled so far. The **Sample**
  list reopens earlier samples. The token box is only for gated or private datasets: the
  token is used for that download and never saved or logged. To check the sample with the
  model afterwards: `sbatch slurm/run_model.sh <run name>`. The dashboard's node needs
  internet access for this.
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
