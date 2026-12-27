from datetime import UTC, datetime
from enum import Enum

from pydantic import NaiveDatetime
from sqlalchemy import Column
from sqlalchemy import Enum as SAEnum
from sqlmodel import Field, SQLModel

MAX_FIELD_LENGTH = 4000


def _utcnow_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class LogType(str, Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class LogEntry(SQLModel, table=True):
    __tablename__ = "logs"

    id: int | None = Field(default=None, primary_key=True)
    entry: str = Field(default="", max_length=MAX_FIELD_LENGTH)
    env: str = Field(default="", max_length=MAX_FIELD_LENGTH)
    app: str = Field(default="", max_length=MAX_FIELD_LENGTH)
    type: LogType = Field(
        default=LogType.INFO,
        sa_column=Column(SAEnum(LogType, name="logtype", create_constraint=True), nullable=False),
    )
    created_at: NaiveDatetime = Field(default_factory=_utcnow_naive)


class LogEntryCreate(SQLModel):
    entry: str = Field(min_length=1, max_length=MAX_FIELD_LENGTH)
    env: str = Field(min_length=1, max_length=MAX_FIELD_LENGTH)
    app: str = Field(default="", max_length=MAX_FIELD_LENGTH)
    type: LogType = LogType.INFO
