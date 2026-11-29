from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from finsense_api.config import Config, sqlalchemy_database_url


def create_database_engine(config: Config) -> Engine:
    return create_engine(sqlalchemy_database_url(config), pool_pre_ping=True, hide_parameters=True)


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
