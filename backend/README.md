# 学情系统后端

Python 3.11+，FastAPI + SQLAlchemy ORM + MySQL。依赖、包构建、命令行入口及 Ruff 配置集中在 `pyproject.toml`。SQLAlchemy 固定为 2026-12-21 核实的稳定版 2.1.10。

从仓库根目录运行 `python scripts/setup_development.py` 自动创建虚拟环境、安装开发依赖并准备 `.env`。已有配置不会被覆盖。也可在本目录手动执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

填写 `.env` 的 MySQL 连接参数，并创建对应数据库后：

```powershell
.\.venv\Scripts\python.exe -m student_learning_system.scripts.initialize_database
.\.venv\Scripts\python.exe -m uvicorn student_learning_system.main:app --host 127.0.0.1 --port 8000
```

旧版数据库应在停止应用并备份后先运行 `python -m student_learning_system.scripts.migrate_database`。初始化命令检测到旧库时会提示迁移，不会自动修改旧表。

导入额外虚构案例使用 `python -m student_learning_system.scripts.seed_examples`。安装后也提供 `initialize-learning-database`、`migrate-learning-database` 和 `seed-learning-examples` 三个命令。

## 试卷分析报告

入学与日常入口都可在补充说明中填写 `110/150，错题 8、18、19`。实得只按整卷记录，题目分值来自原卷。未提供实得时生成纯试卷分析。老师标注的题号必须在明细与聚焦卡中一致。模型异常、分值合计不符或导出失败会中止本次报告，不写入半成品。

报告配置位于 `src/student_learning_system/resources/`。两份提示词为 `diagnosis_prompt.txt` 和 `paper_prompt.txt`，地区分值参考为 `score_rules.json`。排版以 `docs/paper_report_template.html` 为准，运行时使用打包的 `paper_report.html`。需安装本机 Chrome、Edge 或 Playwright Chromium。默认文件目录为仓库的 `data/reports/`，可用 `REPORT_STORAGE_DIR` 指向持久化目录。请与数据库一同备份。

在两个原有 POST 接口发送 `Accept: text/event-stream` 启用流式进度，收到 `done` 后才获得已保存的报告。上传 PDF 时发送 `pdf_base64` 原件，后端使用 PyMuPDF 生成 200 DPI 图像并提取全文。视觉服务须支持多图输入、JSON 模式和流式响应。

不依赖 MySQL 的检查：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -t . -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

完整测试：`python -m unittest discover -s tests -t . -v`，需要具有临时库创建/删除权限的 MySQL 账号。

包结构为 `src/student_learning_system`。表结构以 `models/entities.py` 的 ORM 映射为准，触发器通过包资源读取；`tests` 和 `contracts` 独立于运行代码。完整说明见仓库的 `docs/database_orm.md`、`docs/project_structure.md` 和 `docs/local_development.md`。
