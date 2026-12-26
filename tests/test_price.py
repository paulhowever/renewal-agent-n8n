from decimal import Decimal

import pytest

QUOTE = "SELECT * FROM agent.quote(%s, %s, %s)"


def quote(db, plan, seats, months):
    return db.execute(QUOTE, (plan, seats, months)).fetchone()


def test_demo_price_is_exact(db):
    q = quote(db, "team", 14, 12)
    assert q["status"] == "ok"
    assert q["gross"] == Decimal("115920.00")
    assert q["discount_amount"] == Decimal("13910.40")
    assert q["total"] == Decimal("102009.60")


@pytest.mark.parametrize("seats,percent", [(9, "0"), (10, "5"), (24, "5"), (25, "10")])
def test_seat_discount_borders(db, seats, percent):
    assert quote(db, "team", seats, 1)["discount_percent"] == Decimal(percent)


def test_total_is_rounded_once_to_kopecks(db):
    db.execute("SELECT agent.publish_price('team', 333.33)")
    q = quote(db, "team", 11, 1)  # 3666.63 * 0.95 = 3483.2985
    assert q["total"] == Decimal("3483.30")
    assert q["gross"] - q["discount_amount"] == q["total"]


def test_two_rules_of_one_priority_are_a_conflict_not_a_guess(db):
    q = quote(db, "business", 12, 12)
    assert q["status"] == "rule_conflict"
    assert q["total"] is None


def test_price_change_is_one_sql_call_and_keeps_history(db):
    before = quote(db, "team", 14, 12)
    db.execute("SELECT agent.publish_price('team', 750.00)")
    after = quote(db, "team", 14, 12)
    assert after["total"] == Decimal("110880.00")
    assert after["price_version_id"] != before["price_version_id"]
    n = db.execute("SELECT count(*) n FROM agent.price_versions WHERE plan_code='team'").fetchone()
    assert n["n"] == 2


@pytest.mark.parametrize("seats,months", [(0, 12), (-3, 12), (501, 12), (14, 7)])
def test_values_outside_the_rules_give_no_price(db, seats, months):
    q = quote(db, "team", seats, months)
    assert q["status"] == "out_of_range"
    assert q["total"] is None


def test_unknown_plan_gives_no_price(db):
    assert quote(db, "gold", 5, 12)["status"] == "no_price"
