import pytest

from test_budgets_api import add_entry, put_budget
from test_ledger_api import ledger_api


STATS = "/stats/month"


def test_month_uses_trade_dates_and_shared_budget_totals(ledger_api):
    add_entry(ledger_api, "2024-01-31", "80")
    add_entry(ledger_api, "2024-02-01", "30")
    add_entry(ledger_api, "2024-02-29", "60", category=3)
    add_entry(ledger_api, "2024-03-01", "70")
    add_entry(ledger_api, "2024-02-15", "100", category=2, kind="income")
    assert put_budget(ledger_api, total="75", categories=[(1, "30")]).status_code == 200

    response = ledger_api("GET", f"{STATS}?month=2024-02")

    assert response.status_code == 200
    result = response.json()
    assert (result["income"], result["expense"], result["balance"]) == ("100.00", "90.00", "10.00")
    assert result["categories"] == [
        {"category_id": 3, "name": "用户 A 分类", "amount": "60.00", "ratio": "0.6667", "ratio_pct": "66.67"},
        {"category_id": 1, "name": "餐饮", "amount": "30.00", "ratio": "0.3333", "ratio_pct": "33.33"},
    ]
    assert result["budget"] == {
        "total": "75.00", "used": "90.00", "diff": "-15.00", "used_pct": "120.00", "status": "overspent",
    }
    assert result["mom"] == {"expense_change": "10.00", "expense_change_pct": "12.50"}
    assert ledger_api("GET", "/budgets?month=2024-02").json()["total"]["used"] == result["expense"]
    assert [point["month"] for point in result["trend"]] == [
        "2023-09", "2023-10", "2023-11", "2023-12", "2024-01", "2024-02",
    ]
    assert result["trend"][-1] == {"month": "2024-02", "has_records": True, "income": "100.00", "expense": "90.00"}


def test_trend_distinguishes_missing_months_and_zero_spending(ledger_api):
    add_entry(ledger_api, "2024-02-29", "100", category=2, kind="income")
    add_entry(ledger_api, "2024-03-01", "40")

    result = ledger_api("GET", f"{STATS}?month=2024-03").json()
    assert result["trend"][-3:-1] == [
        {"month": "2024-01", "has_records": False, "income": None, "expense": None},
        {"month": "2024-02", "has_records": True, "income": "100.00", "expense": "0.00"},
    ]
    assert result["mom"] == {"expense_change": "40.00", "expense_change_pct": None}
    assert result["budget"] == {"total": None, "used": "40.00", "diff": None, "used_pct": None, "status": "unset"}

    income_only = ledger_api("GET", f"{STATS}?month=2024-02").json()
    assert income_only["has_records"] and income_only["categories"] is None
    assert income_only["expense"] == "0.00" and income_only["balance"] == "100.00"
    assert income_only["mom"] == {"expense_change": None, "expense_change_pct": None}

    empty = ledger_api("GET", f"{STATS}?month=2024-04").json()
    assert empty["has_records"] is False and empty["categories"] is None
    assert empty["income"] == empty["expense"] == empty["balance"] == "0.00"
    assert empty["mom"] == {"expense_change": None, "expense_change_pct": None}


def test_each_user_sees_only_their_categories_budget_and_history(ledger_api):
    add_entry(ledger_api, "2024-01-31", "20", category=3)
    add_entry(ledger_api, "2024-02-01", "30", category=3)
    add_entry(ledger_api, "2024-01-31", "90", user=2, category=4)
    add_entry(ledger_api, "2024-02-01", "200", user=2, category=4)
    assert put_budget(ledger_api, total="75").status_code == 200
    assert put_budget(ledger_api, total="250", user=2).status_code == 200

    for user, own, category, total, previous in [(1, "30.00", 3, "75.00", "20.00"), (2, "200.00", 4, "250.00", "90.00")]:
        data = ledger_api("GET", f"{STATS}?month=2024-02&user_id={3-user}", user=user).json()
        assert data["expense"] == own
        assert [item["category_id"] for item in data["categories"]] == [category]
        assert data["budget"]["total"] == total
        assert data["trend"][-2]["expense"] == previous


@pytest.mark.parametrize("user,status", [(None, 401), (3, 403), (4, 401)])
def test_stats_requires_an_active_ordinary_user(ledger_api, user, status):
    response = ledger_api("GET", f"{STATS}?month=2024-02", user=user)
    assert response.status_code == status
    if status == 403:
        assert response.json()["code"] == "ROLE_FORBIDDEN"


@pytest.mark.parametrize("suffix", ["", "?month=2024-2", "?month=2024-13", "?month=0999-12"])
def test_invalid_month_is_rejected(ledger_api, suffix):
    assert ledger_api("GET", f"{STATS}{suffix}").status_code == 400


def test_future_month_limit_does_not_apply_to_budgets(ledger_api):
    response = ledger_api("GET", f"{STATS}?month=9999-12")
    assert response.status_code == 400
    assert response.json() == {"error": "统计月份不能晚于本月"}
    assert ledger_api("GET", "/budgets?month=9999-12").status_code == 200


def test_oldest_selectable_month_preserves_six_trend_labels(ledger_api):
    data = ledger_api("GET", f"{STATS}?month=1000-01").json()
    assert [point["month"] for point in data["trend"]] == [
        "0999-08", "0999-09", "0999-10", "0999-11", "0999-12", "1000-01",
    ]
    assert all(point["income"] is None and point["expense"] is None for point in data["trend"])
