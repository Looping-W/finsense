from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from finsense_api.budget_balance import BudgetStatus, budget_balance
from finsense_api.categories import category_visibility
from finsense_api.models import Budget, Category, Transaction
from finsense_api.monthly_spending import get_month_expense_totals, through_month
from finsense_api.months import MIN_LEDGER_MONTH, shift_month


ZERO = Decimal("0.00")


@dataclass(frozen=True)
class MonthTotals:
    income: Decimal = ZERO
    expense: Decimal = ZERO

    @property
    def has_records(self) -> bool:
        return self.income > 0 or self.expense > 0


@dataclass(frozen=True)
class CategoryShare:
    category_id: int
    name: str
    amount: Decimal
    ratio: Decimal


@dataclass(frozen=True)
class BudgetSummary:
    total: Decimal | None
    used: Decimal
    diff: Decimal | None
    used_pct: Decimal | None
    status: BudgetStatus


@dataclass(frozen=True)
class ExpenseComparison:
    expense_change: Decimal | None
    expense_change_pct: Decimal | None


@dataclass(frozen=True)
class MonthSnapshot:
    month: date
    totals: MonthTotals
    categories: list[CategoryShare] | None
    budget: BudgetSummary
    mom: ExpenseComparison
    previous: MonthTotals

    @property
    def balance(self) -> Decimal:
        return self.totals.income - self.totals.expense


def read_month_totals(session: Session, user_id: int, start: date, end: date) -> dict[date, MonthTotals]:
    start = max(start, MIN_LEDGER_MONTH)
    if start > end:
        return {}

    year = extract("year", Transaction.trade_date)
    month = extract("month", Transaction.trade_date)
    query = (
        select(year, month, Transaction.type, func.sum(Transaction.amount))
        .where(Transaction.user_id == user_id, Transaction.trade_date >= start, through_month(end))
        .group_by(year, month, Transaction.type)
    )
    grouped: dict[date, dict[str, Decimal]] = {}
    for year_value, month_value, kind, amount in session.execute(query):
        grouped.setdefault(date(year_value, month_value, 1), {})[kind] = amount
    return {period: MonthTotals(**totals) for period, totals in grouped.items()}


def get_month_snapshot(session: Session, user_id: int, month: date) -> MonthSnapshot:
    start = month.replace(day=1)
    expense, by_category = get_month_expense_totals(session, user_id, start)
    income = session.scalar(
        select(func.sum(Transaction.amount)).where(
            Transaction.user_id == user_id, Transaction.type == "income",
            Transaction.trade_date >= start, through_month(start),
        )
    )
    totals = MonthTotals(income if income is not None else ZERO, expense)

    categories = None
    if expense > 0:
        names = dict(session.execute(
            select(Category.id, Category.name).where(
                Category.id.in_(by_category), Category.type == "expense", category_visibility(user_id),
            )
        ).all())
        categories = [
            CategoryShare(category_id, names[category_id], amount, amount / expense)
            for category_id, amount in sorted(by_category.items(), key=lambda item: (-item[1], item[0]))
            if category_id in names
        ]

    total = session.scalar(select(Budget.amount).where(
        Budget.user_id == user_id, Budget.month == start.isoformat()[:7], Budget.category_id.is_(None),
    ))
    diff, status = budget_balance(total, expense)
    budget = BudgetSummary(total, expense, diff, expense / total * 100 if total is not None else None, status)

    previous_month = shift_month(start, -1)
    previous = read_month_totals(session, user_id, previous_month, previous_month).get(previous_month, MonthTotals())
    change = expense - previous.expense if totals.has_records and previous.has_records else None
    percentage = change / previous.expense * 100 if change is not None and previous.expense > 0 else None
    return MonthSnapshot(start, totals, categories, budget, ExpenseComparison(change, percentage), previous)
