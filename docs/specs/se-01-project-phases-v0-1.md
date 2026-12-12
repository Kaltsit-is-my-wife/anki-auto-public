# （一）阶段划分文档（Anki Auto）

> Status: active
> Owner: course project team
> Last reviewed: 2026-12-12
> Supersedes: none
> Related: `docs/specs/se-00-course-overview-v0-1.md`, `docs/specs/project-plan-v0-1.md`, `CHANGELOG.md`

---

## 1. 生命周期模型选择

本项目采用 **“核心确定性优先 + 迭代增量演化（Iterative & Incremental）”** 的软件生命周期模型。

选择依据：
1. **高确定性规则先行**：Anki 制卡对格式、跨批次去重、生词词形高亮有刚性约束，必须在引入大模型（LLM）前先固化确定性规则引擎（P0），避免“模型幻觉污染词库”。
2. **风险渐进隔离**：大模型接口存在网络超时、置信度波动、例句语境偏差等问题，因此将 LLM 接入拆分为 P1a（离线验证/全自动）→ P1b（人工审核门控）→ P1c（清晰度评估与兜底卡），逐步把不确定性收口。
3. **存储与界面解耦演化**：先稳定 CLI 与服务契约，再增量扩展本地词库（M1–M4）、面向对象重构与桌面 GUI 工作流（P2），每次迭代都保持端到端可测试、可交付。

---

## 2. 项目演化总览图

```mermaid
flowchart LR
    S1["阶段 1：需求梳理与确定性规则基线 (P0)"] --> S2["阶段 2：LLM 语义决策与人工审核门控 (P1)"]
    S2 --> S3["阶段 3：本地词典语料库与生词本扩展 (M1-M4)"]
    S3 --> S4["阶段 4：面向对象对齐与桌面工作流闭环 (P2)"]
    S4 --> S5["阶段 5：真机端到端验收与课程交付 (Final)"]
```

---

## 3. 各阶段详细划分、交付物与验收标准

### 阶段 1：需求分析与确定性规则基线（P0）
- **阶段目标**：明确“欧路词表 → Anki 制卡”的业务规则与数据契约，搭建不依赖大模型的离线可验证骨架。
- **准入条件**：明确欧路四六级/柯林斯 CSV 导出格式、Anki Tab+HTML 导入规范及跨批次去重需求。
- **核心活动**：
  1. 制定工程规则手册（`workflow-llm-handbook-v0-1.md`）与统一模型（`models.py`）。
  2. 实现输入探查（`inspect`）、计划与跨批次去重（`plan` / `dedup`）、候选例句筛选与覆盖感知分配（`candidates` / `planner`）。
  3. 实现截断、词形高亮、中文引号规范化、Anki 文本生成（`card_builder.py`）与硬校验（`validators.py`）。
  4. 建立 `accepted.json` 为唯一事实来源、先导出后显式更新 `master.csv` 的规范。
- **核心交付物**：确定性核心流水线模块、`data/quality/skip_examples.json`、首批回归单元测试。
- **准出验收标准（DoD）**：给定已准备好的 `accepted.json`，能稳定构建出 100% 通过 `BatchValidator` 硬校验且 SHA-256 可复现的 Anki 文本。

### 阶段 2：LLM 语义决策与人工审核门控（P1a / P1b / P1c）
- **阶段目标**：引入大模型进行“先定词义、再选例句”的语义判断，并通过人工审核门控拦截高风险草稿。
- **准入条件**：阶段 1 确定性构建与校验通道畅通，候选例句清洗与唯一分配逻辑完成。
- **核心活动**：
  1. **P1a（草稿生成与安全边界）**：实现 `LLMClient`（`OpenAICompatibleClient` + 离线 `MockLLMClient`）、逐词请求与本地缓存、`max_tokens` 自适应扩容，严禁模型编造例句。
  2. **P1b（审核门控）**：实现 `ReviewGatePolicy` 与 `ReviewService`，自动将低置信度、带风险标记、含补卡或延后建议的草稿拦截至 `review.json`，支持暂停（退出码 `3`）与 `--resume` 恢复。
  3. **P1c（质量细化与兜底）**：升级提示词 `card_decision_v2` 与 `schema_version = 2`，增加例句清晰度、可解耦性评估及无合适例句时的纯词义兜底卡（`fallback`）。
- **核心交付物**：`llm_client.py`、`llm_decision.py`、`review.py`、`review_cli.py`、提示词模板及 `MockLLMClient` 离线测试集。
- **准出验收标准（DoD）**：`draft` 输出 100% 符合 Pydantic Schema 且 `example_id` 全部来自候选集；待审核批次严格阻断 `build`，人工裁决后恢复生成与校验。

### 阶段 3：本地词典语料库与生词本工作流扩展（M1–M4）
- **阶段目标**：摆脱对双 CSV 的强绑定，支持本地离线词典编译、随时查词、生词本攒词与纯单词表制卡，并完善公私数据隔离与导出管理。
- **准入条件**：阶段 2 逐词 LLM 决策与审核通道稳定运行。
- **核心活动**：
  1. **M1（语料库编译）**：通过 `DictionaryAdapter` 适配器模式接入 `.eudic` 与自研无 GPL 依赖的 MDX 2.x 读取器（`mdx_reader.py`），编译只读 `corpus.sqlite`。
  2. **M2（只读查词）**：实现 `lookup` 命令，联合展示 CET 例句、柯林斯义项、朗文兜底例句与历史总表记录。
  3. **M3（生词本与纯单词 CSV）**：实现 `NotebookRepository`、`notebook process` 与 `words --csv`，复用现有逐词 LLM 与审核管线。
  4. **M4（导出清单与显式合并）**：实现 `ExportService`，支持 `exports` 状态查询、`merge --dry-run` 预演及幂等总表合并。
- **核心交付物**：`corpus/` 子系统、`notebook.py`、`services/notebook_process.py`、`services/words.py`、`services/exports.py`、`--home` 数据目录隔离机制。
- **准出验收标准（DoD）**：从建库到查词、生词本攒词、批量制卡、校验导出和幂等合并均可独立走通，且个人数据与公开仓库完全隔离。

### 阶段 4：面向对象对齐与桌面工作流闭环（P2）
- **阶段目标**：打通面向普通用户的桌面端闭环，对齐面向对象设计规范，完成课程要求的五项软件工程建模文档与验证测试。
- **准入条件**：后端服务层（`services/`）与 API 契约（`api/models.py`）已抽离 CLI 界面依赖。
- **核心活动**：
  1. **桌面闭环整合**：通过 `WeeklyPipelineService` 与异步队列将主窗口（`gui.py`）和审核窗口（`review_gui.py`）串通，支持审核后继续生成与重启恢复批次。
  2. **视觉交互改版**：构建 `desktop_style.py` 统一样式，增加四步流程条、正反面卡片实时预览、生词高亮与中文审核原因展示。
  3. **面向对象代码对齐**：在核心模块抽象并落地 `CardBuilder`、`BatchValidator`、`DeferredQueueRepository`、`NotebookRepository`、`ReviewGatePolicy`、`ReviewService`、`ExportService`、`WeeklyPipelineService`、`CorpusService` 等实体类与服务类。
  4. **课程建模与验证**：补齐 `tests/test_oop_architecture.py`，编写 `se-00` ~ `se-05` 完整建模文档。
- **核心交付物**：OOP 重构后的 `src/anki_auto/`、面向对象架构测试、`docs/specs/se-00` ~ `se-05`。
- **准出验收标准（DoD）**：`pytest` 与 `ruff` 全部通过；演示数据可在桌面 GUI 中不依赖外部密钥走完“导入/恢复 → 审核 → 构建 → 校验导出”全流程。

### 阶段 5：真机端到端验收、UI 持续改进与课程答辩交付（Final）
- **阶段目标**：完成真实外部环境联调（真实 LLM API + 真实 `.mdx` 词典 + 真实 Anki 客户端导入），按需优化 UI 交互痛点并完成答辩。
- **准入条件**：阶段 4 所有离线回归测试、GUI 演示测试与五项文档审查通过。
- **核心活动**：
  1. 配置真实 `LLM_API_KEY` 对小批量真实欧路 CSV 跑通草稿生成，核验 Token 统计与缓存命中。
  2. 将导出的 `.txt` 实际导入 Anki 桌面端，验证蓝色加粗高亮、换行及编码无误，再执行 `merge` 更新总表。
  3. 基于课程评审反馈评估后续 UI 迭代方向（如补齐设置页、取消/重置批次、接入生词本/查词与导出合并视图）。
- **核心交付物**：真机端到端验收记录、最终答辩演示包与小组互评材料。
- **准出验收标准（DoD）**：真实 API、真实 Anki 导入、课程文档与现场演示全部一次通过。

---

## 4. 阶段风险与应对策略矩阵

| 阶段 | 主要风险 | 应对策略 |
|---|---|---|
| 阶段 1 | 不同版本欧路导出 CSV 列顺序差异、引号/数字格式破坏制卡 | 通过表头名动态定位列，制定 `fix_quotes` 与 `BatchValidator` 硬校验拦截异常输出 |
| 阶段 2 | 大模型推理耗尽 `max_tokens`、输出非法 JSON 或编造例句 ID | 客户端自动倍增 `max_tokens`（最高 24000）并重试；代码严格校验候选 `example_id` 存在性并触发人工审核 |
| 阶段 3 | 第三方 `mdict-utils` 存在 GPLv3 协议传染风险 | 自行实现独立 MIT 协议 MDX 2.x 解析器（`mdx_reader.py`），并保留完整协议声明 |
| 阶段 4 | Tkinter 阻塞导致界面假死、既有逻辑偏过程式难以体现 OOP | 后台工作线程 + `queue.Queue` + `after()` 轮询解耦；在不破坏兼容性的前提下完成核心服务/策略/仓储类封装 |
| 阶段 5 | 真实大模型限流或个人学习隐私误提交到公开仓库 | 内置客户端并发上限（1–20）与逐词磁盘缓存；强制使用 `--home` / `.gitignore` 隔离 `.env` 与个人词库 |
