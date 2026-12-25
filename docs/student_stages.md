# 学生阶段修改与验收

## 状态与操作

学生表的 `status` 是唯一持久化的当前阶段。列表和详情的 `stage`、旧接口返回的 `status` 和谈单视图的 `enrollment_status` 都由该字段生成。已成交、在读和已结课是可独立选择的阶段。历史谈单状态只用于兼容读取。续课预警、考试状态、教学计划和待办不修改学生阶段。

详情顶部和档案列表使用统一的七个阶段，可从任一阶段切换到其他阶段：

| 阶段 | 存储值 | 操作 |
| --- | --- | --- |
| 咨询中 | consulting | 新建档案或选择此阶段 |
| 已测评 | assessed | 可从任一阶段选择 |
| 体验课中 | trial | 可从任一阶段选择 |
| 已成交 | enrolled | 可从任一阶段选择，首次成交仍确认入学基线。可交接同校区班主任或管理人员 |
| 在读中 | studying | 可从任一阶段选择 |
| 已结课 | completed | 可从任一阶段选择 |
| 已流失 | lost | 可从任一阶段选择，保留学号和历史记录 |

历史值 `planned` 兼容读取并展示为 `studying`，数据库迁移会同步更新该状态。它不作为新阶段选项。

首次归档的四维入学快照保持只读。如果成交时还没有快照，使用最早的诊断输入和现有入学资料。尚无测评时保留缺项，后续诊断单独存档。入学成绩对比只读已锁定的入学资料。

原程序的 `stageAt`、`next` 对应现有档案 JSON 的 `stage_at`、`next_followup_date`。缺少进入时间的演示数据按建档时间补齐。开放跟进阶段自动跟进默认次日，保留已人工安排的当天或未来日期。成交、在读、结课和流失阶段停止招生催办。按项目演示日期计算天数。

## 验收

- 只读参考工作区已解压的原程序 HTML 与 SQL。学生阶段兼容迁移版本为 `0016_student_lifecycle_stages`，调整学生状态检查约束，无新增表。演示库 11 条档案均已统一，原有快照和结课资料保留。
- 119 项后端测试通过，集成测试采用随机命名的独立 MySQL 测试库。15 项前端测试、类型检查、生产构建与 Ruff 检查通过。
- 浏览器验证列表、刷新、返回筛选、四个一级分区和阶段下拉框。实际重启后逐项核对分类计数，全部范围 11 人，演示校区 7 人。
- 系统仍使用原项目的模拟身份和演示日期。测试覆盖本地报告回退路径，未验证真实外部模型服务。

## 本次涉及文件

下列文件包含在原有未提交成果上继续修改的文件。

### 列表、档案和其他学生状态展示

- [`frontend/src/views/StudentsListView.vue`](../frontend/src/views/StudentsListView.vue)
- [`frontend/src/views/StudentDetailView.vue`](../frontend/src/views/StudentDetailView.vue)
- [`frontend/src/views/StudentNewView.vue`](../frontend/src/views/StudentNewView.vue)
- [`frontend/src/views/StudentAssessmentsView.vue`](../frontend/src/views/StudentAssessmentsView.vue)
- [`frontend/src/views/ManagementView.vue`](../frontend/src/views/ManagementView.vue)
- [`frontend/src/views/WorkbenchView.vue`](../frontend/src/views/WorkbenchView.vue)

### 下拉框、交接与编辑权限

- [`frontend/src/components/student/StudentStageSelect.vue`](../frontend/src/components/student/StudentStageSelect.vue)
- [`frontend/src/components/student/StudentEditProfileDrawer.vue`](../frontend/src/components/student/StudentEditProfileDrawer.vue)

### 前端接口、筛选与导航

- [`frontend/src/api/client.ts`](../frontend/src/api/client.ts)
- [`frontend/src/types/api.ts`](../frontend/src/types/api.ts)
- [`frontend/src/stores/appData.ts`](../frontend/src/stores/appData.ts)
- [`frontend/src/utils/labels.ts`](../frontend/src/utils/labels.ts)
- [`frontend/src/utils/studentFilters.ts`](../frontend/src/utils/studentFilters.ts)
- [`frontend/src/router/index.ts`](../frontend/src/router/index.ts)

### 业务接口、领域模型与数据库迁移

- [`backend/src/student_learning_system/main.py`](../backend/src/student_learning_system/main.py)
- [`backend/src/student_learning_system/models/student_stage.py`](../backend/src/student_learning_system/models/student_stage.py)
- [`backend/src/student_learning_system/models/api.py`](../backend/src/student_learning_system/models/api.py)
- [`backend/src/student_learning_system/models/entities.py`](../backend/src/student_learning_system/models/entities.py)
- [`backend/src/student_learning_system/repositories/domain_store.py`](../backend/src/student_learning_system/repositories/domain_store.py)
- [`backend/src/student_learning_system/repositories/schema.py`](../backend/src/student_learning_system/repositories/schema.py)
- [`backend/src/student_learning_system/repositories/demo_seed.py`](../backend/src/student_learning_system/repositories/demo_seed.py)
- [`backend/src/student_learning_system/scripts/seed_examples.py`](../backend/src/student_learning_system/scripts/seed_examples.py)

### 学员列表、招生、教学与提醒

- [`backend/src/student_learning_system/services/student_list_service.py`](../backend/src/student_learning_system/services/student_list_service.py)
- [`backend/src/student_learning_system/services/assessment_service.py`](../backend/src/student_learning_system/services/assessment_service.py)
- [`backend/src/student_learning_system/services/plan_service.py`](../backend/src/student_learning_system/services/plan_service.py)
- [`backend/src/student_learning_system/services/diagnostic_service.py`](../backend/src/student_learning_system/services/diagnostic_service.py)
- [`backend/src/student_learning_system/services/paper_analysis_service.py`](../backend/src/student_learning_system/services/paper_analysis_service.py)
- [`backend/src/student_learning_system/services/catalog_exam_service.py`](../backend/src/student_learning_system/services/catalog_exam_service.py)
- [`backend/src/student_learning_system/services/meeting_renewal_service.py`](../backend/src/student_learning_system/services/meeting_renewal_service.py)
- [`backend/src/student_learning_system/services/profile_phase_c_service.py`](../backend/src/student_learning_system/services/profile_phase_c_service.py)
- [`backend/src/student_learning_system/services/operations_service.py`](../backend/src/student_learning_system/services/operations_service.py)

### 接口契约

- [`backend/contracts/openapi.json`](../backend/contracts/openapi.json)

### 后端回归测试

- [`backend/tests/integration/test_student_stages.py`](../backend/tests/integration/test_student_stages.py)
- [`backend/tests/integration/test_student_list_filters.py`](../backend/tests/integration/test_student_list_filters.py)
- [`backend/tests/integration/test_enrollment.py`](../backend/tests/integration/test_enrollment.py)
- [`backend/tests/integration/test_diagnostic_phase_a.py`](../backend/tests/integration/test_diagnostic_phase_a.py)
- [`backend/tests/integration/test_orm_storage.py`](../backend/tests/integration/test_orm_storage.py)
- [`backend/tests/integration/test_regressions.py`](../backend/tests/integration/test_regressions.py)
- [`backend/tests/integration/test_feedback.py`](../backend/tests/integration/test_feedback.py)

### 前端回归测试

- [`frontend/src/components/__tests__/StudentDetail.spec.ts`](../frontend/src/components/__tests__/StudentDetail.spec.ts)
- [`frontend/src/components/__tests__/StudentsList.spec.ts`](../frontend/src/components/__tests__/StudentsList.spec.ts)
