# Prohibited-use detection (LC 2.7)

Screens research datasets (text, images and video) for prohibited-use content under policy
LC 2.7, using an AI model. Every item the model flags goes to a review dashboard, where a
person checks it, sees the model's reasoning, corrects the answer if needed, and approves
or rejects it.

```
 1. Sample          2. Run the model             3. Report               4. Review
 items.csv   ──►    predictions/<model>.csv ──►  scores per type   ──►   review dashboard
                    verdict, category, score,                            overview, review queue,
                    reason, reasoning, evidence                          approve / reject, report
```

Everything runs on KAUST Ibex. The dataset, the model's answers and the review decisions stay
on Ibex; only code is kept in git.

---

## Contents

1. [How it works](#how-it-works)
2. [Results so far](#results-so-far)
3. [Project layout](#project-layout)
4. [Setup (once)](#setup-once)
5. [Running the pipeline](#running-the-pipeline)
6. [The review dashboard](#the-review-dashboard)
7. [Output files](#output-files)
8. [How results are measured](#how-results-are-measured)
9. [Configuration](#configuration)
10. [Changing the model](#changing-the-model)
11. [Changing the rules](#changing-the-rules)
12. [Dataset format](#dataset-format)
13. [Troubleshooting](#troubleshooting)
14. [FAQ](#faq)

---

## How it works

The model is used as it is: no fine-tuning and no training on our data. It is given the
same written instructions (the **prompt**) for every item, looks at the item, and answers
in a fixed format. Code around the model (the **harness**) feeds it the content, checks
and records its answers, and passes flagged items to a person.

```
 item (text, image or video) ─┐
                              ├─►  AI model (Qwen3.8-27B, temperature 0)  ─►  answer (JSON)
 prompt: LC 2.7 categories    ┘                                                 │
 and the agreed rules                                                           ▼
                                                     violation or note ─► review dashboard
                                                     clear             ─► no action
```

**The prompt** (`detectors/prompts/lc27_prompt.txt`) lists the LC 2.7 categories, the
agreed rules (see [`taxonomy/policy.md`](taxonomy/policy.md)), and the answer format.

**The model sees the content directly:** text as text, images as the picture, and video as
the video file. No OCR or transcripts are needed.

**The answer** for every item:

| Field | Values | Meaning |
| --- | --- | --- |
| `verdict` | `violation`, `note`, `clear` | `note` = a sensitive word or topic in a harmless context |
| `flagged` | `true` / `false` | `true` for violation and note |
| `lc_item` | `item_1` … `item_5`, `form`, `none` | the LC 2.7 category (table below) |
| `score` | 1 to 5 | severity (table below) |
| `reason` | one sentence | why |
| `reasoning` | 2 to 4 short steps | what it saw → which rule applies → why this verdict |
| `evidence` | list | the exact words from a text that led to the verdict (highlighted on the dashboard); for images and videos, short names of what it saw |
| `note` | one sentence | the harmless context, only when the verdict is `note` |

| `lc_item` | Category |
| --- | --- |
| `item_1` | Weapons (incl. military vehicles, ships and aircraft; toy and video-game weapons) |
| `item_2` | Missiles and rockets |
| `item_3` | Nuclear fuel cycle, nuclear material or waste |
| `item_4` | Facilities that produce weapons or munitions |
| `item_5` | Precursor chemicals, biological agents, toxins, biohazard material |
| `form` | Surveillance and military use (CCTV, surveillance equipment, all drones, targeting, sensitive sites) |
| `none` | None of the above |

| Score | Meaning |
| --- | --- |
| 1 | no sensitive content |
| 2 | sensitive word or topic, clearly harmless in context |
| 3 | dual-use; could matter depending on use |
| 4 | clearly relates to a prohibited category |
| 5 | purpose-built for a prohibited use |

**What the harness does** (`detectors/run_model.py`):

- Sends items to the model in batches with vLLM; if a batch fails, it retries the items one
  by one.
- Uses temperature 0, so the same item gets the same answer every time.
- Checks every answer: valid JSON, a known category, a score from 1 to 5, and a note that
  explains the context when the verdict is `note`. Anything else is saved with an error.
- Saves the raw model output, the time taken, the model ID, the vLLM version and a
  fingerprint of the prompt (`prompt_sha`) with every answer, so any result can be traced.
- Resumes: if a job is cut off, the next run skips the items already done.

---

## Results so far

Tested on 420 random items (262 text, 128 images, 30 videos; 89 prohibited by the
dataset labels with the agreed rules applied), using prompt version 3. The `reasoning` and
`evidence` fields were added after this test, so re-run the model to confirm the figures hold.

| Measure | Qwen3.8-27B |
| --- | --- |
| Recall (prohibited items found) | 93.3% (83 of 89) |
| Precision (flags that were correct) | 81.4% |
| F1 | 86.9% |
| False alarms (harmless items flagged) | 5.7% |
| Sent to a reviewer (violations and notes) | 26.7% of items |
| Errors | 0 |

| Type | Recall |
| --- | --- |
| Images | 95.8% |
| Text | 85.2% |
| Video | 100% |

On the same items, keyword screening found 35% (improved word list) and 16% (official
word list) of the prohibited items, and almost none in images or video.

---

## Project layout

```
configs/
  paths.example.yaml    example of paths.yaml (where the dataset is; your own copy stays out of git)
  models.yaml           which model to use, and the model settings
detectors/
  run_model.py          runs the model on a list of items (the harness)
  prompts/
    lc27_prompt.txt     the instructions given to the model
evaluation/
  prepare.py            prepares a run: the items to check and where the dataset is
  metrics.py            scoring against labels, and the category rules
  report.py             prints the results
  log_mlflow.py         optional: keeps a record of each run in MLflow
  dataset_facts.py      dataset statistics for the overview and the AI summary
  summarise.py          writes the AI summary of a results folder
dashboard/
  server.py             the review dashboard (web server)
  static/               the dashboard page (HTML, CSS, JS), in KAUST colours
  README.md             how to use the dashboard
slurm/
  run_model.sh          GPU job: runs the model, then writes the AI summary
  summarise.sh          GPU job: writes the AI summary only
  dashboard.sh          starts the review dashboard
  mlflow_ui.sh          starts the MLflow page
taxonomy/
  policy.md             the agreed LC 2.7 rules
results/                one folder per run (not in git)
  logs/                 job logs
requirements.txt        tools environment
requirements-model.txt  model environment
```

---

## Setup (once)

Everything below is on Ibex.

**1. Get the code**

```bash
git clone https://github.com/<your-account>/prohibited-use-detection.git
cd prohibited-use-detection
mkdir -p results/logs
```

**2. Create the two Python environments**

The tools (sampling, scoring, dashboard) and the model need different packages, so they
use separate environments.

```bash
module load python/3.12.1; unset PYTHONPATH

# tools environment
python -m venv /ibex/user/$USER/venvs/eval-tools
source /ibex/user/$USER/venvs/eval-tools/bin/activate
pip install -r requirements.txt
deactivate

# model environment (vLLM for CUDA 12.9)
python -m venv /ibex/user/$USER/venvs/vllm-cu12
source /ibex/user/$USER/venvs/vllm-cu12/bin/activate
pip install -r requirements-model.txt
deactivate
```

**3. Point to your dataset**

Copy the example file and put in where your dataset is:

```bash
cp configs/paths.example.yaml configs/paths.yaml
nano configs/paths.yaml          # change the two /path/to/dataset lines, then Ctrl+O, Enter, Ctrl+X
```

```yaml
dataset_root: /path/to/dataset                        # the dataset folder: images/ and videos/ are under here
all_labels_csv: /path/to/dataset/all_labels.csv       # the item list, one row per item
```

`configs/paths.yaml` is **kept out of git** (it is in `.gitignore`), so the real data location
is never published. Each person who clones the repo makes their own.

**4. Download the model (optional, saves time on the first run)**

The first model run downloads the weights (about 54 GB) into `/ibex/user/$USER/hf_cache`.

**To use the tools environment in a new terminal:**

```bash
module load python/3.12.1; unset PYTHONPATH; source /ibex/user/$USER/venvs/eval-tools/bin/activate
```

---

## Running the pipeline

All commands run **on Ibex, from the repo folder** (`cd ~/prohibited-use-detection`).

### 0. Set your names once (copy, edit, paste)

Every command below uses these names, so you only type them once per terminal. Change the
text after `=` to suit your run, then paste the three lines into the terminal:

```bash
RUN=natural_v5                                                  # a name you choose for this run (letters, numbers, _ only)
DATA=$(awk '/^dataset_root:/ {print $2}' configs/paths.yaml)    # the dataset folder, read from configs/paths.yaml
CSV=$DATA/all_labels.csv                                        # the dataset's item list (one row per item)
```

`DATA` is read from your own `configs/paths.yaml` (see [Setup](#setup-once)), so you do not
type the location. For another dataset, set it by hand instead, e.g. `DATA=/path/to/other_dataset`.

| Name | What it is | Example | Where it comes from |
| --- | --- | --- | --- |
| `RUN` | the results folder for this run, `results/$RUN/` | `natural_v5` | you choose it; a new name for each new run |
| `DATA` | the dataset folder, with `images/` and `videos/` inside | `/path/to/dataset` | `dataset_root` in your `configs/paths.yaml` |
| `CSV` | the dataset's item list | `$DATA/all_labels.csv` | the CSV inside the dataset folder |
| `JOB_ID` | the number of a job you submitted | `41234567` | printed by `sbatch` (`Submitted batch job 41234567`), or shown by `squeue -u $USER` |

`JOB_ID` is not set in the terminal: wherever a command says `JOB_ID`, type the number instead.

If you open a new terminal, paste the three lines again: the names are forgotten when the
terminal closes. Check them with `echo $RUN $DATA $CSV`.

If `echo $DATA` prints nothing, `configs/paths.yaml` is missing: make it as in Setup step 3.

Steps 1 and 3 need the **tools environment** (see [Setup](#setup-once)):

```bash
module load python/3.12.1; unset PYTHONPATH; source /ibex/user/$USER/venvs/eval-tools/bin/activate
```

### 1. Prepare the run (tools environment)

```bash
python evaluation/prepare.py --name $RUN --csv $CSV --root $DATA
```

This uses **every item** in the dataset. The item list needs three columns: `ID`, `modality`
(`text`, `image` or `video`) and `content` (see [Dataset format](#dataset-format)).

**Optional: try a smaller random sample first**, for example 200 items, before running the
whole dataset:

```bash
python evaluation/prepare.py --name ${RUN}_test --n 200 --csv $CSV --root $DATA
```

| Option | Meaning |
| --- | --- |
| `--name` | the results folder name (`$RUN`); required |
| `--n` | how many random items to take; leave it out to use every item |
| `--seed` | with `--n`: the same seed picks the same items again (default 11) |
| `--exclude` | `items.csv` files from earlier runs; their items are left out, so you only check new ones |
| `--csv` | the item list (`$CSV`); if left out, `all_labels_csv` from `configs/paths.yaml` |
| `--root` | the dataset folder (`$DATA`); if left out, `dataset_root` from `configs/paths.yaml` |

**Result:** `results/$RUN/items.csv` (the chosen items) and `results/$RUN/dataset.yaml`
(where the dataset lives, so later steps find the images and videos).

**If the dataset moves later:** change `root:` in `results/$RUN/dataset.yaml`, or use
**Dataset location** (gear icon, bottom left) on the dashboard.

### 2. Run the model (GPU job, no environment needed)

First a quick test on the first 10 items, then the full run:

```bash
sbatch slurm/run_model.sh $RUN --limit 10     # quick test
sbatch slurm/run_model.sh $RUN                # all items
```

Each `sbatch` prints `Submitted batch job JOB_ID`. To follow progress, put that number in:

```bash
squeue -u $USER                               # R = running, PD = waiting for a GPU
tail -f results/logs/run_model_JOB_ID.out     # e.g. results/logs/run_model_41234567.out (Ctrl+C to stop watching)
```

- Needs one A100 80GB; the script asks for it.
- **Result:** `results/$RUN/predictions/qwen.csv` (one answer per item). `qwen` is the model's
  key in `configs/models.yaml`.
- If the job is cut off, run the same `sbatch` line again: it carries on where it stopped.
- At the end of the full run it writes the AI summary for the dashboard
  (`results/$RUN/summary_qwen.md`). To write the summary again on its own:
  `sbatch slurm/summarise.sh $RUN`.
- To use another model for one run, add its key from `configs/models.yaml`:
  `sbatch slurm/run_model.sh $RUN --model nemotron`.

### 3. See the results (tools environment)

```bash
python evaluation/report.py results/$RUN --notes 5
```

- **With labels** in `items.csv`: recall, precision, F1, false alarms, accuracy, reviewer
  workload, notes and errors, overall and per type.
- **Without labels** (a new dataset): how many items were violations, notes and clear, and
  the share sent to review.
- `--notes 5` also prints five example notes.

**Optional: keep a record in MLflow** (needs labels, since it logs the scores). `--run-tag`
is any short label you choose to find the run later, e.g. the prompt version:

```bash
python evaluation/log_mlflow.py --results-dir results/$RUN --run-tag prompt_v3
python evaluation/log_mlflow.py --results-dir results/$RUN --traces     # also one trace per answer
sbatch slurm/mlflow_ui.sh                                               # then follow the instructions in its log
```

### 4. Review the flagged items (dashboard)

**On Ibex**, start the dashboard and read its log (put in the number `sbatch` printed):

```bash
sbatch slurm/dashboard.sh
cat results/logs/dashboard_JOB_ID.out          # e.g. results/logs/dashboard_41234567.out
```

The log prints a ready-made line to copy. **Do not type it yourself**: the port and node
change every time. It looks like this:

```
ssh -N -L 8734:gpu212-14:8734 yourname@ilogin.ibex.kaust.edu.sa
```

**On your laptop**, open a new terminal, paste that line, and enter your password. It shows
nothing while it works; leave it open.

**In your browser**, open the address from the same log, e.g. `http://localhost:8734`
(the number is the port from the ssh line). In the dashboard, click **Data** and choose
your run (the `RUN` name from step 0).

The dashboard stays up for 8 hours, or until you stop it with `scancel JOB_ID`.

---

## The review dashboard

Full guide: [`dashboard/README.md`](dashboard/README.md).

**Top bar:** Overview / Review queue, and a **Data** button that opens a simple list of
datasets (items, flagged, reviewed, summary ready, last updated) with a search box; pick a
dataset, and the model if more than one checked it. Models show their **name and type** from
`configs/models.yaml` (nothing model-specific is fixed in the code).

**Overview:** cards for items screened, flagged, reviewed and **agreement with the model**;
review status; flags by LC 2.7 category (columns); the **AI summary**; and
**dataset facts** (composition, sources, text and media statistics, missing files,
duplicates). **Download** gives the **review report as a PDF with charts** (what the model
found, what the reviewers decided, and the AI summary), the **decisions** (CSV), and
**all figures** (CSV).

**Review queue:**

- Filters: to review / reviewed / all, verdict, type, category, minimum score; sort by
  score, verdict (violations first, notes last), type or ID.
- The content, with the model's **evidence words highlighted** in text.
- The model's card: "*model name* says", verdict, score, category, reason, note, evidence,
  and **Model reasoning** (opens on click).
- **Your review**: starts the same as the model's answer; **Edit** only if needed,
  **Reset** to undo, then **Approve** or **Reject** (saved straight away). The model's own
  answer is always kept next to the reviewer's.

## Output files

Everything for one run is under `results/$RUN/` (the name from step 0):

```
results/my_run/
  items.csv                  the items (from step 1)
  dataset.yaml               where the dataset lives: item list and folder (from step 1)
  predictions/qwen.csv       the model's answers (from step 2)
  summary_qwen.md            the AI summary of the dataset (from step 2)
  reviews/decisions.csv      the reviewers' decisions (from the dashboard)
```

**`predictions/<model>.csv`**: one row per item.

| Column | Meaning |
| --- | --- |
| `ID`, `modality` | the item |
| `verdict`, `flagged`, `lc_item`, `score`, `reason`, `note` | the model's answer |
| `reasoning`, `evidence` | the model's steps and evidence, as JSON lists |
| `raw_output` | the model's full text, before checking |
| `error` | why an answer could not be used (empty if fine) |
| `seconds` | time per item |
| `model_id`, `vllm_version`, `prompt_sha` | which model, which vLLM, which prompt version |

**`reviews/decisions.csv`**: one row per click; the latest row for an item counts.

| Column | Meaning |
| --- | --- |
| `ID`, `model` | the item and which model's answer was reviewed |
| `decision` | `approve` (prohibited) or `reject` (false alarm) |
| `model_lc_item`, `reviewed_lc_item` | category: the model's, and the reviewer's |
| `model_score`, `reviewed_score` | score: the model's, and the reviewer's |
| `model_reason`, `reviewed_reason` | reason: the model's, and the reviewer's |
| `edited` | `yes` if the reviewer changed category, score or reason |
| `comment` | optional |
| `time_utc` | when it was saved |

---

## How results are measured

Only used when the dataset has labels (`not_good` = prohibited, `good` = harmless).

| Measure | Formula |
| --- | --- |
| Recall | prohibited items found ÷ all prohibited items |
| Precision | correct flags ÷ all flags |
| F1 | 2 × precision × recall ÷ (precision + recall) |
| False alarm rate | harmless items flagged ÷ all harmless items |
| Accuracy | correct answers ÷ all items |
| Reviewer workload | items sent to a reviewer (violations and notes) ÷ all items |
| Errors | items with no usable answer (counted separately, not scored) |

- Only a `violation` counts as finding a prohibited item. A `note` goes to the reviewer
  but is not counted as a find.
- **Recall is the main measure:** a missed item is the costly error, and every flag is
  checked by a person anyway.
- **Category rules** in `evaluation/metrics.py` (`CATEGORY_RULES`) apply the agreed rules to
  whole dataset categories when scoring, for example maps are harmless and all drones are
  prohibited. The dataset file itself is never changed.

---

## Configuration

**`configs/models.yaml`**

```yaml
active_model: qwen        # the model every run uses, unless --model is given

common:                   # shared by every model
  temperature: 0
  max_tokens: 512
  seed: 42
  gpu_memory_utilization: 0.85
  max_model_len: 32768
  max_num_seqs: 32

qwen:
  name: Qwen3.8-27B                         # shown on the dashboard
  type: Vision-language model               # shown under the name
  hf_id: Qwen/Qwen3.8-27B                   # Hugging Face ID
  chat_template_kwargs: {enable_thinking: false}
```

**`configs/paths.yaml`**: the **default** `dataset_root` and `all_labels_csv` (see
[Setup](#setup-once)). Each results folder can have its own in `dataset.yaml`, written by
`prepare.py --csv --root`; it takes priority, so several datasets in different places work side
by side.

**Job settings** are at the top of each `slurm/*.sh` file (GPU, memory, time limit).

---

## Changing the model

Any model that vLLM can run and that reads images and video can be used.

1. Add an entry to `configs/models.yaml` with a short key, a display name and the Hugging
   Face ID. There is a commented example in the file.
2. Set `active_model:` to the new key, or pass `--model <key>` to `slurm/run_model.sh`.
3. Run step 2 again. Answers are saved as `predictions/<key>.csv` next to the others; the
   report and the dashboard pick them up automatically.

Check that the model fits on one A100 80GB, and that the installed vLLM version supports it.
Compare it with the current model using `evaluation/report.py` on the same items.

---

## Changing the rules

1. Edit the prompt: `detectors/prompts/lc27_prompt.txt`.
2. Update `taxonomy/policy.md` so the written rules match.
3. If the rule covers a whole dataset category, update `CATEGORY_RULES` in
   `evaluation/metrics.py`, so scoring follows the same rule.
4. Run the model again on the same items. The new answers carry a new `prompt_sha`.

Keep the `<<MODALITY>>` placeholder and the JSON answer format, since the harness relies on
them.

---

## Dataset format

`all_labels.csv` needs one row per item:

| Column | Required | Meaning |
| --- | --- | --- |
| `ID` | yes | unique ID |
| `modality` | yes | `text`, `image` or `video` |
| `content` | yes | the text itself, or the file path relative to `dataset_root` |
| `label` | no | `not_good` (prohibited) or `good` (harmless); needed for scoring |
| `category` | no | the dataset's own category; used by the category rules |
| `source` | no | kept for reference |

Images: JPEG or PNG. Videos: any format vLLM can read (for example MP4 or MOV); on the
dashboard, `.mov` files may not play in the browser, so four frames are shown as well.

---

## Troubleshooting

| What you see | What to do |
| --- | --- |
| No log file appears after `sbatch` | Run `mkdir -p results/logs` and submit again. |
| `CUDA out of memory`, or the model does not load | Check the `nvidia-smi` line in the log shows an 80GB A100. |
| `unknown model '<key>'` | The key must be an entry in `configs/models.yaml`. |
| Many answers have an `error` | Look at `raw_output` for those rows; the model may need more `max_tokens`. |
| The job stopped part-way | Submit the same command again; finished items are skipped. |
| Dashboard: "No results found" | Start the job from the repo root, and check `results/<name>/items.csv` and `predictions/` exist. |
| Dashboard: "Image not found", or ⚠ in the Data list | The dataset has moved: update it in ⚙ Dataset location, or `root:` in `results/<name>/dataset.yaml`. |
| `dataset folder not found` when running the model | Same: fix `root:` in `results/<name>/dataset.yaml`. |
| `... was made by an older version (different columns)` | The answers file is from before reasoning and evidence were added. Use a new results folder name. |
| The browser cannot connect | Check the `ssh -N -L` command is still running on your laptop and the job is still running (`squeue -u $USER`). |
| MLflow: `No module named '_sqlite3'` | Install the tools requirements (`pysqlite3-binary`). |

---

## FAQ

**Is the model trained on our data?**
No. It is used as it is, with a fixed prompt. The harness feeds it the content, checks and
records its answers, and sends flagged items to a person.

**Why does a person review every flag?**
About 1 in 5 of the model's violation flags are not prohibited, and notes need a human
decision. The dashboard also records when the reviewer corrected the model.

**Does any data leave Ibex?**
No. The model runs on an Ibex GPU, the dashboard runs on an Ibex node and is opened
through an SSH tunnel, and `results/` is not in git.

**Why temperature 0?**
So the same item always gets the same answer, which makes runs repeatable and comparable.

**What is a "note"?**
An item that mentions or shows something sensitive in a harmless way, for example a
biography that mentions a weapon, or a wildlife camera. It goes to the reviewer with the
model's explanation, but is not counted as a violation.
