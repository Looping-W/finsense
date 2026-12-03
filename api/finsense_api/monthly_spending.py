from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from finsense_api.models import Transaction
from finsense_api.months import MAX_LEDGER_MONTH, shift_month


def through_month(month: date):
    if month == MAX_LEDGER_MONTH:
        return Transaction.trade_date <= date.max
    return Transaction.trade_date < shift_month(month, 1)


def get_month_expense_totals(
    session: Session, user_id: int, month: date,
) -> tuple[Decimal, dict[int, Decimal]]:
    """Return total and per-category spending for the month of the supplied date."""
    start = month.replace(day=1)
    query = (
        select(Transaction.category_id, func.sum(Transaction.amount))
        .where(Transaction.user_id == user_id, Transaction.type == "expense",
               Transaction.trade_date >= start, through_month(start))
        .group_by(Transaction.category_id)
    )
    by_category = {category_id: amount for category_id, amount in session.execute(query)}
    return sum(by_category.values(), Decimal("0.00")), by_category
