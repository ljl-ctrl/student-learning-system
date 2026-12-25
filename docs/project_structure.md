# 项目结构与命名约定

## 目录职责

```text
student-learning-system/
├── backend/
│   ├── pyproject.toml           # 包元数据、依赖、命令入口、检查规则
│   ├── requirements.txt         # 兼容入口，依赖以 pyproject.toml 为准
│   ├── .env.example             # 可提交的配置模板
│   ├── start_demo.cmd
│   ├── src/student_learning_system/
│   │   ├── main.py              # FastAPI 应用、依赖、权限与路由编排
│   │   ├── config.py            # 环境配置加载
│   │   ├── models/              # API 模型；entities.py 为 SQLAlchemy 实体映射
│   │   ├── services/            # 业务计算与业务领域模型
│   │   ├── repositories/        # ORM 数据访问、连接池、事务、迁移和初始样例
│   │   ├── integrations/        # 外部模型服务客户端
│   │   ├── examples/            # 虚构案例数据
│   │   ├── scripts/             # 数据初始化、旧库迁移和示例导入入口
│   │   └── resources/           # 随 Python 包安装的 mysql_triggers.sql
│   ├── tests/
│   │   ├── unit/               # 不依赖 MySQL 的检查
│   │   ├── integration/        # MySQL 业务回归
│   │   ├── fixtures/           # 旧版建表定义，仅供迁移测试
│   │   └── support/            # 隔离测试库及契约路径工具
│   └── contracts/             # OpenAPI 和请求样例
├── frontend/                  # Vue / TypeScript 工程
├── scripts/setup_development.py
└── docs/                      # 开发说明、进度及历史设计资料
```

包采用 `src` 布局。安装后通过 `student_learning_system` 绝对导入，避免依赖启动目录或手动修改 `sys.path`。公共 API 模型从原入口文件移入 `models/api.py`；各业务服务内的领域模型仍与对应计算逻辑放在一起。当前仍有部分服务与仓储的历史交叉依赖，本次保留业务边界，未拆成独立微服务。

## 命名

- Python 文件、包、变量、参数和函数使用小写 `snake_case`；类和类型别名使用 `PascalCase`；常量使用 `UPPER_SNAKE_CASE`。
- 异常类使用 `Error` 后缀。测试模块使用 `test_<业务>.py`，测试类使用 `Test<业务>`。
- 优先使用表达用途的名称，例如 `API_PREFIX`、`DATABASE_NAME`、`DEMO_STUDENTS`、`student_id`、`connection`；模块别名使用 `catalog_service`、`meeting_service`。
- 现有 API 字段、数据库列、环境变量和业务枚举保持兼容；`id`、`q` 等对外字段不为内部风格而改名。
- Vue 组件继续使用 PascalCase，TypeScript 变量继续使用 camelCase。Python 命名规则只约束 Python 代码。
- `pyproject.toml` 配置 Ruff 的命名、导入和基础错误检查，并统一格式。依赖变更只修改该文件中的 `dependencies` / `optional-dependencies`。

## 迁移对应关系

旧版后端现已统一迁移到仓库根目录 `backend`。

| 原位置或名称 | 新位置或名称 |
| --- | --- |
| `main.py` | `src/student_learning_system/main.py`，公共模型移至 `models/api.py` |
| `*_service.py`、`feedback_parser.py` | 包内 `services/`；`ops_service.py` 改为 `operations_service.py` |
| `domain_store.py`、`feedback_store.py`、`mysql_store.py` | 包内 `repositories/` |
| `feedback_models.py` | 包内 `models/feedback.py` |
| `llm_client.py` | 包内 `integrations/llm_client.py` |
| `example_cases.py` | 包内 `examples/cases.py` |
| `seed_examples.py` | 包内 `scripts/seed_examples.py` |
| `python domain_store.py` | `python -m student_learning_system.scripts.initialize_database` |
| `uvicorn main:app` | `uvicorn student_learning_system.main:app` |
| `schema.sql` | 表结构改为 `models/entities.py`；基线触发器保留于 `resources/mysql_triggers.sql`；旧定义仅保留于迁移测试夹具 |
| `contract/feedback.example.json` | `contracts/feedback_example.json` |
| `mysql_testing.py` | `tests/support/mysql_database.py` |
| `test_demo.py`、`test_f2a_enrollment.py` 等 | `tests/integration/test_feedback.py`、`test_enrollment.py` 等业务名 |
| 中文交付目录中的设计文档 | `docs/design/backend_design.md`、`frontend_handoff.md` |
| `docs/PROGRESS.md`、`docs/PROJECT_MASTER_PLAN.md` | `docs/development_progress.md`、`development_plan.md` |

40 条 API 路径及其请求、响应字段保持一致。四个同名模型的 OpenAPI 标识因 Python 模块迁移而增加包前缀，对应 `$ref` 已同步更新；如有外部 OpenAPI 代码生成工具，需要用新契约重新生成类型。显式固定 422 响应描述，避免 Python 版本差异影响契约比较。

旧环境中的自定义启动命令、IDE 配置、mock 字符串路径和导入语句应使用新包路径。安装和测试命令见项目根目录 README 与 `local_development.md`。
