"""Business operations. Every write runs inside one DB transaction chosen by the caller."""

import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Appeal, HistoryEntry
from app.schemas import ActionBody, AppealCreate
from app.states import ALL_ACTIONS, RESIDENT, ROLES, STATES

CREATE_ROLES = frozenset({RESIDENT})


def _now() -> datetime:
    return datetime.now(UTC)


def _history(appeal: Appeal, action: str, role: str, actor: str,
             comment: str | None, from_status: str | None, to_status: str) -> HistoryEntry:
    return HistoryEntry(
        appeal_id=appeal.id, action=action, from_status=from_status, to_status=to_status,
        actor_role=role, actor=actor, comment=comment, occurred_at=_now(),
    )


def create_appeal(session: Session, data: AppealCreate, role: str, actor: str) -> Appeal:
    if role not in CREATE_ROLES:
        raise ApiError(403, "forbidden", "Роль не может создавать обращения")
    now = _now()
    appeal = Appeal(
        id=uuid.uuid4(),
        number=f"AP-{now:%Y%m%d}-{secrets.token_hex(3).upper()}",
        status="new", created_at=now, updated_at=now,
        category=data.category, description=data.description, address=data.address,
        priority=data.priority, contractor_confirmed=False,
    )
    session.add(appeal)
    session.add(_history(appeal, "create", role, actor, None, None, "new"))
    session.flush()
    return appeal


def get_appeal(session: Session, appeal_id: uuid.UUID) -> Appeal:
    appeal = session.get(Appeal, appeal_id)
    if appeal is None:
        raise ApiError(404, "not_found", "Обращение не найдено")
    return appeal


def available_actions(appeal: Appeal, role: str) -> list[str]:
    """Actions the role may run in the current state, ignoring field conditions."""
    state = STATES[appeal.status]
    return [action for action, roles in state.allowed.items() if role in roles]


def perform_action(session: Session, appeal_id: uuid.UUID, role: str, actor: str,
                   action: str, body: ActionBody) -> Appeal:
    if role not in ROLES:
        raise ApiError(403, "forbidden", "Неизвестная роль")
    if action not in ALL_ACTIONS:
        raise ApiError(422, "unknown_action", f"Неизвестное действие: {action}")
    appeal = session.execute(
        select(Appeal).where(Appeal.id == appeal_id).with_for_update()
    ).scalar_one_or_none()
    if appeal is None:
        raise ApiError(404, "not_found", "Обращение не найдено")
    state = STATES[appeal.status]
    if action not in state.allowed:
        raise ApiError(409, "invalid_state",
                       f"Действие {action} недопустимо в состоянии {appeal.status}")
    if role not in state.allowed[action]:
        raise ApiError(403, "forbidden", f"Роль {role} не может выполнить действие {action}")

    previous = appeal.status
    appeal.status = state.execute(appeal, action, body)
    appeal.updated_at = _now()
    session.add(_history(appeal, action, role, actor, body.comment, previous, appeal.status))
    session.flush()
    return appeal


def list_appeals(session: Session, conditions: list, limit: int, offset: int) -> tuple[list[Appeal], int]:
    total = session.scalar(select(func.count()).select_from(Appeal).where(*conditions)) or 0
    rows = session.scalars(
        select(Appeal).where(*conditions)
        .order_by(Appeal.created_at.desc(), Appeal.id.desc())
        .limit(limit).offset(offset)
    ).all()
    return list(rows), total


def history_of(session: Session, appeal_id: uuid.UUID) -> list[HistoryEntry]:
    return list(session.scalars(
        select(HistoryEntry).where(HistoryEntry.appeal_id == appeal_id)
        .order_by(HistoryEntry.occurred_at, HistoryEntry.id)
    ).all())
