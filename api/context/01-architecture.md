# 01 — API Architecture

Architecture rules for `api/`. Read before adding or changing backend code.
If code and this document disagree, the code is wrong unless this document is updated first.

---

## 1. Style

- **Modular monolith.** One deployable codebase, split into **domains**, each split into **resources**.
- **Layered inside every resource:** router → services → models. Schemas are the contract at the edges.
- **Two processes, one codebase** (both import `app.*`):
  - `api`: FastAPI (HTTP, SSE, publishing commands, live detection over WebSocket with YOLO loaded in this process).
  - `worker`: a custom long-running process (growth forecasts, background consumers).

## 2. Stack

| Concern | Choice |
|---|---|
| HTTP framework | FastAPI |
| Validation / DTOs | Pydantic v2 |
| ORM / tables | SQLModel (sync `Session`) on PostgreSQL via psycopg 3 |
| Migrations | Alembic (`api/migrations`) |
| Auth | JWT (PyJWT) + role checks (`core/dependencies.py`) |
| Broker | RabbitMQ with the MQTT plugin (devices speak MQTT, the backend speaks AMQP) |
| Realtime to browser | SSE. A WebSocket only for live detection (§8) |
| Computer vision | Ultralytics YOLO, pretrained `yolo11n.pt` (COCO) for now, in the API process. OpenCV for decoding and the sticker's QR. Width in mm from the 40 mm sticker, or the stand's camera distance and field of view |
| AI orchestration | LangGraph (one tool-calling agent graph, one file per node) |
| LLM provider | DeepInfra, through its OpenAI-compatible endpoint (`langchain-openai` `ChatOpenAI` with `base_url`) |
| Growth forecasting | PyTorch LSTM + linear output layer (`nn.LSTM` → `nn.Linear`, trained together): a window of daily (width, weight) rows → the next day, rolled forward 7 days. Min-max scaling fixed at training and saved in the checkpoint (`.pt`, loaded with `weights_only=True`). Features in plain Python + NumPy, no pandas |

## 3. System Data Flow

```
LIVE DEVICE DATA (one way; SSE, not WebSocket: data only flows down)
Device ──MQTT──▶ RabbitMQ ──AMQP──▶ FastAPI GET /<resource>/stream ──SSE──▶ Next.js
                    └──AMQP──▶ worker (water sensor logs every 30 min, connect/disconnect audit)

CONTROL COMMANDS
Next.js ──POST──▶ FastAPI POST /devices/{id}/commands ──AMQP──▶ RabbitMQ ──MQTT──▶ device   (planned, generic)
Feeder (built, one device, no device id):
Next.js ──POST {cage_ids}──▶ POST /feeds ──AMQP crab.feeder.command (amq.topic, mandatory)──▶ MQTT crab/feeder/command ──▶ feeder
worker scheduled feeder (at each schedule's time) ──▲
feeder ──MQTT crab/feeder/status {"command","feeder","status"} per cage──▶ StreamHub ──▶ GET /feeds/stream ──SSE feed.status──▶ Next.js

LIVE DETECTION (browser webcam, no broker, nothing stored)
Next.js Server Action ──BFF──▶ POST /detections/tickets ──▶ 30 s single-use ticket
Browser ──wss <web origin>/ws/detections (Next rewrite)──▶ WS /detections/ws
   ──▶ decode (OpenCV) ──▶ YOLO (1-thread executor) ──▶ width in mm ──▶ JSON boxes + measurement ──▶ overlay

QR SCAN
Next.js ──POST image──▶ POST /qr/scan ──▶ decode ──▶ look up crab/batch ──▶ JSON

ASSISTANT (one chat, one agent; in-memory checkpointer by thread_id, nothing in the DB)
Next.js ──POST {thread_id, message}──▶ /assistant/chat ──▶ LangGraph: agent ⇄ tools → follow_ups
                                                               │   ├──read tools──▶ domain services
                                                               │   └──propose tools──▶ an action card only
                                                               └──SSE (thread, tool, chart, token, proposal, suggestions, done | error)──▶ Next.js
Card confirmed in the browser ──same Server Action as Feeding, X-Crabfarm-Source: assistant──▶ POST /feeds, PATCH /schedules/{id}, PATCH /cages/{id}

GROWTH FORECAST (7 days from the last 14 days of logs)
worker scheduler (nightly) ─┐
Next.js ──POST /forecasts ──┴─AMQP worker.forecast.run──▶ worker: 14-day logs → features → model → 7 days → PostgreSQL
                                 └──AMQP forecast.completed.{batch_id}──▶ FastAPI SSE ──▶ Next.js
Next.js ──GET /forecasts/...──▶ stored rows;  Assistant ──tool──▶ log services (prediction logs) ──▶ LLM explains the numbers
```

**Built device streams** (one device each, no device id; live only, the streams store nothing; `received_at` is stamped by the API):
- **Crab scale** (ESP32): MQTT `crab/scale` `{"weight": 554.00, "unit": "grams"}` every 2 s. `devices/scales` serves `GET /scales/stream` → `scale.reading {device_id: null, weight_g, received_at}`. Scan's Weight (g) fills from it.
- **Water sensors** (ESP32): MQTT `crab/sensor` `{"temperature", "ph", "salinity", "ammonia", "turbidity", "dissolved_oxygen"}`. `devices/water_sensors` serves `GET /water-sensors/stream` → `water_sensor.reading {device_id: null, temperature_c, ph, salinity_ppt, ammonia_mg_l, turbidity_ntu, do_mg_l, statuses (normal | warning | danger per sensor), received_at}`. The worker keeps the history (§10). Thresholds come from the root `.env` (`WATER_THRESHOLD_<SENSOR>`, defaults in `core/config.py`), read by API and worker in `devices/water_sensors/thresholds.py`; the web gets them from `GET /water-sensors/thresholds`.
- **Device presence:** `devices/registry` serves `GET /devices/stream` → `device.status {device: scale | water_sensors | feeder, seen_at, alerts: water sensors reading warning or danger}`, at most every 2 s per device while it sends valid messages. Devices have no presence signal, so the web treats 10 s of silence as not connected. `DeviceLastSeen` (created in the lifespan, `app.state.device_last_seen`) keeps each device's last valid message time in memory and applies the same 10 s (`LIVE_WINDOW_SECONDS`), so the assistant and the web agree on who is connected.

**Feeder** (ESP8266, `arduino/feeder/feeder.ino`):
- The command is the feeder's own plain text, not JSON: `A1`, a group `A`, groups `ABCE`, `ALL`, and `!` plus comma-separated cages to skip (`AB!A3,B2`). `devices/feeding` `FeederCommand` builds it from cage names; only A1…E5 are on the feeder.
- The publish is mandatory and not persistent: RabbitMQ returns it when no MQTT client is subscribed (clean session, so the subscription goes with the feeder), and the API answers `409 feeder_offline` instead of a command that runs later.
- Heartbeat: `{"command":"PING","feeder":"","status":"ONLINE"}` on `crab/feeder/status` every 2 s. `devices/registry` counts it (and every reply) as connected; `/feeds/stream` drops it.
- A dropped Wi-Fi link still routes commands until RabbitMQ's MQTT keepalive (~22 s) closes it, so the web waits for each cage's reply before showing Fed.

### Broker topology

The RabbitMQ MQTT plugin maps MQTT topics onto `amq.topic` and turns `/` into `.`.

| Purpose | MQTT topic (device side) | AMQP routing key (backend side) | Exchange |
|---|---|---|---|
| Sensor readings | `farm/{device_id}/sensors/{sensor_type}` | `farm.{device_id}.sensors.{sensor_type}` | `amq.topic` |
| Crab scale weight (one scale) | `crab/scale` | `crab.scale` (`CRAB_SCALES`) | `amq.topic` |
| Water sensors (one device) | `crab/sensor` | `crab.sensor` (`CRAB_SENSORS`) | `amq.topic` |
| Device commands | `farm/{device_id}/cmd` | `farm.{device_id}.cmd` | `amq.topic` |
| Device ack/status | `farm/{device_id}/status` | `farm.{device_id}.status` | `amq.topic` |
| Feeder command (one feeder, plain text) | `crab/feeder/command` | `crab.feeder.command` (`CRAB_FEEDER_COMMAND`) | `amq.topic` |
| Feeder reply, one per cage fed | `crab/feeder/status` | `crab.feeder.status` (`CRAB_FEEDER_STATUS`) | `amq.topic` |
| Forecast request | — | `worker.forecast.run` | `crabfarm.events` (topic) |
| Forecast finished | — | `forecast.completed.{batch_id}` | `crabfarm.events` (topic) |

- Routing keys, exchange and queue names are constants in `app/infrastructure/messaging/topics.py`. Never write them as string literals elsewhere.
- Every message body is JSON, validated by a Pydantic schema on publish and consume. The one exception is the feeder's plain-text command, built by `FeederCommand` from validated cage names.

## 4. Folder Layout

```
api/app/
├── main.py                 # create_app(), mounts every domain's ROUTERS, lifespan starts/stops infra
├── core/                   # cross-cutting, no business features
│   ├── config.py           # Settings (pydantic-settings)
│   ├── database.py         # engine, SessionFactory, get_db, Base
│   ├── exceptions.py       # FieldException, handlers
│   ├── security/           # jwt_manager, roles, rate_limit
│   └── audit/              # audit trail
├── infrastructure/         # technical clients only, no business rules, no routers
│   ├── messaging/          # RabbitMQ connection, publisher, consumer, topics.py
│   ├── streaming/          # SSE hub: AMQP → in-process fan-out → per-client queues
│   ├── vision/             # YOLO detector, JPEG decode, px → mm, QR decoder
│   ├── ml/                 # growth model, ModelRegistry (versioned checkpoints, current.json, training lock), loader
│   └── ai/                 # get_chat_model (DeepInfra), ThreadMemory (in-memory LangGraph checkpointer + idle eviction)
├── authentication/
│   ├── api.py              # ROUTERS
│   └── users/
├── crab_management/
│   ├── api.py
│   ├── crab/
│   └── logs/               # /logs, /forecasts (saved as prediction logs), model status + stream, model trainings
├── devices/                # every MQTT device on the farm
│   ├── api.py
│   ├── scales/             # GET /scales/stream (live only, no tables)
│   ├── water_sensors/      # live stream, /water-sensors/logs (every 30 min), thresholds, LatestWaterReading (newest reading in memory)
│   ├── feeding/            # /cages, /schedules, /feeds (+ feed.status stream), schedule runs for the worker
│   └── registry/           # GET /devices/stream, connection audit, DeviceLastSeen (each device's last message in memory); no tables; registry and commands planned
├── artificial_intelligence/
│   ├── api.py
│   ├── vision/             # detection tickets + WS (no tables)
│   └── qr/                 # QR scan (planned)
├── audit/                  # reads the trail core.audit writes (no tables of its own)
│   ├── api.py
│   └── events/             # GET /audit-events: filtered, paginated, scoped by role
├── system/                 # cross-cutting live channel (no tables)
│   ├── api.py
│   ├── dashboard/          # GET /dashboard/summary, /dashboard/stream
│   └── events/             # GET /events/stream: system.<type> events over SSE
├── assistant/
│   ├── api.py
│   └── chat/               # single chat endpoint + LangGraph (graph/); no tables
└── worker/
    ├── __main__.py         # python -m app.worker
    ├── runner.py           # starts/stops jobs, handles signals
    └── jobs/               # one file per job

api/ml/                     # OUTSIDE app/: offline training only, never imported by app/
├── train_growth_model.py   # trains and promotes WITHOUT the gate (first model, manual override)
├── retrain_growth_model.py # gated retrain
└── models/                 # artifacts (gitignored): growth/ (growth-lstm-<version>.pt, current.json, trainings/<training_id>.json), yolo11n.pt
```

Domains: `authentication`, `crab_management`, `devices`, `artificial_intelligence`, `assistant`, `audit`, `system`. To add a domain, update this file first.

- `audit/events` has no `models` layer: `core.audit` owns and writes `audit.audit_events`; this domain only reads it through `core.audit`. A STAFF caller only sees their own events; the service enforces it, because the rule depends on the query (§13).
- `system/events` (no `models`) is the reference stream: copy its router/services/dependencies when a domain adds its own `/<resource>/stream`.

## 5. Resource Anatomy (non-negotiable)

Every resource (`<domain>/<resource>/`) has these parts:

| Part | Responsibility | Must NOT |
|---|---|---|
| `__init__.py` | Public surface. Re-exports router, services, schemas and dependencies via `__all__`; callers import the **package**, never a file inside it. | contain logic |
| `router` | HTTP only: declare the endpoint, inject dependencies, call **one** service method, return a schema. | query the DB, hold business rules, touch the broker |
| `schemas` | Pydantic v2 request/response/event models (`*Request`, `*Response`, `*Read`, `*Event`). A resource with nothing to hide returns its own table model instead of a `*Read`. | import services, or another domain's models |
| `models` | SQLModel `table=True` classes, inheriting `core.Base`. Leave it out **only** when the resource owns no tables (e.g. `assistant/chat`, `artificial_intelligence/vision`, `devices/scales`, `devices/registry`, `system/events`). | contain business logic or import schemas |
| `services` | Business logic: queries, transactions, rules, publishing via `infrastructure`, audit. A class with methods (`CrabServices`). | import `fastapi` (except `HTTPException`-free domain errors), know about request objects |
| `dependencies` | `Depends()` providers: current user, role guards, "load resource or 404". | contain business rules |

**Guards** live in `core.dependencies` and are imported from `app.core`, so no domain depends on `authentication`. Never copy a guard into another domain.
- `get_current_user` builds `core.AuthUser` (`id`, `role`, `email`, `expires_at`) from the access token in one decode, no DB read, so core never knows the `Users` model.
- `require_roles(*roles)` and the `AuthUser`-typed aliases `CurrentUser`, `DeveloperOnly`, `DeveloperOrAdmin`, `AnyRole`, used as `actor: DeveloperOrAdmin`.
- Only `authentication.users` reads the user row, through `load_user(token)`: `get_refresh_user` (refresh and PIN) and `AccountUser` (endpoints that change the user's own account).

Each **domain** also has `api.py` (`ROUTERS = [...]`, its resource routers; only `main.py` consumes it) and an `__init__.py` re-exporting `ROUTERS`.

### File vs. folder

A layer **starts as a single file** (`router.py`, `schemas.py`, `models.py`, `services.py`, `dependencies.py`). When it holds more than one concern (two entities, or auth and user endpoints), it becomes a **folder** of the same name whose `__init__.py` re-exports the same names, so imports don't change:

```
crab/router.py  →  crab/router/__init__.py (exports `router`), crab/router/crabs.py, crab/router/batches.py
```

Inside a folder, name files by entity or concern: `crab_services.py`, `batch_services.py`, `user_schemas.py`.

### Resource router conventions

- One `APIRouter(prefix="/<resource-plural>", tags=["<Domain> - <Resource>"])` per resource.
- `main.py` adds `settings.api_prefix`. Routers never hard-code it.
- Every endpoint declares `response_model`, `status_code` and its role dependency.
- Every endpoint input (body, path, query, header, upload) and output is validated by Pydantic.

## 6. Dependency Direction

```
router ──▶ dependencies ──▶ services ──▶ models
   └──────▶ schemas ◀──────────┘
                               ▼
                         infrastructure ──▶ core
```

- Each layer depends only on layers to its right or below. Nothing imports `router` except `api.py`.
- `infrastructure` never imports a domain. `core` never imports `infrastructure` or a domain.
- **Cross-domain:** a service may call another resource's service only through its package: `from app.crab_management.crab import CrabServices`, never `...crab.services.crab_services`.
- A domain never imports another domain's `models`. Ask its service.
- **No foreign keys between modules.** Cross-module references are plain indexed ID columns, validated by services.
- No domain imports `app.worker`. The worker imports domains (services and models), never routers.
- A circular import between domains means a boundary is wrong. Fix the boundary, not with a local import.

## 7. Concurrency Rules

The DB layer is **sync**: SQLModel `Session` from `core.database.get_db`.

| Code | Style |
|---|---|
| CRUD endpoints (anything using `get_db`) | plain `def` (threadpool) |
| Services | plain `def`, `db: Session` as the first argument |
| SSE endpoints | `async def`, return `StreamingResponse` / `EventSourceResponse`, **never** take a `Session` |
| WebSocket endpoints | `async def`, **never** take a `Session`; a receive task and a work task under `asyncio.wait(FIRST_COMPLETED, timeout=<session left>)`, both cancelled on exit |
| YOLO inference (API) | `await detector.infer(image)` on the detector's own `ThreadPoolExecutor(max_workers=1)`, never the event loop or shared threadpool |
| Broker publish/consume | `async` (aio-pika) |
| LangGraph run (`ainvoke` / `astream`) | `async` |
| Async code that needs the DB | `await run_in_threadpool(fn, ...)`, where `fn` opens its own `SessionFactory()` session |
| Worker jobs | own loop; `SessionFactory()` per unit of work |

Never call a sync `Session` directly inside an `async def`.

## 8. Realtime: SSE

- `infrastructure/streaming` runs **one** AMQP consumer (`StreamHub`) per API process: an exclusive auto-delete queue bound to the keys streams need, fanned out to an `asyncio.Queue` per client. The `lifespan` connects the client, declares `crabfarm.events` and starts the hub (today `system.#`, `forecast.#` and the device keys); add a domain's keys there.
- Filtering (by device, pond or camera) happens in the hub, not in per-client RabbitMQ bindings.
- **Broker off by default** (`rabbitmq_enabled=false`; set `RABBITMQ_ENABLED=true`). While it's off or unreachable at startup the API still starts, and stream endpoints answer `503` + `Retry-After` until a restart. Live detection never uses the broker.
- **Per client:** a bounded queue (`sse_client_queue_size`, oldest dropped when full), a `retry: 5000` frame first, `: ping` every `sse_heartbeat_seconds` (15), unsubscribe on disconnect, every broker body validated by the stream's `*Event` schema (invalid ones logged and dropped), and the stream **ends when the access token expires** so the client reconnects with a fresh token.
- **Growth model status:** a watcher (started in the lifespan only when the hub is ready) checks `ModelRegistry.fingerprint()` every `forecast_status_poll_seconds` (5) and recomputes anyway every `forecast_status_refresh_seconds` (60, new logs make a model due). It publishes `ModelStatus` on `forecast.model` only when it changes. `GET /forecasts/stream` sends the caller's snapshot first (read by a sync dependency, off the event loop), then every `forecast.model` event. The retrain process stays broker-free.
- **Dashboard summary:** `GET /dashboard/stream` doesn't use the hub (its figures come from PostgreSQL). Each connection re-reads them off the event loop every `dashboard_poll_seconds` (3) and sends `dashboard.summary` only on change.
- **Auth:** the browser never calls FastAPI; the BFF (`/api/stream/...`) sends `Authorization: Bearer`, so streams use the normal `get_current_user` + `require_roles`. Cookie or `?token=` auth only if a non-BFF client ever streams directly.
- SSE is one-way. Client actions go through normal `POST` endpoints.

### WebSocket: live detection (the only WebSocket)

Frames go up and per-frame results come back, so detection uses a WebSocket.
- **Path:** `WS {api_prefix}/detections/ws`, reached on the web origin at `/ws/detections` through a `next.config.ts` rewrite (Next proxies the upgrade; Route Handlers can't).
- **Auth: ticket, never a JWT in the browser.**
  - `POST /detections/tickets` (Bearer from the BFF, `AnyRole`) returns a 30 s JWT with `type: "detection"`, a `jti` and `session_exp` (the caller's access-token `exp`).
  - The first message must be `{"type":"auth","ticket":…}` within `detection_auth_timeout_seconds`.
  - The `jti` is consumed in an in-process set (single use).
  - `Origin` is checked against `detection_allowed_origins` before accepting.
- **Frames:** binary `[u32 big-endian frame_id][JPEG]` (up to 1280 px on the long side), at most `detection_max_frame_bytes`. A one-slot latest-frame buffer: newer frames replace unprocessed ones, nothing queues.
- **Replies:** text JSON validated by Pydantic: `ready`, `result {frame_id, width, height, inference_ms, boxes[] (normalized), measurement | null}`, `error`.
- **Close codes:** 4001 session expired (closes at `session_exp`, like SSE); 4401 bad, used or late ticket; 4403 origin not allowed; 4413 frame too large; 1013 model not loaded or `detection_max_sessions` reached.
- **Limits:** the `jti` set, session cap and model live in memory, so run the API as a single process.

## 9. Device Commands

- `POST /devices/{device_id}/commands` validates the command against the device's allowed commands and the caller's role, publishes to `farm.{device_id}.cmd`, writes an audit row and returns `202 Accepted` with a `command_id`.
- The device reports back on `farm.{device_id}.status`. The result reaches the UI through SSE, not the POST response.

## 10. Worker

- Separate process: `python -m app.worker`. Same settings and codebase, no FastAPI, never exposes HTTP. RabbitMQ or PostgreSQL being down restarts the jobs after 5 s.
- **Device presence monitor** (24/7): audits only connection changes for every device in `devices.registry.DEVICES`, as `actor_type = SYSTEM`, `service = worker`: `scale.connected`/`.disconnected`, `water_sensor.connected`/`.disconnected`, `feeder.connected`/`.disconnected` (no valid message for `device_offline_seconds`, 30). Reads each device's last audited state at startup so restarts don't repeat it.
- **Water sensor monitor** (24/7, independent of the web app): an exclusive queue on `crab.sensor` keeps only the latest valid reading. Once per `water_sensor_log_interval_minutes` (30) clock slot (:00, :30) it saves all six sensors with status to `devices.water_sensor_logs`. A slot with no current reading is saved if the sensors return within it, otherwise it stays empty. Unique `(sensor, slot_at)` makes restarts harmless. Normal/warning/danger are not audited; the logs record them.
- **Scheduled feeder** (24/7): every `feeding_check_seconds` (15), finds enabled, non-deleted schedules whose farm-clock time today passed less than `feeding_run_grace_minutes` (10) ago on one of their days, with no `schedule_runs` row today. For each: claim the run (`INSERT … ON CONFLICT DO NOTHING` on `(schedule_id, run_date)`), read the active cages in its groups, send `FeederCommand.build(...)` on `crab.feeder.command`, record the status (`sent`, `feeder_offline`, `no_active_cages`, `failed`) and a `schedule.run` audit event by `SYSTEM` (`FAILURE`/`WARNING` when offline). A claimed run is never retried (a retry could feed twice). A plain loop, not APScheduler: the claim already does what a job store would, and it reuses `SCHEDULE_WEEKDAYS`.
- **Detection is not a worker job.** Frames come from the browser over the WebSocket (§8); the **API** loads YOLO once in `lifespan` (`infrastructure/vision`).
  - If the model can't load, the API still starts and detection sockets close with 1013.
  - **Vision writes nothing to the database.** A width becomes permanent only when a user saves it as a crab log (`POST /logs`).
  - The fixed-camera job (RTSP/USB, `/cameras`, `/detections/stream`, `vision.detection.*`, `worker.camera.*`) is dropped. If it returns, it reuses the detector in the worker.
- **Model:** pretrained `yolo11n.pt` (COCO), downloaded by Ultralytics on first load into `api/ml/models/` (gitignored). A custom crab model only changes `yolo_weights` (and optionally `yolo_classes`).
- **Width in mm (camera on a stand 12 in above the crab, pointing down):** the most confident box's **horizontal** span × a scale. The scale is the sticker when its QR is in view (`detection_sticker_mm` 40 × 0.62 = 24.8 mm QR ÷ its px), otherwise the stand (`2 × detection_camera_distance_mm × tan(detection_camera_fov_deg ÷ 2) ÷ frame long side`; defaults 304.8 mm lens-to-shell, 51.4° calibrated on the farm's camera). With the sticker in view the result also reports the implied `fov_deg`, so each camera model is calibrated by copying it into `.env`. Frames are up to 1280 px so the QR is readable.
- QR decoding is light, so it runs **in the API** (`artificial_intelligence/qr`, via `run_in_threadpool`): decodes, looks up the crab or batch, stores nothing.
- The `artificial_intelligence` domain has no `models` layer.

## 11. Assistant (LangGraph)

```
assistant/chat/
├── router.py          # POST /assistant/chat (SSE stream), the ONLY assistant endpoint
├── schemas.py         # ChatRequest {kind, message, thread_id}, one *Event per SSE event
├── services.py        # runs the graph, turns what it does into SSE frames
├── dependencies.py    # graph provider (503 without a key), per-user rate limit
└── graph/
    ├── state.py       # AssistantState: messages (add_messages) + kind + suggestions
    ├── builder.py     # StateGraph wiring, compiled once at startup
    ├── tools/         # read tools, propose tools and the farm snapshot, over domain services
    │   ├── shared.py          # the caller, the farm clock, value formatting, the Markdown table the model reads
    │   ├── labels.py          # what the user sees while a read tool runs
    │   ├── water_tools.py     # WaterNow + get_current_water, get_water_history, get_water_thresholds, their charts
    │   ├── crab_tools.py      # list_crab_logs, get_growth_forecast, their charts
    │   ├── feeding_tools.py   # get_feeding_overview + the three propose tools
    │   ├── device_tools.py    # DeviceConnection + get_device_status
    │   └── snapshot_tools.py  # FarmSnapshot, FarmSnapshots (cache), get_farm_snapshot
    ├── proposals.py   # builds action cards (pure; no I/O)
    ├── charts.py      # builds chart panels and tables from loaded rows (pure; no I/O)
    ├── prompts/       # one Markdown file per node (agent.md, briefing.md, follow_ups.md), read by load_prompt on every call
    └── nodes/         # one file per node, exporting one function
```

- **One chat, one agent.** One endpoint, one compiled graph. A `question` runs `agent ⇄ tools` until the agent answers, then `follow_ups`. The agent holds every tool and picks what a question needs, so a question that mixes jobs ("ammonia is high, will it slow batch 2?") reads both the sensors and the forecast. No intent router: a router sends each question to one node.
- **A `briefing` opens the chat with today's recommendations.** The web asks for one when the Assistant opens (`ChatRequest.kind = "briefing"`, no message). The graph's first edge reads `kind` from the request (no model decides it) and runs `briefing → follow_ups`. The turn is stored as the question "What should I do on the farm today?" plus the answer, so follow-ups keep context and the thread still starts with a user turn.
- **Every recommendation rests on three sources: the water now, the measured crab logs, and the saved forecast.** `FarmSnapshot` (`tools/snapshot_tools.py`) reads all three at one moment and adds what stands out (sensors outside normal or not live, crabs that lost weight, crabs with no measured log in `assistant_growth_days` (14), a missing forecast, a model that is missing or due). Three things use it:
  - the `briefing` node, which reads it itself, so the three sources never depend on the model choosing tools;
  - the agent, whose prompt tells it to call `get_farm_snapshot` before recommending what to do and to give the number each recommendation comes from;
  - `follow_ups`, which gets "what stands out" so a suggestion can point at it.

  `FarmSnapshots` (created in the lifespan, `app.state.assistant_snapshots`) keeps one snapshot for `assistant_snapshot_seconds` (60): each build is several audited reads, and a chat would otherwise repeat them on every message. A database failure raises `SnapshotError`: a briefing ends with an `error` event, the tool tells the model the data couldn't be read, and `follow_ups` goes on without it.

  | Node | Does |
  |---|---|
  | `agent` | Answers, or asks for tools first. Sees the system prompt (farm facts, farm-clock time, the user's role) and the last `assistant_history_messages` (30) messages. Drops tool calls a stopped reply left unanswered. |
  | `tools` | LangGraph `ToolNode` over `TOOLS`. |
  | `briefing` | Writes one opening sentence and up to 3 recommendations of a sentence or two each, under 80 words (it is read on a phone), from one `FarmSnapshot` (one model call, no tools, so no action cards). A part with nothing to act on is left out; a part with no data becomes a recommendation to fill it. |
  | `follow_ups` | Up to 3 follow-up questions for the answer, told what stands out on the farm now. A failure here only means no suggestions. |

  | Read tool | Reads through |
  |---|---|
  | `get_farm_snapshot` | `FarmSnapshots.get`: `read_water_now` + `LogServices.list_measured` (last `assistant_growth_days`) + prediction logs from today on + `ModelStatusServices.snapshot` |
  | `get_current_water(as_table?)` | `LatestWaterReading` (live, within 10 s), else the latest 30-minute log |
  | `get_water_history(sensor?, hours, as_table?)` | `WaterSensorLogServices.list` (newest 500 logs at most; a range cut short says how far back it reaches): per-sensor summary + readings outside normal |
  | `get_water_thresholds` | `WaterSensorThresholdServices.list` |
  | `list_crab_logs(crab?, batch_id?, log_type?, days, as_table?)` | `LogServices.list`, at most `assistant_table_rows` (50) logs with "Showing N of M" (for several crabs with no type asked, logs up to now, so forecasts dated ahead don't fill the page) + `LogServices.list_measured` over the same days for the bars |
  | `get_growth_forecast(crab?, as_table?)` | prediction logs from today on + the last 30 days of measured logs + `ModelStatusServices.snapshot` |
  | `get_feeding_overview` | `ScheduleServices.list`, `CageServices.list`, `FeedingSummaryServices.next_feed` |
  | `get_device_status` | `DeviceLastSeen` (live: a message within 10 s) + `DevicePresenceServices.last_changes` (the worker's last audited connect or disconnect per device, for "since when") |

- **Device status is live first, recorded second.** `get_device_status` lists the crab scale, the water sensors and the feeder as connected or not connected. A connected device gets the time the worker audited its connection; a quiet one gets its last message time, or the audited disconnect when the API hasn't heard from it since it started. With the broker off, or in the first 10 s after a start, a device the API hasn't heard from is reported from the audit trail as "when last recorded", and the tool tells the model it may be out of date. It is not part of `FarmSnapshot`, so the briefing doesn't mention devices.

  | Propose tool | Card (`ProposalEvent.kind`) | The web then calls |
  |---|---|---|
  | `propose_feed(cages, reason)` (cage names, group letters or `ALL`) | `feed` | `POST /feeds` |
  | `propose_schedule_switch(schedule, enabled, reason)` | `schedule_switch` | `PATCH /schedules/{id}` `{is_enabled}` |
  | `propose_cage_switch(cage, scheduled, reason)` | `cage_switch` | `PATCH /cages/{id}` `{is_active}` |

- **Data reaches the user as a chart, never as rows the model typed.** The four chart tools (`CHART_TOOLS`) return `content_and_artifact`: text for the model, and a `ChartEvent` built by `charts.py` from the rows the tool just read. The chat sends it as a `chart` event; the numbers never pass through the model, and the tool's text tells the model not to repeat the rows.

  | Chart tool | Chart (`ChartEvent`) |
  |---|---|
  | `get_growth_forecast(crab)` | `series`: Weight and Width lines by day, Actual (solid) and Forecast (dashed) |
  | `get_growth_forecast()` | `series`: a bar per crab in cage order, its forecast change from its latest measured log (the forecast itself when no crab was measured in the last 30 days) |
  | `list_crab_logs(crab=…)` | `series`: Weight and Width lines by day (a day's latest log is its point) |
  | `list_crab_logs` (batch or all) | `series`: a bar per crab, its newest measured log of the period, read from `list_measured` so crabs past the listed page still get a bar (its newest forecast when only forecasts were asked for or found) |
  | `get_water_history` | `series`: a line per sensor with its normal band and each point's status; over 96 points a range is averaged into buckets that keep the worst status; titled "last N h", or "since <time>" when the 500-log cap cut the range short |
  | `get_current_water` | `meters`: each sensor's value against the farm's own bands |

  - Every chart carries the same data as a `table`. The card opens as a chart; `as_table` (set only when the user asks for a table) opens it as the table. The model writes no table either way.
  - A read with nothing to plot (no logs, silent sensors) returns no artifact and no `chart` event. An artifact that fails `ChartEvent` is logged and dropped; the answer still ends with `done`.
  - No chart for `get_farm_snapshot`, the briefing, `get_feeding_overview`, `get_water_thresholds` or `get_device_status`: recommendations, settings and connection states stay text.
- **The assistant never changes anything.** A propose tool validates the request against the real cages and schedules and returns a card as the tool's artifact; an impossible request (unknown cage, already off) returns the reason to the model instead. The user confirms the card in the web, which runs the **same** Server Action and endpoint as the Feeding page, so role checks, `409 feeder_offline`, the `feed.status` stream and the audit entry are the manual action's own. The web adds `X-Crabfarm-Source: assistant`; `core.audit` writes it to `audit_events.source` (only known values, today `assistant`), and Activity tags the row. Graph tools never send device commands and never write.
- **Follow LangGraph strictly; the app stores no messages.**
  - No conversation, message or report tables, so `assistant/chat` has no `models` layer.
  - Memory is LangGraph state in the **in-memory checkpointer** (`InMemorySaver` inside `infrastructure/ai` `ThreadMemory`, created once in the lifespan), keyed `<user_id>:<thread_id>`. **Nothing is written to PostgreSQL.**
  - **No chat history.** Memory lasts for the live session; a new chat, a restart, or `assistant_thread_idle_minutes` (120) without a message loses it. No endpoint lists, reloads or exports chats.
  - Run the API as a single process, or use sticky sessions for `/assistant/chat`.
  - The client keeps `thread_id` and the visible messages in `sessionStorage` (one tab, one user, never `localStorage`; web/context 01 §9) so a chat survives the PIN unlock when the session expires, or omits `thread_id` and the server creates a UUID returned in the `thread` event. An unknown or expired `thread_id` silently starts a new conversation.
  - The user id is part of the memory key, so a `thread_id` from another user opens an empty conversation, never theirs.
  - History and trimming use LangGraph and LangChain features (`add_messages` reducer, `trim_messages` in the agent node). Never hand-roll them with tables.
- Nodes get data **only** through `tools/`, which calls domain services through their packages with the caller as `actor` (so service-level role rules and read audits apply) and a `SessionFactory()` session per call. Nodes never query the DB or broker.
- **LLM provider is DeepInfra.** `infrastructure/ai/llm.py` `get_chat_model(purpose)` returns `ChatOpenAI(base_url=settings.deepinfra_base_url, api_key=settings.deepinfra_api_key, model=settings.deepinfra_chat_model, streaming=True)`; base URL `https://api.deepinfra.com/v1/openai`; default model `deepseek-ai/DeepSeek-V4.1-Flash-1214`.
  - Nodes call `get_chat_model(...)`; never construct a client or import a provider SDK (`ChatModelError` is re-exported from `infrastructure/ai`), so switching models or providers only touches `infrastructure/ai` and `Settings`.
  - The default model thinks before it answers, and the thinking counts against `max_tokens`: with a small cap the reply comes back empty. So `briefing` and `follow_ups` run with `reasoning_effort="none"`, and `agent` keeps its thinking with a roomy cap (4000). A turn that still ends with no text and no card sends an `error` event, never an empty `done`.
  - `purpose` (`agent`, `briefing`, `follow_ups`) sets temperature, output cap and reasoning effort today; a model per purpose is one more setting.
  - The model must support tool/function calling.
  - Never hard-code keys or model IDs; they come from `Settings`. Never log the key.
  - No key: the API starts, logs a warning and `/assistant/chat` answers `503`.
- Chat replies stream over SSE from `graph.astream(stream_mode=["messages", "updates"])`: `token` from the `agent` and `briefing` nodes' chunks only, `tool` when the agent asks for a read tool (and once at the start of a briefing, for the snapshot), `chart` from a chart tool's artifact, `proposal` from a propose tool's artifact, `suggestions` from `follow_ups` (02 §10). A chart alone is not an answer: a turn still needs text or a card.
- Limits: `assistant_rate_limit` (20) questions per `assistant_rate_limit_window_seconds` (60) **per user** (a farm shares one IP), `assistant_max_tool_rounds` (6) per question, `deepinfra_timeout_seconds` (60).
- The LLM **explains** stored forecast numbers; it never invents or recomputes predictions (§12).
- Tests: `poetry run pytest` (`api/tests/`): card builders, chart builders and the chart tools' builders, memory, latest reading, device last seen and the device status text, the farm snapshot, the stream (questions and briefings) with a stand-in model, the endpoint's status codes.

## 12. Growth Forecast (ML)

Predicts **carapace width and weight for each of the next 7 days** from the **last 14 days** of crab logs.

**Code:** inside `crab_management/logs/` (router, schemas, services split per concern), because forecasts are prediction logs: no tables of their own, each predicted day is a `crab_management.logs` row with `log_type = prediction`.

**Endpoints**
- `POST /forecasts` (`DeveloperOrAdmin`): body optional, `{}` forecasts every crab, `{crab_id}` one crab → `201 FORECAST_CREATED`. Result: `model_version`, `forecasts`, `skipped_crab_ids`. Audited once as `forecast.create`.
- `GET /forecasts/readiness`, `GET /forecasts/model`, `GET /forecasts/stream`.
- `POST /forecasts/model-trainings` (`DeveloperOrAdmin`, 202), `GET /forecasts/model-trainings`, `GET /forecasts/model-trainings/{training_id}`.

**Rules**
- **Who runs it:** on demand, **in the API request**. The model is small (ms per crab), so no worker yet. A nightly run, if added, goes in the worker (`jobs/growth_forecast.py`) and calls the same `ForecastServices.create()`.
- **Features:** one row per crab per logged day, from that day's **latest** measured log (both width and weight), never averaged, never mixing crabs. Read through `LogServices.list_measured()` (`DISTINCT ON (crab_id, day)`, UTC calendar days of `created_at`). Training (`api/ml`) and inference share the **same** `ForecastServices.build_features()`, so features never drift. Sensor aggregates may be added later, read through `devices.water_sensors`' service.
- **Scope:** every crab with enough logged days, or one crab with `crab_id`. Crabs with some logs but too few days go in `skipped_crab_ids`; if none qualifies, `422 insufficient_data`.
- **Not enough data:** a crab needs at least `max(forecast_min_logged_days, the model's window_days)` logged days. Never pad or invent rows.
- **Input and dates:** reads the crab's latest `forecast_history_days` (14) logged days, which can be from earlier months. Covers the next `forecast_horizon_days` from today on the farm clock (`farm_time_zone`), or from tomorrow if measured today. The model doesn't roll forward across a gap in the logs.
- **Old logs, only when asked:** `include_old_logs` also forecasts a crab without enough recent days. `GET /forecasts/readiness` reports these crabs so the web can warn first.
- **Stored as prediction logs:** each predicted day is one `logs` row (`log_type = prediction`, `created_at` = that day 00:00 UTC, `user_id` = caller, `batch_id` = the crab's latest batch), all saved in one transaction with `LogServices.create_many()` (no per-log audit). Every run **inserts**; earlier predictions are never replaced or deleted. The web's Predicted (dashed) line reads these rows.
- **Validation of code-built rows:** `Logs` carries the same bounds as `CreateLogRequest` (ids > 0, width 0–300 mm, weight 0–5000 g, at least one measurement). A table model skips validation in `Logs(...)`, so code-built rows use `Logs.model_validate(...)`.
- **No overlapping forecasts:** while the crab's latest prediction log is on or after the new forecast's first day, it isn't forecast again: `{crab_id}` → `409 forecast_already_exists`; `{}` skips it into `already_forecast_crab_ids` (409 if no crab is left).
- **Model missing:** no `current.json` in `forecast_model_dir` → `503 MODEL_UNAVAILABLE`.
- **Model status:** `GET /forecasts/model` (any role, not audited) returns `ModelStatus {state: training | missing | due | ready, version, trained_at, new_logged_days, retrain_after_days, training}`. First match wins: `training` (latest record queued/running, holds the lock, started within `forecast_training_timeout_minutes`), `missing` (no `current.json`), `due` (`new_logged_days` ≥ `forecast_retrain_min_new_days`, counted exactly like the retrain), else `ready`. Live over `GET /forecasts/stream` (§8).
- **Model versions:** the checkpoint stores its version (set by training), returned as `model_version`. The API serves the checkpoint `current.json` names and reloads when a new one is promoted (checked every `forecast_reload_seconds`). The checkpoint holds weights, hidden size, window length, scaling and version as tensors or plain values, so it loads with `weights_only=True`.
- **Training is offline, retraining is gated:** `ml.retrain_growth_model` runs weekly (OS scheduler, later the worker) and from the web's Retrain button via `POST /forecasts/model-trainings`, which takes the training lock and starts it as a **separate process**; the API never trains. It holds out each scored crab's last 7 days and promotes only if the new model beats the straight-line baseline and isn't worse than the current model (`mape_pct`). One training at a time (`.training.lock`, 409). Each training is a record in `ml/models/growth/trainings/` (last 100 kept). `ml.train_growth_model` promotes without the gate (first model). Artifacts are never committed.

## 13. Errors, Auth, Audit

- Services raise domain errors (`FieldException` or domain exceptions in `core/exceptions.py`); `register_exception_handlers` maps them to HTTP. Routers don't build error responses by hand.
- **Auth: two layers, both from `app.core`.**
  1. **Router level, who are you.** Every protected router declares `APIRouter(..., dependencies=[Depends(get_current_user)])`: validates the access token (present, signed, unexpired, type `access`, valid `sub`/`role`) and returns its `AuthUser`, or `401`. No DB read. A router mixing public, refresh-token and access-token routes (only `/auth`) puts the dependency on each endpoint.
  2. **Endpoint level, which roles.** Every protected endpoint names its roles with an alias (`DeveloperOnly` = `DEVELOPER`; `DeveloperOrAdmin` = `DEVELOPER`, `ADMIN`; `AnyRole` = every `Role`, so new roles are included). Endpoints that don't use the actor put `Depends(require_roles(...))` in `dependencies=[...]`. A wrong role gets `403`, audited as `auth.role_denied` by core. This is the **only** place an endpoint's access is checked. `get_current_user` resolves once per request, so the token isn't decoded twice.
  - Roles: `DEVELOPER` (everything), `ADMIN` (the farm admin), `STAFF`. Member name, stored value and API value are the same string. New users default to `STAFF`.
  - **Role comes from the access token, by decision.** Access tokens carry `sub`, `role`, `email`. A role change or deactivation takes effect when the access token expires (≤ `jwt_access_token_expire_minutes`, 15): refresh and PIN load the row, refuse `is_active = false` and issue a token with the current role. `AccountUser` endpoints (`/auth/me`, onboarding, change password or PIN) also load the row and refuse deactivated users.
  - **Tokens are stateless JWTs, by decision.** No session table, revocation list or rotation; a token is valid until its `exp`. Sign-out deletes the client's cookies; `POST /auth/sign-out` only records `auth.sign_out`. Keep access tokens short: it bounds a stolen token and a demoted user's access. Locking everyone out means rotating `jwt_secret_key`.
  - Brute-force protection: `core/security/rate_limit.py` (`rate_limit("<scope>")` endpoint dependency, per client IP, in-process).
  - **Role checks inside a service only when the router can't decide** (the rule depends on request data or a DB row): the service compares roles (`actor.role != Role.DEVELOPER`) and returns a failure code the router maps to `403` (e.g. `DEVELOPER_ROLE_REQUIRED` when a non-`DEVELOPER` touches a `DEVELOPER` account).
- State-changing actions (create/update/delete, device commands, worker control) write an audit entry through `core.audit`.
- **One audit writer: `core.audit.AuditServices`.** `record` writes `audit.audit_events` rows; `record_code` records a service result code (`code → (Outcome, http_status)` from `outcomes`; a failure in `errors` becomes the `{"errors": [...]}` `changes` payload); `record_target` records a code against a resource row.
  - **Nothing resource-specific → no audit file.** The service builds the core class with its maps: `self.audit = audit or AuditServices(outcomes=BATCH_OUTCOMES, errors=BATCH_ERRORS)`, then `self.audit.record_target("batch.create", code, request, actor, target_type="batch", target=batch)`.
  - **Resource-specific events → `<resource>/services/audit_services.py`**, a `<Resource>AuditServices(AuditServices)` subclass that passes its maps to `super().__init__` and adds only events no other module needs (today only `authentication.users`). Token-rejected and role-denied events are recorded by core inside the guards.
  - Never copy outcome maps, error builders or the writer into a resource. A helper two resources need moves into `core.audit`.

## 14. Configuration

- All settings live in `core/config.py` (`Settings`, pydantic-settings, `.env`): DB URI, JWT, RabbitMQ URL, exchange names, YOLO (`yolo_weights`, `yolo_weights_dir`, `yolo_classes`, `yolo_image_size`, `yolo_confidence`, `yolo_device`, `yolo_threads`), detection (`detection_ticket_seconds`, `detection_auth_timeout_seconds`, `detection_max_frame_bytes`, `detection_max_sessions`, `detection_ticket_rate_limit`, `detection_allowed_origins`, `detection_sticker_mm`, `detection_camera_distance_mm`, `detection_camera_fov_deg`, `detection_width_offset_mm`), DeepInfra (`deepinfra_api_key`, `deepinfra_base_url`, `deepinfra_chat_model`, `deepinfra_timeout_seconds`), assistant (`assistant_rate_limit=20`, `assistant_rate_limit_window_seconds=60`, `assistant_history_messages=30`, `assistant_thread_idle_minutes=120`, `assistant_max_tool_rounds=6`, `assistant_table_rows=50`, `assistant_growth_days=14`, `assistant_snapshot_seconds=60`), feeding (`feeding_run_grace_minutes=10`, `feeding_check_seconds=15`), forecast (`forecast_model_dir`, `forecast_history_days=14`, `forecast_horizon_days=7`, `forecast_min_logged_days=5`, `forecast_reload_seconds=60`, `forecast_retrain_min_new_days=20`, `forecast_retrain_min_scored_crabs=3`, `forecast_keep_models=5`, `forecast_training_timeout_minutes=30`).
- Long-lived clients (AMQP connection, SSE hub, YOLO detector, checkpointer + compiled graph) are created in the FastAPI `lifespan` and closed on shutdown, never at import time.
- **Docker:** `api/Dockerfile` builds one image for three compose services. `migrate` runs `alembic upgrade head` and exits; `api` and `worker` start only after it succeeds, so new migrations apply on the next `docker compose up --build`. `api` runs a single uvicorn process (§8, §11) and isn't published: only nginx is, and it reaches the web app alone. Compose overrides the DB and RabbitMQ hosts from the root `.env`, turns `RABBITMQ_ENABLED` on and allows `WEB_ORIGIN` and `https://localhost:<WEB_PORT>` for detection. `ml/models` is the `ml_models` volume, so a new volume has no growth model until `docker compose run --rm api python -m ml.train_growth_model`.

## 15. Checklist: Adding a Resource

1. Create `<domain>/<resource>/` with `__init__.py`, `router.py`, `schemas.py`, `models.py`, `services.py`, `dependencies.py`.
2. Models inherit `core.Base`. Add an Alembic migration.
3. Re-export public names in the resource `__init__.py` with `__all__`.
4. Add the router to the domain's `api.py` `ROUTERS`.
5. New domain: add its `ROUTERS` to `main.py` and update §4.
6. Broker keys go in `infrastructure/messaging/topics.py`.

## 16. Known Deviations to Fix

- `authentication/users/router/auth.py` declares `async def` endpoints but uses the sync `Session`. Convert them to `def` (§7).
- `main.py` has `CRAB_ROUTERS` commented out. Re-enable it once `crab_management` routers follow §5.
- `crab_management/crab/` has no `__init__.py`, so `crab_management/api.py` picks up `crab.router` as a module, not an `APIRouter`. Add `crab/__init__.py` exporting `router` (and the services).
- `crab_management/logs/` has list and create only; `GET`/`PATCH`/`DELETE /logs/{log_id}` aren't built yet.
