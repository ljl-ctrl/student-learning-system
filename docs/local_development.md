# 学情系统 · 本地联调

后端是 FastAPI，前端在根目录的 frontend 目录。业务及集成测试使用 MySQL 8.0.29 及以上版本，单元检查无需 MySQL。只在本机使用虚构数据，演示身份可以切换，没有正式登录。演示日期默认为 2026-11-16。

## 自动准备 Python 环境

在仓库根目录执行 `python scripts/setup_development.py`（Python 3.11+）；Windows 可用 `py -3.12 scripts/setup_development.py` 指定解释器。脚本创建 `backend/.venv`，通过 pip 安装 `backend/pyproject.toml` 声明的运行依赖及开发工具，并仅在不存在时创建 `backend/.env`。已有虚拟环境会复用，已有配置不会覆盖；添加 `--runtime-only` 可省略开发工具。脚本不启动 MySQL、不创建数据库或导入业务数据。

运行依赖集中在 `pyproject.toml` 的 `dependencies`，开发工具放在 `optional-dependencies.dev`。`requirements.txt` 只保留兼容入口。版本范围允许 pip 自动解析依赖，目前没有锁定全部传递依赖的锁文件。

源码安装默认加载 `backend/.env`，与运行命令时所在目录无关。安装 wheel 后默认读取工作目录的 `.env`。`LEARNING_ENV_FILE` 可指定其他配置文件；已导出的环境变量优先，`LEARNING_DEMO_SKIP_DOTENV=1` 禁用配置文件加载。

模板配置本机地址 `127.0.0.1`、端口 `3306` 和数据库名 `xueqing_f1`；用户名、密码及外部模型配置需自行填写。真实 `.env` 被 Git 忽略。依赖安装成功不代表数据库已配置。

## Windows 启动

1. 准备 Python 3.11 或 3.12、MySQL 和已创建的业务库。当前库为 xueqing_f1。后端 .env 中配置 MYSQL_HOST、MYSQL_PORT、MYSQL_USER、MYSQL_PASSWORD、MYSQL_DATABASE。缺少数据库连接配置时不会切换存储方式。不要提交凭据或备份。
2. 配置好 `.env` 后双击 backend/start_demo.cmd。启动脚本安装项目及依赖，由 SQLAlchemy ORM 元数据创建新表，并安装保护基线的触发器；仅在首次初始化且学生表为空时写入原有八名虚构学生。旧版数据库需先停应用、备份，再执行 `python -m student_learning_system.scripts.migrate_database`，见 `docs/database_orm.md`。
3. 在 frontend 目录运行 npm run dev，打开[学生列表](http://127.0.0.1:5173/students)。接口文档在[后端服务](http://127.0.0.1:8000/docs)。Vite 将 /api 请求转发到 8000 端口。
4. 切换到班主任角色，打开[林知夏](http://127.0.0.1:5173/students/S009)、[周予安](http://127.0.0.1:5173/students/S010)或[许星河](http://127.0.0.1:5173/students/S011)。从家长沟通记录可打开已保存的家长会报告。十一月月报按当月课堂和考试记录汇总。续课方案根据档案、当前计划及剩余课时按需生成。

## 手动初始化与验证

在 backend 目录运行下列命令。建表需要建表和触发器权限。测试账户需要能创建和删除独立的 xq_test_ 前缀临时库。每个用例结束时只清理该用例新建的库。

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m student_learning_system.scripts.initialize_database
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
.\.venv\Scripts\python.exe -m uvicorn student_learning_system.main:app --host 127.0.0.1 --port 8000
~~~

在全新演示库初始化后，可在 backend 运行 `.\.venv\Scripts\python.exe -m student_learning_system.scripts.seed_examples` 导入三名完整案例。导入会在同一事务中检查编号，遇到冲突会退出，已有案例不会重复添加。该脚本不会调用外部模型。试卷按题目和得分保存在库中，无真实学生或原卷附件。

尚未配置 MySQL 时，在 `backend` 目录仅运行离线检查及打包：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -t . -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m build
```

Linux/macOS 使用 `.venv/bin/python`。完整测试需要数据库，离线检查不能替代数据库回归。结构说明见 `docs/project_structure.md`，数据库迁移与连接池配置见 `docs/database_orm.md`。

## 接口与参考材料

- 当前接口契约为 backend/contracts/openapi.json。课堂 L001 的提交示例在 backend/contracts/feedback_example.json。教师可在工作台给到课学员录入总结，已保存的历史课堂在档案时间轴查看。
- 业务分析按后端 LLM 配置调用模型，缺少密钥或调用失败时使用规则生成。试卷识别仍为模拟导入。
- 两份初始设计文档是历史参考。当前进度和功能范围以 docs/development_progress.md 为准。学员运营工作台源码包只作参考，不作为运行依赖，不上传或提交其中的配置。
