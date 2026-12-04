# Architecture Decision Records

> Every decision that changes the foundation, a contract or a flow gets one
> numbered file here. The index is the source of truth.

## Rules

1. One decision per file: `NNNN-kebab-title.md`, zero-padded and sequential.
2. Decisions 001–003 were imported from `docs/adrs/` during the harness
   migration; they keep their original numbers. Do not renumber them.
3. A superseded ADR stays in place with `status: superseded by NNNN`.
4. The file is written in the activity that takes the decision, in its
   `DOCUMENT` step.
5. Add the row to the index in the same change.

## Index

| ADR | Title | Status | Date |
| --- | --- | --- | --- |
| 001 | Rate limiting: dual-layer strategy | accepted | — |
| 002 | Routing convention with amail.yml | accepted | — |
| 003 | Provider-agnostic architecture + singleton | accepted | — |
| 004 | Adopt the two-stage harness | accepted | 2026-12-04 |
| 005 | Provider-owned inbound webhook contract | accepted | 2026-12-04 |
| 006 | Adopt Mailgun as the second provider | accepted | 2026-12-04 |
| 007 | Outbound provider failover | accepted | 2026-12-04 |

## Template

Copy `adr-template.md` to `NNNN-<title>.md` and fill it.
