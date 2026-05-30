# Persistent Agent Chat with Search Criteria Versioning

A FastAPI service that persists an agent chat in strict order and maintains an
immutable, dense, monotonic version history of a structured **Criteria**
object. Every agent edit writes a new version linked to the user message that
caused it, so "show me every change to config 42, who made it, and the
triggering message" is a single query.

## Stack

Python 3.12 · FastAPI · SQLAlchemy 2.0 (async) + asyncpg · Alembic · Pydantic v2
· PyJWT.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Postgres
createdb AgentChat
createdb AgentChatTest

cp .env.example .env
export APP_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/AgentChat

alembic upgrade head
uvicorn app.main:app --reload
```

### Tests

```bash
export TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/AgentChatTest
pytest -q
```

Tokens for local calls: `python -c "from app.core.security import mint_token; print(mint_token(1,1))"`.

## API

| Method | Path                                                | Purpose                                                |
| ------ | --------------------------------------------------- | ------------------------------------------------------ |
| POST   | `/search-configurations`                            | Create stub parent + v1 criteria + v1 version (one tx) |
| POST   | `/search-configurations/{id}/chat`                  | The atomic chat turn                                   |
| GET    | `/search-configurations/{id}/chat`                  | Messages in insertion order, cursor pagination         |
| GET    | `/search-configurations/{id}/criteria`              | Current criteria + `ETag: "<version>"`                 |
| GET    | `/search-configurations/{id}/criteria/versions`     | All versions, newest first                             |
| GET    | `/search-configurations/{id}/criteria/versions/{v}` | Full content of one version                            |
| POST   | `/search-configurations/{id}/criteria/revert/{v}`   | Write-forward revert                                   |

Status codes: `200`/`201` success · `401` no/invalid token · `403` org
isolation · `404` missing entity · `409` version race · `502` LLM raised.

---

## Design note

**The problem.** Two gaps: chat isn't persisted, and criteria changes aren't
auditable. Both close with one idea — persist every message in order, and on
every agent edit write a new immutable version linked to the causing message.

**Two transactions, on purpose.** `POST /chat` runs the user-message INSERT in
its **own** committed transaction _before_ the LLM is called, so the message
survives any later failure (**Invariant 1**). The LLM then either raises (`502`,
nothing else written), returns no patch (one agent message), or returns a patch.
For a patch, a **second** transaction does three things atomically: an
optimistic `UPDATE criterias SET version = version + 1 WHERE id = ? AND version
= $prev` — zero rows means a concurrent writer raced us, so we roll back and
return `409`; otherwise we insert the immutable version row **and** the agent
reply together (**Invariant 2** — they are never one without the other).

**Why the split.** The user message must persist independently; the agent reply
and its version row must persist together. One transaction can't express both.

**Dense, monotonic versions (Invariant 3)** come from the version predicate
plus `UNIQUE(criteria_id, version)`. **Invariant 4** — `criterias.version`
always equals `MAX(criteria_versions.version)` — holds because both advance
inside that one transaction. Revert never rewrites history: it appends a new
version whose content equals the target (`source = manual_revert`) and logs a
`system` message.

**Layering.** `routers → services → repository`. Routers never import
SQLAlchemy; the repository is the only place queries are built; services own
transaction boundaries via a `UnitOfWork`. The LLM sits behind one `LLMClient`
protocol, so tests inject a `ScriptedLLMClient` and drive every branch
deterministically. Merge semantics follow RFC 7396 (null deletes, arrays
replace wholesale). One structured log line per turn/revert carries the
propagated `request_id`; the versions table doubles as the audit log.

## Trade-offs & notes

- **Naming reconciled.** The spec listed `criterias.updated_by` and
  `criteria_versions.source`/`caused_by_message_id`, while the §5.3 SQL used
  `updated_by_user_id`/`editor_user_id`. We standardised on the explicit
  `*_user_id` form everywhere.
- **Optimistic, not pessimistic, concurrency.** The version predicate replaces
  row locks; conflicts surface as `409` for the caller to retry. Cheaper under
  normal load, and it makes the race condition explicit and testable.
- **Core UPDATE for the bump** (with `synchronize_session=False`) keeps the
  version increment atomic and side-effect-free; the new version is taken from
  the statement's return value, never a possibly-stale ORM attribute.
- **Idempotent migration.** One Alembic revision; `IF NOT EXISTS` + guarded
  `CREATE TYPE` make replay a no-op; downgrade drops everything with `CASCADE`.
- **JWT issuance is out of scope** — middleware only decodes claims
  (`user_id`, `org_id`); `mint_token` exists for tests/local use.

## Future improvements

Real `LLMClient` with streaming (SSE/WebSocket) and tool calls; bounded
automatic retry on `409`; pagination over the versions list; a `GET
/versions/{a}/diff/{b}` endpoint; soft-delete/edit of messages; per-org rate
limiting; and tracing spans around the two transactions.
