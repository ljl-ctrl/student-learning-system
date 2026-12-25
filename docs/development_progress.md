# 开发进度总表（PROGRESS）

## 2026-12-21 · SQLAlchemy ORM、连接池与事务重构

- 使用当日核实的最新稳定版 SQLAlchemy 2.1.10，由 `pyproject.toml` 安装；业务、初始样例和完整案例的数据访问均改用 ORM。原有 24 张业务表在 `models/entities.py` 中建模，另增 3 张迁移/协调辅助表。
- 引入可配置连接池和独立 Session；移除数据库级 `GET_LOCK()`，按学生、会议、任务、幂等键和手机号控制必要的并发。异常自动回滚，连接归还池；首次月报由唯一约束保护。
- 学生采用数字自增主键，对外编号仍为 `S001` 等；增加手机号查重索引，优化考试统计和时间范围查询。计划版本按学生分配，并由约束限制当前计划和草稿数量。
- 增加可重复执行、可中断续迁的旧库迁移入口。迁移保留旧编号、外键和历史基线；数据库管理 DDL 和基线保护触发器是明确的 SQL 例外。说明见 [ORM 与数据库迁移](database_orm.md)。
- 在本机独立临时 MySQL 8.0.43 实例中验证：Python 3.14 源码环境的原有回归及新增专项检查通过；Python 3.12.2 从构建 wheel 安装后，完整 **83 项测试通过**（63 项原业务回归、15 项 ORM/并发/迁移检查、5 项离线检查）。API 契约保持一致；Ruff、格式检查、`pip check`、sdist 和 wheel 构建通过。
- `.env` 和模板已补充连接池配置。现有业务库尚未执行迁移，仍需填写本地 MySQL 凭据后按文档升级。本次测试使用独立数据目录和临时库，不依赖原 MySQL80 服务。

## 2026-12-21 · Python 包结构与命名重构

- 后端迁移至 `backend/src/student_learning_system`，公共 API 模型、服务、仓储、外部集成、样例和命令入口按职责分组；测试迁至 `backend/tests`，契约迁至 `backend/contracts`。
- 使用明确的变量、异常和测试名称，统一 Python 格式和包内绝对导入，更新配置与资源路径。40 条 API 路径和字段结构不变，四个 OpenAPI 模型标识及其引用随包路径更新。
- `pyproject.toml` 集中管理运行依赖、开发依赖、构建和检查规则；新增 `scripts/setup_development.py`，自动准备虚拟环境、依赖和本地配置模板。
- 本次按用户要求只进行不依赖数据库的验证：3 项包检查、5 项使用离线夹具的现有反馈回归用例通过；全部 63 项原业务用例可发现和导入。MySQL 集成回归尚未执行，下方历史验收结果不代表本次重构已通过数据库回归。
- 自动安装脚本、Ruff 检查、格式检查和 `pip check` 通过；sdist / wheel 构建成功。Python 3.14 源码可编辑安装及全新 Python 3.12 环境中的 wheel 安装均通过 3 项包检查，SQL 文件与迁移前逐字节一致。
- 安装方式及迁移对应关系见 [项目结构](project_structure.md) 与 [本地开发](local_development.md)。

## 当前版本 · 学生档案精简与 MySQL 迁移

以本节和当前接口契约为准。下方 F1–F5 表格与验收明细只记录当时的版本。

- 已取消档案问答、独立聊天、家长端只读预览、教师交接和结课归档，以及知识图谱、知识点标签、掌握状态管理与统计图表。未删除历史资料，原始记录与报告快照仍保存在原表。
- 学生档案按权限提供快速测评、课堂总结、试卷分析、生成家长会报告和续课方案。顾问谈单与教学计划保留在更多操作中。家长沟通记录可回看纪要及历史报告。
- 全部运行数据已迁入 MySQL 的 xueqing_f1 库，24 张表、71 条原始记录按主键和字段逐项核对。测试使用独立 MySQL 库，结束后自动清理测试库。
- 新增三名虚构学员 S009、S010、S011。每人包含入学基线、四项诊断材料、四次课堂总结、两场考试、两次家长沟通、家长会报告、十月月报和课包，续课材料按档案生成。月报和家长会报告会按日期读取多条课堂记录。
- 现有接口共 40 条路径。后端 63 项测试、前端 14 项测试及生产构建通过。浏览器使用隔离的演示数据验证了五项业务入口，试卷识别仍为模拟导入。

> 每完成一个子阶段立即更新。状态枚举：`待开始` / `后端中` / `前端中` / `已验收`。

| 子阶段 | 内容概要 | 状态 | 后端测试 | 前端构建/测试 | 更新时间 |
| --- | --- | --- | --- | --- | --- |
| F1（基线） | 待办工作台、学生档案、双轨课堂反馈 + AI 解析/降级 | 已验收 | `test_feedback.py` 16/16 OK | Vitest 9/9 OK | 2026-12-20 |
| F2-A | 入学建档、查重、四维测评基线快照、4份初始诊断摘要 | 已验收 | `test_demo`+`test_f2a` 22/22 OK | Build OK / Vitest 9/9 OK | 2026-12-20 |
| F2-B | 顾问谈单视图、个性化教学计划（版本历史/进度偏差） | 已验收 | `test_demo`+`f2a`+`f2b` 28/28 OK | Build OK / Vitest 9/9 OK | 2026-12-20 |
| F3-A | 标准知识点库、5维掌握矩阵、4次核心考试日历与提醒 | 已验收 | 32/32 OK | Build OK / Vitest 9/9 OK | 2026-12-20 |
| F3-B | 试卷导入、8类失分证据链三栏复盘、3份受众报告、错题复测闭环 | 已验收 | 38/38 OK | Build OK / Vitest 9/9 OK | 2026-12-20 |
| F4 | AI家长会助手、承诺待办、成长月报、预计周数智能续课/拓科 | 已验收 | 46/46 OK | Build OK / Vitest 9/9 OK | 2026-12-20 |
| F5 | 6角色后端权限/校区隔离、运营风控、AI档案问答、交接/结课/集成页 | 已验收 | 55/55 OK | Build OK / Vitest 9/9 OK | 2026-12-20 |

## 一、F1 基线记录

- **后端 Python**：`backend/.venv/Scripts/python.exe`（Python 3.12.13，FastAPI 0.168.3，Pydantic 2.14.4，无 pytest，统一用 stdlib `unittest`）
- **现有接口（9 个路径）**：`/api/v1/me`, `/tasks`, `/students`, `/students/{student_id}`, `/students/{student_id}/timeline`, `/lessons/{lesson_id}`, `/knowledge-points`, `/ai/feedback/parse`, `/lessons/{lesson_id}/students/{student_id}/feedback`
- **现有前端路由**：`/workbench`, `/students`, `/students/:id`, `/lessons/:lessonId/feedback/:studentId`
- **Git 状态**。仓库位于工作区根目录，默认分支为 `main`。本地运行配置及数据库备份不纳入版本管理。

## 二、子阶段详细变更记录

### F2-A（已验收）
- 新增/变更 API：`GET /students/check-duplicate`, `POST /students`, `GET /students/{id}/assessments`, `PUT /students/{id}/assessments/draft`, `POST /students/{id}/assessments/generate-reports`, `POST /students/{id}/assessments/archive`, `GET /students/{id}/baseline`, `PATCH /students/{id}/habits`（OpenAPI 共 16 条路径）
- 新增前端路由：`/students/new`, `/students/:id/assessments`（`StudentsListView` / `StudentDetailView` 增加建档与测评入口及状态/基线标签）
- 测试情况：后端 `test_feedback.py` + `test_enrollment.py` 22/22 通过；前端 `vue-tsc --noEmit && vite build` 通过、Vitest 9/9 通过
- 已知待确认项：无（AI 诊断报告未配置 Key 或超时自动走 `mock_fallback`）

### F2-B（已验收）
- 新增/变更 API：`GET/PUT /students/{id}/consultation`, `GET /students/{id}/plan`, `POST /students/{id}/plan/generate-draft`, `PUT /students/{id}/plan/draft`, `POST /students/{id}/plan/confirm`（OpenAPI 共 21 条路径；`Role` 扩展含 `consultant`）
- 新增前端路由：`/students/:id/consultation`, `/students/:id/plan`（顶栏身份切换新增「顾问」，`StudentDetailView` 增加入口）
- 测试情况：后端 28/28 通过；前端 `vue-tsc --noEmit && vite build` 通过、Vitest 9/9 通过
- 已知待确认项：无

### F3-A（已验收）
- 新增/变更 API：`GET/POST /catalog/knowledge-points`, `GET /students/{id}/mastery`, `GET /students/{id}/mastery/{kp_code}/history`, `GET/POST /exams`, `PATCH /exams/{exam_id}`, `PUT /exams/reminder-rules`, `PUT /exams/{exam_id}/submissions/{student_id}/{subject}`, `GET /students/{id}/exam-reminders`（OpenAPI 共 29 条路径）
- 新增前端路由：`/exams`（及 `StudentDetailView` 内考试提醒条与 5 维掌握矩阵 + 轨迹抽屉；`WorkbenchView` 增加提醒条）
- 测试情况：后端 32/32 通过；前端 `vue-tsc --noEmit && vite build` 通过、Vitest 9/9 通过
- 已知待确认项：无

### F3-B（已验收）
- 新增/变更 API：`GET /students/{id}/exams/{exam_id}`, `POST .../import`, `PUT .../questions`, `POST .../approve-parent-report`, `POST .../remediations`, `PATCH /remediations/{remediation_id}`（OpenAPI 共 35 条路径）
- 新增前端路由：`/students/:id/exams/:examId`（三栏复盘、`<1024px` 切换「题目 / 证据 / 处理」、3 份独立受众报告应用内预览与打印、3/7/14 天复测闭环）
- 测试情况：后端 38/38 通过；前端 `vue-tsc --noEmit && vite build` 通过、Vitest 9/9 通过
- 已知待确认项：试卷导入当前走 `mock_fallback` 模拟 OCR 并支持人工增改

### F4（已验收）
- 新增/变更 API：`GET /students/{id}/meetings`, `POST .../briefing`, `POST .../notes`, `PATCH /promises/{id}`, `GET /students/{id}/monthly-report`, `GET /renewals`, `GET /renewals/{id}/materials`（OpenAPI 共 42 条路径）
- 新增前端路由：`/students/:id/meetings`, `/renewals`（侧栏新增「续课与拓科」，`StudentDetailView` 增加入口）
- 测试情况：后端 46/46 通过；前端 `vue-tsc --noEmit && vite build` 通过、Vitest 9/9 通过
- 已知待确认项：无（会前简报与纪要提取无 Key 时走 `mock_fallback`）

### F5（已验收）
- 新增/变更 API：`GET /management/overview`, `GET /students/{id}/handovers`, `POST /students/{id}/handover`, `GET /students/{id}/closure`, `POST /students/{id}/close`, `POST /students/{id}/reopen`, `POST /students/{id}/ai-qa`, `GET /students/{id}/parent-readonly`, `GET /integrations/status`（OpenAPI 共 51 条路径；完整 6 角色与 `campus_manager` 校区隔离）
- 新增前端路由：`/management`, `/integrations`（及 `StudentDetailView` 内 `StudentOpsDrawers`：AI 档案问答、教师交接报告、结课/复学归档、脱敏家长端只读预览；顶栏升级为 6 类模拟身份切换）
- 测试情况：后端全量 55/55 通过；前端 `vue-tsc --noEmit && vite build` 通过、Vitest 9/9 通过
- 已知待确认项：试卷 OCR、语音转写、财务导出/对账与数据导入为 `mock_fallback` / 占位状态

### 全量审计与加固改进（已验收）
- **后端修复（Codex 任务 `20261220-222359-8f70ad`）**：
  - 安全与隔离：封堵 `consultant` 经 `ai-qa` / `exams/{id}` / `mastery/{kp}/history` / `GET /exams` 越权读取课堂原话与内部纪要；`check-duplicate` 按校区隔离、手机号归一化（兼容 `+86`/空格/短横线）、教师端隐藏手机号并收紧单字模糊查询；`detail().packages` 对 `owner`/`campus_manager` 同源开放；`GET /tasks` 按校区隔离；`generate-reports` 拦截 `consultant`；修正 `consultation` 提示文案与 `GET /students` 多字段检索。
  - 模拟时钟与可靠性：新增统一 `demo_now()`（锚定 `DAY='2026-11-16'`，消除与系统真实日期错位导致的基线/计划/复测异常）；早期文件库并发方案已由当前 MySQL 事务及写入锁替代；补齐 10 个变更类 POST 的可选 `Idempotency-Key` 幂等保护与同题未闭环错题查重。
  - 业务连贯性：导入/核分/审核家长版同步更新 `exam_submissions` 状态；未核分题目拦截补救分派并标记 `pending_score`；空 `approved_items` 禁审；复测达 `mastered` 回写独立检测记录；强化免责话术局部脱敏；`PromisePatch` 支持补齐 `owner`/`due_on`；修复 `'大后天'`/`'本周一'` 解析与未四舍五入分级；月报支持 `?persist=false`；结课/复学禁重复结课并写入时间轴（`closure`/`reopen`），无基线复学恢复为 `pending_assessment`；多科教学计划接入 `knowledge_catalog` 并合并 `student_kp_history` 进度；管理 KPI 新增 `attendance_rate` / `homework_completion_rate` 与 `non_renewal_reasons`，缺卷检查覆盖全部考试类型。
  - 测试与契约：新增 `test_regressions.py`（9 条），全量 **64/64 通过**（`10.893s`），`contracts/openapi.json` 51 条路径与实时 schema 一致（UTF-8 无 BOM）。
- **前端改进（`frontend/src/`）**：
  - 核心 Bug 修复：消除 `StudentDetailView`/`StudentOpsDrawers`/`StudentMasteryMatrix`/`StudentAssessmentsView`/`StudentConsultationView`/`StudentPlanView`/`StudentExamReviewView`/`StudentMeetingsView` 跨学生切换状态残留与竞态；修复 `StudentAssessmentsView` 多学科 `subject_ability` 覆盖 bug；修复 `ExamsView` 硬编码 `'S001'` 与丢失 `?subject=`；修复 `StudentExamReviewView` 增题重复题号与左栏不可见（改为实时渲染 `editDraft` + `待保存` 标识）；修复 `LessonFeedbackView` 切换课次标题残留；修复 `ManagementView` / `RenewalsView` / `IntegrationsView` 无权限仍发 403 请求与 `session.switchRole` 失败回滚。
  - 交互与打印：新增 `sourceLinks.ts`（统一解析 6 处证据穿透跳转）与 `permissions.ts`（集中 6 角色权限）；全局补齐 `Ctrl+K / Cmd+K` 快捷搜学生；新增脱离固定抽屉的续课四份材料与教学交接报告专用打印层、`AppToastHost` 打印隐藏、`print-header` 文档头及 `overflow-x: clip` 修复 sticky；补齐 `StudentPlanView` 多科与历史版本阶段预览、`ExamsView` 调整考试节点弹窗、`StudentExamReviewView` 完整题型/过程错误/变式备注编辑与 `1200px` 断点、`StudentMeetingsView` 承诺负责人/截止日行内补齐与 `session.today` 动态默认日期、`ManagementView` 多校区点击下钻与出勤/作业率/未解决考点统计展示。
  - 视觉与规范：清理页面内开发者术语（`mock_fallback`、`about:blank`、`@media print`、`` `.env` ``）；补齐手机端 `≥44px` 热区与吸底操作栏、键盘可访问性与焦点恢复、`scrollBehavior`、`allKnownGrades`；新增 `sourceLinks.spec.ts`（7 条）。构建 `vue-tsc --noEmit && vite build` 通过，Vitest **16/16 通过**，CSS 零硬编码色值与未定义变量。
- **实时预览复检（隔离环境 `5181/8011`）**：桌面 `1440×900` 与手机 `390×844` 全 10 项核心流程通过（零控制台错误、零 404/意外 403、零横向滚动条），顺带修复了证据卡片日期折行与手机端顶栏角色下拉文字偏上两处细节。
- **遗留提示**：工作区 `8000` / `5173` 端口仍挂着 `20:55` 启动的旧版 F1 服务进程（未擅自终止），需用户重启后才会加载最新 F1–F5 与本次改进。
