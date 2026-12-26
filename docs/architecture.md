# Architecture

```mermaid
flowchart LR
    API["NYC 311 API<br/>(Socrata, offset paging)"] -->|"one day per run<br/>ordered by unique_key"| ING["api-to-s3 CLI<br/>requests + retry"]
    ING -->|"part-NNNN.jsonl.gz<br/>deterministic keys"| RAW[("S3 raw/nyc311/<br/>date=YYYY-MM-DD/")]
    RAW --> ATH["Athena external table<br/>partition projection on date"]
    RAW -.->|local runs| DDB["DuckDB<br/>read_json over the same layout"]
```

One run loads one calendar day. The partition is the unit of replay: if a day looks
wrong, you rerun that day and nothing else.

Locally, S3 is LocalStack (or moto in tests) and DuckDB stands in for Athena. Both read
the same `date=` layout, so the SQL barely changes between them.
