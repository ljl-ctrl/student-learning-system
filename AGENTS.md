# AGENTS.md — 学情系统项目架构规范与 AI 开发约束

> **强制声明**：本文件是本仓库的唯一工程架构规范。任何 AI 编程助手（Gemini、OpenAI Codex CLI、Cursor、Antigravity 等）在阅读、拆分、新增或修改代码前，**必须先完整阅读并严格遵守本文件**。凡违反本规范的改动均视为验收不通过。

---

## 一、核心工程红线（所有 AI 严禁触碰）

1. **禁止“大泥球”文件**：
   - 后端单个 `.py` 文件原则上不超过 **350 行**（超过必须按职责拆分子模块）。
   - 前端单个 `.vue` 视图文件原则上不超过 **300 行**（样式抽入 `styles/`，逻辑抽入 `composables/`，子区块拆入 `components/`）。
2. **禁止提示词与 JSON 配置硬编码**：
   - 任何 System Prompt、User Prompt 模板、预设角色 JSON、话术规则 JSON、知识库切片、HTML 报告模板，**严禁以多行字符串或大字典形式硬编码在 `.py` / `.ts` / `.vue` 中**。
   - 必须全部外置到 `backend/src/student_learning_system/prompts/` 对应子目录，由统一加载器按路径 UTF-8 读取。
3. **禁止跨层越权调用**：
   - `routers/` 只做参数解析、权限校验和调用 `services/`，严禁写业务逻辑或直接操作数据库。
   - `services/` 和 `agents/` 严禁手写原生 SQL，所有数据库读写必须通过 `repositories/` 的 ORM 方法完成。
   - `repositories/` 只做纯数据读写，严禁调用大模型或引入外部业务编排。
4. **禁止将“纯结构拆分”与“改业务逻辑/修 Bug”混在同一步**：
   - 重构目录与拆分文件时，必须保持对外行为、API 契约和数据库表结构 100% 不变，验收全绿后再单独开启 Bug 修复或功能迭代。
5. **只读保护与安全红线**：
   - 严禁修改只读参考源码目录（如 `_ref/`、`学员运营工作台-源码包/`）以及 `backend/.env`。
   - 严禁硬编码任何 API Key、Token 或外部私有 SDK。
   - 所有包含中文的 `.py` / `.ts` / `.vue` / `.json` / `.md` 文件必须以 **纯 UTF-8（无 BOM）** 编码写入，严禁使用会产生编码乱码的命令行管道覆写。
6. **禁止“口头验收”**：
   - 每次修改必须真实执行本文件第六节规定的全部自动化检查命令（Lint、单测、类型检查、构建），全部通过后方可汇报完成。

---

## 二、后端架构规范（Python / FastAPI / ORM）

后端根目录：`backend/src/student_learning_system/`

### 2.1 标准目录树

```text
backend/src/student_learning_system/
├── main.py                         # 应用入口：仅做 FastAPI 初始化、中间件注册、挂载 routers（<= 120 行）
├── core/                           # 基础设施层
│   ├── config.py                   # 环境变量与配置加载
│   ├── database.py                 # 数据库引擎、Session、事务与迁移入口
│   ├── security.py                 # 登录态、角色与校区/租户数据权限校验
│   ├── exceptions.py               # 统一业务异常与错误码
│   └── prompt_loader.py            # 统一提示词/JSON 文件加载与缓存校验器
│
├── models/                         # 【数据库表 1:1 映射层】每张核心表（或强关联子表）独立文件
│   ├── __init__.py                 # 统一导出所有 ORM Model，确保迁移与元数据完整注册
│   ├── base.py                     # 公共 Base、时间戳、软删除/审计 Mixin
│   ├── user_campus.py              # 用户、角色、校区表
│   ├── student.py                  # 学生主档案表
│   ├── assessment.py               # 入学测评与谈单跟进表
│   ├── study_plan.py               # 教学计划与学习目标表
│   ├── class_summary.py            # 课堂总结与反馈表
│   ├── exam.py                     # 考试、试卷与错题分析表
│   ├── meeting.py                  # 家长会记录与双报告表
│   ├── renewal.py                  # 课时包、课消流水与续课管理表
│   ├── coach.py                    # AI 谈单教练会话与虚拟案例表（ai_coach_sessions / ai_coach_cases）
│   └── llm_log.py                  # 大模型调用日志与风控记录表
│
├── schemas/                        # 【接口入参/出参对象】与 models/ 一一对应（Pydantic）
│   ├── __init__.py
│   ├── common.py                   # 分页、通用响应、SSE 帧结构
│   ├── student.py
│   ├── assessment.py
│   ├── study_plan.py
│   ├── class_summary.py
│   ├── exam.py
│   ├── meeting.py
│   ├── renewal.py
│   ├── workbench.py
│   └── coach.py
│
├── repositories/                   # 【纯数据持久层】与 models/ 一一对应，仅做 ORM 读写
│   ├── __init__.py
│   ├── base_repo.py                # 通用分页、权限过滤与基础 CRUD
│   ├── student_repo.py
│   ├── assessment_repo.py
│   ├── study_plan_repo.py
│   ├── class_summary_repo.py
│   ├── exam_repo.py
│   ├── meeting_repo.py
│   ├── renewal_repo.py
│   └── coach_repo.py
│
├── routers/                        # 【HTTP & SSE 路由层】按业务域拆分，禁止堆入 main.py
│   ├── __init__.py                 # 统一注册所有 APIRouter
│   ├── workbench.py                # /api/v1/workbench/*
│   ├── students.py                 # /api/v1/students/*
│   ├── assessments.py              # /api/v1/students/{id}/assessments/*
│   ├── study_plans.py              # /api/v1/students/{id}/plans/*
│   ├── class_summaries.py          # /api/v1/students/{id}/class-summaries/*
│   ├── exams.py                    # /api/v1/students/{id}/exams/*
│   ├── meetings.py                 # /api/v1/students/{id}/meetings/*
│   ├── renewals.py                 # /api/v1/students/{id}/renewals/*
│   ├── coach.py                    # /api/v1/coach/*
│   └── operations.py               # /api/v1/operations/* & /api/v1/integrations/*
│
├── services/                       # 【常规业务编排层】跨表事务、状态流转、调用 agents
│   ├── workbench_service.py
│   ├── student_service.py
│   ├── exam_service.py
│   ├── meeting_service.py
│   ├── renewal_service.py
│   └── coach_service.py
│
├── agents/                         # 【AI Agent 独立目录】每个 Agent 一个独立文件夹，互不耦合
│   ├── _core/                      # 公共 AI 底座
│   │   ├── llm_gateway.py          # 统一同步/异步流式调用、脱敏、超时、重试、日志落库
│   │   ├── stream_protocol.py      # 统一 SSE 事件帧封装（delta / meta / done / error）
│   │   └── base_agent.py           # Agent 抽象基类与公共工具
│   ├── coach/                      # AI 谈单教练 Agent（问诊 / 录音分析 / 陪练 / 复盘）
│   │   ├── __init__.py
│   │   ├── agent.py                # 滑窗上下文、Prompt 组装与 5 种推理链路
│   │   ├── context_adapter.py      # 真实学生档案 <-> 虚拟角色标准上下文适配（严格只读）
│   │   └── kb_retriever.py         # 本地知识库与学习中心检索
│   ├── meeting_report/             # 家长会双报告生成 Agent
│   │   ├── __init__.py
│   │   ├── agent.py                # 家长版 & 教师内部版双报告生成编排
│   │   ├── context_builder.py      # 按时间周期聚合学生学习素材
│   │   └── html_renderer.py        # 报告 HTML 结构化渲染与校验
│   ├── exam_analyzer/              # 试卷与错题分析 Agent
│   │   ├── __init__.py
│   │   ├── agent.py
│   │   └── parser.py               # 结构化 JSON 解析与容错兜底
│   ├── class_summary/              # 课堂总结改写与考点提取 Agent
│   │   ├── __init__.py
│   │   └── agent.py
│   ├── study_plan/                 # 教学计划生成 Agent
│   │   ├── __init__.py
│   │   └── agent.py
│   └── student_summary/            # 学生整体学情摘要 Agent
│       ├── __init__.py
│       └── agent.py
│
└── prompts/                        # 【提示词与静态配置资产层】与 agents/ 一一对应
    ├── coach/                      # SYS_BASE.txt, SYS_CONSULT.txt, STYLE_TXT.json, HINTS.json 等
    ├── meeting_report/             # parent_report.txt, teacher_report.txt, report_template.html 等
    ├── exam_analyzer/              # paper_analysis.txt, rubric.json 等
    ├── class_summary/              # feedback_rewrite.txt 等
    ├── study_plan/                 # plan_draft.txt 等
    ├── student_summary/            # overview_summary.txt 等
    └── shared_kb/                  # 跨 Agent 共享只读资料库
        ├── coach_kb/               # 133 篇知识库切片 + _index.json
        ├── coach_learn/            # 顾问 12 课 + 管理 12 课
        └── reference_banks/        # 标准考点表 kp.json 等（按需挂载）
```

### 2.2 数据库表 ↔ 实体对象 1:1 对应铁律

1. **新增任何一张数据库表时，必须同步创建/对应以下 4 处文件**（命名保持同一领域词根）：
   - ORM 表模型：`models/<domain>.py`
   - 迁移脚本：按序号递增的 schema migration 文件
   - 接口数据对象：`schemas/<domain>.py`
   - 数据访问对象：`repositories/<domain>_repo.py`
2. **禁止把多张无关业务表堆在同一个 `entities.py` 里**。过渡期如需兼容历史 `from ...models.entities import ...` 导入，仅允许在 `models/entities.py` 中做极薄的 `re-export` 转发，严禁继续在其中新增表定义，待引用清理完毕后删除兼容层。
3. **契约同步**：凡修改 `routers/` 或 `schemas/`，必须同步重新导出 `backend/contracts/openapi.json`。

### 2.3 Agent 与 Prompt 规范

1. **一个业务 AI 能力 = 一个 `agents/<name>/` 文件夹 + 一个 `prompts/<name>/` 文件夹**。
2. **严禁篡改原版核心 Prompt**：从业务资产迁入的提示词（如 `prompts/coach/SYS_*.txt`）必须保持原文 0 删减，且在 `backend/tests/unit/` 中保留文件存在性与完整性校验测试。
3. **JSON 配置分离**：快捷问题列表、风格选项、虚拟角色预设、评分权重、模板结构等结构化数据一律存为独立 `.json` 文件（UTF-8），禁止写成 Python 大字典。
4. **LLM 调用收口**：所有 Agent 必须统一调用 `agents/_core/llm_gateway.py`，严禁在某个 Agent 内私自实例化 `httpx` / `openai` 客户端。

---

## 三、前端架构规范（Vue 3 + TypeScript + Vite）

前端根目录：`frontend/src/`

### 3.1 标准目录树

```text
frontend/src/
├── main.ts                         # 应用启动入口（挂载全局 styles/）
├── App.vue
├── router/                         # 路由按模块清晰声明
│   └── index.ts
│
├── styles/                         # 【纯 CSS 样式层】禁止在页面中堆积大段重复样式
│   ├── tokens.css                  # 全局 CSS 变量（色板、圆角、阴影、间距、字号）
│   ├── base.css                    # Reset、排版、滚动条、全局工具类
│   ├── layout.css                  # 侧边栏、顶栏、PageShell、双栏网格规范
│   ├── components.css              # 按钮、徽章、卡片、表格、抽屉、弹窗公共样式
│   └── modules/                    # 复杂业务模块的独立 CSS 文件
│       ├── workbench.css
│       ├── student-detail.css
│       ├── meeting.css
│       └── coach.css
│
├── types/                          # 【前端对象类型层】与后端 schemas/ & openapi.json 一一对应
│   ├── index.ts
│   ├── common.ts
│   ├── workbench.ts
│   ├── student.ts
│   ├── exam.ts
│   ├── class-summary.ts
│   ├── meeting.ts
│   ├── renewal.ts
│   └── coach.ts
│
├── api/                            # 【纯接口请求层】与后端 routers/ 一一对应
│   ├── client.ts                   # Axios/Fetch 实例、统一鉴权与错误处理
│   ├── stream.ts                   # 统一 SSE 流式读取器
│   ├── workbench.ts
│   ├── students.ts
│   ├── exams.ts
│   ├── classSummaries.ts
│   ├── meetings.ts
│   ├── renewals.ts
│   └── coach.ts
│
├── composables/                    # 【纯 JS/TS 业务逻辑层】抽离页面状态、请求与流式逻辑
│   ├── useStudentDetail.ts
│   ├── useMeetingReports.ts
│   ├── useExamAnalysis.ts
│   └── useCoachSession.ts
│
├── utils/                          # 纯函数工具（日期格式化、Markdown 安全渲染、状态映射）
│   ├── format.ts
│   ├── markdown.ts                 # 统一 DOMPurify 净化
│   └── statusMap.ts                # 统一学生/考勤/续课/情绪状态映射字典（严禁散落硬编码）
│
├── components/                     # 【组件层】按公共组件与业务域分目录
│   ├── common/                     # PageShell, PageHeader, SectionCard, AppTabs, AppButton, AppBadge, AppModal, AppDrawer, StatePanel
│   ├── layout/                     # AppShell.vue, Topbar.vue
│   ├── workbench/                  # 工作台子卡片组件
│   ├── student/                    # 学生档案概览、档案编辑、交接弹窗等
│   ├── meeting/                    # 家长会折叠横条、报告摘要子条、HTML 预览弹窗、精简总结表单
│   ├── exam/                       # 试卷上传、分析结果展示组件
│   └── coach/                      # 模式切换栏、问诊/录音面板、模拟陪练面板、会话侧边栏、知识库抽屉
│
└── views/                          # 【薄页面视图层】仅负责组合 composables 与 components（<= 300 行）
    ├── WorkbenchView.vue
    ├── StudentListView.vue
    ├── StudentDetailView.vue
    ├── OperationsView.vue
    ├── IntegrationsView.vue
    └── CoachView.vue
```

### 3.2 前端拆分铁律

1. **CSS / JS(TS) / 视图三分离**：
   - 全局视觉规范（颜色、字号、间距、卡片边框）统一写在 `styles/tokens.css` 与 `styles/base.css`，严禁在组件内写死大量不一致的色值。
   - 超过 80 行的模块专属样式抽入 `styles/modules/<domain>.css`，在组件中通过 `@import` 或 `<style src="@/styles/modules/xxx.css" scoped></style>` 引入。
   - 复杂交互状态、SSE 流式消费、表单校验与数据转换逻辑全部抽到 `composables/useXxx.ts`，视图组件 `.vue` 只保留模板绑定与极少量事件转发。
2. **严禁嵌套 iframe 拼凑主业务页**：所有主页面必须原生 Vue 3 实现并复用 `components/common/` 下的基础组件。
3. **状态字典唯一源**：学生生命周期状态（如咨询中/已测评/已成交/在读中/已结课/已流失）、续课档位、家长态度等枚举标签与颜色，必须统一定义在 `utils/statusMap.ts`，并与后端枚举严格对齐，严禁在多个页面各自写死字符串判断。
4. **独立静态页约束**：若未来新增不走 Vue 路由的独立落地页（如家长自助测评页、家长只读页），必须采用同名三件套分离（`xxx.html` + `xxx.css` + `xxx.js`），严禁将数千行样式和脚本内联到单个 HTML 中。

---

## 四、多 AI 协作分工规范

当项目采用「架构师 AI + 专职执行 AI」协作模式时（例如 Gemini + Codex）：

| 角色 | 职责范围 | 禁止越界项 |
| :--- | :--- | :--- |
| **总架构师 / 前端开发（如 Gemini）** | 1. 现状盘点、拆分方案与任务单编排；<br>2. 审核后端 PR 与 OpenAPI 契约；<br>3. 负责 `frontend/` 全量模块化拆分、UI 规范对齐与交互修复；<br>4. 全栈端到端健康体检与最终验收。 | 1. 不在未确认方案前直接大规模改写代码；<br>2. 前端严禁臆造后端未在 `openapi.json` 中声明的字段。 |
| **后端开发（如 Codex）** | 1. 负责 `backend/` 全量拆分（`models/`、`schemas/`、`repositories/`、`routers/`、`agents/`、`prompts/`）；<br>2. 数据库迁移与 ORM 一致性维护；<br>3. 导出最新 `backend/contracts/openapi.json`；<br>4. 编写并跑通全部后端单元测试与集成测试。 | 1. 不改动 `frontend/` 业务 UI；<br>2. 严禁截断或改写原版业务 Prompt；<br>3. 严禁绕过 `ruff` 和 `pytest` 提交代码。 |

---

## 五、标准改动与排障工作流（AI 每次干活必走）

### 5.1 新增功能 / 改造流程
1. **先读规范**：确认本次改动归属的后端模块（表/Schema/Repo/Router/Agent/Prompt）与前端模块（CSS/Types/API/Composable/Component/View）。
2. **先列文件清单**：动代码前先明确列出「新增 / 修改 / 移动 / 删除」的文件清单与接口契约变更。
3. **小步实现 + 契约对齐**：后端改完先导出 `openapi.json`，前端严格按契约类型实现。
4. **补齐测试**：新增或修复的每条逻辑必须补充对应的单元测试或回归测试。

### 5.2 重构与排障分离流程（重要）
1. **建立安全分支**：大重构前先切独立 Git 分支，确保随时可回滚。
2. **第一阶段：纯搬家，零改逻辑**：严格按第二、三节目录拆文件、理顺导入路径，每完成一个子层立刻跑一遍验收命令。
3. **第二阶段：全栈健康体检**：拆分完成且测试全绿后，逐项检查以下 6 类高频故障点，输出《问题诊断清单》：
   - **ORM 与数据库一致性**：迁移脚本、表字段、外键、唯一约束、历史重复脏数据（如同日重复记录）。
   - **前后端契约一致性**：对比 `openapi.json` 与 `frontend/src/api/`、`frontend/src/types/`，排查字段名不匹配、类型错位、空值崩溃、404/422/500 接口。
   - **状态口径一致性**：排查统计卡片数字与下方列表/状态筛选项不一致的问题（例如状态枚举未统一）。
   - **Agent 与 Prompt 完整性**：检查所有 Prompt/JSON 文件是否完整存在、解析器对非标准输出是否有容错、SSE 流式中断和报错是否能透传到前端。
   - **权限与数据隔离**：核查接口角色/校区过滤是否生效、只读预览是否误触发写库。
   - **前端控制台与构建健康**：检查零 TypeScript 报错、零控制台运行时异常、零样式错位/文字异常折行。
4. **第三阶段：逐项修复并补回归测试**：按「阻断级 Bug → 数据一致性 Bug → 交互与样式瑕疵」顺序逐个修复，每修一个补一个回归用例。

---

## 六、强制验收命令清单

每次提交或汇报完成前，必须真实运行以下命令并贴出结果摘要：

### 后端验收（`backend/`）
```bash
ruff check backend/src backend/tests
pytest backend/tests/unit
# 若存在集成测试：
pytest backend/tests
# 如有接口或 Schema 变更，必须同步导出契约：
# （按项目既有 OpenAPI 导出脚本更新 backend/contracts/openapi.json）
```

### 前端验收（`frontend/`）
```bash
npm.cmd run typecheck
npm.cmd run test
npm.cmd run build
```

### AI 交付汇报固定格式
每次任务完成后，AI 必须按以下 4 项精简汇报：
1. **变更清单**：新增 / 移动 / 修改 / 删除的文件路径。
2. **规范自检**：确认无超长单文件、无硬编码 Prompt/Key、表与对象 1:1 对齐、样式/逻辑已拆分。
3. **验收结果**：上述命令的实际执行结果（通过项数 / 失败项数）。
4. **遗留与风险**：如发现超出当前任务单范围的 Bug，记录在此，不擅自顺手魔改。
