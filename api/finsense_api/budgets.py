import hashlib
import json
import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints, WithJsonSchema
from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from finsense_api.accounts import OrdinaryUser
from finsense_api.categories import category_not_found, category_visibility, visible_category
from finsense_api.db import SessionDep, matches_mysql_constraint
from finsense_api.errors import ApiError
from finsense_api.models import Budget, Category, User
from finsense_api.monthly_spending import get_month_expense_totals
from finsense_api.transactions import Amount, CategoryId, parse_date


router = APIRouter(prefix="/api/budgets", tags=["budgets"])
BudgetAmounts = dict[int | None, Decimal]
BudgetStatus = Literal["unset", "within_budget", "exhausted", "overspent"]


def parse_month(value: object) -> date:
    if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}", value) is None:
        raise ValueError("invalid month format")
    return parse_date(f"{value}-01")


Month = Annotated[date, BeforeValidator(parse_month), WithJsonSchema({"type": "string", "example": "2026-11"}), Query()]


class BudgetExecution(BaseModel):
    amount: str | None
    used: str
    remaining: str | None
    status: BudgetStatus


class CategoryBudgetExecution(BudgetExecution):
    category_id: int
    category_name: str


class MonthBudgets(BaseModel):
    month: str
    version: str
    total: BudgetExecution
    categories: list[CategoryBudgetExecution]


class CategoryBudgetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: CategoryId
    amount: Amount


class MonthBudgetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Annotated[str, StringConstraints(strict=True, pattern=r"^v1-[0-9a-f]{64}$")]
    total: Amount | None
    categories: list[CategoryBudgetInput]


def budget_rows(session: Session, user_id: int, month: date) -> list[tuple[Budget, str | None]]:
    query = (
        select(Budget, Category.name)
        .outerjoin(Category, and_(Category.id == Budget.category_id,
                                  Category.type == "expense", category_visibility(user_id)))
        .where(Budget.user_id == user_id, Budget.month == month.isoformat()[:7])
    )
    return [(budget, name) for budget, name in session.execute(query)]


def visible_amounts(rows: list[tuple[Budget, str | None]]) -> BudgetAmounts:
    return {budget.category_id: budget.amount
            for budget, name in rows if budget.category_id is None or name is not None}


def budget_version(amounts: BudgetAmounts) -> str:
    total = amounts.get(None)
    categories = sorted((category_id, format(amount, ".2f"))
                        for category_id, amount in amounts.items() if category_id is not None)
    normalized = [None if total is None else format(total, ".2f"), categories]
    data = json.dumps(normalized, separators=(",", ":")).encode("utf-8")
    return f"v1-{hashlib.sha256(data).hexdigest()}"


def budget_execution(amount: Decimal | None, used: Decimal) -> BudgetExecution:
    if amount is None:
        return BudgetExecution(amount=None, used=format(used, ".2f"), remaining=None, status="unset")
    remaining = amount - used
    status: BudgetStatus = "within_budget"
    if remaining < 0:
        status = "overspent"
    elif remaining == 0:
        status = "exhausted"
    return BudgetExecution(amount=format(amount, ".2f"), used=format(used, ".2f"),
                           remaining=format(remaining, ".2f"), status=status)


def month_budgets_response(session: Session, user_id: int, month: date,
                           amounts: BudgetAmounts, names: dict[int, str]) -> MonthBudgets:
    used, category_used = get_month_expense_totals(session, user_id, month)
    return MonthBudgets(
        month=month.isoformat()[:7],
        version=budget_version(amounts),
        total=budget_execution(amounts.get(None), used),
        categories=[
            CategoryBudgetExecution(
                category_id=category_id, category_name=names[category_id],
                **budget_execution(amounts[category_id], category_used.get(category_id, Decimal("0.00"))).model_dump(),
            )
            for category_id in sorted(names)
        ],
    )


@router.get("")
def read_budgets(month: Month, user: OrdinaryUser, session: SessionDep) -> MonthBudgets:
    rows = budget_rows(session, user.id, month)
    names = {budget.category_id: name for budget, name in rows
             if budget.category_id is not None and name is not None}
    return month_budgets_response(session, user.id, month, visible_amounts(rows), names)


def lock_budget_owner(session: Session, user_id: int) -> None:
    account = session.execute(
        select(User.status, User.role).where(User.id == user_id).with_for_update()
    ).one_or_none()
    if account is None or account.status != "active":
        raise ApiError(401, "账号不可用")
    if account.role != "user":
        raise ApiError(403, "仅普通用户可操作个人账目和分类", "ROLE_FORBIDDEN")


@router.put("")
def save_budgets(month: Month, payload: MonthBudgetInput, user: OrdinaryUser, session: SessionDep) -> MonthBudgets:
    requested_categories = {item.category_id: item.amount for item in payload.categories}
    if len(requested_categories) != len(payload.categories):
        raise ApiError(400, "同一分类只能设置一条预算", "BUDGET_CATEGORY_DUPLICATE")

    user_id = user.id
    # End the authentication read before acquiring the owner lock and creating a fresh snapshot.
    session.rollback()
    try:
        lock_budget_owner(session, user_id)
        rows = budget_rows(session, user_id, month)
        if payload.version != budget_version(visible_amounts(rows)):
            raise ApiError(409, "该月预算已在别处更新", "BUDGET_VERSION_CONFLICT")

        names = {}
        for category_id in sorted(requested_categories):
            category = visible_category(session, category_id, user_id, lock="share")
            if category.type != "expense":
                raise ApiError(400, "分类预算只能使用支出分类", "CATEGORY_TYPE_MISMATCH")
            names[category_id] = category.name

        amounts: BudgetAmounts = dict(requested_categories)
        if payload.total is None:
            if requested_categories:
                raise ApiError(400, "请先设置总预算，再分配分类预算", "BUDGET_TOTAL_REQUIRED")
        else:
            if sum(requested_categories.values(), Decimal("0.00")) > payload.total:
                raise ApiError(400, "分类预算合计不能超过总预算", "BUDGET_ALLOCATION_EXCEEDED")
            amounts[None] = payload.total

        existing = {budget.category_id: budget for budget, _ in rows}
        for category_id, budget in existing.items():
            if category_id in amounts:
                budget.amount = amounts[category_id]
            else:
                session.delete(budget)
        for category_id, amount in amounts.items():
            if category_id not in existing:
                session.add(Budget(user_id=user_id, month=month.isoformat()[:7], category_id=category_id, amount=amount))

        session.flush()
        result = month_budgets_response(session, user_id, month, amounts, names)
        session.commit()
    except Exception as exc:
        session.rollback()
        if isinstance(exc, IntegrityError):
            if matches_mysql_constraint(exc, 1452, "fk_budgets_category"):
                raise category_not_found() from exc
            if matches_mysql_constraint(exc, 1062, "uk_budgets_scope"):
                raise ApiError(409, "预算保存冲突，请重新读取该月预算", "BUDGET_WRITE_CONFLICT") from exc
        raise
    return result
