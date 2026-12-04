# Session History

> Append-only log of completed sessions/activities.

---

## Session 2026-08-07 — Activities 1 & 2 (webhook fix + routing contract)

### Activity 1 — fix-receive-webhook (fix, done)
- Bug: `POST /api/v1/receive` called non-existent `resend.webhooks.verify(...)` with wrong option key → every webhook returned HTTP 400.
- Fix in `app/routes/messages.py`: use `resend.Webhooks.verify` with `webhook_secret` + correct svix headers, parse raw body. Added `tests/test_receive_endpoint.py` (5 tests). Harness green (40 tests).
- Extras: empty default domain for Settings + 503 in `/status/email` when no domain; `Taskfile.yml` `run:cloud` using `npx nport`; `.env.example` rewritten in English (clean of "aros").

### Activity 2 — routing-contract (feat, done)
- Replaced env-driven inbound forwarding with a declarative YAML contract delivered via `AMAIL_ROUTES` (Cloud Secret → Cloud Run env) / `AMAIL_ROUTES_FILE` / `app/config/routes.yaml` (dev). Loader cached once (`@lru_cache`).
- New `app/config/` package: `routing.py` (RoutingConfig/InboundRule/Fallback), `settings.py`, `routes.example.yaml`. Deleted legacy `app/config.py`.
- `domain` moved from Settings into `RoutingConfig.domain` (vendor default sender + email health). Removed `SET_FORWARD:` command and legacy env vars (forward_to_email, webhook_emails, etc.).
- Receiver now resolves forwards purely via `routing.resolve()`; `/health/webhook` exposes `routes_loaded` + `missing_routes`; added `pyyaml`.
- Reviewer (implementation-reviewer) found the fallback path unreachable (accepted_recipients gate short-circuited before resolve()) → REQUEST_CHANGES; delegated fix to task-executor: removed the gate, added a receiver fallback test.
- Docs updated (README / architecture §5,§8 / conventions). Tests: 49 passing; ruff + harness green.

### Known minor follow-ups (optional)
- B: invalid `AMAIL_ROUTES_FILE` path silently degrades to the dev file instead of a distinct error.
- C: "logs at startup" for missing contract is lazy, not at true startup (acceptable).

---

## Session 2026-08-08 — Activity 3 (docker-hardening)

### Activity 3 — docker-hardening (chore, done)
- Converted the single-stage Dockerfile into a lean non-root multi-stage image. Iter 1: `python:3.13-slim` @256MB, non-root `appuser` (uid 10001, nologin), HEALTHCHECK -> /health, `.dockerignore` expanded.
- Iter 2 (researched uv/docker docs + musl wheel verification): rebased to `python:3.13-alpine` @**177MB** (-31%). All C/Rust deps ship musllinux wheels, so no build toolchain reaches runtime. uv pulled from `ghcr.io/astral-sh/uv:0.11.6` (pinned to match uv.lock) with `UV_NO_CACHE`. Runtime copies only .venv + app/ + templates/ + main.py.
- Reviewer APPROVED (7/7 criteria); orchestrator re-verified docker build + smoke (health 200, uid 10001) + harness green (49 tests).
- Committed as `f12965f chore(docker): lean non-root multi-stage image (alpine, 177MB)`.

---

---

## Session 2026-08-08 — Activity 4 (isolate-template-rendering)

### Activity 4 — isolate-template-rendering (chore, done)
- Prepared a migration seam so the email template system can later move from Jinja2 to a Markdown engine (a separate `emailmd` port the user will build in their own repo). Scope (option a): isolate only; do NOT touch routes/schemas; do NOT build the markdown engine.
- New `app/render/` package (single swap point): `base.py` (`Renderer` ABC: `render`, `get_templates`), `errors.py` (`TemplateNotFoundError`), `jinja.py` (`JinjaRenderer` wrapping `services/templates.py`, maps `jinja2.TemplateNotFound` → project error), `__init__.py` (`get_renderer()` factory — the ONE place a future Markdown renderer plugs in).
- Wired consumers to the seam: `email_service.py` uses `get_renderer().render(...)`; `messages.py` drops `jinja2.TemplateNotFound` + direct `services.templates` imports, `GET /templates` and `POST /templates/render` now go through `get_renderer()`, 404 detail unchanged.
- Untouched: `app/models/schemas.py`, `pyproject.toml` (jinja2 stays), `tests/test_templates.py`, `tests/test_routes.py` (all pass unchanged).
- Test-first RED→GREEN: wrote `tests/test_render.py` (5) before implementing (failed on missing `app.render`); strong/contextual asserts incl. XSS escaping + boundary test asserting `TemplateNotFoundError` not `jinja2`.
- Reviewer (implementation-reviewer) APPROVED (4/4 checklist). 4 minor findings (docs architecture gap + layering comment + 2 weak tests) — none blocking. Addressed the architecture doc gap myself by documenting `render/` seam in `docs/architecture.md` (new layering row + rewritten §6 Template Rendering Pattern).
- Final: harness green, tests 54 passing (was 49), ruff check + format clean.

---

## Session 2026-08-08 — Activity 5 (remove-templates-plaintext)

### Activity 5 — remove-templates-plaintext (chore, done)
- Removed the entire template subsystem and made the API send plain-text emails only. Deleted `app/render/` (base.py, jinja.py, errors.py, __init__.py), `app/services/templates.py`, `templates/` (all), plus `tests/test_templates.py` and `tests/test_render.py`. Removed `jinja2` from `pyproject.toml` + regenerated `uv.lock`.
- `EmailRequest` is now `{to, subject, body, cc, bcc, reply_to, from_email}`; `EmailService.send` forwards the plain-text `body` as `text`. Sender contract (and Resend/Mock implementations) changed `html: str` → `html: str | None = None, text: str | None = None`; Resend sets `params["html"]`/`params["text"]` only when present.
- Routes `GET /templates` and `POST /templates/render` removed; `/send` and `/send/batch` kept. `batch_reporter.py` and `health.py` untouched (still HTML — allowed because sender accepts `html` optionally).
- Test-first RED→GREEN: added `test_send_plain_text_body_reaches_sender` (asserts exact `text=...` call) + `test_send_failure_returns_500` before implementation (failed on missing `body`/`text=`); removed the 4 template tests from `test_routes.py`. Health tests untouched.
- Reviewer APPROVED (6/6 checklist). 4 minor doc-drift findings in `docs/conventions.md` (§4 sender signature, §5 services, §7 logging, §8 templates) + `docs/verification.md` (Template Compliance) + `docs/testing.md` (template examples) — fixed by orchestrator (outside `app/`).
- Docs: README removed "Routing contract" section + template mentions; architecture.md removed render seam and rewrote the Template Rendering Pattern; CHANGELOG updated.
- Final: harness green, tests 27 passing (was 54; 25 template tests removed, 2 new send tests added), ruff check + format clean. Committed as `fa24688`.

---

## Session 2026-08-30 — Activity 6 (refactor-src-layout)

### Activity 6 — refactor-src-layout (chore, done)
- Refactored project from `app/` layout to `src/amail/` (uv standard src layout).
- `app/` → `src/amail/` via `git mv`. `main.py` → `src/amail/main.py` with `create_app()` factory function.
- All 25 Python files: imports renamed `from app.xxx` → `from amail.xxx`. All test mock patch strings updated (`app.routes.xxx` → `amail.routes.xxx`).
- `pyproject.toml`: added `[tool.hatch.build.targets.wheel] packages = ["src/amail"]`, removed `pythonpath = ["."]`.
- `Dockerfile`: paths updated to `src/amail`, `PYTHONPATH=src`, CMD `uvicorn amail.main:app`.
- `scripts/harness.py`: compile target `app main.py` → `src/amail`.
- `.gitignore`: updated route path + added `src/amail.egg-info/`.
- `AGENTS.md`: repo map updated `app/, templates/` → `src/amail/`.
- Orchestrator agent: "When NOT to Delegate" path updated.
- Final: harness green, 28 tests passing, ruff clean. Committed as `2ccbdf8`.

---

## Session 2026-08-30 — Activity 7 (add-api-key-auth)

### Activity 7 — add-api-key-auth (feat, done)
- Added API key authentication for POST /api/v1/send and POST /api/v1/send/batch.
- New `src/amail/dependencies.py`: `require_api_key` dependency using `hmac.compare_digest` for timing-safe comparison. Reads `AMAIL_API_KEY` from env (empty = dev mode, no auth).
- `Settings` gained `api_key: str = ""` field.
- Routes protected via `Depends(require_api_key)` on `/send` and `/send/batch`. Health endpoints stay public. `/receive` uses Resend signature (unchanged).
- 8 tests in `tests/test_auth.py`: missing key → 401, wrong key → 401, valid key → pass, public endpoints → no 401.
- `.env.example` updated with `AMAIL_API_KEY` section and generation instructions.
- `docs/architecture.md` section 9: Authentication Pattern added.
- Final: harness green, 36 tests passing, ruff clean. Committed as `47795ba`.

---

## Session 2026-08-30 — Activities 8 & 9 (routing refactors)

### Activity 8 — simplify-inbound-to-field (chore, done)
- `InboundRule.to` changed from `EmailStr` to `str` (local part only, e.g. `support` instead of `support@example.com`).
- `resolve()` now constructs full email: `f"{rule.to}@{self.domain}"` before comparing against incoming recipients.
- `accepted_recipients` returns full emails: `{f"{rule.to}@{self.domain}" for rule in self.inbound}`.
- `Fallback.forwards` stays `EmailStr` (external addresses need full email).
- Tests updated in `test_routing.py` and `test_webhook.py`.
- Committed as `04e11b2`.

### Activity 9 — move-config-to-config-dir (chore, done)
- Moved `src/amail/config/routes.example.yaml` → `config/amail.example.yaml`.
- `DEV_ROUTES_PATH` now points to `config/amail.yaml` at project root.
- Updated `.gitignore`, `.env.example`, `docs/`, `README.md`, `routing.py` hint.
- Separates configuration documents from source code.
- Committed as `07c5672`.

---

## Session 2026-12-03 — Activity 21 (adopt-ty-type-checker)

### Activity 21 — adopt-ty-type-checker (chore, done)
- Adopted `ty==1.1.0` (Astral's Rust type checker) as the project type checker, pinned in the `dev` dependency group.
- `pyproject.toml`: `[tool.ty.environment] python-version = "3.11"` (analysis targets the minimum supported version, not the 3.13 runtime) and `[tool.ty.src]` excludes.
- Fixed all 18 initial diagnostics with no suppressions:
  - `dependencies.py`: `callable` → `Callable[[Request], None]`.
  - `main.py`: `call_next` typed as `RequestResponseEndpoint`, `dispatch` returns `Response`.
  - `providers/resend/sender.py`: `params` typed as the SDK `SendParams`; `_parse_error` returns an `_ErrorInfo` TypedDict so error messages are `str`.
  - `routes/health.py`: return annotation widened to `EmailHealthResponse | JSONResponse`.
  - `routes/messages.py`: explicit `None` checks and `resend.VerifyWebhookOptions`.
  - tests: Starlette `Message`/`Scope` types, `AbstractContextManager[MagicMock]`, local `_StatusError`, `Iterator[None]` fixture, all bracketed `# type: ignore[...]` removed (ty ignores codes without the `ty:` prefix).
- Real bug found by ty: `MockSender` lacked `send_with_retry`, so `EMAIL_PROVIDER=mock` raised `AttributeError` on send because `EmailService.send` calls it. Fixed and covered by `tests/test_mock_provider.py` (contract + end-to-end service test).
- Integrated: harness step 5 (`ty check`, fails the run on diagnostics), `task typecheck`, `format` task, and CI validation step with `--output-format github`.
- Docs updated: `docs/verification.md`, `docs/conventions.md`, `docs/CHECKPOINTS.md`, `AGENTS.md`.
- Final: harness green, 0 ty diagnostics, 87 tests passing, ruff clean. Reviewer verdict: PASS (no blocking findings).

## PLANNING -> DEVELOPMENT

- at: 2026-12-04T20:51:04.412Z
- approved by: Jorge
- planning is closed: it cannot be re-entered.

---

## Harness migration — two-stage model

- at: 2026-12-04T20:51Z
- from: v1 (Python harness, typed activities, agent reviewer)
- engine: Python harness (scripts/harness.py + harness_lib.py); harness-guard plugin added
- foundation: reconstructed from the code on 2026-12-04
- ADR: docs/planning/adr/004-adopt-two-stage-harness.md
- approved by: Jorge

## US-003 — Provider-neutral inbound contract and provider-owned settings

- approved by: Jorge at 2026-12-04T21:53:31.986859+00:00

### US-003 — provider-neutral inbound contract (done)
- 5 activities: contract, generic route, provider health, Resend settings, docs.
- Commits: 46bb5c1, bdf44a3, 48f8df9, f463c8a, ec0da99.
- Full suite: 124 passed. Story gate green. Approved by Jorge.

## US-001 — Add a second provider with inbound webhook

- approved by: Jorge at 2026-12-04T22:19:03.364221+00:00

### US-001 — Mailgun as the second provider (done)
- 4 activities: sender, inbound receiver, docs, health probe.
- Commits: 3fcd064, 70c6568, 9cd6d62, 69d71e1.
- Full suite: 180 passed. Story gate green. Approved by Jorge.
- Limits: attachments not forwarded, 15-minute replay window, free plan.

## US-002 — Outbound provider failover

- approved by: Jorge at 2026-12-04T23:23:22.311748+00:00

### US-002 — outbound provider failover (done)
- 4 activities: sender, service wiring, docs, Resend error classification.
- Commits: 6e2897d, d33831b, fdddbde, ed38b35.
- Full suite: 243 passed. Story gate green. Approved by Jorge.
- Triggers: quota, auth, rate limit, connection, 5xx; validation does not fail over.
