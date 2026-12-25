# 学情系统

面向教培机构的本地联调项目。工作人员可以从学生档案查看入学测评、课堂总结、考试分析和家长沟通记录，并根据历史资料生成家长会报告和续课建议。

前端使用 Vue 3、TypeScript 和 Vite，后端使用 FastAPI、SQLAlchemy ORM 和连接池，PyMySQL 作为驱动。业务数据及集成测试使用 MySQL，单元检查可离线运行。

> 当前版本仅供本机使用，身份可切换，未接入正式登录。请使用虚构资料，勿直接部署到公网。试卷识别为模拟导入。

## 目录

| 路径 | 内容 |
| --- | --- |
| [frontend](frontend/) | 页面、前端测试、依赖锁文件 |
| [backend](backend/) | API、MySQL 表结构、虚构样例及后端测试 |
| [Python 包](backend/src/student_learning_system/) | 模型、业务服务、数据访问、模型服务集成和命令行入口 |
| [项目结构与命名](docs/project_structure.md) | 目录职责、迁移对应关系和开发约定 |
| [接口契约](backend/contracts/openapi.json) | OpenAPI 定义 |
| [开发进度](docs/development_progress.md) | 当前功能范围和历次验收记录 |
| [开发总纲](docs/development_plan.md) | 设计与阶段规划 |

## 本地启动

准备 Python 3.12、Node.js 22 LTS 和 MySQL 8.0.29 或更高版本。在 MySQL 中为本项目准备单独的本地数据库。

```sql
CREATE DATABASE IF NOT EXISTS xueqing_f1 CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
```

### 启动后端

从仓库根目录打开 PowerShell，一条 Python 命令准备开发环境：

```powershell
py -3.12 scripts/setup_development.py
```

也可以使用 `python scripts/setup_development.py`（Python 3.11+）。脚本创建 `backend/.venv`，从 `backend/pyproject.toml` 安装项目、运行依赖和开发工具，并在 `.env` 不存在时复制模板。已有 `.env` 会保留；该脚本不启动 MySQL、不创建数据库、不导入数据。只安装运行依赖时添加 `--runtime-only`。

在本地 `backend/.env` 中填写 MySQL 用户名和密码，并核对主机、端口和库名。首次初始化需要建表、创建触发器和读写权限。模型密钥可留空，此时分析使用本地规则。配置外部模型后，生成报告可能向对应服务发送相关记录。

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m student_learning_system.scripts.initialize_database
.\.venv\Scripts\python.exe -m student_learning_system.scripts.seed_examples
.\.venv\Scripts\python.exe -m uvicorn student_learning_system.main:app --host 127.0.0.1 --port 8000
```

初始化会在空学生表中创建八名演示学员。`seed_examples.py` 可选，另行导入三名完整案例。重复导入不会覆盖原有学生。后续可运行 `start_demo.cmd` 启动服务。[查看 API 文档](http://127.0.0.1:8000/docs)

已有旧版数据库需要先停止应用并备份，再运行 `.\.venv\Scripts\python.exe -m student_learning_system.scripts.migrate_database`。迁移保留对外学生编号及历史记录，增加自增主键和查重索引。详细步骤、事务策略和保留的 SQL 例外见 [ORM 与数据库迁移](docs/database_orm.md)。

### 启动前端

在仓库根目录另开一个 PowerShell 窗口。

```powershell
Set-Location frontend
npm ci
npm run dev
```

打开[学生列表](http://127.0.0.1:5173/students)，切换到班主任身份。完整案例包括[林知夏的数学档案](http://127.0.0.1:5173/students/S009)、[周予安的英语档案](http://127.0.0.1:5173/students/S010)和[许星河的物理档案](http://127.0.0.1:5173/students/S011)。演示日期为 2026-11-16。

## 测试与构建

在 `backend` 目录执行不依赖 MySQL 的检查：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -t . -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m build
```

配置 MySQL 后运行完整回归：`.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v`。集成测试会创建并清理随机命名的 `xq_test_` 临时库，账号需要相应权限。

前端在 `frontend` 目录运行 `npm test` 和 `npm run build`。

## 数据边界

仓库包含表结构和虚构数据生成脚本。真实配置、现有数据库内容、备份、旧版参考包、依赖目录及编译产物均留在本地。更多说明见[本地联调指南](docs/local_development.md)。
