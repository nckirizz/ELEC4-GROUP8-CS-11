# Pipeline

Every collection row, from a CSV file or the form, goes through five stages. Each stage is its own class (a subclass of `PipelineStage`), they run in order from `pipeline/run.py`, and every run logs the records in and out of each stage (`pipeline_runs`) and each rejected row with its reason (`pipeline_rejects`).

```mermaid
flowchart LR
  SRC([CSV upload or seed file]) --> A[1 Acquire]
  A --> V[2 Validate]
  V -->|valid| C[3 Clean]
  V -->|rejected| R[(pipeline_rejects)]
  C --> S[4 Store]
  S --> DB[(SQLite)]
  S --> P[5 Process]
  P --> API[/api/summary and /api/reports/]
  API --> UI[Dashboard and monthly report]
  P -.->|every stage logs in and out counts| L[(pipeline_runs)]
```

| Stage | Input | What it does | Output |
|---|---|---|---|
| 1 Acquire (`pipeline/acquire.py`) | CSV file or uploaded stream | Checks required columns, file size (1 MB) and row limit (2,000) | List of row dictionaries |
| 2 Validate (`pipeline/validate.py`) | Rows | Rule classes check required values, waste type, weight (above 0 up to 5,000 kg) and date (real, not in the future); the first broken rule rejects the row | Valid rows + rejected rows with reasons |
| 3 Clean (`pipeline/clean.py`) | Valid rows | Trims text, fixes capital letters and date format, drops duplicates using a set | Clean rows |
| 4 Store (`pipeline/store.py`) | Clean rows | Saves new rows to SQLite; skips rows already stored; writes the run log | Stored rows |
| 5 Process (`pipeline/process.py`) | Stored rows | Diversion rate and status per purok, rolled up per barangay | Summaries |

Run it from the terminal: `python -m pipeline.run data/raw/collections_december.csv waste.db` (it also writes `data/processed/last_run.json`). More detail is in [`docs/pipeline.md`](docs/pipeline.md).

