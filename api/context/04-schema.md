# 04 — Database Schema

PostgreSQL schema, naming and normalization rules. Diagram: [`schema.dbml`](schema.dbml) (dbdiagram.io). Source of truth: SQLModel models (`app/**/models.py`) and Alembic migrations (`api/migrations/versions`).

> **Rule:** every model or migration change updates **this file and `schema.dbml` in the same commit**.

## 1. Modular Database

One database, **one Postgres schema per module** (all live):
- `auth` (module `authentication`): `users`
- `audit` (`core/audit`): `audit_events`
- `crab_management`: `crabs`, `batches`, `logs` (§6 drift)
- `devices`: `water_sensor_logs`, `cages`, `schedules`, `schedule_groups`, `schedule_runs` (device registry planned)

Rules:
- A module's tables live only in its schema: `__table_args__ = {"schema": "<schema>"}`. Schema name = module name in `snake_case`; `auth` is the one short form.
- **No foreign keys between schemas, ever**, not even to `auth.users` (§5).
- The migration that introduces a schema creates it (`op.execute("CREATE SCHEMA IF NOT EXISTS <schema>")`); its downgrade drops it.
- **No database:** `artificial_intelligence` (detections are live-only over the WebSocket) and `assistant` (LangGraph in-memory checkpointer) get no tables. A vision width is stored only when a user saves it as a `crab_management.logs` row.

## 2. Current Tables

Columns are `NOT NULL` unless marked **null**. **xref** = plain `uuid` to `auth.users.id`, indexed, no FK (§5). **ts** = `created_at`, `updated_at timestamptz` default `now()`, `updated_at` `onupdate=now()`.

### `auth.users`
- `id uuid` PK, `uuid4()` (app)
- `name varchar(150)`; `email varchar(254)` unique, lowercased by schema
- `password varchar(255)`, `pin varchar(255)`: argon2 hashes (pin is 4 digits)
- `role` enum `user_role` (`DEVELOPER`, `ADMIN`, `STAFF`), default `STAFF`; stores enum names (equal to the values)
- `is_active boolean` default `true`; `false` = deactivated (`DELETE /users/{id}`), blocks sign-in and token use
- `has_default_credentials boolean` default `false` (DB), set `true` on create/reset (app) = still on the default password or pin; API field `needs_onboarding`
- ts. Indexes: `ix_auth_users_email` (unique), `ix_auth_users_id`.

### `audit.audit_events`
Append-only: the app never updates or deletes rows. Indexes: `occurred_at`, `actor_id`, `action`.
- When: `id uuid PK default gen_random_uuid()`, `occurred_at timestamptz`, `recorded_at timestamptz`, `occurred_date date GENERATED`, `occurred_time time(0) GENERATED` (both in `Asia/Manila`)
- Who: `actor_id uuid` (xref), `actor_type`, `actor_role`, `actor_email`, `session_hash char(64)`
- Where (client): `source_ip inet`, `user_agent`, `geo_country`, `geo_city`, `page_path`
- Where (system): `service`, `source`, `version`, `environment`, `http_method`, `http_path`, `request_id uuid`
- What: `action`, `target_type`, `target_id uuid`, `target_label`
- Result: `outcome`, `severity`, `http_status int`, `reason text`, `changes jsonb`

### `crab_management.crabs`
- `id serial` PK; `name varchar(50)` unique, seeded `A1`…`E5`; `group_by varchar(10)` group letter `A`…`E`

### `crab_management.batches`
- `id serial` PK; `user_id uuid` xref; `created_at timestamptz` default `now()`

### `crab_management.logs`
A log carries width, weight or both.
- `id serial` PK
- `batch_id int` **null**, FK → `batches.id`, indexed; `crab_id int` FK → `crabs.id`, indexed; `user_id uuid` xref
- `log_type` enum `crab_management.log_type` (`prediction`, `actual`), indexed, stores enum **values**
- `width_mm numeric(10,2)` **null**, carapace width, API accepts `0 < width_mm ≤ 300`
- `weight_g numeric(10,2)` **null**, API accepts `0 < weight_g ≤ 5000`
- `created_at timestamptz` default `now()`

### `devices.water_sensor_logs`
Written by the worker: one row per sensor per 30-minute slot.
- `id bigint` identity PK
- `sensor` enum `devices.water_sensor_name` (`temperature`, `ph`, `salinity`, `ammonia`, `turbidity`, `oxygen`), indexed
- `value numeric(10,3)` in the sensor's unit (°C, pH, ppt, mg/L, NTU, mg/L)
- `status` enum `devices.water_sensor_status` (`normal`, `warning`, `danger`), indexed; a historical snapshot, so a later threshold change doesn't rewrite old logs (§5)
- `measured_at timestamptz` when the API received the reading, indexed
- `slot_at timestamptz` slot start; unique with `sensor` (`uq_water_sensor_logs_sensor`)
- `created_at timestamptz` default `now()`

### `devices.cages`
A cage and whether schedules feed it. Seeded with one active cage per crab name (`A1`…`E5`).
- `id uuid` PK, `uuid4()` (app)
- `group_code varchar(10)` group letter `A`…`E`, indexed
- `cage_name varchar(50)` unique, same value as the crab's `name`. No link to `crab_management.crabs`: renaming a crab doesn't rename its cage, so a rename must change both
- `is_active boolean` default `true`; `false` = schedules skip it (the page's **Scheduled** switch); Feed now still works
- ts. `ck_cages_name_in_group`: `left(cage_name, 1) = group_code` (`A1` only in group `A`)

### `devices.schedules`
A repeating feed, matching the Feeding page's schedule form.
- `id uuid` PK, `uuid4()` (app); `name varchar(40)`
- `feed_time time` farm wall-clock time (`farm_time_zone`); API accepts only `:00` and `:30`
- `days` enum `devices.schedule_days` (`every-day`, `weekdays`, `weekends`, `mon-wed-fri-sun`), default `every-day`
- `is_enabled boolean` default `true`, indexed; `user_id uuid` creator, xref
- ts; `deleted_at timestamptz` **null**, soft delete so it can be restored

### `devices.schedule_groups`
The groups a schedule feeds, one row per group ("All groups" = a row for each). `POST /schedules` requires at least one; a schedule with no rows feeds nothing.
- PK (`schedule_id`, `group_code`)
- `schedule_id uuid` FK → `schedules.id` `ON DELETE CASCADE`
- `group_code varchar(10)` indexed; matches `cages.group_code`, which repeats per cage so can't be an FK target. The service checks the group has cages

### `devices.schedule_runs`
One schedule's run on one farm day, written by the worker's scheduled feeder. The row is claimed (`INSERT … ON CONFLICT DO NOTHING`) **before** calling the feeder, so a restart or second worker can't feed the same schedule twice that day. If `feed_time` changes after today's run, the next run is tomorrow.
- `id uuid` PK, `uuid4()` (app)
- `schedule_id uuid` FK → `schedules.id` `ON DELETE CASCADE`, indexed
- `run_date date` farm day (`farm_time_zone`); unique with `schedule_id` (`uq_schedule_runs_schedule_id`)
- `status` enum `devices.schedule_run_status` (`sending`, `sent`, `feeder_offline`, `no_active_cages`, `failed`): `sending` from claim until the feeder call returns; a row stuck at `sending` (worker stopped mid-call) isn't retried
- `command varchar(120)` **null**, text sent to the feeder (`AB!A3`); null when nothing was sent
- ts

## 3. SQL Naming Conventions

Enforced by the `naming_convention` on `SQLModel.metadata` in `core/database.py`.

- **Table:** plural noun, `snake_case` (`batches`, `sensor_readings`). **Join table:** both sides, plural last (`batch_crabs`). **Model class:** PascalCase plural = table name (`Users`, `Logs`).
- **Column:** singular `snake_case`. PK `id`. FK column `<singular referenced table>_id` (`batch_id`). Boolean `is_`/`has_` (`has_molted`). Timestamp `<verb>_at`, `timestamptz`, UTC. Date `<noun>_date` (`stocked_date`). Measurement: unit suffix (`width_mm`, `weight_g`, `temperature_c`, `salinity_ppt`).
- **Enum type:** `<table singular>_<column>`, in the table's schema (`user_role`, `log_type`).
- **Constraint/index names are generated**; never hand-name them except in rename migrations: `pk_<table>`, `fk_<table>_<column>_<referred_table>`, `uq_<table>_<column>`, `ck_<table>_<name>`, `ix_<schema>_<table>_<column>` (`ix_crab_management_logs_crab_id`).
- No reserved or ambiguous column names (`type`, `group`, `order`, `user`, `date`); qualify them: `log_type`, `group_code`.

## 4. Column & Table Standards

- **Primary keys:** `uuid` for API-exposed entities; `bigint` identity for high-volume append-only tables users don't address (sensor readings). `serial` keys in `crab_management` are legacy (§6).
- **Standard columns** on every entity table: `created_at`, `updated_at` (`onupdate=now()`). Add `deleted_at timestamptz null` where soft delete is needed; services exclude soft-deleted rows.
- **Money/measurements:** `numeric(p,s)`, never `float`. Add `CHECK` constraints for physical bounds (`width_mm > 0`).
- **Enums:** native Postgres enums for small, stable sets, created in the owning schema, storing the **value** (`values_callable=lambda e: [m.value for m in e]`). Use a lookup table when the set changes at runtime or carries extra columns.
- **Text:** `varchar(n)` when there's a real limit, `text` otherwise.
- **JSONB:** only for shapeless payloads (audit `changes`, device command params), never for fields you filter, join or aggregate on.
- **Indexes:** every FK column, every column a list endpoint filters or sorts on, composite for time-series lookups (`(sensor_id, measured_at DESC)`).

## 5. Normalization & Denormalization

### Normalize by default (3NF)

- No repeating groups (comma lists, `sensor1`, `sensor2`): use a child table. Many-to-many: join table with its own FKs and a unique constraint on the pair. Reference data lives in one place, never copied.
- **Within a module:** real FKs with explicit `ON DELETE` (`RESTRICT` by default, `CASCADE` only for owned children).
- **Across modules: no FKs**, so each module can be migrated, reset or split out alone. Use a plain indexed `<singular>_id` column (same type as the target PK).
  - The owning service checks it exists on write (e.g. `UserServices.get(user_id)` before creating a batch) and resolves it on read.
  - No cross-schema SQL joins in app code: fetch through the other module's service, combine in Python.
  - Deletes never cascade across modules; the referencing module handles orphans (soft delete, or keep the ID as history).

### Denormalize only for these reasons

- **Historical snapshot** (value at event time must not change): copy it onto the event row. `audit_events.actor_email`, `actor_role`; forecast `model_version` and input window.
- **Derived value read far more than written:** `GENERATED ALWAYS AS (...) STORED` column. `audit_events.occurred_date`, `occurred_time`.
- **Time-series read performance:** aggregate table or materialized view, refreshed by the worker. `devices.sensor_readings_daily` (planned), for charts and forecast features.
- **Immutable results:** store the computed output once. `forecast_points`.

Every denormalized column: is documented here (what it copies, source of truth, how it stays correct); prefers generated columns and materialized views over app-synced copies; never copies mutable data across modules unless a deliberate snapshot; if it can drift, has a fixing job or trigger, or isn't allowed.

## 6. Known Drift (models vs. migrations), fix before new crab features

- **#3 Role enum.** Model: native `auth.user_role`. DB: type `role` in the default schema (renamed from `userrole`), values `DEVELOPER/ADMIN/STAFF` (renamed in `f3b8a1d6c2e9`). Fix: migration to move/rename the type to `auth.user_role`.
- **#5 `batches.user_id` cross-module FK.** Model: `foreign_key="auth.users.id"`; DB has `fk_batches_user_id_users`. Fix: remove `foreign_key` from the model; a migration drops the constraint (keep the index). `logs.user_id` is already correct.
- **#6 Naming.** Model: `crabs.group_by`, `serial` ids. Fix: rename to `group_code`; decide uuid vs int ids. Until then `AuditServices.record_target` writes the non-UUID id into `target_label`, because `audit_events.target_id` is `uuid`.
- **#7 Empty revision.** `d8ce1eff817c` is `pass` both ways. Leave it (it's in the chain); don't repeat.
- **#8 Base class.** Models inherit `SQLModel` directly. Fine, since the naming convention is on `SQLModel.metadata`; use `core.Base` for new models.

`schema.dbml` shows the **intended** (model-side) state, so no cross-module FK on `batches.user_id`.

## 7. Migration Rules

1. Change the model, run `alembic revision --autogenerate -m "<verb> <what>"`, **then read and fix the generated file**.
2. Import new model modules in `migrations/env.py`, or autogenerate won't see them.
3. One concern per revision. Seed data gets its own idempotent revision (`seed_*`, `ON CONFLICT DO NOTHING`).
4. Write renames by hand: table, sequence, PK/FK/index names, enums.
5. Downgrades must work: drop indexes, tables, enum types (`DROP TYPE IF EXISTS`) and the schema if created.
6. Never edit an applied migration; add a new one.
7. Update this file and `schema.dbml` in the same commit.
