"""Pydantic models of requests and responses."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AppealCreate(BaseModel):
    category: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1)
    address: str = Field(min_length=1, max_length=255)
    priority: Literal["normal", "urgent"] = "normal"


class ActionBody(BaseModel):
    """Body of POST /actions/{action}. Only the fields the action needs are read."""

    comment: str | None = None
    description: str | None = None
    address: str | None = None
    master: str | None = Field(default=None, max_length=128)
    contractor: str | None = Field(default=None, max_length=128)
    inspection_result: str | None = None
    estimate: Decimal | None = Field(default=None, gt=0)
    visit_at: datetime | None = None


class AppealOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    status: str
    category: str
    description: str
    address: str
    priority: str
    master: str | None
    contractor: str | None
    inspection_result: str | None
    estimate: Decimal | None
    contractor_confirmed: bool
    visit_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AppealList(BaseModel):
    items: list[AppealOut]
    total: int


class HistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    from_status: str | None
    to_status: str
    actor_role: str
    actor: str
    comment: str | None
    occurred_at: datetime


class ActionsOut(BaseModel):
    actions: list[str]
