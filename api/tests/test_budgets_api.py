import pytest

from test_ledger_api import ledger_api


MONTH = "/budgets?month=2024-02"
EMPTY_VERSION = "v1-97294f05c3603881a6466e787eb8726dde04588d242bea02914b0f0a8e12bdb2"


def add_entry(request, day, amount, *, user=1, category=1, kind="expense"):
    response = request("POST", "/transactions", user=user, json={
        "trade_date": day, "amount": amount, "category_id": category, "type": kind,
    })
    assert response.status_code == 201


def test_month_read_includes_only_own_monthly_expenses_even_without_budgets(ledger_api):
    for day, amount in [("2024-01-31", "90"), ("2024-02-01", "20"),
                        ("2024-02-29", "80.50"), ("2024-03-01", "60")]:
        add_entry(ledger_api, day, amount)
    add_entry(ledger_api, "2024-02-10", "24", category=3)
    add_entry(ledger_api, "2024-02-15", "1000", category=2, kind="income")
    add_entry(ledger_api, "2024-02-15", "800", user=2)

    response = ledger_api("GET", MONTH)

    assert response.status_code == 200
    assert response.json() == {
        "month": "2024-02",
        "version": EMPTY_VERSION,
        "total": {"amount": None, "used": "124.50", "remaining": None, "status": "unset"},
        "categories": [],
    }
    assert ledger_api("GET", MONTH, user=2).json()["total"]["used"] == "800.00"
    assert ledger_api("GET", "/budgets?month=2024-03").json()["total"]["used"] == "60.00"


@pytest.mark.parametrize("path", [
    "/budgets", "/budgets?month=2024-2", "/budgets?month=2024-13", "/budgets?month=0999-12",
])
def test_month_read_rejects_invalid_month(ledger_api, path):
    assert ledger_api("GET", path).status_code == 400


@pytest.mark.parametrize("user,status", [(None, 401), (3, 403), (4, 401)])
def test_budget_read_requires_active_ordinary_user(ledger_api, user, status):
    response = ledger_api("GET", MONTH, user=user)
    assert response.status_code == status
    if status == 403:
        assert response.json()["code"] == "ROLE_FORBIDDEN"


def put_budget(request, *, version=EMPTY_VERSION, total="150", categories=(), user=1, path=MONTH):
    return request("PUT", path, user=user, json={
        "version": version, "total": total,
        "categories": [{"category_id": category, "amount": amount} for category, amount in categories],
    })


def test_save_replaces_omitted_categories_and_keeps_actual_spending_when_cleared(ledger_api):
    add_entry(ledger_api, "2024-02-01", "45")
    add_entry(ledger_api, "2024-02-29", "20", category=3)
    first = put_budget(ledger_api, categories=[(3, "10"), (1, "45")])
    assert first.status_code == 200
    assert first.json()["categories"] == [
        {"category_id": 1, "category_name": "餐饮", "amount": "45.00", "used": "45.00",
         "remaining": "0.00", "status": "exhausted"},
        {"category_id": 3, "category_name": "用户 A 分类", "amount": "10.00", "used": "20.00",
         "remaining": "-10.00", "status": "overspent"},
    ]

    amended = put_budget(ledger_api, version=first.json()["version"], total="45", categories=[(1, "45")])
    assert amended.status_code == 200
    assert amended.json()["total"]["remaining"] == "-20.00"
    assert [row["category_id"] for row in amended.json()["categories"]] == [1]

    cleared_categories = put_budget(ledger_api, version=amended.json()["version"], total="45")
    assert cleared_categories.status_code == 200
    assert cleared_categories.json()["categories"] == []
    assert cleared_categories.json()["total"]["amount"] == "45.00"
    cleared = put_budget(ledger_api, version=cleared_categories.json()["version"], total=None)
    assert cleared.status_code == 200
    assert ledger_api("GET", MONTH).json() == cleared.json()
    assert cleared.json()["version"] == EMPTY_VERSION
    assert cleared.json()["total"] == {"amount": None, "used": "65.00", "remaining": None, "status": "unset"}


@pytest.mark.parametrize("total,categories,status,code", [
    (None, [(1, "1")], 400, "BUDGET_TOTAL_REQUIRED"),
    ("10.00", [(1, "5.00"), (3, "5.01")], 400, "BUDGET_ALLOCATION_EXCEEDED"),
    ("10.00", [(1, "1"), (1, "1")], 400, "BUDGET_CATEGORY_DUPLICATE"),
    ("10.00", [(1, "1"), (2, "1")], 400, "CATEGORY_TYPE_MISMATCH"),
    ("10.00", [(1, "1"), (4, "1")], 404, "CATEGORY_NOT_FOUND"),
    ("10.00", [(1, "1"), (999, "1")], 404, "CATEGORY_NOT_FOUND"),
])
def test_invalid_allocation_leaves_the_entire_configuration_unchanged(ledger_api, total, categories, status, code):
    saved = put_budget(ledger_api, categories=[(1, "20")]).json()
    result = put_budget(ledger_api, version=saved["version"], total=total, categories=categories)
    assert result.status_code == status
    assert result.json()["code"] == code
    assert ledger_api("GET", MONTH).json() == saved


@pytest.mark.parametrize("change", [
    {"version": None}, {"version": "x"}, {"total": 20}, {"total": "0"}, {"total": "1.001"},
    {"total": "10000000000"}, {"categories": None}, {"user_id": 2},
])
def test_save_validates_body_format(ledger_api, change):
    valid_body = {"version": EMPTY_VERSION, "total": "20", "categories": []}
    assert ledger_api("PUT", MONTH, json={**valid_body, **change}).status_code == 400


@pytest.mark.parametrize("missing", ["version", "total", "categories"])
def test_save_requires_each_field(ledger_api, missing):
    body = {"version": EMPTY_VERSION, "total": None, "categories": []}
    del body[missing]
    assert ledger_api("PUT", MONTH, json=body).status_code == 400


def test_stale_save_conflicts_without_touching_other_users_or_months(ledger_api):
    saved = put_budget(ledger_api, categories=[(1, "20")]).json()
    assert put_budget(ledger_api, user=2, categories=[(1, "30")]).status_code == 200
    assert put_budget(ledger_api, path="/budgets?month=2024-03", total="220").status_code == 200

    old = put_budget(ledger_api, total=None)
    assert old.status_code == 409
    assert old.json()["code"] == "BUDGET_VERSION_CONFLICT"
    assert ledger_api("GET", MONTH).json() == saved
    assert ledger_api("GET", MONTH, user=2).json()["categories"][0]["amount"] == "30.00"
    assert ledger_api("GET", "/budgets?month=2024-03").json()["total"]["amount"] == "220.00"


def test_spending_rename_and_equivalent_configuration_keep_version(ledger_api):
    saved = put_budget(ledger_api, total="0.30", categories=[(1, "0.10"), (3, "0.20")]).json()
    add_entry(ledger_api, "2024-02-29", "0.10", category=3)
    assert ledger_api("PATCH", "/categories/3", json={"name": "新名字"}).status_code == 200
    updated = ledger_api("GET", MONTH).json()
    assert updated["version"] == saved["version"]
    assert updated["total"]["used"] == "0.10"
    assert updated["categories"][1]["category_name"] == "新名字"

    result = put_budget(ledger_api, version=saved["version"], total="0.3", categories=[(3, "0.2"), (1, "0.1")])
    assert result.status_code == 200
    assert result.json()["version"] == saved["version"]


@pytest.mark.parametrize("user,status", [(None, 401), (3, 403), (4, 401)])
def test_budget_save_requires_active_ordinary_user(ledger_api, user, status):
    assert put_budget(ledger_api, user=user).status_code == status
