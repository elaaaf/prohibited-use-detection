# Prohibited-use detection (LC 2.7)

Tools to check datasets for content that policy LC 2.7 prohibits. Everything runs on KAUST
Ibex. The data, the model's answers and the review decisions stay on Ibex, and only the
code is in git.

There are two ways to use it:

| | What it does | Needs |
| --- | --- | --- |
| **A. Inspect a sample** (Check 5) | Streams a random sample of a Hugging Face dataset into the dashboard, so you can look through it yourself | the dashboard only |
| **B. Screen a dataset** | An AI model checks every item (text, images, video); a person reviews what it flags | a GPU job, then the dashboard |

```
 A.  dataset name ──► Samples page: stream a Check 5 sample ──► look through it
                                                     │ (optional)
 B.  items ──► run the model ──► results ──► Review queue: approve / reject ──► PDF report
```

**Contents:** [1. Setup](#1-setup-once) · [2. Open the dashboard](#2-open-the-dashboard) ·
[3. Inspect a sample](#3-inspect-a-sample-check-5) · [4. Screen a dataset](#4-screen-a-dataset-with-the-model) ·
[How the model works](#how-the-model-works) · [Changing things](#changing-things) ·
[Reference](#reference) · [Troubleshooting](#troubleshooting) · [FAQ](#faq)

---

## 1. Setup (once)

Run on an Ibex **login node**, because it needs the internet. It takes a few minutes.

**Get the code**

```bash
git clone https://github.com/elaaaf/prohibited-use-detection.git
cd prohibited-use-detection
mkdir -p results/logs
```

**Install uv** (a fast Python package installer). Do this once per Ibex account:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.local/bin/env
echo 'export UV_CACHE_DIR=/ibex/user/$USER/uv_cache' >> ~/.bashrc   # keep downloads out of your small home folder
export UV_CACHE_DIR=/ibex/user/$USER/uv_cache
```

**Create the two Python environments.** The tools (sampling, scoring, dashboard) and the
model need different packages:

```bash
module load python/3.12.1; unset PYTHONPATH
uv venv --python "$(which python3)" /ibex/user/$USER/venvs/eval-tools      # tools
uv pip install --python /ibex/user/$USER/venvs/eval-tools/bin/python -r requirements.txt
uv venv --python "$(which python3)" /ibex/user/$USER/venvs/vllm-cu12       # model (vLLM, CUDA 12.9)
uv pip install --python /ibex/user/$USER/venvs/vllm-cu12/bin/python -r requirements-model.txt
```

**Only for a dataset stored on Ibex** (not needed for Hugging Face datasets), tell the
tools where it is:

```bash
cp configs/paths.example.yaml configs/paths.yaml
nano configs/paths.yaml          # set the 2 paths, then Ctrl+O, Enter, Ctrl+X
```

```yaml
dataset_root: /path/to/dataset                     # folder with images/ and videos/
all_labels_csv: /path/to/dataset/all_labels.csv    # the item list, one row per item
```

`configs/paths.yaml` stays out of git, so the data location is never published.

> **After `git pull`:** if `requirements*.txt` changed, run the two `uv pip install` lines
> again. Only what's missing is added. Environments made earlier with pip work the same way.

---

## 2. Open the dashboard

Both A and B use the dashboard. It runs as a Slurm job on Ibex, and you open it in your
laptop's browser through an SSH tunnel.

**On Ibex**, from the repo folder:

```bash
sbatch slurm/dashboard.sh                    # prints: Submitted batch job JOB_ID
cat results/logs/dashboard_JOB_ID.out        # shows the ssh line and the address
```

**On your laptop**, open a terminal and paste the `ssh` line from the log. Enter your Ibex
password and leave the window open; it shows nothing while it works. The line looks like
this, but the node and port change every time, so copy yours from the log:

```
ssh -N -L 8734:gpu212-14:8734 yourname@ilogin.ibex.kaust.edu.sa
```

**In your browser**, open the address from the log, for example `http://localhost:8734`.

The dashboard stays up for 8 hours, or until `scancel JOB_ID`.

<details>
<summary><b>Why a tunnel, and not just a link?</b></summary>

Ibex compute nodes can't be reached from outside. Only the login node accepts
connections, over SSH. The tunnel carries the dashboard through that SSH connection, so
only people with an Ibex login can open it, and the data never gets a public address.
`localhost:8734` only works on a laptop with the tunnel open.

</details>

<details>
<summary><b>Share it with another reviewer</b></summary>

One dashboard job can serve several people. Each person opens their own tunnel to the
same node and port.

1. Start the dashboard as above. Its log has a **TO SHARE IT** part with an `ssh` line.
2. Send that line to the other person. They run it on **their** laptop, with **their own
   Ibex username**, and open the same `http://localhost:PORT` address.

- **They need an Ibex account**, but not access to your files: the dashboard runs as you.
- **You share one decisions file.** The latest decision for an item counts, and the file
  doesn't record who decided. Split the work, for example by type, using the filters.
- **There's no password.** Anyone on Ibex who knows the node and port could open it. Send
  the line only to that person, and `scancel JOB_ID` when you're done.
- **For longer than 8 hours**, change `#SBATCH --time` in `slurm/dashboard.sh`.

</details>

---

## 3. Inspect a sample (Check 5)

This is Check 5 of the datasets checklist: look at a random sample of the actual data. No
model and no GPU are needed.

1. [Open the dashboard](#2-open-the-dashboard) and go to **Samples**. When no model has
   been run yet, the dashboard opens on this page.
2. Type the **Hugging Face dataset** (`owner/name`). The page shows how many records it
   has and the Check 5 sample size.
3. Optionally, change the **number of samples** and the **run name**. If the dataset is
   gated or private, paste a **token**; it's used for this download only and never saved.
4. Click **Start sampling**. The samples appear as they stream in, with the log in the
   **console** next to the form; the same log goes to the dashboard job's log file.
5. Click a sample to see it large (← → to move between samples). **Stop** keeps what has
   been sampled so far. The **Sample** list reopens earlier samples.

The **sample size** follows Check 5:

| Dataset size | Sample |
| --- | --- |
| up to 10,000 records | 1% |
| up to 100,000 records | 0.1% |
| larger | 0.1% (the checklist says "adjust proportionally"; type another number if needed) |

If a dataset doesn't publish its size, it's counted first, which reads the dataset once and
can take a few minutes. If a column only holds image paths and the images aren't in the
dataset's repository, the text is shown instead, and the console says so.

The dataset is **streamed**, so only the sampled records are downloaded. They're saved in
`results/<run name>/`: images and videos in `media/`, and text in `items.csv`. The
sampling method is written above the samples and saved as `check5_method` in
`dataset.yaml`, ready to copy into the Check 5 note.

**To check the sample with the model too**, run `sbatch slurm/run_model.sh <run name>`
([step 4.2](#42-run-the-model)). It then shows up in Overview and Review.

> The dashboard's node needs internet access to reach Hugging Face. If sampling fails with
> a network error, use the command line below on a login node.

<details>
<summary><b>The same from the command line</b></summary>

In the tools environment, on a login node:

```bash
module load python/3.12.1; unset PYTHONPATH; source /ibex/user/$USER/venvs/eval-tools/bin/activate
python evaluation/prepare_hf.py --name my_sample --dataset owner/name
```

| Option | Meaning |
| --- | --- |
| `--dataset` | Hugging Face name, `owner/name` (required) |
| `--name` | the run name, used as the results folder (required) |
| `--config`, `--split` | the configuration, if there are several (it lists them), and the split (default `train`) |
| `--column` | the column to check (default: the image or video column, otherwise a text column) |
| `--n` / `--rate` | an exact number of samples / a share such as `0.0005`, instead of the Check 5 size |
| `--id-col`, `--label-col`, `--category-col` | columns to use as `ID`, `label` (`good` / `not_good`) and `category` |
| `--total` | the number of records, if it can't be looked up |
| `--seed` | the same seed picks the same records (default 11) |
| `--method` | `exact` (default): a true random sample; `shuffle`: much faster for very large datasets, but random only within a 10,000-record window |

For gated datasets, run `hf auth login` once or set `HF_TOKEN`.

</details>

---

## 4. Screen a dataset with the model

Run everything on Ibex, from the repo folder.

### 4.1 Prepare the items

Load the tools environment and set the names. Paste these again in each new terminal:

```bash
cd ~/prohibited-use-detection && git pull
module load python/3.12.1; unset PYTHONPATH; source /ibex/user/$USER/venvs/eval-tools/bin/activate
RUN=my_run                                                     # a new name for each run: letters, numbers, _
DATA=$(awk '/^dataset_root:/ {print $2}' configs/paths.yaml)   # the dataset folder
CSV=$DATA/all_labels.csv                                       # its item list
```

Then choose the items:

```bash
python evaluation/prepare.py --name $RUN --csv $CSV --root $DATA            # every item
python evaluation/prepare.py --name ${RUN}_test --n 200 --csv $CSV --root $DATA   # or 200 random items, to try first
```

This writes `results/$RUN/items.csv` and `results/$RUN/dataset.yaml`, which records where
the dataset is. The item list needs `ID`, `modality` and `content` columns
([Dataset format](#dataset-format)).

**For a Hugging Face dataset**, use a [Check 5 sample](#3-inspect-a-sample-check-5) instead,
and use its run name as `RUN`.

<details>
<summary><b>All options for prepare.py</b></summary>

| Option | Meaning |
| --- | --- |
| `--name` | the results folder name (required) |
| `--n` | how many random items (default: every item) |
| `--seed` | with `--n`, the same seed picks the same items (default 11) |
| `--exclude` | `items.csv` files from earlier runs; their items are left out |
| `--csv`, `--root` | the item list and the dataset folder (default: from `configs/paths.yaml`) |

If the dataset moves later, change `root:` in `results/$RUN/dataset.yaml`, or use
**Dataset location** (gear icon) on the dashboard.

</details>

### 4.2 Run the model

This is a GPU job. No environment needs to be loaded first.

```bash
sbatch slurm/run_model.sh $RUN --limit 10      # quick test: the first 10 items
sbatch slurm/run_model.sh $RUN                 # every item
squeue -u $USER                                # R = running, PD = waiting for a GPU
tail -f results/logs/run_model_JOB_ID.out      # follow the log (Ctrl+C stops watching, not the job)
```

- It writes `results/$RUN/predictions/qwen.csv`, one answer per item, and at the end the
  AI summary shown on the dashboard.
- **If the job is cut off**, submit the same line again; it carries on where it stopped.
- It needs one A100 80GB. The first run downloads the model (about 54 GB) into
  `/ibex/user/$USER/hf_cache`.
- To write the AI summary again on its own: `sbatch slurm/summarise.sh $RUN`. To use
  another model: `--model <key>` ([Changing things](#changing-things)).

### 4.3 See the numbers

After the job ends, in the tools environment:

```bash
python evaluation/report.py results/$RUN --notes 5
```

- **With labels** in `items.csv`, it shows recall, precision, F1, false alarms, accuracy,
  reviewer workload and errors, overall and per type.
- **Without labels**, it shows how many items were violations, notes and clear.
- `--notes 5` also prints five example notes.

<details>
<summary><b>Optional: keep a record in MLflow</b> (needs labels)</summary>

```bash
python evaluation/log_mlflow.py --results-dir results/$RUN --run-tag prompt_v3   # any short tag
python evaluation/log_mlflow.py --results-dir results/$RUN --traces             # also one trace per answer
sbatch slurm/mlflow_ui.sh                                                       # then follow its log
```

</details>

### 4.4 Review the flagged items

[Open the dashboard](#2-open-the-dashboard), click **Data** and choose your run.

- **Overview**: items screened, flagged and still to review, agreement with the model,
  flags by category, the AI summary and dataset facts.
- **Review queue**: each flagged item with its content (evidence words highlighted) and the
  model's answer and reasoning. Edit the category, score or reason if needed, then click
  **Approve** (prohibited) or **Reject** (false alarm). It saves straight away.
- **Download**: the review report (PDF with charts), the decisions (CSV) and all figures (CSV).

Full guide: [`dashboard/README.md`](dashboard/README.md).

---

## How the model works

The model (Qwen3.8-27B, temperature 0) is used as it is, with no training on our data.
Every item gets the same written instructions, called the **prompt**: the LC 2.7
categories, the agreed rules and the answer format. The model sees text as text, images as
pictures and video as video. Every answer has a **verdict**:

- **violation**: relates to a prohibited category. It goes to review.
- **note**: a sensitive word or topic in a harmless context, for example a biography that
  mentions a weapon. It goes to review but doesn't count as a violation.
- **clear**: nothing sensitive. No action.

The prompt is in `detectors/prompts/lc27_prompt.txt`, and the agreed rules are in
[`taxonomy/policy.md`](taxonomy/policy.md).

**Results so far:** 420 random items (262 text, 128 images, 30 videos), 89 of them
prohibited.

| Recall | Precision | F1 | False alarms | Accuracy | Sent to review |
| --- | --- | --- | --- | --- | --- |
| **92.1%** | 80.4% | 85.9% | 6.0% | 93.6% | 26.4% |

Recall by type: images 95.8%, text 81.5%, video 100%. On the same items, keyword screening
found 35% (improved word list) and 16% (official word list) of the prohibited items.

<details>
<summary><b>The full answer: fields, categories, scores</b></summary>

| Field | Values | Meaning |
| --- | --- | --- |
| `verdict` | `violation`, `note`, `clear` | see above |
| `flagged` | `true` / `false` | `true` for violation and note |
| `lc_item` | `item_1` … `item_5`, `form`, `none` | the LC 2.7 category |
| `score` | 1 to 5 | severity |
| `reason` | one sentence | why |
| `reasoning` | 2 to 4 steps | what it saw → which rule → why this verdict |
| `evidence` | list | the exact words in a text (highlighted on the dashboard); for images and videos, what it saw |
| `note` | one sentence | the harmless context, only for `note` |

| `lc_item` | Category |
| --- | --- |
| `item_1` | Weapons (incl. military vehicles, ships, aircraft; toy and video-game weapons) |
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

**What the code around the model does** (`detectors/run_model.py`):

- It sends items in batches with vLLM, and retries one by one if a batch fails.
- It checks every answer: valid JSON, a known category, a score from 1 to 5, and a note
  when the verdict is `note`. Anything else is saved with an error.
- It saves the raw output, the time taken, the model ID, the vLLM version and a fingerprint
  of the prompt (`prompt_sha`), so any result can be traced.
- It resumes: a new run skips the items already done.

</details>

---

## Changing things

<details>
<summary><b>Use another model</b></summary>

1. Add an entry to `configs/models.yaml`: a short key, a display name, a type and the
   Hugging Face ID. There's a commented example in the file.
2. Set `active_model:` to the new key, or pass `--model <key>` to `slurm/run_model.sh`.
3. Run [step 4.2](#42-run-the-model). The answers are saved as `predictions/<key>.csv`, and
   the report and the dashboard pick them up.

The model must run in vLLM, read images and video, and fit on one A100 80GB.

</details>

<details>
<summary><b>Change the rules</b></summary>

1. Edit the prompt: `detectors/prompts/lc27_prompt.txt`. Keep the `<<MODALITY>>`
   placeholder and the JSON answer format.
2. Update `taxonomy/policy.md` to match.
3. If the rule covers a whole dataset category, update `CATEGORY_RULES` in
   `evaluation/metrics.py`.
4. Run the model again on the same items. The new answers carry a new `prompt_sha`.

</details>

<details>
<summary><b>Settings</b></summary>

- **`configs/models.yaml`**: the active model and its settings (temperature 0,
  `max_tokens` 1024, seed 42, and vLLM memory and length limits).
- **`configs/paths.yaml`**: the default dataset location. A run's own `dataset.yaml` takes
  priority, so datasets in different places work side by side.
- **Slurm jobs**: the GPU, memory and time limits are at the top of each `slurm/*.sh`.
  Time limits: model 4 h (resumable), summary 30 min, dashboard 8 h, MLflow 2 h.

</details>

---

## Reference

### Dataset format

The item list (`all_labels.csv`, or `items.csv` in a run) has one row per item:

| Column | Required | Meaning |
| --- | --- | --- |
| `ID` | yes | unique ID |
| `modality` | yes | `text`, `image` or `video` |
| `content` | yes | the text itself, or the file path under the dataset folder |
| `label` | no | `not_good` (prohibited) or `good` (harmless); needed for scoring |
| `category` | no | the dataset's own category; used by the category rules |
| `source` | no | kept for reference |

Images must be JPEG or PNG. Videos can be any format vLLM reads, such as MP4 or MOV. The
dashboard also shows four frames of each video, because `.mov` may not play in the browser.

<details>
<summary><b>Output files</b></summary>

```
results/<run>/
  items.csv                the items (step 4.1, or a Check 5 sample)
  dataset.yaml             where the dataset is; for a sample, also the dataset name, size and method
  media/                   a sample's images/ and videos/
  predictions/<model>.csv  the model's answers (step 4.2)
  summary_<model>.md       the AI summary (step 4.2)
  reviews/decisions.csv    the reviewers' decisions (dashboard)
```

**`predictions/<model>.csv`** has one row per item: the answer fields above, plus
`raw_output`, `error` (empty if the answer was usable), `seconds`, `model_id`,
`vllm_version` and `prompt_sha`.

**`reviews/decisions.csv`** has one row per decision, and the latest row for an item
counts. Its columns are `ID`, `model`, `decision` (`approve` / `reject`), the model's and
the reviewer's category, score and reason, `edited` (`yes` if the reviewer changed any of
them), `comment` and `time_utc`.

</details>

<details>
<summary><b>How results are measured</b> (only with labels)</summary>

| Measure | Formula |
| --- | --- |
| Recall | prohibited items found ÷ all prohibited items |
| Precision | correct flags ÷ all flags |
| F1 | 2 × precision × recall ÷ (precision + recall) |
| False alarm rate | harmless items flagged ÷ all harmless items |
| Accuracy | correct answers ÷ all items |
| Reviewer workload | violations and notes ÷ all items |

- Only a `violation` counts as finding a prohibited item, not a `note`.
- **Recall is the main measure**: a missed item is the costly error, and every flag is
  checked by a person anyway.
- **Category rules** (`CATEGORY_RULES` in `evaluation/metrics.py`) apply the agreed rules to
  whole dataset categories. For example, maps are harmless and all drones are prohibited.
- **Agreement** on the dashboard means the reviewer approved a violation or rejected a note.
- Items with errors are counted separately, not scored.

</details>

<details>
<summary><b>Project layout</b></summary>

```
configs/        models.yaml (model settings), paths.example.yaml (copy to paths.yaml)
detectors/      run_model.py (runs the model), prompts/lc27_prompt.txt (the prompt)
evaluation/     prepare.py (choose items), prepare_hf.py (Check 5 sample from Hugging Face),
                report.py, metrics.py, dataset_facts.py, summarise.py, dataset_info.py, log_mlflow.py
dashboard/      server.py (web server), static/ (the page), README.md (user guide)
slurm/          run_model.sh, summarise.sh, dashboard.sh, mlflow_ui.sh
taxonomy/       policy.md (the agreed LC 2.7 rules)
results/        one folder per run, and logs/ (not in git)
requirements.txt        tools environment
requirements-model.txt  model environment
```

</details>

---

## Troubleshooting

| What you see | What to do |
| --- | --- |
| No log file after `sbatch` | `mkdir -p results/logs`, then submit again. |
| `uv: command not found` | `source ~/.local/bin/env`, or log in again. Not installed yet: see [Setup](#1-setup-once). |
| `No module named ...` (for example `datasets`) | The environment is older than the code: run the two `uv pip install` lines in [Setup](#1-setup-once). |
| `echo $DATA` prints nothing | `configs/paths.yaml` is missing: see [Setup](#1-setup-once). |
| The browser can't connect | Check that the `ssh` window is still open and the job is running (`squeue -u $USER`). |
| Sampling fails with a network error | The dashboard's node has no internet: use `prepare_hf.py` on a login node ([section 3](#3-inspect-a-sample-check-5)). |
| Sampling: "several configurations" | Choose one under **More options** → Configuration (or `--config`). |
| Sampling: "cannot open" a dataset | Check the name; for gated or private datasets, give a token. |
| `CUDA out of memory`, or the model doesn't load | Check that the `nvidia-smi` line in the log shows an 80GB A100. |
| `unknown model '<key>'` | The key must be in `configs/models.yaml`. |
| Many answers have an `error` | Look at `raw_output` in those rows; the model may need more `max_tokens`. |
| The model job stopped part-way | Submit the same line again; finished items are skipped. |
| `... made by an older version (different columns)` | The answers file predates reasoning and evidence: use a new `RUN` name. |
| `dataset folder not found` / "Image not found" | The dataset moved: fix `root:` in `results/$RUN/dataset.yaml`, or use Dataset location (gear icon). |
| The dashboard looks old after an update | Reload with Cmd + Shift + R (Ctrl + Shift + R on Windows). |
| MLflow: `No module named '_sqlite3'` | Run the tools `uv pip install` line again (it adds `pysqlite3-binary`). |

---

## FAQ

**Is the model trained on our data?** No. It's used as it is, with a fixed prompt.

**Why does a person review every flag?** About 1 in 5 violation flags aren't prohibited,
and notes need a human decision. The dashboard records when a reviewer corrected the model.

**Does any data leave Ibex?** No. The model, the dashboard and the results stay on Ibex,
and the dashboard is opened through an SSH tunnel. Hugging Face sampling only downloads
data to Ibex; nothing is uploaded. `results/` and `configs/paths.yaml` aren't in git.

**Why temperature 0?** So the same item always gets the same answer, which makes runs
repeatable and comparable.
