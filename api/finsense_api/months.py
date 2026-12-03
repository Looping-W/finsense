import re
from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import Query
from pydantic import BeforeValidator, WithJsonSchema


MIN_LEDGER_MONTH = date(1000, 1, 1)
MAX_LEDGER_MONTH = date(9999, 12, 1)
SHANGHAI_TIME = timezone(timedelta(hours=8))


def parse_month(value: object) -> date:
    if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}", value) is None:
        raise ValueError("invalid month format")
    month = date.fromisoformat(f"{value}-01")
    if month < MIN_LEDGER_MONTH:
        raise ValueError("month is outside the database range")
    return month


Month = Annotated[date, BeforeValidator(parse_month), WithJsonSchema({"type": "string", "example": "2026-11"}), Query()]


def shift_month(month: date, offset: int) -> date:
    year, zero_based_month = divmod(month.year * 12 + month.month - 1 + offset, 12)
    return date(year, zero_based_month + 1, 1)


def shanghai_month() -> date:
    return datetime.now(SHANGHAI_TIME).date().replace(day=1)
