# Conventions

> Style, naming, docstrings and decision records. Follow exactly.

---

## 1. Language and style

- **Python 3.11+**, formatted and linted with Ruff.
- Ruff formatter owns formatting (88 columns); Ruff linter owns quality with
  `E`, `W`, `F`, `I`, `UP`, `B`, `C4`, `SIM`, `N`, `RET`, `RUF`, `ANN`, `D`.
- `ty` owns static types; `uv run ty check` must report zero diagnostics.
- No dead code, unused imports or unused variables.
- No debug output (`print()`); use the structured logger.
- No TODOs without context (owner, why, next step).
- Line width 88 unless the formatter config says otherwise.

Format: `uv run ruff format --check .`. Lint: `uv run ruff check .`. Types:
`uv run ty check`. Never disable a rule ad hoc; change the config and document it
here.

### Type suppressions

Prefer real narrowing (`isinstance`, explicit unions, `None` checks) over
suppressions. When one is unavoidable, use `# ty: ignore[<rule>]` with a short
reason. A bracketed `# type: ignore[code]` does not suppress ty unless the code
is prefixed with `ty:`; do not use it for ty.

---

## 2. Naming

| Element | Convention | Example |
| --- | --- | --- |
| Module | snake_case | `email_service.py` |
| Package | snake_case | `providers/resend/` |
| Class | PascalCase | `ResendSender` |
| Function/variable | snake_case | `send_with_retry` |
| Constant | UPPER_SNAKE_CASE | `MAX_BODY_BYTES` |
| Test file | `tests/test_<module>.py` | `tests/test_routes.py` |

Names state the contract. A reader should understand the purpose without opening
the file.

---

## 3. Docstrings — the documentation source

The API reference is generated from code with MkDocs + mkdocstrings. Docstrings
are part of the build, not a courtesy.

- Every public module, class, function and method has a docstring: purpose,
  parameters when not obvious, return value and raised or returned errors.
- Document the **why** and the contract; do not restate the signature.
- Keep them current in the same change that changes the behavior.
- Ruff rule group `D` enforces presence; a missing docstring fails lint.
- Generated output is never edited by hand.

---

## 4. Decision records (ADRs)

- Any decision that changes the foundation, a contract or a flow gets an ADR in
  `docs/planning/adr/`.
- One decision per file, sequential numbering, indexed in `README.md`.
- Write it in the activity's `DOCUMENT` step, before the implementation.
- Update the affected planning document or PlantUML diagram in the same change.
- A superseded ADR stays; it gets `status: superseded by NNNN`.

A decision without an ADR is a future argument.

---

## 5. Layout

- Source lives in `src/amail/`; planning docs in `docs/planning/`; harness docs
  in `docs/harness/`; harness scripts in `scripts/`.
- Tests live in `tests/`, mirroring module names.
- Scripts are not part of the shipped wheel.
- A new top-level folder requires a `docs/planning/structure.md` update first.

---

## 6. Imports and dependencies

- Direction: routes → services → providers → contracts.
- No cycles.
- Providers never import routes or services.
- Prefer the standard library and existing dependencies.
- A new foundational dependency needs an ADR and a lockfile update.

---

## 7. Errors and comments

- Fail fast at boundaries; return typed errors for expected failures.
- Provider errors subclass `EmailError`; the service returns
  `EmailResponse(success=False)` for send failures.
- Do not swallow errors; log with context at the boundary.
- Comments explain **why**, not what. Delete comments that restate the code.
- Public API errors are part of the contract; document them.

---

## 8. Documentation map

- `docs/planning/*` — product foundation (hand written).
- `docs/planning/adr/*` — decisions.
- `docs/harness/architecture.md` — how the harness works.
- `docs/harness/development.md` — stages and story workflow.
- `docs/harness/testing.md` — test policy.
- `docs/harness/verification.md` — gates, steps, commands.
- `docs/harness/structure.md` — where harness files live.
- `docs/harness/CHECKPOINTS.md` — final state evaluation.
- `site/` — generated documentation (build output).

Docs are part of the contract. If a change makes a doc wrong, the change is not
done.
