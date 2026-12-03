from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter
from pydantic import BaseModel

from finsense_api.accounts import OrdinaryUser
from finsense_api.budget_balance import BudgetStatus
from finsense_api.db import SessionDep
from finsense_api.errors import ApiError
from finsense_api.monthly_snapshot import MonthTotals, get_month_snapshot, read_month_totals
from finsense_api.months import Month, shanghai_month, shift_month


router = APIRouter(prefix="/api/stats", tags=["stats"])


class CategoryStats(BaseModel):
    category_id: int
    name: str
    amount: str
    ratio: str
    ratio_pct: str


class BudgetStats(BaseModel):
    total: str | None
    used: str
    diff: str | None
    used_pct: str | None
    status: BudgetStatus


class ExpenseChange(BaseModel):
    expense_change: str | None
    expense_change_pct: str | None


class TrendPoint(BaseModel):
    month: str
    has_records: bool
    income: str | None
    expense: str | None


class MonthStats(BaseModel):
    month: str
    current_month: str
    has_records: bool
    income: str
    expense: str
    balance: str
    categories: list[CategoryStats] | None
    budget: BudgetStats
    mom: ExpenseChange
    trend: list[TrendPoint]


def decimal_text(value: Decimal, places: int = 2) -> str:
    rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return format(rounded if rounded else rounded.copy_abs(), "f")


def optional_decimal_text(value: Decimal | None) -> str | None:
    return None if value is None else decimal_text(value)


@router.get("/month")
def read_month_stats(month: Month, user: OrdinaryUser, session: SessionDep) -> MonthStats:
    current = shanghai_month()
    if month > current:
        raise ApiError(400, "统计月份不能晚于本月")

    snapshot = get_month_snapshot(session, user.id, month)
    months = [shift_month(month, offset) for offset in range(-5, 1)]
    history = read_month_totals(session, user.id, months[0], months[-3])
    history[months[-2]] = snapshot.previous
    history[month] = snapshot.totals
    trend = []
    for period in months:
        totals = history.get(period, MonthTotals())
        trend.append(TrendPoint(
            month=period.isoformat()[:7], has_records=totals.has_records,
            income=decimal_text(totals.income) if totals.has_records else None,
            expense=decimal_text(totals.expense) if totals.has_records else None,
        ))

    return MonthStats(
        month=month.isoformat()[:7], current_month=current.isoformat()[:7],
        has_records=snapshot.totals.has_records, income=decimal_text(snapshot.totals.income),
        expense=decimal_text(snapshot.totals.expense), balance=decimal_text(snapshot.balance),
        categories=None if snapshot.categories is None else [
            CategoryStats(
                category_id=item.category_id, name=item.name, amount=decimal_text(item.amount),
                ratio=decimal_text(item.ratio, 4), ratio_pct=decimal_text(item.ratio * 100),
            )
            for item in snapshot.categories
        ],
        budget=BudgetStats(
            total=optional_decimal_text(snapshot.budget.total), used=decimal_text(snapshot.budget.used),
            diff=optional_decimal_text(snapshot.budget.diff), used_pct=optional_decimal_text(snapshot.budget.used_pct),
            status=snapshot.budget.status,
        ),
        mom=ExpenseChange(
            expense_change=optional_decimal_text(snapshot.mom.expense_change),
            expense_change_pct=optional_decimal_text(snapshot.mom.expense_change_pct),
        ),
        trend=trend,
    )
