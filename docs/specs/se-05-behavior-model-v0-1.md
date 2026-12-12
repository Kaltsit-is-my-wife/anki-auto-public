# （五）行为模型文档（Anki Auto）

> Status: active
> Owner: course project team
> Last reviewed: 2026-12-12
> Supersedes: none
> Related: `docs/specs/se-03-use-case-model-v0-1.md`, `docs/specs/se-04-object-model-v0-1.md`

---

## 1. 顺序图（Sequence Diagrams）

### 1.1 主场景端到端时序：导入词表 → 草稿待审核 → 人工批准 → 校验导出

```mermaid
sequenceDiagram
    actor User as 用户
    participant App as App (gui.py)
    participant Pipe as WeeklyPipelineService
    participant LLM as LLMClient
    participant Policy as ReviewGatePolicy
    participant RevWin as ReviewWindow
    participant RevSvc as ReviewService
    participant Builder as CardBuilder
    participant Val as BatchValidator

    User->>App: 选择双 CSV 并点击「生成草稿」
    App->>Pipe: 后台线程调用 run(WeeklyRequest)
    Pipe->>Pipe: inspect -> plan -> candidates (去重与例句分配)
    loop 逐个新词 (并发上限 concurrency)
        Pipe->>LLM: chat_json(system, word_payload)
        LLM-->>Pipe: LLMResponse (JSON 决策)
    end
    Pipe->>Policy: evaluate(draft, candidates)
    alt 存在待审核项
        Policy-->>Pipe: 非空 reasons 列表
        Pipe-->>App: ProgressEvent(review_pending) & WeeklyResult(exit_code=3)
        App-->>User: 解锁「打开审核」按钮，状态显示「待审核 N 项」
    end

    User->>App: 点击「打开审核」
    App->>RevWin: 启动模态窗口加载 review.json
    User->>RevWin: 点击「批准 (a)」或「改例句/义项 (c)」
    RevWin->>RevSvc: decide_and_save(decision)
    RevSvc->>RevSvc: apply_decision & 持久化 review.json / accepted.json / deferred.json
    RevSvc-->>RevWin: 保存成功，刷新剩余待审列表
    User->>RevWin: 审完后关闭窗口

    User->>App: 点击「继续生成」
    App->>Pipe: 后台线程调用 run(WeeklyRequest(resume=True))
    Pipe->>Builder: build_card() / build_fallback() / write()
    Builder-->>Pipe: 输出 Anki 文本与 master_delta.json
    Pipe->>Val: validate_file(output_path)
    Val-->>Pipe: ValidationResult(ok=True)
    Pipe-->>App: WeeklyResult(status="completed", exit_code=0)
    App-->>User: 显示「校验完成 · N 张卡」，解锁导出目录与报告按钮
```

### 1.2 人工审核单次裁决内部交互时序

```mermaid
sequenceDiagram
    actor Reviewer as 审核员
    participant Win as ReviewWindow
    participant Svc as ReviewService
    participant Repo as DeferredQueueRepository
    participant Disk as JSON 文件存储

    Reviewer->>Win: 提交裁决 (approve / change / fallback / defer / skip)
    Win->>Svc: decide_and_save(batch, item, decision, ...)
    Svc->>Svc: validate_decision(decision, draft, candidates)
    Svc->>Svc: 移除该词旧卡并按 action 生成新 AcceptedCard 或更新队列
    opt action 为 defer 或 approve(defer)
        Svc->>Repo: upsert(queue, word, batch, reason)
    end
    opt action 为 skip
        Svc->>Repo: close(queue, word, batch, note)
    end
    Svc->>Disk: 保存 review.json (status="done")
    Svc->>Disk: 保存 accepted.json
    Svc->>Repo: save(queue) -> deferred.json
    Svc-->>Win: 返回 cards 与 warnings
    Win->>Win: _refresh() 切换至下一条待审词条
```

### 1.3 本地词典编译查词与生词本制卡时序

```mermaid
sequenceDiagram
    actor User as 用户
    participant CLI as CLI 命令入口
    participant Corpus as CorpusService
    participant Adapter as DictionaryAdapter
    participant NB as NotebookRepository
    participant Pipe as notebook_process / LLMClient

    User->>CLI: anki-auto corpus build
    CLI->>Corpus: build()
    Corpus->>Adapter: inspect() & iter_entries()
    Adapter-->>Corpus: RawEntry 流
    Corpus->>Corpus: 原子构建 corpus.sqlite
    Corpus-->>CLI: BuildReport

    User->>CLI: anki-auto notebook add metric
    CLI->>NB: add(["metric"])
    NB-->>CLI: 写入 notebook.json (status="pending")

    User->>CLI: anki-auto notebook process
    CLI->>NB: list_entries("pending")
    CLI->>Corpus: lookup("metric")
    Corpus-->>CLI: CET 例句 + Collins 义项 + 历史总表
    CLI->>Pipe: 去重 + 逐词调用 LLMClient + 审核门控 + 制卡校验
    Pipe->>NB: update_statuses(...)
    Pipe-->>User: 输出 Anki 文本或等待审核退出码 3
```

---

## 2. 活动图（Activity Diagrams）

### 2.1 周更制卡与人工审核门控活动图

```mermaid
flowchart TD
    START(["开始：接收 WeeklyRequest"]) --> CHECK_MODE{"是否 resume=True？"}
    CHECK_MODE -->|否| SNAP["快照输入 CSV 并推断批次号"]
    SNAP --> INSPECT["inspect：校验 CSV 表头与编码"]
    INSPECT --> PLAN["plan：比对 master.csv 区分新词/老词"]
    PLAN --> CAND["candidates：清洗例句、跨批次去重与覆盖分配"]
    CAND --> DRAFT["draft：并发逐词调用 LLM 生成草稿"]
    DRAFT --> GATE["ReviewGatePolicy 分流：安全草稿自动入库，高风险进 review.json"]
    GATE --> HAS_PENDING{"review.json 仍有待审项？"}

    CHECK_MODE -->|是| LOAD_REV["读取 review.json"]
    LOAD_REV --> HAS_PENDING

    HAS_PENDING -->|是| EXIT3(["暂停返回退出码 3（等待人工审核）"])
    HAS_PENDING -->|否| BUILD["build：CardBuilder 生成高亮文本与 master_delta.json"]
    BUILD --> VERIFY["verify：BatchValidator 硬校验与生成 report.md"]
    VERIFY --> VERIFY_OK{"校验是否通过？"}
    VERIFY_OK -->|否| EXIT1(["失败退出：退出码 1"])
    VERIFY_OK -->|是| MERGE_OPT{"是否启用自动 merge 且卡数 > 0？"}
    MERGE_OPT -->|是| DO_MERGE["ExportService.merge() 备份并幂等合并总表"]
    MERGE_OPT -->|否| SKIP_MERGE["跳过合并（等待用户导入 Anki 后手动 merge）"]
    DO_MERGE --> LLM_FAIL{"是否存在部分词 LLM 失败？"}
    SKIP_MERGE --> LLM_FAIL
    LLM_FAIL -->|是| EXIT2(["部分完成：退出码 2"])
    LLM_FAIL -->|否| EXIT0(["全部完成：退出码 0"])
```

### 2.2 候选例句质量过滤与覆盖感知分配活动图

```mermaid
flowchart TD
    IN(["输入单词列表与原始例句"]) --> PARSE["拆分英文与中文译文，执行句末数字单位迁移"]
    PARSE --> CLEAN["硬规则过滤：空英文 / 黑名单 skip_examples / 截断后生词消失"]
    CLEAN --> DEDUP["跨批次查重：排除 master.csv 与未合并 accepted.json 已有正面"]
    DEDUP --> FALLBACK{"CET 池是否为空且存在朗文兜底？"}
    FALLBACK -->|是| USE_FB["启用朗文双语例句并标记 fallback_used=True"]
    FALLBACK -->|否| POOL["保留 CET 候选池"]
    USE_FB --> ALLOC
    POOL --> ALLOC["覆盖感知分配：计算各词独占例句数"]
    ALLOC --> SORT["按独占干净例句数升序优先分配共享例句"]
    SORT --> CAP["每个单词截断至最多 5 条候选，记录被抢占/过滤原因"]
    CAP --> OUT(["输出 candidates.json"])
```

---

## 3. 状态机图（State Machine Diagrams）

### 3.1 制卡批次生命周期状态机

```mermaid
stateDiagram-v2
    [*] --> 初始化导入 : 提交双 CSV
    初始化导入 --> 草稿生成中 : inspect / plan / candidates 通过
    初始化导入 --> 失败 : 输入校验异常 (exit 1)
    草稿生成中 --> 待人工审核 : ReviewGatePolicy 拦截高风险词 (exit 3)
    草稿生成中 --> 校验导出完成 : 全部高把握自动通过并 build+verify 成功 (exit 0/2)
    草稿生成中 --> 失败 : LLM 认证/配置错误 (exit 1)

    待人工审核 --> 待人工审核 : 逐条提交裁决但仍有剩余项
    待人工审核 --> 审核已完成 : 待审队列清零
    审核已完成 --> 校验导出完成 : 继续生成并 build+verify 通过
    审核已完成 --> 失败 : 硬校验未通过 (exit 1)

    校验导出完成 --> 已合并总表 : 用户导入 Anki 后执行 merge
    校验导出完成 --> [*] : 0 卡空批次 (empty)
    已合并总表 --> [*]
```

### 3.2 审核条目状态与裁决流转（`ReviewItem`）

```mermaid
stateDiagram-v2
    [*] --> pending : 进入 review.json 队列
    pending --> done : 批准 (approve) -> 生成原样卡片或入延后队列
    pending --> done : 改例句/义项 (change) -> 生成人工覆盖主卡 (overridden)
    pending --> done : 仅保留词义 (fallback) -> 生成无例句兜底卡
    pending --> done : 延后 (defer) -> 写入 deferred.json
    pending --> done : 跳过 (skip) -> 不出卡并关闭延后条目
    done --> pending : 重新运行 accept 且草稿变动/旧决定失效
```

### 3.3 生词本词条（`NotebookEntry`）与延后队列（`DeferredEntry`）状态机

```mermaid
stateDiagram-v2
    state "生词本词条状态 (NotebookEntry)" as NB {
        [*] --> pending : notebook add / words --csv
        pending --> processed : LLM 处理且直接出卡
        pending --> review_pending : 触发人工审核门控
        pending --> deferred : 无可用干净例句进入延后
        pending --> skipped : 已在总表中被跳过
        pending --> failed : LLM 调用失败
        review_pending --> processed : 审核完成并成卡
        review_pending --> deferred : 审核选择延后
        review_pending --> skipped : 审核选择跳过
        failed --> processed : --retry-failed 重试成功
    }

    state "延后队列词条状态 (DeferredEntry)" as DEF {
        [*] --> open : 无干净例句被延后
        open --> resolved : 后续批次成卡解决或人工跳过关闭
        resolved --> open : 再次遇到且仍无可用例句时重开
    }
```
