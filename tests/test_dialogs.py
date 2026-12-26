"""Набор диалогов: размер, независимость выборок, эталон отдельно от прогона."""
import difflib
import hashlib
import json
import re
from decimal import Decimal

import pytest

from dialogs import build
from tests.conftest import ROOT

DIALOGS = [json.loads(line) for line in (ROOT / "dialogs/dialogs.jsonl").read_text().splitlines()]
EXPECTED = [json.loads(line) for line in (ROOT / "dialogs/expected.jsonl").read_text().splitlines()]
SPLIT = json.loads((ROOT / "dialogs/split.json").read_text())


def plain(text: str) -> str:
    """Без чисел и знаков: «продлите 14 мест» и «продлите 15 мест» — одна и та же фраза."""
    return re.sub(r"[\W\d_]+", " ", text.lower()).strip()


def test_size_and_split():
    test = [d for d in DIALOGS if d["split"] == "test"]
    assert len(DIALOGS) >= 150 and len({d["family"] for d in DIALOGS}) >= 24
    assert len(test) >= 60 and len(SPLIT["test_families"]) >= 10
    assert not set(SPLIT["test_families"]) & set(SPLIT["dev_families"])
    assert {d["family"] for d in test} == set(SPLIT["test_families"])
    assert SPLIT["test_families_sha256"] == hashlib.sha256("\n".join(SPLIT["test_families"]).encode()).hexdigest()


def test_files_are_built_from_the_source_and_match_their_hashes():
    assert build.split()["test_families"] == SPLIT["test_families"]
    for name, sha in SPLIT["files_sha256"].items():
        assert hashlib.sha256((ROOT / "dialogs" / name).read_bytes()).hexdigest() == sha


def test_no_near_copies_between_dev_and_test():
    """Короткие ответы («Да, оформляйте») повторяются неизбежно; сравниваем реплики от четырёх слов."""
    texts = {s: {plain(t["text"]) for d in DIALOGS if d["split"] == s for t in d["turns"]
                 if len(plain(t["text"]).split()) >= 4} for s in ("dev", "test")}
    close = [(round(q, 2), a, b) for a in texts["test"] for b in texts["dev"]
             if (q := difflib.SequenceMatcher(None, a, b).ratio()) >= 0.8]
    assert not close, "\n".join(map(str, sorted(close, reverse=True)))


def test_run_file_holds_no_expected_outcome():
    assert all(set(d) == {"scenario_id", "family", "split", "client", "turns"} for d in DIALOGS)
    assert {(e["scenario_id"], e["turn"]) for e in EXPECTED} == {
        (d["scenario_id"], n) for d in DIALOGS for n in range(1, len(d["turns"]) + 1)}


@pytest.mark.parametrize("plan", ["start", "team", "business"])
def test_reference_prices_agree_with_the_sql(db, plan):
    """Две независимые записи правил: эталон на Python и расчёт в PostgreSQL."""
    for months in (1, 3, 6, 12, 24):
        for seats in (1, 9, 10, 24, 25, 60, 500):
            got = db.execute("SELECT status, total FROM agent.quote(%s, %s, %s)", (plan, seats, months)).fetchone()
            if plan == "business" and months == 12 and seats >= 10:
                assert got["status"] == "rule_conflict"
            else:
                assert got["total"] == Decimal(build.total(plan, seats, months))


def test_newcomers_are_not_in_the_crm():
    """Иначе один вариант видит в промпте чужую компанию, а другой CRM не читает."""
    leads = [d for d in DIALOGS if d["family"].startswith("lead_")]
    assert leads and all(d["client"] is None for d in leads)


def test_a_plain_question_needs_no_tool_so_no_route_is_fine():
    asks = [e for e in EXPECTED if any(c["kind"] == "asks" for c in e["answer_checks"])]
    assert asks and all("none" in e["routes_ok"] for e in asks)
