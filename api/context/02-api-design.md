# 02 — API Design

The HTTP contract between `api/` and its clients (Next.js, scripts).
**Reference implementation: `app/authentication/users/router/auth.py`.** Every new endpoint follows it.

---

## 1. Base Rules

| Rule | Standard |
|---|---|
| Base path | `{settings.api_prefix}` (e.g. `/api/v1`), added in `main.py`. Routers never repeat it. |
| Versioning | In the prefix (`/v1`). A breaking change needs a new prefix. |
| Format | JSON (`application/json`). Exceptions: image upload (`multipart/form-data`), SSE (`text/event-stream`). |
| JSON field case | `snake_case` |
| IDs | UUID strings |
| Date/time | ISO 8601 UTC with `Z` (`2026-11-08T03:15:00Z`). Plain dates `YYYY-MM-DD`. |
| Units | In the field name: `width_mm`, `weight_g`, `temperature_c`, `salinity_ppt`, `do_mg_l`. |
| Auth | `Authorization: Bearer <access_token>`. SSE accepts a cookie or `?token=`. |
| Correlation | Clients may send `X-Correlation-ID`; the API echoes it. |

## 2. Resource Naming

- **Plural kebab-case nouns:** `/batches`, `/crabs`, `/water-sensors`.
- **No domain segment in the URL** (`/batches`, not `/crab-management/batches`). The router's `prefix` is the resource itself.
- **Nest at most one level**, only when the child can't exist without the parent. Exceptions by decision:
  - Logs: one `/logs` router. Read a crab's logs with `GET /logs/{crab_id}`, create with `POST /logs` (`crab_id` in the body). Cross-cutting queries filter the top-level collection (`/logs?batch_id=`).
  - Model trainings live at `/forecasts/model-trainings` (they only serve forecasts; not under a forecast id).
- **Path params** are `{<resource>_id}`.
- **Actions** (non-CRUD) only when no resource fits: always `POST`, kebab-case (`/auth/sign-in`, `/auth/change-pin`). When something is created, prefer a sub-resource noun: `POST /devices/{device_id}/commands`, not `/send-cmd`.

## 3. Methods

| Method | Use | Body | Success |
|---|---|---|---|
| `GET` | Read one or a list | — | `200` |
| `POST` | Create | create schema | `201` |
| `POST` | Start async work (command, forecast run) | request schema | `202` |
| `POST` | Action / RPC (sign-in, scan QR, chat) | request schema | `200` |
| `PATCH` | Partial update | all fields optional | `200` |
| `DELETE` | Delete (soft-delete where the model has `deleted_at`) | — | `200` |

- No `PUT`; updates are `PATCH`. `GET` never changes state. `DELETE` and `PATCH` are idempotent.
- `DELETE` returns `200` with the envelope, not `204`, so every success has the same shape.

## 4. Response Shapes

### Success: the envelope (`app.core.Response`)

```json
{ "success": true, "message": "Batch created", "code": "BATCH_CREATED", "details": { "id": "8f0c…", "code": "B-2026-012" } }
```

| Field | Rule |
|---|---|
| `success` | Always `true` on 2xx |
| `message` | Short sentence the UI can show as a toast |
| `code` | `UPPER_SNAKE` `<ENTITY>_<OUTCOME>`: `BATCH_CREATED`, `BATCHES_LISTED`, `COMMAND_ACCEPTED` |
| `details` | One resource, a page, or `null` |

`Response` is generic for typed OpenAPI: `Response[BatchRead]`, `Response[Page[BatchRead]]`. A list's `details` is `{ "items": [ … ], "total": 57, "page": 1, "size": 20 }`.

### Errors

| Kind | Raised with | Body |
|---|---|---|
| Field/business error tied to an input | `FieldException(status_code, field, message, type, action)` | `{ "detail": "...", "errors": [{ "field": "email", "message": "Email not found", "type": "email_not_found" }] }` |
| Pydantic validation | automatic `RequestValidationError` → `422` | same shape, one entry per field |
| Not tied to a field (token, role, 404 by path, 5xx) | `HTTPException(status_code, detail)` | `{ "detail": "..." }` |

- `type` is `lower_snake`; the Next.js side switches on it.
- `field` is the request field name, or `"body"`, `"path.<param>"`, `"query.<param>"`.
- Never return stack traces, SQL or provider error text. Log them; send a generic `detail`.

## 5. Validation (Pydantic v2 — mandatory on every endpoint)

**All input and output goes through a Pydantic model. No exceptions.**

- Body: a `*Request` model. Path IDs typed (`batch_id: UUID`), never a bare `str`. Headers: typed `Header()` with bounds.
- Query: one model per list endpoint, `filters: Annotated[ListLogsQuery, Query()]`; shared `PageQuery` in `core`. SSE query models validate **before** the stream opens.
- Uploads: `UploadFile` + a model for form fields; type and size checked in a dependency → `415` / `413`.
- AMQP messages (both ways): `*Event` / `*Message` models. Invalid consumed messages are logged and dead-lettered, never processed.
- Output: `response_model=Response[...]`, so extra ORM fields never leak. SSE data is a `*Event` model (`model_dump_json()`).
- Return the resource's **own** SQLModel table (`Response[Batches]`). Write a `*Read` (`from_attributes=True`) only when columns must not leak (hashes, pins, internal flags), as `UserRead`, or another shape is needed. Never return another domain's model.

**Rules**
- Never read raw input: no `await request.json()`, `request.query_params[...]`, `dict`/`Any` params. Inject `Request` only for metadata (IP, user agent, audit).
- Constraints live in the schema (`Field(...)`, `EmailStr`, `Literal`/`Enum` for fixed choices), not the router.
- `@field_validator` / `@model_validator` for normalisation and cross-field rules (lowercase email, `from < to`, `batch_id` XOR `crab_id` on `ForecastRequest`).
- Request models: `ConfigDict(extra="forbid", str_strip_whitespace=True)` (unknown fields → `422`) and a `json_schema_extra` example.
- `PATCH` models: every field optional; services apply `payload.model_dump(exclude_unset=True)`.
- Validation failures always go through the global handler (`422`, §4 shape). Routers never catch `ValidationError`.
- **Business** validation (exists? unique? allowed?) is in the **service** → `400/404/409`, not `422`.
- Measurement fields carry physical bounds (`width_mm: Field(gt=0, le=300)`, `ph: Field(ge=0, le=14)`).

## 6. Status Codes

| Code | When |
|---|---|
| `201` | Created; the resource is in `details` (no `Location` header) |
| `202` | Work queued; result via SSE or polling |
| `400` | Well-formed request rejected by a business rule (wrong current password, log date before stocking) |
| `401` | Missing/invalid/expired token, or wrong sign-in credentials; `WWW-Authenticate: Bearer` on token errors |
| `403` | Authenticated, role not allowed |
| `404` | Path resource missing or soft-deleted; an empty collection only where the catalog says so |
| `409` | Duplicate unique value or state conflict (email used, same password, device offline) |
| `413` / `415` | Upload over `settings.max_upload_mb` / wrong type |
| `422` | Pydantic validation failed |
| `429` | Rate limit; include `Retry-After` |
| `500` | Service returned `*_FAILED` |
| `502` | Upstream provider failed (DeepInfra) |
| `503` | Dependency down (RabbitMQ); include `Retry-After` |

**How the router picks the status:** the service returns `Response(success=False, code=...)`; the router calls `raise_for(result, action)`, a `core.RaiseFor(<RESOURCE>_OUTCOMES, <RESOURCE>_ERRORS)` instance built once per router from the service's maps. Status comes from the outcome map; a 4xx answers `{detail, errors[]}` with the field from the error map and `type` = the code lowercased; a 5xx answers `{detail}`. Every code the service can return must be in its outcome map (and error map for 4xx) **and** in the decorator's `responses={...}`. No per-router `match` on codes.

## 7. Collections: Pagination, Filtering, Sorting

| Concern | Params | Rule |
|---|---|---|
| Pagination | `page` (≥1, default 1), `size` (1–100, default 20) | Always paginate. Never an unbounded list. |
| Filtering | field names (`batch_id`, `status`) | Only declared filters; unknown params ignored. |
| Date range | `from` (inclusive), `to` (exclusive), ISO 8601 | Logs, readings, audit. |
| Sorting | `sort=field` / `sort=-field` | Default `-created_at`. Whitelisted fields only; else `422`. |
| Search | `q` | Only where useful. |

Time-series reads also accept `interval=1m|5m|1h|1d` for server-side aggregation instead of paging raw rows.

## 8. Endpoint Template (copy this)

```python
@router.post(
    "",
    response_model=Response[BatchRead],
    status_code=status.HTTP_201_CREATED,
    openapi_extra={AUDIT_ACTION_KEY: "batch.create"},
    responses={
        status.HTTP_409_CONFLICT: {"model": ValidationErrorResponse, "description": "Batch code already exists"},
        ...  # every other non-2xx: 401, 403, 422, 500
    },
)
def create_batch(payload: CreateBatchRequest, user: DeveloperOrAdmin, db: Session = Depends(get_db)):  # plain def: sync Session
    result = BatchServices(db).create(payload, actor=user)

    if result.code == "BATCH_CODE_EXISTS":
        raise FieldException(
            status_code=status.HTTP_409_CONFLICT,
            field="code", message=result.message, type="batch_code_exists",
            action="batch.create",
        )
    if result.code == "BATCH_CREATE_FAILED":
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=result.message)

    return result
```

Checklist:
- `response_model`, `status_code`, `openapi_extra={AUDIT_ACTION_KEY: "<resource>.<action>"}`, and `responses={...}` for **every** non-2xx it can return.
- Router declares `dependencies=[Depends(get_current_user)]`; the endpoint declares a role alias (`DeveloperOnly`, `DeveloperOrAdmin`, `AnyRole`), unless public by design (`/auth/sign-in`, `/health`). Data-dependent access (role being assigned, target's role) is checked in the service.
- Responses never include secrets (hashes; tokens only on auth endpoints).
- Audit action names: `<resource>.<action>`, `lower_snake` (`device.command`, `auth.sign_in`).

## 9. Async Work (202 pattern)

For device commands and forecast runs.

1. `POST` validates, publishes to RabbitMQ, returns `202` with `details: { "<job>_id": "...", "status": "queued" }`.
2. Client follows the matching SSE stream or `GET /<resource>/{id}`.
3. Status: `queued` → `running` → `succeeded` | `failed` | `insufficient_data` (forecasts only).
4. Broker unreachable → `503`, no job row.
5. `POST /devices/{device_id}/commands` requires `Idempotency-Key`. A repeat within 24 h returns the original `202` without resending (stops double feeding/aeration).

## 10. Streaming (SSE)

| Rule | Standard |
|---|---|
| Path | `GET /<resource>/stream`, filtered by query params |
| Response | `200`, `text/event-stream`, `Cache-Control: no-cache` |
| Event name | `event: <resource>.<event>` (`scale.reading`, `device.status`) |
| Data | One JSON object per event, a `*Event` schema |
| Heartbeat | `: ping` every 15 s |
| Errors | Before streaming: normal `401`/`403`/`404` JSON. After: `event: error`, then close. |
| Lifetime | Ends at the access token's expiry |

`POST /assistant/chat` replies with SSE, one `*Event` schema each, `null` fields left out:

| Event | Data |
|---|---|
| `thread` | `{thread_id}`, always first |
| `tool` | `{name, label}`: a read tool started; `label` names the source for the user ("Water sensors · now"). A briefing sends one for its snapshot ("Water, crab logs and forecast") |
| `token` | `{content}`: answer text (Markdown) |
| `chart` | `{id, kind: series \| meters, view: chart \| table, title, table: {columns[], rows[][], note?}}` plus `panels[]` (series: `{mark: line \| bar, title, summary, unit, labels[], series[{name, style: solid \| dashed, values[] (null = no value)}], band? {min, max}, statuses?[]}`) or `meters[]` (meters: `{sensor, value, status, warning[], danger[], normal_min, normal_max, normal_range}`). Data a read tool loaded, sent before the answer's text; `view` is `table` only when the user asked for a table |
| `proposal` | `{id, kind: feed \| schedule_switch \| cage_switch, title, detail, confirm_title, confirm_body, confirm_label, pending_label, success_title}` plus `cage_ids` + `cage_names` (feed), `schedule_id` + `is_enabled` (schedule_switch) or `cage_id` + `is_enabled` (cage_switch) |
| `suggestions` | `{questions[1–3]}`: follow-up questions |
| `done` | `{}` |
| `error` | `{detail}`: a plain sentence (model failed, too many steps, the farm's data couldn't be read, nothing was written); the stream ends. Provider text is logged, never sent |

## 10a. WebSocket (live detection only)

SSE is the default. A WebSocket is used only where the browser streams data up and needs a reply per message: live detection.

| Rule | Standard |
|---|---|
| Path | `WS /<resource>/ws` (`/detections/ws`); the browser reaches it through a same-origin Next rewrite (`/ws/detections`) |
| Auth | A `POST /<resource>/tickets` ticket (short-lived, single-use, `type` scoped to the resource) sent as the first text message `{"type":"auth","ticket":…}`. Never a browser JWT, never a ticket in the URL. `Origin` checked before accepting. |
| Client messages | Text JSON for control (`auth`), binary for payloads (`[u32 frame_id][JPEG]`) |
| Server messages | Text JSON, a Pydantic union on `type` (`ready`, `result`, `error`). `error` keeps the socket open. |
| Close codes | `4001` session expired, `4401` bad/used ticket or auth timeout, `4403` origin, `4413` payload too large, `1013` try later (model not loaded, session cap) |
| Lifetime | Ends at the ticket's `session_exp` (the access token's expiry) |

## 11. Endpoint Catalog

Every protected endpoint can also return `401`, `403`, `422`, `500`. Lists take `page` and `size` (§7); only a different default size is noted. SSE streams are open to every signed-in role and return `503` + `Retry-After` when the broker is off or unreachable, unless noted.

### authentication

| Method | Path | Success | Notable errors |
|---|---|---|---|
| POST | `/auth/sign-in` | 200 `LOGIN_SUCCESS` (`needs_onboarding`, `access_token`, `refresh_token`) | 404 email, 401 password, 403 deactivated, 429 |
| POST | `/auth/sign-in/pin` (refresh token as Bearer) | 200 `PIN_VERIFIED` (new `access_token`; refresh token unchanged) | 401 `invalid_pin`; 401 plain detail: bad refresh token or deactivated; 429 |
| POST | `/auth/sign-out` (refresh token as Bearer, no body) | 200 `SIGNED_OUT` (writes `auth.sign_out`; revokes nothing) | 401 plain detail: bad refresh token or deactivated |
| PATCH | `/auth/change-password` | 200 | 400 wrong current, 409 same as current |
| PATCH | `/auth/change-pin` | 200 | 400 wrong current, 409 same as current |
| GET | `/auth/me` (any role) | 200 `USER_FOUND` (`needs_onboarding`) | 401 bad token or deactivated |
| POST | `/auth/onboarding` (`{new_password, new_pin}`; only while `needs_onboarding`) | 200 `ONBOARDED` (both in one commit, `has_default_credentials=false`) | 409 already set up (plain), 409 `default_password` / `default_pin`, 422 |
| GET | `/auth/me/activity` (`?limit=` 1–50, default 5) | 200 `ACTIVITY_LISTED`: caller's own **successful** audit events, newest first (`id, action, target_label, occurred_at`) | 422 |
| PATCH | `/auth/me` (`{name}` only; never email or role) | 200 `USER_UPDATED` (audited `auth.update_me`) | 422 name not 2–150 chars or extra fields |
| GET | `/users` (`?q=&role=&is_active=&sort=`) | 200 `USERS_LISTED` | 403 `STAFF` |
| POST | `/users` (`{name, email, role}`, `role` defaults to `STAFF`; gets default password and pin) | 201 `USER_CREATED` | 403 `STAFF` or non-developer assigning `DEVELOPER`, 409 email exists |
| GET | `/users/{user_id}` | 200 `USER_FOUND` | 404 |
| PATCH | `/users/{user_id}` | 200 `USER_UPDATED` | 403 non-developer touching a developer, 404, 409 email exists |
| DELETE | `/users/{user_id}` | 200 `USER_DEACTIVATED` (`is_active=false`, idempotent) | 403, 404, 409 yourself |
| POST | `/users/{user_id}/reactivate` (no body) | 200 `USER_REACTIVATED` (`is_active=true`, idempotent; credentials unchanged) | 403 non-developer touching a developer, 404 |
| POST | `/users/{user_id}/reset-credentials` (no body; password **and** pin to defaults) | 200 `CREDENTIALS_RESET` | 403, 404, 409 your own account |

Role aliases (`app.core`):

| Alias | Roles | Used for |
|---|---|---|
| `DeveloperOnly` | `DEVELOPER` | nothing yet |
| `DeveloperOrAdmin` | `DEVELOPER`, `ADMIN` | every `/users` endpoint, `POST /batches`, `POST /schedules`, `DELETE /schedules/{schedule_id}`, `POST /schedules/{schedule_id}/restore` |
| `AnyRole` | every role | `GET /batches`, `GET /cages`, `PATCH /cages/{cage_id}`, `POST /feeds`, `GET /schedules`, `PATCH /schedules/{schedule_id}`, crabs (incl. sticker-downloads), logs, `GET /audit-events` (rows scoped by role in the service) |

`/events/stream` only needs a signed-in user (router-level `get_current_user`).

- **User management** is `DEVELOPER` and `ADMIN`, not `STAFF`. Creating, editing, deactivating or resetting a `DEVELOPER` is `DEVELOPER` only (`403 DEVELOPER_ROLE_REQUIRED`), checked in the service because the role is in the payload or row. Every role changes its own password and pin.
- **Deactivated users** get `403 USER_INACTIVE` at sign-in and `401` on refresh/PIN and own-account endpoints; other endpoints accept their access token until it expires (≤ 15 min).
- **Tokens are stateless JWTs**, valid until `exp`; nothing tracks them server-side. `/auth/sign-out` exists only for the audit trail. Deactivated users are rejected on every request through `is_active`.
- **Rate limit:** `/auth/sign-in` and `/auth/sign-in/pin` allow `settings.auth_rate_limit` (10) per `auth_rate_limit_window_seconds` (60) per client IP (first `X-Forwarded-For` hop), then `429` + `Retry-After`. In-process memory, so per API process. It's the only brake on PIN guessing with a stolen refresh token.
- **Onboarding:** new and reset users get `settings.default_user_password` / `default_user_pin` and `has_default_credentials = true`, exposed as `needs_onboarding` on sign-in, PIN sign-in and every `UserRead`. It clears only when **both** are changed via `/auth/change-password` and `/auth/change-pin` (each checks whether the other is still default). The change endpoints never set it back to `true`.

### crab_management

| Method | Path | Success | Notable errors |
|---|---|---|---|
| GET | `/batches` | 200 `BATCHES_LISTED` | 404 `BATCHES_NOT_FOUND` (no batches yet) |
| POST | `/batches` | 201 `BATCH_CREATED` | 403 `STAFF`, 409 code exists |
| GET / PATCH / DELETE | `/batches/{batch_id}` | 200 | 404, 409 batch has crabs (delete) |
| GET | `/crabs` (`?batch_id=&q=`) | 200 | — |
| POST | `/crabs` | 201 | 404 batch, 409 tag/QR exists |
| GET / PATCH / DELETE | `/crabs/{crab_id}` | 200 | 404 |
| POST | `/crabs/sticker-downloads` (`{batch_id, crab_ids[1–500], file_type: pdf\|png, sticker_size_mm: 30\|40\|50, paper: a4\|short\|long}`; called after the browser builds and saves the sheet) | 200 `STICKER_DOWNLOAD_RECORDED` (writes `crab.sticker_download` with the request and `crab_names`; nothing else stored) | 404 `sticker_batch_not_found` (`batch_id`), 404 `sticker_crabs_not_found` (`crab_ids`) |
| GET | `/logs` (size **7**; `?batch_id=&crab_id=&log_type=&from=&to=&sort=`; `sort` ∈ `±created_at`, `±width_mm`, `±weight_g`; range on `created_at`) | 200 `LOGS_LISTED` (empty page is 200) | 422 bad filter, `from ≥ to`, or sort |
| GET | `/logs/daily-summary` (same filters; not audited) | 200 `LOG_SUMMARY_READY` (avg and count of `weight_g` and `width_mm` per farm day (`farm_time_zone`), batch and log type, oldest first) | 422 |
| GET | `/logs/crab-ids` (same filters; not audited) | 200 `LOGGED_CRABS_LISTED` (ids of crabs with a matching log, ascending) | 422 |
| GET | `/logs/{crab_id}` (same query minus `crab_id`) | 200 `LOGS_LISTED` (unknown crab = empty page, not 404) | 422 |
| POST | `/logs` (`{crab_id, batch_id?, log_type = actual, width_mm?, weight_g?}`, at least one measurement) | 201 `LOG_CREATED` (`user_id` = caller) | 404 `crab_not_found` (`crab_id`), 404 `batch_not_found` (`batch_id`), both read from the FK violation on insert (no lookup first) |
| GET / PATCH / DELETE | `/logs/{log_id}` | 200 | 404 |
| GET | `/forecasts/readiness` (`DeveloperOrAdmin`; not audited) | 200 `FORECAST_READINESS` (`{recent_crabs, old_log_crabs, already_forecast_crabs, skipped_crabs, oldest_last_log, newest_last_log}`) | 503 `FORECAST_MODEL_UNAVAILABLE` |
| POST | `/forecasts` (`DeveloperOrAdmin`; optional body: `{}` = every crab with enough logged days, `{crab_id}` = one crab, `include_old_logs: true` = also crabs without enough recent days, listed in `old_log_crab_ids`) | 201 `FORECAST_CREATED` (`{model_version, forecasts: [{crab_id, batch_id, window_start, window_end, points: [{day_offset, day, predicted_width_mm, predicted_weight_g}] × 7}], skipped_crab_ids, already_forecast_crab_ids}`; each point also inserted as a `log_type = prediction` log) | 400 `forecast_insufficient_data` (`crab_id`), 409 `forecast_already_exists` (`crab_id`): an earlier forecast still covers the coming days, 503 `FORECAST_MODEL_UNAVAILABLE` (`Retry-After: 3600`) |
| GET | `/forecasts/model` (any role; not audited) | 200 `FORECAST_MODEL_STATUS` (`{state: training \| missing \| due \| ready, version, trained_at, new_logged_days, retrain_after_days, training: TrainingStatus \| null}`) | — |
| GET | `/forecasts/stream` (SSE) | `forecast.model` (the same `ModelStatus`), current first, then each change | 503 (`Retry-After: 30`) |
| POST | `/forecasts/model-trainings` (`DeveloperOrAdmin`, no body; audited `model_training.create`) | 202 `MODEL_TRAINING_QUEUED` (`TrainingStatus`, `queued`): a gated retrain in its own process | 409 a training is running (plain), 500 process couldn't start |
| GET | `/forecasts/model-trainings` (`DeveloperOrAdmin`; `?status=&sort=`, `sort` ∈ `±started_at`, default `-started_at`; audited `model_training.list`) | 200 `MODEL_TRAININGS_LISTED` (page of `TrainingStatus`) | 422 |
| GET | `/forecasts/model-trainings/{training_id}` (`DeveloperOrAdmin`; not audited, polled) | 200 `MODEL_TRAINING_FOUND` (`TrainingStatus`: `status` per §9, `outcome: promoted \| rejected \| skipped \| null`, `scores` for challenger, champion and baseline as `mae_width_mm`, `mae_weight_g`, `mape_pct`) | 404 `model_training_not_found` (`path.training_id`), 422 |

### devices

| Method | Path | Success | Notable errors |
|---|---|---|---|
| GET | `/water-sensors/thresholds` (`AnyRole`; not audited) | 200 `WATER_SENSOR_THRESHOLDS_LISTED` (`[{sensor, warning, danger, normal_min, normal_max, normal_range}]`; bands `[low, high]`, `null` = no limit; from the root `.env`) | — |
| GET | `/water-sensors/logs` (`AnyRole`; size **7**; `?sensor=&status=normal\|warning\|danger&from=&to=&sort=`; `sensor` repeatable; `sort` ∈ `±measured_at`, default `-measured_at`; audited `water_sensor_log.list`) | 200 `WATER_SENSOR_LOGS_LISTED` (page of log rows) | 422 |
| GET | `/water-sensors/logs/status-counts` (`AnyRole`; `?sensor=&from=&to=`; not audited) | 200 `WATER_SENSOR_COUNTS_READY` (`{normal, warning, danger}`) | 422 |
| GET | `/scales/stream` (SSE) | `scale.reading` (`{device_id, weight_g, received_at}`; crab scale, live only) | 503 |
| GET | `/water-sensors/stream` (SSE) | `water_sensor.reading` (every sensor value plus `statuses`, each sensor → normal/warning/danger; not stored) | 503 |
| GET | `/cages` (size **100**; audited `cage.list`) | 200 `CAGES_LISTED` (page of cages, by group then cage number) | 422 |
| PATCH | `/cages/{cage_id}` (`{is_active}` only: whether schedules feed this cage; audited `cage.update` with before/after) | 200 `CAGE_UPDATED` | 404 `cage_not_found` (`path.cage_id`) |
| GET | `/schedules` (audited `schedule.list`) | 200 `SCHEDULES_LISTED` (excludes soft-deleted, earliest `feed_time` first; empty page is 200) | 422 |
| POST | `/schedules` (`{name, feed_time, days?, group_codes[1–26]}`; `feed_time` farm-clock `HH:MM`, no time zone, on the hour or half hour; `days` ∈ `every-day` (default), `weekdays`, `weekends`, `mon-wed-fri-sun`; repeated `group_codes` merged; audited `schedule.create`) | 201 `SCHEDULE_CREATED` (the schedule) | 403 `STAFF`, 404 `schedule_group_not_found` (`group_codes`): group has no cages |
| PATCH | `/schedules/{schedule_id}` (at least one of `{name, feed_time, days, group_codes, is_enabled}`, create rules; any role may send `is_enabled` alone, other fields need DEVELOPER or ADMIN, checked in the service; audited `schedule.update` with before/after) | 200 `SCHEDULE_UPDATED` | 403 `schedule_edit_forbidden` (`body`), 404 `schedule_not_found` (`path.schedule_id`, also when deleted), 404 `schedule_group_not_found` (`group_codes`) |
| DELETE | `/schedules/{schedule_id}` (soft delete; audited `schedule.delete`) | 200 `SCHEDULE_DELETED` | 403 `STAFF`, 404 `schedule_not_found` |
| POST | `/schedules/{schedule_id}/restore` (no body; idempotent; audited `schedule.restore`) | 200 `SCHEDULE_RESTORED` | 403 `STAFF`, 404 `schedule_not_found` |
| POST | `/feeds` (`{cage_ids[1–100]}`, repeats merged; Feed now and Feed group; audited `feed.create` with the command and cage names) | 202 `FEED_SENT` (`{command, cage_names, sent_at}`: the feeder got it; each cage confirms on `/feeds/stream`) | 400 `feed_cage_not_on_feeder` (`cage_ids`): only A1–E5 are on the feeder, 404 `feed_cage_not_found` (`cage_ids`), 409 `feeder_offline` (`body`): no feeder subscribed, nothing fed, 503 (`Retry-After: 30`) |
| GET | `/feeds/stream` (SSE) | `feed.status` (`{cage_name, status: completed \| invalid_command, received_at}`, one per cage fed by Feed now or a schedule; `cage_name` null on `invalid_command`) | 503 |
| GET | `/devices` | 200 | — |
| POST | `/devices` | 201 | 409 device id exists |
| GET / PATCH / DELETE | `/devices/{device_id}` | 200 | 404 |
| POST | `/devices/{device_id}/commands` | 202 `COMMAND_ACCEPTED` | 404, 400 command not allowed for device, 409 device offline, 503 |
| GET | `/devices/{device_id}/commands/{command_id}` | 200 status | 404 |
| GET | `/devices/stream` (SSE) | `device.status` (`{device: scale \| water_sensors \| feeder, seen_at, alerts: [{sensor, status, value, normal_range}]}`; `alerts` = water sensors at warning/danger; at most every 2 s per device while it sends valid messages) | 503 |

### artificial_intelligence (resource `vision`)

| Method | Path | Success | Notable errors |
|---|---|---|---|
| POST | `/detections/tickets` (every role) | 201 `DETECTION_TICKET_ISSUED` (`{ticket, expires_at}`: 30 s single-use JWT, `type: "detection"`) | 429, 503 model not loaded (`Retry-After`) |
| WS | `/detections/ws` (§10a) | `ready` / `result` / `error` JSON per frame (not stored) | close codes per §10a |
| POST | `/qr/scan` (multipart image) | 200 `QR_DECODED` + linked crab/batch | 413, 415, 404 no QR in image, 404 code not linked |

### audit

| Method | Path | Success | Notable errors |
|---|---|---|---|
| GET | `/audit-events` (size **7**; `?mine=&actor_id=&actor_role=&action=&resource=&outcome=&severity=&target_type=&from=&to=&q=&sort=`; `action`, `resource`, `outcome`, `severity` repeatable; `resource` = the action's first segment (`log` matches `log.list`, `log.create`); `q` searches actor email, action, target label, path, reason; `sort` ∈ `±occurred_at`, `±action`, `±actor_email`, `±outcome`, default `-occurred_at`; audited `audit.list`) | 200 `AUDIT_EVENTS_LISTED` (page of `AuditEventRead`, incl. `source`: `assistant` when the action was confirmed from an assistant card, else `null`) | 403 `others_activity_forbidden` (`actor_id`): `STAFF` asked for another user; 422 bad filter, `from ≥ to`, or `mine` with `actor_id` |

`STAFF` always gets only their own events (the service forces `actor_id`). `ADMIN` and `DEVELOPER` get everyone's; `mine=true` narrows to their own. `/auth/me/activity` stays as the profile's short "recent activity" card.

### system

| Method | Path | Success | Notable errors |
|---|---|---|---|
| GET | `/dashboard/summary` (`AnyRole`; not audited) | 200 `DASHBOARD_SUMMARY_READY` (`{crabs_logged_today, crabs_total, next_feed: {schedule_name, feed_time, at, day_offset} \| null}`; distinct crabs with an actual log since the farm day began; next run of an enabled schedule with an active cage) | 500 |
| GET | `/dashboard/stream` (SSE) | `dashboard.summary` (same object, at once then on each change); reads PostgreSQL, so works with the broker off | — |
| GET | `/events/stream` (SSE) | `system.announcement`, `system.test` (`SystemEvent {type, message, occurred_at}`) | 503 |

### assistant

| Method | Path | Success | Notable errors |
|---|---|---|---|
| POST | `/assistant/chat` (`AnyRole`; `ChatRequest`: `kind: question \| briefing` (default `question`), `message` 1–2000 chars (required for a question, not allowed for a briefing), `thread_id: UUID \| None`) | 200 SSE (§10; temporary, no history). A `briefing` answers with today's recommendations from the water, the crab logs and the forecast. Another user's `thread_id` opens an empty conversation | 429 over 20 questions a minute per user (`Retry-After`), 503 no DeepInfra key (`Retry-After`). A model failure after the stream opened is an `error` event |
