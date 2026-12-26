"""CRM: одна операция — одна запись, что бы ни случилось с ответом."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from stand.crm import create_app

BODY = {"account_id": "acc-romashka", "plan_code": "team", "seats": 14, "months": 12, "total": "102009.60"}
HEADERS = {"Idempotency-Key": "renewal:offer-1", "X-Request-Id": "req-test-1"}


@pytest.fixture()
def crm(crm_db, pg_uri):
    with TestClient(create_app(pg_uri, hold_s=0.01)) as c:
        yield c


def renewals(crm_db):
    return crm_db.execute("SELECT * FROM crm.renewals").fetchall()


def test_concurrent_writes_of_one_operation_make_one_renewal(crm, crm_db):
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda _: crm.post("/renewals", json=BODY, headers=HEADERS), range(8)))
    assert {g.status_code for g in got} <= {200, 201}
    assert len({g.json()["renewal_id"] for g in got}) == 1
    assert len(renewals(crm_db)) == 1


def test_lost_reply_leaves_a_record_that_a_read_finds(crm, crm_db):
    crm.post("/admin/faults", json={"key": "acc-romashka", "kind": "lost_reply", "count": 1})
    assert crm.post("/renewals", json=BODY, headers=HEADERS).status_code == 504
    found = crm.get("/renewals/by-operation/renewal:offer-1", headers=HEADERS)
    assert found.status_code == 200
    assert found.json()["total"] == "102009.60"
    assert crm.post("/renewals", json=BODY, headers=HEADERS).status_code == 200
    assert len(renewals(crm_db)) == 1


def test_same_operation_with_other_data_is_refused(crm, crm_db):
    crm.post("/renewals", json=BODY, headers=HEADERS)
    got = crm.post("/renewals", json=BODY | {"seats": 15}, headers=HEADERS)
    assert got.status_code == 409
    assert renewals(crm_db)[0]["seats"] == 14


def test_unknown_operation_is_a_clear_no(crm):
    assert crm.get("/renewals/by-operation/none", headers=HEADERS).status_code == 404


@pytest.mark.parametrize("kind,code", [("http_429", 429), ("unavailable", 503)])
def test_faults_before_the_write_change_nothing(crm, crm_db, kind, code):
    crm.post("/admin/faults", json={"key": "acc-romashka", "kind": kind, "count": 1})
    assert crm.post("/renewals", json=BODY, headers=HEADERS).status_code == code
    assert renewals(crm_db) == []
    assert crm.post("/renewals", json=BODY, headers=HEADERS).status_code == 201


def test_a_write_without_an_operation_id_is_refused(crm, crm_db):
    assert crm.post("/renewals", json=BODY, headers={"X-Request-Id": "req-test-1"}).status_code == 422
    assert renewals(crm_db) == []


def test_calls_are_logged_with_the_request_id(crm, crm_db):
    crm.get("/contacts/contact-romashka", headers=HEADERS)
    row = crm_db.execute("SELECT * FROM crm.calls").fetchone()
    assert (row["request_id"], row["outcome"]) == ("req-test-1", "200")
