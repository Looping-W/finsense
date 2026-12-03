import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException

from finsense_api.accounts import router as auth_router
from finsense_api.budgets import router as budgets_router
from finsense_api.categories import router as categories_router
from finsense_api.config import load_config
from finsense_api.db import SessionDep, create_database_engine
from finsense_api.errors import ApiError
from finsense_api.stats import router as stats_router
from finsense_api.transactions import router as transactions_router

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    config = load_config()
    engine = create_database_engine(config)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="finsense", lifespan=lifespan)
    app.state.config = config
    app.state.sessions = sessionmaker(engine, expire_on_commit=False)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError) -> JSONResponse:
        body = {"error": exc.message}
        if exc.code is not None:
            body["code"] = exc.code
        return JSONResponse(body, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(HTTPException)
    async def invalid_request(request: Request, exc: RequestValidationError | HTTPException) -> Response:
        if isinstance(exc, HTTPException) and exc.status_code != 400:
            return await http_exception_handler(request, exc)
        return JSONResponse({"error": "请求格式不正确"}, status_code=400)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.warning("数据库操作失败: %s", type(exc).__name__)
        return JSONResponse(
            {"error": "数据库不可用。请检查 MySQL 连接和 Alembic 迁移状态。"},
            status_code=503,
        )

    @app.get("/api/health")
    def health(session: SessionDep) -> dict[str, str]:
        try:
            session.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            logger.warning("数据库检查失败: %s", type(exc).__name__)
            return {"status": "ok", "database": "unavailable"}
        return {"status": "ok", "database": "ok"}

    app.include_router(auth_router)
    app.include_router(budgets_router)
    app.include_router(categories_router)
    app.include_router(stats_router)
    app.include_router(transactions_router)
    return app


app = create_app()
