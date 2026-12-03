from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from finsense_api.models import Transaction


def get_month_expense_totals(
    session: Session, user_id: int, month: date,
) -> tuple[Decimal, dict[int, Decimal]]:
    """Return total and per-category spending for the month of the supplied date."""
    start = month.replace(day=1)
    if start == date(9999, 12, 1):
        before_next_month = Transaction.trade_date <= date.max
    else:
        next_month = date(start.year + 1, 1, 1) if start.month == 12 else start.replace(month=start.month + 1)
        before_next_month = Transaction.trade_date < next_month

    query = (
        select(Transaction.category_id, func.sum(Transaction.amount))
        .where(Transaction.user_id == user_id, Transaction.type == "expense",
               Transaction.trade_date >= start, before_next_month)
        .group_by(Transaction.category_id)
    )
    by_category = {category_id: amount for category_id, amount in session.execute(query)}
    return sum(by_category.values(), Decimal("0.00")), by_category
