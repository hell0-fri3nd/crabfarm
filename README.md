# CrabFarm

**An IoT and machine learning system for automated mud crab fattening.**

CrabFarm connects the sensors, scale and feeder at a crab farm to a web app. Farm staff use it to watch water quality live, measure each crab and follow its growth, feed on a schedule or with one tap, and ask an AI assistant what needs attention today.

---

## Contents

- [Why CrabFarm](#why-crabfarm)
- [Features](#features)
- [AI Assistant](#ai-assistant)
- [How It Works](#how-it-works)
- [Tech Stack](#tech-stack)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [Connecting the Devices](#connecting-the-devices)
- [Growth Forecast Model](#growth-forecast-model)
- [Project Structure](#project-structure)
- [Design Decisions](#design-decisions)

---

## Why CrabFarm

Mud crab fattening means keeping soft or underweight crabs in cages until they gain weight and harden enough to sell. Most of the work is manual and depends on memory:

- **Water quality changes fast.** A rise in ammonia or a drop in dissolved oxygen can stress or kill crabs before anyone notices.
- **Growth is hard to track.** When crabs are measured by hand on paper, it is hard to tell which ones are growing, which have stalled, and when a batch will be ready.
- **Feeding is repetitive.** Feeding times slip when staff are busy.

CrabFarm addresses each of these with live sensor data, records for every crab, a growth forecast, automated feeding, and an assistant that reads all of it together.

## Features

| Area | What it does |
|---|---|
| **Dashboard** | Today's farm at a glance: live water readings, device status, alerts, the next scheduled feed, and the growth outlook. |
| **Water monitoring** | Live temperature, pH, salinity, ammonia, turbidity and dissolved oxygen from ESP32 sensors. Each reading is marked *normal*, *warning* or *danger* against bands the farm sets. The history is logged every 30 minutes. |
| **Crab tracking (Scan)** | Scan a crab's QR sticker, read its weight live from the crab scale, and measure its carapace width with the camera. Every measurement becomes a log for that crab. |
| **Live detection** | The browser camera streams to a YOLO model that draws the crab and calculates its width in millimetres, using the printed sticker as a scale reference. Nothing is stored. |
| **Growth forecast** | An LSTM model predicts each crab's width and weight for the next 7 days from its last 14 days of logs. Forecasts show as dashed lines next to the measured ones. |
| **Automated feeding** | Feed selected cages now, or set schedules that the worker runs on time. The feeder reports each cage's result live. |
| **Logs and Activity** | Filterable crab logs with forecasts, plus an audit trail of every sign-in, change and device connect or disconnect. |
| **QR stickers** | Generate and print the QR stickers that identify each crab. |
| **Users and roles** | Invite users, assign roles (Developer, Admin, Staff), and guide each new user through onboarding. Users can unlock with a PIN after a short idle period. |
| **AI Assistant** | A chat that briefs you on the farm and answers questions with charts. See [AI Assistant](#ai-assistant). |

## AI Assistant

The assistant is a farm-aware chat built on **LangGraph**. It reads the same data as the rest of the app, through the same permission checks.

- **Morning briefing.** When you open the Assistant, it gives up to three recommendations for today. They are based on one snapshot of the current water readings, the measured crab logs and the saved forecast. Each recommendation cites the number it comes from.
- **Questions in plain language.** One tool-calling agent decides what to read: water now or over time, thresholds, crab logs, growth forecasts, feeding schedules and device status. A question that mixes topics, such as *"Ammonia is high. Will it slow down batch 2?"*, reads the sensors and the forecast in the same answer.
- **Charts from real data.** When the agent reads numbers, the app draws a chart from the rows it read: growth lines, water trends against their normal bands, or per-crab bars. The model never types the numbers itself. Any chart can be shown as a table.
- **Action cards, never silent actions.** The assistant can *propose* feeding cages or switching a schedule or cage on or off. A proposal appears as a card, and nothing happens until a user confirms it. The confirmed action goes through the same endpoint, role check and audit trail as doing it by hand, and is tagged as coming from the assistant.
- **Follow-up suggestions.** Each answer ends with up to three follow-up questions related to what stands out on the farm right now.
- **Guardrails.**
  - The assistant explains stored forecasts. It never invents or recalculates predictions.
  - Conversations are kept in memory only for the live session. No chat history is saved to the database.
  - Questions are rate-limited per user, and each answer uses a limited number of tool calls.
  - If no LLM key is configured, the rest of the app still works and the assistant reports that it is unavailable.

The LLM runs on **DeepInfra** through its OpenAI-compatible API, so the model can be changed in configuration.

## How It Works

```
                         ┌──────────────── Browser (phone, tablet, desktop) ────────────────┐
                         │      Next.js pages · live charts · camera · action cards          │
                         └───────────────────────────────┬──────────────────────────────────┘
                                                         │ HTTPS
                                                   ┌─────▼─────┐
                                                   │   nginx   │  the only public entry point
                                                   └─────┬─────┘
                                                         │
                                         ┌───────────────▼───────────────┐
                                         │  web: Next.js + BFF           │  tokens in httpOnly cookies
                                         └───────────────┬───────────────┘
                                                         │ REST · SSE · WebSocket (live detection)
          ┌──────────────────────────────────────────────▼──────────────────────────────────────────────┐
          │  api: FastAPI                                                                                │
          │  auth · crabs and logs · devices · feeding · forecasts (LSTM) · detection (YOLO) · assistant │
          └───────┬───────────────────────────────┬──────────────────────────────────┬───────────────────┘
                  │ SQL                           │ AMQP                             │ HTTPS
          ┌───────▼───────┐               ┌───────▼────────┐                 ┌───────▼────────┐
          │ PostgreSQL 16 │◀── worker ───▶│  RabbitMQ 4    │                 │ DeepInfra LLM  │
          └───────────────┘  sensor logs, │  + MQTT plugin │                 └────────────────┘
                             schedules,   └───────▲────────┘
                             device audit         │ MQTT :1883
                                   ┌──────────────┼──────────────┐
                              ┌────┴─────┐  ┌─────┴─────┐  ┌─────┴────┐
                              │  Water   │  │   Crab    │  │  Feeder  │
                              │ sensors  │  │   scale   │  │          │
                              └──────────┘  └───────────┘  └──────────┘
                                          ESP8266 / ESP32 devices
```

| Component | Role |
|---|---|
| **Devices** | The water sensors and crab scale publish readings over MQTT. The feeder receives feed commands and reports each cage's result. |
| **RabbitMQ** | One broker for both sides: devices speak MQTT, and the backend speaks AMQP. |
| **api** (FastAPI) | REST API, live streams to the browser over Server-Sent Events, live detection over WebSocket, growth forecasts and the assistant. |
| **worker** | A long-running process from the same codebase. It logs water readings every 30 minutes, records when devices connect or disconnect, and runs scheduled feeds. |
| **web** (Next.js) | The user interface and its own backend-for-frontend (BFF). The browser talks only to Next.js, and access and refresh tokens never leave httpOnly cookies. |
| **PostgreSQL** | One schema per module (auth, crab management, devices, audit), with no foreign keys between modules. |
| **nginx** | Terminates HTTPS and forwards everything to `web`. |

**Main flows**

1. **Live readings:** device → MQTT → RabbitMQ → api → SSE → browser. The worker consumes the same messages to keep the history.
2. **Feeding:** a user or the worker sends a feed command → RabbitMQ → MQTT → feeder → a per-cage status comes back live.
3. **Measuring a crab:** scan the QR → read the live weight → measure width with the camera → save a log.
4. **Forecasting:** the last 14 days of a crab's logs → LSTM → 7 predicted days saved as prediction logs.
5. **Assistant:** a question → the agent reads data through tools → a streamed answer with charts and action cards → the user confirms an action → the normal endpoint runs it.

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS, shadcn/ui, TanStack Query, Recharts, zod, zustand, Motion |
| Backend | Python 3.12+, FastAPI, Pydantic v2, SQLModel, Alembic, PyJWT, Argon2 |
| Database | PostgreSQL 16 |
| Messaging | RabbitMQ 4 with the MQTT, management and Prometheus plugins |
| Computer vision | Ultralytics YOLO, OpenCV |
| Forecasting | PyTorch LSTM, NumPy |
| AI | LangGraph, LangChain, DeepInfra (OpenAI-compatible) |
| Devices | ESP8266/ESP32 (Arduino), PubSubClient (MQTT) |
| Infrastructure | Docker Compose, nginx, Poetry, npm |

## Getting Started

### Prerequisites

- **Docker** with Docker Compose, for the full stack or for the database and broker only
- **Python 3.12+** and **Poetry**, for backend development
- **Node.js 24** and **npm**, for frontend development
- A **DeepInfra API key**. This is optional, and only the assistant needs it.

### 1. Configure

```bash
git clone <repository-url> crabfarm
cd crabfarm
cp .env.example .env
```

Fill in `.env`. At minimum, set the database and RabbitMQ credentials, `SECRET_KEY` and `JWT_SECRET_KEY`. One `.env` at the repository root configures the API, the worker and the web app. See [Configuration](#configuration).

### 2a. Run everything with Docker

```bash
docker compose up -d --build
```

This starts PostgreSQL, RabbitMQ, applies the database migrations, then starts the API, the worker, the web app and nginx. Open **https://localhost** (or your `WEB_ORIGIN`). The certificate is self-signed, so the browser will ask you to accept it once.

| Service | Address |
|---|---|
| Web app | `https://localhost` (port `WEB_PORT`, default 443) |
| RabbitMQ management | `http://localhost:15672` |
| MQTT (devices) | `localhost:1883` |
| PostgreSQL | `localhost:4627` |
| Prometheus metrics | `http://localhost:15692/metrics` |

The first start downloads the YOLO weights, so the API can take up to two minutes to become healthy.

### 2b. Run for development

Start only the database and the broker in Docker:

```bash
docker compose up -d postgre_db rabbitmq
```

**Backend** (from `api/`):

```bash
poetry install
poetry run alembic upgrade head
poetry run uvicorn app.main:app --reload --reload-dir . --reload-dir .. --reload-include .env --timeout-graceful-shutdown 3
```

The API serves on `http://localhost:8000`, with interactive docs at `/docs`.

**Worker** (from `api/`, in a second terminal):

```bash
poetry run python -m app.worker
```

**Frontend** (from `web/`, in a third terminal). Set `API_URL=http://localhost:8000` in the root `.env` first.

```bash
npm install
npm run dev
```

Open `http://localhost:3000`.

### 3. Sign in

The migrations seed one **Admin** account, `hellofriend@crabfarm.ph`. Its password and PIN are not stored in the repository, so ask the project owner for them. Sign in, finish onboarding, then invite the rest of the team from **Users**.

### Checks

```bash
# backend tests (from api/; they need no DeepInfra key)
poetry run pytest

# frontend lint and typecheck (from web/)
npm run lint
npm run typecheck
```

## Configuration

All settings live in the root `.env`. `.env.example` lists every key with a working default where one exists.

| Group | Keys | Notes |
|---|---|---|
| API | `PROJECT_NAME`, `API_PREFIX`, `SECRET_KEY`, `DATABASE_URI` | `API_PREFIX` defaults to `/api/v1`. |
| Public address | `WEB_PORT`, `WEB_ORIGIN` | The address people open. The HTTPS certificate and live detection both use it. |
| Cookies | `COOKIE_SECURE`, `COOKIE_PATH`, `ACCESS_COOKIE_SAMESITE`, `REFRESH_COOKIE_SAMESITE` | Set `COOKIE_SECURE=true` when serving over HTTPS. |
| Sessions | `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS`, `JWT_REFRESH_TOKEN_REMEMBER_ME_DAYS` | "Keep me signed in" uses the remember-me duration. |
| Database | `DB_USER`, `DB_PASSWORD`, `DB_NAME` | Used by the PostgreSQL container. |
| Broker | `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_USER`, `RABBITMQ_PASSWORD` | The devices sign in to MQTT with the same user. |
| Water bands | `WATER_THRESHOLD_TEMPERATURE`, `_PH`, `_SALINITY`, `_AMMONIA`, `_TURBIDITY`, `_OXYGEN` | Inclusive `[low, high]` bands for *normal*. Restart the worker after changing them. |
| Live detection | `YOLO_WEIGHTS`, `YOLO_CONFIDENCE`, `DETECTION_STICKER_MM`, `DETECTION_CAMERA_DISTANCE_MM`, `DETECTION_WIDTH_OFFSET_MM`, `DETECTION_ALLOWED_ORIGINS` | The sticker size and camera distance turn pixels into millimetres. |
| Assistant | `DEEPINFRA_API_KEY`, `DEEPINFRA_BASE_URL`, `DEEPINFRA_CHAT_MODEL` | Leave the key empty to turn the assistant off. |

## Connecting the Devices

The firmware for each device is in `arduino/`:

| Sketch | Device | MQTT topic |
|---|---|---|
| `water_sensors/water_sensors.ino` | Water quality sensors | publishes `crab/sensor` |
| `scales_sensors/scales_sensors.ino` | Crab scale | publishes `crab/scale` every 2 s |
| `feeder/feeder.ino` | Feeder | subscribes to `crab/feeder/command`, publishes `crab/feeder/status` |

To connect a device:

1. Open the sketch in the Arduino IDE and install the ESP8266/ESP32 board package and the **PubSubClient** library.
2. Set the Wi-Fi name and password, `MQTT_SERVER` (the IP address of the machine running RabbitMQ), and the RabbitMQ user and password.
3. Upload the sketch. The device appears as connected on the Dashboard once its first message arrives.

## Growth Forecast Model

The forecast needs a trained model. Until one exists, the app shows "Growth forecasts are off" and offers a **Train model** button to Admins and Developers.

```bash
# from api/
poetry run python -m ml.train_growth_model     # first model: trains and promotes it
poetry run python -m ml.retrain_growth_model   # later retrains: promoted only if it beats the current model
```

A retrain holds out each crab's last 7 days and promotes the new model only when it beats both a straight-line baseline and the current model. Run it weekly, or start it from the app when the model is marked as due. Trained models are saved to `api/ml/models/growth/` and are never committed.

## Project Structure

```
crabfarm/
├── api/                    # FastAPI backend and worker (Python, Poetry)
│   ├── app/                # domains: authentication, crab_management, devices,
│   │                       #   artificial_intelligence (vision), assistant, audit, system, worker
│   ├── migrations/         # Alembic migrations
│   ├── ml/                 # growth model training and saved models, YOLO weights
│   └── tests/
├── web/                    # Next.js frontend and BFF
│   ├── app/                # (auth), (protected)/team-onboarding, (protected)/(portal)
│   └── components/
├── arduino/                # ESP8266/ESP32 firmware: water sensors, scale, feeder
├── nginx/                  # HTTPS entry point
└── docker-compose.yml      # full stack
```

## Design Decisions

| Decision | Why | Trade-off |
|---|---|---|
| **Modular monolith** (one API codebase split by domain, plus a worker from the same code) | A small team can build and deploy one service, and the module boundaries stay clear. | A slow domain shares a process with the others. Modules have no cross-module foreign keys, so one can be moved out later. |
| **RabbitMQ with the MQTT plugin** | One broker serves both the low-power devices (MQTT) and the backend (AMQP), with no separate MQTT server. | The broker is a single point of failure. When it is down, the app reports devices from their last recorded state. |
| **Server-Sent Events for live data** | Readings only flow from the server to the browser, and SSE is simpler than WebSocket and passes through proxies. | Live detection, which streams camera frames up, is the one WebSocket. |
| **BFF with httpOnly cookies** | Tokens are never readable by browser JavaScript, which protects them from XSS. | Every request passes through Next.js on its way to the API. |
| **Forecasts stored as logs** | Predictions sit next to measurements and are drawn on the same charts. | Each run adds rows and never overwrites earlier ones, so the logs table grows over time. |
| **Assistant proposes, the user confirms** | AI mistakes cannot reach the feeder or change settings without a person approving them. | It takes one extra tap compared with letting the assistant act on its own. |
| **In-memory assistant memory** | No chat data to store, secure or migrate. | Conversations end on restart, and the API must run as a single process or with sticky sessions. |

**What to revisit as the farm grows:** multi-device support (device IDs on every stream), a shared store for assistant memory so the API can scale out, nightly forecasts in the worker, and water readings as inputs to the growth model.

## Security

To report a vulnerability, see [SECURITY.md](SECURITY.md). Please do not open a public issue.

## License

[MIT](LICENSE) © 2026 Art Lisboa
