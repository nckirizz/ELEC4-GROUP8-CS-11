# Processing pipeline

```mermaid
flowchart LR
  A[Acquire: CSV upload + Open-Meteo API] --> B[Validate]
  B -->|valid| C[Clean]
  B -->|invalid| X[Error log]
  C --> S[(Store: SQLite)]
  S --> D[Process: diversion rate per purok]
  D --> F[REST API /api/...]
  F --> G[Dashboard charts]
```

Order note: Store runs before Process, so the cleaned rows are saved even if
the summary step fails.

Built so far: Acquire, Validate, Clean, Store, Process. Next: REST API, charts.
