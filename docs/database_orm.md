# SQLAlchemy ORM 与数据库迁移

本次使用 SQLAlchemy **2.1.10**，2026-12-21 从官方 PyPI 元数据核实为最新稳定版本，发布日期为 2026-12-04。版本固定在 `backend/pyproject.toml`，执行 `python scripts/setup_development.py` 即可安装。PyMySQL 继续作为 MySQL 驱动，业务代码使用 SQLAlchemy 实体和 Session。

## 代码入口

| 文件 | 职责 |
| --- | --- |
| `models/entities.py` | 原有 24 张业务表和 3 张辅助表的 ORM 映射、约束与索引 |
| `repositories/mysql_store.py` | 每进程连接池、Session、事务、连接回收 |
| `repositories/domain_store.py` | 业务查询、实体增删改及必要的行锁 |
| `repositories/feedback_store.py` | 课堂回执归档、唯一约束冲突处理 |
| `repositories/orm_helpers.py` | ORM 通用辅助函数、唯一插入和协调记录 |
| `repositories/schema.py` | 新库初始化、旧库迁移及版本登记 |
| `repositories/demo_seed.py` | 原有八名虚构学生的初始化数据 |
| `scripts/migrate_database.py` | 显式迁移入口 |

`models/api.py` 和服务中的 Pydantic 模型仍负责接口校验，`entities.py` 中的实体负责数据库映射。业务服务中的直接 SQL 已移至 ORM 仓储，初始化和示例导入也使用实体。

## 连接池与事务

`.env` 支持以下配置，已有环境文件可以不填写，代码会使用默认值：

```dotenv
MYSQL_POOL_SIZE=5
MYSQL_MAX_OVERFLOW=10
MYSQL_POOL_TIMEOUT=30
MYSQL_POOL_RECYCLE=1800
```

每个服务进程有自己的池，单进程最多使用 `POOL_SIZE + MAX_OVERFLOW` 个连接，多进程部署应乘以 worker 数量。池在需要时创建连接，借出前检测有效性，过期连接会重建。Session 关闭前执行提交或回滚，连接归还池时再次确保回滚清理。应用退出和删除测试库前释放相应连接池。

```python
with connect(database, write=True) as session:
    # 一个业务工作单元；仓储函数内部不 commit。
    ...
# 正常完成时 commit，异常时 rollback，随后归还连接。
```

每个请求/线程使用独立 Session，不能跨线程共享。读作用域不提交；ORM flush 和 DML 会拒绝只读作用域中的修改。隔离级别为 `READ COMMITTED`。多步骤业务的一致性由事务、目标行锁和唯一约束共同保证。大模型报告生成保持在写事务之外，归档前再次检查数据是否变化。

原先的数据库级 `GET_LOCK()` 已移除，不再依赖关闭物理连接释放锁。现在需要的行锁由 MySQL 在事务提交或回滚时自动释放：

| 操作 | 并发策略 |
| --- | --- |
| 学生编号分配 | `students.student_number BIGINT AUTO_INCREMENT`，无需查询最大编号或手动加锁 |
| 同一手机号报名查重 | 规范化手机号摘要索引；`enrollment_phones` 中只锁对应手机号；保留人工确认重复报名的能力 |
| 幂等请求 | 幂等键唯一约束，首次请求取得对应记录行锁；业务操作与响应保存同一事务提交，失败全部回滚 |
| 测评草稿合并、归档、习惯更新 | 锁定对应学生行，保证检查和合并读取的是最新数据 |
| 教学计划草稿和确认 | 对应学生行锁；每学生版本号唯一、草稿及当前确认计划各最多一份 |
| 试卷保存、审核及补救任务分派 | 对应学生行锁，保护原卷读取、重复任务判断、试卷与交卷状态同步 |
| 补救状态推进、承诺修改、现有会议纪要保存 | 对应任务、承诺或会议记录的行锁 |
| 考试属性修改、提醒规则修改 | 对应考试或规则行锁，批量规则按固定顺序加锁 |
| 新增考试、课堂回执、月报首次保存 | 数据库唯一约束；月报保留第一份成功提交的快照 |

学生相关多步骤修改采用学生行作为事务边界。同一学生的相关修改会等待，不同学生可并发；这是比锁整个数据库更小且容易维护的范围。新会议插入、回执插入和月报首次保存无需学生级排他锁。

用于新幂等键/新手机号的协调记录使用 SQLAlchemy MySQL 方言提供的 ORM upsert。重复键时获得排他锁，避免多个普通 INSERT 失败后同时升级共享锁造成死锁。业务代码没有拼接这类 SQL。

## 表结构与执行优化

- 学生内部主键改为自增数字，对外 `id` 保留唯一约束，原有 `S001` 等编号、外键、URL 和历史 JSON 不变。新增学生先通过 flush 获取自增值，再在同一事务内确定公开编号。回滚可能留下编号间隔，这是自增键的正常行为。
- 规范的旧编号 `S120` 会迁移为内部数字 120；非标准旧编号保留原文并分配独立内部数字。迁移后自增值超过全部已有编号。
- 学生增加 `phone_digest` 索引，由 ORM 实体事件随 profile 更新。报名查重按索引检索，避免读取全部学生。名字模糊搜索仍保留原有 Python 匹配语义。修改学生 profile 应使用实体属性赋值，以触发摘要同步。
- `learning_plans.active_status` 是生成列，以唯一索引限制每名学生最多一个草稿、一个当前确认计划；它替代旧功能索引。计划版本在学生行锁下按索引取最后版本再加一，确认时复用草稿版本，无需重复计算。每学生版本号不适合使用全表自增编号。
- 管理概览的考试记录总数改为数据库聚合，避免逐学生执行统计查询。考试成绩仍优先使用试卷分数，缺失时取交卷记录。
- 历史 JSON 文本和时间字段保留原有表示，以保证快照、报告及接口兼容；查询中的时间范围比较尽量直接使用列，避免对索引列执行截取。
- `idempotency_keys.response` 可暂为空，表示当前事务正在处理。该占位与业务结果在同一事务内提交或回滚。
- 新增 `schema_revisions` 标记完成的迁移；`seed_state` 协调重复初始化/示例导入。初始化已完成后不会因学生被清空而自动重新导入演示数据。

## 现有数据库升级

1. 停止 API 和其他写入程序，备份数据库。迁移账户需要 ALTER、INDEX、CREATE、TRIGGER 和读写权限。一次只运行一个迁移进程。
2. 在仓库根目录运行 `python scripts/setup_development.py` 安装当前依赖。
3. 确认 `backend/.env` 指向要升级的业务库。在 `backend` 目录执行：

```powershell
.\.venv\Scripts\python.exe -m student_learning_system.scripts.migrate_database
.\.venv\Scripts\python.exe -m student_learning_system.scripts.initialize_database
.\.venv\Scripts\python.exe -m uvicorn student_learning_system.main:app --host 127.0.0.1 --port 8000
```

安装后的等价迁移命令为 `migrate-learning-database`。新空库可以直接运行初始化命令；检测到旧版或未迁移完成的库时，初始化会提示显式迁移。

迁移不删除业务记录，不改写历史基线；原有外键继续引用唯一公开编号。执行前校验 profile，执行时按实际列和索引状态逐步升级，最后登记版本。重复运行已完成的迁移不会重复修改。

MySQL DDL 会隐式提交，整个迁移不是一个可整体回滚的事务。中途失败时保持应用停止，修复原因后重新运行，可从已完成步骤继续。没有提供破坏性自动降级；需要退回旧版时应停服务并从迁移前备份恢复。

## 保留的 SQL 例外

业务 CRUD、复杂成绩合并查询、初始数据和示例导入均通过 ORM 实体或 ORM 查询表达式完成。以下是数据库管理能力，不适合用业务 ORM CRUD 替代：

- `repositories/schema.py` 的 ALTER TABLE、索引迁移等 DDL。
- `resources/mysql_triggers.sql` 的两个基线保护触发器。数据库层禁止 UPDATE/DELETE/REPLACE，直接用数据库客户端也无法绕过应用约束修改基线。
- 测试创建/删除临时数据库的管理 DDL；迁移测试使用 `tests/fixtures/legacy_schema.sql` 重建旧库。
- 基线保护测试故意直接执行 SQL，验证绕过 ORM 时数据库仍拒绝修改。

表定义只维护在 ORM 元数据中，运行时不再读取一份独立手写建表文件。测试夹具保存的是升级前的旧表结构。

## 本次验证

2026-12-21 使用独立临时 MySQL 8.0.43 实例验证。Python 3.14 源码环境的业务回归和新增检查通过；Python 3.12.2 安装构建出的 wheel 后，完整 83 项检查通过，其中 78 项使用真实 MySQL，5 项可离线执行。检查包含并发报名/幂等请求/草稿合并/计划确认/纪要和补救去重/月报首次保存、连接复用、事务回滚、不同学生并行写入、旧库数据保留及迁移中断恢复。OpenAPI 契约、Ruff、格式检查、依赖检查及 sdist/wheel 构建均通过。

本次没有对配置中的业务库执行迁移，迁移验证使用测试夹具创建的独立旧库。
