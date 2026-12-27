import os

from alembic.config import Config
from sqlalchemy import inspect

from alembic import command

ALEMBIC_INI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "alembic.ini")

# Predates Alembic: a DB with a "logs" table but no "alembic_version" table was
# built by the old hand-rolled migration logic. Stamp it to the revision that
# matches its actual schema instead of trying to CREATE TABLE a table that's
# already there.
BASELINE_REVISION = "460fde610bf3"


def run(engine):
    config = Config(ALEMBIC_INI)
    config.set_main_option("sqlalchemy.url", str(engine.url))

    inspector = inspect(engine)
    if "logs" in inspector.get_table_names() and "alembic_version" not in inspector.get_table_names():
        command.stamp(config, BASELINE_REVISION)

    command.upgrade(config, "head")
