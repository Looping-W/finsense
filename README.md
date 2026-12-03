# finsense

finsense 是一个面向大学生的个人收支管理系统。

后端负责计算收支统计、异常和预测。计划中的 AI 功能基于这些结果生成解释，页面同时展示结论和数据依据。模型调用失败时，基础记账、预算和统计仍可使用。

目前已实现注册、登录、退出、JWT 鉴权、收支记录、分类管理和月度预算。统计仪表盘、AI 分析和管理后台将在后续阶段实现。

## 技术栈

- `web/` 使用 Vue 3、Vite、Pinia、Vue Router 和 Axios。
- `api/` 使用 Python、FastAPI、Uvicorn 和 Pydantic，数据访问使用同步 SQLAlchemy 和 PyMySQL，Alembic 管理 MySQL 表结构。

## 本地启动

准备 Python 3.12、Node.js 22 和 MySQL。以下命令使用 Windows PowerShell。

### 1. 配置后端

首次配置时，在 PowerShell 中从仓库根目录执行：

```powershell
cd api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

虚拟环境只需创建一次。每次打开新的后端终端，进入 `api/` 后运行 `.\.venv\Scripts\Activate.ps1`。下面的后端命令都在已激活虚拟环境的终端执行。

确认 MySQL 已启动，然后编辑 `api/.env`。填写 `MYSQL_USER`、`MYSQL_PASSWORD` 和 `JWT_SECRET`。数据库名默认是 `finsense`，主机和端口用 `MYSQL_HOST`、`MYSQL_PORT` 配置。可以用以下命令生成随机 JWT 密钥：

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

### 2. 初始化数据库并启动 API

首次使用时，在 `api/` 目录执行：

```powershell
python scripts/init_db.py
python -m alembic -c migrations/alembic.ini upgrade head
```

`init_db.py` 只创建数据库，五张业务表由 Alembic 建立。已有迁移记录的库可以直接运行 `upgrade head`。旧库已有五张表但缺少版本记录时，先核对表结构与迁移 `b7e4c1a09d32` 一致，再运行 `python -m alembic -c migrations/alembic.ini stamp b7e4c1a09d32` 记录基线。

分类和收支页面依赖迁移 `c52ad140d8f6`。已有库启动前也需要运行上面的 `upgrade head`，由迁移初始化九个默认分类。若报告历史分类重名，按报告中的分类 ID 核对旧数据后再继续升级。

普通用户可在页面注册。需要管理员账号时，在 `.env` 填好 `ADMIN_USERNAME`、`ADMIN_PASSWORD`，再执行 `python scripts/seed_admin.py`。

```powershell
python -m uvicorn main:app --port 5000 --reload
```

- [API 文档](http://127.0.0.1:5000/docs)
- [健康检查](http://127.0.0.1:5000/api/health)。`database` 为 `ok` 时表示数据库连接成功，为 `unavailable` 时检查 MySQL 和连接配置。

### 3. 启动前端

另开一个终端，从仓库根目录执行：

```powershell
cd web
npm ci
npm run dev
```

首次启动或依赖变更时运行 `npm install`。依赖已经装好时，直接运行 `npm run dev`。

打开 [finsense](http://127.0.0.1:5173)。Vite 将 `/api` 请求转发到 `http://127.0.0.1:5000`。

## 验证命令

在 `api/` 激活虚拟环境后运行 `python -m pytest`。在 `web/` 运行 `node --test tests/budget-form.test.js` 和 `npm run build`。

验证迁移、分类引用外键和并发事务时，在 `api/` 运行以下命令。测试连接本机 MySQL，创建并清理随机命名的测试库，账号需有创建测试库的权限。

```powershell
$env:FINSENSE_TEST_MYSQL = '1'
python -m pytest
Remove-Item Env:FINSENSE_TEST_MYSQL
```
