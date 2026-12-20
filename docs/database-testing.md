# Isolated PostgreSQL integration testing

CareerLens's PostgreSQL integration tests use a dedicated local test database.
They never use the application development database as a fallback. Normal
pytest runs skip live tests and do not load `.env.test` or connect to PostgreSQL.

## Test database configuration

Create `backend/.env.test` locally. This ignored file must contain only the
dedicated test values:

```dotenv
APP_ENV=testing
TEST_DB_HOST=127.0.0.1
TEST_DB_PORT=5432
TEST_DB_NAME=career_lens_ai_test
TEST_DB_USER=career_lens_test_user
TEST_DB_PASSWORD=<local test-only password>
TEST_DB_SCHEMA=career_lens
```

The Pydantic settings loader reads this file directly and accepts only the
configured host, port, database, role, schema, and `APP_ENV=testing`. It reads
only `TEST_DB_*` connection variables. Values are validated before an engine is
created, and password values are masked in representations and omitted from
configuration errors. Do not copy development credentials into this file.

The test role must already exist and have `USAGE` and `CREATE` on the
`career_lens` schema. The integration suite does not create schemas, change
roles, grant permissions, or connect as `postgres`.

## Safety and migration preparation

Before any integration setup can apply DDL, a read-only PostgreSQL check
verifies the connected database, current account, login account, active schema,
non-superuser status, and schema privileges. It explicitly rejects the
development database/account and `postgres`. If an identity check fails, setup
stops before migration.

The first opted-in run inspects the test schema. It applies the checked-in
Alembic revision `cb4b029e4cdd` only when the schema is empty. If the schema is
already at that revision, it verifies and reuses it. Unexpected tables, views,
sequences, partial migration state, an unexpected revision, or application
tables in `public` cause a clear failure. The setup never drops or truncates
existing objects. It passes the already-validated SQLAlchemy connection into
Alembic, so Alembic cannot silently create another connection from development
configuration.

After migration, setup closes that connection, opens a fresh connection, and
checks the persisted revision, all nine application tables, the version table,
the seven declared secondary indexes, and schema placement. The migration
connection is protected by a PostgreSQL advisory lock to prevent concurrent
test processes from racing to initialize the schema.

## Transaction isolation

Each data test uses an outer database transaction and a SQLAlchemy session
configured with savepoints. A call to `session.commit()` releases only its
savepoint; fixture teardown rolls back the outer transaction. Integrity-error
tests roll back the failed session savepoint before teardown. Thus synthetic
users, resume metadata, analyses, and related rows are removed without a
schema-wide cleanup statement.

Migration setup is separate from these per-test transactions. The Alembic
revision runs transactionally against PostgreSQL, and persistence is checked
after its connection closes. Integration tests do not use `create_all()`.

## Authentication lifecycle integration tests

`tests/integration/test_auth_registration_persistence.py` keeps the focused
registration service tests. `tests/integration/test_auth_lifecycle.py` adds
HTTP-level coverage for registration, login, `/auth/me`, CSRF checks, rate
limiting, and logout. It uses the actual FastAPI routes, password hashing,
session-token hashing, database repositories, and CSRF validation. Test-only
settings, the rate limiter, and database dependencies are overridden so all
database writes use the guarded per-test transaction; production behavior is
not bypassed. The tests verify separate browser clients, session revocation,
and that unrelated sessions remain active.

Run them only after checking the dedicated database safeguards and local
`.env.test` configuration above:

```powershell
# Run from the repository root.
Set-Location .\backend
$env:RUN_DATABASE_INTEGRATION_TESTS = "1"
python -m pytest tests/integration/test_auth_registration_persistence.py tests/integration/test_auth_lifecycle.py -v
Remove-Item Env:RUN_DATABASE_INTEGRATION_TESTS
```

As with the other data tests, endpoint commits are contained by a savepoint
inside the fixture's outer transaction and rolled back at teardown. Ordinary
`python -m pytest` runs leave the live integration tests skipped and do not
connect to PostgreSQL. No development database or credentials are used.

## Running tests

From PowerShell, in the backend directory:

```powershell
# Run from the repository root.
Set-Location .\backend
python -m pytest -q
python -m pip check
```

These ordinary checks do not connect to PostgreSQL. To explicitly enable live
tests against `career_lens_ai_test`:

```powershell
# Run from the repository root.
Set-Location .\backend
$env:RUN_DATABASE_INTEGRATION_TESTS = "1"
python -m pytest tests/integration -v
Remove-Item Env:RUN_DATABASE_INTEGRATION_TESTS
```

If the integration flag is set but `.env.test` is missing or invalid, a
connection fails, or the live identity is unexpected, the tests fail rather
than skip or fall back to development settings. Live tests require no Ollama
server or embedding model.

To inspect the test database without changing it:

```powershell
# Run from the repository root.
Set-Location .\backend
python test_database_demo.py
```

The diagnostic reports an absent version table as **uninitialized**. It never
applies a migration or writes application rows.

## Common failures

- **Missing or invalid test settings:** check `APP_ENV` and every `TEST_DB_*`
  value in the ignored local `backend/.env.test` file. The loader intentionally
  does not use `DB_*` values.
- **Connection rejected:** confirm PostgreSQL is listening on `127.0.0.1:5432`
  and that the connection uses `career_lens_ai_test` and
  `career_lens_test_user`, not a development or superuser account.
- **Schema privilege failure:** ask the database administrator to verify that
  the existing test role has `USAGE` and `CREATE` on the existing `career_lens`
  schema. The test suite will not change permissions.
- **Unexpected or partial schema:** inspect the dedicated test database
  manually. The suite refuses to guess how to repair existing objects and
  never performs broad deletion.
- **Migration persistence failure:** setup stops unless the Alembic revision
  and expected tables are visible through a fresh connection after migration.

The test schema and database are persistent across integration runs; only the
synthetic data created inside individual data-test transactions is rolled back.
