# Processing pipeline

```mermaid
flowchart LR
  A[Acquire: CSV upload + Open-Meteo API] --> B[Validate]
  B -->|valid| C[Clean]
  B -->|invalid| X[Error log]
  C --> S[(Store: SQLite)]
  S --> D[Process: diversion rate per barangay]
  D --> F[REST API /api/...]
  F --> G[Dashboard charts]
```

Order note: Store runs before Process, so the cleaned rows are saved even if
the summary step fails.

Every run (CSV upload or the seed notebook) is logged in `pipeline_runs`, and each
rejected row in `pipeline_rejects` with its row number, stage and reason. The Pipeline
page shows both.
