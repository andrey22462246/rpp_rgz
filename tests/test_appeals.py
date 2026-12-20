"""Tests of the appeal entity: creation, actions, errors, parallel branches, health, history."""

import uuid
from urllib.parse import quote

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import get_engine

NEW_APPEAL = {
    "category": "plumbing",
    "description": "Течёт смеситель на кухне",
    "address": "ул. Ленина, 1, кв. 5",
}
RESIDENT = {"X-Role": "resident", "X-Actor": quote("Иванов И.И.")}
DISPATCHER = {"X-Role": "dispatcher", "X-Actor": quote("Петрова А.С.")}
MASTER = {"X-Role": "master", "X-Actor": quote("Сидоров П.П.")}
CONTRACTOR = {"X-Role": "contractor", "X-Actor": quote("ООО «Ремстрой»")}
SYSTEM = {"X-Role": "system", "X-Actor": quote("scheduler")}
ASSIGN_BODY = {"master": "Сидоров П.П.", "contractor": "ООО «Ремстрой»"}


def create_appeal(client) -> dict:
    response = client.post("/api/v1/appeals", json=NEW_APPEAL, headers=RESIDENT)
    assert response.status_code == 201
    return response.json()


def run_action(client, appeal_id, action, headers, body=None):
    return client.post(f"/api/v1/appeals/{appeal_id}/actions/{action}", json=body, headers=headers)


def test_create_appeal_starts_in_new_state_and_writes_history(client):
    appeal = create_appeal(client)

    assert appeal["status"] == "assigned"
    history = client.get(f"/api/v1/appeals/{appeal['id']}/history").json()
    assert len(history) == 1
    assert history[0]["action"] == "create"
    assert history[0]["from_status"] is None
    assert history[0]["to_status"] == "new"


def test_allowed_action_changes_status_and_adds_history(client):
    appeal = create_appeal(client)

    response = run_action(client, appeal["id"], "assign", DISPATCHER, ASSIGN_BODY)

    assert response.status_code == 200
    assert response.json()["status"] == "assigned"
    history = client.get(f"/api/v1/appeals/{appeal['id']}/history").json()
    assert [h["action"] for h in history] == ["create", "assign"]
    assert history[1]["from_status"] == "new"
    assert history[1]["actor_role"] == "dispatcher"


def test_action_not_allowed_in_current_state_returns_409(client):
    appeal = create_appeal(client)

    response = run_action(client, appeal["id"], "approve", DISPATCHER)

    assert response.status_code == 409
    assert response.json()["error"] == "invalid_state"


def test_action_by_wrong_role_returns_403(client):
    appeal = create_appeal(client)

    response = run_action(client, appeal["id"], "assign", MASTER, ASSIGN_BODY)

    assert response.status_code == 403
    assert response.json()["error"] == "forbidden"


def test_unmet_transition_condition_returns_422(client):
    appeal = create_appeal(client)

    response = run_action(client, appeal["id"], "return", DISPATCHER, {})

    assert response.status_code == 422
    assert response.json()["error"] == "condition_not_met"


def test_validation_error_uses_unified_format(client):
    response = client.post("/api/v1/appeals", json={"category": ""}, headers=RESIDENT)

    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"
    assert "detail" in response.json()


def test_parallel_branches_join_and_estimate_threshold(client):
    appeal = create_appeal(client)
    run_action(client, appeal["id"], "assign", DISPATCHER, ASSIGN_BODY)

    branch_a = run_action(client, appeal["id"], "inspect", MASTER,
                          {"inspection_result": "Нужна замена смесителя", "estimate": "45000"})
    assert branch_a.json()["status"] == "assigned"  # waiting for the second branch

    join = run_action(client, appeal["id"], "confirm_visit", CONTRACTOR,
                      {"visit_at": "2026-12-24T10:00:00+03:00"})
    assert join.json()["status"] == "awaiting_approval"  # estimate 45000 > 30000


def test_small_estimate_skips_approval_and_timer_expiry_closes_appeal(client):
    appeal = create_appeal(client)
    run_action(client, appeal["id"], "assign", DISPATCHER, ASSIGN_BODY)
    run_action(client, appeal["id"], "confirm_visit", CONTRACTOR,
               {"visit_at": "2026-12-24T10:00:00+03:00"})

    join = run_action(client, appeal["id"], "inspect", MASTER,
                      {"inspection_result": "Замена прокладки", "estimate": "1500"})
    assert join.json()["status"] == "awaiting_confirmation"

    expired = run_action(client, appeal["id"], "expire", SYSTEM)
    assert expired.json()["status"] == "expired"


def test_unknown_appeal_returns_404(client):
    response = client.get(f"/api/v1/appeals/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["error"] == "not_found"


def test_health_reports_database_is_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}


def test_history_table_is_append_only(client):
    create_appeal(client)

    with get_engine().begin() as conn, pytest.raises(DBAPIError):
        conn.execute(text("UPDATE appeal_history SET comment = 'changed'"))
