from logging.config import fileConfig
from sqlmodel import SQLModel
from app.core import engine

# Import every model module so its table registers on SQLModel.metadata
# before target_metadata is read below. Add new model modules here.
from app.authentication.users.models import Users
from app.core.audit.models import AuditEvents
from app.crab_management.batches.models import Batches
from app.crab_management.crab.models import Crabs
from app.crab_management.logs.models import Logs
from app.devices.feeding.models import (
    Cages,
    ScheduleGroups,
    ScheduleRuns,
    Schedules,
)
from app.devices.water_sensors.models import WaterSensorLogs

from alembic import context


# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
target_metadata = SQLModel.metadata

# Without include_schemas, autogenerate only inspects the default schema and
# re-creates tables living in "auth" on every revision.
TARGET_SCHEMAS = {None} | {t.schema for t in target_metadata.tables.values()}


def include_name(name, type_, parent_names):
    if type_ == "schema":
        return name in TARGET_SCHEMAS
    return True


# Optional: limit autogenerate to specific tables, e.g.
#   alembic -x tables=auth.users revision --autogenerate -m "..."
ONLY_TABLES = {
    t.strip() for t in context.get_x_argument(as_dictionary=True).get("tables", "").split(",") if t.strip()
}


def include_object(obj, name, type_, reflected, compare_to):
    if not ONLY_TABLES:
        return True
    table = obj if type_ == "table" else getattr(obj, "table", None)
    if table is None:
        return True
    return f"{table.schema}.{table.name}" in ONLY_TABLES or table.name in ONLY_TABLES

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)



# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_schemas=True,
        include_name=include_name,
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=True,
            include_name=include_name,
            include_object=include_object,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
