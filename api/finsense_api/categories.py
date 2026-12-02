from typing import Annotated, Literal

from fastapi import APIRouter, Path, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from finsense_api.accounts import OrdinaryUser
from finsense_api.db import SessionDep, matches_mysql_constraint
from finsense_api.errors import ApiError
from finsense_api.models import Category

router = APIRouter(prefix="/api/categories", tags=["categories"])
MAX_ID = (1 << 64) - 1
ResourceId = Annotated[int, Path(ge=1, le=MAX_ID)]
LedgerType = Literal["income", "expense"]
CategoryName = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=32)]


class CategoryRename(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CategoryName


class CategoryCreate(CategoryRename):
    type: LedgerType


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: LedgerType
    is_default: bool


class CategoryList(BaseModel):
    items: list[CategoryResponse]


def category_visibility(user_id: int):
    return or_(
        and_(Category.is_default == 1, Category.user_id.is_(None)),
        and_(Category.is_default == 0, Category.user_id == user_id),
    )


def category_not_found() -> ApiError:
    return ApiError(404, "分类不存在", "CATEGORY_NOT_FOUND")


def visible_category(session: Session, category_id: int, user_id: int, *,
                     lock: Literal["update", "share"] | None = None) -> Category:
    query = select(Category).where(Category.id == category_id, category_visibility(user_id))
    if lock is not None:
        query = query.with_for_update(read=lock == "share")
    category = session.scalar(query)
    if category is None:
        raise category_not_found()
    return category


def editable_category(session: Session, category_id: int, user_id: int) -> Category:
    category = visible_category(session, category_id, user_id, lock="update")
    if category.is_default:
        raise ApiError(403, "默认分类只能查看和使用", "DEFAULT_CATEGORY_READ_ONLY")
    return category


def name_conflict() -> ApiError:
    return ApiError(409, "此收支类型下已有同名分类", "CATEGORY_NAME_CONFLICT")


def persist_category(session: Session, category: Category, name: str) -> CategoryResponse:
    existing = select(Category.id).where(
        category_visibility(category.user_id), Category.type == category.type, Category.name == name,
    )
    if category.id is not None:
        existing = existing.where(Category.id != category.id)
    if session.scalar(existing.limit(1)) is not None:
        raise name_conflict()
    category.name = name
    session.add(category)
    try:
        session.flush()
        result = CategoryResponse.model_validate(category)
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        if isinstance(exc, IntegrityError) and matches_mysql_constraint(exc, 1062, "uk_categories_owner_type_name"):
            raise name_conflict() from exc
        raise
    return result


@router.get("")
def list_categories(user: OrdinaryUser, session: SessionDep) -> CategoryList:
    query = select(Category).where(category_visibility(user.id)).order_by(
        Category.type, Category.is_default.desc(), Category.id,
    )
    return CategoryList(items=[CategoryResponse.model_validate(row) for row in session.scalars(query)])


@router.post("", status_code=201)
def create_category(payload: CategoryCreate, user: OrdinaryUser, session: SessionDep) -> CategoryResponse:
    category = Category(type=payload.type, user_id=user.id, is_default=0)
    return persist_category(session, category, payload.name)


@router.patch("/{category_id}")
def rename_category(category_id: ResourceId, payload: CategoryRename, user: OrdinaryUser, session: SessionDep) -> CategoryResponse:
    return persist_category(session, editable_category(session, category_id, user.id), payload.name)


@router.delete("/{category_id}", status_code=204)
def delete_category(category_id: ResourceId, user: OrdinaryUser, session: SessionDep) -> Response:
    category = editable_category(session, category_id, user.id)
    session.delete(category)
    try:
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        if isinstance(exc, IntegrityError) and matches_mysql_constraint(
            exc, 1451, "fk_transactions_category", "fk_budgets_category",
        ):
            raise ApiError(409, "该分类已有账目或预算引用", "CATEGORY_IN_USE") from exc
        raise
    return Response(status_code=204)
