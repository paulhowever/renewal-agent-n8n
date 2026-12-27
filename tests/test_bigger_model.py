"""Модель побольше: от замороженных условий отличается только модель, и она названа до теста."""
import copy
import json

import pytest

from stand import bigger_model
from tests.conftest import ROOT

FROZEN = json.loads((ROOT / "docs/frozen.json").read_text())["conditions"]
MODEL = {"ok": True, "mode": "local", "model": "renewal-qwen:7b", "digest": "d" * 64, "quantization": "Q4_K_M"}


def now(**changes):
    return copy.deepcopy(FROZEN) | {"model": MODEL} | changes


def test_only_the_model_may_differ_from_the_freeze():
    bigger_model.check(now(), FROZEN, MODEL)


@pytest.mark.parametrize("part", [k for k in FROZEN if k != "model"])
def test_any_other_change_stops_the_run(part):
    with pytest.raises(SystemExit, match=part):
        bigger_model.check(now(**{part: FROZEN[part] | {"x": "другое"}}), FROZEN, MODEL)


@pytest.mark.parametrize("model", [FROZEN["model"], MODEL | {"digest": "e" * 64}, MODEL | {"mode": "stub"}])
def test_the_model_must_be_the_one_named_before_the_test(model):
    with pytest.raises(SystemExit, match="модель"):
        bigger_model.check(now(model=model), FROZEN, MODEL)
