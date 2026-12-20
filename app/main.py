"""FastAPI application: REST API of the appeal entity ("Обращение жителя")."""

import uuid
from datetime import datetime
from typing import Annotated
from urllib.parse import unquote

from fastapi import FastAPI, Header, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import service
from app.db import session_factory
from app.errors import ApiError
from app.models import Appeal
from app.schemas import (
    ActionBody,
    ActionsOut,
    AppealCreate,
    AppealList,
    AppealOut,
    HistoryOut,
)

app = FastAPI(title="Обращение жителя", version="1.0.0")
API = "/api/v1/appeals"
RoleHeader = Annotated[str, Header(alias="X-Role", min_length=1)]
ActorHeader = Annotated[str, Header(alias="X-Actor", min_length=1, max_length=512)]


def actor_name(raw: str) -> str:
    """X-Actor is sent percent-encoded, because HTTP headers are ASCII-only (e.g. Cyrillic names)."""
    name = unquote(raw).strip()
    if not name or len(name) > 128:
        raise ApiError(422, "validation_error", "X-Actor: имя от 1 до 128 символов")
    return name


@app.exception_handler(ApiError)
async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code,
                        content={"error": exc.code, "detail": exc.detail})


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    detail = "; ".join(
        f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
    )
    return JSONResponse(status_code=422, content={"error": "validation_error", "detail": detail})


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = "not_found" if exc.status_code == 404 else "http_error"
    return JSONResponse(status_code=exc.status_code,
                        content={"error": code, "detail": str(exc.detail)})


@app.post(API, status_code=201, response_model=AppealOut)
def create_appeal(payload: AppealCreate, x_role: RoleHeader, x_actor: ActorHeader) -> Appeal:
    with session_factory()() as session, session.begin():
        appeal = service.create_appeal(session, payload, x_role, actor_name(x_actor))
    return appeal


@app.get(API, response_model=AppealList)
def list_appeals(
    status: Annotated[list[str] | None, Query()] = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    category: str | None = None,
    priority: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AppealList:
    conditions = []
    if status:
        conditions.append(Appeal.status.in_(status))
    if created_from is not None:
        conditions.append(Appeal.created_at >= created_from)
    if created_to is not None:
        conditions.append(Appeal.created_at <= created_to)
    if category is not None:
        conditions.append(Appeal.category == category)
    if priority is not None:
        conditions.append(Appeal.priority == priority)
    with session_factory()() as session:
        items, total = service.list_appeals(session, conditions, limit, offset)
    return AppealList(items=[AppealOut.model_validate(i) for i in items], total=total)


@app.get(f"{API}/{{appeal_id}}", response_model=AppealOut)
def get_appeal(appeal_id: Annotated[uuid.UUID, Path()]) -> Appeal:
    with session_factory()() as session:
        return service.get_appeal(session, appeal_id)


@app.get(f"{API}/{{appeal_id}}/actions", response_model=ActionsOut)
def list_actions(appeal_id: uuid.UUID, x_role: RoleHeader) -> ActionsOut:
    with session_factory()() as session:
        appeal = service.get_appeal(session, appeal_id)
        if x_role not in service.ROLES:
            raise ApiError(403, "forbidden", "Неизвестная роль")
        return ActionsOut(actions=service.available_actions(appeal, x_role))


@app.post(f"{API}/{{appeal_id}}/actions/{{action}}", response_model=AppealOut)
def run_action(
    appeal_id: uuid.UUID,
    action: str,
    x_role: RoleHeader,
    x_actor: ActorHeader,
    body: ActionBody | None = None,
) -> Appeal:
    with session_factory()() as session, session.begin():
        appeal = service.perform_action(session, appeal_id, x_role, actor_name(x_actor), action,
                                        body or ActionBody())
    return appeal


@app.get(f"{API}/{{appeal_id}}/history", response_model=list[HistoryOut])
def get_history(appeal_id: uuid.UUID) -> list[HistoryOut]:
    with session_factory()() as session:
        service.get_appeal(session, appeal_id)
        return [HistoryOut.model_validate(h) for h in service.history_of(session, appeal_id)]


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    try:
        with session_factory()() as session:
            session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        response.status_code = 503
        return {"status": "error", "db": "unavailable"}
    return {"status": "ok", "db": "ok"}
