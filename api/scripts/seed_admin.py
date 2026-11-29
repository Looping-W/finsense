"""创建管理员。账号已存在时不覆盖密码，除非传入 --reset-password。"""

import os
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from werkzeug.security import generate_password_hash

from finsense_api.accounts import validate_password, validate_username
from finsense_api.config import ENV_FILE, load_config
from finsense_api.db import create_database_engine
from finsense_api.errors import ApiError
from finsense_api.models import User


def main() -> None:
    if not ENV_FILE.exists():
        raise SystemExit("还没有 api/.env。请先复制 api/.env.example，并运行 Alembic 迁移。")

    config = load_config()
    reset = "--reset-password" in sys.argv
    try:
        username = validate_username(os.getenv("ADMIN_USERNAME", "admin"))
        password = os.getenv("ADMIN_PASSWORD", "")
        if not password:
            raise SystemExit("请在 api/.env 设置 ADMIN_PASSWORD。不会创建空密码管理员。")
        password = validate_password(password)
    except ApiError as exc:
        raise SystemExit(exc.message) from exc

    with Session(create_database_engine(config)) as session:
        try:
            existing = session.scalar(select(User).where(User.username == username))
            if existing is None:
                session.add(
                    User(
                        username=username,
                        password_hash=generate_password_hash(password),
                        role="admin",
                        status="active",
                    )
                )
                session.commit()
                print(f"已创建管理员 {username}。")
                return

            promoted = existing.role != "admin"
            if promoted:
                existing.role = "admin"
            if reset:
                existing.password_hash = generate_password_hash(password)
            if promoted or reset:
                session.commit()
        except SQLAlchemyError as exc:
            raise SystemExit("无法写入管理员。请检查 MySQL 连接和 Alembic 迁移状态。") from exc

    if promoted:
        print(f"用户 {username} 已设为管理员。")
    if reset:
        print(f"已重置管理员 {username} 的密码。")
    else:
        print(f"管理员 {username} 已存在，未修改密码。")


if __name__ == "__main__":
    main()
