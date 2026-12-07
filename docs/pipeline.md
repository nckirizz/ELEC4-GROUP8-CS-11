# Processing pipeline

```mermaid
flowchart LR
  A[Acquire: CSV upload + Open-Meteo API] --> B[Validate]
  B -->|valid| C[Clean]
  B -->|invalid| X[Error log]
  C --> D[Process: compliance per purok]
  D --> E[(SQLite)]
  E --> F[REST API /api/...]
  F --> G[Dashboard charts]
```

Built so far: Acquire, Validate, Clean. Next: Process, Store, Serve.
