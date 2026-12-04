# Testing Policy

> TDD applies to the story being built, not to the whole repository.
> A test's value is its ability to **fail when the code is wrong**.

Stack: **pytest 8.3 + pytest-asyncio**.

---

## 1. Story-scoped TDD

```
story selected
  -> activities derived
    -> tests activity (write RED)
      -> implementation activity (turn GREEN)
```

Why not global test-first:

- Requirements are often vague when the backlog is written. A test written
  against a guessed contract locks in the wrong idea.
- The backlog is coarse on purpose; the test is written when the story starts
  and the questions are answered.
- Inside the story, the rule is strict: the tests activity comes before its
  implementation activity.

A test that passes before the implementation asserts nothing.

---

## 2. The mutation mindset

Before writing a test, ask: *"If this unit were deleted, returned the wrong
value, or crashed on input X, would this test fail?"*

If not, the test has no value. Rewrite or delete it.

---

## 3. Structure

- **AAA**: Arrange → Act → Assert.
- One scenario per test.
- Naming: `test_<unit>_<behavior>_<condition>`.
- Assert the observable contract, not a private side effect.
- Fixtures live in `tests/conftest.py`; never encode the implementation in a
  fixture.
- Tests are isolated: reset provider singletons and rate-limit state when the
  test touches them.

---

## 4. Assertion quality

Strong:

- exact values for deterministic output;
- negative paths: missing, malformed, not found, unauthorized;
- boundaries: empty, null, unicode, size limits;
- rendered output: a specific field or element.

Weak:

| Pattern | Why |
| --- | --- |
| `assert response` as the only assertion | Passes for almost any object |
| "did not throw" | Says nothing about the outcome |
| `mock.assert_called_once()` only | Asserts a call, not the contract |
| Reading private internals | Tests implementation, not behavior |
| Snapshot as the only assertion | Accepts any change wholesale |

---

## 5. Mocking

- Mock only at boundaries: the Resend SDK, `get_settings`, the routing loader,
  the clock.
- Never mock the unit's own logic.
- No real network calls in tests; no real credentials.
- Prefer `MagicMock` and `patch(...)` on the provider boundary, as the current
  suite does.

---

## 6. Contract tests

When an activity changes `docs/planning/contracts.md` or the OpenAPI shape:

- add or update a test that validates the published shape;
- the test fails if a required field disappears or an error shape changes;
- generated docs are not evidence; the test is.

---

## 7. Commands

- Full: `uv run pytest -q`.
- Targeted: `uv run pytest -q tests/test_<module>.py`.
- Harness logic: `uv run pytest -q scripts/test_harness_lib.py`.

Run targeted tests during the activity and the full suite at story close.

---

## 8. Flakiness and coverage

- Coverage is a signal, not a target.
- No arbitrary sleeps; no order-dependent tests.
- A flaky test is a bug: fix it or delete it. Never retry it.
