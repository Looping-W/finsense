from decimal import Decimal
from typing import Literal


BudgetStatus = Literal["unset", "within_budget", "exhausted", "overspent"]


def budget_balance(total: Decimal | None, used: Decimal) -> tuple[Decimal | None, BudgetStatus]:
    if total is None:
        return None, "unset"
    remaining = total - used
    if remaining < 0:
        return remaining, "overspent"
    if remaining == 0:
        return remaining, "exhausted"
    return remaining, "within_budget"
