# 04 — Database Schema

The PostgreSQL schema, naming rules, and normalization/denormalization rules.
**Diagram:** [`schema.dbml`](schema.dbml), plus [`feeding.dbml`](feeding.dbml) for the feeding tables alone. Paste either into https://dbdiagram.io.
**Source of truth:** the SQLModel models (`app/**/models.py`) and the Alembic migrations (`api/migrations/versions`).

> **Rule:** every change to a model or migration updates **this file and `schema.dbml` in the same commit**. A change to `cages`, `schedules` or `schedule_groups` also updates `feeding.dbml`.

---

## 1. Modular Database

One PostgreSQL database, **one Postgres schema per module**, the same way the code is split into domains (01 §4).

| Postgres schema | Owner module | Tables | Status |
|---|---|---|---|
| `auth` | `authentication` | `users` | live |
| `audit` | `core/audit` | `audit_events` | live |
| `crab_management` | `crab_management` | `crabs`, `batches`, `logs` | live (see §6 drift) |
| `devices` | `devices` | `water_sensor_logs`, `cages`, `schedules`, `schedule_groups`, `schedule_runs` | live (device registry planned) |

- A module's tables live only in its schema: `__table_args__ = {"schema": "<schema>"}`.
- **Modules are isolated: no foreign keys between schemas, ever** (including toward `auth.users`). FKs exist only between tables of the **same** module (§5).
- The migration that introduces a schema creates it (`op.execute("CREATE SCHEMA IF NOT EXISTS <schema>")`), and its downgrade drops it.
- A schema name is the module name in `snake_case`. `auth` is the one existing short form.
- **Modules with no database:** `artificial_intelligence` (detection results are live-only over the WebSocket, ADR-0003) and `assistant` (LangGraph uses an in-memory checkpointer). Neither gets a schema or tables. A vision width is stored only when a user saves it as a `crab_management.logs` row.

## 2. Current Tables

### `auth.users`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | `uuid` | no | `uuid4()` (app) | PK |
| `name` | `varchar(150)` | no | | |
| `email` | `varchar(254)` | no | | unique, lowercased by schema |
| `password` | `varchar(255)` | no | | argon2 hash |
| `pin` | `varchar(255)` | no | | argon2 hash of the 4-digit pin |
| `role` | enum `user_role` (`DEVELOPER`, `ADMIN`, `STAFF`) | no | `STAFF` | stores enum names, which equal the values |
| `is_active` | `boolean` | no | `true` | `false` = deactivated (`DELETE /users/{id}`); blocks sign-in and token use |
| `has_default_credentials` | `boolean` | no | `false` (DB), `true` on create/reset (app) | `true` = still on the default password or pin; API field `needs_onboarding` |
| `created_at` | `timestamptz` | no | `now()` | |
| `updated_at` | `timestamptz` | no | `now()` | `onupdate=now()` |

Indexes: `ix_auth_users_email` (unique), `ix_auth_users_id`.

### `audit.audit_events`

Append-only. Never updated or deleted by the app.

| Group | Columns |
|---|---|
| When | `id uuid PK default gen_random_uuid()`, `occurred_at timestamptz`, `recorded_at timestamptz`, `occurred_date date GENERATED`, `occurred_time time(0) GENERATED` (both in `Asia/Manila`) |
| Who | `actor_id uuid`, `actor_type`, `actor_role`, `actor_email`, `session_hash char(64)` |
| Where (client) | `source_ip inet`, `user_agent`, `geo_country`, `geo_city`, `page_path` |
| Where (system) | `service`, `source`, `version`, `environment`, `http_method`, `http_path`, `request_id uuid` |
| What | `action`, `target_type`, `target_id uuid`, `target_label` |
| Result | `outcome`, `severity`, `http_status int`, `reason text`, `changes jsonb` |

Indexes: `occurred_at`, `actor_id`, `action`.

### `crab_management.crabs`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | `serial` | no | PK |
| `name` | `varchar(50)` | no | unique, seeded `A1`…`E5` |
| `group_by` | `varchar(10)` | no | group letter `A`…`E` |

### `crab_management.batches`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | `serial` | no | PK |
| `user_id` | `uuid` | no | refers to `auth.users.id`, indexed, **no FK** (cross-module, §5) |
| `created_at` | `timestamptz` | no | default `now()` |

### `crab_management.logs`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | `serial` | no | PK |
| `batch_id` | `int` | yes | FK → `batches.id`, indexed |
| `crab_id` | `int` | no | FK → `crabs.id`, indexed |
| `user_id` | `uuid` | no | refers to `auth.users.id`, indexed, **no FK** (cross-module, §5) |
| `log_type` | enum `crab_management.log_type` (`prediction`, `actual`) | no | indexed, stores enum **values** |
| `width_mm` | `numeric(10,2)` | yes | carapace width; the API accepts `0 < width_mm ≤ 300` |
| `weight_g` | `numeric(10,2)` | yes | the API accepts `0 < weight_g ≤ 5000`; a log carries width, weight or both |
| `created_at` | `timestamptz` | no | default `now()` |

### `devices.water_sensor_logs`

Written by the worker: one row per sensor per 30-minute slot.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | `bigint` identity | no | PK |
| `sensor` | enum `devices.water_sensor_name` (`temperature`, `ph`, `salinity`, `ammonia`, `turbidity`, `oxygen`) | no | indexed |
| `value` | `numeric(10,3)` | no | in the sensor's unit (°C, pH, ppt, mg/L, NTU, mg/L) |
| `status` | enum `devices.water_sensor_status` (`normal`, `warning`, `danger`) | no | indexed; a historical snapshot, so a later threshold change doesn't rewrite old logs (§5) |
| `measured_at` | `timestamptz` | no | when the API side received the reading, indexed |
| `slot_at` | `timestamptz` | no | start of the logging slot; unique with `sensor` (`uq_water_sensor_logs_sensor`) |
| `created_at` | `timestamptz` | no | default `now()` |

### `devices.cages`

A cage and whether it can be fed ([ADR-0006](../../docs/adr/0006-feeding-schedules-and-cages.md)). Seeded with one active cage per crab name (`A1`…`E5`).

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | `uuid` | no | PK, `uuid4()` (app) |
| `group_code` | `varchar(10)` | no | group letter `A`…`E`, indexed |
| `cage_name` | `varchar(50)` | no | unique; the same value as the crab's `name` |
| `is_active` | `boolean` | no | default `true`; `false` = schedules skip this cage (the page's **Scheduled** switch). Feed now still works |
| `created_at`, `updated_at` | `timestamptz` | no | default `now()`; `updated_at` has `onupdate=now()` |

`ck_cages_name_in_group` requires `left(cage_name, 1) = group_code`, so `A1` can only be in group `A`.

`cage_name` is the cage's own value and has no link to `crab_management.crabs`, so renaming a crab doesn't rename its cage. A rename must change both.

### `devices.schedules`

A repeating feed, matching the Feeding page's schedule form.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | `uuid` | no | PK, `uuid4()` (app) |
| `name` | `varchar(40)` | no | |
| `feed_time` | `time` | no | wall-clock time on the farm clock (`farm_time_zone`); the API accepts only `:00` and `:30` |
| `days` | enum `devices.schedule_days` (`every-day`, `weekdays`, `weekends`, `mon-wed-fri-sun`) | no | default `every-day` |
| `is_enabled` | `boolean` | no | default `true`, indexed |
| `user_id` | `uuid` | no | who created it; refers to `auth.users.id`, indexed, **no FK** (cross-module, §5) |
| `created_at`, `updated_at` | `timestamptz` | no | default `now()`; `updated_at` has `onupdate=now()` |
| `deleted_at` | `timestamptz` | yes | soft delete, so a deleted schedule can be restored |

### `devices.schedule_groups`

The groups a schedule feeds, one row per group. "All groups" is one row for each group. `POST /schedules` requires at least one, so a schedule with no rows feeds nothing.

| Column | Type | Null | Notes |
|---|---|---|---|
| `schedule_id` | `uuid` | no | PK part, FK → `schedules.id` (`ON DELETE CASCADE`) |
| `group_code` | `varchar(10)` | no | PK part, indexed; matches `cages.group_code`, which repeats per cage and so can't be an FK target. The service checks that the group has cages |

### `devices.schedule_runs`

One schedule's run on one farm day, written by the worker's scheduled feeder (01 §10). The row is claimed (`INSERT … ON CONFLICT DO NOTHING`) **before** the feeder is called, so a restart or a second worker can't feed the same schedule twice that day.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | `uuid` | no | PK, `uuid4()` (app) |
| `schedule_id` | `uuid` | no | FK → `schedules.id` (`ON DELETE CASCADE`), indexed |
| `run_date` | `date` | no | the farm day (`farm_time_zone`); unique with `schedule_id` (`uq_schedule_runs_schedule_id`) |
| `status` | enum `devices.schedule_run_status` (`sending`, `sent`, `feeder_offline`, `no_active_cages`, `failed`) | no | `sending` from the claim until the feeder call returns; one left at `sending` means the worker stopped mid-call, and it isn't retried |
| `command` | `varchar(120)` | yes | the text sent to the feeder (`AB!A3`); null when nothing was sent |
| `created_at`, `updated_at` | `timestamptz` | no | default `now()`; `updated_at` has `onupdate=now()` |

A schedule whose `feed_time` is changed after it ran today runs again tomorrow, not today.

### Relationships

```
Within crab_management (real FKs):
crab_management.batches 1 ──< crab_management.logs (logs.batch_id, optional)
crab_management.crabs   1 ──< crab_management.logs (logs.crab_id)

Within devices:
devices.schedules 1 ──< devices.schedule_groups (real FK, schedule_groups.schedule_id)
devices.schedules 1 ──< devices.schedule_runs   (real FK, schedule_runs.schedule_id)
devices.schedule_groups >──< devices.cages      (matched on group_code, no FK)

Across modules (plain IDs, no FK):
crab_management.batches.user_id ··· auth.users.id
crab_management.logs.user_id    ··· auth.users.id
devices.schedules.user_id       ··· auth.users.id
audit.audit_events.actor_id     ··· auth.users.id
```

## 3. SQL Naming Conventions

These are enforced by the `naming_convention` on `SQLModel.metadata` in `core/database.py`.

| Object | Rule | Example |
|---|---|---|
| Schema | module name, `snake_case` | `crab_management`, `devices` |
| Table | **plural** noun, `snake_case` | `users`, `batches`, `sensor_readings` |
| Join table | both sides, plural last | `batch_crabs`, `device_sensors` |
| Column | singular, `snake_case` | `email`, `stocked_at` |
| Primary key | `id` | |
| Foreign key column | `<singular referenced table>_id` | `batch_id`, `crab_id`, `user_id` |
| Boolean | `is_` / `has_` prefix | `is_active`, `has_molted` |
| Timestamp | `<verb>_at`, always `timestamptz`, stored in UTC | `created_at`, `measured_at` |
| Date | `<noun>_date` | `occurred_date`, `stocked_date` |
| Measurement | unit suffix | `width_mm`, `weight_g`, `temperature_c`, `salinity_ppt` |
| Enum type | `<table singular>_<column>`, in the table's schema | `user_role`, `log_type`, `device_status` |
| Model class | PascalCase plural = table name | `Users`, `Batches`, `Logs` |

**Constraint and index names** are generated automatically. Never name them by hand, except in rename migrations.

| Kind | Pattern | Example |
|---|---|---|
| PK | `pk_<table>` | `pk_users` |
| FK | `fk_<table>_<column>_<referred_table>` | `fk_logs_batch_id_batches` |
| Unique | `uq_<table>_<column>` | `uq_crabs_name` |
| Check | `ck_<table>_<name>` | `ck_logs_width_positive` |
| Index | `ix_<schema>_<table>_<column>` | `ix_crab_management_logs_crab_id` |

**Avoid reserved or ambiguous words** as column names (`type`, `group`, `order`, `user`, `date`). Use qualified names instead: `log_type`, `group_code`.

## 4. Column & Table Standards

- **Primary keys:** `uuid` for entities exposed through the API (matches 02 §1). Use `bigint` identity for high-volume append-only tables (sensor readings), where the row isn't addressed by users. Existing `serial` keys in `crab_management` are legacy (§6).
- **Standard columns** on every entity table: `created_at`, `updated_at` (`onupdate=now()`). Add `deleted_at timestamptz null` where soft delete is needed. Soft-deleted rows are excluded by services.
- **Money/measurements:** `numeric(p,s)`, never `float`, for anything stored and compared. Add `CHECK` constraints for physical bounds (`width_mm > 0`).
- **Enums:** native Postgres enums for small, stable sets. Store the **value** (`values_callable=lambda e: [m.value for m in e]`), and create them in the owning schema. Use a lookup table instead when the set changes at runtime or carries extra columns.
- **Text:** `varchar(n)` when there's a real limit, `text` otherwise.
- **JSONB:** only for payloads with no fixed shape (audit `changes`, device command params). **Never** put fields in JSONB that you filter, join or aggregate on.
- **Indexes:** every FK column, every column used in a `WHERE` or `ORDER BY` by a list endpoint, and composite indexes for time-series lookups (`(sensor_id, measured_at DESC)`).

## 5. Normalization & Denormalization

### Normalize by default (3NF)

- Every non-key column describes the key, the whole key, and nothing but the key.
- **No repeating groups:** no comma-separated lists, and no `sensor1`, `sensor2` columns. Use a child table.
- **Many-to-many uses a join table** with its own FKs and a unique constraint on the pair.
- **Reference data in one place:** enum, lookup table, or the owning table. Never copy it into other tables.
- **Within a module:** use real FKs with explicit `ON DELETE` behaviour (`RESTRICT` by default, `CASCADE` only for owned children).
- **Across modules: no FKs at all.** A reference to another module's row is a plain ID column (same type as the target's PK) named `<singular>_id`, with an index and **no FK constraint**.
  - The **owning service** checks it exists when writing (for example `UserServices.get(user_id)` before creating a batch) and resolves it when reading (01 §6).
  - Joins across schemas in SQL aren't allowed in app code. Fetch through the other module's service and combine in Python.
  - Deleting a row never cascades into another module. The referencing module handles orphans (soft delete, or keep the ID as history).
  - Why: each module can be migrated, reset or split out without breaking another module's constraints.

### Denormalize only for these reasons

| Allowed reason | How | Existing / planned example |
|---|---|---|
| **Historical snapshot**: the value at the time of the event must not change later | Copy the value onto the event row | `audit_events.actor_email`, `actor_role`; forecast `model_version` and input window |
| **Derived value read far more than written** | Postgres `GENERATED ALWAYS AS (...) STORED` column | `audit_events.occurred_date`, `occurred_time` |
| **Time-series read performance** | Aggregate table or **materialized view**, refreshed by the worker | `devices.sensor_readings_daily` (planned), used by charts and forecast features |
| **Immutable results** | Store the computed output once | `forecast_points` |

Rules for every denormalized column:
1. Document it in this file: what it copies, the source of truth, and how it stays correct.
2. Prefer **generated columns and materialized views** over values the app keeps in sync by hand.
3. Never copy **mutable** data across modules unless it's a deliberate snapshot.
4. If a copy can drift, there must be a job or trigger that fixes it, or it's not allowed.

## 6. Known Drift (models vs. migrations), fix before new crab features

| # | Issue | Model says | Migrations / DB say | Fix |
|---|---|---|---|---|
| 3 | Role enum | `auth.user_role`, native | type `role` in the default schema (renamed from `userrole`), values `DEVELOPER/ADMIN/STAFF` (renamed in `f3b8a1d6c2e9`) | Migration to move/rename the type to `auth.user_role` |
| 5 | `batches.user_id` cross-module FK | `foreign_key="auth.users.id"` | `fk_batches_user_id_users` exists | Remove `foreign_key` from the model and add a migration that drops the constraint (keep the index). `logs.user_id` is already correct (no FK). |
| 6 | Naming rules | `crabs.group_by`, `serial` ids | — | Rename to `group_code`; decide uuid vs int ids. Until then `AuditServices.record_target` writes a non-UUID id into `target_label`, because `audit_events.target_id` is `uuid`. (`logs` was fixed in `5a7d3e9c1b42`: `crab_logs` → `logs`, enum → `crab_management.log_type`, `log_type`/`width_mm`/`weight_g`.) |
| 7 | Empty revision | — | `d8ce1eff817c` has `pass` in both directions | Leave it (it's in the chain). Don't repeat. |
| 8 | Base class | models inherit `SQLModel` directly | — | Fine, because the naming convention is set on `SQLModel.metadata`. Use `core.Base` for new models. |

`schema.dbml` shows the **intended** state: the model side, following these rules (so no cross-module FK on `batches.user_id`).

## 7. Migration Rules

1. Change the model, run `alembic revision --autogenerate -m "<verb> <what>"`, **then read and fix the generated file**.
2. New model modules **must** be imported in `migrations/env.py`, or autogenerate won't see them.
3. One concern per revision. Seed data gets its own revision (`seed_*`), and it's idempotent (`ON CONFLICT DO NOTHING`).
4. Renames are written by hand: table, sequence, PK/FK/index names, and enums.
5. Downgrades must work: drop indexes, tables, enum types (`DROP TYPE IF EXISTS`) and the schema if it was created.
6. Never edit a migration that has already been applied anywhere. Add a new one.
7. Update **`04-schema.md` and `schema.dbml`** in the same commit.
