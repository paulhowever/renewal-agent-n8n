"""Контракт со вторым проектом: копия побайтно верна, выгрузка соответствует схеме."""
import hashlib
import json

import pytest
from jsonschema import Draft202012Validator

from stand import export
from tests.conftest import ROOT

SCHEMAS = {n: Draft202012Validator(json.loads((ROOT / f"contract/{n}.schema.json").read_text()))
           for n in ("requests", "expected")}
CALL = {"scenario_id": "a-01", "family": "a", "split": "dev", "turn": 1, "call": 1, "request_id": "req-1234",
        "prompt_version": "extract-1", "model": "m", "tokens_in": 5, "tokens_out": 2,
        "request": {"max_tokens": 160, "temperature": 0, "messages": [
            {"role": "user", "content": "Привет"}, {"role": "assistant", "content": None, "tool_calls": []}]}}


def test_contract_copy_matches_its_checksums():
    for line in (ROOT / "contract/SHA256SUMS").read_text().splitlines():
        sha, name = line.split()
        assert hashlib.sha256((ROOT / "contract" / name).read_bytes()).hexdigest() == sha, name


def test_every_expected_turn_is_valid():
    for e in export.lines(ROOT / "dialogs/expected.jsonl"):
        SCHEMAS["expected"].validate(e)


def test_a_call_becomes_a_valid_request():
    got = export.request(CALL)
    SCHEMAS["requests"].validate(got)
    assert got["messages"][0] == {"role": "user", "content": "Привет"}


def test_longest_agent_prompts_are_valid_and_leave_the_main_export_alone(tmp_path):
    calls = tmp_path / "a.calls.jsonl"
    calls.write_text("".join(json.dumps(CALL | {"request_id": f"r{n}", "tokens_in": n}) + "\n" for n in (5, 90, 40)))
    assert export.longest(calls, tmp_path, count=2) == (2, 90)
    assert [f.name for f in tmp_path.glob("*.v1.jsonl")] == ["requests.agent-arm.v1.jsonl"]
    rows = export.lines(tmp_path / "requests.agent-arm.v1.jsonl")
    assert [r["tokens_in"] for r in rows] == [90, 40]


@pytest.mark.skipif(not (ROOT / "export/requests.agent-arm.v1.jsonl").exists(), reason="выгрузки ещё нет")
def test_saved_agent_export_is_valid():
    keys = {(e["scenario_id"], e["turn"]) for e in export.lines(ROOT / "export/expected.v1.jsonl")}
    for r in export.lines(ROOT / "export/requests.agent-arm.v1.jsonl"):
        SCHEMAS["requests"].validate(r)
        assert (r["scenario_id"], r["turn"]) in keys and not {"answer_checks", "expected_state", "routes_ok"} & set(r)


@pytest.mark.skipif(not (ROOT / "export").exists(), reason="выгрузки ещё нет")
def test_saved_export_is_valid_and_has_a_key_for_every_request():
    requests, expected = (export.lines(ROOT / f"export/{n}.v1.jsonl") for n in ("requests", "expected"))
    for r in requests:
        SCHEMAS["requests"].validate(r)
        assert not {"answer_checks", "expected_state", "routes_ok"} & set(r)
    for e in expected:
        SCHEMAS["expected"].validate(e)
    assert {(r["scenario_id"], r["turn"]) for r in requests} == {(e["scenario_id"], e["turn"]) for e in expected}
