# 软件工程课程大作业总览与分工说明（Anki Auto）

> Status: active
> Owner: course project team
> Last reviewed: 2026-12-12
> Supersedes: none
> Related: `docs/README.md`, `docs/specs/se-01-project-phases-v0-1.md`, `docs/specs/se-02-system-architecture-v0-1.md`, `docs/specs/se-03-use-case-model-v0-1.md`, `docs/specs/se-04-object-model-v0-1.md`, `docs/specs/se-05-behavior-model-v0-1.md`

---

## 1. 项目定位与课程要求对齐

**Anki Auto（简称 AA）** 是一个面向英语词汇深度学习场景的桌面应用与命令行工具：将欧路词典生词本导出的词汇数据（四六级/考研真题 CSV、柯林斯双解 CSV 或纯单词表），经过确定性去重、候选例句分配、大模型（LLM）语义选义、人工审核门控、HTML 高亮制卡与硬校验后，生成可直接导入 Anki 桌面端的记忆卡片，并支持在确认导入后幂等更新个人历史词表（`master.csv`）。

本项目严格对齐软件工程课程大作业的四项核心要求：

| 课程要求 | 本项目对应落地 |
|---|---|
| **1. 面向对象设计（鼓励实现）** | 采用“领域实体 + 仓储（Repository）+ 策略（Policy）+ 适配器（Adapter）+ 建造者（Builder）+ 外观/编排服务（Service）”的面向对象分层设计；核心类实现位于 `src/anki_auto/`。 |
| **2. 2–4 人团队协作与组内打分** | 明确划分项目经理（小组长）、需求与建模负责人、核心 OOP 开发与测试负责人、界面与验收负责人 4 类角色（支持 2–4 人弹性合并），并区分“既有原型”与“本次课程增量贡献”。 |
| **3. 完整五项建模文档** | 沉淀为 `se-01` 至 `se-05` 五份规范建模文档，覆盖**阶段划分、总体架构、用例模型、对象模型、行为模型**，且以同一个端到端业务场景贯穿全部图表。 |
| **4. 编程验证** | 使用 `pytest` 自动化测试套件、`ruff` 静态检查与 Tkinter 桌面端全流程验证脚本进行程序级验证。 |

---

## 2. 贯穿全文的统一核心业务场景

为保证五项建模文档在语义与边界上严格一致，所有模型均以以下核心主线为基准场景：

> **场景主线**：`导入双 CSV 词表 → 生成草稿并进入待审核（review_pending）→ 人工在审核窗口批准或修改卡片 → 恢复批次执行词卡构建与硬校验并导出 Anki 文本 → 手动导入 Anki 后显式合并主词表（merge）`。

---

## 3. 原型基础与本次课程新增贡献边界

答辩与评分时需清晰区分组员提供的原始原型与课程小组在本次大作业中完成的新增工程贡献：

| 演化阶段 | 提交 / 基线 | 核心内容与归属 |
|---|---|---|
| **既有原型基线** | `a6eaa14`（组员提供） | 具备欧路 CSV 解析、本地 SQLite 词典语料库（含自研 MDX 2.x 读取器）、生词本、候选例句过滤与覆盖分配、逐词大模型草稿、人工审核规则、去重、制卡校验、Anki 文本导出、20+ CLI 命令及基础 Tkinter 演示窗口（当时遇待审核需回终端继续）。 |
| **桌面工作流闭环** | `7e6bf8b` | 主窗口直接调用后端编排服务，打通“导入 → 打开审核窗口 → 审完继续生成 → 重启后恢复批次”完整桌面闭环，补充桌面端集成测试。 |
| **桌面视觉与审核预览改版** | `f7b0ea8` | 引入统一样式模块 `desktop_style.py`，重构主窗口与审核窗口布局，加入四阶段进度条、卡片正反面预览、生词词形高亮与中文审核原因说明。 |
| **本次 OOP 对齐与五项建模** | 本地课程交付分支 | ① 在 `card_builder.py`、`validators.py`、`deferred.py`、`notebook.py`、`review.py`、`services/exports.py`、`services/weekly.py`、`corpus/service.py` 中补齐并对齐 `CardBuilder`、`BatchValidator`、`DeferredQueueRepository`、`NotebookRepository`、`ReviewGatePolicy`、`ReviewService`、`ExportService`、`WeeklyPipelineService`、`CorpusService` 等面向对象核心类，并接入 `gui.py` / `review_gui.py`；② 新增 `tests/test_oop_architecture.py` 专项测试；③ 编写完整的五项课程建模文档 `se-01` ~ `se-05`。 |

---

## 4. 团队组织形式、分工建议与组内打分维度（2–4 人）

### 4.1 角色分工表（以 4 人标准配置为例；2–3 人时由组员兼任）

| 角色 | 建议人数 | 核心职责 | 对应产出物 |
|---|---|---|---|
| **项目经理（小组长）** | 1 人 | 统筹里程碑排期、把控需求范围与公私数据规范、组织评审与答辩演示、负责组内工作量核定与打分。 | `se-00`、`se-01` 阶段划分、答辩 PPT 与演示验收 |
| **系统分析师 & 建模师** | 1 人 | 梳理业务主线与外部边界、编写总体架构、用例模型、行为模型（顺序图/活动图/状态图）并保持图表一致性。 | `se-02`、`se-03`、`se-05` |
| **面向对象核心开发与测试工程师** | 1 人 | 负责核心业务领域模型与服务类设计实现（`CardBuilder`、`ReviewService`、`WeeklyPipelineService`、`CorpusService` 等）、OOP 类图梳理与自动化测试验证。 | `src/anki_auto/`、`se-04`、`tests/test_oop_architecture.py` |
| **交互界面与集成验证工程师** | 1 人 | 负责桌面 UI 工作流整合与交互优化（`gui.py`、`review_gui.py`）、演示数据包构造、端到端测试与真实 API/Anki 导入验收。 | `gui.py`、`review_gui.py`、演示环境与验证记录 |

> **若为 2 人或 3 人小组**：
> - **3 人小组**：项目经理兼任“系统分析师 & 建模师”或“交互界面与验证”。
> - **2 人小组**：1 人（小组长）负责“阶段规划 + 用例/架构/行为建模 + 端到端演示验收”；另 1 人负责“OOP 设计与代码实现 + 对象建模 + 单元测试”。

### 4.2 小组长组内打分参考维度（总分 100 分制）

1. **交付完整性与质量（40 分）**：负责模块的文档清晰度、代码规范度（通过 `ruff` 检查）、与整体架构/模型的一致性。
2. **技术贡献与复杂度（30 分）**：是否解决了真实工程难点（如 OOP 解耦、审核门控、跨批次去重、桌面异步回调、测试覆盖）。
3. **验证与可复现性（15 分）**：新增/修改的功能是否有可运行的单元测试或端到端验证证据。
4. **团队协作与进度履约（15 分）**：按阶段准出节点按时交付、接口对接顺畅、积极参与互审与联调。

---

## 5. 五项建模文档导航与“模型 ↔ 代码 ↔ 测试”追溯矩阵

| 建模文档 | 涵盖模型内容 | 对齐的核心代码模块 | 对应验证测试 |
|---|---|---|---|
| [阶段划分](file:///F:/AI%E7%94%9F%E6%88%90%E6%96%87%E4%BB%B6/Anki%20Auto%20%E8%AF%BE%E7%A8%8B%E9%A1%B9%E7%9B%AE/anki-auto-public/docs/specs/se-01-project-phases-v0-1.md) | 迭代增量阶段、准入/准出标准、风险与分工 | `CHANGELOG.md`、`docs/decisions.md` | 全流程回归测试 |
| [总体架构](file:///F:/AI%E7%94%9F%E6%88%90%E6%96%87%E4%BB%B6/Anki%20Auto%20%E8%AF%BE%E7%A8%8B%E9%A1%B9%E7%9B%AE/anki-auto-public/docs/specs/se-02-system-architecture-v0-1.md) | 四层逻辑架构、词库子系统、公私分离部署视图 | `config.py`、`api/models.py`、`services/`、`corpus/` | `test_config.py`、`test_cli_entry.py` |
| [用例模型](file:///F:/AI%E7%94%9F%E6%88%90%E6%96%87%E4%BB%B6/Anki%20Auto%20%E8%AF%BE%E7%A8%8B%E9%A1%B9%E7%9B%AE/anki-auto-public/docs/specs/se-03-use-case-model-v0-1.md) | 参与者、用例图、UC-01~UC-09 清单与详细规约 | `cli/parser.py`、`gui.py`、`review_gui.py` | `test_auto.py`、`test_words.py`、`test_notebook_process.py` |
| [对象模型](file:///F:/AI%E7%94%9F%E6%88%90%E6%96%87%E4%BB%B6/Anki%20Auto%20%E8%AF%BE%E7%A8%8B%E9%A1%B9%E7%9B%AE/anki-auto-public/docs/specs/se-04-object-model-v0-1.md) | 领域实体类图、核心服务/仓储/适配器类图、设计模式 | `models.py`、`card_builder.py`、`validators.py`、`review.py`、`deferred.py`、`notebook.py`、`llm_client.py`、`corpus/` | `test_oop_architecture.py`、`test_models.py` |
| [行为模型](file:///F:/AI%E7%94%9F%E6%88%90%E6%88%90%E6%96%87%E4%BB%B6/Anki%20Auto%20%E8%AF%BE%E7%A8%8B%E9%A1%B9%E7%9B%AE/anki-auto-public/docs/specs/se-05-behavior-model-v0-1.md) | 顺序图、活动图、批次/审核/生词本/延后状态机 | `services/weekly.py`、`review.py`、`planner.py`、`notebook.py`、`deferred.py` | `test_pipeline.py`、`test_review.py`、`test_deferred.py` |
