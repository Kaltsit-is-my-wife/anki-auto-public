# （三）用例模型文档（Anki Auto）

> Status: active
> Owner: course project team
> Last reviewed: 2026-12-12
> Supersedes: none
> Related: `docs/specs/se-00-course-overview-v0-1.md`, `docs/specs/se-05-behavior-model-v0-1.md`

---

## 1. 系统边界与参与者识别

Anki Auto 系统的外部参与者分为**人机交互主参与者**与**外部协作者/系统参与者**两类：

| 参与者 | 类型 | 职责描述 |
|---|---|---|
| **英语学习者 / 审核员（User）** | 主参与者 | 导入欧路导出的生词 CSV 或纯单词列表，执行词典查词/生词本管理，在人工审核门控中裁决高风险草稿，将导出文本导入 Anki 后触发总表合并。 |
| **大模型服务（LLM API）** | 外部系统参与者 | 通过 OpenAI 兼容 HTTPS 接口接收单字候选资料，返回结构化 JSON 词义选择、例句 ID 与质量评估（默认 `deepseek-flash`）。 |
| **本地离线词典文件（Local Dictionaries）** | 外部资源参与者 | 用户私有的 `.eudic`（四六级真题）与 `.mdx`（柯林斯、朗文备用例句）词典文件，供 `CorpusService` 编译只读语料库。 |
| **Anki 桌面客户端（Anki Client）** | 外部系统参与者 | 接收系统导出的 `#separator:tab` + `#html:true` 文本文件，完成实际卡片入库与间隔重复记忆学习。 |

---

## 2. 系统用例全景图

```mermaid
flowchart LR
    USER["英语学习者 / 审核员"]
    LLM["外部大模型 API"]
    DICTS["本地词典 (.eudic / .mdx)"]
    ANKI["Anki 桌面客户端"]

    subgraph SYS["Anki Auto 系统边界"]
        UC01["UC-01 双 CSV 批量导入与草稿生成"]
        UC02["UC-02 高风险草稿人工审核裁决"]
        UC03["UC-03 批次恢复与词卡校验导出"]
        UC04["UC-04 导出查询与导入后合并总表"]
        UC05["UC-05 本地词典语料编译与查词"]
        UC06["UC-06 生词本管理与纯单词制卡"]
        UC07["UC-07 环境初始化与诊断 (init/doctor)"]
        INC_DEDUP["公共子用例：跨批次去重与覆盖分配"]
        INC_BUILD["公共子用例：HTML 高亮制卡与硬校验"]
    end

    USER --> UC01
    USER --> UC02
    USER --> UC03
    USER --> UC04
    USER --> UC05
    USER --> UC06
    USER --> UC07

    UC01 -.->|include| INC_DEDUP
    UC01 -->|调用| LLM
    UC02 -.->|"extend (当存在待审核项时)"| UC01
    UC03 -.->|include| INC_BUILD
    UC03 -->|导出 txt 供导入| ANKI
    UC04 -.->|"extend (导入确认后)"| UC03
    UC05 -->|读取编译| DICTS
    UC06 -.->|include| INC_DEDUP
    UC06 -.->|include| INC_BUILD
    UC06 -->|调用| LLM
```

---

## 3. 用例清单总表

| 用例编号 | 用例名称 | 入口方式 | 核心业务价值 |
|---|---|---|---|
| **UC-01** | 双 CSV 批量导入与草稿生成 | GUI「生成草稿」 / CLI `weekly` | 自动完成输入快照、新老词规划、去重、例句分配与逐词 LLM 草稿决策。 |
| **UC-02** | 高风险草稿人工审核裁决 | GUI「打开审核」 / CLI `review` | 拦截低把握/风险标记/兜底/补卡草稿，支持批准、改例句与词义、兜底、延后、跳过。 |
| **UC-03** | 批次恢复、词卡构建与校验导出 | GUI「继续生成」 / CLI `weekly --resume` / `build`+`verify` | 检查审核队列清零后，构建带生词高亮与中文引号的 Anki 文本并校验零差错导出。 |
| **UC-04** | 导出状态查询与导入后总表合并 | CLI `exports` / `merge` / GUI「自动更新总表」 | 在确认 Anki 导入成功后，幂等更新 `master.csv` 并生成历史备份与清单。 |
| **UC-05** | 本地词典语料库编译与查词 | CLI `corpus inspect/build`、`lookup` | 将 `.eudic`/`.mdx` 编译为本地 `corpus.sqlite`，支持词形变形只读查询。 |
| **UC-06** | 生词本管理与纯单词 CSV 制卡 | CLI `notebook add/list/stats/remove/process`、`words --csv` | 摆脱双 CSV 依赖，支持随时攒词或导入单列单词表并复用 LLM 制卡链路。 |
| **UC-07** | 数据目录初始化与运行自检 | CLI `init` / `doctor` / `config` | 初始化私有 `--home` 目录结构，检查 Python、Tkinter、提示词与 API 密钥状态。 |

---

## 4. 核心用例详细规约（贯穿主场景）

### UC-01：双 CSV 批量导入与草稿生成
- **参与者**：英语学习者（主）、大模型 API（外）
- **前置条件**：用户已准备欧路导出的四六级 CSV 与科林斯 CSV；已配置有效 `LLM_API_KEY`（或离线测试桩）。
- **基本事件流**：
  1. 用户在桌面主窗口选择两份 CSV（可选填批次号），点击「生成草稿」（或执行 `anki-auto weekly`）。
  2. 系统推断批次号并将原始 CSV 快照复制到 `data/raw/{batch}/input/`。
  3. 系统依次执行 `inspect`（校验列头与编码）→ `plan`（对照 `master.csv` 与 `deferred.json` 区分新老词）→ `candidates`（清洗例句、跨批次去重、覆盖感知分配）。
  4. 系统对每个新词并发调用 `LLMClient.chat_json()` 生成 `drafts.json`，并经 `ReviewGatePolicy` 评估分流：无风险高把握草稿自动进入临时 `accepted.json`。
  5. 若不存在待审核项，直接流转至 UC-03；若存在待审核项，写入 `runs/{batch}/review.json` 并暂停（返回退出码 `3`）。
- **替代与异常流**：
  - *A1（输入文件缺失或校验失败）*：阻断执行，提示具体缺失路径或 CSV 格式错误，退出码 `1`。
  - *A2（部分单词 LLM 请求失败）*：保留其余成功词的草稿并记录 `failures` 列表，完成后返回退出码 `2`。
  - *A3（认证失败 401/403）*：立即中止批次并提示检查 `LLM_API_KEY`，退出码 `1`。
- **后置条件**：产出 `words.json`、`plan.json`、`candidates.json`、`drafts.json` 及临时 `accepted.json`（有待审时另产出 `review.json`）。
- **对应实现与测试**：`services/weekly.py` (`WeeklyPipelineService.start`)、`gui.py` (`App.start`)、`tests/test_auto.py`、`tests/test_pipeline.py`。

---

### UC-02：高风险草稿人工审核裁决
- **参与者**：英语学习者 / 审核员（主）
- **前置条件**：`runs/{batch}/review.json` 存在且 `pending_items` 数量大于 0。
- **基本事件流**：
  1. 用户点击「打开审核」（或执行 `anki-auto review --batch <batch>`）。
  2. 系统在左侧加载待审核词条列表，右侧展示当前词条的中文审核原因、卡片正反面实时预览（带生词蓝色高亮）、全部候选例句与译文、词典义项及历史总表记录。
  3. 用户对当前词条选择 5 种裁决之一：
     - **批准 (`a`)**：按草稿方案采纳（若草稿为 `defer` 则写入延后队列）。
     - **改例句/义项 (`c`)**：在弹窗中重选候选例句并修改中文释义（可选丢弃补卡）。
     - **仅保留词义 (`f`)**：生成无例句的纯词义兜底卡（`fallback`）。
     - **延后 (`d`)**：暂不出卡，写入 `deferred.json` 等待后续批次遇到更好例句再处理。
     - **跳过 (`s`)**：本批次跳过不出卡，并关闭对应的开放延后条目。
  4. `ReviewService.decide_and_save()` 校验裁决合法性后立即持久化到 `review.json`、`accepted.json` 和 `deferred.json`。
  5. 待全部词条裁决完毕，界面状态切换为「审核完成」，用户关闭审核窗口。
- **替代与异常流**：
  - *A1（中途退出审核）*：已作出的裁决均已即时落盘，下次打开窗口或执行 `--resume` 自动从剩余待审词继续。
  - *A2（非法改动，如选空义项或不存在例句）*：`ReviewService.validate_decision()` 拦截并弹出错误提示，拒绝写入脏数据。
- **后置条件**：`review.json` 中待审项清零，`accepted.json` 成为完整确定态。
- **对应实现与测试**：`review.py` (`ReviewService`)、`review_gui.py` (`ReviewWindow`)、`review_cli.py`、`tests/test_review.py`。

---

### UC-03：批次恢复、词卡构建与校验导出
- **参与者**：英语学习者（主）、Anki 桌面客户端（外）
- **前置条件**：目标批次 `accepted.json` 已存在且 `review.json` 无未决待审项。
- **基本事件流**：
  1. 用户在主窗口点击「继续生成」（或重新打开窗口输入批次号点「继续批次」，或执行 `anki-auto weekly --resume`）。
  2. `WeeklyPipelineService.resume()` 检查 `review.json` 已无待审项后跳过前序 LLM 阶段，进入 `build` 阶段。
  3. `CardBuilder` 对每条卡片执行英文截断、词形匹配与 `<span style='color:blue'><b>...</b></span>` 高亮、中文引号替换，输出 `out/{batch}/Anki真题词汇卡_{batch}_例句版.txt` 与 `master_delta.json`，并解析延后队列中已成卡的词条。
  4. `BatchValidator` 对导出文本执行编码（无 UTF-8 BOM）、LF 换行、双引号残余、Tab 分列、HTML 标签配对与跨批次正面查重校验，通过后写入 `report.md`、`report.json`、`run_summary.json` 与 `export_manifest.json`。
  5. 用户打开导出目录，将 `.txt` 文件手动导入 Anki 桌面客户端。
- **替代与异常流**：
  - *A1（仍有待审项）*：`run_build()` 抛出 `ReviewPendingError`，阻断导出并返回退出码 `3`。
  - *A2（截断后目标词消失或校验失败）*：`BatchValidator` 报错，批次状态标记为 `failed`，拒绝进入总表合并。
- **后置条件**：产出通过硬校验的 Anki 导入文本与审计报告。
- **对应实现与测试**：`card_builder.py` (`CardBuilder`)、`validators.py` (`BatchValidator`)、`services/weekly.py`、`tests/test_card_builder.py`、`tests/test_validators.py`。

---

### UC-04：导出批次查询与导入后幂等合并主词表
- **参与者**：英语学习者（主）
- **前置条件**：目标批次已完成 `verify` 且校验通过（`verify_ok == true`），卡数大于 0。
- **基本事件流**：
  1. 用户执行 `anki-auto exports` 查看各批次状态（`exported` / `merged` / `empty` / `no_output`）。
  2. 用户确认 Anki 导入无误后，先执行 `anki-auto merge --batch <batch> --dry-run` 预览合并前后总表行数变化。
  3. 执行 `anki-auto merge --batch <batch>`，`ExportService.merge()` 自动备份当前 `master.csv` 到 `runs/{batch}/`，以批次维度幂等替换写入 `master_delta.json`，并更新 `export_manifest.json` 的 `merged_at` 与 `import_confirmed=true`。
- **替代与异常流**：
  - *A1（0 卡批次或未通过校验）*：`ExportService` 抛出 `ExportError`，拒绝合并。
  - *A2（重复执行 merge）*：按 `batch` 幂等替换旧行，总表记录数保持不变。
- **后置条件**：`master.csv` 更新完成，后续新批次将自动避免复用本批已学习的例句。
- **对应实现与测试**：`services/exports.py` (`ExportService`)、`master.py`、`tests/test_exports.py`。

---

### UC-05：本地离线词典语料库编译与查词
- **参与者**：英语学习者（主）、本地词典文件（外）
- **前置条件**：用户在 `{home}/dictionaries/{cet,collins,longman}/` 目录下放置了对应的 `.eudic` 或 `.mdx` 文件。
- **基本事件流**：
  1. 用户执行 `anki-auto corpus inspect`，`CorpusService.inspect()` 扫描目录并用匹配的 `DictionaryAdapter` 校验文件可读性与词条数。
  2. 用户执行 `anki-auto corpus build`，`CorpusService.build()` 原子构建只读索引数据库 `corpus/corpus.sqlite`。
  3. 用户执行 `anki-auto lookup <word>`，系统自动尝试词形还原变体查询，返回四六级真题例句、柯林斯义项、朗文备用例句及 `master.csv` 已有记录。
- **替代与异常流**：
  - *A1（使用未支持的 LZO 压缩或加密 MDX 块）*：`MdxReader` 显式抛出 `CorpusError`，不进行猜测解析。
- **对应实现与测试**：`corpus/service.py` (`CorpusService`)、`corpus/adapters/`、`corpus/lookup.py`、`tests/test_corpus.py`、`tests/test_corpus_lookup.py`、`tests/test_mdx_reader.py`。

---

### UC-06：生词本管理与纯单词 CSV 批量制卡
- **参与者**：英语学习者（主）、大模型 API（外）
- **前置条件**：本地 `corpus.sqlite` 已编译完成。
- **基本事件流**：
  1. 用户日常通过 `notebook add <words>` 加入生词（或执行 `words --csv <纯单词.csv>` 批量导入）。
  2. `NotebookRepository` 将词条以 `pending` 状态原子写入 `notebook/notebook.json`。
  3. 用户执行 `notebook process`，系统从 `corpus.sqlite` 提取候选例句与义项，跳过已在总表中的老词（除非 `--force`），执行去重、逐词并发 LLM 决策、审核门控、制卡校验并同步更新生词本词条状态。
- **对应实现与测试**：`notebook.py` (`NotebookRepository`)、`services/notebook_process.py`、`services/words.py`、`tests/test_notebook.py`、`tests/test_notebook_process.py`、`tests/test_words.py`。
