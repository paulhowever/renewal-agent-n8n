"""Пределы времени складываются в 30 секунд, и у обоих вариантов они одинаковы."""
import inspect
import json

from stand import gateway
from tests.conftest import ROOT


def nodes(name):
    return {n["name"]: n["parameters"] for n in json.loads((ROOT / f"workflows/{name}.json").read_text())["nodes"]}


def test_two_model_calls_and_a_pause_leave_time_to_answer():
    call = nodes("understand")["Спросить модель"]["options"]["timeout"]
    pause = nodes("understand")["Подождать секунду"]["amount"] * 1000
    assert 2 * call + pause <= 27_000


def test_both_arms_share_the_limit_of_one_model_call():
    call = nodes("understand")["Спросить модель"]["options"]["timeout"]
    assert nodes("agent-inbound")["Модель"]["options"]["timeout"] == call
    assert inspect.signature(gateway.create_app).parameters["timeout_s"].default * 1000 < call
