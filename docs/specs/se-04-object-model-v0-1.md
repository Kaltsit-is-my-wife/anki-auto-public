# （四）对象模型文档（Anki Auto）

> Status: active
> Owner: course project team
> Last reviewed: 2026-12-12
> Supersedes: none
> Related: `docs/specs/se-02-system-architecture-v0-1.md`, `docs/specs/se-05-behavior-model-v0-1.md`, `tests/test_oop_architecture.py`

---

## 1. 面向对象建模概述

本项目对象模型分为两类核心抽象，与 `src/anki_auto/` 源码一一对应：
1. **领域实体、值对象与契约模型（Domain Entities & DTOs）**：基于 Pydantic `BaseModel` 与 `@dataclass` 实现强类型校验与 JSON 序列化边界（`models.py`、`api/models.py`、`corpus/models.py`、`notebook.py`）。
2. **核心服务、仓储、策略、建造者与适配器类（Services, Repositories, Policies, Builders, Adapters）**：封装业务规则、多态扩展点与状态持久化（`card_builder.py`、`validators.py`、`deferred.py`、`notebook.py`、`review.py`、`llm_client.py`、`services/exports.py`、`services/weekly.py`、`corpus/service.py`、`corpus/adapters/`、`gui.py`、`review_gui.py`）。

---

## 2. 类图一：领域实体与传输契约模型

```mermaid
classDiagram
    class WeeklyRequest {
        +str cet
        +str collins
        +str batch
        +bool merge
        +bool no_review
        +bool resume
        +int concurrency
    }

    class WeeklyResult {
        +str batch
        +str status
        +int exit_code
        +int cards
        +int review_pending
        +str output
        +str report
        +public_summary() dict
    }

    class ProgressEvent {
        +str event
        +str stage
        +str message
        +dict data
    }

    class Sense {
        +int num
        +str pos
        +str zh
    }

    class Example {
        +str example_id
        +str source
        +int priority
        +int year
        +str en
        +str zh
        +int ordinal
    }

    class CandidateExample {
        +list~str~ flags
    }

    class WordRecord {
        +str word
        +str batch
        +list~Sense~ collins_senses
        +list~Example~ examples
        +list~Example~ fallback_examples
    }

    class WordCandidates {
        +str word
        +list~Sense~ senses
        +list~CandidateExample~ candidates
        +list~ExcludedExample~ excluded
        +bool fallback_used
    }

    class LLMPrimary {
        +str example_id
        +str meaning
        +bool uncommon_sense
        +str confidence
        +bool needs_review
        +str example_quality
        +bool decoupled
    }

    class LLMSupplement {
        +str action
        +str example_id
        +str meaning
    }

    class LLMDecision {
        +str word
        +str recommendation
        +LLMPrimary primary
        +LLMSupplement supplement
    }

    class WordDraft {
        +str word
        +LLMDecision decision
        +LLMUsage usage
        +bool cached
    }

    class ReviewDecision {
        +str action
        +str primary_example_id
        +str primary_meaning
        +bool drop_supplement
        +str comment
        +str decided_at
    }

    class ReviewItem {
        +str word
        +list~str~ reasons
        +LLMDecision draft
        +list~CandidateExample~ candidates
        +list~Sense~ senses
        +str status
        +ReviewDecision decision
    }

    class ReviewFile {
        +int schema_version
        +str batch
        +list~ReviewItem~ items
        +list~str~ auto_accepted
    }

    class AcceptedCard {
        +str card_id
        +str batch
        +str word
        +str type
        +str example_id
        +str meaning
        +str review_status
        +str authored_by
        +str reviewed_by
    }

    class AcceptedFile {
        +int schema_version
        +str batch
        +list~AcceptedCard~ cards
    }

    class CardLine {
        +str card_id
        +str word
        +str type
        +str front
        +str back
    }

    class ValidationResult {
        +bool ok
        +list~str~ errors
        +list~str~ warnings
        +dict stats
    }

    class DeferredQueue {
        +int version
        +list~DeferredEntry~ words
    }

    class DeferredEntry {
        +str word
        +str deferred_from
        +str reason
        +str status
        +str resolved_in
    }

    class NotebookFile {
        +int version
        +list~NotebookEntry~ words
    }

    class NotebookEntry {
        +str word
        +str status
        +str batch
        +str note
    }

    Example <|-- CandidateExample : 继承扩展 flags
    WordRecord "1" *-- "0..*" Sense
    WordRecord "1" *-- "0..*" Example
    WordCandidates "1" *-- "0..*" CandidateExample
    WordCandidates "1" *-- "0..*" Sense
    LLMDecision "1" *-- "1" LLMPrimary
    LLMDecision "1" *-- "1" LLMSupplement
    WordDraft "1" *-- "1" LLMDecision
    ReviewFile "1" *-- "0..*" ReviewItem
    ReviewItem "1" *-- "1" LLMDecision
    ReviewItem "1" *-- "0..1" ReviewDecision
    AcceptedFile "1" *-- "0..*" AcceptedCard
    DeferredQueue "1" *-- "0..*" DeferredEntry
    NotebookFile "1" *-- "0..*" NotebookEntry
    WeeklyResult "1" o-- "0..1" AcceptedFile
    WeeklyResult "1" o-- "0..1" ReviewFile
```

---

## 3. 类图二：核心服务、仓储、策略、适配器与界面类

```mermaid
classDiagram
    class Settings {
        +Path home
        +Path master_path
        +Path deferred_path
        +Path corpus_path
        +Path notebook_path
        +str llm_base_url
        +str llm_model
        +for_home(home) Settings
        +runs_dir(batch) Path
        +accepted_path(batch) Path
        +out_dir(batch) Path
    }

    class LLMClient {
        <<Protocol>>
        +chat_json(system, user) LLMResponse
    }

    class OpenAICompatibleClient {
        +str base_url
        +str model
        +int max_retries
        +int max_tokens
        +chat_json(system, user) LLMResponse
        +close() void
    }

    class MockLLMClient {
        +dict responses
        +list calls
        +chat_json(system, user) LLMResponse
    }

    class DictionaryAdapter {
        <<Protocol>>
        +str format
        +tuple extensions
        +str parser_version
        +inspect(path, dict_id, display_name) SourceInfo
        +iter_entries(path, dict_id) Iterator~RawEntry~
    }

    class EudicAdapter {
        +str format
        +inspect(path, dict_id, display_name) SourceInfo
        +iter_entries(path, dict_id) Iterator~RawEntry~
    }

    class MdxAdapter {
        +str format
        +inspect(path, dict_id, display_name) SourceInfo
        +iter_entries(path, dict_id) Iterator~RawEntry~
    }

    class CorpusService {
        +Settings settings
        +tuple adapters
        +inspect(dict_ids) InspectReport
        +build(dict_ids) BuildReport
        +lookup(word) LookupResult
    }

    class DeferredQueueRepository {
        +Path path
        +load() DeferredQueue
        +save(queue) void
        +upsert(queue, word, batch, reason) DeferredEntry
        +resolve(queue, word, batch, card_id) bool
        +close(queue, word, batch, note) bool
    }

    class NotebookRepository {
        +Settings settings
        +Path path
        +load() NotebookFile
        +save(notebook) void
        +add(words) tuple
        +remove(words) list
        +list_entries(status) list
        +set_status(word, status) NotebookEntry
        +stats() dict
    }

    class ReviewGatePolicy {
        +frozenset risk_flags
        +evaluate(draft, item) list~str~
        +needs_review(draft, item) bool
    }

    class ReviewService {
        +Settings settings
        +ReviewGatePolicy policy
        +DeferredQueueRepository deferred_repo
        +load_review(batch) ReviewFile
        +pending_items(review) list~ReviewItem~
        +validate_decision(decision, draft, item) void
        +apply_decision(...) tuple
        +decide_and_save(...) tuple
        +accept_batch(...) tuple
    }

    class CardBuilder {
        +int max_chars
        +str unknown_meaning
        +str uncommon_mark
        +build_card(...) CardLine
        +build_fallback(...) CardLine
        +render(cards) str
        +write(path, cards) void
    }

    class BatchValidator {
        +int max_chars
        +bool allow_empty
        +validate_text(text) ValidationResult
        +validate_file(path) ValidationResult
    }

    class ExportService {
        +Settings settings
        +manifest_path(batch) Path
        +write_manifest(batch) dict
        +merge(batch, dry_run) dict
        +list_exports() list~dict~
    }

    class WeeklyPipelineService {
        +Settings settings
        +LLMClient client
        +ExportService export_service
        +start(request, progress) WeeklyResult
        +resume(request, progress) WeeklyResult
        +run(request, progress) WeeklyResult
    }

    class App {
        +Settings settings
        +WeeklyPipelineService pipeline
        +start() void
        +_continue() void
        +_open_review() void
        +open_output() void
        +open_report() void
    }

    class ReviewWindow {
        +ReviewService review_service
        +DeferredQueueRepository deferred_repo
        +approve() void
        +change() void
        +fallback() void
        +defer() void
        +skip() void
        +next_item() void
    }

    LLMClient <|.. OpenAICompatibleClient : 实现
    LLMClient <|.. MockLLMClient : 实现
    DictionaryAdapter <|.. EudicAdapter : 实现
    DictionaryAdapter <|.. MdxAdapter : 实现

    CorpusService --> Settings : 依赖
    CorpusService o-- DictionaryAdapter : 组合适配器
    NotebookRepository --> Settings : 依赖
    ReviewService *-- ReviewGatePolicy : 组合门控策略
    ReviewService *-- DeferredQueueRepository : 组合仓储
    ReviewService --> Settings : 依赖
    ExportService --> Settings : 依赖
    WeeklyPipelineService --> Settings : 依赖
    WeeklyPipelineService o-- LLMClient : 依赖注入
    WeeklyPipelineService *-- ExportService : 组合导出服务
    WeeklyPipelineService ..> ReviewService : 阶段调用
    WeeklyPipelineService ..> CardBuilder : 构建卡片
    WeeklyPipelineService ..> BatchValidator : 校验输出
    App *-- WeeklyPipelineService : 组合/注入编排
    App ..> ReviewWindow : 打开模态审核
    ReviewWindow *-- ReviewService : 委托裁决保存
    ReviewWindow *-- DeferredQueueRepository : 读取延后队列
```

---

## 4. 核心类职责字典

| 类名 | 所在源码 | 关键属性 / 方法 | 面向对象角色 |
|---|---|---|---|
| `Settings` | `src/anki_auto/config.py` | `for_home()`, `runs_dir()`, `accepted_path()`, `out_dir()` | 不可变配置值对象，统一管理目录隔离与环境参数。 |
| `LLMClient` | `src/anki_auto/llm_client.py` | `chat_json(system, user)` | 抽象协议接口，隔离真实 HTTP 调用与离线单元测试。 |
| `OpenAICompatibleClient` | `src/anki_auto/llm_client.py` | `chat_json()`, `_request()`, `close()` | 封装 DeepSeek / Ollama 兼容请求、重试、截断扩容与 Token 统计。 |
| `MockLLMClient` | `src/anki_auto/llm_client.py` | `chat_json()`, `calls` | 离线桩实现，用于无密钥测试与确定性回归验证。 |
| `DictionaryAdapter` | `src/anki_auto/corpus/adapters/base.py` | `inspect()`, `iter_entries()` | 词典格式适配器抽象协议，统一多种离线词典源接入。 |
| `CorpusService` | `src/anki_auto/corpus/service.py` | `inspect()`, `build()`, `lookup()` | 词典语料库门面服务，协调适配器扫描、SQLite 编译与查词。 |
| `DeferredQueueRepository` | `src/anki_auto/deferred.py` | `load()`, `save()`, `upsert()`, `resolve()`, `close()` | 仓储类，封装 `deferred.json` 的读取、重开、解决与关闭状态流转。 |
| `NotebookRepository` | `src/anki_auto/notebook.py` | `add()`, `remove()`, `list_entries()`, `set_status()`, `stats()` | 仓储类，封装 `notebook.json` 的去重添加与原子落盘。 |
| `ReviewGatePolicy` | `src/anki_auto/review.py` | `evaluate()`, `needs_review()` | 策略类，封装低置信度/风险标记/兜底/补卡等人工审核触发规则。 |
| `ReviewService` | `src/anki_auto/review.py` | `validate_decision()`, `apply_decision()`, `decide_and_save()`, `accept_batch()` | 领域服务，统一执行审核裁决与三文件原子同步持久化。 |
| `CardBuilder` | `src/anki_auto/card_builder.py` | `build_card()`, `build_fallback()`, `render()`, `write()` | 建造者类，负责截断、词形高亮、引号转换与 Anki Tab 行生成。 |
| `BatchValidator` | `src/anki_auto/validators.py` | `validate_text()`, `validate_file()` | 校验器类，检查 UTF-8 BOM、LF、标签配对与跨批次正面重复。 |
| `ExportService` | `src/anki_auto/services/exports.py` | `write_manifest()`, `merge()`, `list_exports()` | 应用服务，管理导出清单、合并预演与幂等总表合并。 |
| `WeeklyPipelineService` | `src/anki_auto/services/weekly.py` | `start()`, `resume()`, `run()` | 外观/编排服务，驱动双 CSV 制卡全流程并向 UI 发送 `ProgressEvent`。 |
| `App` / `ReviewWindow` | `src/anki_auto/gui.py`、`src/anki_auto/review_gui.py` | `start()`, `_continue()`, `_open_review()`, `approve()`, `change()` | Tkinter 界面边界类，仅负责渲染、事件循环与向服务层委托。 |

---

## 5. 设计模式与 OOP 原则落地说明

| 设计模式 / 原则 | 项目落地位置 | 解决的工程问题 |
|---|---|---|
| **Adapter（适配器模式）** | `DictionaryAdapter` ← `EudicAdapter` / `MdxAdapter` | 屏蔽 `.eudic` 私有 zlib 块与 `.mdx` 二进制格式差异，使 `CorpusService` 无需关心词典底层存储。 |
| **Strategy / Policy（策略模式）** | `ReviewGatePolicy` & `LLMClient` | 将“何时触发人工审核”与“如何请求大模型”抽离为可替换对象，便于后续接入本地小模型语义裁判或更换供应商。 |
| **Repository（仓储模式）** | `DeferredQueueRepository`、`NotebookRepository` | 把 JSON 读写、原子替换与状态检索封装在仓储内，避免上层业务直接操作文件细节。 |
| **Builder（建造者模式）** | `CardBuilder` | 将例句清洗、截断、高亮、引号替换、Tab 拼装收口到统一构建流程中，确保常规卡与兜底卡格式一致。 |
| **Facade（外观模式）** | `WeeklyPipelineService`、`CorpusService`、`ExportService` | 为 CLI 与 GUI 提供粗粒度高层接口，屏蔽多阶段中间产物的读写依赖。 |
| **Dependency Injection（依赖注入）** | `App(..., pipeline=...)`、`WeeklyPipelineService(..., client=..., export_service=...)` | 界面与流水线不硬编码具体客户端或外部环境，可无缝注入 `MockLLMClient` 完成离线全链路测试（已在 `tests/test_oop_architecture.py` 验证）。 |
