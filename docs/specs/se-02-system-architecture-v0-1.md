# （二）总体架构文档（Anki Auto）

> Status: active
> Owner: course project team
> Last reviewed: 2026-12-12
> Supersedes: none
> Related: `docs/specs/se-00-course-overview-v0-1.md`, `docs/specs/se-04-object-model-v0-1.md`, `docs/key/002-public-private-collaboration.md`

---

## 1. 架构设计目标与核心原则

Anki Auto 的总体架构围绕以下四条工程原则构建：

1. **关注点分离（SoC）**：交互界面（CLI / Tkinter GUI）只负责输入采集、进度展示与用户交互，不包含任何选词、去重、审核或校验业务规则。
2. **确定性与概率性隔离**：确定性规则代码控制候选筛选、覆盖分配、去重、格式化与硬校验；大模型仅作为语义决策插件，只从候选池做选择题。
3. **单一事实来源（SSOT）**：批次卡片的权威状态保存在 `accepted.json` 中；导出文本（`.txt`）和总表（`master.csv`）均是由它派生的下游产物。
4. **公私数据物理隔离**：安装包与代码仓库只包含代码、提示词模板和公共过滤规则；个人词表、词典、API 密钥与运行产物全部存放在 `--home` / `ANKI_AUTO_HOME` 指定的私有数据目录。

---

## 2. 四层逻辑架构全景图

```mermaid
flowchart TD
    subgraph L1["1. 交互表现层 (Interfaces Layer)"]
        CLI["命令行适配层 (cli/parser.py, cli/commands/*)"]
        GUI["桌面主窗口与审核窗口 (gui.py, review_gui.py, desktop_style.py)"]
        FUTURE["预留扩展界面 (Tauri + React Sidecar / JSONL 协议)"]
    end

    subgraph L2["2. 应用服务与契约层 (Services & API Layer)"]
        API["统一请求/进度/结果契约 (api/models.py: WeeklyRequest, ProgressEvent, WeeklyResult)"]
        WEEKLY["周更流水线编排 (services/weekly.py: WeeklyPipelineService)"]
        STAGES["阶段执行器 (services/stages.py: inspect/plan/candidates/draft/build/verify)"]
        NBPROC["生词本与纯单词编排 (services/notebook_process.py, services/words.py)"]
        EXPORT["导出清单与合并服务 (services/exports.py: ExportService)"]
    end

    subgraph L3["3. 领域核心层 (Domain Core Layer)"]
        PARSE["词表解析与例句清洗 (eudic_parser.py, examples.py, wordlist.py, wordforms.py)"]
        PLAN["去重与覆盖感知分配 (dedup.py, planner.py)"]
        LLM["LLM 决策与客户端抽象 (llm_decision.py, llm_client.py: LLMClient)"]
        REVIEW["审核门控策略与裁决服务 (review.py: ReviewGatePolicy, ReviewService)"]
        CARD["制卡建造与硬校验 (card_builder.py: CardBuilder, validators.py: BatchValidator)"]
        MODELS["强类型领域模型 (models.py)"]
    end

    subgraph L4["4. 基础设施与词库仓储层 (Infrastructure & Corpus Layer)"]
        CFG["环境配置与路径解析 (config.py: Settings)"]
        REPO_D["延后队列仓储 (deferred.py: DeferredQueueRepository)"]
        REPO_N["生词本仓储 (notebook.py: NotebookRepository)"]
        CORPUS["本地语料库服务与适配器 (corpus/service.py: CorpusService, DictionaryAdapter)"]
        STORE["持久化存储 (JSON / CSV / Anki TXT / SQLite / .env)"]
    end

    CLI --> API
    GUI --> API
    FUTURE -.-> API
    API --> WEEKLY
    API --> NBPROC
    API --> EXPORT
    WEEKLY --> STAGES
    WEEKLY --> EXPORT
    STAGES --> PARSE
    STAGES --> PLAN
    STAGES --> LLM
    STAGES --> REVIEW
    STAGES --> CARD
    NBPROC --> CORPUS
    NBPROC --> REPO_N
    GUI --> REVIEW
    CLI --> CORPUS
    PARSE --> MODELS
    PLAN --> MODELS
    LLM --> MODELS
    REVIEW --> MODELS
    CARD --> MODELS
    REVIEW --> REPO_D
    WEEKLY --> CFG
    CORPUS --> STORE
    REPO_D --> STORE
    REPO_N --> STORE
    EXPORT --> STORE
```

---

## 3. 子系统与模块职责映射表

| 架构层 | 子系统 / 模块 | 核心文件与类 | 核心职责 |
|---|---|---|---|
| **交互表现层** | CLI 入口 | `cli/parser.py`、`cli/commands/*`、`review_cli.py` | 解析 20+ 命令行子命令，支持人类可读日志与 `--json` / `--jsonl` 机器协议。 |
| **交互表现层** | Tkinter GUI | `gui.py` (`App`)、`review_gui.py` (`ReviewWindow`)、`desktop_style.py` | 后台线程执行 `WeeklyPipelineService`，通过 `queue.Queue` + 轮询更新四步进度；提供正反面高亮审核窗口。 |
| **应用服务层** | 契约模型 | `api/models.py` (`WeeklyRequest`, `ProgressEvent`, `WeeklyResult`) | 隔离界面与服务边界，定义稳定退出码（`0` 成功、`1` 硬失败、`2` 部分失败、`3` 待人工审核）。 |
| **应用服务层** | 流水线编排 | `services/weekly.py` (`WeeklyPipelineService`)、`services/stages.py` | 编排 `inspect → plan → candidates → draft → review gate → build → verify → merge` 状态流转与断点恢复。 |
| **应用服务层** | 语料驱动制卡 | `services/notebook_process.py`、`services/words.py` | 基于本地 `corpus.sqlite` 为生词本或纯单词 CSV 组装候选池并复用逐词 LLM 流水线。 |
| **应用服务层** | 导出与合并 | `services/exports.py` (`ExportService`)、`master.py` | 维护 `export_manifest.json`，提供导入前预演（`--dry-run`）与导入后幂等合并总表（自动备份）。 |
| **领域核心层** | 解析与词形 | `eudic_parser.py`、`examples.py`、`wordforms.py`、`wordlist.py` | 解析欧路 CSV 与词典 HTML，拆分英中例句、迁移句末数字单位、标注质量风险旗标、识别词形变形。 |
| **领域核心层** | 规划与去重 | `dedup.py`、`planner.py` | 对照 `master.csv` 与未合并批次做标准化正面去重；对共享例句执行覆盖感知分配。 |
| **领域核心层** | LLM 决策 | `llm_client.py` (`LLMClient`, `OpenAICompatibleClient`, `MockLLMClient`)、`llm_decision.py` | 构建只含安全候选的输入载荷、并发逐词调用大模型、缓存原始响应、验证 Schema 与 ID 合法性。 |
| **领域核心层** | 审核门控 | `review.py` (`ReviewGatePolicy`, `ReviewService`) | 按保守策略分流“自动接受”与“待人工审核”；统一执行 `approve / change / fallback / defer / skip` 裁决。 |
| **领域核心层** | 制卡与校验 | `card_builder.py` (`CardBuilder`)、`validators.py` (`BatchValidator`) | 英文截断、蓝色加粗生词高亮、ASCII 引号转中文引号、拼装 Tab 行并校验 BOM/换行/标签/跨批次重复。 |
| **基础设施层** | 本地词典语料库 | `corpus/service.py` (`CorpusService`)、`corpus/registry.py`、`corpus/adapters/*`、`corpus/store.py` | 使用适配器模式扫描 `.eudic` 和 `.mdx`（独立 MIT MDX 2.x 读取器），原子构建只读 `corpus.sqlite` 并支持词形变形查词。 |
| **基础设施层** | 仓储与配置 | `config.py` (`Settings`)、`deferred.py` (`DeferredQueueRepository`)、`notebook.py` (`NotebookRepository`) | 解析 `--home` / `ANKI_AUTO_HOME`、加载 `.env` 与内置资源、管理延后队列与生词本 JSON 持久化。 |

---

## 4. 物理部署与数据目录拓扑

系统为纯本地桌面/CLI 单机部署架构，通过 `Settings.for_home(home)` 将代码安装目录与用户数据目录解耦：

```mermaid
flowchart LR
    subgraph PKG["公开软件包 / 代码仓库 (anki-auto)"]
        SRC["src/anki_auto/ (业务代码与 UI)"]
        RES["resources/prompts/ & resources/quality/ (内置提示词与公共过滤规则)"]
    end

    subgraph HOME["私有数据目录 (--home 或 ANKI_AUTO_HOME)"]
        ENV[".env (LLM_API_KEY / LLM_MODEL 等敏感配置)"]
        RAW["data/raw/{batch}/input/ (原始 CSV 快照)"]
        ACC["data/accepted/{batch}/accepted.json (唯一事实来源)"]
        MST["data/master/master.csv (已导入 Anki 的历史总表)"]
        DEF["data/deferred/deferred.json (跨批次延后队列)"]
        NB["notebook/notebook.json (个人生词本)"]
        CORP["corpus/corpus.sqlite (只读词典缓存库)"]
        RUNS["runs/{batch}/ (drafts, review.json, llm_cache, report.md)"]
        OUT["out/{batch}/Anki真题词汇卡_{batch}_例句版.txt"]
    end

    subgraph EXT["外部依赖与客户端"]
        API["OpenAI 兼容云端/本地大模型 API"]
        DICTS["本地离线词典 (.eudic / .mdx)"]
        ANKI["Anki 桌面客户端"]
    end

    SRC -->|读取资源| RES
    SRC -->|读写业务数据| HOME
    SRC -->|HTTPS JSON| API
    DICTS -->|compile| CORP
    OUT -->|用户手动导入| ANKI
```

---

## 5. 关键架构决策与非功能性设计

### 5.1 关键架构决策（源自 `docs/decisions.md`）
1. **显式导入后合并（Explicit Post-Import Merge）**：`weekly` 与 `notebook process` 默认不自动写 `master.csv`，只有用户把 `.txt` 实际导入 Anki 并执行 `merge`（或显式勾选自动合并）后才写入总表；且在合并前，`dedup.py` 会将未合并的 `accepted.json` 纳入跨批次去重，避免重复制卡。
2. **独立无 GPL 依赖 MDX 读取器**：因第三方 `mdict-utils` 内含 GPLv3 代码，项目在 `corpus/adapters/mdx_reader.py` 独立实现最小化 MDX 2.x 解析器（配合 MIT 协议 RIPEMD-128 辅助模块），保障项目整体 MIT 开源合规。
3. **并发请求与确定性落盘**：`--concurrency N`（默认 10、上限 20）仅并发执行逐词 HTTP 调用，结果回填严格按原词表顺序整理，保证 `accepted.json`、`review.json` 与最终导出文件的顺序完全确定。

### 5.2 非功能性质量属性设计
- **可测试性**：`LLMClient` 与 `DictionaryAdapter` 均采用 `Protocol` 接口抽象，配合 `MockLLMClient` 与测试适配器可实现 100% 离线确定性测试；`App` 支持注入 `WeeklyPipelineService`，无需网络即可自动化测试桌面交互。
- **可靠性与容错**：`OpenAICompatibleClient` 支持 408/429/5xx 指数退避重试、响应截断时 `max_tokens` 自动翻倍、按候选内容哈希落盘缓存，单批部分单词失败保留成功结果并退出码 `2`。
- **可审计性**：`AcceptedCard` 记录 `authored_by`、`reviewed_by`、`review_status`、`human_override`、`prompt_version`、`model`，完整追踪每张卡片是模型自动通过还是人工修改生成。
- **安全性**：`.env` 与私有数据目录受 `.gitignore` 严格隔离，运行时日志与 `WeeklyResult.public_summary()` 均不输出任何密钥信息。
