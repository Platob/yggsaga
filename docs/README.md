# Saga documentation

The documentation follows the presentation flow from business objective to
validated output.

```mermaid
flowchart LR
    A[Business understanding] --> B[Data acquisition]
    B --> C[Data environment]
    C --> D[Data modelization]
    D --> E[Ingestion and quality KPIs]
    E --> F[Order and Execution audit]
    F --> G[Trade analysis]
    G --> H[Presentation guide]
```

## Reading order

1. [Business understanding](business-understanding.md)
2. [Data acquisition and environment](data-acquisition.md)
3. [Table and domain model](data-model.md)
4. [Book reconstruction](book-analytics.md)
5. [Ingestion and quality KPIs](ingestion-kpis.md)
6. [Order and Execution audit](order-execution-audit.md)
7. [Trade analysis](trade-analysis.md)
8. [60-minute presentation guide](presentation-guide.md)
9. [Lineage, schemas, and demo filesystem](lineage-and-filesystem.md)
10. [Persisted schema field reference](schema-reference.md)

Protocol references:

- [Observed FIX tags](fix-tags.md)
- [FIX 4.2 and 4.4 decisions](fix-versions.md)

## Shared terminology

| Term | Meaning |
|---|---|
| observation | one retained source role identified by `(rtype, hash)` |
| lifecycle | related versions sharing `xhash` |
| event time | normalized source time in `unix` |
| recorder time | capture time in `runix` |
| local event | Order or Execution accepted at one Book timestamp |
| live Order | latest non-terminal Order contributing to depth |
| scheduled Book | unchanged live state emitted at an exact boundary |
| discovery row | local event exploded from persisted Book Parquet |
| Trade | exact instrument/Unix group of BUY and SELL Executions |

All timestamps are Unix nanoseconds internally and explicit UTC datetimes in
the frontend.
