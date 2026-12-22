# main.py

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from aio_pika.exceptions import AMQPError
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from app.core import settings, register_exception_handlers

from app.infrastructure.messaging import (
    CRAB_FEEDER_STATUS,
    CRAB_SCALES,
    CRAB_SENSORS,
    FORECAST_EVENTS, 
    RabbitClient, 
    SYSTEM_EVENTS
)
from app.infrastructure.ai import (
    AssistantUnavailable,
    ThreadMemory,
    get_chat_model,
)
from app.infrastructure.streaming import StreamHub
from app.infrastructure.vision import YoloDetector

from app.system import ROUTERS as SYSTEM_ROUTERS
from app.authentication import ROUTERS as AUTH_ROUTERS
from app.crab_management import ROUTERS as CRAB_ROUTERS
from app.crab_management.logs import ModelStatusWatcher
from app.audit import ROUTERS as AUDIT_ROUTERS
from app.artificial_intelligence import ROUTERS as AI_ROUTERS
from app.devices import ROUTERS as DEVICES_ROUTERS
from app.devices.registry import DeviceLastSeen
from app.devices.water_sensors import LatestWaterReading
from app.assistant import ROUTERS as ASSISTANT_ROUTERS
from app.assistant.chat import FarmSnapshots, build_graph

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    broker = RabbitClient()
    app.state.broker = app.state.hub = app.state.latest_water = app.state.device_last_seen = None
    watcher: ModelStatusWatcher | None = None
    if settings.rabbitmq_enabled:
        try:
            await broker.connect()
            hub = StreamHub(
                broker,
                bindings=[SYSTEM_EVENTS, FORECAST_EVENTS],
                device_bindings=[CRAB_SCALES, CRAB_SENSORS, CRAB_FEEDER_STATUS],
            )
            await hub.start()
            app.state.broker, app.state.hub = broker, hub
            watcher = ModelStatusWatcher(broker)
            watcher.start()
            app.state.latest_water = LatestWaterReading(hub)
            app.state.latest_water.start()
            app.state.device_last_seen = DeviceLastSeen(hub)
            app.state.device_last_seen.start()
        except (AMQPError, OSError):
            # Auth and CRUD keep working without the broker; stream endpoints answer 503 until a restart
            logger.exception("RabbitMQ unreachable at startup; live streams are disabled")

    detector = YoloDetector()
    app.state.detector = detector
    try:
        await run_in_threadpool(detector.load)
    except Exception:
        # Missing weights or a failed download: everything else keeps working; detection sockets close with 1013
        logger.exception("YOLO model %s failed to load; live detection is disabled", detector.name)

    app.state.assistant_memory = ThreadMemory()
    app.state.assistant_snapshots = FarmSnapshots(app.state.latest_water)
    app.state.assistant_graph = None
    try:
        get_chat_model("agent")
        app.state.assistant_graph = build_graph(app.state.assistant_memory.checkpointer)
    except AssistantUnavailable:
        logger.warning("DEEPINFRA_API_KEY is not set; /assistant/chat answers 503 until it is")

    yield

    detector.close()
    if app.state.device_last_seen is not None:
        await app.state.device_last_seen.stop()
    if app.state.latest_water is not None:
        await app.state.latest_water.stop()
    if watcher is not None:
        await watcher.stop()
    if app.state.hub is not None:
        await app.state.hub.stop()
    await broker.close()


def create_app(settings) -> FastAPI:
    app = FastAPI(
        title=settings.project_name,
        version="2.0.0",
        lifespan=lifespan,
        description="""
## Crabfarm API

Backend API for the Crabfarm application.

### Features

- Authentication and authorization
- User management
- API health monitoring
- Database integration

### API Documentation

This API provides endpoints for interacting with the Crabfarm backend.
        """,
    )
    
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
        expose_headers=["X-Correlation-ID"],
        max_age=3600
    )

    register_exception_handlers(app)

    for router in (
        *AUTH_ROUTERS,
        *CRAB_ROUTERS,
        *AUDIT_ROUTERS,
        *SYSTEM_ROUTERS,
        *AI_ROUTERS,
        *DEVICES_ROUTERS,
        *ASSISTANT_ROUTERS,
    ):
        app.include_router(router, prefix=settings.api_prefix)


    @app.get("/health", tags=["Health"])
    async def health_check():
        return {
            "status": "ok"
        }

    return app

app = create_app(settings)