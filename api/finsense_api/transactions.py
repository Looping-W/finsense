import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Self

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, WithJsonSchema, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from finsense_api.accounts import OrdinaryUser
from finsense_api.categories import (
    MAX_ID, LedgerType, ResourceId, category_not_found, category_visibility, visible_category,
)
from finsense_api.db import SessionDep, matches_mysql_constraint
from finsense_api.errors import ApiError
from finsense_api.models import Category, Transaction

router = APIRouter(prefix="/api/transactions", tags=["transactions"])
AMOUNT_PATTERN = re.compile(r"[0-9]{1,10}(?:\.[0-9]{1,2})?")
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
CHINA_STANDARD_TIME = timezone(timedelta(hours=8))


def parse_amount(value: object) -> Decimal:
    if not isinstance(value, str) or AMOUNT_PATTERN.fullmatch(value) is None:
        raise ValueError("invalid decimal string")
    amount = Decimal(value)
    if amount <= 0:
        raise ValueError("amount must be positive")
    return amount


def parse_date(value: object) -> date:
    if not isinstance(value, str) or DATE_PATTERN.fullmatch(value) is None:
        raise ValueError("invalid date format")
    day = date.fromisoformat(value)
    if day.year < 1000:
        raise ValueError("date is outside the database range")
    return day


def parse_trade_date(value: object) -> date:
    day = parse_date(value)
    if day > datetime.now(CHINA_STANDARD_TIME).date():
        raise ValueError("trade date is in the future")
    return day


Amount = Annotated[Decimal, BeforeValidator(parse_amount), WithJsonSchema({"type": "string", "example": "18.50"})]
CalendarDate = Annotated[date, BeforeValidator(parse_date)]
TradeDate = Annotated[date, BeforeValidator(parse_trade_date)]
CategoryId = Annotated[int, Field(strict=True, ge=1, le=MAX_ID)]
Note = Annotated[str, Field(strict=True, max_length=200)]


class TransactionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: LedgerType
    category_id: CategoryId
    amount: Amount
    trade_date: TradeDate
    note: Note | None = None


class TransactionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: LedgerType | None = None
    category_id: CategoryId | None = None
    amount: Amount | None = None
    trade_date: TradeDate | None = None
    note: Note | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        fields = self.model_fields_set
        if not fields or any(getattr(self, name) is None for name in fields - {"note"}):
            raise ValueError("missing change or unexpected null")
        return self


class TransactionFilters(BaseModel):
    start_date: CalendarDate | None = None
    end_date: CalendarDate | None = None
    type: LedgerType | None = None
    category_id: Annotated[int, Field(ge=1, le=MAX_ID)] | None = None
    page: Annotated[int, Field(ge=1)] = 1
    page_size: Annotated[int, Field(ge=1, le=100)] = 20

    @model_validator(mode="after")
    def validate_date_range(self) -> Self:
        if self.start_date is not None and self.end_date is not None and self.start_date > self.end_date:
            raise ValueError("invalid date range")
        return self


class TransactionResponse(BaseModel):
    id: int
    type: LedgerType
    category_id: int
    category_name: str
    amount: str
    trade_date: date
    note: str | None


class TransactionPage(BaseModel):
    items: list[TransactionResponse]
    page: int
    page_size: int
    total: int


def transaction_response(entry: Transaction, category_name: str) -> TransactionResponse:
    return TransactionResponse(
        id=entry.id, type=entry.type, category_id=entry.category_id, category_name=category_name,
        amount=format(entry.amount, ".2f"), trade_date=entry.trade_date, note=entry.note,
    )


def editable_transaction(session: Session, transaction_id: int, user_id: int) -> Transaction:
    query = select(Transaction).where(Transaction.id == transaction_id, Transaction.user_id == user_id)
    entry = session.scalar(query.with_for_update())
    if entry is None:
        raise ApiError(404, "账目不存在", "TRANSACTION_NOT_FOUND")
    return entry


def checked_category(session: Session, user_id: int, category_id: int, transaction_type: LedgerType,
                     *, current_read: bool = False) -> Category:
    category = visible_category(session, category_id, user_id, lock="share" if current_read else None)
    if category.type != transaction_type:
        raise ApiError(400, "分类与收支类型不匹配", "CATEGORY_TYPE_MISMATCH")
    return category


def persist_transaction(session: Session, entry: Transaction, category: Category) -> TransactionResponse:
    session.add(entry)
    try:
        session.flush()
        result = transaction_response(entry, category.name)
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        if isinstance(exc, IntegrityError) and matches_mysql_constraint(exc, 1452, "fk_transactions_category"):
            raise category_not_found() from exc
        raise
    return result


@router.get("")
def list_transactions(filters: Annotated[TransactionFilters, Query()], user: OrdinaryUser,
                      session: SessionDep) -> TransactionPage:
    conditions = [Transaction.user_id == user.id, category_visibility(user.id)]
    if filters.start_date is not None:
        conditions.append(Transaction.trade_date >= filters.start_date)
    if filters.end_date is not None:
        conditions.append(Transaction.trade_date <= filters.end_date)
    if filters.type is not None:
        conditions.append(Transaction.type == filters.type)
    if filters.category_id is not None:
        visible_category(session, filters.category_id, user.id)
        conditions.append(Transaction.category_id == filters.category_id)
    query = select(Transaction, Category.name).join(Category, Category.id == Transaction.category_id).where(*conditions)
    total = session.scalar(select(func.count()).select_from(query.with_only_columns(Transaction.id).subquery()))
    offset = (filters.page - 1) * filters.page_size
    items = []
    if offset < total:
        page_query = query.order_by(Transaction.trade_date.desc(), Transaction.id.desc())
        for entry, category_name in session.execute(page_query.limit(filters.page_size).offset(offset)):
            items.append(transaction_response(entry, category_name))
    return TransactionPage(items=items, page=filters.page, page_size=filters.page_size, total=total)


@router.post("", status_code=201)
def create_transaction(payload: TransactionCreate, user: OrdinaryUser, session: SessionDep) -> TransactionResponse:
    category = checked_category(session, user.id, payload.category_id, payload.type)
    return persist_transaction(session, Transaction(user_id=user.id, **payload.model_dump()), category)


@router.patch("/{transaction_id}")
def edit_transaction(transaction_id: ResourceId, payload: TransactionPatch, user: OrdinaryUser,
                     session: SessionDep) -> TransactionResponse:
    entry = editable_transaction(session, transaction_id, user.id)
    changes = payload.model_dump(exclude_unset=True)
    # Read the category at the same isolation boundary as the locked transaction row.
    category = checked_category(session, user.id, changes.get("category_id", entry.category_id),
                                changes.get("type", entry.type), current_read=True)
    for name, value in changes.items():
        setattr(entry, name, value)
    return persist_transaction(session, entry, category)


@router.delete("/{transaction_id}", status_code=204)
def delete_transaction(transaction_id: ResourceId, user: OrdinaryUser, session: SessionDep) -> Response:
    session.delete(editable_transaction(session, transaction_id, user.id))
    try:
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    return Response(status_code=204)
