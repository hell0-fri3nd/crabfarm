from .cages import router as cages_router
from .feeds import router as feeds_router
from .schedules import router as schedules_router

__all__ = [
    "cages_router",
    "feeds_router",
    "schedules_router",
]
