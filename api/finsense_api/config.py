import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


@dataclass(frozen=True)
class Config:
    mysql_host: str
    mysql_port: int
    mysql_user: str
    mysql_password: str
    mysql_database: str
    jwt_secret: str
    jwt_expires_days: int
    cors_origins: list[str]


def load_config() -> Config:
    load_dotenv(ENV_FILE)
    origins = [
        item.strip()
        for item in os.getenv(
            "CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173"
        ).split(",")
        if item.strip()
    ]
    return Config(
        mysql_host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        mysql_port=int(os.getenv("MYSQL_PORT", "3306")),
        mysql_user=os.getenv("MYSQL_USER", "root"),
        mysql_password=os.getenv("MYSQL_PASSWORD", ""),
        mysql_database=os.getenv("MYSQL_DATABASE", "finsense"),
        jwt_secret=os.getenv("JWT_SECRET", ""),
        jwt_expires_days=int(os.getenv("JWT_EXPIRES_DAYS", "7")),
        cors_origins=origins,
    )


def sqlalchemy_database_url(config: Config) -> URL:
    return URL.create(
        "mysql+pymysql",
        username=config.mysql_user,
        password=config.mysql_password,
        host=config.mysql_host,
        port=config.mysql_port,
        database=config.mysql_database,
        query={"charset": "utf8mb4"},
    )
