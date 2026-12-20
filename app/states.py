"""State pattern: one class per entity state.

Each class lists the actions it accepts with the roles allowed to perform them
(`allowed`) and implements `do_<action>`, which changes the entity fields and
returns the next status. Guards that depend on entity fields are evaluated here.
"""

from decimal import Decimal
from typing import Any, ClassVar

from app.errors import ApiError
from app.models import Appeal
from app.schemas import ActionBody

RESIDENT = "resident"
DISPATCHER = "dispatcher"
MASTER = "master"
CONTRACTOR = "contractor"
SYSTEM = "system"
ROLES = frozenset({RESIDENT, DISPATCHER, MASTER, CONTRACTOR, SYSTEM})

APPROVAL_THRESHOLD = Decimal(30000)  # rubles; estimates above it need dispatcher approval


def _need(value: Any, field: str) -> Any:
    if value is None:
        raise ApiError(422, "invalid_data", f"Не передано обязательное поле: {field}")
    return value


def _need_comment(body: ActionBody) -> None:
    if not body.comment or not body.comment.strip():
        raise ApiError(422, "condition_not_met", "Для действия необходимо указать comment")


def _after_branches(appeal: Appeal) -> str:
    """Called when both parallel branches are complete; the estimate picks the next status."""
    if appeal.estimate is not None and appeal.estimate > APPROVAL_THRESHOLD:
        return AwaitingApprovalState.code
    return AwaitingConfirmationState.code


class State:
    code: ClassVar[str] = ""
    terminal: ClassVar[bool] = False
    allowed: ClassVar[dict[str, frozenset[str]]] = {}

    def execute(self, appeal: Appeal, action: str, body: ActionBody) -> str:
        handler = getattr(self, f"do_{action}")
        return handler(appeal, body)


class NewState(State):
    code = "new"
    allowed: ClassVar[dict[str, frozenset[str]]] = {
        "assign": frozenset({DISPATCHER}),
        "return": frozenset({DISPATCHER}),
        "reject": frozenset({DISPATCHER}),
        "cancel": frozenset({RESIDENT}),
    }

    def do_assign(self, a: Appeal, b: ActionBody) -> str:
        a.master = _need(b.master, "master")
        a.contractor = _need(b.contractor, "contractor")
        return AssignedState.code

    def do_return(self, a: Appeal, b: ActionBody) -> str:
        _need_comment(b)
        return ReturnedState.code

    def do_reject(self, a: Appeal, b: ActionBody) -> str:
        _need_comment(b)
        return RejectedState.code

    def do_cancel(self, a: Appeal, b: ActionBody) -> str:
        return CancelledState.code


class ReturnedState(State):
    code = "returned"
    allowed: ClassVar[dict[str, frozenset[str]]] = {
        "resubmit": frozenset({RESIDENT}),
        "cancel": frozenset({RESIDENT}),
    }

    def do_resubmit(self, a: Appeal, b: ActionBody) -> str:
        if b.description:
            a.description = b.description
        if b.address:
            a.address = b.address
        return NewState.code

    def do_cancel(self, a: Appeal, b: ActionBody) -> str:
        return CancelledState.code


class AssignedState(State):
    """Two parallel branches run here: master inspection and contractor confirmation."""

    code = "assigned"
    allowed: ClassVar[dict[str, frozenset[str]]] = {
        "inspect": frozenset({MASTER}),
        "confirm_visit": frozenset({CONTRACTOR}),
        "cancel": frozenset({RESIDENT}),
    }

    def do_inspect(self, a: Appeal, b: ActionBody) -> str:
        a.inspection_result = _need(b.inspection_result, "inspection_result")
        a.estimate = _need(b.estimate, "estimate")
        if a.contractor_confirmed:
            return _after_branches(a)
        return AssignedState.code

    def do_confirm_visit(self, a: Appeal, b: ActionBody) -> str:
        a.visit_at = _need(b.visit_at, "visit_at")
        a.contractor_confirmed = True
        if a.inspection_result is not None:
            return _after_branches(a)
        return AssignedState.code

    def do_cancel(self, a: Appeal, b: ActionBody) -> str:
        return CancelledState.code


class AwaitingApprovalState(State):
    code = "awaiting_approval"
    allowed: ClassVar[dict[str, frozenset[str]]] = {
        "approve": frozenset({DISPATCHER}),
        "reject_estimate": frozenset({DISPATCHER}),
        "cancel": frozenset({RESIDENT}),
    }

    def do_approve(self, a: Appeal, b: ActionBody) -> str:
        return AwaitingConfirmationState.code

    def do_reject_estimate(self, a: Appeal, b: ActionBody) -> str:
        _need_comment(b)
        return RejectedState.code

    def do_cancel(self, a: Appeal, b: ActionBody) -> str:
        return CancelledState.code


class AwaitingConfirmationState(State):
    """The 3-day response timer lives here; its expiry is the system action `expire`."""

    code = "awaiting_confirmation"
    allowed: ClassVar[dict[str, frozenset[str]]] = {
        "confirm": frozenset({RESIDENT}),
        "expire": frozenset({SYSTEM}),
        "cancel": frozenset({RESIDENT}),
    }

    def do_confirm(self, a: Appeal, b: ActionBody) -> str:
        return InProgressState.code

    def do_expire(self, a: Appeal, b: ActionBody) -> str:
        return ExpiredState.code

    def do_cancel(self, a: Appeal, b: ActionBody) -> str:
        return CancelledState.code


class InProgressState(State):
    code = "in_progress"
    allowed: ClassVar[dict[str, frozenset[str]]] = {"complete_work": frozenset({CONTRACTOR})}

    def do_complete_work(self, a: Appeal, b: ActionBody) -> str:
        return CompletedState.code


class TerminalState(State):
    terminal = True


class CompletedState(TerminalState):
    code = "completed"


class RejectedState(TerminalState):
    code = "rejected"


class CancelledState(TerminalState):
    code = "cancelled"


class ExpiredState(TerminalState):
    code = "expired"


STATES: dict[str, State] = {
    cls.code: cls()
    for cls in (
        NewState, ReturnedState, AssignedState, AwaitingApprovalState,
        AwaitingConfirmationState, InProgressState, CompletedState,
        RejectedState, CancelledState, ExpiredState,
    )
}
ALL_ACTIONS: frozenset[str] = frozenset(
    action for state in STATES.values() for action in state.allowed
)
