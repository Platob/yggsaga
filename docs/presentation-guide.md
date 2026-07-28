# 60-minute presentation guide

This guide maps the requested presentation topics to running Saga evidence.
The `/presentation` page provides the same narrative with live disk KPIs.

## Agenda

| Time | Topic | Demonstration |
|---|---|---|
| 0–8 min | business understanding | FIX evidence, observation vs lifecycle identity, event-time Book state |
| 8–20 min | data acquisition | ZIP/text detection, custom Messages, randomizer, Arrow batch limits |
| 20–35 min | modelization | Message, Order, Execution, Book, Trade, and physical schemas |
| 35–47 min | infrastructure and scale | instrument fan-out, sorted replay, Parquet partitions, parallel discovery |
| 47–56 min | quality assurance | deduplication, parse errors, autofill, rejection, parity, tests |
| 56–60 min | assumptions and trade-offs | inference boundaries, exact-Unix Trade grouping, local vs Spark |

## Business understanding

The platform distinguishes three forms of truth:

1. raw structured evidence: what the FIX source sent;
2. reconstructed market state: what was alive at an event or snapshot Unix;
3. analytical facts: flat Order, Execution, and Trade rows.

`hash` identifies an observation within a record type. `xhash` connects
versions of one lifecycle. This avoids treating acknowledgements, updates, and
fills as unrelated events or accidental duplicates.

## Data acquisition

`MessageRecorder` accepts ZIP paths/bytes, text paths/content, custom Message
lists, and deterministic generated samples. Sources merge before one filter,
sort, deduplication, Arrow batching, and Parquet write.

Important choices:

- archive extraction is avoided;
- `row_size` and `byte_size` independently bound memory;
- tag 60 is event time, tag 52 creation time, and capture time remains `runix`;
- repeated tags and tag-specific errors remain immutable evidence;
- one execution source can emit separate Order and Execution roles.

## Data environment and infrastructure

| Layer | Implementation | Scale implication |
|---|---|---|
| parser/model | Python dataclasses, Decimal, integer enums | deterministic protocol-neutral contract |
| transport | Arrow batches | bounded vectorized interchange |
| persistence | Hive-partitioned Parquet | Spark/Polars predicate pushdown |
| replay | one sorted worker per instrument | no shared mutable Book state |
| discovery | parallel Order/Execution/Trade writers | independent analytical sinks |
| demo | Next.js disk resources | bounded refreshable browser reads |
| scale-out | Spark `binaryFile` + `mapInArrow` | parser reuse in distributed partitions |

## Data modelization

```mermaid
flowchart LR
    A[Message evidence] --> B[Order lifecycle]
    A --> C[Execution fact]
    B --> D[Instrument Book]
    C --> D
    D --> E[Order table]
    D --> F[Execution table]
    D --> G[Trade table]
```

Message retains FIX evidence. Book contains live Orders and only local
Order/Execution events. Discovery reads Book Parquet back so the final tables
are demonstrably derived from persisted replay, not an in-memory side path.

Use the Presentation page’s lineage matrix to connect each logical model to
its key, transformation, physical schema, and `demo/data/...` partition. The
filesystem panel shows authoritative Parquet alongside the bounded
`demo/public/data/...` resources used by each frontend route. The detailed
reference is [Lineage, schemas, and filesystem](lineage-and-filesystem.md).
Use the Presentation dataset tabs to show exact field names, PyArrow types,
nullability, and business meaning. The Markdown equivalent is the
[persisted schema reference](schema-reference.md).

## Quality assurance

Controls to show during the session:

- unique `(rtype, hash)` Message keys;
- half-open event-time filters and deterministic sorting;
- explicit tag errors rather than row loss;
- one live Order per lifecycle;
- terminal and zero-quantity Orders removed from depth;
- previous-state completion only in typed layers;
- Execution events cleared at the next Book Unix;
- scheduled snapshots contain no local events;
- nested event totals equal flattened table totals;
- Book-level VWAP and last-Execution mean agree with their side inputs;
- every flat Execution belongs to one Trade composition;
- replacement-safe reruns do not append stale partitions.

## Autofill and rejection rules

Sparse source data is common. Saga applies explainable rules after raw Message
persistence:

- Order updates inherit missing coherent values from the previous lifecycle;
- final Orders missing quantity become zero;
- priced live Orders and priced Executions missing quantity default to one;
- a side's last traded price can price a quantified Order;
- unresolved price, quantity, and state reject the Order with a reason;
- a linked filled Execution can consume the previous Order quantity.

The raw Message remains unchanged, which allows every inference to be audited.

## KPIs and final results

| KPI | Result |
|---|---:|
| source rows | 3,000 |
| normalized Messages | 3,478 |
| hash uniqueness | 100.00% |
| parse success | 83.18% |
| Book states | 3,005 |
| Order / Execution / Trade rows | 3,000 / 478 / 478 |
| instruments | 7 |
| final stale live Orders | 0 |
| automated Python tests | 154 |

## Assumptions and trade-offs

- Event time drives replay; recorder and creation time are retained for
  latency and late-arrival analysis.
- Exact-Unix grouping is reproducible but deliberately conservative; it does
  not claim economic pairing without a source identifier.
- Parquet boundaries add I/O but make provenance, replay, independent
  analytics, and Spark compatibility clearer.
- The browser uses generated bounded resources for a responsive demo; Parquet
  remains the authoritative analytical output.
