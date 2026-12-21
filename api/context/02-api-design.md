# 02 — API Design

The HTTP contract between `api/` and its clients (Next.js, scripts).
**The reference implementation is `app/authentication/users/router/auth.py`.** Every new endpoint follows the same pattern.
Architecture and layering rules are in `01-architecture.md`.

---

## 1. Base Rules

| Rule | Standard |
|---|---|
| Base path | `{settings.api_prefix}` (e.g. `/api/v1`), added in `main.py`. Routers never repeat it. |
| Versioning | Put the version in the prefix (`/v1`). A breaking change needs a new prefix, never a silent change. |
| Format | JSON in and out (`application/json`). Exceptions: image upload (`multipart/form-data`) and SSE (`text/event-stream`). |
| JSON field case | `snake_case` (Pydantic default) |
| IDs | UUID strings |
| Date/time | ISO 8601 in UTC with `Z` (`2026-11-08T03:15:00Z`). Plain dates are `YYYY-MM-DD`. |
| Units | In the field name: `width_mm`, `weight_g`, `temperature_c`, `salinity_ppt`, `do_mg_l`. |
| Auth | `Authorization: Bearer <access_token>`. SSE accepts a cookie or `?token=` (see 01 §8). |
| Correlation | Clients may send `X-Correlation-ID`, and the API echoes it back. |

## 2. Resource Naming

- **Resources are plural nouns in kebab-case:** `/batches`, `/crabs`, `/logs`, `/forecasts`, `/devices`, `/scales`, `/water-sensors`, `/detections`.
- **No domain segment in the URL.** The domain is a code concern, so the URL is `/batches`, not `/crab-management/batches`. The resource router's `prefix` is the resource itself, matching `/auth` and `/users` today.
- **Nest at most one level**, and only when the child can't exist without the parent. Logs are the exception, by decision: one `/logs` router, so a crab's logs are read with `GET /logs/{crab_id}` and created with `POST /logs` (`crab_id` in the body). Cross-cutting queries use the top-level collection with filters: `/logs?batch_id=...`. Model trainings are the second exception, by decision: they only exist to serve forecasts, so they live at `/forecasts/model-trainings` (a sub-collection, not under a forecast id).
- **Path parameters** are named `{<resource>_id}`: `{batch_id}`, `{device_id}`.
- **Actions** (non-CRUD verbs) are allowed only when no resource fits. They are always `POST`, in kebab-case:
  - Auth flows: `/auth/sign-in`, `/auth/sign-in/pin`, `/auth/change-password`, `/auth/change-pin` (existing).
  - A state change on one resource: `POST /devices/{device_id}/commands`.
  - When something is created, prefer a sub-resource noun over a verb: `POST /devices/{device_id}/commands`, not `/devices/{id}/send-cmd`.

## 3. Methods

| Method | Use | Body | Success status |
|---|---|---|---|
| `GET` | Read one resource or a list | — | `200 OK` |
| `POST` | Create a resource | create schema | `201 Created` |
| `POST` | Start async work (command, forecast run) | request schema | `202 Accepted` |
| `POST` | Action / RPC (sign-in, scan QR, chat) | request schema | `200 OK` |
| `PATCH` | Partial update (only sent fields change) | update schema, all fields optional | `200 OK` |
| `DELETE` | Delete (soft-delete where the model has `deleted_at`) | — | `200 OK` |

- `PUT` isn't used. Updates are always `PATCH`.
- `GET` never changes state. `DELETE` and `PATCH` are idempotent.
- `DELETE` returns `200` with the envelope, not `204`, so every success has the same body shape (§4).

## 4. Response Shapes

### Success: the envelope (same as `AuthResponse`)

Every success uses the common `Response` schema (`app.core.Response`):

```json
{
  "success": true,
  "message": "Batch created",
  "code": "BATCH_CREATED",
  "details": { "id": "8f0c…", "code": "B-2026-012", "pond_id": "…", "stocked_at": "2026-10-01" }
}
```

| Field | Rule |
|---|---|
| `success` | Always `true` on 2xx |
| `message` | A short, human-readable sentence the UI can show as a toast |
| `code` | `UPPER_SNAKE`, `<ENTITY>_<OUTCOME>`: `BATCH_CREATED`, `BATCH_FOUND`, `BATCHES_LISTED`, `BATCH_UPDATED`, `BATCH_DELETED`, `COMMAND_ACCEPTED`, `LOGIN_SUCCESS` |
| `details` | The payload: one resource (its table model, or a `*Read`, see §5), a page (below), or `null` |

To keep OpenAPI typed, make `Response` generic: `Response[BatchRead]`, `Response[Page[BatchRead]]`.

**List payload** (`details` for every list endpoint):

```json
{ "items": [ … ], "total": 57, "page": 1, "size": 20 }
```

### Errors: the existing exception handlers

| Kind | Raised with | Body |
|---|---|---|
| Field/business error tied to an input | `FieldException(status_code, field, message, type, action)` | `{ "detail": "...", "errors": [{ "field": "email", "message": "Email not found", "type": "email_not_found" }] }` |
| Pydantic validation (§5) | automatic (`RequestValidationError`) → `422` | same `{detail, errors[]}` shape, one entry per field |
| Not tied to a field (auth token, role, 404 by path, 5xx) | `HTTPException(status_code, detail)` | `{ "detail": "..." }` |

- Use `type` in `lower_snake` for error entries (`email_not_found`, `same_password`, `device_offline`). The Next.js side switches on it.
- Use `field` with the request field name, or `"body"`, `"path.<param>"` or `"query.<param>"` when it isn't a body field.
- Never return stack traces, SQL or provider error text. Log them and send a generic `detail`.

## 5. Validation (Pydantic v2 — mandatory on every endpoint)

**All input and output goes through a Pydantic model. No exceptions.** If data crosses the API boundary, a schema validates it first.

| Input | How it is validated |
|---|---|
| JSON body | A `*Request` model as the parameter type |
| Path params | Typed annotations: `batch_id: UUID`. Never a bare `str` for an ID. |
| Query params | One query model per list endpoint: `filters: Annotated[ListLogsQuery, Query()]`, holding `page`, `size`, `sort`, `from`, `to` and the filters. Shared `PageQuery` lives in `core`. |
| Headers we rely on | Typed `Header()` params (`idempotency_key: Annotated[str, Header(min_length=8, max_length=128)]`) |
| Multipart uploads | `UploadFile` + a Pydantic model for the form fields; content type and size checked in a dependency → `415` / `413` |
| SSE query params | Same as query params (a model), validated **before** the stream opens |
| Assistant chat | `ChatRequest` model (`message` length-limited, `thread_id: UUID \| None`) |
| AMQP messages (publish and consume) | `*Event` / `*Message` models. Invalid consumed messages are logged and rejected (dead-lettered), never processed. |

| Output | How it is validated |
|---|---|
| Every response | `response_model=Response[...]` on the decorator. FastAPI validates and filters the output, so extra ORM fields (hashes, internal flags) never leak. |
| Read models | A resource returns **its own** SQLModel table class directly (`Response[Batches]`). Write a `*Read` (`ConfigDict(from_attributes=True)`) only when the table has columns that must not leak (hashes, pins, internal flags), as `UserRead` does, or the response needs another shape. Never return another domain's model. |
| SSE events | Each event's data is a `*Event` model, serialized with `model_dump_json()` |

**Rules**
- **Never** read raw input: no `await request.json()`, no `request.query_params[...]`, no `dict` / `Any` parameters. `Request` may be injected only for metadata (IP, user agent, audit), as `auth.py` does.
- Put constraints in the schema, not the router: `Field(min_length, max_length, ge, le, pattern)`, `EmailStr`, `Literal`/`Enum` for fixed choices (`sensor_type`, `command`, `intent`, `status`).
- Use `@field_validator` / `@model_validator` for normalisation and cross-field rules (lowercase email, `from < to`, `batch_id` XOR `crab_id` on `ForecastRequest`).
- Request models use `ConfigDict(extra="forbid", str_strip_whitespace=True)`, so unknown fields give `422`.
- Update (`PATCH`) models have every field optional. Services apply `payload.model_dump(exclude_unset=True)` so only the sent fields change.
- Validation failures always return `422` through the global handler, in the `{detail, errors[]}` shape (§4). Routers never catch `ValidationError` themselves.
- **Business** validation (exists? unique? allowed for this device?) belongs in the **service** and maps to `400/404/409`, not `422`.
- Numeric sensor/measurement fields carry physical bounds (`width_mm: float = Field(gt=0, le=300)`, `ph: float = Field(ge=0, le=14)`) so impossible values are rejected at the edge.

## 6. Status Codes

| Code | When | Example |
|---|---|---|
| `200 OK` | Read, update, delete or action succeeded | `GET /batches/{id}`, `PATCH /auth/change-password` |
| `201 Created` | A new resource was created; the new resource is returned in `details` (no `Location` header) | `POST /batches` |
| `202 Accepted` | Work was queued; the result arrives later through SSE or polling | `POST /devices/{id}/commands`, `POST /forecasts/model-trainings` |
| `400 Bad Request` | Well-formed request rejected by a business rule | incorrect current password/pin, a log date before the batch's stocking date |
| `401 Unauthorized` | Missing, invalid or expired token, or wrong sign-in credentials; include `WWW-Authenticate: Bearer` for token errors | `/auth/sign-in` wrong password |
| `403 Forbidden` | Authenticated but the role isn't allowed | `STAFF` calling `POST /users` |
| `404 Not Found` | The resource in the path doesn't exist (or is soft-deleted), or a collection that returns 404 when empty (only where the catalog says so) | `GET /crabs/{unknown}`, sign-in email not found (existing), `GET /batches` with no batches (`BATCHES_NOT_FOUND`) |
| `409 Conflict` | Duplicate unique value or a state conflict | email already used, new password same as current, device offline |
| `413 Content Too Large` | Upload over the limit | QR image > `settings.max_upload_mb` |
| `415 Unsupported Media Type` | Wrong upload type | QR scan with a non-image |
| `422 Unprocessable Content` | Pydantic validation failed | pin not 4 digits, `size > 100` |
| `429 Too Many Requests` | Rate limit hit; include `Retry-After` | assistant chat spam, sign-in brute force |
| `500 Internal Server Error` | Unexpected failure (the service returned `*_FAILED`) | DB error |
| `502 Bad Gateway` | An upstream provider failed | DeepInfra error or timeout |
| `503 Service Unavailable` | A dependency is down; include `Retry-After` | RabbitMQ unreachable, worker not consuming |

**How the router chooses the status:** the service returns `Response(success=False, code=...)`, and the router calls `raise_for(result, action)`, a `core.RaiseFor(<RESOURCE>_OUTCOMES, <RESOURCE>_ERRORS)` instance built once per router from the service's own maps. The status comes from the outcome map; a 4xx answers `{detail, errors[]}` with the field from the error map and `type` = the code in lowercase; a 5xx answers a plain `{detail}`. Every code the service can return must be in its outcome map (and, for a 4xx, its error map) **and** in the decorator's `responses={...}`. Don't write a per-router `match` on codes.

## 7. Collections: Pagination, Filtering, Sorting

| Concern | Query params | Rule |
|---|---|---|
| Pagination | `page` (≥1, default 1), `size` (1–100, default 20) | Always paginate lists. Never return an unbounded list. |
| Filtering | field names: `batch_id`, `status`, `device_id`, `sensor_type` | Only filters the endpoint explicitly declares. Unknown params are ignored. |
| Date range | `from`, `to` (ISO 8601, `from` inclusive, `to` exclusive) | Used for logs, readings and audit. |
| Sorting | `sort=field` ascending, `sort=-field` descending | Default is `-created_at`. Only whitelisted fields; anything else is `422`. |
| Search | `q` | Only where it's useful (users by name/email, crabs by tag). |

Time-series reads (sensor readings) also accept `interval=1m|5m|1h|1d` for server-side aggregation instead of paging raw rows.

## 8. Endpoint Template (copy this)

```python
@router.post(
    "",
    response_model=Response[BatchRead],
    status_code=status.HTTP_201_CREATED,
    openapi_extra={AUDIT_ACTION_KEY: "batch.create"},
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Missing or invalid token"},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Role not allowed"},
        status.HTTP_409_CONFLICT: {"model": ValidationErrorResponse, "description": "Batch code already exists"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ValidationErrorResponse, "description": "Invalid batch fields"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"model": ErrorResponse, "description": "Unexpected error creating batch"},
    },
)
def create_batch(                                   # plain def: sync Session (01 §7)
    payload: CreateBatchRequest,
    user: DeveloperOrAdmin,
    db: Session = Depends(get_db),
):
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

Checklist for every endpoint:
- `response_model`, `status_code`, `openapi_extra={AUDIT_ACTION_KEY: "<resource>.<action>"}` and `responses={...}` for **every** non-2xx status it can return.
- The router declares `dependencies=[Depends(get_current_user)]` and the endpoint declares a role alias (`DeveloperOnly`, `DeveloperOrAdmin`, `AnyRole`) (01 §13), unless the endpoint is public by design (`/auth/sign-in`, `/health`). Data-dependent access rules (the role being assigned, the target's role) are role checks in the service.
- Every input (body, path, query, header, upload) is a typed Pydantic model or annotation (§5). Request schemas use `ConfigDict(extra="forbid", str_strip_whitespace=True)` and a `json_schema_extra` example (as in `CreateUserRequest`).
- Response models never include secrets (password/pin hashes, tokens other than on auth endpoints).
- Audit action names are `<resource>.<action>` in `lower_snake`: `batch.create`, `device.command`, `auth.sign_in`.

## 9. Async Work (202 pattern)

Used for device commands and forecast runs.

1. The `POST` validates input, publishes to RabbitMQ, and returns `202` with `details: { "<job>_id": "...", "status": "queued" }`.
2. The client follows progress through the matching SSE stream or `GET /<resource>/{id}`.
3. Status values: `queued` → `running` → `succeeded` | `failed` | `insufficient_data` (forecasts only).
4. If the broker is unreachable, return `503` and don't create the job row.
5. `POST /devices/{device_id}/commands` requires an `Idempotency-Key` header. A repeat with the same key within 24 h returns the original `202` instead of sending the command again, which stops double feeding or double aeration.

## 10. Streaming (SSE)

| Rule | Standard |
|---|---|
| Path | `GET /<resource>/stream`, filtered by query params (`?device_id=`, `?batch_id=`) |
| Response | `200`, `Content-Type: text/event-stream`, `Cache-Control: no-cache` |
| Event name | `event: <resource>.<event>`, e.g. `scale.reading`, `water_sensor.reading`, `device.status`, `forecast.model`, `feed.status` |
| Data | One JSON object per event, validated by a `*Event` schema |
| Heartbeat | `: ping` comment every 15 s |
| Errors before streaming | Normal `401`/`403`/`404` JSON. After the stream starts, send `event: error` and close. |

The assistant chat (`POST /assistant/chat`) also replies with SSE. Its events are `thread` (first event, `{thread_id}`), `token` (`{content}`), `done`, and `error`.

## 10a. WebSocket (live detection only)

SSE stays the default for live data. A WebSocket is used only where the browser streams data up and needs a reply per message: live detection ([ADR-0003](../../docs/adr/0003-live-object-detection-over-websocket.md), full protocol in `docs/yolo/README.md`).

| Rule | Standard |
|---|---|
| Path | `WS /<resource>/ws` (`/detections/ws`). The browser reaches it through a same-origin Next rewrite (`/ws/detections`) |
| Auth | A `POST /<resource>/tickets` ticket (short-lived, single-use, `type` scoped to the resource) sent as the first text message `{"type":"auth","ticket":…}`. Never a JWT from the browser, never a ticket in the URL. `Origin` is checked before accepting |
| Client messages | Text JSON for control (`auth`), binary for payloads (`[u32 frame_id][JPEG]`) |
| Server messages | Text JSON, a Pydantic union on `type` (`ready`, `result`, `error`). `error` keeps the socket open |
| Close codes | `4001` session (access token) expired, `4401` bad or used ticket or auth timeout, `4403` origin, `4413` payload too large, `1013` try again later (model not loaded, session cap) |
| Lifetime | Ends at the ticket's `session_exp` (the access token's expiry), like SSE |

## 11. Endpoint Catalog

Status codes listed are in addition to the defaults every protected endpoint has: `401`, `403`, `422`, `500`.

### authentication

| Method | Path | Success | Notable errors |
|---|---|---|---|
| POST | `/auth/sign-in` | 200 `LOGIN_SUCCESS` (includes `needs_onboarding`, `access_token`, `refresh_token`) | 404 email, 401 password, 403 deactivated, 429 |
| POST | `/auth/sign-in/pin` (refresh token as Bearer) | 200 `PIN_VERIFIED` (new `access_token`; the refresh token is unchanged) | 401 `invalid_pin`, 401 plain detail for a missing/invalid/expired refresh token or deactivated user, 429 |
| POST | `/auth/sign-out` (refresh token as Bearer, no body) | 200 `SIGNED_OUT` (writes the `auth.sign_out` audit event; revokes nothing) | 401 plain detail for a missing/invalid/expired refresh token or deactivated user |
| PATCH | `/auth/change-password` | 200 | 400 wrong current, 409 same as current |
| PATCH | `/auth/change-pin` | 200 | 400 wrong current, 409 same as current |
| GET | `/auth/me` (any role, access token) | 200 `USER_FOUND` (includes `needs_onboarding`) | 401 missing/expired/invalid token or deactivated user |
| POST | `/auth/onboarding` (`{new_password, new_pin}`, access token; only while `needs_onboarding`) | 200 `ONBOARDED` (sets both in one commit, `has_default_credentials=false`) | 409 already set up (plain detail), 409 `default_password` / `default_pin` field errors, 422 |
| GET | `/auth/me/activity` (`?limit=` 1–50, default 5) | 200 `ACTIVITY_LISTED`: the caller's own **successful** audit events, newest first (`id, action, target_label, occurred_at`) | 401, 422 bad `limit` |
| PATCH | `/auth/me` (`{name}` only; any role edits their own name, never email or role) | 200 `USER_UPDATED` (audited as `auth.update_me`) | 401, 422 name not 2–150 chars or extra fields |
| GET | `/users` (`?page=&size=&q=&role=&is_active=&sort=`) | 200 `USERS_LISTED` | 403 `STAFF` |
| POST | `/users` (`{name, email, role}`, `role` defaults to `STAFF`, gets the default password and pin) | 201 `USER_CREATED` | 403 `STAFF`, or non-developer assigning `DEVELOPER`, 409 email exists |
| GET | `/users/{user_id}` | 200 `USER_FOUND` | 404 |
| PATCH | `/users/{user_id}` | 200 `USER_UPDATED` | 403 non-developer touching a developer, 404, 409 email exists |
| DELETE | `/users/{user_id}` | 200 `USER_DEACTIVATED` (sets `is_active=false`, idempotent) | 403, 404, 409 deactivating yourself |
| POST | `/users/{user_id}/reactivate` (no body) | 200 `USER_REACTIVATED` (sets `is_active=true`, idempotent; password and pin unchanged) | 403 non-developer touching a developer, 404 |
| POST | `/users/{user_id}/reset-credentials` (no body: password **and** pin back to the defaults) | 200 `CREDENTIALS_RESET` | 403, 404, 409 your own account |

Endpoints name their allowed roles with the aliases from `app.core` (01 §13):

| Alias | Roles | Used for |
|---|---|---|
| `DeveloperOnly` | `DEVELOPER` | nothing yet |
| `DeveloperOrAdmin` | `DEVELOPER`, `ADMIN` (the farm admin) | every `/users` endpoint, `POST /batches`, `POST /schedules`, `DELETE /schedules/{schedule_id}`, `POST /schedules/{schedule_id}/restore` |
| `AnyRole` | every role | `GET /batches`, `GET /cages`, `PATCH /cages/{cage_id}`, `POST /feeds`, `GET /schedules`, `PATCH /schedules/{schedule_id}`, crabs (including `POST /crabs/sticker-downloads`), logs, `GET /audit-events` (rows scoped by role in the service) |

`/events/stream` only needs a signed-in user (router-level `get_current_user`).

User management is for `DEVELOPER` and `ADMIN`, not `STAFF`. Creating, editing, deactivating or resetting a `DEVELOPER` account is `DEVELOPER` only (`403 DEVELOPER_ROLE_REQUIRED`); the service checks it because the role is in the payload or the DB row. Every role changes its own password and pin through `/auth/change-password` and `/auth/change-pin`. A deactivated user gets `403 USER_INACTIVE` at sign-in and `401` on refresh/PIN and on their own-account endpoints; other endpoints accept their access token until it expires (≤ 15 min, 01 §13).

**Tokens are stateless JWTs** (01 §13): nothing tracks them server-side and a token is valid until its `exp`. `/auth/sign-out` exists only for the audit trail; it doesn't invalidate anything. Deactivated users are rejected on every request through `is_active`.

**Rate limit:** `/auth/sign-in` and `/auth/sign-in/pin` allow `settings.auth_rate_limit` (10) requests per `auth_rate_limit_window_seconds` (60) per client IP (first `X-Forwarded-For` hop), then `429` with `Retry-After`. The counter is in process memory, so it's per API process. It's the only brake on PIN guessing with a stolen refresh token.

**Onboarding.** New and reset users get `settings.default_user_password` / `settings.default_user_pin` and `has_default_credentials = true`, exposed as `needs_onboarding` on sign-in, PIN sign-in and every `UserRead`. It clears only when the user has changed **both** through `/auth/change-password` and `/auth/change-pin` (each checks whether the other is still the default). The change endpoints never set it back to `true`.

### crab_management

| Method | Path | Success | Notable errors |
|---|---|---|---|
| GET | `/batches` (`AnyRole`) | 200 `BATCHES_LISTED` | 401, 404 `BATCHES_NOT_FOUND` (no batches yet) |
| POST | `/batches` (`DeveloperOrAdmin`) | 201 `BATCH_CREATED` | 403 `STAFF`, 409 code exists |
| GET / PATCH / DELETE | `/batches/{batch_id}` | 200 | 404, 409 batch has crabs (delete) |
| GET | `/crabs` (`?batch_id=&q=`) | 200 | — |
| POST | `/crabs` | 201 | 404 batch, 409 tag/QR exists |
| GET / PATCH / DELETE | `/crabs/{crab_id}` | 200 | 404 |
| POST | `/crabs/sticker-downloads` (`AnyRole`; `{batch_id, crab_ids[1–500], file_type: pdf\|png, sticker_size_mm: 30\|40\|50, paper: a4\|short\|long}`; the web app calls it after a QR sticker sheet is saved, because the file is built in the browser) | 200 `STICKER_DOWNLOAD_RECORDED` (writes the `crab.sticker_download` audit event with the request and `crab_names`; nothing else is stored) | 404 `sticker_batch_not_found` (`batch_id`), 404 `sticker_crabs_not_found` (`crab_ids`), 422 |
| GET | `/logs` (`AnyRole`; `?page=&size=` (size defaults to **7**, max 100) `&batch_id=&crab_id=&log_type=&from=&to=&sort=`, `sort` ∈ `±created_at`, `±width_mm`, `±weight_g`, default `-created_at`; `from` inclusive, `to` exclusive, on `created_at`) | 200 `LOGS_LISTED` (a page; an empty page is still 200) | 422 bad filter, `from ≥ to`, or sort |
| GET | `/logs/daily-summary` (`AnyRole`; same filters as `/logs`; not audited) | 200 `LOG_SUMMARY_READY` (`[{day, batch_id, log_type, weight_g_avg, weight_g_count, width_mm_avg, width_mm_count}]`, one row per farm day (`farm_time_zone`), batch and log type, oldest first) | 422 |
| GET | `/logs/crab-ids` (`AnyRole`; same filters as `/logs`; not audited) | 200 `LOGGED_CRABS_LISTED` (the ids of crabs with at least one matching log, ascending) | 422 |
| GET | `/logs/{crab_id}` (`AnyRole`; same query as `/logs` without `crab_id`, paginated; an unknown crab is an empty page, not a 404) | 200 `LOGS_LISTED` | 422 |
| POST | `/logs` (`AnyRole`; `{crab_id, batch_id?, log_type = actual, width_mm?, weight_g?}`, at least one measurement) | 201 `LOG_CREATED` (`user_id` = the caller) | 404 `crab_not_found` (`crab_id`), 404 `batch_not_found` (`batch_id`), read from the foreign-key violation on insert (no lookup first), 422 |
| GET / PATCH / DELETE | `/logs/{log_id}` | 200 | 404 |
| GET | `/forecasts/readiness` (`DeveloperOrAdmin`; not audited) | 200 `FORECAST_READINESS` (`{recent_crabs, old_log_crabs, already_forecast_crabs, skipped_crabs, oldest_last_log, newest_last_log}`) | 503 `FORECAST_MODEL_UNAVAILABLE` |
| POST | `/forecasts` (`DeveloperOrAdmin`; body optional: `{}` = every crab with enough logged days, `{crab_id}` = one crab, `include_old_logs: true` = also crabs without enough recent days, listed in `old_log_crab_ids`) | 201 `FORECAST_CREATED` (`{model_version, forecasts: [{crab_id, batch_id, window_start, window_end, points: [{day_offset, day, predicted_width_mm, predicted_weight_g}] × 7}], skipped_crab_ids, already_forecast_crab_ids}`; each point is also inserted as a `log_type = prediction` log) | 400 `forecast_insufficient_data` (`crab_id`), 409 `forecast_already_exists` (`crab_id`): the crab's (or every eligible crab's) earlier forecast still covers the coming days, 503 `FORECAST_MODEL_UNAVAILABLE` (`Retry-After: 3600`), 500 |
| GET | `/forecasts/model` (any role; not audited; ADR-0005) | 200 `FORECAST_MODEL_STATUS` (`{state: training \| missing \| due \| ready, version, trained_at, new_logged_days, retrain_after_days, training: TrainingStatus \| null}`) | — |
| GET | `/forecasts/stream` (any role; SSE) | 200 `text/event-stream`: `forecast.model` (data: the same `ModelStatus`), the current one first, then each change | 503 broker off or unreachable (`Retry-After: 30`) |
| POST | `/forecasts/model-trainings` (`DeveloperOrAdmin`, no body; ADR-0004; audited as `model_training.create`) | 202 `MODEL_TRAINING_QUEUED` (`TrainingStatus`, `status = queued`): a gated retrain runs in its own process | 409 a training is already running (plain detail), 500 process couldn't start |
| GET | `/forecasts/model-trainings` (`DeveloperOrAdmin`; `?page=&size=&status=&sort=`, `sort` ∈ `±started_at`, default `-started_at`; audited as `model_training.list`) | 200 `MODEL_TRAININGS_LISTED` (a page of `TrainingStatus`) | 422 bad page, status or sort |
| GET | `/forecasts/model-trainings/{training_id}` (`DeveloperOrAdmin`; not audited, polled while a training runs) | 200 `MODEL_TRAINING_FOUND` (`{training_id (UUID), status: queued | running | succeeded | failed | insufficient_data, outcome: promoted | rejected | skipped | null, trigger, started_by, started_at, finished_at, version, scores: {challenger, champion, baseline: {mae_width_mm, mae_weight_g, mape_pct}}, reason}`) | 404 `model_training_not_found` (`path.training_id`), 422 not a UUID |

### devices

| Method | Path | Success | Notable errors |
|---|---|---|---|
| GET | `/water-sensors/thresholds` (`AnyRole`; not audited) | 200 `WATER_SENSOR_THRESHOLDS_LISTED` (`[{sensor, warning, danger, normal_min, normal_max, normal_range}]`, bands are `[low, high]` with `null` for no limit; from the root `.env`) | — |
| GET | `/water-sensors/logs` (`AnyRole`; `?page=&size=` (size defaults to **7**, max 100) `&sensor=` (repeatable) `&status=normal\|warning\|danger&from=&to=&sort=`, `sort` ∈ `±measured_at`, default `-measured_at`) | 200 `WATER_SENSOR_LOGS_LISTED` (a page of `{id, sensor, value, status, measured_at, slot_at, created_at}`; audited as `water_sensor_log.list`) | 422 |
| GET | `/water-sensors/logs/status-counts` (`AnyRole`; `sensor`, `from`, `to`; not audited) | 200 `WATER_SENSOR_COUNTS_READY` (`{normal, warning, danger}`) | 422 |
| GET | `/scales/stream` (every role) | 200 SSE `scale.reading` (`{device_id, weight_g, received_at}`; the crab scale, live only), ends at the access token's expiry | 503 broker off or unreachable (`Retry-After`) |
| GET | `/water-sensors/stream` (every role) | 200 SSE `water_sensor.reading` (`{device_id, temperature_c, ph, salinity_ppt, ammonia_mg_l, turbidity_ntu, do_mg_l, statuses, received_at}`, `statuses` maps each sensor to normal, warning or danger; not stored), ends at the access token's expiry | 503 broker off or unreachable (`Retry-After`) |
| GET | `/cages` (`AnyRole`; `?page=&size=` (size defaults to **100**, max 100); audited as `cage.list`) | 200 `CAGES_LISTED` (a page of `{id, group_code, cage_name, is_active, created_at, updated_at}`, ordered by group, then cage number) | 422 |
| PATCH | `/cages/{cage_id}` (`AnyRole`; `{is_active}`, the only field: whether schedules feed this cage; audited as `cage.update` with before and after) | 200 `CAGE_UPDATED` (the cage) | 404 `cage_not_found` (`path.cage_id`), 422 |
| GET | `/schedules` (`AnyRole`; `?page=&size=`; audited as `schedule.list`) | 200 `SCHEDULES_LISTED` (a page of schedules without soft-deleted ones, earliest `feed_time` first; an empty page is still 200) | 422 |
| POST | `/schedules` (`DeveloperOrAdmin`; `{name, feed_time, days?, group_codes[1–26]}`, `feed_time` is farm-clock `HH:MM` with no time zone, on the hour or half hour, `days` ∈ `every-day` (default), `weekdays`, `weekends`, `mon-wed-fri-sun`, repeated `group_codes` are merged; audited as `schedule.create`) | 201 `SCHEDULE_CREATED` (`{id, name, feed_time, days, group_codes, is_enabled, user_id, created_at, updated_at}`) | 403 `STAFF`, 404 `schedule_group_not_found` (`group_codes`): a group has no cages, 422 |
| PATCH | `/schedules/{schedule_id}` (`AnyRole`; any of `{name, feed_time, days, group_codes, is_enabled}`, at least one, with the same rules as create. Every role may send `is_enabled` alone; the other fields need DEVELOPER or ADMIN, checked in the service; audited as `schedule.update` with before and after) | 200 `SCHEDULE_UPDATED` (the schedule) | 403 `schedule_edit_forbidden` (`body`), 404 `schedule_not_found` (`path.schedule_id`, also for a deleted schedule), 404 `schedule_group_not_found` (`group_codes`), 422 |
| DELETE | `/schedules/{schedule_id}` (`DeveloperOrAdmin`; soft delete; audited as `schedule.delete`) | 200 `SCHEDULE_DELETED` | 403 `STAFF`, 404 `schedule_not_found` |
| POST | `/schedules/{schedule_id}/restore` (`DeveloperOrAdmin`, no body; undoes a delete, idempotent; audited as `schedule.restore`) | 200 `SCHEDULE_RESTORED` (the schedule) | 403 `STAFF`, 404 `schedule_not_found` |
| POST | `/feeds` (`AnyRole`; `{cage_ids[1–100]}`, repeats merged; Feed now and Feed group; audited as `feed.create` with the command and cage names) | 202 `FEED_SENT` (`{command, cage_names, sent_at}`: the feeder got the command; each cage confirms later on `/feeds/stream`) | 400 `feed_cage_not_on_feeder` (`cage_ids`): only A1–E5 are on the feeder, 404 `feed_cage_not_found` (`cage_ids`), 409 `feeder_offline` (`body`): no feeder subscribed, nothing was fed, 503 broker off (`Retry-After: 30`), 500 |
| GET | `/feeds/stream` (every role) | 200 SSE `feed.status` (`{cage_name, status: completed \| invalid_command, received_at}`: one per cage the feeder fed, from Feed now or a schedule; `cage_name` is null on `invalid_command`), ends at the access token's expiry | 503 broker off or unreachable (`Retry-After`) |
| GET | `/devices` | 200 | — |
| POST | `/devices` | 201 | 409 device id exists |
| GET / PATCH / DELETE | `/devices/{device_id}` | 200 | 404 |
| POST | `/devices/{device_id}/commands` | 202 `COMMAND_ACCEPTED` | 404, 400 command not allowed for device, 409 device offline, 503 broker |
| GET | `/devices/{device_id}/commands/{command_id}` | 200 status | 404 |
| GET | `/devices/stream` (every role) | 200 SSE `device.status` (`{device: scale \| water_sensors \| feeder, seen_at, alerts: [{sensor, status, value, normal_range}]}`, `alerts` listing water sensors at warning or danger, at most every 2 s per device while it sends valid messages), ends at the access token's expiry | 503 broker off or unreachable (`Retry-After`) |

### artificial_intelligence (resource `vision`)

| Method | Path | Success | Notable errors |
|---|---|---|---|
| POST | `/detections/tickets` (every role) | 201 `DETECTION_TICKET_ISSUED` (`{ticket, expires_at}`: a 30 s single-use JWT, `type: "detection"`) | 429, 503 model not loaded (`Retry-After`) |
| WS | `/detections/ws` (ticket as the first message, not a Bearer) | live `ready` / `result` / `error` JSON per frame (not stored), see §10a | close 4001 session expired, 4401 bad ticket, 4403 origin, 4413 frame too large, 1013 model unavailable or too many sessions |
| POST | `/qr/scan` (multipart image) | 200 `QR_DECODED` + linked crab/batch | 413, 415, 404 no QR found in image, 404 code not linked to a crab/batch |

### audit

| Method | Path | Success | Notable errors |
|---|---|---|---|
| GET | `/audit-events` (`AnyRole`; `?page=&size=` (size defaults to **7**, max 100) `&mine=&actor_id=&actor_role=&action=&resource=&outcome=&severity=&target_type=&from=&to=&q=&sort=`; `action`, `resource`, `outcome` and `severity` repeat for several values; `resource` is the action's first segment (`log` matches `log.list` and `log.create`); `q` searches actor email, action, target label, path and reason; `sort` ∈ `±occurred_at`, `±action`, `±actor_email`, `±outcome`, default `-occurred_at`) | 200 `AUDIT_EVENTS_LISTED` (a page of `AuditEventRead`: every column except `session_hash`; audited as `audit.list`) | 403 `others_activity_forbidden` (`actor_id`): a `STAFF` caller asked for another user, 422 bad filter, `from ≥ to`, or `mine` with `actor_id` |

Who sees what: `STAFF` always gets only their own events (the service forces `actor_id` to the caller). `ADMIN` and `DEVELOPER` get everyone's, and `mine=true` narrows them to their own. `/auth/me/activity` stays as the short "recent activity" card on the profile.

### system

| Method | Path | Success | Notable errors |
|---|---|---|---|
| GET | `/dashboard/summary` (`AnyRole`; not audited) | 200 `DASHBOARD_SUMMARY_READY` (`{crabs_logged_today, crabs_total, next_feed: {schedule_name, feed_time, at, day_offset} \| null}`; different crabs with an actual log since the farm day began; the next run of an enabled schedule with an active cage) | 500 |
| GET | `/dashboard/stream` (every role) | 200 SSE `dashboard.summary` (the same object, first at once and then on each change), ends at the access token's expiry; reads PostgreSQL, so it works with the broker off | — |
| GET | `/events/stream` (every role) | 200 SSE `system.announcement`, `system.test` (data: `SystemEvent {type, message, occurred_at}`), ends at the access token's expiry | 503 broker unreachable (`Retry-After`) |

### assistant

| Method | Path | Success | Notable errors |
|---|---|---|---|
| POST | `/assistant/chat` (`{thread_id?, message}`) | 200 SSE (temporary, no history) | 403 thread belongs to another user, 429, 502 DeepInfra, 503 |
