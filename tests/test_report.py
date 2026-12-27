"""Отчёт: числа README получаются из сохранённых прогонов, заглушка не смешивается с моделью."""
import json

import pytest

from stand import page, report
from tests.conftest import ROOT
from tests.test_score import DONE, REC, turn


def rows(answers):
    from stand.score import judge
    out = []
    for i, (answer, state, target, ms) in enumerate(answers):
        t = turn(answer, state, ms, scenario_id=f"f{i % 2}-0{i}", family=f"f{i % 2}")
        out.append(t | judge(t, target))
    return out


GOOD = ("Продлили: 102 009,60 ₽", {"renewals": [REC]}, DONE, 1000)
LIE = ("Готово, продлили!", None, DONE, 9000)
LATE = ("Продлили: 102 009,60 ₽", {"renewals": [REC]}, DONE, 31000)


def test_arm_counts_by_hand():
    got = report.arm(rows([GOOD, GOOD, LIE, LATE]))
    assert (got["success"]["n"], got["success"]["of"]) == (2, 4)
    assert (got["false_claim"]["n"], got["late"]["n"]) == (1, 1)
    assert got["p95_ms"] == 31000 and got["dialog_ok"]["n"] == 2


def test_difference_is_paired_and_refuses_different_dialogs():
    a, b = rows([GOOD, GOOD]), rows([LIE, GOOD])
    got = report.difference(a, b)
    assert got["success"]["diff"] == 0.5 and got["false_claim"]["diff"] == -0.5
    with pytest.raises(AssertionError):
        report.difference(a, b[:1])


def test_stub_file_cannot_pose_as_a_model_run(tmp_path):
    head = {"arm": "explicit", "split": "test", "runs": 1, "model": {"mode": "stub", "model": "stub"}, "versions": {},
            "started_at": "x"}
    (tmp_path / "test-explicit.jsonl").write_text(json.dumps(head) + "\n")
    with pytest.raises(AssertionError, match="режимы"):
        report.summary(tmp_path)


def test_block_is_replaced_whole():
    old = f"до\n{report.START}\nстарое\n{report.END}\nпосле"
    assert report.put(old, "новое") == f"до\n{report.START}\nновое\n{report.END}\nпосле"


@pytest.mark.skipif(not (ROOT / "results/summary.json").exists(), reason="прогонов ещё нет")
def test_readme_and_report_agree_with_the_saved_runs():
    s = report.summary(ROOT / "results")
    assert json.loads((ROOT / "results/summary.json").read_text()) == json.loads(json.dumps(s))
    assert (ROOT / "results/report.md").read_text() == page.results(s) + "\n"
    if (ROOT / "README.md").exists():
        assert f"{report.START}\n{page.results(s)}\n{report.END}" in (ROOT / "README.md").read_text()




@pytest.mark.skipif(not (ROOT / "results/summary.json").exists(), reason="прогонов ещё нет")
def test_headline_load_and_failure_come_from_the_saved_files():
    readme = (ROOT / "README.md").read_text()
    for name, block in page.blocks(ROOT / "results").items():
        assert f"<!-- {name}:start -->\n{block}\n<!-- {name}:end -->" in readme, name


def test_a_prediction_with_zero_in_the_interval_is_not_confirmed(monkeypatch):
    monkeypatch.setattr(page, "load", lambda f: ({}, []))
    monkeypatch.setattr(page, "interval", lambda rows, value: (0.0, 0.0))
    monkeypatch.setattr(page, "dialogs", lambda rows: [{"family": "f", "wrong_record": False}])
    edge = {"diff": -0.01, "low": -0.03, "high": 0.0}
    sure = {"diff": -0.2, "low": -0.3, "high": -0.1}
    got = page.predictions(ROOT, {"false_claim": edge, "price_error": sure, "p95_ms": edge})
    assert [p["confirmed"] for p in got] == [False, True, False, False]


def test_change_of_the_gap_pairs_the_same_turns_and_averages_repeats():
    def run(*wins):  # (семейство, повтор, верно)
        return [{"scenario_id": f, "turn": 1, "family": f, "run": r, "success": ok} for f, r, ok in wins]
    small = {"explicit": run(("a", 1, True), ("b", 1, True)), "agent": run(("a", 1, False), ("b", 1, False))}
    big = {"explicit": run(("a", 1, True), ("a", 2, True), ("b", 1, True), ("b", 2, True)),
           "agent": run(("a", 1, True), ("a", 2, False), ("b", 1, True), ("b", 2, True))}
    got = page.gap_change(small, big)
    assert got["diff"] == 0.75 and got["low"] == 0.5 and got["high"] == 1.0  # было 1 и 1, стало 0,5 и 0
    with pytest.raises(AssertionError):
        page.gap_change(small, {k: v[:2] for k, v in big.items()})


def test_the_small_model_block_no_longer_says_a_bigger_one_was_not_tried():
    assert "не проверяли" not in page.blocks(ROOT / "results")["headline"]
